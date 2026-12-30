import { describe, expect, test } from "@odoo/hoot";
import { tick } from "@odoo/hoot-mock";
import { patch } from "@web/core/utils/patch";
import {
    createPartnerPages,
    createPartnerSearch,
    createProductSearch,
    MAX_PARTNERS,
    partnerQuery,
} from "@point_of_sale/app/storage_next/flows/search";

describe.current.tags("headless");

/** The query of a word, without what the screen shows */
const word = (text) => ({ word: text });

/** A storage whose searches answer when the test says, which records the words asked */
function fakeStorage() {
    const asked = [];
    const answers = {};
    return {
        asked,
        answer: (query, ids) => answers[query]({ ids, shown: ids.slice(0, 1) }),
        async request(type, { query }) {
            expect(type).toBe("search_products");
            asked.push(query);
            return new Promise((resolve) => (answers[query] = resolve));
        },
    };
}

/** Nothing to load: every product is in memory */
const load = async () => {};

/** Lets the pending promises run */
async function settle() {
    for (let i = 0; i < 10; i++) {
        await Promise.resolve();
    }
}

test("a word is asked once; what was shown stays until the worker answers", async () => {
    const storage = fakeStorage();
    const search = createProductSearch({ storage: Promise.resolve(storage), load });
    // Nothing shown before: the products as they are
    expect(search.results(word("caf"))).toBe(null);
    expect(search.results(word("caf"))).toBe(null);
    await settle();
    expect(storage.asked).toEqual(["caf"]);
    const version = search.state.version;
    storage.answer("caf", [3, 1]);
    await settle();
    expect(search.state.version).toBe(version + 1);
    expect(search.results(word("caf"))).toEqual([3, 1]);
    // The next word: the products of "caf" stay until it is answered
    expect(search.results(word("cafe"))).toEqual([3, 1]);
    await settle();
    storage.answer("cafe", [3]);
    await settle();
    expect(search.results(word("cafe"))).toEqual([3]);
    expect(storage.asked).toEqual(["caf", "cafe"]);
});

test("a late answer for an older word is dropped", async () => {
    const storage = fakeStorage();
    const search = createProductSearch({ storage: Promise.resolve(storage), load });
    search.results(word("ca"));
    await settle();
    search.results(word("caf"));
    await settle();
    storage.answer("caf", [3]);
    await settle();
    storage.answer("ca", [3, 1, 2]);
    await settle();
    expect(search.results(word("caf"))).toEqual([3]);
});

test("once no word is searched, the next word shows the products as they are meanwhile", async () => {
    const storage = fakeStorage();
    const search = createProductSearch({ storage: Promise.resolve(storage), load });
    search.results(word("caf"));
    await settle();
    storage.answer("caf", [3]);
    await settle();
    search.clear();
    expect(search.results(word("the"))).toBe(null);
});

test("changed products: the word is asked again, once the cache has written them", async () => {
    const storage = fakeStorage();
    const search = createProductSearch({
        storage: Promise.resolve(storage),
        load,
        prepare: async () => expect.step("flush"),
    });
    search.results(word("caf"));
    await settle();
    storage.answer("caf", [3]);
    await settle();
    expect.verifySteps(["flush"]);
    // e.g. the products found on the server, loaded in memory
    const version = search.state.version;
    search.markStale();
    expect(search.state.version).toBe(version + 1);
    expect(search.results(word("caf"))).toEqual([3]);
    await settle();
    expect.verifySteps(["flush"]);
    storage.answer("caf", [3, 8]);
    await settle();
    expect(search.results(word("caf"))).toEqual([3, 8]);
    expect(storage.asked).toEqual(["caf", "caf"]);
});

test("without storage, the PoS searches in memory", async () => {
    const search = createProductSearch({ storage: Promise.resolve(null), load });
    expect(search.results(word("caf"))).toBe(null);
    await settle();
    expect(search.results(word("caf"))).toBe(undefined);
});

test("a failed search is logged, and the PoS searches in memory from then on", async () => {
    patch(console, { warn: (message) => expect.step(message) });
    const storage = {
        request: async () => {
            throw new Error("worker stopped");
        },
    };
    const search = createProductSearch({ storage: Promise.resolve(storage), load });
    search.results(word("caf"));
    await settle();
    expect.verifySteps(["[PoS storage: new] A search failed, the PoS searches in memory:"]);
    expect(search.results(word("caf"))).toBe(undefined);
    expect(search.results(word("the"))).toBe(undefined);
});

