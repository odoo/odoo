/* eslint-disable no-restricted-globals */

/**
 * Dedicated worker running SQLite WASM on top of OPFS for the PoS.
 *
 * This file is NOT part of the PoS bundles: it is the entry point of the
 * `point_of_sale.sqlite_worker_assets` bundle, started by
 * `@point_of_sale/app/models/utils/sqlite_db` from a blob URL of that bundle.
 *
 * The SQLite library itself (static/lib/sqlite-wasm) is a native ES module that
 * locates its .wasm through `import.meta.url`, so it cannot be bundled: it is
 * fetched (network first, then the PoS cache, see fetchCached) and imported from a
 * blob URL, its .wasm being given directly.
 *
 * Storage uses the "opfs-sahpool" VFS:
 *  - no COOP/COEP headers required (unlike the "opfs" VFS),
 *  - synchronous OPFS access handles => fast I/O,
 *  - exclusive lock: a given pool can only be opened by one tab/worker at a time.
 *
 * Every table is a key/value store: (key TEXT PRIMARY KEY, data TEXT JSON).
 *
 * Protocol: the main thread posts { id, method, args }, the worker answers
 * { id, result } or { id, error }.
 */

// Bump when the library in static/lib/sqlite-wasm is updated (cache busting).
const SQLITE_WASM_VERSION = "3.54.1-build1";
// Absolute: this worker is started from a blob URL, relative URLs would not resolve
const SQLITE_WASM_URL = `${self.location.origin}/point_of_sale/static/lib/sqlite-wasm`;

let sqlite3 = null;
let pool = null;
let db = null;
let dbFileName = null;
const keyPaths = new Map(); // table -> key field (ex: "id" or "uuid")

function quoteIdent(name) {
    return `"${String(name).replaceAll('"', '""')}"`;
}

function ensureReady() {
    if (!db) {
        throw new Error("SQLite worker not initialized, call init() first");
    }
}

function ensureTable(table) {
    db.exec(
        `CREATE TABLE IF NOT EXISTS ${quoteIdent(table)} (key TEXT PRIMARY KEY, data TEXT NOT NULL)`
    );
}

// Same cache as the PoS service worker (service_worker.js)
const CACHE_NAME = "odoo-pos-cache";

function libUrl(file) {
    return `${SQLITE_WASM_URL}/${file}?v=${SQLITE_WASM_VERSION}`;
}

/**
 * Network first, falling back on the PoS cache.
 *
 * The PoS service worker does not see the requests of this worker: its scope is
 * /pos/ while this worker runs from /web/assets/. Without this, the library would
 * only be available offline as long as it stays in the HTTP cache of the browser.
 */
async function fetchCached(url) {
    let cache = null;
    try {
        cache = await caches.open(CACHE_NAME);
    } catch {
        // Cache Storage unavailable (ex: private browsing): network only
    }
    let response;
    try {
        response = await fetch(url);
    } catch (error) {
        const cached = await cache?.match(url);
        if (cached) {
            return cached;
        }
        throw error;
    }
    if (response.ok) {
        await cache?.put(url, response.clone());
        return response;
    }
    // Server error (ex: 502 while restarting): keep using the cached copy
    return (await cache?.match(url)) || response;
}

async function loadSqlite() {
    const [moduleResponse, wasmResponse] = await Promise.all([
        fetchCached(libUrl("index.mjs")),
        fetchCached(libUrl("sqlite3.wasm")),
    ]);
    if (!moduleResponse.ok || !wasmResponse.ok) {
        throw new Error(
            `Could not load the SQLite library (${moduleResponse.status}, ${wasmResponse.status})`
        );
    }
    // The module can come from the cache: import it from a blob URL instead of its own URL
    const moduleUrl = URL.createObjectURL(
        new Blob([await moduleResponse.text()], { type: "text/javascript" })
    );
    let sqlite3InitModule;
    try {
        ({ default: sqlite3InitModule } = await import(moduleUrl));
    } finally {
        URL.revokeObjectURL(moduleUrl);
    }
    return sqlite3InitModule({
        // Given directly: the module would otherwise fetch it outside of the cache
        wasmBinary: await wasmResponse.arrayBuffer(),
        // Still required: import.meta.url is now a blob URL, unusable to resolve files
        locateFile: (file) => libUrl(file),
    });
}

