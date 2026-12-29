import { Plugin, usePlugin } from "@odoo/owl";
import { jsToPyLocale } from "@web/core/l10n/utils";
import { registry } from "@web/core/registry";
import { services } from "@web/core/services";
import { user } from "@web/core/user";

export class WebsitePagePlugin extends Plugin {
    setup() {
        const htmlEl = document.documentElement;
        // TODO this is duplicated in website_service.js at least... to share
        const match = htmlEl.dataset.mainObject?.match(/(.+)\((-?\d+),(.*)\)/);

        this.context = {
            ...user.context,
            website_id: htmlEl.dataset.websiteId | 0,
            lang: jsToPyLocale(htmlEl.getAttribute("lang")) || "en_US",
            user_lang: user.context.lang,
        };
        this.mainObject = {
            model: match && match[1],
            id: match && match[2] | 0,
        };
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
