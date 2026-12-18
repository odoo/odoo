import { test, expect, describe } from "@odoo/hoot";
import { waitUntil } from "@odoo/hoot-dom";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { getFilledOrder } from "@point_of_sale/../tests/unit/utils";
import { hearFrom } from "@point_of_sale/../tests/unit/webrtc/webrtc_test_utils";
import { configChannel } from "@point_of_sale/app/webrtc/networks/config/webrtc_config_utils";
import { waitForChannels } from "@bus/../tests/bus_test_helpers";
import { setupPoSEnvForSelfOrder } from "../../utils";
import { onRpc } from "@web/../tests/web_test_helpers";
import { omit } from "@web/core/utils/objects";
import { patch } from "@web/core/utils/patch";

definePosModels();
describe.current.tags("desktop");

// Relayed after the checked messages: once it is, they would have been.
const DONE = { type: "log", text: "Done" };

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

    test("notifies the POS cashier when a new self order arrives, and opens it from the notification", async () => {
        // Requests to relay, without the (random) `messageId` of the message.
        const relayed = [];
        onRpc("/pos/webrtc/config/relay", async (request) => {
            const { params } = await request.json();
            const { sender, message, exclude } = params;
            relayed.push({ sender, message: omit(message, "messageId"), exclude });
            return true;
        });
        const store = await setupPoSEnvForSelfOrder();
        // Another device is heard from: the messages are relayed to it. "0" is smaller than
        // any id, so this device doesn't try to connect to it.
        await waitForChannels([configChannel(odoo.pos_config_id)]);
        await hearFrom(store.configNetwork, "0");
        const order = await getFilledOrder(store, { source: "mobile" }, true);
        // The server sends `order`; closing a notification calls its `onClose`, like the real service.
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
        const navigated = [];
        patch(store, { navigate: (page) => navigated.push(page) });

        await store.deviceSync.processDynamicRecords({});
        expect(notifications).toHaveLength(1);
        expect(notifications[0].options.sticky).toBe(true);

        // Opened from its button: closed, and snoozed on the other devices.
        notifications[0].options.buttons[0].onClick();
        expect(store.getOrder()).toBe(order);
        expect(navigated).toEqual(["TicketScreen"]);
        expect(notifications[0].closed).toBe(true);
        store.configNetwork.broadcast(DONE);
        await waitUntil(() => relayed.length === 2);
        // Not connected over WebRTC: relayed to every device, once.
        expect(relayed).toEqual([
            {
                sender: store.configNetwork.id,
                message: { type: "snooze", orderId: order.id },
                exclude: [],
            },
            { sender: store.configNetwork.id, message: DONE, exclude: [] },
        ]);
    });
});
