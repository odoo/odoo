// @odoo-module ignore
/**
 * Shape of the local database of a register.
 *
 * Two kinds of tables:
 * - the tables of the Odoo models (one per model, one column per field): they follow the
 *   fields the server announces, as the ORM does with PostgreSQL. A new field adds its
 *   column, a field gone leaves its column unused: a change of the Odoo models never needs
 *   a migration, nor a new SCHEMA_VERSION.
 * - our own tables (meta, the outbox, the full-text tables of the search, the products of
 *   each category, the withdrawn records): any change of them bumps SCHEMA_VERSION.
 *
 * There are no migration scripts: the database is a copy of the server, except what waits
 * to be sent. At another version, the copy of the server is dropped and created again, and
 * the PoS reloads it from the server. What waits to be sent is always kept: the tables keyed
 * by uuid, i.e. the records created by the register (orders, their lines and payments...)
 * and the outbox. Their shape never changes: the tables of the orders only gain columns,
 * and the outbox keeps the calls in the format of the server.
 */
import { EXTRA_COLUMN } from "../protocol/columns.js";
import { StorageError } from "../protocol/errors.js";
import { CATALOG_TABLES, IS_SPECIAL } from "./catalog.js";
import { DOWNLOAD_TABLES } from "./download.js";
import { SEARCH_TABLES } from "./search.js";

/** Bumped on any change of FIXED_TABLES, or of the way the model tables are built */
export const SCHEMA_VERSION = 10;

/** Our own tables, at SCHEMA_VERSION */
const FIXED_TABLES = [
    // Settings of the register (not used yet)
    "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)",
    // The calls to the server made offline, replayed in order once back online. Kept by a
    // reset: it already exists then
    `CREATE TABLE IF NOT EXISTS outbox (
        uuid TEXT PRIMARY KEY,
        position INTEGER NOT NULL,
        date TEXT,
        try INTEGER,
        type TEXT,
        model TEXT,
        method TEXT,
        ids TEXT,
        "values" TEXT,
        args TEXT,
        kwargs TEXT,
        fields TEXT,
        options TEXT,
        queue INTEGER
    )`,
    // Full-text search of the products and customers, kept up to date by triggers (see
    // search.js)
    ...SEARCH_TABLES,
    // The products of each category (see catalog.js)
    ...CATALOG_TABLES,
    // The records the server does not list any more (see download.js)
    ...DOWNLOAD_TABLES,
];

/**
 * Column types of the Odoo field types. A SQLite column takes any type of value: this only
 * sets how values are converted, so a field that changes type needs nothing.
 */
const COLUMN_TYPES = {
    integer: "INTEGER",
    many2one: "INTEGER",
    boolean: "INTEGER",
    float: "REAL",
    monetary: "REAL",
    // The ids of a many2many / one2many, as a JSON list: "[3,7]"
    many2many: "TEXT",
    one2many: "TEXT",
};

/**
 * Columns with an index, by table (see findRecords in records.js): those that point to a
 * product, which does not list these records, the barcodes that are scanned...
 */
const INDEXED_COLUMNS = {
    // The combos (see listHotSet of catalog.js)
    product_template: ["type"],
    product_pricelist_item: ["product_tmpl_id", "product_id"],
    product_product: ["barcode"],
    product_uom: ["product_id", "barcode"],
    res_partner: ["barcode"],
};

// Table and column names are written into the SQL, they cannot be bound: only plain names
const NAME = /^[a-z_][a-z0-9_]*$/;

/** Creates the indexes of a table (see INDEXED_COLUMNS), of the columns it has */
function createIndexes(db, table, fields) {
    for (const column of INDEXED_COLUMNS[table] || []) {
        if (column in fields) {
            db.exec(`CREATE INDEX IF NOT EXISTS "${table}_${column}" ON "${table}" ("${column}")`);
        }
    }
    if (table === "product_product" && EXTRA_COLUMN in fields) {
        db.exec(
            `CREATE INDEX IF NOT EXISTS product_product_special ON product_product (id)
             WHERE ${IS_SPECIAL}`
        );
    }
}

/** Whether a reset keeps a table: what waits to be sent, keyed by uuid (see above) */
function keepsTable(db, name) {
    const key = db.selectValue("SELECT name FROM pragma_table_info(?) WHERE pk = 1", [name]);
    return key === "uuid";
}

