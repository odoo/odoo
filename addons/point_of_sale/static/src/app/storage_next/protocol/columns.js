/**
 * Column of the values a server record has out of the fields of its model, as one JSON object:
 * the server adds them for the PoS (_archived_combinations of a product, whether a product is a
 * special one...), without announcing them. Two underscores: never the name of an Odoo field.
 *
 * Loaded by the page as an Odoo module and by the worker as a native ES module: nothing in
 * protocol/ imports anything out of this folder.
 */
export const EXTRA_COLUMN = "__extra";
