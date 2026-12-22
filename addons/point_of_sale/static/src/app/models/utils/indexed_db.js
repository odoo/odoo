import { logPosMessage } from "@point_of_sale/app/utils/pretty_console_log";

const BATCH_SIZE = 500; // Can be adjusted based on performance testing
const TRANSACTION_TIMEOUT = 5000; // 5 seconds timeout for transactions
const CONSOLE_COLOR = "#3ba9ff";

export default class IndexedDB {
    constructor(dbName, dbVersion, dbStores, whenReady, onConnectionLost) {
        this.db = null;
        this.dbName = dbName;
        this.dbVersion = dbVersion;
        this.dbStores = dbStores;
        this.dbInstance = null;
        this.activeTransactions = new Set();
        this.onConnectionLost = onConnectionLost;
        this._isReconnecting = false;
        this._isClosing = false;
        this.databaseEventListener(whenReady);
    }

    databaseEventListener(whenReady) {
        const indexedDB =
            window.indexedDB || window.mozIndexedDB || window.webkitIndexedDB || window.msIndexedDB;

        if (!indexedDB) {
            const errMsg = "Your browser does not support IndexedDB. Data will not be saved.";
            logPosMessage("IndexedDB", "databaseEventListener", errMsg, CONSOLE_COLOR);
            console.error("Your browser does not support IndexedDB. Data will not be saved."); // Must crash on runbot
            return;
        }

        this.dbInstance = indexedDB;
        let dbInstance;
        if (this.dbVersion) {
            dbInstance = indexedDB.open(this.dbName, this.dbVersion);
        } else {
            dbInstance = indexedDB.open(this.dbName);
        }
        dbInstance.onerror = (event) => {
            this._isReconnecting = false;
            const err = event.target.error;
            const errMsg = err?.message || String(event.target.errorCode);
            logPosMessage(
                "IndexedDB",
                "databaseEventListener.onerror",
                `Error opening IndexedDB: ${errMsg}`,
                CONSOLE_COLOR,
                [],
                true
            );
            // Known iOS/Safari WebKit bug: the IDB server process was killed by the OS.
            // No reconnect will succeed — only a page reload restores the daemon.
            if (err?.message?.includes("Connection to Indexed Database server lost")) {
                this.onConnectionLost();
            }
        };
        dbInstance.onsuccess = (event) => {
            this.db = event.target.result;

            const actualStoreNames = this.db.objectStoreNames;
            const expectedStoreNames = new Set(this.dbStores.map(([, storeName]) => storeName));
            let needsUpgrade = false;

            for (const [, storeName] of this.dbStores) {
                if (!actualStoreNames.contains(storeName)) {
                    logPosMessage(
                        "IndexedDB",
                        "onsuccess",
                        `Schema mismatch: Store '${storeName}' is missing. Triggering upgrade.`,
                        CONSOLE_COLOR
                    );
                    needsUpgrade = true;
                    break;
                }
            }

            if (!needsUpgrade) {
                for (const storeName of actualStoreNames) {
                    if (!expectedStoreNames.has(storeName)) {
                        logPosMessage(
                            "IndexedDB",
                            "onsuccess",
                            `Schema mismatch: Store '${storeName}' is no longer expected (ex: module uninstalled). Triggering upgrade.`,
                            CONSOLE_COLOR
                        );
                        needsUpgrade = true;
                        break;
                    }
                }
            }

            if (needsUpgrade) {
                const newVersion = this.db.version + 1;
                this.db.close();
                this.db = null;
                this.dbVersion = newVersion;

                logPosMessage(
                    "IndexedDB",
                    "onsuccess",
                    `Upgrading from v${newVersion - 1} to v${newVersion}...`,
                    CONSOLE_COLOR
                );

                this.databaseEventListener(whenReady);
                return;
            }

            this._isClosing = false;
            this._setupVisibilityProbe();
            logPosMessage(
                "IndexedDB",
                "databaseEventListener",
                `IndexedDB ${this.dbName} Ready`,
                CONSOLE_COLOR
            );
            whenReady?.();
        };
        dbInstance.onupgradeneeded = (event) => {
            const db = event.target.result;
            const expectedStoreNames = new Set(this.dbStores.map(([, storeName]) => storeName));

            for (const [id, storeName] of this.dbStores) {
                if (!db.objectStoreNames.contains(storeName)) {
                    db.createObjectStore(storeName, { keyPath: id });
                }
            }

            // Drop stores for models that are no longer expected (ex: module uninstalled).
            for (const storeName of Array.from(db.objectStoreNames)) {
                if (!expectedStoreNames.has(storeName)) {
                    db.deleteObjectStore(storeName);
                }
            }
        };
    }

