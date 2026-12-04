import { test, expect, describe } from "@odoo/hoot";
import { waitUntil } from "@odoo/hoot-dom";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { getFilledOrder } from "@point_of_sale/../tests/unit/utils";
import { setupPoSEnvForSelfOrder } from "../../utils";
import { onRpc } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

definePosModels();

// Relayed after the checked messages: once it is, they would have been.
const DONE = { type: "text", text: "Done" };

/**
 * Mocks the route relaying the messages between the devices of the config.
 *
 * @returns {{ sender: string, message: Object, exclude: string[] }[]} requests
 *  to relay, in order, without the (random) `messageId` of the message
 */
function mockRelay() {
    const relayed = [];
    onRpc("/pos/webrtc/relay", async (request) => {
        const { params } = await request.json();
        const { sender, message, exclude } = params;
        const content = { ...message };
        delete content.messageId;
        relayed.push({ sender, message: content, exclude });
        return true;
    });
    return relayed;
}

/**
 * Makes the server send `order` to the device, and replaces its sound and
 * notifications by fakes. Like the real service, closing a notification calls
 * its `onClose`.
 *
 * @returns {{ options: Object, close: () => void, closed: boolean }[]}
 *  notifications shown
 */
function fakeNotifications(store, order) {
    const notifications = [];
    patch(store.models, {
        connectNewData: () => ({ "pos.order": [order] }),
    });
    patch(store.deviceSync, {
        sound: { play() {}, stop() {} },
        notification: {
            add(message, options) {
                const notification = { options, closed: false };
                notification.close = () => {
                    if (!notification.closed) {
                        notification.closed = true;
                        options.onClose?.();
                    }
                };
                notifications.push(notification);
                return notification.close;
            },
        },
    });
    return notifications;
}

describe("pos_store.js", () => {
    test("check self_ordering_table_id", async () => {
        const store = await setupPoSEnvForSelfOrder();
        const table = store.models["restaurant.table"].getFirst();

        expect(store.tableHasOrders(table)).toBe(false);
        expect(store.getActiveOrdersOnTable(table)).toHaveLength(0);
        expect(store.getTableOrders(table)).toHaveLength(0);

        const order1 = await getFilledOrder(store, { table_id: table });

        expect(store.tableHasOrders(table)).toBe(true);
        expect(store.getActiveOrdersOnTable(table)).toHaveLength(1);
        expect(store.getTableOrders(table.id)).toHaveLength(1);

        order1.state = "cancel";
        expect(store.tableHasOrders(table)).toBe(false);
        expect(store.getActiveOrdersOnTable(table)).toHaveLength(0);
        expect(store.getTableOrders(table)).toHaveLength(0);

        const order2 = await getFilledOrder(store, { self_ordering_table_id: table });
        expect(store.tableHasOrders(table)).toBe(false);
        expect(store.getActiveOrdersOnTable(table)).toHaveLength(0);
        expect(store.getTableOrders(table.id)).toHaveLength(0);

        // Avoid doublon
        order2.table_id = table;
        expect(store.tableHasOrders(table)).toBe(true);
        expect(store.getActiveOrdersOnTable(table)).toHaveLength(1);
        expect(store.getTableOrders(table.id)).toHaveLength(1);

        order2.state = "cancel";
        expect(store.tableHasOrders(table)).toBe(false);
        expect(store.getActiveOrdersOnTable(table)).toHaveLength(0);
        expect(store.getTableOrders(table)).toHaveLength(0);
    });

    test("notifies the POS cashier when a new self order arrives", async () => {
        const relayed = mockRelay();
        const store = await setupPoSEnvForSelfOrder();
        const order = await getFilledOrder(store, { source: "mobile" }, true);
        const notifications = fakeNotifications(store, order);

        await store.deviceSync.processDynamicRecords({});
        expect(notifications).toHaveLength(1);
        expect(notifications[0].options.sticky).toBe(true);

        notifications[0].close();
        expect(notifications[0].closed).toBe(true);
        await waitUntil(() => relayed.length);
        // WebRTC is off: relayed to every device.
        expect(relayed).toEqual([
            {
                sender: store.webrtc.id,
                message: { type: "snooze", orderId: order.id },
                exclude: [],
            },
        ]);
    });

    test("opens a self order from its notification, and snoozes it on the other devices", async () => {
        const relayed = mockRelay();
        const store = await setupPoSEnvForSelfOrder();
        const order = await getFilledOrder(store, { source: "mobile" }, true);
        const notifications = fakeNotifications(store, order);
        const navigated = [];
        patch(store, { navigate: (page) => navigated.push(page) });

        await store.deviceSync.processDynamicRecords({});
        notifications[0].options.buttons[0].onClick();
        expect(store.getOrder()).toBe(order);
        expect(navigated).toEqual(["TicketScreen"]);
        expect(notifications[0].closed).toBe(true);
        store.webrtc.broadcast(DONE);
        await waitUntil(() => relayed.length === 2);
        expect(relayed.map(({ message }) => message)).toEqual([
            { type: "snooze", orderId: order.id },
            DONE,
        ]);
    });
});
