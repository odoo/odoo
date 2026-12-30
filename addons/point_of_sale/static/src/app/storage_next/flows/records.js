/**
 * Flow of the records missing in memory: what records point to (the product of an order line,
 * the variants of a product...), or what is scanned, is looked for in the local database,
 * before the server is asked, and also offline.
 */
import { isServerModel } from "@point_of_sale/app/storage_next/flows/boot";

/**
 * Lists that are not followed: a pricelist would bring all its rules, and their products, i.e.
 * most of the catalog. The rules come with the product they are for (see POINTING_TO), those for
 * every product with the hot set.
 */
export const NOT_FOLLOWED = { "product.pricelist": ["item_ids"] };

/** The models of the catalog too big to be all in memory: the others are read whole */
export const PARTIAL_MODELS = [
    "product.pricelist.item",
    "product.uom",
    "product.template.attribute.line",
    "product.template.attribute.value",
    "product.combo",
    "product.combo.item",
    "product.product",
    "product.template",
];

/**
 * The records that point to a product, without the product listing them: they come with it, as
 * the server sends them. Without its pricelist rules, a product would have a wrong price.
 */
const POINTING_TO = {
    "product.template": [["product.pricelist.item", "product_tmpl_id"]],
    "product.product": [
        ["product.pricelist.item", "product_id"],
        ["product.uom", "product_id"],
    ],
};

/**
 * The server data the PoS starts with, from the local database: all of it, but for the catalog,
 * of which only the hot set is read (see listHotSet of worker/catalog.js), with what it needs.
 * The rest is read when the cashier needs it.
 *
 * @param {Object} params
 * @param {import("./boot").ServerCache} params.cache
 * @param {Promise<?Object>} params.storage see ServerCache.read
 * @param {Object} params.fields the models and their fields, as saved by the PoS
 *     (pos_data_params): the data is not loaded yet
 * @param {Object} params.opts see findMissingRecords
 * @param {number} params.limit how many products
 * @returns {Promise<Object<string, Object[]>>} records by model
 */
export async function readHotData({ cache, storage, fields, opts, limit }) {
    const inPart = new Set(PARTIAL_MODELS);
    const data = await cache.read(
        Object.fromEntries(Object.entries(fields || {}).filter(([model]) => !inPart.has(model))),
        storage
    );
    const client = await storage;
    if (!client || !cache.warm) {
        return data;
    }
    const hotSet = await client.request("list_hot_set", { limit });
    const relations = Object.fromEntries(
        Object.entries(fields).map(([model, params]) => [model, params.relations || {}])
    );
    const found = await findMissingRecords(data, {
        models: describeLoaded(data, Object.keys(relations)),
        relations,
        opts,
        find: (requests) => cache.find(requests, storage, relations),
        search: Object.entries(hotSet).map(([model, values]) => ({ model, field: "id", values })),
    });
    for (const [model, records] of Object.entries(found)) {
        data[model] = (data[model] || []).concat(records);
    }
    return data;
}

/**
 * The records missing in memory that the local database keeps, with those they need in turn.
 *
 * @param {Object<string, Object[]>} recordMap raw records by model, about to be loaded
 * @param {Object} params
 * @param {Object} params.models the models of the PoS (PosDataPlugin.models)
 * @param {Object} params.relations the fields of each model (PosDataPlugin.relations)
 * @param {Object} params.opts the models and fields never loaded that way
 *     (DataServiceOptions), as when the server is asked
 * @param {(requests: Object[]) => Promise<Object[][]>} params.find see ServerCache.find
 * @param {Object[]} [params.search=[]] other records to look for, as requests of find (e.g.
 *     the product of a barcode)
 * @returns {Promise<Object<string, Object[]>>} the records to load, by model
 */
export async function findMissingRecords(
    recordMap,
    { models, relations, opts, find, search = [] }
) {
    const found = {};
    // The ids that need no search: given, or searched already
    const seen = {};
    const see = (model, id) => (seen[model] ||= new Set()).add(id);
    for (const [model, records] of Object.entries(recordMap)) {
        records.forEach(({ id }) => see(model, id));
    }
    const isMissing = (model, id) => !models[model].get(id)?.id && !seen[model]?.has(id);

    /** The records these ones point to */
    const getLinks = (model, records) =>
        Object.values(relations[model] || {})
            .filter(
                ({ relation, name }) =>
                    relation &&
                    models[relation] &&
                    isServerModel(relation) &&
                    !NOT_FOLLOWED[model]?.includes(name) &&
                    !opts.prohibitedAutoLoadedModels.includes(relation) &&
                    !opts.prohibitedAutoLoadedFields[model]?.includes(name)
            )
            .map(({ relation, name }) => {
                const ids = records
                    .flatMap((record) => record[name])
                    .filter((id) => id && typeof id === "number" && isMissing(relation, id));
                ids.forEach((id) => see(relation, id));
                return { model: relation, field: "id", values: [...new Set(ids)] };
            });

    /** The records that point to these ones */
    const getPointing = (model, records) =>
        (POINTING_TO[model] || [])
            .filter(([pointing]) => models[pointing])
            .map(([pointing, field]) => ({
                model: pointing,
                field,
                values: records.map(({ id }) => id),
            }));

    let requests = [
        ...search,
        ...Object.entries(recordMap).flatMap(([model, records]) => getLinks(model, records)),
    ];
    while ((requests = requests.filter(({ values }) => values.length)).length) {
        const answers = await find(requests);
        const batch = {};
        requests.forEach(({ model, field }, index) => {
            for (const record of answers[index]) {
                // Found by its id: seen when it was asked
                if (field === "id" || isMissing(model, record.id)) {
                    see(model, record.id);
                    (batch[model] ||= []).push(record);
                }
            }
        });
        for (const [model, records] of Object.entries(batch)) {
            found[model] = (found[model] || []).concat(records);
        }
        requests = Object.entries(batch).flatMap(([model, records]) => [
            ...getLinks(model, records),
            ...getPointing(model, records),
        ]);
    }
    return found;
}

/**
 * Records not loaded in memory yet, seen as the models of the PoS (see findMissingRecords).
 *
 * @param {Object<string, Object[]>} data raw records by model
 * @param {string[]} models the models that can be loaded
 * @returns {Object<string, { get: (id: number) => ?Object }>}
 */
export function describeLoaded(data, models) {
    const describe = (model) => {
        // Only the models asked for are gone through
        let byId;
        return {
            get(id) {
                byId ||= new Map((data[model] || []).map((record) => [record.id, record]));
                return byId.get(id);
            },
        };
    };
    return Object.fromEntries(models.map((model) => [model, describe(model)]));
}

/**
 * What to look for when a barcode is scanned: a product, by its barcode or the one of its
 * packaging.
 *
 * @param {string} barcode as scanned
 * @returns {Object[]} the requests (see ServerCache.find)
 */
export function productBarcodeSearch(barcode) {
    // A GS1 barcode is padded with zeros, the one of the product may not be: both are looked
    // for, as ProductScreen does
    const values = /^0\d+$/.test(barcode) ? [barcode, String(parseInt(barcode, 10))] : [barcode];
    return ["product.product", "product.uom"].map((model) => ({
        model,
        field: "barcode",
        values,
    }));
}