    async write(method, storeName, arrData) {
        const errors = [];
        // Batch processing for large arrays to avoid performance issues
        // or transaction failures due to large data sets
        for (let i = 0; i < arrData.length; i += BATCH_SIZE) {
            const batch = arrData.slice(i, i + BATCH_SIZE);
            const transaction = this.getNewTransaction([storeName], "readwrite");
            if (!transaction) {
                errors.push(new Error("Transaction could not be created"));
                break;
            }
            try {
                await this.processBatch(transaction, storeName, batch, method);
            } catch (error) {
                errors.push(error);
            }
        }
        if (errors.length) {
            logPosMessage(
                "IndexedDB",
                `${method}.failed`,
                `${errors.length} batch(es) failed on store ${storeName}: ${errors.join("; ")}`,
                CONSOLE_COLOR,
                [],
                true
            );
        }
        return !errors.length;
    }

    /**
     * Settles on the completion of the transaction: only then is the data committed.
     */
    async processBatch(transaction, storeName, batch, method) {
        let timeoutId;
        try {
            await new Promise((resolve, reject) => {
                transaction.oncomplete = resolve;
                transaction.onabort = () => reject(transaction.error);
                timeoutId = setTimeout(
                    () => reject(new Error("IndexedDB transaction timeout")),
                    TRANSACTION_TIMEOUT
                );

                const store = transaction.objectStore(storeName);
                for (const data of batch) {
                    try {
                        store[method](data);
                    } catch (error) {
                        if (error?.name !== "DataCloneError") {
                            throw error;
                        }
                        store[method](JSON.parse(JSON.stringify(data)));
                    }
                }
            });
        } catch (error) {
            try {
                transaction.abort();
            } catch {
                // The transaction is already aborted or committing
            }
            throw error;
        } finally {
            clearTimeout(timeoutId);
            this.activeTransactions.delete(transaction);
        }
    }

    getNewTransaction(dbStore, mode = "readwrite") {
        try {
            if (this._isClosing) {
                logPosMessage(
                    "IndexedDB",
                    "getNewTransaction.closing",
                    "db is closing, transaction skipped",
                    CONSOLE_COLOR
                );
                return false;
            }

            if (!this.db) {
                console.error("IndexedDB db is null"); // Must crash on runbot
                logPosMessage(
                    "IndexedDB",
                    "getNewTransaction.null",
                    "db is null",
                    CONSOLE_COLOR,
                    [],
                    true
                );
                console.error("IndexedDB db is null"); // Must crash on runbot
                this._attemptReconnect();
                return false;
            }

            const transaction = this.db.transaction(dbStore, mode);
            this.activeTransactions.add(transaction);
            return transaction;
        } catch (e) {
            console.error("Error creating transaction:", e); // Must crash on runbot
            logPosMessage(
                "IndexedDB",
                `getNewTransaction.${e.name}`,
                `Error creating transaction: ${e.message}`,
                CONSOLE_COLOR,
                [],
                true
            );
            if (e.name === "InvalidStateError") {
                this.db = null;
                this._attemptReconnect();
            }
            return false;
        }
    }

    _attemptReconnect() {
        if (this._isReconnecting) {
            return;
        }
        this._isReconnecting = true;
        if (this.db) {
            try {
                this.db.close();
            } catch {
                // already closed
            }
            this.db = null;
        }
        setTimeout(() => {
            this.databaseEventListener(() => {
                this._isReconnecting = false;
            });
        }, 3000);
    }

    _setupVisibilityProbe() {
        if (this._visibilityProbeAttached) {
            return;
        }
        this._visibilityProbeAttached = true;
        document.addEventListener("visibilitychange", () => {
            if (document.visibilityState !== "visible" || !this.db) {
                return;
            }
            try {
                this.db.transaction([this.dbStores[0][1]], "readonly").abort();
            } catch (e) {
                logPosMessage(
                    "IndexedDB",
                    "visibilityProbe.catch",
                    e?.message || "probe transaction failed",
                    CONSOLE_COLOR,
                    [],
                    true
                );
                this.db = null;
                this._attemptReconnect();
            }
        });
    }

