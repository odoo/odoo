import { Plugin } from "@html_editor/plugin";
import { registry } from "@web/core/registry";

class ButtonTranslationPlugin extends Plugin {
    static id = "buttonTranslation";
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        force_background_translation_state_selectors: "a.btn",
    };
}

registry.category("translation-plugins").add(ButtonTranslationPlugin.id, ButtonTranslationPlugin);
