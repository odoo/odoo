import { describe, expect, test } from "@odoo/hoot";
import { patch } from "@web/core/utils/patch";
import { ProductSearch } from "@point_of_sale/app/storage_next/flows/search";

describe.current.tags("headless");

/** A storage whose searches answer when the test says, which records the words asked */
function fakeStorage() {
    const asked = [];
    const answers = {};
    return {
        asked,
        answer: (word, ids) => answers[word](ids),
        async request(type, { query }) {
            expect(type).toBe("search_products");
            asked.push(query);
            return new Promise((resolve) => (answers[query] = resolve));
        },
    };
}

/** Lets the pending promises run */
async function settle() {
    for (let i = 0; i < 5; i++) {
        await Promise.resolve();
    }
}

test("a word is asked once; what was shown stays until the worker answers", async () => {
    const storage = fakeStorage();
    const search = new ProductSearch({ storage: Promise.resolve(storage) });
    // Nothing shown before: the products as they are
    expect(search.results("caf")).toBe(null);
    expect(search.results("caf")).toBe(null);
    await settle();
    expect(storage.asked).toEqual(["caf"]);
    const version = search.state.version;
    storage.answer("caf", [3, 1]);
    await settle();
    expect(search.state.version).toBe(version + 1);
    expect(search.results("caf")).toEqual([3, 1]);
    // The next word: the products of "caf" stay until it is answered
    expect(search.results("cafe")).toEqual([3, 1]);
    await settle();
    storage.answer("cafe", [3]);
    await settle();
    expect(search.results("cafe")).toEqual([3]);
    expect(storage.asked).toEqual(["caf", "cafe"]);
});

test("a late answer for an older word is dropped", async () => {
    const storage = fakeStorage();
    const search = new ProductSearch({ storage: Promise.resolve(storage) });
    search.results("ca");
    await settle();
    search.results("caf");
    await settle();
    storage.answer("caf", [3]);
    await settle();
    storage.answer("ca", [3, 1, 2]);
    await settle();
    expect(search.results("caf")).toEqual([3]);
});

test("once no word is searched, the next word shows the products as they are meanwhile", async () => {
    const storage = fakeStorage();
    const search = new ProductSearch({ storage: Promise.resolve(storage) });
    search.results("caf");
    await settle();
    storage.answer("caf", [3]);
    await settle();
    search.clear();
    expect(search.results("the")).toBe(null);
});

test("changed products: the word is asked again, once the cache has written them", async () => {
    const storage = fakeStorage();
    const search = new ProductSearch({
        storage: Promise.resolve(storage),
        prepare: async () => expect.step("flush"),
    });
    search.results("caf");
    await settle();
    storage.answer("caf", [3]);
    await settle();
    expect.verifySteps(["flush"]);
    // e.g. the products found on the server, loaded in memory
    const version = search.state.version;
    search.markStale();
    expect(search.state.version).toBe(version + 1);
    expect(search.results("caf")).toEqual([3]);
    await settle();
    expect.verifySteps(["flush"]);
    storage.answer("caf", [3, 8]);
    await settle();
    expect(search.results("caf")).toEqual([3, 8]);
    expect(storage.asked).toEqual(["caf", "caf"]);
});

test("without storage, the PoS searches in memory", async () => {
    const search = new ProductSearch({ storage: Promise.resolve(null) });
    expect(search.results("caf")).toBe(null);
    await settle();
    expect(search.results("caf")).toBe(undefined);
});

test("a failed search is logged, and the PoS searches in memory from then on", async () => {
    patch(console, { warn: (message) => expect.step(message) });
    const storage = {
        request: async () => {
            throw new Error("worker stopped");
        },
    };
    const search = new ProductSearch({ storage: Promise.resolve(storage) });
    search.results("caf");
    await settle();
    expect.verifySteps([
        "[PoS storage: new] The product search failed, the PoS searches in memory:",
    ]);
    expect(search.results("caf")).toBe(undefined);
    expect(search.results("the")).toBe(undefined);
});

test("the PoS searches in memory while the cache is written, and if it lacks records", async () => {
    patch(console, { warn: (message) => expect.step(message) });
    const storage = fakeStorage();
    let ready = false;
    const search = new ProductSearch({
        storage: Promise.resolve(storage),
        isReady: () => ready,
        prepare: async () => {
            throw new Error("the local database lacks records");
        },
    });
    expect(search.results("caf")).toBe(undefined);
    await settle();
    expect.verifySteps([]);
    ready = true;
    expect(search.results("caf")).toBe(null);
    await settle();
    expect(search.results("caf")).toBe(undefined);
    expect(storage.asked).toEqual([]);
    expect.verifySteps(["[PoS storage: new] The product search failed, the PoS searches in memory:"]);
});
