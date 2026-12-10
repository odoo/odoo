import { test, expect, describe } from "@odoo/hoot";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { getFilledOrder } from "@point_of_sale/../tests/unit/utils";
import { setupPoSEnvForSelfOrder } from "../../utils";
import { onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";

definePosModels();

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
        onRpc("pos.order", "snooze_notification", () => true);
        const store = await setupPoSEnvForSelfOrder();
        const order = await getFilledOrder(store, { source: "mobile" }, true);
        const added = [];
        let closed = 0;
        patchWithCleanup(store.models, {
            connectNewData: () => ({ "pos.order": [order] }),
        });
        patchWithCleanup(store.deviceSync, {
            sound: { play() {}, stop() {} },
            notification: {
                add(message, options) {
                    added.push({ message, options });
                    return () => closed++;
                },
            },
        });

        await store.deviceSync.processDynamicRecords({});
        expect(added).toHaveLength(1);
        expect(added[0].options.sticky).toBe(true);

        added[0].options.onClose();
        expect(closed).toBe(1);
    });

    test("muted self orders notify without sound until unmuted", async () => {
        const store = await setupPoSEnvForSelfOrder();
        let order = await getFilledOrder(store, { source: "mobile" });
        let soundPlayed = 0;
        let notificationShown = 0;
        patchWithCleanup(store.models, {
            connectNewData: () => ({ "pos.order": [order] }),
        });
        patchWithCleanup(store.deviceSync, {
            sound: { play: () => soundPlayed++ },
            notification: { add: () => notificationShown++ },
        });

        store.deviceSync.toggleChannelSound("self_order");
        await store.deviceSync.processDynamicRecords({});
        expect(notificationShown).toBe(1);
        expect(soundPlayed).toBe(0);

        store.deviceSync.toggleChannelSound("self_order");
        order = await getFilledOrder(store, {
            source: "mobile",
            table_id: store.models["restaurant.table"].getFirst(),
        });
        await store.deviceSync.processDynamicRecords({});
        expect(notificationShown).toBe(2);
        expect(soundPlayed).toBe(1);
    });
});
