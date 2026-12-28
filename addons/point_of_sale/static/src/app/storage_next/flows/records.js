/**
 * Flow of the records missing in memory: what records point to (the product of an order line,
 * the variants of a product...) is looked for in the local database, before the server is
 * asked, and also offline.
 */
import { isServerModel } from "@point_of_sale/app/storage_next/flows/boot";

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
 * The records missing in memory that the local database keeps, with those they need in turn.
 *
 * @param {Object<string, Object[]>} recordMap raw records by model, about to be loaded
 * @param {Object} params
 * @param {Object} params.models the models of the PoS (PosDataPlugin.models)
 * @param {Object} params.relations the fields of each model (PosDataPlugin.relations)
 * @param {Object} params.opts the models and fields never loaded that way
 *     (DataServiceOptions), as when the server is asked
 * @param {(requests: Object[]) => Promise<Object[][]>} params.find see ServerCache.find
 * @returns {Promise<Object<string, Object[]>>} the records to load, by model
 */
export async function findMissingRecords(recordMap, { models, relations, opts, find }) {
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

    let requests = Object.entries(recordMap).flatMap(([model, records]) =>
        getLinks(model, records)
    );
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
