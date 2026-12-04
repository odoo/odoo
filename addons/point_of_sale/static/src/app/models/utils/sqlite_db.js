import { getBundle } from "@web/core/assets";
import { logPosMessage } from "@point_of_sale/app/utils/pretty_console_log";

/**
 * PoC: main-thread client for the SQLite WASM + OPFS worker
 * (see point_of_sale/static/src/workers/sqlite_worker.js, served as the
 * `point_of_sale.sqlite_worker_assets` bundle).
 *
 * Exposes the same API as IndexedDB (create / delete / readAll / readAllExceptStores /
 * reset / dbStores) so that it can be swapped behind the data service.
 *
 * Modes, chosen with the `pos_sqlite` URL parameter (persisted in localStorage):
 *  - `?pos_sqlite=1`: mirror. IndexedDB stays the storage, every write is replayed in
 *    SQLite, reads still come from IndexedDB.
 *  - `?pos_sqlite=only`: SQLite replaces IndexedDB for reads and writes. IndexedDB is
 *    not touched anymore (it keeps its data from before the switch).
 *  - `?pos_sqlite=0`: back to IndexedDB only.
 *
 * From the browser console:
 *   const sql = posmodel.data.sqliteDB;
 *   await sql.stats();
 *   await sql.compareWith(posmodel.data.indexedDB);
 *   await sql.query("SELECT key, json_extract(data, '$.state') FROM 'pos.order'");
 *   await sql.benchmark(50000);
 *   await sql.download();
 *   sql.mirrorStats;
 */

const WORKER_BUNDLE = "point_of_sale.sqlite_worker_assets";
const STORAGE_KEY = "pos.sqlite_mode";
const CONSOLE_COLOR = "#0f80cc";
// Loading the worker + wasm and opening OPFS takes < 1s, even on low-end tablets
const INIT_TIMEOUT = 20000;
const URL_MODES = { 1: "mirror", mirror: "mirror", only: "only", 0: "off", off: "off" };

/**
 * @returns {"off" | "mirror" | "only"}
 */
export function getSqliteMode() {
    try {
        const mode = URL_MODES[new URLSearchParams(window.location.search).get("pos_sqlite")];
        if (mode === "off") {
            localStorage.removeItem(STORAGE_KEY);
        } else if (mode) {
            localStorage.setItem(STORAGE_KEY, mode);
        }
        const stored = localStorage.getItem(STORAGE_KEY);
        return stored === "mirror" || stored === "only" ? stored : "off";
    } catch {
        return "off";
    }
}

export default class SqliteDB {
    constructor(dbName, dbStores) {
        this.dbName = dbName;
        this.dbStores = dbStores;
        this.seq = 0;
        this.pending = new Map();
        this.workerTime = {};
        this.workerPromise = this._startWorker();
        this.ready = this.init(dbStores);
    }

    async _startWorker() {
        // The bundle URL contains its hash: a new worker version is never served from cache.
        const { jsLibs } = await getBundle(WORKER_BUNDLE);
        // The script request of `new Worker(url)` is not seen by the PoS service worker
        // (/web/assets/ is out of its /pos/ scope): offline, it would only work as long as
        // the script stays in the HTTP cache. Fetched from the page, it goes through the
        // service worker and its cache, the worker is then started from a blob URL.
        const response = await fetch(jsLibs[0]);
        if (!response.ok) {
            throw new Error(`Could not load the SQLite worker (${response.status})`);
        }
        // Not revoked: one worker per session, and it must stay loadable until it starts
        const scriptUrl = URL.createObjectURL(
            new Blob([await response.text()], { type: "text/javascript" })
        );
        const worker = new Worker(scriptUrl, { name: "odoo:pos_sqlite_worker" });
        worker.onmessage = ({ data }) => this._onMessage(data);
        worker.onerror = (ev) => {
            // Ex: script error at load time. The worker will never answer: fail the pending
            // calls instead of letting the PoS wait forever.
            const error = new Error(`SQLite worker error: ${ev.message || "failed to start"}`);
            logPosMessage("SQLite", "worker", error.message, CONSOLE_COLOR, [], true);
            this._rejectPending(error);
        };
        this.worker = worker;
        return worker;
    }

    _rejectPending(error) {
        for (const call of this.pending.values()) {
            call.reject(error);
        }
        this.pending.clear();
    }

    _onMessage({ id, result, error, ms }) {
        const call = this.pending.get(id);
        if (!call) {
            return;
        }
        this.pending.delete(id);
        // Cumulated time spent inside SQLite, per method (excludes queueing / postMessage)
        this.workerTime[call.method] = (this.workerTime[call.method] || 0) + (ms || 0);
        if (error) {
            call.reject(new Error(`[SQLite ${call.method}] ${error}`));
        } else {
            call.resolve(result);
        }
    }

    async call(method, ...args) {
        const worker = await this.workerPromise;
        return new Promise((resolve, reject) => {
            const id = ++this.seq;
            this.pending.set(id, { resolve, reject, method });
            worker.postMessage({ id, method, args });
        });
    }

