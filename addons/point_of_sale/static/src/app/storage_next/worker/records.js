// @odoo-module ignore
/**
 * Writes records of Odoo models into their tables (see schema.js): what changed, in one
 * transaction, all or nothing. Reads them back as the tables keep them: the page converts
 * them back, as it knows the type of each field (see flows/orders.js).
 */
import { EXTRA_COLUMN } from "../protocol/columns.js";
import { StorageError } from "../protocol/errors.js";

// Table and column names are written into the SQL, they cannot be bound: only plain names
const NAME = /^[a-z_][a-z0-9_]*$/;
// SQLite accepts at most 32766 bound values per statement
const DELETE_CHUNK = 500;

/**
 * A value of a record, as a SQLite column keeps it (see COLUMN_TYPES of schema.js). False is
 * NULL: in Odoo, it is also the value of an empty field (no partner, no note), which must not
 * come back as 0.
 *
 * @param {any} value
 * @returns {?(number|string)}
 */
export function toSqlValue(value) {
    if (value === undefined || value === null || value === false) {
        return null;
    }
    if (value === true) {
        return 1;
    }
    if (typeof value === "object") {
        // The ids of a many2many / one2many ("[3,7]"), a json field...
        return JSON.stringify(value);
    }
    return value;
}

/**
 * A record with the values that have no column gathered in EXTRA_COLUMN, for a table that has
 * it; as it is when it has none, e.g. a part of a record: those kept stay.
 */
function packExtras(record, columns) {
    if (!columns.has(EXTRA_COLUMN)) {
        return record;
    }
    const extras = Object.entries(record).filter(
        ([name, value]) => !columns.has(name) && value !== undefined
    );
    return extras.length ? { ...record, [EXTRA_COLUMN]: Object.fromEntries(extras) } : record;
}

/** The table of a model, with its columns and its key, or an error if it has none */
function describeTable(db, model) {
    const table = model.replaceAll(".", "_");
    if (!NAME.test(table)) {
        throw new StorageError("bad_request", `Invalid model name "${model}"`);
    }
    const columns = db.selectObjects(`SELECT name, pk FROM pragma_table_info('${table}')`);
    if (!columns.length) {
        throw new StorageError("bad_request", `No table for the model "${model}"`);
    }
    return {
        table,
        columns: new Set(columns.map((column) => column.name)),
        key: columns.find((column) => column.pk).name,
    };
}

/**
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Object} changes
 * @param {Object<string, Object[]>} [changes.writes] records to insert or update, by model;
 *     values without a column are kept in EXTRA_COLUMN (server data), or left out (orders)
 * @param {Object<string, (string|number)[]>} [changes.deletes] keys to delete, by model
 * @returns {{ written: number, deleted: number }} or a StorageError: "bad_request" (no table,
 *     a record without its key), "write_failed" (SQLite refused a record, named in the message)
 */
export function writeRecords(db, { writes = {}, deletes = {} }) {
    // A savepoint: alone, a transaction of its own; in the transaction of the caller (the
    // index of the search, see search.js), it nests in it
    return db.savepoint(() => {
        let written = 0;
        let deleted = 0;
        for (const [model, records] of Object.entries(writes)) {
            const { table, columns, key } = describeTable(db, model);
            for (const values of records) {
                const record = packExtras(values, columns);
                const names = Object.keys(record).filter((name) => columns.has(name));
                if (!names.includes(key)) {
                    throw new StorageError(
                        "bad_request",
                        `A record of "${model}" without its ${key}`
                    );
                }
                const others = names.filter((name) => name !== key);
                const upsert = others.length
                    ? `DO UPDATE SET ${others
                          .map((name) => `"${name}" = excluded."${name}"`)
                          .join(", ")}`
                    : "DO NOTHING";
                try {
                    db.exec({
                        sql: `INSERT INTO "${table}" (${names
                            .map((name) => `"${name}"`)
                            .join(", ")})
                              VALUES (${names.map(() => "?").join(", ")})
                              ON CONFLICT ("${key}") ${upsert}`,
                        bind: names.map((name) => toSqlValue(record[name])),
                    });
                } catch (error) {
                    // Which record could not be written: the message of SQLite alone does not say
                    throw new StorageError(
                        "write_failed",
                        `${model} ${key}=${JSON.stringify(record[key])}: ${error.message}`
                    );
                }
                written++;
            }
        }
        for (const [model, keys] of Object.entries(deletes)) {
            const { table, key } = describeTable(db, model);
            for (let start = 0; start < keys.length; start += DELETE_CHUNK) {
                const chunk = keys.slice(start, start + DELETE_CHUNK);
                db.exec({
                    sql: `DELETE FROM "${table}" WHERE "${key}" IN (${chunk
                        .map(() => "?")
                        .join(", ")})`,
                    bind: chunk,
                });
                deleted += db.changes();
            }
        }
        return { written, deleted };
    });
}

