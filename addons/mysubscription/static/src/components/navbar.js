import { NavBar } from "@web/webclient/navbar/navbar";
import { _t } from "@web/core/l10n/translation";

/**
 * The dashboard is a fullscreen client action without a menu: fake an app so
 * that the navbar displays "My Subscription" as the current app.
 */
export function getMySubscriptionApp() {
    return {
        id: "mysubscription_app",
        name: _t("My Subscription"),
        appID: "mysubscription_app",
        actionID: "mysubscription.action_mysubscription_dashboard",
        webIconData: "/mysubscription/static/src/img/odoo_o.svg",
    };
}

export class MySubscriptionNavBar extends NavBar {
    get currentApp() {
        return getMySubscriptionApp();
    }

    get currentAppSections() {
        return [];
    }
}
