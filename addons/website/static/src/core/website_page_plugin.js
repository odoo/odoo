import { Plugin, usePlugin } from "@odoo/owl";
import { jsToPyLocale } from "@web/core/l10n/utils";
import { registry } from "@web/core/registry";
import { services } from "@web/core/services";
import { user } from "@web/core/user";
import { unslugHtmlDataObject } from "@website/utils/misc";

export class WebsitePagePlugin extends Plugin {
    setup() {
        const htmlEl = document.documentElement;

        this.context = {
            ...user.context,
            website_id: htmlEl.dataset.websiteId | 0,
            lang: jsToPyLocale(htmlEl.getAttribute("lang")) || "en_US",
            user_lang: user.context.lang,
        };
        this.mainObject = unslugHtmlDataObject(htmlEl.dataset.mainObject) || {};
    }
}

services.add(WebsitePagePlugin);

/**
 * ----------------------------------------------------------------------------
 * @todo owl3 migration
 * Temporary - to remove when all uses of the "website_page" service are
 * removed
 * ----------------------------------------------------------------------------
 */
export const websitePageService = {
    start() {
        return usePlugin(WebsitePagePlugin);
    },
};

registry.category("services").add("website_page", websitePageService);
