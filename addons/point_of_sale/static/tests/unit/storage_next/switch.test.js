import { afterEach, beforeEach, describe, expect, test } from "@odoo/hoot";
import { patch } from "@web/core/utils/patch";
import { createNotMigratedStore } from "@point_of_sale/app/storage_next/switch";
import { notMigrated, resetNotMigrated } from "@point_of_sale/app/storage_next/not_migrated";

describe.current.tags("headless");

beforeEach(() => {
    // Every report becomes a step: its flow and its detail
    patch(console, {
        warn: (message) => expect.step(message.replace(/^%c\[PoS storage: new\]%c /, "")),
    });
});
afterEach(() => resetNotMigrated());

const isOrderModel = (model) => ["pos.order", "pos.order.line", "pos.payment"].includes(model);

test("a flow is reported once, with its first detail", () => {
    notMigrated("orders", "first");
    notMigrated("orders", "second");
    notMigrated("boot");
    expect.verifySteps([
        'Flow "orders" is not migrated: first',
        'Flow "boot" is not migrated: nothing is stored locally',
    ]);
});

test("the empty store answers as the legacy store, without storing", async () => {
    const store = createNotMigratedStore(isOrderModel);
    expect(store.dbStores).toEqual([]);
    expect(store.activeTransactions.size).toBe(0);
    expect(await store.create("pos.order", [{ uuid: "a" }])).toBe(true);
    expect(await store.delete("pos.order", ["a"])).toBe(true);
    // Nothing was stored: reading finds nothing
    expect(await store.readAll(["pos.order"])).toEqual({});
    expect(await store.readAllExceptStores(["res.partner"])).toEqual({});
    expect(await store.reset()).toBe(true);
    expect.verifySteps([
        'Flow "orders" is not migrated: pos.order records are not stored locally',
        'Flow "boot" is not migrated: the local cache is not read, the PoS only starts online',
    ]);
});

test("the empty store reports the flow of each model it absorbs", async () => {
    const store = createNotMigratedStore(isOrderModel);
    // Empty calls report nothing
    await store.create("pos.order", []);
    await store.delete("res.partner", []);
    expect.verifySteps([]);

    await store.create("pos.order.line", [{ uuid: "l1" }]);
    await store.create("product.product", [{ id: 1 }]);
    await store.delete("res.partner", [7]);
    expect.verifySteps([
        'Flow "orders" is not migrated: pos.order.line records are not stored locally',
        'Flow "boot" is not migrated: product.product records are not stored locally',
    ]);
});
