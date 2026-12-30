// @odoo-module ignore
/**
 * The products of a category, as the product screen lists them: found and sorted in the local
 * database, also those that are not in memory.
 *
 * A product keeps its categories as a list ("[3,7]"), which cannot be indexed: a table of
 * links is kept beside, and another of the products in the order the screen shows them, so that
 * the first ones are found without sorting the catalog. Both are written in the transaction of
 * each write (see writeIndexedRecords in search.js).
 */
import { EXTRA_COLUMN } from "../protocol/columns.js";
import { StorageError } from "../protocol/errors.js";
import { normalize } from "../web/normalize.js";

/** The condition of the special products (tip, service fee...): the one of their index too */
export const IS_SPECIAL = `json_extract("${EXTRA_COLUMN}", '$._is_pos_special_product') = 1`;

/**
 * The tables of links and of the order, at SCHEMA_VERSION (see schema.js). Their names must not
 * be the one of the table of a model (product_category: product.category).
 */
export const CATALOG_TABLES = [
    `CREATE TABLE pos_category_products (
        category_id INTEGER,
        product_id INTEGER,
        PRIMARY KEY (category_id, product_id)
    ) WITHOUT ROWID`,
    "CREATE INDEX pos_category_products_product ON pos_category_products (product_id)",
    // As compareProductsByFavoriteAndSequence: the favorites (0), the sequence, the name
    `CREATE TABLE pos_product_order (
        favorite INTEGER,
        sequence INTEGER,
        name TEXT,
        product_id INTEGER,
        PRIMARY KEY (favorite, sequence, name, product_id)
    ) WITHOUT ROWID`,
    "CREATE UNIQUE INDEX pos_product_order_product ON pos_product_order (product_id)",
];

/**
 * Takes the links and the place of a deleted product out, once the table of the products exists.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 */
export function followDeletedProducts(db) {
    db.exec(`
        CREATE TRIGGER IF NOT EXISTS pos_category_products_delete AFTER DELETE ON product_template
        BEGIN
            DELETE FROM pos_category_products WHERE product_id = old.id;
            DELETE FROM pos_product_order WHERE product_id = old.id;
        END;
    `);
}

/**
 * Links these products to their categories, and places them among the others, again.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Object[]} templates rows of the table of the products, with an integer id
 */
export function placeProducts(db, templates) {
    if (!templates.length) {
        return;
    }
    // Prepared once: a big catalog is written at once
    const unlink = db.prepare("DELETE FROM pos_category_products WHERE product_id = ?");
    const link = db.prepare(
        "INSERT OR IGNORE INTO pos_category_products (category_id, product_id) VALUES (?, ?)"
    );
    const displace = db.prepare("DELETE FROM pos_product_order WHERE product_id = ?");
    const place = db.prepare(
        "INSERT INTO pos_product_order (favorite, sequence, name, product_id) VALUES (?, ?, ?, ?)"
    );
    try {
        for (const { id, pos_categ_ids, is_favorite, pos_sequence, name } of templates) {
            displace.bind([id]).stepReset();
            place
                .bind([is_favorite === 1 ? 0 : 1, pos_sequence || 0, normalize(name || ""), id])
                .stepReset();
            unlink.bind([id]).stepReset();
            for (const categoryId of pos_categ_ids ? JSON.parse(pos_categ_ids) : []) {
                link.bind([categoryId, id]).stepReset();
            }
        }
    } finally {
        [unlink, link, displace, place].forEach((statement) => statement.finalize());
    }
}

/** The condition of the products `t` linked to one of the categories of a parameter (a list) */
const inCategories = (parameter) =>
    `t.id IN (SELECT product_id FROM pos_category_products
              WHERE category_id IN (SELECT value FROM json_each(${parameter})))`;

/**
 * The condition of the products `t` the screen shows: ?1 the excluded ones, ?2 the only
 * categories of the register (empty: all of them), ?3 the products shown whatever their
 * categories. The categories are looked at product by product: those of a register hold most
 * of the catalog, and only the first products are read.
 */
const IS_SHOWN = `t.active = 1 AND t.available_in_pos = 1
    AND t.id NOT IN (SELECT value FROM json_each(?1))
    AND (json_array_length(?2) = 0
         OR EXISTS (SELECT 1 FROM pos_category_products
                    WHERE product_id = +t.id
                      AND category_id IN (SELECT value FROM json_each(?2)))
         OR t.id IN (SELECT value FROM json_each(?3)))`;

/**
 * The categories with at least a product: from one to the next through the index, as DISTINCT
 * would read every link, i.e. a row per product, each time a category is shown.
 */
const FILLED_CATEGORIES = `
    WITH RECURSIVE filled(id) AS (
        SELECT min(category_id) FROM pos_category_products
        UNION ALL
        SELECT (SELECT min(category_id) FROM pos_category_products WHERE category_id > filled.id)
        FROM filled WHERE filled.id IS NOT NULL
    )
    SELECT id FROM filled WHERE id IS NOT NULL`;

