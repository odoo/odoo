/**
 * Flow of the orders: the records created by the register (orders, their lines and
 * payments...) are kept in the local database until the server has them.
 *
 * 3-1: their tables, built from the fields the server announces.
 */

/**
 * The models of the records created by the register, and their key: an uuid is given when
 * the record is created, before the server gives it an id (the PoS adds it to
 * product.attribute.custom.value too).
 */
export const ORDER_MODELS = [
    { name: "pos.order", key: "uuid" },
    { name: "pos.order.line", key: "uuid" },
    { name: "pos.payment", key: "uuid" },
    { name: "product.attribute.custom.value", key: "uuid" },
    { name: "pos.prep.order", key: "uuid" },
    { name: "pos.prep.line", key: "uuid" },
];

/**
 * Column of the state of the interface of a record (record.uiState: selected line, screen,
 * what was already sent to the kitchen...), which the server never gets. Two underscores:
 * never the name of an Odoo field.
 */
export const UI_STATE_COLUMN = "__ui_state";

/**
 * The tables of the order models, as sync_models expects them.
 *
 * @param {Object<string, Object<string, { type: string }>>} relations the fields of each
 *     model, as announced by the server (PosDataPlugin.relations)
 * @returns {{ name: string, key: "id"|"uuid", fields: Object<string, { type: string }> }[]}
 *     the models the server sent, others (module not installed) are left out
 */
export function getOrderModels(relations) {
    return ORDER_MODELS.filter(({ name }) => relations[name]).map(({ name, key }) => ({
        name,
        key,
        fields: {
            // Only the type is needed to build a column
            ...Object.fromEntries(
                Object.entries(relations[name]).map(([field, { type }]) => [field, { type }])
            ),
            [UI_STATE_COLUMN]: { type: "text" },
        },
    }));
}

/**
 * Creates the tables of the order models, or adds the columns of their new fields.
 *
 * @param {import("../client/storage_client").StorageClient} storage
 * @param {Object} relations see getOrderModels
 * @returns {Promise<{ table: string, created: boolean, added: string[] }[]>}
 */
export function prepareOrderTables(storage, relations) {
    return storage.request("sync_models", { models: getOrderModels(relations) });
}
