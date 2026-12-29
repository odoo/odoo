// @odoo-module ignore
/**
 * Full-text search of the local database: the products and the customers, found as the PoS
 * finds them in memory today (the text of the record contains the words typed).
 *
 * For each product or customer it writes, the worker computes the text the PoS searches
 * (ProductTemplate.searchString: its name, reference and barcode, then those of its variants
 * with the names of their attribute values; ResPartner.searchString: name, barcode, phone,
 * email...), normalized by the same function as the page (normalize of @web, served to the
 * worker), and keeps it in a full-text table (FTS5, trigram tokenizer: any part of a word,
 * from 3 characters), with the normalized name, to sort the results, and the normalized
 * barcode of a customer, which the PoS matches exactly. It does so in the transaction of
 * each write, from what its tables keep: the page sends the server data as it is, and a
 * record has its text even when it is not in memory. A trigger takes a deleted record out of
 * the index.
 *
 * The products and the customers are then searched in it, and sorted, as the PoS searches
 * and sorts them in memory (see searchProducts, searchPartners).
 */
import { StorageError } from "../protocol/errors.js";
import { normalize } from "../web/normalize.js";
import { followDeletedProducts, placeProducts } from "./catalog.js";
import { writeRecords } from "./records.js";

/** SQLite accepts at most 32766 bound values per statement */
const CHUNK = 500;
/** Below this length, the trigram index cannot be used: the table is read through */
const TRIGRAM = 3;

/**
 * The indexed models: the table of the model, and its full-text table (rowid: the id of the
 * record; `text` indexed, the other columns kept). The table of the model is created by
 * sync_models; the full-text table is one of our own tables (SEARCH_TABLES).
 */
const SEARCH_INDEXES = [
    { table: "product_template", index: "product_search", columns: ["text", "name"] },
    { table: "res_partner", index: "partner_search", columns: ["text", "name", "barcode"] },
];

/** The full-text tables, at SCHEMA_VERSION (see schema.js) */
export const SEARCH_TABLES = SEARCH_INDEXES.map(({ index, columns }) => {
    const [text, ...kept] = columns;
    const definition = [text, ...kept.map((column) => `${column} UNINDEXED`)].join(", ");
    return `CREATE VIRTUAL TABLE ${index} USING fts5(${definition}, tokenize = 'trigram')`;
});

/** Whether the database has this table */
function hasTable(db, table) {
    return Boolean(
        db.selectValue("SELECT count(*) FROM sqlite_schema WHERE type = 'table' AND name = ?", [
            table,
        ])
    );
}

/** The rows of a table whose column is one of these values, by chunks; none without table */
function rowsWhere(db, table, column, values) {
    if (!values.length || !hasTable(db, table)) {
        return [];
    }
    const rows = [];
    for (let start = 0; start < values.length; start += CHUNK) {
        const chunk = values.slice(start, start + CHUNK);
        rows.push(
            ...db.selectObjects(
                `SELECT * FROM "${table}" WHERE "${column}" IN (${chunk
                    .map(() => "?")
                    .join(", ")})`,
                chunk
            )
        );
    }
    return rows;
}

/** The ids of a many2many / one2many column, as the tables keep them ("[3,7]") */
function idsOf(value) {
    return value ? JSON.parse(value) : [];
}

/** These values, as the PoS joins and normalizes them into a text to search */
function textOf(values) {
    return normalize(values.filter(Boolean).join(" "));
}

/**
 * Creates the triggers that take a deleted record out of the indexes, once the tables of the
 * models exist (sync_models creates them). The triggers go with their table: a reset drops
 * them, the next sync_models creates them again.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @returns {string[]} the tables whose deletes are followed
 */
export function prepareSearchIndexes(db) {
    const followed = [];
    for (const { table, index } of SEARCH_INDEXES) {
        if (!hasTable(db, table)) {
            continue;
        }
        db.exec(`
            CREATE TRIGGER IF NOT EXISTS ${index}_delete AFTER DELETE ON "${table}"
            BEGIN DELETE FROM ${index} WHERE rowid = old.id; END;
        `);
        if (table === "product_template") {
            followDeletedProducts(db);
        }
        followed.push(table);
    }
    return followed;
}

/**
 * Indexes these products again, from what the tables keep: the text of
 * ProductTemplate.searchString, the normalized name, their categories and place (see catalog.js). A
 * product gone, or with a text id, leaves the index.
 */
