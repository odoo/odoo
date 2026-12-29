import { beforeEach, describe, expect, test } from "@odoo/hoot";
import { patch } from "@web/core/utils/patch";
import { advanceTime } from "@odoo/hoot-mock";
import {
    BOOT_STORAGE_TIMEOUT,
    createEmptyStore,
    waitStorageAtStart,
} from "@point_of_sale/app/storage_next/switch";
import { PosStore } from "@point_of_sale/app/services/pos_store";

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

/** The product search of the store, in "new" mode, with the results the worker gave */
function searchInStore(results, products) {
    patch(odoo, { storage_engine: "new" });
    const store = {
        data: { productSearch: { results: ({ word }) => results(word) } },
        shownProductsParams: {},
        localProducts: products.filter(({ id }) => typeof id !== "number"),
    };
    return PosStore.prototype.getProductsBySearchWord.call(store, "Café", products);
}

const PRODUCTS = [
    { id: 1, searchString: "the cafe", normalizedName: "the cafe" },
    { id: 2, searchString: "cafe", normalizedName: "cafe" },
    { id: 3, searchString: "lait", normalizedName: "lait" },
];

test("the products of a word, in the order of the worker, among those given", () => {
    const words = [];
    const found = searchInStore(
        (word) => {
            words.push(word);
            return [2, 3, 1, 9];
        },
        PRODUCTS.slice(0, 2)
    );
    // Normalized as the PoS normalizes the text; 3 and 9 are not among those given
    expect(words).toEqual(["cafe"]);
    expect(found.map((p) => p.id)).toEqual([2, 1]);
});

test("a product created in memory only is found too, first", () => {
    const event = { id: "dummy_1", searchString: "cafe concert", normalizedName: "cafe concert" };
    const other = { id: "dummy_2", searchString: "the", normalizedName: "the" };
    const found = searchInStore(() => [2], [...PRODUCTS, event, other]);
    expect(found.map((p) => p.id)).toEqual(["dummy_1", 2]);
});

test("while the worker answers the first word, the products are shown as they are", () => {
    expect(searchInStore(() => null, PRODUCTS).map((p) => p.id)).toEqual([1, 2, 3]);
});

test("without the search of the worker, the PoS searches in memory", () => {
    const found = searchInStore(() => undefined, PRODUCTS);
    expect(found.map((p) => p.id)).toEqual([2, 1]);
});