/**
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {string[]} models also a full-text table (e.g. "product_search", for tests): its
 *     rows come with their rowid, the id of their record, as `id`
 * @returns {Object<string, Object[]>} the rows of each model, as the tables keep them; none
 *     for a model without table yet
 */
export function readRecords(db, models) {
    const rows = {};
    for (const model of models) {
        const table = model.replaceAll(".", "_");
        if (!NAME.test(table)) {
            throw new StorageError("bad_request", `Invalid model name "${model}"`);
        }
        const columns = db.selectValues(`SELECT name FROM pragma_table_info('${table}')`);
        const keyed = columns.includes("id") || columns.includes("uuid");
        rows[model] = columns.length
            ? db.selectObjects(`SELECT ${keyed ? "" : "rowid AS id, "}* FROM "${table}"`)
            : [];
    }
    return rows;
}

/**
 * Some records, found by the value of a column: by id, or those that point to a record (e.g.
 * the pricelist rules of a product). In the order they were first written, the one of the
 * server: the PoS takes the first of two equal pricelist rules.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {Array<{ model: string, field: string, values: number[] }>} requests
 * @returns {Object[][]} the rows of each request, as the tables keep them; none for a model
 *     without table, or without that column, yet
 */
export function findRecords(db, requests) {
    return requests.map(({ model, field, values }) => {
        const table = model.replaceAll(".", "_");
        if (!NAME.test(table) || !NAME.test(field)) {
            throw new StorageError("bad_request", `Invalid name "${model}" or "${field}"`);
        }
        const columns = db.selectValues(`SELECT name FROM pragma_table_info('${table}')`);
        if (!columns.includes(field)) {
            return [];
        }
        // One bound value, whatever the number of values: SQLite limits them
        return db.selectObjects(
            `SELECT * FROM "${table}" WHERE "${field}" IN (SELECT value FROM json_each(?))
             ORDER BY rowid`,
            [JSON.stringify(values)]
        );
    });
}

/**
 * Which records the tables keep, without reading them: what the PoS tells the server it has
 * already, so that the server only sends what changed.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @param {string[]} models
 * @returns {Object<string, Array<[number|string, ?string]>>} [id, write_date] of each record,
 *     by model; none for a model without table yet
 */
export function readIds(db, models) {
    const ids = {};
    for (const model of models) {
        const table = model.replaceAll(".", "_");
        if (!NAME.test(table)) {
            throw new StorageError("bad_request", `Invalid model name "${model}"`);
        }
        const columns = db.selectValues(`SELECT name FROM pragma_table_info('${table}')`);
        if (!columns.includes("id")) {
            ids[model] = [];
            continue;
        }
        const writeDate = columns.includes("write_date") ? '"write_date"' : "NULL";
        ids[model] = db.selectArrays(`SELECT "id", ${writeDate} FROM "${table}"`);
    }
    return ids;
}

/**
 * What waits to be sent to the server: the orders with lines (in progress, or paid offline)
 * and the calls queued offline. Asked before the database of a register is reset (see the
 * diagnostic page), which would lose them.
 *
 * @param {Object} db the open database (an "oo1" DB of SQLite Wasm)
 * @returns {{ orders: number, outbox: number }}
 */
export function countPending(db) {
    const columns = (table) => db.selectValues("SELECT name FROM pragma_table_info(?)", [table]);
    const outbox = columns("outbox").length ? db.selectValue("SELECT count(*) FROM outbox") : 0;
    const orders = columns("pos_order").includes("lines")
        ? db.selectValue("SELECT count(*) FROM pos_order WHERE lines IS NOT NULL AND lines != '[]'")
        : 0;
    return { orders, outbox };
}