function indexProducts(db, templateIds) {
    const templates = rowsWhere(db, "product_template", "id", [...templateIds]);
    const variants = new Map(
        rowsWhere(
            db,
            "product_product",
            "id",
            templates.flatMap((template) => idsOf(template.product_variant_ids))
        ).map((variant) => [variant.id, variant])
    );
    const attributeNames = new Map(
        rowsWhere(
            db,
            "product_template_attribute_value",
            "id",
            [...variants.values()].flatMap((variant) =>
                idsOf(variant.product_template_attribute_value_ids)
            )
        ).map((value) => [value.id, value.name])
    );
    // ProductProduct.searchString
    const variantText = (variant) =>
        textOf([
            variant.display_name,
            variant.barcode,
            variant.default_code,
            ...idsOf(variant.product_template_attribute_value_ids).map((id) =>
                attributeNames.get(id)
            ),
        ]);
    for (const id of templateIds) {
        db.exec({ sql: "DELETE FROM product_search WHERE rowid = ?", bind: [id] });
    }
    for (const template of templates) {
        if (!Number.isInteger(template.id)) {
            continue;
        }
        // ProductTemplate.searchString: its own text, then those of its variants
        const own = textOf([template.name, template.default_code, template.barcode]);
        const ofVariants = idsOf(template.product_variant_ids)
            .filter((id) => variants.has(id))
            .map((id) => variantText(variants.get(id)))
            .join(" ");
        db.exec({
            sql: "INSERT INTO product_search (rowid, text, name) VALUES (?, ?, ?)",
            bind: [
                template.id,
                ofVariants ? `${own} ${ofVariants}` : own,
                normalize(template.name || ""),
            ],
        });
    }
    placeProducts(
        db,
        templates.filter(({ id }) => Number.isInteger(id))
    );
}

/**
 * Indexes these customers again, from what the table keeps: the text of
 * ResPartner.searchString, the normalized name and barcode. A customer gone, or with a text
 * id, leaves the index.
 */
function indexPartners(db, partnerIds) {
    const partners = rowsWhere(db, "res_partner", "id", partnerIds);
    for (const id of partnerIds) {
        db.exec({ sql: "DELETE FROM partner_search WHERE rowid = ?", bind: [id] });
    }
    for (const partner of partners) {
        if (!Number.isInteger(partner.id)) {
            continue;
        }
        db.exec({
            sql: "INSERT INTO partner_search (rowid, text, name, barcode) VALUES (?, ?, ?, ?)",
            bind: [
                partner.id,
                // ResPartner.searchString: the phone without its spaces, "+", "-", brackets
                textOf([
                    partner.name,
                    partner.barcode,
                    partner.phone && String(partner.phone).replace(/[+\s()-]/g, ""),
                    partner.email,
                    partner.vat,
                    partner.parent_name,
                    partner.address,
                ]),
                normalize(partner.name || ""),
                normalize(partner.barcode || ""),
            ],
        });
    }
}

/** The products whose text these changes may change, once they are written */
function changedProducts(db, { writes = {} }, before) {
    const ids = new Set(before);
    for (const template of writes["product.template"] || []) {
        ids.add(template.id);
    }
    const variantIds = (writes["product.product"] || []).map((variant) => variant.id);
    for (const variant of rowsWhere(db, "product_product", "id", variantIds)) {
        ids.add(variant.product_tmpl_id);
    }
    // The variants that hold an attribute value written
    const valueIds = (writes["product.template.attribute.value"] || []).map((value) => value.id);
    if (valueIds.length && hasTable(db, "product_product")) {
        for (let start = 0; start < valueIds.length; start += CHUNK) {
            const chunk = valueIds.slice(start, start + CHUNK);
            db.selectValues(
                `SELECT DISTINCT product_tmpl_id FROM product_product,
                     json_each(product_product.product_template_attribute_value_ids)
                 WHERE json_each.value IN (${chunk.map(() => "?").join(", ")})`,
                chunk
            ).forEach((id) => ids.add(id));
        }
    }
    return ids;
}

/**
 * Writes records (see writeRecords), and indexes again, in the same transaction, the records
 * whose text these changes change: the customers written; the products written, those of the
 * variants written or deleted, those of the attribute values written.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Object} changes see writeRecords
 * @returns {{ written: number, deleted: number }} see writeRecords
 */
export function writeIndexedRecords(db, changes) {
    // A savepoint: it nests in the transaction of the caller (see download.js)
    return db.savepoint(() => {
        // The products of the variants deleted: unknown once they are
        const before = rowsWhere(
            db,
            "product_product",
            "id",
            changes.deletes?.["product.product"] || []
        ).map((variant) => variant.product_tmpl_id);
        const result = writeRecords(db, changes);
        indexProducts(db, changedProducts(db, changes, before));
        indexPartners(
            db,
            (changes.writes?.["res.partner"] || []).map((partner) => partner.id)
        );
        return result;
    });
}

/**
 * The products whose text contains the word, as getProductsBySearchWord finds and sorts
 * them in memory: those whose name contains it first, the earlier the better, then by name.
 * From 3 characters, through the index (a phrase of the query: any part of the text); below,
 * through the whole table. The word is matched as typed: % _ " * are plain characters.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Object} [params]
 * @param {string} params.query the word, normalized as the PoS normalizes the text
 * @returns {number[]} the ids of all the products found, in order
 */