/**
 * Brings the database to `version`: an empty database is created. At another version (older
 * or newer), the copy of the server is dropped and created again, what waits to be sent is
 * kept (see keepsTable).
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Object} [options] for tests: another shape than the current one
 * @param {number} [options.version=SCHEMA_VERSION]
 * @param {string[]} [options.tables=FIXED_TABLES]
 * @param {boolean} [options.clear=false] drops everything, at any version, also what waits to
 *     be sent (the "Reload Data" of the PoS)
 * @returns {{ version: number, previousVersion: number, reset: boolean, kept: string[] }}
 *     `reset` when the copy of the server was dropped: the PoS has to reload it from the
 *     server; `kept`: the tables kept by the reset
 */
export function prepareSchema(
    db,
    { version = SCHEMA_VERSION, tables = FIXED_TABLES, clear = false } = {}
) {
    const previousVersion = db.selectValue("PRAGMA user_version");
    if (previousVersion === version && !clear) {
        return { version, previousVersion, reset: false, kept: [] };
    }
    const kept = [];
    // One transaction: if anything fails, the database stays as it was, version included
    db.transaction(() => {
        // The virtual tables first (full-text search): dropping one drops its own tables
        // (product_search_data...), which must not be dropped alone
        const names = db.selectValues(
            `SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
             ORDER BY sql NOT LIKE 'CREATE VIRTUAL TABLE%'`
        );
        for (const name of names) {
            if (!clear && keepsTable(db, name)) {
                kept.push(name);
            } else {
                db.exec(`DROP TABLE IF EXISTS "${name}"`);
            }
        }
        for (const sql of tables) {
            db.exec(sql);
        }
        db.exec(`PRAGMA user_version = ${Number(version)}`);
    });
    return { version, previousVersion, reset: true, kept };
}

/**
 * Creates the table of an Odoo model, or adds the columns of its new fields. Never drops nor
 * changes a column: a field gone keeps its column, unused, until the next reset.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Object} model
 * @param {string} model.name e.g. "product.product", whose table is "product_product"
 * @param {"id"|"uuid"} model.key the primary key: "uuid" for the records created by the
 *     register (orders, their lines and payments...), "id" for the server data; an "id" may
 *     be an integer or a text
 * @param {Object<string, { type: string }>} model.fields as announced by the server
 * @returns {{ table: string, created: boolean, added: string[] }} `added`: the columns added
 *     to an existing table
 */
export function syncModelTable(db, { name, key, fields }) {
    const table = name.replaceAll(".", "_");
    if (!NAME.test(table)) {
        throw new StorageError("bad_request", `Invalid model name "${name}"`);
    }
    if (key !== "id" && key !== "uuid") {
        throw new StorageError("bad_request", `Invalid key "${key}" of the model "${name}"`);
    }
    const columns = Object.entries(fields).filter(([field]) => field !== key);
    for (const [field] of columns) {
        if (!NAME.test(field)) {
            throw new StorageError("bad_request", `Invalid field name "${field}" of "${name}"`);
        }
    }
    const definition = ([field, { type }]) => `"${field}" ${COLUMN_TYPES[type] || "TEXT"}`;

    const existing = db.selectValues(`SELECT name FROM pragma_table_info('${table}')`);
    if (!existing.length) {
        // "id" without a type: not an alias of the rowid, which only takes integers, as some
        // records the server sends have a text id (e.g. the templates of ir.ui.view)
        const keyColumn = key === "id" ? '"id" PRIMARY KEY' : '"uuid" TEXT PRIMARY KEY';
        db.exec(`CREATE TABLE "${table}" (${[keyColumn, ...columns.map(definition)].join(", ")})`);
        createIndexes(db, table, fields);
        return { table, created: true, added: [] };
    }
    const missing = columns.filter(([field]) => !existing.includes(field));
    // A savepoint, not a transaction: it nests in the transaction of the caller (sync_models)
    db.savepoint(() => {
        for (const column of missing) {
            db.exec(`ALTER TABLE "${table}" ADD COLUMN ${definition(column)}`);
        }
        createIndexes(db, table, fields);
    });
    return { table, created: false, added: missing.map(([field]) => field) };
}
