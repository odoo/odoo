import { Plugin } from "@html_editor/plugin";
import { registry } from "@web/core/registry";

export class NavTabsTranslationPlugin extends Plugin {
    static id = "navTabsTranslation";
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        force_background_translation_state_selectors: [".s_tabs_nav a", ".o_nav_tabs_description"],
    };
}

registry.category("translation-plugins").add(NavTabsTranslationPlugin.id, NavTabsTranslationPlugin);
