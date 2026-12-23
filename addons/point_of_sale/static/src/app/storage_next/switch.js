/**
 * Switch between the legacy storage (IndexedDB) and the new architecture of storage_next.
 *
 * The only file that knows both engines. In "legacy" mode it does nothing: the data plugin
 * runs as before. In "new" mode IndexedDB is never opened: until the flows are migrated,
 * an empty store takes its place, stores nothing and reports each flow it absorbs. Once a
 * flow is migrated, the method of the data plugin that runs it is routed here to
 * storage_next/flows/.
 *
 * Removed, with engine.js, once the new architecture replaces the legacy one.
 */

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { PosDataPlugin } from "@point_of_sale/app/plugins/pos_data_plugin";
import { getStorageEngine } from "@point_of_sale/app/storage_next/engine";
import { notMigrated } from "@point_of_sale/app/storage_next/not_migrated";
import { startRegisterStorage } from "@point_of_sale/app/storage_next/client/register_storage";
import {
    OrderStorage,
    prepareOrderTables,
    readOrderData,
} from "@point_of_sale/app/storage_next/flows/orders";
import { ServerCache } from "@point_of_sale/app/storage_next/flows/boot";

/**
 * An object with the shape of the legacy IndexedDB store, which stores nothing.
 *
 * The data plugin keeps calling it from its internal methods (e.g. cleanLocalData, which
 * both deletes stale records and builds the data the PoS starts with): writes succeed
 * without storing, reads find nothing.
 *
 * @param {(model: string) => boolean} isOrderModel whether a model holds the orders of
 *     the register (pos.order, its lines, payments...), as opposed to the server data
 * @param {?(model: string, keys: number[]) => void} [onServerDelete] receives the records
 *     removed on the server; none: they are reported
 * @returns {Object} the store, as this.indexedDB
 */
export function createNotMigratedStore(isOrderModel, onServerDelete = null) {
    // The records of the orders go through flows/orders.js, the server data through
    // flows/boot.js: a call that still reaches this store is reported
    const report = (model, detail) => {
        if (!isOrderModel(model)) {
            notMigrated("boot", `${model} records are ${detail}`);
        }
    };
    return {
        dbStores: [],
        // Read by the refresh() helper of the tours, which waits for no transaction to run
        activeTransactions: new Set(),
        async create(model, records) {
            if (records?.length) {
                report(model, "not stored locally");
            }
            return true;
        },
        async delete(model, keys) {
            if (!keys?.length || isOrderModel(model)) {
                return true;
            }
            // Records removed on the server (cleanLocalData): out of the cache too
            if (onServerDelete) {
                onServerDelete(model, keys);
            } else {
                report(model, "not deleted locally");
            }
            return true;
        },
        async readAll() {
            notMigrated("boot", "the local cache is not read, the PoS only starts online");
            return {};
        },
        async readAllExceptStores() {
            return this.readAll();
        },
        async reset() {
            return true;
        },
    };
}

/** ms the PoS waits for its local storage when it starts, before it starts without it */
export const BOOT_STORAGE_TIMEOUT = 10_000;

/**
 * The storage, as the start of the PoS waits for it: at most `timeout` ms. The worker starts
 * in well under a second; a worker that hangs (30 s before startStorage gives up) must not
 * hold the PoS that long. Later, the storage may still come, for the writes.
 *
 * @param {Promise<?Object>} storage the storage client, or null
 * @param {number} [timeout=BOOT_STORAGE_TIMEOUT] ms
 * @returns {Promise<?Object>} the client, or null if it did not come in time
 */
export function waitStorageAtStart(storage, timeout = BOOT_STORAGE_TIMEOUT) {
    let timer;
    const late = new Promise((resolve) => {
        timer = setTimeout(() => {
            console.warn(
                `[PoS storage: new] The local storage did not start in ${timeout} ms: ` +
                    "the PoS starts without its local data"
            );
            resolve(null);
        }, timeout);
    });
    return Promise.race([storage.finally(() => clearTimeout(timer)), late]);
}

