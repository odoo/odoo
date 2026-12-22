// @odoo-module ignore
/**
 * Opens the local database of a PoS register: SQLite Wasm on the Origin Private File
 * System, through the "opfs-sahpool" VFS.
 *
 * The VFS keeps the files of its pool open for as long as the worker lives, and the
 * browser lets only one of them hold such a file: the database of a register is open in
 * one tab at a time.
 */
// Paths as served under /pos/storage/ (see controllers/storage.py), not as in the module
import sqlite3InitModule from "../lib/index.mjs";
import { StorageError } from "../protocol/errors.js";

// Path of the database inside the pool of the VFS (the pool maps it to its own files)
const DB_FILE = "/pos.sqlite3";

/**
 * @param {Object} params
 * @param {string} params.directory OPFS directory of this register's pool
 * @param {boolean} [params.clear=false] empty the pool first (the test pool of the diagnostic)
 * @returns {Promise<{ db: Object, pool: Object }>} `db`: the open database, an "oo1" DB of
 *     SQLite Wasm (exec, selectValue...); `pool`: the utility object of the VFS
 *     (getFileNames, getCapacity...), see installOpfsSAHPoolVfs() in lib/index.mjs
 */
export async function openDatabase({ directory, clear = false }) {
    const sqlite3 = await sqlite3InitModule();
    let pool;
    try {
        pool = await sqlite3.installOpfsSAHPoolVfs({
            directory,
            clearOnInit: clear,
            // By default, a failed install deletes the pool: the one of the tab that holds it
            preserveOnInitFailure: true,
        });
    } catch (error) {
        // A file of the pool is held by another worker (another tab of this register)
        if (hasCause(error, "NoModificationAllowedError")) {
            throw new StorageError(
                "already_open",
                "This register is already open in another tab or window of this browser"
            );
        }
        // OPFS exists but the browser denies it to this page (e.g. private browsing in
        // Firefox, or site data blocked)
        if (hasCause(error, "SecurityError")) {
            throw new StorageError(
                "storage_denied",
                `This browser denies the local storage to this site: ${error.message}`
            );
        }
        throw error;
    }
    const db = new pool.OpfsSAHPoolDb(DB_FILE);
    // journal_mode and synchronous keep their defaults (DELETE, FULL): a committed write is on
    // the disk, even if the device loses power. Measured with the writes of the orders: less
    // than 1 ms for an order and its lines, other settings save about 0.2 ms.
    db.exec(["PRAGMA temp_store = MEMORY;", "PRAGMA busy_timeout = 5000;"]);
    return { db, pool };
}

/** Whether the error, or one of its causes, has this name */
function hasCause(error, name) {
    for (let e = error; e; e = e.cause) {
        if (e.name === name) {
            return true;
        }
    }
    return false;
}