export function searchProducts(db, { query } = {}) {
    if (typeof query !== "string") {
        throw new StorageError("bad_request", "search_products expects a query");
    }
    if (!query) {
        return [];
    }
    // ?1: the word; ?2: the word as an FTS5 phrase (quotes doubled), only bound when used
    const indexed = [...query].length >= TRIGRAM;
    return db.selectValues(
        `SELECT rowid FROM product_search
         WHERE ${indexed ? "product_search MATCH ?2" : "instr(text, ?1) > 0"}
         ORDER BY instr(name, ?1) = 0, instr(name, ?1), name, rowid`,
        indexed ? [query, `"${query.replaceAll('"', '""')}"`] : [query]
    );
}

/**
 * The customers the list never shows: their receivable account is not a trade one (see
 * PartnerList.initialPartners). None until the tables have these fields.
 */
function hiddenPartners(db) {
    const has = (table, column) =>
        db.selectValue("SELECT count(*) FROM pragma_table_info(?) WHERE name = ?", [table, column]);
    if (
        !has("res_partner", "property_account_receivable_id") ||
        !has("account_account", "non_trade")
    ) {
        return new Set();
    }
    return new Set(
        db.selectValues(
            `SELECT p.id FROM res_partner p
             JOIN account_account a ON a.id = p.property_account_receivable_id
             WHERE a.non_trade = 1`
        )
    );
}

/**
 * The first customers the local database keeps, in the order they were first written: the one
 * of the server, those with the most orders first. The page sorts them by name, as it knows
 * the language, and reads only those it shows.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Object} [params]
 * @param {number} params.limit how many customers at most
 * @returns {Array<{ id: number, name: ?string }>} without those the list never shows
 */
export function listPartners(db, { limit } = {}) {
    if (!Number.isInteger(limit)) {
        throw new StorageError("bad_request", "list_partners expects a limit");
    }
    const hidden = hiddenPartners(db);
    return db
        .selectObjects("SELECT id, name FROM res_partner ORDER BY rowid LIMIT ?", [
            limit + hidden.size,
        ])
        .filter(({ id }) => !hidden.has(id))
        .slice(0, limit);
}

/**
 * The customers the PoS would find for a word, as the customer list searches them in
 * memory: those whose barcode is the word, if any; else those whose text matches the pattern
 * of the list (a number without its spaces, "%" for anything), sorted as the products (the
 * match early in the name first, then by name).
 *
 * The page builds the pattern, as the list does; the worker applies it as such, after the
 * index found the records holding its longest fixed part (from 3 characters; below, the
 * whole table is read).
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Object} [params]
 * @param {string} params.pattern the source of the regular expression of the list
 * @param {string[]} [params.parts=[]] the fixed parts of the pattern, as typed
 * @param {string} [params.barcode=""] the word normalized, matched exactly with the barcodes
 * @param {number} [params.limit=50] how many customers at most
 * @returns {{ ids: number[], rows: Object[], more: boolean }} the ids found, in order; their
 *     rows, as the table of the customers keeps them; whether others match beyond the limit
 */
export function searchPartners(db, { pattern, parts = [], barcode = "", limit = 50 } = {}) {
    if (typeof pattern !== "string" || !Array.isArray(parts)) {
        throw new StorageError("bad_request", "search_partners expects a pattern and its parts");
    }
    // The rows of these customers, in this order
    const rowsOf = (ids) =>
        rowsWhere(db, "res_partner", "id", ids).sort(
            (a, b) => ids.indexOf(a.id) - ids.indexOf(b.id)
        );
    const hidden = hiddenPartners(db);
    const exact = barcode
        ? db
              .selectValues("SELECT rowid FROM partner_search WHERE barcode = ? ORDER BY rowid", [
                  barcode,
              ])
              .filter((id) => !hidden.has(id))
        : [];
    if (exact.length) {
        return { ids: exact, rows: rowsOf(exact), more: false };
    }
    const longest = parts.reduce((a, b) => ([...b].length > [...a].length ? b : a), "");
    const candidates =
        [...longest].length >= TRIGRAM
            ? db.selectObjects(
                  "SELECT rowid AS id, text, name FROM partner_search WHERE partner_search MATCH ?",
                  [`"${longest.replaceAll('"', '""')}"`]
              )
            : db.selectObjects("SELECT rowid AS id, text, name FROM partner_search");
    const regex = new RegExp(pattern);
    const found = candidates
        .filter(({ id, text }) => !hidden.has(id) && regex.test(text))
        .map(({ id, name }) => ({ id, name, position: name.search(regex) }))
        .sort(
            (a, b) =>
                (a.position === -1) - (b.position === -1) ||
                a.position - b.position ||
                (a.name === b.name ? a.id - b.id : a.name > b.name ? 1 : -1)
        );
    const ids = found.slice(0, limit).map(({ id }) => id);
    return { ids, rows: rowsOf(ids), more: found.length > limit };
}