    async init(dbStores) {
        this.dbStores = dbStores;
        const start = performance.now();
        let timeoutId;
        try {
            // Last resort against a worker that never answers: the PoS start waits for it
            const timeout = new Promise((_, reject) => {
                timeoutId = setTimeout(
                    () => reject(new Error(`SQLite init timeout (${INIT_TIMEOUT / 1000}s)`)),
                    INIT_TIMEOUT
                );
            });
            const info = await Promise.race([this.call("init", this.dbName, dbStores), timeout]);
            const ms = Math.round(performance.now() - start);
            const where = `${info.vfs}${info.file}, ${info.tables} tables`;
            logPosMessage(
                "SQLite",
                "init",
                `SQLite ${info.version} ready (${where}) in ${ms}ms`,
                CONSOLE_COLOR
            );
            return info;
        } catch (error) {
            logPosMessage("SQLite", "init", error.message, CONSOLE_COLOR, [], true);
            throw error;
        } finally {
            clearTimeout(timeoutId);
        }
    }

    // --- IndexedDB-compatible API -------------------------------------------------

    /**
     * Same contract as IndexedDB.write(): never throws, settles once the SQLite
     * transaction is committed.
     *
     * @returns {Promise<boolean>} whether every record was written
     */
    async write(method, storeName, arr) {
        if (!arr?.length) {
            return true;
        }
        try {
            await this.call(method, storeName, arr);
            return true;
        } catch (error) {
            logPosMessage(
                "SQLite",
                `${method}.failed`,
                `${arr.length} record(s) on table ${storeName}: ${error.message}`,
                CONSOLE_COLOR,
                [],
                true
            );
            return false;
        }
    }

    create(storeName, arrData) {
        return this.write("put", storeName, arrData);
    }

    delete(storeName, keys) {
        return this.write("delete", storeName, keys);
    }

    /**
     * Same contract as IndexedDB.readAll(): { [store]: [records] }, all stores when
     * `stores` is empty, `false` when the database cannot be read.
     */
    async readAll(stores = []) {
        try {
            return await this.call("readAll", stores);
        } catch (error) {
            logPosMessage("SQLite", "readAll", error.message, CONSOLE_COLOR, [], true);
            return false;
        }
    }

    readAllExceptStores(storesToIgnore = []) {
        const stores = this.dbStores
            .map(([, store]) => store)
            .filter((store) => !storesToIgnore.includes(store));
        return this.readAll(stores);
    }

    reset() {
        return this.call("reset");
    }

    // --- PoC tooling ----------------------------------------------------------------

    query(sql, bind = []) {
        return this.call("query", sql, bind);
    }

    stats() {
        return this.call("stats");
    }

    async download() {
        const bytes = await this.call("export");
        const url = URL.createObjectURL(new Blob([bytes], { type: "application/x-sqlite3" }));
        const a = Object.assign(document.createElement("a"), {
            href: url,
            download: `${this.dbName}.sqlite3`,
        });
        a.click();
        URL.revokeObjectURL(url);
        return bytes.byteLength;
    }

    /**
     * Compare the keys stored in IndexedDB and in SQLite, model by model.
     * Only models with a difference are returned (empty object = in sync).
     */
    async compareWith(indexedDB) {
        const tables = this.dbStores.map(([, table]) => table);
        const [idbData, sqlKeys] = await Promise.all([
            indexedDB.readAll(tables),
            this.call("readKeys", tables),
        ]);
        const diff = {};
        for (const [keyPath, table] of this.dbStores) {
            const idbKeys = new Set((idbData?.[table] || []).map((r) => String(r[keyPath])));
            const sqlSet = new Set(sqlKeys[table] || []);
            const missingInSqlite = [...idbKeys].filter((k) => !sqlSet.has(k));
            const extraInSqlite = [...sqlSet].filter((k) => !idbKeys.has(k));
            if (missingInSqlite.length || extraInSqlite.length) {
                diff[table] = {
                    indexedDB: idbKeys.size,
                    sqlite: sqlSet.size,
                    missingInSqlite,
                    extraInSqlite,
                };
            }
        }
        if (Object.keys(diff).length) {
            console.table(
                Object.fromEntries(
                    Object.entries(diff).map(([t, d]) => [
                        t,
                        { indexedDB: d.indexedDB, sqlite: d.sqlite },
                    ])
                )
            );
        } else {
            const msg = "IndexedDB and SQLite are in sync";
            logPosMessage("SQLite", "compareWith", msg, CONSOLE_COLOR);
        }
        return diff;
    }

