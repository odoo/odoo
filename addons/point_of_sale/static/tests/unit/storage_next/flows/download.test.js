import { describe, expect, test } from "@odoo/hoot";
import { patch } from "@web/core/utils/patch";
import { CatalogDownload } from "@point_of_sale/app/storage_next/flows/download";

describe.current.tags("headless");

/**
 * A download with these records in memory (ids by model) and in the local database (rows by
 * model); `download` plays the worker, which tells its changes through `notify`
 */
function makeDownload({ memory = {}, rows = {}, download }) {
    const loaded = [];
    let notify;
    const storage = {
        on: (op, handler) => (notify = handler),
        request: async (op, params) => {
            expect(op).toBe("download_catalog");
            return download((changes) => notify(changes), params);
        },
    };
    const catalog = new CatalogDownload({
        storage: Promise.resolve(storage),
        cache: {
            prepareTables: async () => expect.step("tables"),
            flush: async () => expect.step("flush"),
            find: async (requests) =>
                requests.map(({ model, values }) =>
                    rows[model].filter(({ id }) => values.includes(id))
                ),
        },
        models: Object.fromEntries(
            Object.entries(memory).map(([model, ids]) => [
                model,
                { get: (id) => (ids.includes(id) ? { id } : undefined) },
            ])
        ),
        getRelations: () => ({ "product.template": { extra: { type: "json" } } }),
        load: async (records) => loaded.push(records),
        remove: (model, ids) => expect.step(`remove ${model} ${ids}`),
        onChange: () => expect.step("changed"),
    });
    return { loaded, run: () => catalog.run({ sessionId: 1, context: { lang: "fr_BE" } }) };
}

test("what the page has to write goes first, then the worker downloads", async () => {
    const { run } = makeDownload({
        download: async (notify, { sessionId, context, jsonFields }) => {
            expect.step("download");
            expect([sessionId, context]).toEqual([1, { lang: "fr_BE" }]);
            expect(jsonFields["product.template"]).toEqual(["extra"]);
            return { written: 0, withdrawn: 0, deleted: 0 };
        },
    });
    expect(await run()).toEqual({ written: 0, withdrawn: 0, deleted: 0 });
    // Nothing changed: the screen is left alone
    expect.verifySteps(["tables", "flush", "download"]);
});

test("the changes of what is in memory are loaded, not the rest", async () => {
    const template = { id: 1 };
    const rules = [
        { id: 10, product_tmpl_id: 1 },
        { id: 11, product_tmpl_id: 2 },
        { id: 12, product_id: 5 },
        { id: 13, product_tmpl_id: false, product_id: false },
    ];
    const { run, loaded } = makeDownload({
        memory: {
            "product.template": [1, 3],
            "product.product": [5],
            "product.pricelist.item": [20],
        },
        rows: {
            "product.template": [template, { id: 2 }, { id: 3, available_in_pos: false }],
            "product.pricelist.item": rules,
        },
        download: async (notify) => {
            notify({
                changed: {},
                withdrawn: { "product.template": [3, 4], "account.tax": [1] },
                deleted: { "product.pricelist.item": [20, 21] },
            });
            notify({
                changed: {
                    "product.pricelist.item": [10, 11, 12, 13],
                    "product.template": [1, 2],
                },
                withdrawn: {},
                deleted: {},
            });
            return { written: 6, withdrawn: 3, deleted: 2 };
        },
    });
    await run();
    expect(loaded).toEqual([
        { "product.template": [{ id: 3, available_in_pos: false }] },
        {
            // Of a product in memory, or for every product
            "product.pricelist.item": [rules[0], rules[2], rules[3]],
            "product.template": [template],
        },
    ]);
    expect.verifySteps(["tables", "flush", "remove product.pricelist.item 20", "changed"]);
});

test("a download that fails is logged, never thrown", async () => {
    patch(console, { warn: (message) => expect.step(message) });
    const { run } = makeDownload({
        download: async () => {
            throw new Error("offline");
        },
    });
    expect(await run()).toBe(null);
    expect.verifySteps([
        "tables",
        "flush",
        "[PoS storage: new] The catalog could not be downloaded:",
    ]);
});
