import { Plugin } from "@html_editor/plugin";
import { registry } from "@web/core/registry";

export class DonationOptionTranslationPlugin extends Plugin {
    static id = "donationOptionTranslation";

    /** @type {import("plugins").WebsiteResources} */
    resources = {
        content_not_editable_selectors: ".s_range_bubble",
    };
}

registry
    .category("website-translation-plugins")
    .add(DonationOptionTranslationPlugin.id, DonationOptionTranslationPlugin);