test("the products shown are loaded before the screen gets them", async () => {
    const asked = [];
    const search = createProductSearch({
        storage: Promise.resolve({
            request: async (type, query) => {
                asked.push(query);
                return { ids: [3, 1, 2], shown: [3, 1] };
            },
        }),
        load: async (ids) => {
            expect.step(`read ${ids}`);
            return () => expect.step(`load ${ids}`);
        },
    });
    const query = { word: "caf", limit: 2, categories: [4] };
    search.results(query);
    await settle();
    expect(asked).toEqual([{ query: "caf", limit: 2, categories: [4] }]);
    expect.verifySteps(["read 3,1", "load 3,1"]);
    // All of them: the screen keeps those in memory
    expect(search.results(query)).toEqual([3, 1, 2]);
});

test("the query of the customer list, built as the list builds its pattern", () => {
    expect(partnerQuery("dupont", 1)).toEqual({
        pattern: "dupont",
        parts: ["dupont"],
        barcode: "dupont",
        limit: 50,
    });
    // A number: without its spaces, "+", "-" and brackets
    expect(partnerQuery("+32 (478) 12-34", 2)).toEqual({
        pattern: "324781234",
        parts: ["324781234"],
        barcode: "+32 (478) 12-34",
        limit: 100,
    });
    // "%" for anything, the other special characters as typed
    expect(partnerQuery("du%rue.", 1)).toEqual({
        pattern: "du.*rue\\.",
        parts: ["du", "rue."],
        barcode: "du%rue.",
        limit: 50,
    });
});

test("the customers found but not in memory are loaded from the rows of the worker", async () => {
    const inMemory = new Map([[7, { id: 7, name: "Élise" }]]);
    const storage = {
        async request(type, query) {
            expect(type).toBe("search_partners");
            expect(query.pattern).toBe("e");
            return {
                ids: [8, 7],
                rows: [
                    { id: 8, name: "Marc" },
                    { id: 7, name: "Élise" },
                ],
                more: true,
            };
        },
    };
    const search = createPartnerSearch({
        storage: Promise.resolve(storage),
        getRecord: (id) => inMemory.get(id),
        load: (rows) => {
            expect.step(rows.map((row) => row.id));
            rows.forEach((row) => inMemory.set(row.id, { ...row, loaded: true }));
        },
    });
    const query = partnerQuery("e", 1);
    expect(search.results(query)).toBe(null);
    await settle();
    expect.verifySteps([[8]]);
    const { partners, more } = search.results(query);
    expect(partners.map((p) => [p.id, Boolean(p.loaded)])).toEqual([
        [8, true],
        [7, false],
    ]);
    expect(more).toBe(true);
});

test("the PoS searches in memory while the cache is written, and if it lacks records", async () => {
    patch(console, { warn: (message) => expect.step(message) });
    const storage = fakeStorage();
    let ready = false;
    const search = createProductSearch({
        storage: Promise.resolve(storage),
        load,
        isReady: () => ready,
        prepare: async () => {
            throw new Error("the local database lacks records");
        },
    });
    expect(search.results(word("caf"))).toBe(undefined);
    await settle();
    expect.verifySteps([]);
    ready = true;
    expect(search.results(word("caf"))).toBe(null);
    await settle();
    expect(search.results(word("caf"))).toBe(undefined);
    expect(storage.asked).toEqual([]);
    expect.verifySteps(["[PoS storage: new] A search failed, the PoS searches in memory:"]);
});

test("the customer list is sorted by name, only the customers shown are loaded", async () => {
    const memory = new Map([[1, { id: 1, name: "Zoe" }]]);
    const pages = createPartnerPages({
        storage: Promise.resolve({
            async request(type, payload) {
                expect.step(`${type} ${payload.limit}`);
                return [
                    { id: 1, name: "Zoe" },
                    { id: 5, name: null },
                    { id: 2, name: "Élise" },
                    { id: 4, name: "charles" },
                    { id: 3, name: "Elise" },
                ];
            },
        }),
        getRecord: (id) => memory.get(id),
        load: async (ids) => {
            expect.step(`load ${ids}`);
            ids.forEach((id) => memory.set(id, { id }));
        },
    });
    expect(pages.results({ limit: 2 })).toBe(null);
    await tick();
    let result = pages.results({ limit: 2 });
    expect(result.partners.map(({ id }) => id)).toEqual([4, 3]);
    expect(result.ids).toEqual([4, 3, 2, 1, 5]);
    expect.verifySteps([`list_partners ${MAX_PARTNERS}`, "load 4,3"]);

    // More of them: the page before stays meanwhile, only the others are loaded
    expect(pages.results({ limit: 4 }).partners).toHaveLength(2);
    await tick();
    result = pages.results({ limit: 4 });
    expect(result.partners.map(({ id }) => id)).toEqual([4, 3, 2, 1]);
    expect.verifySteps([`list_partners ${MAX_PARTNERS}`, "load 2"]);
});
