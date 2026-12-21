// @odoo-module ignore
/**
 * Entry point of the storage worker of the PoS, started by the page as a module worker:
 *
 *     new Worker("/pos/storage/worker/db_worker.js?db=<database>&config=<pos.config id>",
 *                { type: "module" })
 *
 * It opens the local database of that register and tells the page with one message:
 *     { type: "ready", sqliteVersion }
 *     { type: "error", code, message }
 * Error codes: "opfs_unsupported" (the browser is too old), "bad_request" (missing or
 * invalid parameters), "already_open" (the register is open in another tab), "open_failed".
 * These messages become the first events of the protocol (storage_next/protocol/).
 */
import { openDatabase, StorageError } from "./sqlite.js";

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

/** The open database, used by the requests of the page (from step 1-5) */
let database = null;

/** Opens the database of the register, then answers the page, or tells it why it cannot */
async function start() {
    if (!supportsSyncOpfs()) {
        throw new StorageError(
            "opfs_unsupported",
            "This browser cannot run the local storage of the PoS: synchronous access to the " +
                "Origin Private File System is required (Chrome 108+, Safari 16.4+, Firefox 111+)"
        );
    }
    database = await openDatabase({ directory: getDirectory() });
    // Asked to the database itself: the answer proves that it runs queries
    const sqliteVersion = database.db.selectValue("SELECT sqlite_version()");
    globalThis.postMessage({ type: "ready", sqliteVersion });
}

start().catch((error) => {
    globalThis.postMessage({
        type: "error",
        code: error instanceof StorageError ? error.code : "open_failed",
        message: error.message || String(error),
    });
});
