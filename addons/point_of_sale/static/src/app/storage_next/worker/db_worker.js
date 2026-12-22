// @odoo-module ignore
/**
 * Entry point of the storage worker of the PoS, started by the page as a module worker (see
 * client/storage_client.js):
 *
 *     new Worker("/pos/storage/worker/db_worker.js?db=<database>&config=<pos.config id>",
 *                { type: "module" })
 *
 * It opens the local database of that register, then talks to the page through
 * protocol/endpoint.js. Its first event is one of:
 *     "ready"   { sqliteVersion, schema: { version, reset } }  reset: the database was
 *               created again, the PoS has to reload its data from the server
 *     "failed"  { error }  error codes: "opfs_unsupported" (the browser is too old),
 *               "bad_request" (missing or invalid parameters), "already_open" (the register
 *               is open in another tab), "storage_denied" (the browser denies OPFS to the
 *               site, e.g. private browsing), "open_failed" (unexpected)
 * Requests: "status".
 */
import { Endpoint } from "../protocol/endpoint.js";
import { serializeError, StorageError } from "../protocol/errors.js";
import { prepareSchema } from "./schema.js";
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

/** OPFS directory of the pool of a register: one per Odoo database and register */
function getDirectory() {
    const params = new URL(globalThis.location.href).searchParams;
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
    }));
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
    const directory = getDirectory();
    const database = await openDatabase({ directory });
    const { version, reset } = prepareSchema(database.db);
    handleRequests(database, directory);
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
