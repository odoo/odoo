import { Plugin, shared } from "@html_editor/plugin";
import { withSequence } from "@html_editor/utils/resource";
import { _t } from "@web/core/l10n/translation";
import { isElementInViewport } from "@html_builder/utils/utils";
import { BuilderAction } from "@html_builder/core/builder_action";
import { scrollTo } from "@html_builder/utils/scrolling";

/**
 * @typedef {((arg: { cloneEl: HTMLElement, originalEl: HTMLElement }) => Promise<void>)[]} on_cloned_handlers
 * Called after an element was cloned and inserted in the DOM.
 *
 * @typedef {((arg: { originalEl: HTMLElement }) => void)[]} on_will_clone_handlers
 * Called on the original element before clone.
 */

export class ClonePlugin extends Plugin {
    static id = "clone";
    static dependencies = ["history", "builderOptions", "dom"];
    static shared = shared(["cloneElement"]);

    /** @type {import("plugins").BuilderResources} */
    resources = {
        builder_actions: {
            // Maybe rename cloneItem ?
            CloneItemAction,
        },
        get_overlay_buttons: withSequence(2, {
            getButtons: this.getActiveOverlayButtons.bind(this),
        }),
        options_container_top_buttons_providers: withSequence(
            90,
            this.getOptionsContainerTopButtons.bind(this)
        ),
    };

    setup() {
        this.overlayTarget = null;
    }

    getActiveOverlayButtons(target) {
        if (!this.dependencies.builderOptions.isClonable(target)) {
            this.overlayTarget = null;
            return [];
        }
        const buttons = [];
        this.overlayTarget = target;
        const disabledReason = this.dependencies.builderOptions.getCloneDisabledReason(target);
        buttons.push({
            class: "o_snippet_clone oi",
            icon: "content_copy",
            title: _t("Duplicate"),
            disabledReason,
            handler: async () => {
                await this.cloneElement(this.overlayTarget, { activateClone: false });
                this.dependencies.history.commit();
            },
        });
        return buttons;
    }

    getOptionsContainerTopButtons(el) {
        const disabledReason = this.dependencies.builderOptions.getCloneDisabledReason(el);
        if (!this.dependencies.builderOptions.isClonable(el) && !disabledReason) {
            return [];
        }
        return [
            {
                class: "oi oi-fw oe_snippet_clone btn btn-success-color-hover",
                icon: "content_copy",
                title: _t("Duplicate this block"),
                disabledReason,
                handler: (el) => this.cloneElement(el, { activateClone: false }),
            },
        ];
    }

    /**
     * Duplicates the given element and returns the created clone.
     *
     * @param {HTMLElement} el the element to clone
     * @param {Object}
     *   - `position`: specifies where to position the clone (first parameter of
     *     the `insertAdjacentElement` function)
     *   - `scrollToClone`: true if the we should scroll to the clone (if not in
     *     the viewport), false otherwise
     *   - `activateClone`: true if the option containers of the clone should be
     *     the active ones, false otherwise
     * @returns {HTMLElement}
     */
    async cloneElement(
        el,
        { position = "afterend", scrollToClone = false, activateClone = true } = {}
    ) {
        this.trigger("on_will_clone_handlers", { originalEl: el });
        const cloneEl = el.cloneNode(true);
        this.dependencies.dom.removeSystemProperties(cloneEl); // TODO check that
        el.insertAdjacentElement(position, cloneEl);

        // Update the containers if required.
        if (activateClone) {
            this.dependencies.builderOptions.setNextTarget(cloneEl);
        }

        // Scroll to the clone if required and if it is not visible.
        if (scrollToClone && !isElementInViewport(cloneEl)) {
            scrollTo(cloneEl);
        }

        await Promise.all(this.trigger("on_cloned_handlers", { cloneEl, originalEl: el }));

        return cloneEl;
    }
}

export class CloneItemAction extends BuilderAction {
    static id = "addItem";
    static dependencies = ["clone", "history"];
    async apply({ editingElement, params: { mainParam: itemSelector }, value: position }) {
        const itemEl = editingElement.querySelector(itemSelector);
        if (itemEl) {
            await this.dependencies.clone.cloneElement(itemEl, { position, scrollToClone: true });
            this.dependencies.history.commit();
        }
    }
}
