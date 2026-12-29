// @odoo-module ignore
/**
 * Entry point of the storage worker of the PoS, started by the page as a module worker (see
 * client/storage_client.js):
 *
 *     new Worker("/pos/storage/worker/db_worker.js?db=<database>&config=<pos.config id>",
 *                { type: "module" })
 *
 * or by the diagnostic page (/pos/storage/check) with "?check=1": the same code on a test
 * pool of its own, emptied when opened, which never touches the database of a register.
 *
 * It opens the local database of that register, then talks to the page through
 * protocol/endpoint.js. Its first event is one of:
 *     "ready"   { sqliteVersion, schema: { version, reset } }  reset: the database was
 *               created again, the PoS has to reload its data from the server
 *     "failed"  { error }  error codes: "opfs_unsupported" (the browser is too old),
 *               "bad_request" (missing or invalid parameters), "already_open" (the register
 *               is open in another tab), "storage_denied" (the browser denies OPFS to the
 *               site, e.g. private browsing), "open_failed" (unexpected)
 * Requests: "status", "sync_models", "write_records", "read_records", "find_records",
 * "read_ids", "pending", "clear", "search_products", "search_partners", "list_partners",
 * "list_products", "list_hot_set", "download_catalog"; "selftest" in check mode.
 * Later events: "catalog_changed" (see CatalogDownload of download.js).
 */
import { Endpoint } from "../protocol/endpoint.js";
import { serializeError, StorageError } from "../protocol/errors.js";
import { firstShownProducts, listHotSet, listProducts } from "./catalog.js";
import { CatalogDownload, purgeWithdrawn } from "./download.js";
import { countPending, findRecords, readIds, readRecords } from "./records.js";
import { prepareSchema, syncModelTable } from "./schema.js";
import {
    listPartners,
    prepareSearchIndexes,
    searchPartners,
    searchProducts,
    writeIndexedRecords,
} from "./search.js";
import { callServer } from "./server.js";
import { openDatabase } from "./sqlite.js";

const endpoint = new Endpoint(globalThis);

/**
 * Synchronous access to OPFS files, only available in workers: Chrome 108+, Safari 16.4+,
 * Firefox 111+. There is no fallback: without it, the new storage does not run.
 */
function supportsSyncOpfs() {
    return (
        typeof navigator.storage?.getDirectory === "function" &&
        typeof globalThis.FileSystemFileHandle?.prototype.createSyncAccessHandle === "function"
    );
}

/** OPFS directory of the test pool of the diagnostic page */
const CHECK_DIRECTORY = ".pos-storage-check";

/** OPFS directory of the pool of a register: one per Odoo database and register */
function getDirectory(params) {
    const db = params.get("db");
    const config = params.get("config");
    // Both become OPFS path elements: no separator, no "." nor ".."
    if (!/^[\w-][\w.-]*$/.test(db || "") || !/^\d+$/.test(config || "")) {
        throw new StorageError("bad_request", `Invalid database "${db}" or register "${config}"`);
    }
    return `.pos-storage/${db}/${config}`;
}

