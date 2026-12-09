import { BuilderAction } from "@html_builder/core/builder_action";
import { Plugin } from "@html_editor/plugin";
import { registry } from "@web/core/registry";

export const CLICKABLE_LINK_SELECTOR = ":scope > a.stretched-link, :scope > a.slide-link";

function getClickableLink(editingElement) {
    return editingElement.querySelector(CLICKABLE_LINK_SELECTOR);
}

export class ClickableElementOptionPlugin extends Plugin {
    static id = "clickableElementOptionPlugin";
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        builder_actions: {
            SetElementClickableAction,
            SetElementAnchorUrlAction,
        },
        clean_for_save_processors: this.cleanForSave.bind(this),
        properties: {
            predicate: "a.stretched-link[href], .carousel-item > a.slide-link[href]",
            emptyLinkLegit: true,
        },
        can_have_block_hover_effect_predicates: (el) => {
            // Block hover effects rely on pointer events reaching the hovered
            // element. The link of a clickable element is its first child and
            // covers the next ones.
            if (el.closest(":is(.stretched-link, .slide-link) ~ *")) {
                return false;
            }
        },
    };

    /**
     * @param {HTMLElement} root
     */
    cleanForSave(root) {
        for (const slideEl of root.querySelectorAll(".carousel-item.clickable-slide")) {
            slideEl.classList.remove("clickable-slide");
        }
        return root;
    }
}

class SetElementClickableAction extends BuilderAction {
    static id = "setElementClickable";
    apply({ editingElement }) {
        const linkEl = getClickableLink(editingElement);
        if (linkEl) {
            return;
        }
        const anchorEl = document.createElement("a");
        if (editingElement.matches(".carousel-item")) {
            // Bootstrap's stretched link is a pseudo-element with z-index 1,
            // meaning carousel grid items with their own z-index can cover it.
            // Instead, use the carousel item as the containing block for a real
            // link overlay. A high z-index is set to keep it above grid items.
            anchorEl.classList.add(
                "slide-link",
                "position-absolute",
                "top-0",
                "start-0",
                "w-100",
                "h-100"
            );
        } else {
            anchorEl.classList.add("stretched-link");
        }
        editingElement.prepend(anchorEl);
    }
    clean({ editingElement }) {
        getClickableLink(editingElement)?.remove();
    }
    isApplied({ editingElement }) {
        return !!getClickableLink(editingElement);
    }
}

class SetElementAnchorUrlAction extends BuilderAction {
    static id = "setElementAnchorUrl";
    apply({ editingElement, value }) {
        const linkEl = getClickableLink(editingElement);
        if (linkEl) {
            if (value) {
                linkEl.setAttribute("href", value);
            } else {
                linkEl.removeAttribute("href");
            }
        }
    }
    getValue({ editingElement }) {
        const linkEl = getClickableLink(editingElement);
        return linkEl?.getAttribute("href") || "";
    }
}

registry
    .category("website-plugins")
    .add(ClickableElementOptionPlugin.id, ClickableElementOptionPlugin);