patch(PosDataPlugin.prototype, {
    /**
     * In "new" mode, starts the storage of the register while the data loads.
     *
     * @returns {Promise<any>} what the data plugin returns
     */
    async initializeDataRelation() {
        if (getStorageEngine() !== "new") {
            return super.initializeDataRelation(...arguments);
        }
        // Here rather than in initIndexedDB, which may run twice; alongside the loading of the
        // data: the flows wait for it when they need it. A promise of the client, or of null.
        this.storage = startRegisterStorage({
            db: odoo.info.db,
            config: odoo.pos_config_id,
            files: odoo.storage_files,
            notification: this.notification,
        });
        // What the start reads (orders, server data, offline queue) waits for it 10 s at most
        this.bootStorage = waitStorageAtStart(this.storage);
        // The order storage starts while the data loads (getLocalDataFromIndexedDB), and
        // writes once the tables of the orders are ready
        let tablesPrepared;
        this.orderTablesReady = new Promise((resolve) => (tablesPrepared = resolve));
        const result = await super.initializeDataRelation(...arguments);
        // The fields of the models are known once the data is loaded. In the background: a
        // promise of the tables, or of null.
        this.storageTables = this.storage
            .then((storage) => storage && prepareOrderTables(storage, this.relations))
            .catch((error) => {
                console.warn(
                    "[PoS storage: new] The tables of the orders could not be prepared:",
                    error
                );
                this.notifyOrdersNotKept();
                return null;
            });
        tablesPrepared(
            Promise.all([this.storage, this.storageTables]).then(([storage, tables]) =>
                tables ? storage : null
            )
        );
        return result;
    },
    /** Tells the cashier, once, that a reload of the page could lose orders */
    notifyOrdersNotKept() {
        if (this.ordersNotKept) {
            return;
        }
        this.ordersNotKept = true;
        this.notification.add(
            _t(
                "Some orders could not be saved on this device. Do not reload the page until they are synchronized with the server."
            ),
            { title: _t("Local storage unavailable"), type: "warning", sticky: true }
        );
    },
    /**
     * The orders kept locally, reloaded once when the PoS starts: read from the local
     * database, then loaded by the usual mechanism of the PoS (records missing from memory,
     * orders the server lost, extensions of the modules).
     *
     * @param {Object<string, Object[]>|false} [data] records given by the caller (e.g. an
     *     import of the debug widget): loaded instead of the local database
     * @returns {Promise<Object<string, Object[]>>} the records loaded, by model
     */
    async getLocalDataFromIndexedDB(data = false) {
        if (getStorageEngine() !== "new") {
            return super.getLocalDataFromIndexedDB(...arguments);
        }
        if (!this.orderStorage) {
            this.orderStorage = new OrderStorage({
                models: this.models,
                ready: this.orderTablesReady,
                getRelations: () => this.relations,
                onNotKept: () => this.notifyOrdersNotKept(),
            });
            this.orderStorage.start();
        }
        if (data) {
            // Given by the caller (e.g. an import of the debug widget): no reload
            return super.getLocalDataFromIndexedDB(data);
        }
        let localData = {};
        const storage = await this.bootStorage;
        if (storage) {
            try {
                localData = await readOrderData(storage, this.relations);
            } catch (error) {
                console.warn(
                    "[PoS storage: new] The orders kept locally could not be read:",
                    error
                );
            }
        }
        return this.orderStorage.load(localData, () => super.getLocalDataFromIndexedDB(localData));
    },
    /**
     * Writes now every record of the orders (asked at key moments).
     *
     * @returns {Promise<Object<string, Object[]>>} the records written, by model
     */
    async synchronizeLocalDataInIndexedDB() {
        if (getStorageEngine() !== "new") {
            return super.synchronizeLocalDataInIndexedDB(...arguments);
        }
        // Asked at key moments (an order paid offline, the export of the local data...): every
        // record of the orders is written now, and the caller waits for it
        return this.orderStorage?.flushAll() ?? {};
    },
    /**
     * In "new" mode, the server cache (flows/boot.js) and an empty store in place of
     * IndexedDB, which is never opened: the records removed on the server go to the cache.
     *
     * @param {Object} params the models and their fields, as saved by the PoS
     *     (pos_data_params): how to read the server data back before load_data answers
     * @returns {Promise<void>}
     */
    async initIndexedDB(params) {
        if (getStorageEngine() !== "new") {
            return super.initIndexedDB(...arguments);
        }
        // The models and their fields, before the data is loaded: how to read the cache back
        this.serverCacheParams = params;
        this.serverCache ||= new ServerCache({
            storage: this.storage,
            getRelations: () => this.relations,
        });
        this.indexedDB = createNotMigratedStore(
            (model) => model in this.opts.databaseTable,
            (model, keys) => this.serverCache.delete(model, keys)
        );
    },
    /**
     * Offline, nothing can be fetched: the records given come back as they are, rather than
     * nothing. Each caller loads what this returns (the orders reloaded at boot, the answers
     * of the server...): the legacy storage did not notice, as it loaded the orders through
     * its cache too.
     *
     * @param {Object<string, Object[]>} recordMap records by model
     * @param {Object<string, Set>} [_idsMap] ids already asked to the server, by model (for
     *     the data plugin)
     * @param {Object<string, Object[]>} [acc] records gathered so far, by model
     * @returns {Promise<Object<string, Object[]>>} the records to load, by model
     */
    async missingRecursive(recordMap, _idsMap = {}, acc = {}) {
        if (getStorageEngine() !== "new" || !this.network.offline) {
            return super.missingRecursive(...arguments);
        }
        for (const [model, records] of Object.entries(recordMap)) {
            acc[model] = (acc[model] || []).concat(records);
        }
        return acc;
    },
    /**
     * Deletes the orders the server lost. Offline, the server cannot say which: checked at
     * the next online start.
     *
     * @param {Object<string, Object[]>} results the records just loaded, by model
     * @returns {Promise<void>}
     */
    async checkAndDeleteMissingOrders() {
        if (getStorageEngine() === "new" && this.network.offline) {
            return;
        }
        return super.checkAndDeleteMissingOrders(...arguments);
    },
    /**
     * The server data kept locally, read once when the PoS starts (also offline).
     *
     * @returns {Promise<Object<string, Object[]>>} records by model; none if it cannot be read
     */
    async getCachedServerDataFromIndexedDB() {
        if (getStorageEngine() !== "new") {
            return super.getCachedServerDataFromIndexedDB(...arguments);
        }
        try {
            return await this.serverCache.read(this.serverCacheParams, this.bootStorage);
        } catch (error) {
            console.warn(
                "[PoS storage: new] The server data kept locally could not be read:",
                error
            );
            return {};
        }
    },
    /**
     * Which records the PoS has already, for the server to send only what changed: at boot
     * from the data just read (cachedData), on demand from the cache itself.
     *
     * @param {string[]} [models] all the models of the PoS when empty
     * @param {Object<string, Object[]>} [cachedData] records already read
     * @returns {Promise<Object<string, Object<number, number>>>} {id: write_date in Unix
     *     seconds} by model
     */
    async getCachedServerIdsFromIndexedDB(models = [], cachedData = null) {
        if (getStorageEngine() !== "new" || cachedData) {
            return super.getCachedServerIdsFromIndexedDB(...arguments);
        }
        const names = models.length ? models : Object.keys(this.relations || {});
        try {
            return await this.serverCache.ids(names);
        } catch (error) {
            console.warn("[PoS storage: new] The records kept locally could not be listed:", error);
            return {};
        }
    },
    /**
     * Records received from the server (boot, on demand, write): kept locally, in the
     * background. The records of the orders are left to flows/orders.js.
     *
     * @param {Object<string, Object[]>} serverData records by model
     * @returns {Promise<void>} once written; never rejects
     */
    async synchronizeServerDataInIndexedDB(serverData = {}) {
        if (getStorageEngine() !== "new") {
            return super.synchronizeServerDataInIndexedDB(...arguments);
        }
        return this.serverCache?.write(serverData);
    },
    /**
     * Follows the changes of the records in memory once the data is loaded, to keep the local
     * database in sync with them.
     */
    initListeners() {
        if (getStorageEngine() !== "new") {
            return super.initListeners(...arguments);
        }
        // The legacy listeners write every change of the records into IndexedDB
        notMigrated("server_updates", "record changes are not stored locally");
    },
});
