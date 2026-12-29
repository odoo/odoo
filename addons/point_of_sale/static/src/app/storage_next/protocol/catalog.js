/**
 * The models of the catalog, which the worker keeps whole in the local database (see
 * worker/download.js), as pos.session lists them (_load_pos_catalog_models).
 *
 * In the order they are downloaded: a product last. Its price rules and packagings point to it,
 * it does not list them: once it is there, so are they, or it would have a wrong price without
 * any error.
 *
 * Loaded by the page as an Odoo module and by the worker as a native ES module: nothing in
 * protocol/ imports anything out of this folder.
 */
export const CATALOG_MODELS = [
    "account.tax",
    "product.attribute",
    "product.pricelist",
    "product.pricelist.item",
    "product.uom",
    "product.combo",
    "product.combo.item",
    "product.template.attribute.line",
    "product.template.attribute.value",
    "product.product",
    "product.template",
];