/** The requests of the page, answered once the database is open */
function handleRequests({ db, pool }, directory) {
    // Diagnostic: what runs, and where its files are
    endpoint.handle("status", () => ({
        sqliteVersion: db.selectValue("SELECT sqlite_version()"),
        schemaVersion: db.selectValue("PRAGMA user_version"),
        directory,
        files: pool.getFileNames(),
        capacity: pool.getCapacity(),
        // The tables and their columns, e.g. { pos_order: ["uuid", "amount_total", ...] }
        tables: Object.fromEntries(
            db
                .selectValues(
                    "SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
                .map((table) => [
                    table,
                    db.selectValues(`SELECT name FROM pragma_table_info('${table}')`),
                ])
        ),
        // The number of rows of each table
        rows: Object.fromEntries(
            db
                .selectValues(
                    "SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                )
                .map((table) => [table, db.selectValue(`SELECT count(*) FROM "${table}"`)])
        ),
    }));
    // Records changed by the page (flows/), in one transaction, with the index of the search
    // (see search.js)
    endpoint.handle("write_records", (changes) => writeIndexedRecords(db, changes));
    // The records kept, read once when the PoS starts (see flows/orders.js)
    endpoint.handle("read_records", ({ models }) => readRecords(db, models));
    // Some records, those the PoS lacks in memory (see flows/records.js)
    endpoint.handle("find_records", ({ requests }) => findRecords(db, requests));
    // Which records the cache keeps, to tell the server (see flows/boot.js)
    endpoint.handle("read_ids", ({ models }) => readIds(db, models));
    // What waits to be sent, before a reset of the database (see check/check.js)
    endpoint.handle("pending", () => countPending(db));
    // Drops everything, also what waits to be sent (the "Reload Data" of the PoS)
    endpoint.handle("clear", () => prepareSchema(db, { clear: true }));
    // The products whose text contains a word, sorted as the PoS sorts them (see search.js), and
    // the first ones the screen shows (see catalog.js)
    endpoint.handle("search_products", ({ query, ...params }) => {
        const ids = searchProducts(db, { query });
        return { ids, shown: params.limit ? firstShownProducts(db, ids, params) : [] };
    });
    // The customers of a word, as the customer list finds them (see search.js)
    endpoint.handle("search_partners", (params) => searchPartners(db, params));
    // The customers of the list, without a word (see search.js)
    endpoint.handle("list_partners", (params) => listPartners(db, params));
    // The first products of categories, as the product screen shows them (see catalog.js)
    endpoint.handle("list_products", (params) => listProducts(db, params));
    // What the PoS has in memory when it starts (see catalog.js)
    endpoint.handle("list_hot_set", (params) => listHotSet(db, params));
    // Compares the catalog with the server, and downloads what changed (see download.js)
    const download = new CatalogDownload({
        db,
        callServer,
        onChange: (changes) => endpoint.notify("catalog_changed", changes),
    });
    endpoint.handle("download_catalog", (params) => download.run(params));
    // Creates the tables of Odoo models, or adds the columns of their new fields (see
    // syncModelTable): all of them or none
    endpoint.handle("sync_models", ({ models }) => {
        if (!Array.isArray(models)) {
            throw new StorageError("bad_request", "sync_models expects a list of models");
        }
        return db.transaction(() => {
            const tables = models.map((model) => syncModelTable(db, model));
            // The tables of the indexed models may have just been created: follow their deletes
            prepareSearchIndexes(db);
            return tables;
        });
    });
}

/** Check mode: writes rows, reads them back, then drops them (ms of each step) */
function handleSelftest({ db }) {
    endpoint.handle("selftest", () => {
        const rows = 1000;
        let start = performance.now();
        db.exec("CREATE TABLE selftest (id INTEGER PRIMARY KEY, value TEXT)");
        db.transaction(() => {
            for (let id = 1; id <= rows; id++) {
                db.exec({ sql: "INSERT INTO selftest VALUES (?, ?)", bind: [id, `row ${id}`] });
            }
        });
        const writeMs = performance.now() - start;
        start = performance.now();
        const read = db.selectValue("SELECT count(*) FROM selftest WHERE value LIKE 'row %'");
        const readMs = performance.now() - start;
        db.exec("DROP TABLE selftest");
        if (read !== rows) {
            throw new StorageError("selftest_failed", `${rows} rows written, ${read} read back`);
        }
        return { rows, writeMs: Math.round(writeMs), readMs: Math.round(readMs) };
    });
}

/** Opens the database of the register, then answers the page, or tells it why it cannot */
async function start() {
    if (!supportsSyncOpfs()) {
        throw new StorageError(
            "opfs_unsupported",
            "This browser cannot run the local storage of the PoS: synchronous access to the " +
                "Origin Private File System is required (Chrome 108+, Safari 16.4+, Firefox 111+)"
        );
    }
    const params = new URL(globalThis.location.href).searchParams;
    const check = params.get("check") === "1";
    const directory = check ? CHECK_DIRECTORY : getDirectory(params);
    const database = await openDatabase({ directory, clear: check });
    const { version, reset } = prepareSchema(database.db);
    purgeWithdrawn(database.db);
    handleRequests(database, directory);
    if (check) {
        handleSelftest(database);
    }
    // Asked to the database itself: the answer proves that it runs queries
    endpoint.notify("ready", {
        sqliteVersion: database.db.selectValue("SELECT sqlite_version()"),
        schema: { version, reset },
    });
}

start().catch((error) => {
    if (!(error instanceof StorageError)) {
        // Unexpected: the whole error (stack, cause) in the console of the worker
        console.error(error);
    }
    endpoint.notify("failed", { error: serializeError(error, "open_failed") });
});
