import { describe, expect, test } from "@odoo/hoot";
import {
    describeLoaded,
    findMissingRecords,
    productBarcodeSearch,
} from "@point_of_sale/app/storage_next/flows/records";

describe.current.tags("headless");

const link = (name, relation, type = "many2one") => ({ name, relation, type });
const RELATIONS = {
    "pos.order.line": {
        product_id: link("product_id", "product.product"),
        order_id: link("order_id", "pos.order"),
        tax_ids: link("tax_ids", "account.tax", "many2many"),
    },
    "product.product": { product_tmpl_id: link("product_tmpl_id", "product.template") },
    "product.template": {
        name: { name: "name", type: "char" },
        product_variant_ids: link("product_variant_ids", "product.product", "one2many"),
    },
    "product.pricelist.item": {
        product_tmpl_id: link("product_tmpl_id", "product.template"),
        product_id: link("product_id", "product.product"),
    },
    "product.uom": { product_id: link("product_id", "product.product") },
    "res.partner": {
        parent_id: link("parent_id", "res.partner"),
        property_product_pricelist: link("property_product_pricelist", "product.pricelist"),
    },
};
const OPTS = {
    prohibitedAutoLoadedModels: ["account.tax"],
    prohibitedAutoLoadedFields: { "res.partner": ["property_product_pricelist"] },
};
const MODELS = [...Object.keys(RELATIONS), "pos.order", "account.tax", "product.pricelist"];

/** Runs the flow on a local database (records by model), with these records in memory */
async function findIn(database, recordMap, memory = {}, search = []) {
    const requests = [];
    const found = await findMissingRecords(recordMap, {
        models: Object.fromEntries(
            MODELS.map((model) => [
                model,
                { get: (id) => (memory[model] || []).find((record) => record.id === id) },
            ])
        ),
        relations: RELATIONS,
        opts: OPTS,
        search,
        find: async (asked) => {
            requests.push(asked.map(({ model, field, values }) => `${model} ${field} ${values}`));
            return asked.map(({ model, field, values }) =>
                (database[model] || []).filter((record) => values.includes(record[field]))
            );
        },
    });
    return { found, requests };
}

const VARIANT = { id: 10, product_tmpl_id: 1 };
const OTHER_VARIANT = { id: 11, product_tmpl_id: 1 };
const TEMPLATE = { id: 1, name: "Desk", product_variant_ids: [10, 11] };
const RULES = [
    { id: 5, product_tmpl_id: 1, product_id: false },
    { id: 6, product_tmpl_id: 1, product_id: 11 },
];
const DATABASE = {
    "product.product": [VARIANT, OTHER_VARIANT],
    "product.template": [TEMPLATE],
    "product.pricelist.item": [...RULES, { id: 7, product_tmpl_id: 2, product_id: false }],
};

test("a missing product comes with its template, its variants and its pricelist rules", async () => {
    const { found } = await findIn(DATABASE, {
        "pos.order.line": [
            { id: 100, product_id: 10 },
            { id: 101, product_id: 10 },
        ],
    });
    // Each record once, though rule 6 is found by its template and by its variant
    expect(found).toEqual({
        "product.product": [VARIANT, OTHER_VARIANT],
        "product.template": [TEMPLATE],
        "product.pricelist.item": RULES,
    });
});

test("nothing is read when nothing is missing", async () => {
    const line = { id: 100, product_id: 10, order_id: false };
    const { found, requests } = await findIn(
        DATABASE,
        { "pos.order.line": [line] },
        { "product.product": [VARIANT] }
    );
    expect(found).toEqual({});
    expect(requests).toEqual([]);
    // Nor when it is among the records given
    const given = await findIn(DATABASE, {
        "pos.order.line": [line],
        "product.product": [{ id: 10, product_tmpl_id: false }],
    });
    expect(given.requests).toEqual([]);
});

test("the orders, and the models and fields never loaded that way, are not looked for", async () => {
    const { requests } = await findIn(DATABASE, {
        "pos.order.line": [{ id: 100, order_id: 3, tax_ids: [4] }],
        "res.partner": [{ id: 1, parent_id: false, property_product_pricelist: 8 }],
    });
    expect(requests).toEqual([]);
});

test("a record the local database lacks is searched once", async () => {
    const { found, requests } = await findIn(
        { "res.partner": [{ id: 2, parent_id: 3 }] },
        { "res.partner": [{ id: 1, parent_id: 2 }] }
    );
    expect(found).toEqual({ "res.partner": [{ id: 2, parent_id: 3 }] });
    expect(requests).toEqual([["res.partner id 2"], ["res.partner id 3"]]);
});

test("a barcode is looked for as scanned, and without the zeros of a GS1 barcode", () => {
    expect(productBarcodeSearch("ABC")).toEqual([
        { model: "product.product", field: "barcode", values: ["ABC"] },
        { model: "product.uom", field: "barcode", values: ["ABC"] },
    ]);
    expect(productBarcodeSearch("08431673020125")[0].values).toEqual([
        "08431673020125",
        "8431673020125",
    ]);
});

test("the barcode of a packaging gives its product, with all it needs", async () => {
    const packaging = { id: 20, barcode: "PACK6", product_id: 10 };
    const { found } = await findIn(
        { ...DATABASE, "product.uom": [packaging] },
        {},
        {},
        productBarcodeSearch("PACK6")
    );
    expect(found).toEqual({
        "product.uom": [packaging],
        "product.product": [VARIANT, OTHER_VARIANT],
        "product.template": [TEMPLATE],
        "product.pricelist.item": RULES,
    });
});

test("records not loaded yet are seen as the models of the PoS", () => {
    const models = describeLoaded({ "product.product": [VARIANT] }, [
        "product.product",
        "product.template",
    ]);
    expect(models["product.product"].get(10)).toBe(VARIANT);
    expect(models["product.product"].get(11)).toBe(undefined);
    expect(models["product.template"].get(1)).toBe(undefined);
    expect(models["res.partner"]).toBe(undefined);
});
