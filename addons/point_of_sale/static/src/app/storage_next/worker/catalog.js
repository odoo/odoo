// @odoo-module ignore
/**
 * The products of a category, as the product screen lists them: found and sorted in the local
 * database, also those that are not in memory.
 *
 * A product keeps its categories as a list ("[3,7]"), which cannot be indexed: a table of
 * links is kept beside, in the transaction of each write (see writeIndexedRecords in
 * search.js).
 */
import { StorageError } from "../protocol/errors.js";

/**
 * The table of links, at SCHEMA_VERSION (see schema.js). Its name must not be the one of the
 * table of a model (product_category: product.category).
 */
export const CATALOG_TABLES = [
    `CREATE TABLE pos_category_products (
        category_id INTEGER,
        product_id INTEGER,
        PRIMARY KEY (category_id, product_id)
    ) WITHOUT ROWID`,
    "CREATE INDEX pos_category_products_product ON pos_category_products (product_id)",
];

/**
 * Takes the links of a deleted product out, once the table of the products exists.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 */
export function followDeletedProducts(db) {
    db.exec(`
        CREATE TRIGGER IF NOT EXISTS pos_category_products_delete AFTER DELETE ON product_template
        BEGIN DELETE FROM pos_category_products WHERE product_id = old.id; END;
    `);
}

/**
 * Links these products to their categories again.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Object[]} templates rows of the table of the products, with an integer id
 */
export function linkCategories(db, templates) {
    if (!templates.length) {
        return;
    }
    // Prepared once: a big catalog is written at once
    const unlink = db.prepare("DELETE FROM pos_category_products WHERE product_id = ?");
    const link = db.prepare(
        "INSERT OR IGNORE INTO pos_category_products (category_id, product_id) VALUES (?, ?)"
    );
    try {
        for (const { id, pos_categ_ids } of templates) {
            unlink.bind([id]).stepReset();
            for (const categoryId of pos_categ_ids ? JSON.parse(pos_categ_ids) : []) {
                link.bind([categoryId, id]).stepReset();
            }
        }
    } finally {
        unlink.finalize();
        link.finalize();
    }
}

/** The condition of the products `t` linked to one of the categories of a parameter (a list) */
const inCategories = (parameter) =>
    `t.id IN (SELECT product_id FROM pos_category_products
              WHERE category_id IN (SELECT value FROM json_each(${parameter})))`;

/**
 * The condition of the products `t` the screen shows: ?1 the excluded ones, ?2 the only
 * categories of the register (empty: all of them), ?3 the products shown whatever their
 * categories.
 */
const IS_SHOWN = `t.active = 1 AND t.available_in_pos = 1
    AND t.id NOT IN (SELECT value FROM json_each(?1))
    AND (json_array_length(?2) = 0 OR ${inCategories("?2")}
         OR t.id IN (SELECT value FROM json_each(?3)))`;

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
    const list = (categories) => {
        const ids = [];
        const hidden = [];
        let shown = 0;
        let more = false;
        db.exec({
            sql: `SELECT t.id, ${IS_SHOWN}
                  FROM product_template t
                  JOIN product_search s ON s.rowid = t.id
                  WHERE ?4 IS NULL OR ${inCategories("?4")}
                  ORDER BY t.is_favorite IS NOT 1, ifnull(t.pos_sequence, 0), s.name, t.id`,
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
        categories: db.selectValues("SELECT DISTINCT category_id FROM pos_category_products"),
    };
}
