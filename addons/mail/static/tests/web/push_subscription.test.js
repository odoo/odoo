import { defineMailModels, start } from "@mail/../tests/mail_test_helpers";
import { describe, expect, mockPermission, mockUserAgent, test } from "@odoo/hoot";
import { patchWithCleanup } from "@web/../tests/web_test_helpers";
import { browser } from "@web/core/browser/browser";
import { WebClient } from "@web/webclient/webclient";

describe.current.tags("desktop");
defineMailModels();

function mockPushSubscription() {
    mockPermission("notifications", "granted");
    patchWithCleanup(WebClient.prototype, {
        _subscribePush() {
            expect.step("subscribe push");
            return super._subscribePush(...arguments);
        },
    });
    patchWithCleanup(window.idbKeyval, {
        Store: class {
            constructor(dbName) {
                this.dbName = dbName;
            }
        },
        async set(key, value, store) {
            if (store.dbName === "odoo-mail-push-db") {
                expect.step(`${key}: ${value}`);
            }
        },
    });
}

test("saves is_ios true on an iPad", async () => {
    // An iPad can send the user agent of a Mac, told apart by its touch screen.
    mockUserAgent("mac");
    patchWithCleanup(browser.navigator, { maxTouchPoints: 5, platform: "MacIntel" });
    mockPushSubscription();
    await start();
    await expect.waitForSteps(["subscribe push", "is_ios: true"]);
});

test("saves is_ios false on a Mac", async () => {
    mockUserAgent("mac");
    mockPushSubscription();
    await start();
    await expect.waitForSteps(["subscribe push", "is_ios: false"]);
});

test("saves nothing on an iPhone", async () => {
    mockUserAgent("ios");
    mockPushSubscription();
    await start();
    await expect.waitForSteps(["subscribe push"]);
});
