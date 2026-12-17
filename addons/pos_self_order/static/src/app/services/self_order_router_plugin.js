import { location } from "@web/core/browser/browser";
import { Plugin, signal, useListener } from "@odoo/owl";
import { services } from "@web/core/services";

export class SelfOrderRouterPlugin extends Plugin {
    path = signal(window.location.pathname);
    registeredRoutes = signal.Object({});
    historyPage = signal("");
    activeSlot = signal(null);

    setup() {
        useListener(window, "popstate", () => {
            this.path.set(window.location.pathname);
        });
    }

    addTableIdentifier(table) {
        const url = new URL(location.href);
        url.searchParams.set("table_identifier", table.identifier);
        history.replaceState({}, "", url);
    }

    getTableIdentifier() {
        const url = new URL(location.href);
        return url.searchParams.get("table_identifier");
    }

    getOrderIdentifier() {
        const url = new URL(location.href);
        return url.searchParams.get("order_identifier");
    }

    back() {
        if (!this.historyPage().length) {
            // We use the browser history, so if the user arrives on a page with a back button from a link,
            // we don't know the previous page, so we send them back to the beginning of the feed.
            this.navigate("default");
            return;
        }

        history.back();
        this.path.set(window.location.pathname);
        this.historyPage.set(window.location.pathname);
    }

    /**
     * Navigate to the given relative route.
     * We use the history API to navigate to it.
     * (this means that we don't make additional requests to the server)
     * @param {string} routeName
     * @param {Object} routeParams used to replace placeholders in the route path.
     * @param {Object} historyState optional state associated with the navigation.
     */
    navigate(routeName, routeParams = {}, historyState = {}) {
        const { route } = this.registeredRoutes()[routeName];
        const url = new URL(location.href);

        url.pathname = route.replace(
            /\{\w+:(\w+)\}/g,
            (match, paramName) => routeParams[paramName]
        );

        history.pushState(historyState, "", url);
        this.path.set(window.location.pathname);
        this.historyPage.set(this.path());
    }

    registerRoutes(routes) {
        Object.assign(this.registeredRoutes(), routes);
    }

    // If the url isn't a valid URL, we assume it's a relative path
    customLink(link) {
        let url = "";

        try {
            url = new URL(link.url);
            window.open(url);
        } catch {
            url = new URL(location.href);
            url.pathname = link.url;

            history.pushState({}, "", url);
            this.path.set(window.location.pathname);
            this.historyPage.set(this.path());
        }
    }
}

services.add(SelfOrderRouterPlugin);
