import { beforeEach, describe, expect, test } from "@odoo/hoot";
import { patch } from "@web/core/utils/patch";
import { advanceTime } from "@odoo/hoot-mock";
import {
    BOOT_STORAGE_TIMEOUT,
    createEmptyStore,
    waitStorageAtStart,
} from "@point_of_sale/app/storage_next/switch";

describe.current.tags("headless");

beforeEach(() => {
    // Every warning becomes a step
    patch(console, {
        warn: (message) => expect.step(message.replace(/^%c\[PoS storage: new\]%c /, "")),
    });
});

const isOrderModel = (model) => ["pos.order", "pos.order.line", "pos.payment"].includes(model);

test("the empty store answers as the legacy store, without storing", async () => {
    const store = createEmptyStore(isOrderModel, () => {});
    expect(store.dbStores).toEqual([]);
    expect(store.activeTransactions.size).toBe(0);
    expect(await store.create("res.partner", [{ id: 1 }])).toBe(true);
    // Nothing was stored: reading finds nothing
    expect(await store.readAll(["pos.order"])).toEqual({});
    expect(await store.readAllExceptStores(["res.partner"])).toEqual({});
    expect(await store.reset()).toBe(true);
});

test("the empty store hands the server deletes to the cache (flows/boot.js)", async () => {
    const store = createEmptyStore(isOrderModel, (model, keys) => expect.step(`${model} ${keys}`));
    expect(await store.delete("res.partner", [7, 8])).toBe(true);
    // The orders: deleted by flows/orders.js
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