    /**
     * Write/read `n` fake partners in SQLite and in a throwaway IndexedDB, and time both.
     * Does not touch the real PoS data.
     */
    async benchmark(n = 50000) {
        const rows = Array.from({ length: n }, (_, i) => ({
            id: i,
            name: `Partner ${i}`,
            email: `partner${i}@example.com`,
            phone: `+32470${String(i).padStart(6, "0")}`,
            street: `Street ${i % 500}`,
        }));
        const table = "__benchmark";
        const time = async (fn) => {
            const start = performance.now();
            const res = await fn();
            return [Math.round(performance.now() - start), res];
        };

        // SQLite
        await this.call(
            "delete",
            table,
            rows.map((r) => r.id)
        );
        const [sqlPut] = await time(() => this.call("put", table, rows));
        const [sqlRead] = await time(() => this.call("readAll", [table]));
        const [sqlSearch, found] = await time(() =>
            this.query(
                `SELECT data FROM ${table} WHERE json_extract(data, '$.name') LIKE ? LIMIT 50`,
                ["%123%"]
            )
        );
        await this.call(
            "delete",
            table,
            rows.map((r) => r.id)
        );

        // IndexedDB (throwaway database)
        const idbName = "__pos_sqlite_benchmark";
        const idb = await new Promise((resolve, reject) => {
            const req = indexedDB.open(idbName, 1);
            req.onupgradeneeded = () => req.result.createObjectStore(table, { keyPath: "id" });
            req.onsuccess = () => resolve(req.result);
            req.onerror = () => reject(req.error);
        });
        const idbTx = (mode, fn) =>
            new Promise((resolve, reject) => {
                const tx = idb.transaction(table, mode);
                const out = fn(tx.objectStore(table));
                tx.oncomplete = () => resolve(out?.result);
                tx.onerror = () => reject(tx.error);
            });
        const [idbPut] = await time(() =>
            idbTx("readwrite", (store) => rows.forEach((r) => store.put(r)))
        );
        const [idbRead] = await time(() => idbTx("readonly", (store) => store.getAll()));
        const [idbSearch] = await time(async () => {
            const all = await idbTx("readonly", (store) => store.getAll());
            return all.filter((r) => r.name.includes("123")).slice(0, 50);
        });
        idb.close();
        indexedDB.deleteDatabase(idbName);

        // What the PoS does today: filter records already loaded in memory.
        const [memSearch] = await time(() =>
            rows.filter((r) => r.name.includes("123")).slice(0, 50)
        );

        const result = {
            [`put ${n}`]: { sqlite: sqlPut, indexedDB: idbPut },
            [`readAll ${n}`]: { sqlite: sqlRead, indexedDB: idbRead },
            "search %123% (SQL / getAll+filter)": { sqlite: sqlSearch, indexedDB: idbSearch },
            "search %123% in memory (today)": { memory: memSearch },
        };
        console.table(result);
        logPosMessage("SQLite", "benchmark", `${found.length} rows found by search`, CONSOLE_COLOR);
        return result;
    }

    terminate() {
        this.worker?.terminate();
        for (const call of this.pending.values()) {
            call.reject(new Error("SQLite worker terminated"));
        }
        this.pending.clear();
    }
}

/**
 * Replay every IndexedDB write (create / delete / reset) into SQLite.
 * IndexedDB stays the source of truth: SQLite errors are logged, never thrown,
 * and IndexedDB never waits for SQLite.
 */
export function mirrorIndexedDBToSqlite(idb, sqliteDB) {
    const stats = {
        create: { calls: 0, rows: 0, idbMs: 0, sqliteMs: 0 },
        delete: { calls: 0, rows: 0, idbMs: 0, sqliteMs: 0 },
        errors: 0,
        // sqliteMs above = latency seen from the main thread (includes queueing behind
        // other calls), workerMs = time actually spent in SQLite.
        workerMs: sqliteDB.workerTime,
    };
    sqliteDB.mirrorStats = stats;

    const wrap = (method) => {
        const original = idb[method].bind(idb);
        idb[method] = (storeName, arr) => {
            if (!arr?.length) {
                return original(storeName, arr);
            }
            const s = stats[method];
            s.calls++;
            s.rows += arr.length;

            // Time measured once the worker is ready: writes issued during boot would
            // otherwise all count the worker + wasm startup.
            sqliteDB.ready
                .then(() => {
                    const sqlStart = performance.now();
                    // create/delete never throw, they resolve to false on failure (logged)
                    return sqliteDB[method](storeName, arr).then((ok) => {
                        s.sqliteMs += performance.now() - sqlStart;
                        if (!ok) {
                            stats.errors++;
                        }
                    });
                })
                .catch((error) => {
                    // sqliteDB.ready rejected: the worker could not be initialized
                    stats.errors++;
                    const where = `mirror.${method}`;
                    logPosMessage("SQLite", where, error.message, CONSOLE_COLOR, [], true);
                });

            const idbStart = performance.now();
            const res = original(storeName, arr);
            Promise.resolve(res).finally(() => (s.idbMs += performance.now() - idbStart));
            return res;
        };
    };
    wrap("create");
    wrap("delete");

    const originalReset = idb.reset.bind(idb);
    idb.reset = async () => {
        await sqliteDB.reset().catch((error) => {
            logPosMessage("SQLite", "mirror.reset", error.message, CONSOLE_COLOR, [], true);
        });
        return originalReset();
    };
    return idb;
}
