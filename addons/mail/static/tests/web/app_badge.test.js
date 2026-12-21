import {
    click,
    defineMailModels,
    openMessagingMenu,
    start,
    startServer,
    triggerEvents,
} from "@mail/../tests/mail_test_helpers";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { describe, expect, test, waitUntil } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-mock";
import { Command, getService, serverState } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

describe.current.tags("desktop");
defineMailModels();

/** Replace idbKeyval by an in-memory database, returned as a map. */
function mockIdbKeyval() {
    const values = new Map();
    patch(window.idbKeyval, {
        Store: class {},
        async get(key) {
            return values.get(key);
        },
        async set(key, value) {
            values.set(key, value);
        },
    });
    return values;
}

/** Value saved for the app badge, read from a new connection. */
async function unreadCounter() {
    const store = new window.idbKeyval.Store("odoo-mail-unread-db", "odoo-mail-unread-store");
    return window.idbKeyval.get("unread", store);
}

test("Retries when closed", async () => {
    // when idb is idle, browser can auto-close it.
    mockIdbKeyval();
    await start();
    const store = getService(StorePlugin).store;
    let open = false;
    patch(window.idbKeyval, {
        set() {
            if (!open) {
                expect.step("set:closed");
                open = true; // simulate open on next retry
                return Promise.reject(
                    new Error("IDBDatabase.transaction: Can't start a transaction")
                );
            }
            expect.step("set:open");
            return super.set(...arguments);
        },
    });
    store.updateAppBadge();
    await expect.waitForSteps(["set:closed", "set:open"]);
    expect(await unreadCounter()).toBe(0);
});

test("Retries only once (ignored if failed again)", async () => {
    mockIdbKeyval();
    await start();
    const store = getService(StorePlugin).store;
    let open = false;
    patch(window.idbKeyval, {
        set() {
            if (!open) {
                expect.step("set:closed");
                return Promise.reject(
                    new Error("IDBDatabase.transaction: Can't start a transaction")
                );
            }
            expect.step("set:open");
            return super.set(...arguments);
        },
    });
    store.updateAppBadge();
    await expect.waitForSteps(["set:closed", "set:closed"]);
    open = true;
    store.updateAppBadge();
    await expect.waitForSteps(["set:open"]);
    expect(await unreadCounter()).toBe(0);
});

test("No crash on idb unavailable", async () => {
    mockIdbKeyval();
    await start();
    const store = getService(StorePlugin).store;
    patch(window.idbKeyval, {
        set() {
            expect.step("set");
            return Promise.reject(new Error("IDBDatabase.transaction: Can't start a transaction"));
        },
    });
    store.updateAppBadge();
    await animationFrame();
    await expect.waitForSteps(["set", "set"]);
    // Simulate unavailable idb (e.g. private mode, blocked storage).
    patch(window.idbKeyval, {
        Store: class {
            constructor() {
                expect.step("store:init");
                throw new Error("SecurityError: The operation is insecure");
            }
        },
    });
    store.updateAppBadge();
    await expect.waitForSteps(["store:init"]);
});

test("Saves the unread counter of the messaging menu each time it changes", async () => {
    const savedValues = mockIdbKeyval();
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ message_unread_counter: 1, partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "Hello",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await waitUntil(() => savedValues.get("unread") === 1);
    await openMessagingMenu();
    await triggerEvents(".o-mail-NotificationItem.o-interest", ["mouseenter"]);
    await click(".o-mail-MessagingMenu-actions button");
    await click(".o-dropdown-item:text('Mark Read')");
    await waitUntil(() => savedValues.get("unread") === 0);
});
