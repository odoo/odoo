// @odoo-module ignore
/**
 * Shape of the local database of a register.
 *
 * Two kinds of tables:
 * - the tables of the Odoo models (one per model, one column per field): they follow the
 *   fields the server announces, as the ORM does with PostgreSQL. A new field adds its
 *   column, a field gone leaves its column unused: a change of the Odoo models never needs
 *   a migration, nor a new SCHEMA_VERSION.
 * - our own tables (meta, then the outbox, the full-text search...): any change of them
 *   bumps SCHEMA_VERSION.
 *
 * There are no migration scripts: the database is a copy of the server, except what waits
 * to be sent. A database of another version is dropped and created again, and the PoS
 * reloads its data from the server. What waits to be sent (the outbox, step 4) is kept in the
 * format of the server, so that any version can still send it first.
 */
import { StorageError } from "../protocol/errors.js";

/** Bumped on any change of FIXED_TABLES, or of the way the model tables are built */
export const SCHEMA_VERSION = 3;

/** Our own tables, at SCHEMA_VERSION */
const FIXED_TABLES = [
    // Settings of the register (not used yet)
    "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)",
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

// Table and column names are written into the SQL, they cannot be bound: only plain names
const NAME = /^[a-z_][a-z0-9_]*$/;

/**
 * Brings the database to `version`: an empty database is created, a database of another
 * version (older or newer) is dropped and created again.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Object} [options] for tests: another shape than the current one
 * @param {number} [options.version=SCHEMA_VERSION]
 * @param {string[]} [options.tables=FIXED_TABLES]
 * @param {(db: Object) => boolean} [options.hasPendingData] whether something waits to be
 *     sent to the server (the outbox, from step 4)
 * @returns {{ version: number, previousVersion: number, reset: boolean }} `reset` when the
 *     tables were created again: the PoS has to reload its data from the server
 */
export function prepareSchema(
    db,
    { version = SCHEMA_VERSION, tables = FIXED_TABLES, hasPendingData = () => false } = {}
) {
    const previousVersion = db.selectValue("PRAGMA user_version");
    if (previousVersion === version) {
        return { version, previousVersion, reset: false };
    }
    if (previousVersion !== 0 && hasPendingData(db)) {
        // From step 4, the outbox is sent first, then the database is reset
        throw new StorageError(
            "pending_data",
            `The local database (version ${previousVersion}) still holds data to send to the server`
        );
    }
    // One transaction: if anything fails, the database stays as it was, version included
    db.transaction(() => {
        const names = db.selectValues(
            "SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        );
        for (const name of names) {
            db.exec(`DROP TABLE IF EXISTS "${name}"`);
        }
        for (const sql of tables) {
            db.exec(sql);
        }
        db.exec(`PRAGMA user_version = ${Number(version)}`);
    });
    return { version, previousVersion, reset: true };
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
        return { table, created: true, added: [] };
    }
    const missing = columns.filter(([field]) => !existing.includes(field));
    // A savepoint, not a transaction: it nests in the transaction of the caller (sync_models)
    db.savepoint(() => {
        for (const column of missing) {
            db.exec(`ALTER TABLE "${table}" ADD COLUMN ${definition(column)}`);
        }
    });
    return { table, created: false, added: missing.map(([field]) => field) };
}
