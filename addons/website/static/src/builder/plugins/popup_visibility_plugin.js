import { usePlugin } from "@odoo/owl";
import { Plugin } from "@html_editor/plugin";
import { BootstrapInstance } from "@web/core/utils/bootstrap_plugin";
import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";
import { withSequence } from "@html_editor/utils/resource";
import { debounce } from "@web/core/utils/timing";

// NOTES:
// - The BS Modal instance associated with an element keeps its own state
//   whether the modal is shown or not, and assumes it is initially hidden.
//   This assumption may be incorrect when we add a new modal. To fix that,
//   this plugin calls `show` on new modals.
// - The BS Modal hides the scrollbar of the body when it is shown, and resets
//   it when hidden. To avoid any issue with the scrollbar, all popups must be
//   hidden when removing them, or showing another popup

export class PopupVisibilityPlugin extends Plugin {
    static id = "popupVisibilityPlugin";
    static dependencies = ["visibility", "history", "domObserver", "domReferenceMap"];

    /** @type {import("plugins").WebsiteResources} */
    resources = {
        invisible_items: {
            selector: ".s_popup",
            target: ".modal",
            toggle: this.toggleModal.bind(this),
            showAfterClone: false,
        },
        on_snippet_dropped_handlers: ({ snippetEl }) => {
            const modalEl = snippetEl.querySelector(".s_popup:scope > .modal");
            if (modalEl) {
                const modal = this.bootstrap.getOrCreateInstance(this.window.Modal, modalEl);
                modal.show();
                this.dependencies.history.stageCustomOperation({
                    revert: () => modal.transitionEndWithoutAnimate(() => modal.hide()),
                });
            }
        },
        on_cloned_handlers: ({ originalEl, cloneEl }) => {
            const clonedModalEl = cloneEl.querySelector(".s_popup:scope > .modal");
            if (clonedModalEl) {
                const originalModalEl = originalEl.querySelector(".s_popup:scope > .modal");
                const Modal = this.window.Modal;
                const originalModal = this.bootstrap.getOrCreateInstance(Modal, originalModalEl);
                const cloneModal = this.bootstrap.getOrCreateInstance(Modal, clonedModalEl);
                originalModal.transitionEndWithoutAnimate(() => {
                    cloneModal.transitionEndWithoutAnimate(() => {
                        originalModal.hide();
                        cloneModal.show();
                        cloneModal.hide();
                        originalModal.show();
                    });
                });
                this.dependencies.history.stageCustomOperation({
                    revert: () => cloneModal.transitionEndWithoutAnimate(() => cloneModal.hide()),
                });
            }
        },
        on_will_remove_handlers: (el) => {
            const modalEl = el.querySelector(".s_popup:scope > .modal");
            if (modalEl) {
                const modal = this.bootstrap.getOrCreateInstance(this.window.Modal, modalEl);
                this.dependencies.history.stageCustomOperation({
                    apply: () => modal.transitionEndWithoutAnimate(() => modal.hide()),
                });
            }
        },
        scroll_destination_processors: (targetEl) =>
            targetEl.querySelector(".s_popup:scope > .modal") ?? targetEl,
        clean_for_save_processors: this.cleanForSave.bind(this),
        on_target_revealed_handlers: withSequence(0, this.hidePopupsWithoutTarget.bind(this)),
        attributes_mutation_value_processors: (value, { mutation }) => {
            const { nodeId, attributeName } = mutation;
            // On hide/show of the popup, the `style` attribute of the modal in
            // the popup is changed. This also happens with the option
            // "Backdrop" on the popup. When reverting/re-applying commits that
            // are supposed to change the option, we do not want to also change
            // whether the popup is hidden of not. Here, we keep the `display`
            // property in the `style` attribute unchanged when the history
            // revert/re-apply a commit that modified it.
            if (attributeName === "style") {
                const target = this.dependencies.domReferenceMap.getNodeById(nodeId);
                if (target.matches(".s_popup > .modal")) {
                    const re = /display: .*?;/;
                    const currentDisplay = target.attributes.style?.value.match(re)?.[0] ?? "";
                    return re.test(value)
                        ? value.replace(re, currentDisplay)
                        : value + currentDisplay;
                }
            }
            return value;
        },
        ignored_sibling_selectors: ".s_popup",
    };

