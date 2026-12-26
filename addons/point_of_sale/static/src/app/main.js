import { Loader } from "@point_of_sale/app/components/loader/loader";
import { getTemplate } from "@web/core/templates";
import { mount, reactive, whenReady } from "@odoo/owl";
import { _t, appTranslateFn } from "@web/core/l10n/translation";
import { hasTouch } from "@web/core/browser/feature_detection";
import { browser } from "@web/core/browser/browser";
import { localization } from "@web/core/l10n/localization";
import { user } from "@web/core/user";
import { session } from "@web/session";
import { mountComponent } from "@web/env";
import { Chrome } from "@point_of_sale/app/pos_app";

const loader = reactive({ isShown: true, error: false });
whenReady(() => {
    mount(Loader, document.body, {
        getTemplate,
        props: { loader },
        translatableAttributes: ["data-tooltip"],
        translateFn: appTranslateFn,
    });
});

(async function startPosApp() {
    odoo.info = {
        db: session.db,
        server_version: session.server_version,
        server_version_info: session.server_version_info,
        isEnterprise: session.server_version_info.slice(-1)[0] === "e",
    };
    await whenReady();
    // If a deletion beacon was sent on unload for this exact session, reload once so
    // pos_web assigns a clean session. Removing the flag before reloading prevents looping.
    const recoverySessionId = browser.sessionStorage.getItem("pos_reload_recovery");
    if (recoverySessionId && parseInt(recoverySessionId) === odoo.pos_session_id) {
        browser.sessionStorage.removeItem("pos_reload_recovery");
        window.location.reload();
        return;
    }
    browser.sessionStorage.removeItem("pos_reload_recovery");
    try {
        const app = await mountComponent(Chrome, document.body, {
            name: "Odoo Point of Sale",
            props: { disableLoader: () => (loader.isShown = false) },
        });
        window.addEventListener("beforeunload", function (event) {
            if (app.env.services.pos_data.network.offline) {
                var confirmationMessage = _t(
                    "You are currently offline. Reloading the page may cause you to lose unsaved data."
                );
                event.returnValue = confirmationMessage;
                return confirmationMessage;
            }
            if (app.env.services.pos_data.localUnsyncedPaidOrderUuids.size > 0) {
                const confirmationMessage = _t(
                    "Some paid orders have not been synced to the server yet. Closing or reloading now may cause data loss."
                );
                event.returnValue = confirmationMessage;
                return confirmationMessage;
            }
            const pos = app.env.services.pos;
            if (pos?.session?.state === "opening_control") {
                browser.sessionStorage.setItem("pos_reload_recovery", String(pos.session.id));
                const data = JSON.stringify({
                    jsonrpc: "2.0",
                    method: "call",
                    id: 1,
                    params: {
                        model: "pos.session",
                        method: "delete_opening_control_session",
                        args: [[pos.session.id]],
                        kwargs: {},
                    },
                });
                navigator.sendBeacon(
                    "/web/dataset/call_kw",
                    new Blob([data], { type: "application/json" })
                );
            }
        });
        const classList = document.body.classList;
        if (localization.direction === "rtl") {
            classList.add("o_rtl");
        }
        if (user.userId === 1) {
            classList.add("o_is_superuser");
        }
        if (app.env.debug) {
            classList.add("o_debug");
        }
        if (hasTouch()) {
            classList.add("o_touch_device");
            classList.add("o_mobile_overscroll");
            document.documentElement.classList.add("o_mobile_overscroll");
        }

        registerServiceWorker();
    } catch (e) {
        loader.error = e;
        throw e;
    }
})();

function registerServiceWorker() {
    // Register the service worker for the POS
    const urlsToCache = JSON.parse(odoo.urls_to_cache);
    urlsToCache.push("/web/static/lib/zxing-library/zxing-library.js");

    navigator.serviceWorker
        ?.register("/pos/service-worker.js")
        .then((registration) => {
            const worker = registration.installing || registration.waiting || registration.active;
            worker.postMessage({ urlsToCache });
        })
        .catch((error) => {
            console.warn("Service worker registration failed, error:", error);
        });
}
