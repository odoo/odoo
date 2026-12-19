import { BuilderAction } from "@html_builder/core/builder_action";
import { Plugin } from "@html_editor/plugin";
import { registry } from "@web/core/registry";

export const BG_ZOOM_CLASS = "o_bg_img_opt_zoom";
export const BG_ZOOM_PROPERTY = "--o-bg-zoom";

export function removeBgZoom(el) {
    el.classList.remove(BG_ZOOM_CLASS);
    el.style.removeProperty(BG_ZOOM_PROPERTY);
}

export class BackgroundZoomOptionPlugin extends Plugin {
    static id = "backgroundZoomOption";
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        builder_actions: {
            BackgroundZoomAction,
            BackgroundZoomLevelAction,
        },
        on_bg_image_hidden_handlers: removeBgZoom,
    };
}

export class BackgroundZoomAction extends BuilderAction {
    static id = "backgroundZoom";
    isApplied({ editingElement }) {
        return editingElement.classList.contains(BG_ZOOM_CLASS);
    }
    apply({ editingElement }) {
        // Reset same as the "backgroundType" action for the other positions.
        editingElement.classList.remove("o_bg_img_opt_repeat");
        editingElement.style.removeProperty("background-position");
        editingElement.style.removeProperty("background-size");
        editingElement.classList.add(BG_ZOOM_CLASS);
        editingElement.style.setProperty(BG_ZOOM_PROPERTY, "150");
    }
    clean({ editingElement }) {
        removeBgZoom(editingElement);
    }
}

export class BackgroundZoomLevelAction extends BuilderAction {
    static id = "backgroundZoomLevel";
    getValue({ editingElement }) {
        return parseFloat(editingElement.style.getPropertyValue(BG_ZOOM_PROPERTY)) || 100;
    }
    apply({ editingElement, value }) {
        editingElement.style.setProperty(BG_ZOOM_PROPERTY, value);
    }
}

registry.category("website-plugins").add(BackgroundZoomOptionPlugin.id, BackgroundZoomOptionPlugin);