    setup() {
        this.bootstrap = usePlugin(BootstrapInstance);
        this.addDomListener(this.editable, "click", (ev) => {
            // Note: links are excluded here so that internal modal buttons do
            // not close the popup as we want to allow edition of those buttons.
            if (ev.target.matches(".s_popup .js_close_popup:not(a, .btn)")) {
                ev.stopPropagation();
                this.toggleModal(ev.target.closest(".s_popup"), false);
            }
        });
        const invalidateVisibility = debounce(this.dependencies.visibility.invalidateVisibility, 0);
        this.addDomListener(this.editable, "shown.bs.modal", invalidateVisibility);
        this.addDomListener(this.editable, "hidden.bs.modal", invalidateVisibility);
        const domObserver = this.dependencies.domObserver;
        this.unpatchModal = this.window.Modal // null in tests without loadAssetsFrontendJS
            ? patch(this.window.Modal.prototype, {
                  _hideModal() {
                      return domObserver.ignore(() => super._hideModal());
                  },
                  show() {
                      return domObserver.ignore(() => super.show());
                  },
                  hide() {
                      return domObserver.ignore(() => super.hide());
                  },
                  transitionEndWithoutAnimate(callback = () => {}) {
                      const prevWithoutAnimate = this._withoutAnimate;
                      const prevHasFade = this._element.classList.contains("fade");
                      this._withoutAnimate = true;
                      domObserver.ignore(() => this._element.classList.remove("fade"));
                      this._element.dispatchEvent(new Event("transitionend"));
                      this._dialog.dispatchEvent(new Event("transitionend"));
                      callback();
                      domObserver.ignore(() => this._element.classList.toggle("fade", prevHasFade));
                      this._withoutAnimate = prevWithoutAnimate;
                  },
              })
            : () => {};
    }

    destroy() {
        super.destroy();
        this.unpatchModal();
    }

    toggleModal(targetEl, show) {
        const modalEl = targetEl.querySelector(".modal");
        const modalInstance = this.bootstrap.getOrCreateInstance(this.window.Modal, modalEl);
        modalInstance.transitionEndWithoutAnimate();
        if (show) {
            modalInstance.show();
        } else {
            modalInstance.hide();
        }
    }

    cleanForSave(rootEl, { saveSnippet } = {}) {
        for (const modalEl of rootEl.querySelectorAll(".s_popup .modal")) {
            const popupEl = modalEl.closest(".s_popup");
            if (saveSnippet && rootEl === popupEl) {
                continue;
            }
            const modal = this.bootstrap.getOrCreateInstance(this.window.Modal, modalEl);
            // Cannot call `show` on the modal (created just for save), because
            // BS will move it to the document; set `_isShown` so `hide` works
            modal._isShown = true;
            modal.transitionEndWithoutAnimate(() => modal.hide());

            // Delete empty popups upon save
            if (!modalEl.querySelector(".modal-content > *:not(.s_popup_close)")) {
                popupEl.remove();
            }
        }

        return rootEl;
    }

    /**
     * Hides all the open popups that do not contain the given target element.
     *
     * @param {HTMLElement} targetEl the element
     */
    hidePopupsWithoutTarget(targetEl) {
        for (const modalEl of this.editable.querySelectorAll(".s_popup > .modal")) {
            if (!modalEl.closest(".s_popup").contains(targetEl)) {
                const modal = this.bootstrap.getOrCreateInstance(this.window.Modal, modalEl);
                modal.transitionEndWithoutAnimate(() => modal.hide());
            }
        }
    }
}

registry.category("website-plugins").add(PopupVisibilityPlugin.id, PopupVisibilityPlugin);
registry.category("translation-plugins").add(PopupVisibilityPlugin.id, PopupVisibilityPlugin);
