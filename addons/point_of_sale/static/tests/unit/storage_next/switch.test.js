import { afterEach, beforeEach, describe, expect, test } from "@odoo/hoot";
import { patch } from "@web/core/utils/patch";
import { advanceTime } from "@odoo/hoot-mock";
import {
    BOOT_STORAGE_TIMEOUT,
    createNotMigratedStore,
    waitStorageAtStart,
} from "@point_of_sale/app/storage_next/switch";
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
    expect(await store.create("res.partner", [{ id: 1 }])).toBe(true);
    expect(await store.delete("res.partner", [1])).toBe(true);
    // Nothing was stored: reading finds nothing
    expect(await store.readAll(["pos.order"])).toEqual({});
    expect(await store.readAllExceptStores(["res.partner"])).toEqual({});
    expect(await store.reset()).toBe(true);
    expect.verifySteps(['Flow "boot" is not migrated: res.partner records are not stored locally']);
});

test("the empty store reports the server data, not the orders (flows/orders.js)", async () => {
    const store = createNotMigratedStore(isOrderModel);
    // Empty calls report nothing
    await store.create("pos.order", []);
    await store.delete("res.partner", []);
    expect.verifySteps([]);

    await store.create("pos.order.line", [{ uuid: "l1" }]);
    await store.delete("pos.order", ["a"]);
    expect.verifySteps([]);
    await store.create("product.product", [{ id: 1 }]);
    await store.delete("res.partner", [7]);
    expect.verifySteps([
        'Flow "boot" is not migrated: product.product records are not stored locally',
    ]);
});

test("the empty store hands the server deletes to the cache (flows/boot.js)", async () => {
    const store = createNotMigratedStore(isOrderModel, (model, keys) =>
        expect.step(`${model} ${keys}`)
    );
    await store.delete("res.partner", [7, 8]);
    await store.delete("pos.order", ["a"]);
    await store.delete("res.partner", []);
    expect.verifySteps(["res.partner 7,8"]);
});

test("the start waits for the storage, but not more than BOOT_STORAGE_TIMEOUT", async () => {
    const client = { name: "client" };
    expect(await waitStorageAtStart(Promise.resolve(client))).toBe(client);
    expect(await waitStorageAtStart(Promise.resolve(null))).toBe(null);
    expect.verifySteps([]);

    // A worker that hangs: the PoS starts without its local data
    const result = waitStorageAtStart(new Promise(() => {}));
    await advanceTime(BOOT_STORAGE_TIMEOUT);
    expect(await result).toBe(null);
    expect.verifySteps([
        "[PoS storage: new] The local storage did not start in 10000 ms: the PoS starts without its local data",
    ]);
});
