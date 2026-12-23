/* @odoo-module */

import { patchBrowserNotification } from "@mail/../tests/helpers/patch_notifications";
import { start } from "@mail/../tests/helpers/test_utils";

import { browser } from "@web/core/browser/browser";
import { WebClient } from "@web/webclient/webclient";
import { patchWithCleanup } from "@web/../tests/helpers/utils";
import { assertSteps, step } from "@web/../tests/utils";

QUnit.module("web push");

QUnit.test("new push subscription replaces the device of the previous one", async () => {
    patchBrowserNotification("granted");
    browser.localStorage.setItem("mail.partner.device_endpoint", "https://push.test/old");
    const subscription = {
        endpoint: "https://push.test/new",
        options: { applicationServerKey: new Uint8Array([1]).buffer },
        toJSON: () => ({ endpoint: "https://push.test/new", keys: { auth: "a", p256dh: "b" } }),
    };
    patchWithCleanup(WebClient.prototype, {
        registerServiceWorker() {
            this.serviceWorkerActivatedDeferred.resolve();
        },
        async pushManager() {
            return {
                getSubscription: async () => null,
                subscribe: async () => subscription,
            };
        },
    });
    await start({
        mockRPC(route, args) {
            if (args.method === "get_web_push_vapid_public_key") {
                return "AQ";
            }
            if (args.method === "register_devices") {
                step(`register_devices ${args.kwargs.endpoint} ${args.kwargs.previousEndpoint}`);
                return true;
            }
        },
    });
    await assertSteps(["register_devices https://push.test/new https://push.test/old"]);
});