/**
 * The first products of a list that the screen shows (e.g. those of a word searched): those the
 * page needs in memory.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {number[]} ids in the order they are shown
 * @param {Object} params see listProducts
 * @param {number} params.limit
 * @param {?number[]} [params.categories] only the products of these; null: every product
 * @returns {number[]}
 */
export function firstShownProducts(
    db,
    ids,
    { limit, categories = null, excluded = [], available = [], special = [] }
) {
    return db.selectValues(
        `SELECT t.id FROM json_each(?5) j JOIN product_template t ON t.id = j.value
         WHERE ${IS_SHOWN} AND (?4 IS NULL OR ${inCategories("?4")})
         ORDER BY j.key LIMIT ?6`,
        [
            ...[excluded, available, special, categories, ids].map(
                (value) => value && JSON.stringify(value)
            ),
            limit,
        ]
    );
}

/**
 * What the PoS has in memory when it starts, and that no other record points to: the first
 * products as the product screen sorts them, every combo (the PoS suggests them), the special
 * products (tip, service fee...), and the price rules that are not those of a product.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Object} params
 * @param {number} params.limit how many products, without the combos and the special ones
 * @returns {Object<string, number[]>} ids by model; none for a model without table yet
 */
export function listHotSet(db, { limit }) {
    const has = (table, ...columns) => {
        const existing = db.selectValues("SELECT name FROM pragma_table_info(?)", [table]);
        return existing.length && columns.every((column) => existing.includes(column));
    };
    const templates = new Set();
    if (has("product_template", "type")) {
        const [{ ids, hidden }] = listProducts(db, { groups: [null], limit }).groups;
        const notShown = new Set(hidden);
        ids.filter((id) => !notShown.has(id)).forEach((id) => templates.add(id));
        db.selectValues(
            `SELECT id FROM product_template
             WHERE type = 'combo' AND active = 1 AND available_in_pos = 1`
        ).forEach((id) => templates.add(id));
    }
    return {
        "product.template": [...templates],
        "product.product": has("product_product", EXTRA_COLUMN)
            ? db.selectValues(`SELECT id FROM product_product WHERE ${IS_SPECIAL}`)
            : [],
        "product.pricelist.item": has("product_pricelist_item", "product_tmpl_id", "product_id")
            ? db.selectValues(
                  `SELECT id FROM product_pricelist_item
                   WHERE product_tmpl_id IS NULL AND product_id IS NULL ORDER BY rowid`
              )
            : [],
    };
}

/**
 * The first products of each group, sorted as compareProductsByFavoriteAndSequence: the
 * favorites, then by sequence, then by name (normalized: the page, which knows the language,
 * sorts them again).
 *
 * A product the screen does not show (archived, not available, excluded) is given too, as
 * hidden, but does not count in the limit: a module may show it all the same.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Object} params
 * @param {Array<?number[]>} params.groups the categories of each group; null: every product
 * @param {number} params.limit how many products shown at most, by group
 * @param {number[]} [params.excluded=[]] products never shown
 * @param {number[]} [params.available=[]] the only categories shown by the register; empty:
 *     all of them
 * @param {number[]} [params.special=[]] products shown whatever their categories
 * @returns {{ groups: Array<{ ids: number[], hidden: number[], more: boolean }>,
 *     categories: number[] }} `more`: others are shown beyond the limit; `categories`: those
 *     with at least a product
 */
export function listProducts(
    db,
    { groups, limit, excluded = [], available = [], special = [] } = {}
) {
    if (!Array.isArray(groups) || !Number.isInteger(limit)) {
        throw new StorageError("bad_request", "list_products expects groups and a limit");
    }
    // "+": the id of a model table has no type, an integer column would not use its index
    const list = (categories) => {
        const ids = [];
        const hidden = [];
        let shown = 0;
        let more = false;
        db.exec({
            sql: `SELECT t.id, ${IS_SHOWN}
                  FROM pos_product_order o
                  CROSS JOIN product_template t ON t.id = +o.product_id
                  WHERE ?4 IS NULL OR o.product_id IN (
                      SELECT product_id FROM pos_category_products
                      WHERE category_id IN (SELECT value FROM json_each(?4)))
                  ORDER BY o.favorite, o.sequence, o.name, o.product_id`,
            bind: [excluded, available, special, categories].map(
                (value) => value && JSON.stringify(value)
            ),
            rowMode: "array",
            callback: ([id, isShown]) => {
                if (isShown && shown === limit) {
                    more = true;
                    return false; // stops there
                }
                ids.push(id);
                if (isShown) {
                    shown++;
                } else {
                    hidden.push(id);
                }
            },
        });
        return { ids, hidden, more };
    };
    return {
        groups: groups.map(list),
        categories: db.selectValues(FILLED_CATEGORIES),
    };
}