const methods = {
    /**
     * @param {string} dbName name of the PoS database (one SQLite file per PoS config)
     * @param {Array<[string, string]>} stores list of [keyPath, table] (same format as IndexedDB)
     */
    async init(dbName, stores = []) {
        const safeName = String(dbName).replace(/[^a-zA-Z0-9_-]/g, "_");
        if (!sqlite3) {
            sqlite3 = await loadSqlite();
        }
        if (!pool) {
            // One pool (= one OPFS directory) per PoS database, so that two PoS configs
            // opened in two tabs do not fight for the same access handles.
            pool = await sqlite3.installOpfsSAHPoolVfs({
                name: `pos-${safeName}`,
                initialCapacity: 6,
            });
            await pool.reserveMinimumCapacity(6);
        }
        if (!db) {
            dbFileName = `/${safeName}.sqlite3`;
            db = new pool.OpfsSAHPoolDb(dbFileName);
            // No WAL with this VFS. FULL = sync on each commit (paid orders must survive a crash).
            db.exec("PRAGMA journal_mode = TRUNCATE; PRAGMA synchronous = FULL;");
        }
        if (stores.length) {
            // Same schema sync as IndexedDB's onupgradeneeded: create the expected
            // tables, drop the ones of models that are not loaded anymore (ex: module
            // uninstalled).
            const expected = new Set(stores.map(([, table]) => table));
            keyPaths.clear();
            db.transaction(() => {
                for (const [keyPath, table] of stores) {
                    keyPaths.set(table, keyPath);
                    ensureTable(table);
                }
                const existing = db.selectValues(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                );
                for (const table of existing) {
                    if (!expected.has(table)) {
                        db.exec(`DROP TABLE ${quoteIdent(table)}`);
                    }
                }
            });
        }
        return {
            version: sqlite3.version.libVersion,
            vfs: pool.vfsName,
            file: dbFileName,
            tables: stores.length,
        };
    },

    /** Upsert rows (same semantic as IndexedDB `put`). */
    put(table, rows) {
        ensureReady();
        if (!rows?.length) {
            return 0;
        }
        const keyPath = keyPaths.get(table) || "id";
        ensureTable(table);
        db.transaction(() => {
            const stmt = db.prepare(
                `INSERT OR REPLACE INTO ${quoteIdent(table)} (key, data) VALUES (?, ?)`
            );
            try {
                for (const row of rows) {
                    stmt.bind([String(row[keyPath]), JSON.stringify(row)]).stepReset();
                }
            } finally {
                stmt.finalize();
            }
        });
        return rows.length;
    },

    delete(table, keys) {
        ensureReady();
        if (!keys?.length) {
            return 0;
        }
        ensureTable(table);
        db.transaction(() => {
            const stmt = db.prepare(`DELETE FROM ${quoteIdent(table)} WHERE key = ?`);
            try {
                for (const key of keys) {
                    stmt.bind([String(key)]).stepReset();
                }
            } finally {
                stmt.finalize();
            }
        });
        return keys.length;
    },

    /** Same shape as IndexedDB.readAll(): { [table]: [records] } */
    readAll(tables = []) {
        ensureReady();
        const names = tables.length ? tables : [...keyPaths.keys()];
        const result = {};
        for (const table of names) {
            ensureTable(table);
            result[table] = db
                .selectValues(`SELECT data FROM ${quoteIdent(table)}`)
                .map((data) => JSON.parse(data));
        }
        return result;
    },

    /** { [table]: [keys] }, cheap, used to compare with IndexedDB. */
    readKeys(tables = []) {
        ensureReady();
        const names = tables.length ? tables : [...keyPaths.keys()];
        const result = {};
        for (const table of names) {
            ensureTable(table);
            result[table] = db.selectValues(`SELECT key FROM ${quoteIdent(table)}`);
        }
        return result;
    },

    /** Free SQL, for experiments from the console. */
    query(sql, bind = []) {
        ensureReady();
        return db.selectObjects(sql, bind);
    },

    stats() {
        ensureReady();
        const tables = {};
        const existing = db.selectValues("SELECT name FROM sqlite_master WHERE type = 'table'");
        for (const table of existing) {
            tables[table] = db.selectValue(`SELECT count(*) FROM ${quoteIdent(table)}`);
        }
        return {
            sizeBytes: db.selectValue("PRAGMA page_count") * db.selectValue("PRAGMA page_size"),
            wasmHeapBytes: sqlite3.wasm.heap8u().byteLength,
            poolCapacity: pool.getCapacity(),
            poolFiles: pool.getFileNames(),
            tables,
        };
    },

    /** Uint8Array of the whole database file (open it with the sqlite3 CLI). */
    export() {
        ensureReady();
        return pool.exportFile(dbFileName);
    },

    reset() {
        if (db) {
            db.close();
            db = null;
        }
        if (pool && dbFileName) {
            pool.unlink(dbFileName);
        }
        keyPaths.clear();
        return true;
    },
};

// Messages are handled concurrently: every call waits for the pending init().
let initPromise = null;

self.addEventListener("message", async ({ data: { id, method, args } }) => {
    try {
        if (!Object.hasOwn(methods, method)) {
            throw new Error(`Unknown method ${method}`);
        }
        let result;
        let start;
        if (method === "init") {
            start = performance.now();
            initPromise = methods.init(...(args || []));
            result = await initPromise;
        } else {
            await initPromise;
            start = performance.now();
            result = await methods[method](...(args || []));
        }
        // ms: time spent in SQLite only (excludes queueing and postMessage)
        self.postMessage({ id, result, ms: performance.now() - start });
    } catch (error) {
        self.postMessage({ id, error: error?.message || String(error) });
    }
});