    reset() {
        return new Promise((resolve) => {
            this._isClosing = true;
            if (this.db) {
                this.db.close();
                this.db = null;
            }

            if (!this.dbInstance) {
                return resolve(true);
            }

            const timeout = setTimeout(() => {
                logPosMessage(
                    "IndexedDB",
                    "reset",
                    "Timeout: Database reset took too long",
                    CONSOLE_COLOR
                );
                resolve(false);
            }, 3000);

            const request = this.dbInstance.deleteDatabase(this.dbName);

            request.onsuccess = () => {
                logPosMessage("IndexedDB", "reset", "Database deleted successfully", CONSOLE_COLOR);
                clearTimeout(timeout);
                resolve(true);
            };

            request.onerror = (event) => {
                logPosMessage(
                    "IndexedDB",
                    "reset",
                    `Error deleting DB: ${event.target.error}`,
                    CONSOLE_COLOR
                );
                clearTimeout(timeout);
                resolve(false);
            };

            request.onblocked = () => {
                logPosMessage("IndexedDB", "reset", "Blocked deleting DB", CONSOLE_COLOR);
                clearTimeout(timeout);
                resolve(false);
            };
        });
    }

    create(storeName, arrData) {
        return this.write("put", storeName, arrData);
    }
    async readAllExceptStores(storeToIgnores = []) {
        const allStoreNames = this.dbStores.map((store) => store[1]);
        const storeNames =
            storeToIgnores.length > 0
                ? allStoreNames.filter((s) => !storeToIgnores.includes(s))
                : allStoreNames;
        return this.readAll(storeNames);
    }

    /**
     * Sends the `[name, request]` pairs of `getRequests` in one transaction and resolves to the
     * results by name, without the failed ones, or to false without transaction or after `timeout`.
     */
    _read(storeNames, getRequests, label, { timeout = 0, retry = 0 } = {}) {
        const transaction = this.getNewTransaction(storeNames, "readonly");

        if (!transaction && retry < 5) {
            return this._read(storeNames, getRequests, label, { timeout, retry: retry + 1 });
        } else if (!transaction) {
            return Promise.resolve(false);
        }

        const removeTransaction = () => {
            this.activeTransactions.delete(transaction);
        };

        transaction.oncomplete = removeTransaction;
        transaction.onabort = removeTransaction;
        transaction.onerror = removeTransaction;

        const promises = getRequests(transaction).map(
            ([name, request]) =>
                new Promise((resolve, reject) => {
                    request.onerror = (event) => {
                        logPosMessage(
                            "IndexedDB",
                            label,
                            `Error reading ${name} from ${storeNames}: ${event.target.error}`,
                            CONSOLE_COLOR
                        );
                        reject(event.target.error);
                    };
                    request.onsuccess = (event) => resolve([name, event.target.result]);
                })
        );

        const readPromise = Promise.allSettled(promises).then((results) =>
            Object.fromEntries(
                results
                    .filter((result) => result.status === "fulfilled")
                    .map((result) => result.value)
            )
        );
        return timeout
            ? this._abortOnTimeout(transaction, readPromise, label, timeout)
            : readPromise;
    }

    /**
     * An open read would make the next writes on its stores wait.
     */
    async _abortOnTimeout(transaction, readPromise, label, timeout) {
        let timeoutId;
        const timeoutPromise = new Promise((resolve) => {
            timeoutId = setTimeout(() => {
                logPosMessage("IndexedDB", label, "Read timeout", CONSOLE_COLOR, [], true);
                resolve(false);
                this.activeTransactions.delete(transaction);
                try {
                    transaction.abort();
                } catch {
                    // The transaction is already aborted or committing
                }
            }, timeout);
        });
        const result = await Promise.race([readPromise, timeoutPromise]);
        clearTimeout(timeoutId);
        return result;
    }

    readAll(store = []) {
        const storeNames = store.length > 0 ? store : this.dbStores.map((store) => store[1]);
        return this._read(
            storeNames,
            (transaction) =>
                storeNames.map((name) => [name, transaction.objectStore(name).getAll()]),
            "readAll"
        );
    }

    /**
     * Resolves to the keys by store, or to false when they could not be read in time.
     */
    readAllKeys(storeNames) {
        return this._read(
            storeNames,
            (transaction) =>
                storeNames.map((name) => [name, transaction.objectStore(name).getAllKeys()]),
            "readAllKeys",
            { timeout: TRANSACTION_TIMEOUT }
        );
    }

    /**
     * Resolves to the records by key (undefined for a missing one), or to false when they
     * could not all be read in time.
     */
    async readByKeys(storeName, keys) {
        const recordsByKey = await this._read(
            [storeName],
            (transaction) => keys.map((key) => [key, transaction.objectStore(storeName).get(key)]),
            "readByKeys",
            { timeout: TRANSACTION_TIMEOUT }
        );
        const allRead = recordsByKey && keys.every((key) => key in recordsByKey);
        return allRead ? recordsByKey : false;
    }

    delete(storeName, keys) {
        return this.write("delete", storeName, keys);
    }
}
