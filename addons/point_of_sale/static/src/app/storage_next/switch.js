/**
 * Switch between the legacy storage (IndexedDB) and the new architecture of storage_next.
 *
 * The only file that knows both engines. In "legacy" mode it does nothing: the data plugin
 * runs as before. In "new" mode IndexedDB is never opened: an empty store takes its place
 * (createEmptyStore), and the methods of the data plugin that run the flows of the storage
 * are routed here to storage_next/flows/.
 *
 * Removed, with engine.js, once the new architecture replaces the legacy one.
 */

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { normalize } from "@web/core/l10n/utils";
import { user } from "@web/core/user";
import { PosDataPlugin } from "@point_of_sale/app/plugins/pos_data_plugin";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { getStorageEngine } from "@point_of_sale/app/storage_next/engine";
import { startRegisterStorage } from "@point_of_sale/app/storage_next/client/register_storage";
import {
    OrderStorage,
    prepareOrderTables,
    readOrderData,
} from "@point_of_sale/app/storage_next/flows/orders";
import { isServerModel, ServerCache } from "@point_of_sale/app/storage_next/flows/boot";
import { PRODUCT_PAGE, ProductPages } from "@point_of_sale/app/storage_next/flows/catalog";
import { CatalogDownload, START_DELAY } from "@point_of_sale/app/storage_next/flows/download";
import { afterFailedReplay, Outbox } from "@point_of_sale/app/storage_next/flows/outbox";
import {
    describeLoaded,
    findMissingRecords,
    PARTIAL_MODELS,
    productBarcodeSearch,
    readHotData,
} from "@point_of_sale/app/storage_next/flows/records";
import {
    createPartnerPages,
    createPartnerSearch,
    createProductSearch,
    MAX_PARTNERS,
    PARTNER_PAGE,
    partnerQuery,
} from "@point_of_sale/app/storage_next/flows/search";
import { warnMissingLinks } from "@point_of_sale/app/storage_next/missing_links";
import { setMissingRecordListener } from "@point_of_sale/app/models/related_models/model_classes";
import { PosCategory } from "@point_of_sale/app/models/pos_category";
import { PartnerList } from "@point_of_sale/app/screens/partner_list/partner_list";
import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";

/**
 * An object with the shape of the legacy IndexedDB store, in its place: it stores nothing.
 * The data plugin still calls it from its internal methods (e.g. cleanLocalData, which
 * deletes the records removed on the server): the server deletes go to the server cache,
 * writes succeed without storing, reads find nothing.
 *
 * @param {(model: string) => boolean} isOrderModel whether a model holds the orders of
 *     the register (pos.order, its lines, payments...), as opposed to the server data
 * @param {(model: string, keys: number[]) => void} onServerDelete receives the records
 *     removed on the server
 * @returns {Object} the store, as this.indexedDB
 */
export function createEmptyStore(isOrderModel, onServerDelete) {
    return {
        dbStores: [],
        // Read by the refresh() helper of the tours, which waits for no transaction to run
        activeTransactions: new Set(),
        async create() {
            return true;
        },
        async delete(model, keys) {
            // The orders are deleted by flows/orders.js
            if (keys?.length && !isOrderModel(model)) {
                onServerDelete(model, keys);
            }
            return true;
        },
        async readAll() {
            return {};
        },
        async readAllExceptStores() {
            return {};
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
        // The calls queued offline before the last reload, read while the data loads, and
        // put back in the queue as soon as read: ahead of the calls queued since the start,
        // before any sync of the outbox, and before the first heartbeat replays the queue
        this.outbox = new Outbox({ storage: this.storage });
        const queued = this.outbox.load((entries) => {
            const inQueue = new Set(this.network.unsyncData.map((entry) => entry.uuid));
            this.network.unsyncData.unshift(...entries.filter((e) => !inQueue.has(e.uuid)));
        }, this.bootStorage);
        const result = await super.initializeDataRelation(...arguments);
        await queued;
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
     * Calls the server; offline, the call may be queued (network.unsyncData): the outbox
     * keeps the queue.
     *
     * @param {Object} params the call (type, model, ids, values, method, args, kwargs...)
     * @returns {Promise<any>} what the server returns
     */
    async execute() {
        if (getStorageEngine() !== "new") {
            return super.execute(...arguments);
        }
        try {
            return await super.execute(...arguments);
        } finally {
            this.outbox?.sync(this.network.unsyncData);
        }
    },
    /**
     * Replays the calls queued offline: the outbox follows, replayed calls leave it. A call the
     * server refuses leaves the queue too, and the cashier is told: the next ones go on.
     *
     * @returns {Promise<void>}
     */
    async syncData() {
        if (getStorageEngine() !== "new") {
            return super.syncData(...arguments);
        }
        // One replay at a time: the first call of the queue is then the one that failed
        this.replaying ??= this.replayCalls(() => super.syncData(...arguments)).finally(() => {
            this.replaying = null;
            this.outbox?.sync(this.network.unsyncData);
        });
        return this.replaying;
    },
    /** Replays the queue until it is empty, or its first call has to wait for the next time */
    async replayCalls(replay) {
        for (;;) {
            try {
                return await replay();
            } catch (error) {
                const queue = this.network.unsyncData;
                const next = queue.length ? afterFailedReplay(error, queue[0].try) : "keep";
                if (next !== "drop") {
                    if (next === "retry") {
                        queue[0].try += 1;
                    }
                    throw error;
                }
                console.warn("[PoS storage: new] A call made offline is dropped:", queue[0], error);
                queue.shift();
                this.notification.add(
                    _t(
                        "A change made offline could not be applied: %s",
                        error.data?.message || error.message
                    ),
                    { title: _t("Change refused"), type: "danger", sticky: true }
                );
            }
        }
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
        this.indexedDB = createEmptyStore(
            (model) => model in this.opts.databaseTable,
            (model, keys) => this.serverCache.delete(model, keys)
        );
    },
    /**
     * Empties the local database, orders and offline queue included, as the legacy storage did
     * ("Reload Data", which asks first when paid orders are not synced). The page reloads
     * right after: the worker is stopped, nothing is written back meanwhile.
     *
     * @returns {Promise<void>}
     */
    async resetIndexedDB() {
        if (getStorageEngine() !== "new") {
            return super.resetIndexedDB(...arguments);
        }
        const storage = await this.bootStorage;
        try {
            await storage?.request("clear");
        } catch (error) {
            console.warn("[PoS storage: new] The local database could not be emptied:", error);
        }
        storage?.stop();
    },
    /**
     * The records missing in memory: from the local database first, then from the server, which
     * is only asked for those not found. Offline, the records given come back as they are,
     * rather than nothing. Each caller loads what this returns (the orders reloaded at boot,
     * the answers of the server...): the legacy storage did not notice, as it loaded the
     * orders through its cache too.
     *
     * @param {Object<string, Object[]>} recordMap records by model
     * @param {Object<string, Set>} [_idsMap] ids already asked to the server, by model (for
     *     the data plugin)
     * @param {Object<string, Object[]>} [acc] records gathered so far, by model
     * @returns {Promise<Object<string, Object[]>>} the records to load, by model
     */
    missingRecursive(recordMap, _idsMap = {}, acc = {}) {
        // Not async: the legacy mode keeps its exact timing
        if (getStorageEngine() !== "new") {
            return super.missingRecursive(...arguments);
        }
        return this.loadMissingFromCache(recordMap).then(() => {
            if (!this.network.offline) {
                return super.missingRecursive(...arguments);
            }
            for (const [model, records] of Object.entries(recordMap)) {
                acc[model] = (acc[model] || []).concat(records);
            }
            return acc;
        });
    },
    /**
     * Loads in memory the records these ones need and the local database keeps.
     *
     * @param {Object<string, Object[]>} recordMap records by model
     * @param {Object[]} [search] other records to look for (see findMissingRecords)
     * @returns {Promise<Object<string, Object[]>>} the records loaded, by model; never
     *     rejects: the server is asked instead
     */
    async loadMissingFromCache(recordMap, search = []) {
        const load = await this.readMissingFromCache(recordMap, search);
        try {
            return load();
        } catch (error) {
            console.warn("[PoS storage: new] The missing records could not be loaded:", error);
            return {};
        }
    },
    /**
     * As loadMissingFromCache, in two times: reads the records, then loads them when asked, e.g.
     * at once with what else changes on the screen.
     *
     * @param {Object<string, Object[]>} recordMap records by model
     * @param {Object[]} [search] see findMissingRecords
     * @returns {Promise<() => Object<string, Object[]>>} loads them, and gives them by model;
     *     never rejects
     */
    async readMissingFromCache(recordMap, search = []) {
        try {
            const found = await this.findInCache(recordMap, { search });
            return () => {
                // Received from the server meanwhile: more recent
                const missing = Object.entries(found)
                    .map(([model, records]) => [
                        model,
                        records.filter(({ id }) => !this.models[model].get(id)),
                    ])
                    .filter(([, records]) => records.length);
                return missing.length ? this.loadFromCache(Object.fromEntries(missing)) : {};
            };
        } catch (error) {
            console.warn("[PoS storage: new] The missing records could not be read:", error);
        }
        return () => ({});
    },
    /**
     * The records these ones need and the local database keeps, without loading them.
     *
     * @param {Object<string, Object[]>} recordMap records by model
     * @param {Object} [params] see findMissingRecords
     * @returns {Promise<Object<string, Object[]>>} none when the server is safer
     */
    async findInCache(recordMap, params = {}) {
        const cache = this.serverCache;
        if (!cache || (!this.network.offline && !cache.isReliable)) {
            return {};
        }
        return findMissingRecords(recordMap, {
            models: this.models,
            relations: this.relations,
            opts: this.opts,
            find: (requests) => cache.find(requests, this.bootStorage),
            ...params,
        });
    },
    /**
     * The data the PoS starts with. The server sends the open orders with it, but not their
     * products when it knows the local database keeps them: those not among the data are
     * added, as the PoS loads these orders without looking for what they miss.
     *
     * @returns {Promise<Object<string, Object[]>>} records by model
     */
    async loadInitialData() {
        if (getStorageEngine() !== "new") {
            return super.loadInitialData(...arguments);
        }
        const data = await super.loadInitialData(...arguments);
        if (!data) {
            return data;
        }
        const orders = Object.fromEntries(
            Object.entries(data).filter(([model]) => !isServerModel(model))
        );
        try {
            const missing = await this.findInCache(orders, {
                models: describeLoaded(data, Object.keys(this.relations || {})),
            });
            for (const [model, records] of Object.entries(missing)) {
                data[model] = (data[model] || []).concat(records);
            }
        } catch (error) {
            console.warn("[PoS storage: new] The missing records could not be read:", error);
        }
        return data;
    },
    /**
     * Loads in memory records of the local database. It does not change: what it was asked
     * (the searches, the products of a category) is not asked again.
     *
     * @param {Object<string, Object[]>} records by model
     * @returns {Object<string, Object[]>} the records in memory, by model
     */
    loadFromCache(records) {
        this.loadingFromCache = true;
        try {
            return this.models.connectNewData(records);
        } finally {
            this.loadingFromCache = false;
        }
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
     * In "new" mode, the products the server sends when the PoS starts: the first ones when the
     * local database keeps none; else none, but those the other records need. The PoS then
     * shows its first screen without waiting for the catalog, checked in the background (see
     * startCatalogChecks).
     *
     * @param {Object<string, Object[]>} localData
     * @returns {Object<string, Object>} see PosDataPlugin
     */
    initialSearchParams(localData) {
        if (getStorageEngine() !== "new") {
            return super.initialSearchParams(...arguments);
        }
        const isKept = localData["product.template"]?.length;
        return {
            "product.template": { catalog_limit: isKept ? 0 : odoo.storage_hot_products },
        };
    },
    /**
     * The server data kept locally, read once when the PoS starts (also offline): of the
     * catalog, only the hot set (see readHotData).
     *
     * @returns {Promise<Object<string, Object[]>>} records by model; none if it cannot be read
     */
    async getCachedServerDataFromIndexedDB() {
        if (getStorageEngine() !== "new") {
            return super.getCachedServerDataFromIndexedDB(...arguments);
        }
        try {
            return await readHotData({
                cache: this.serverCache,
                storage: this.bootStorage,
                fields: this.serverCacheParams,
                opts: this.opts,
                limit: odoo.storage_hot_products,
            });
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
     * from the data just read (cachedData), but for the products, checked in the background once
     * the PoS is shown (see startCatalogChecks); on demand, those in memory. Not those of the local
     * database: the server would not send a record that is only there, and nothing would load it.
     *
     * @param {string[]} [models] all the models of the PoS when empty
     * @param {Object<string, Object[]>} [cachedData] records already read
     * @returns {Promise<Object<string, Object<number, number>>>} {id: write_date in Unix
     *     seconds} by model
     */
    async getCachedServerIdsFromIndexedDB(models = [], cachedData = null) {
        if (getStorageEngine() !== "new") {
            return super.getCachedServerIdsFromIndexedDB(...arguments);
        }
        if (cachedData) {
            const checkedLater = new Set(PARTIAL_MODELS);
            const checkedNow = Object.entries(cachedData).filter(
                ([model]) => !checkedLater.has(model)
            );
            return super.getCachedServerIdsFromIndexedDB(models, Object.fromEntries(checkedNow));
        }
        const names = models.length ? models : Object.keys(this.relations || {});
        const inMemory = names
            .filter((name) => isServerModel(name) && this.models[name])
            .map((name) => [
                name,
                this.models[name]
                    .getAll()
                    .map(({ id, raw }) => ({ id, write_date: raw.write_date })),
            ]);
        return super.getCachedServerIdsFromIndexedDB(names, Object.fromEntries(inMemory));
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
        if (odoo.debug) {
            setMissingRecordListener(
                warnMissingLinks({
                    models: this.models,
                    find: (requests) => this.serverCache.find(requests),
                })
            );
        }
        // The orders are followed by flows/orders.js, the server records by flows/boot.js
        this.serverCache.follow(this.models, () => this.loadingFromCache);
        // The products and customers are searched, and the products listed, by the worker, in the records the cache
        // keeps: it writes those still noted before each search. In memory while the data of the
        // start is written, and once a write failed: the index lacks records
        const isReady = () => this.serverCache.booted;
        const prepare = async () => {
            await this.serverCache.flush();
            if (this.serverCache.incomplete) {
                throw new Error("the local database lacks records");
            }
        };
        this.productSearch = createProductSearch({
            storage: this.storage,
            prepare,
            isReady,
            load: (ids) => this.readLocalProducts(ids),
        });
        this.productPages = new ProductPages({
            storage: this.storage,
            prepare,
            isReady,
            load: (answer) => this.readListedProducts(answer),
        });
        // The customers found but not in memory are loaded from the local database
        const partners = this.models["res.partner"];
        this.partnerSearch = createPartnerSearch({
            storage: this.storage,
            prepare,
            isReady,
            getRecord: (id) => partners.get(id),
            load: (rows) => {
                if (rows.length) {
                    this.loadFromCache({
                        "res.partner": this.serverCache.toRecords("res.partner", rows),
                    });
                }
            },
        });
        this.partnerPages = createPartnerPages({
            storage: this.storage,
            prepare,
            isReady,
            getRecord: (id) => partners.get(id),
            load: async (ids) => {
                if (ids.length) {
                    await this.loadMissingFromCache({}, [
                        { model: "res.partner", field: "id", values: ids },
                    ]);
                }
            },
        });
        this.catalogDownload = new CatalogDownload({
            storage: this.storage,
            cache: this.serverCache,
            models: this.models,
            getRelations: () => this.relations,
            load: (records) => this.loadChangedCatalog(records),
            remove: (model, ids) => this.removeFromMemory(model, ids),
            onChange: () => {
                this.productSearch.markStale();
                this.productPages.markStale();
            },
        });
        for (const event of ["create", "update", "delete"]) {
            this.models["product.template"].addEventListener(event, () => {
                if (!this.loadingFromCache) {
                    this.productSearch.markStale();
                    this.productPages.markStale();
                }
            });
            partners.addEventListener(event, () => {
                if (!this.loadingFromCache) {
                    this.partnerSearch.markStale();
                    this.partnerPages.markStale();
                }
            });
        }
    },
    /**
     * In "new" mode, loads in memory the products the local database keeps, with their variants
     * and prices.
     *
     * @param {number[]} ids those in memory already are left as they are
     * @returns {Promise<void>}
     */
    async loadLocalProducts(ids) {
        if (getStorageEngine() !== "new") {
            return super.loadLocalProducts(...arguments);
        }
        const load = await this.readLocalProducts(ids);
        load();
    },
    /**
     * As loadLocalProducts, in two times (see readMissingFromCache).
     *
     * @param {number[]} ids
     * @returns {Promise<() => void>}
     */
    async readLocalProducts(ids) {
        const templates = this.models["product.template"];
        const missing = [...new Set(ids)].filter((id) => !templates.get(id));
        if (!missing.length) {
            return () => {};
        }
        return this.readMissingFromCache({}, [
            { model: "product.template", field: "id", values: missing },
        ]);
    },
    /**
     * Loads in memory records the worker changed in the local database (see flows/download.js),
     * with those they need.
     *
     * @param {Object<string, Object[]>} records by model
     * @returns {Promise<void>}
     */
    async loadChangedCatalog(records) {
        const needed = await this.findInCache(records);
        const all = { ...records };
        for (const [model, found] of Object.entries(needed)) {
            all[model] = (all[model] || []).concat(found);
        }
        this.loadFromCache(all);
    },
    /**
     * Takes records out of memory: the local database does not keep them any more.
     *
     * @param {string} model
     * @param {number[]} ids
     */
    removeFromMemory(model, ids) {
        const records = ids.map((id) => this.models[model].get(id));
        const pricelists = new Set(records.map((record) => record.pricelist_id).filter(Boolean));
        this.loadingFromCache = true;
        try {
            this.models[model].deleteMany(records);
        } finally {
            this.loadingFromCache = false;
        }
        // Their rules are indexed again, without those deleted
        pricelists.forEach((pricelist) => pricelist.setup());
    },
    /**
     * Checks the catalog in the background, once the PoS is shown, then when the network comes
     * back.
     */
    startCatalogChecks() {
        setTimeout(() => this.network.offline || this.refreshCatalog(), START_DELAY);
        window.addEventListener("pos-network-online", () => {
            if (this.catalogDownload?.isDue) {
                this.refreshCatalog();
            }
        });
    },
    /**
     * Compares the catalog of the local database with the server, and downloads what changed, in
     * the background (see flows/download.js).
     *
     * @returns {Promise<?Object>} see CatalogDownload.run; null in legacy mode
     */
    async refreshCatalog() {
        if (getStorageEngine() !== "new" || !this.catalogDownload) {
            return null;
        }
        return this.catalogDownload.run({
            sessionId: odoo.pos_session_id,
            context: user.context,
        });
    },
    /**
     * Reads the products the worker listed and the screen shows, with their variants and prices,
     * when they are not in memory.
     *
     * @param {Object} answer see listProducts of worker/catalog.js
     * @returns {Promise<() => void>} loads them in memory, and notes which categories have
     *     products
     */
    async readListedProducts({ groups, categories }) {
        const hidden = new Set(groups.flatMap((group) => group.hidden));
        const load = await this.readLocalProducts(
            groups.flatMap((group) => group.ids).filter((id) => !hidden.has(id))
        );
        const filled = new Set(categories);
        return () => {
            load();
            for (const category of this.models["pos.category"].getAll()) {
                if (Boolean(category.hasLocalProducts) !== filled.has(category.id)) {
                    category.hasLocalProducts = filled.has(category.id);
                }
            }
        };
    },
});

patch(PosStore.prototype, {
    /**
     * In "new" mode, the catalog is checked once the PoS is ready.
     *
     * @returns {Promise<any>} see PosStore
     */
    async initServerData() {
        const result = await super.initServerData(...arguments);
        if (getStorageEngine() === "new") {
            this.data.startCatalogChecks();
        }
        return result;
    },
    /**
     * In "new" mode, the products of a word as the worker finds and sorts them (see
     * flows/search.js), among those given: what the screen shows before the worker answers
     * stays meanwhile. The PoS searches in memory without the storage.
     *
     * @param {string} searchWord as typed
     * @param {Iterable<Object>} products the products to search among (all of them, or
     *     those of a category)
     * @returns {Object[]} the products found, in order
     */
    getProductsBySearchWord(searchWord, products) {
        const search = getStorageEngine() === "new" && this.data.productSearch;
        const ids = search
            ? search.results({
                  word: normalize(searchWord),
                  limit: PRODUCT_PAGE,
                  categories: this.selectedCategory?.getAllChildren().map(({ id }) => id) || null,
                  ...this.shownProductsParams,
              })
            : undefined;
        if (ids === undefined) {
            return super.getProductsBySearchWord(...arguments);
        }
        if (ids === null) {
            return [...products];
        }
        const given = new Map();
        for (const product of products) {
            given.set(product.id, product);
        }
        const local = this.localProducts.filter(({ id }) => given.has(id));
        return [
            ...super.getProductsBySearchWord(searchWord, local.values()),
            ...ids.map((id) => given.get(id)).filter(Boolean),
        ];
    },
    /**
     * In "new" mode, the price rules that come from the local database leave the order in
     * progress as it is: they come with a product just searched, or from the check of the
     * catalog (see flows/download.js), and no price changes under the eyes of the cashier.
     */
    applyNewPricelistRules() {
        if (!this.data.loadingFromCache) {
            super.applyNewPricelistRules(...arguments);
        }
    },
    /**
     * The products a module creates in memory only, with a text id (e.g. one per event): the
     * local database does not keep them, the worker does not find them.
     *
     * @returns {Object[]}
     */
    get localProducts() {
        return this.models["product.template"]
            .toRaw()
            .filter((product) => typeof product.id !== "number");
    },
    /** Which products the screen shows, as the worker expects it (see worker/catalog.js) */
    get shownProductsParams() {
        return {
            excluded: this.getExcludedProductIds(),
            available: (this.config.iface_available_categ_ids || []).map(({ id }) => id),
            special: this.config._pos_special_display_products_ids || [],
        };
    },
    /**
     * In "new" mode, without a word searched: the products of the category selected (or all of
     * them), as the worker lists them, by pages. The products shown before stay until it
     * answers, so that the screen is drawn once; if it is late, those in memory are shown
     * meanwhile. With a word, see getProductsBySearchWord.
     *
     * @returns {Object[]} see PosStore
     */
    get productsToDisplay() {
        if (getStorageEngine() !== "new" || this.searchProductWord.trim()) {
            return super.productsToDisplay;
        }
        // The next word shows the products as they are until the worker answers
        this.data.productSearch?.clear();
        if (this.config.iface_group_by_categ) {
            return super.productsToDisplay;
        }
        const category = this.selectedCategory;
        const excluded = this.getExcludedProductIds();
        const answer = this.listProducts([
            category ? category.getAllChildren().map(({ id }) => id) : null,
        ]);
        if (!answer) {
            return super.productsToDisplay;
        }
        if (!answer.current && !answer.isLate && this.shownProducts?.groups === answer.groups) {
            // Drawn already: nothing to compute until the worker answers
            return this.shownProducts.products;
        }
        if (answer.isLate) {
            const inMemory = super.productsToDisplay;
            if (inMemory.length) {
                return inMemory;
            }
        }
        // As filterExcludedProducts, without its limit
        const available = new Set((this.config.iface_available_categ_ids || []).map((c) => c.id));
        const templates = this.models["product.template"].toRaw();
        const categoryIds = new Set(category?.getAllChildren().map(({ id }) => id));
        const local = this.localProducts.filter(
            (product) => !category || product.pos_categ_ids.some(({ id }) => categoryIds.has(id))
        );
        const products = answer.groups
            .flatMap(({ ids }) => ids.map((id) => templates.get(id)))
            .concat(local)
            .filter(
                (product) =>
                    product?.canBeDisplayed &&
                    !excluded.includes(product.id) &&
                    !this.isProductExcludedByCategory(product, available)
            );
        if (!category && this.areAllProductsSpecial(products)) {
            return [];
        }
        const sorted = this.orderProductBySequenceAndFav(products);
        this.shownProducts = { groups: answer.groups, products: sorted };
        return sorted;
    },
    /**
     * In "new" mode, with the products grouped by category: the worker finds the first
     * products of each category, the PoS then shows them from memory as before.
     *
     * @returns {Array<[number|string, Object[]]>} see PosStore
     */
    get productToDisplayByCateg() {
        if (
            getStorageEngine() === "new" &&
            this.config.iface_group_by_categ &&
            !this.searchProductWord.trim()
        ) {
            const categories = this.selectedCategory
                ? [this.selectedCategory]
                : this.models["pos.category"].filter((category) => !category.parent_id);
            this.listProducts(
                categories.flatMap((category) => category.getAllChildren().map(({ id }) => [id]))
            );
        }
        return super.productToDisplayByCateg;
    },
    /**
     * Asks the worker for the products of the category selected (see ProductPages.get).
     *
     * @param {Array<?number[]>} groups the categories of each group; null: every product
     * @returns {?Object}
     */
    listProducts(groups) {
        return this.data.productPages?.get(this.selectedCategory?.id || 0, {
            groups,
            ...this.shownProductsParams,
        });
    },
    /**
     * In "new" mode, the exclusions between the variants also follow the products loaded later
     * from the local database, as loadNewProducts does for those of the server.
     *
     * @returns {Promise<void>}
     */
    async processProductAttributes() {
        await super.processProductAttributes(...arguments);
        if (getStorageEngine() !== "new") {
            return;
        }
        const values = this.models["product.template.attribute.value"];
        values.addEventListener("create", ({ ids }) => {
            this.productAttributesExclusion = this.computeProductAttributesExclusion(
                ids.map((id) => values.get(id)).filter(Boolean)
            );
        });
    },
});

/** How many more customers the list shows without a word, as PartnerList */
const PARTNER_LIST_STEP = 100;

patch(PartnerList.prototype, {
    /**
     * In "new" mode, the pages of results shown, for the word they were scrolled for (see
     * onScroll): another word starts again at one page.
     */
    setup() {
        super.setup(...arguments);
        this.state.partnerPages = { word: "", pages: 1 };
    },
    /**
     * The search of the customers of the worker, and its query for the word typed; none in
     * legacy mode, or without a word.
     *
     * @returns {?{ search: Object, query: Object }} see flows/search.js
     */
    get workerPartnerSearch() {
        const word = normalize(this.state.query?.trim() ?? "");
        const search = getStorageEngine() === "new" ? this.pos.data.partnerSearch : undefined;
        if (!search || !word) {
            search?.clear();
            return null;
        }
        const { word: scrolled, pages } = this.state.partnerPages;
        return { search, query: partnerQuery(word, scrolled === word ? pages : 1) };
    },
    /**
     * In "new" mode, with a word typed: one list, the customers the worker finds among all
     * those the local database keeps, sorted as the products, the selected one first; the
     * customers received from the server (Enter) are in it once kept. Without a word, see
     * getListedPartners. The PoS searches in memory without the storage, and until the worker
     * answered a first time.
     *
     * @param {Object[]} partners initialPartners, or the customers received from the server
     * @param {number} [limit] how many to show at most, when the PoS searches in memory
     * @returns {Object[]}
     */
    getPartners(partners, limit) {
        const worker = this.workerPartnerSearch;
        if (!worker && partners === this.initialPartners) {
            return this.getListedPartners(limit) || super.getPartners(...arguments);
        }
        const result = worker?.search.results(worker.query);
        if (!result) {
            return super.getPartners(...arguments);
        }
        if (partners !== this.initialPartners) {
            return [];
        }
        const selected = this.props.partner;
        if (!selected || !result.partners.includes(selected)) {
            return result.partners;
        }
        return [selected, ...result.partners.filter((partner) => partner !== selected)];
    },
    /**
     * In "new" mode, without a word: the first customers of the local database, sorted by
     * name, the selected one first. Those received from the server while the list is open stay
     * after them, as the PoS shows them.
     *
     * @param {number} limit how many to show at most
     * @returns {?Object[]} null: the PoS shows those in memory (a word is typed, no storage, or
     *     no answer of the worker yet)
     */
    getListedPartners(limit) {
        const pages = getStorageEngine() === "new" ? this.pos.data.partnerPages : undefined;
        if (!pages || this.state.query?.trim()) {
            return null;
        }
        const result = pages.results({ limit });
        if (!result) {
            return null;
        }
        const received = new Set(this.state.loadedPartners.map(({ id }) => id));
        const listed = result.partners.filter(({ id }) => !received.has(id));
        // The server may send again one of the list
        result.ids.forEach((id) => received.has(id) || this.loadedPartnerIds.add(id));
        const selected = this.props.partner;
        if (!selected || received.has(selected.id) || !result.ids.includes(selected.id)) {
            return listed;
        }
        return [selected, ...listed.filter((partner) => partner !== selected)];
    },
    /**
     * In "new" mode, without a word: the next page of the local database once the list is
     * scrolled near its end; once all are shown, the server is asked for others, as the PoS
     * does.
     *
     * @returns {boolean} whether the scroll was handled
     */
    scrollListedPartners() {
        const content = this.modalContent();
        const listed = getStorageEngine() === "new" && this.pos.data.partnerPages?.shown;
        if (!listed || this.state.query?.trim() || !content) {
            return false;
        }
        const isNearEnd = content.scrollTop + content.offsetHeight >= content.scrollHeight * 0.8;
        if (this.state.loading || !isNearEnd) {
            return true;
        }
        if (this.state.displayLimit < listed.ids.length) {
            this.state.displayLimit += PARTNER_LIST_STEP;
        } else if (listed.ids.length + this.state.loadedPartners.length < MAX_PARTNERS) {
            this.getNewPartners();
        }
        return true;
    },
    /**
     * In "new" mode, with a word typed: the next page of results, once the list is scrolled
     * near its end and the worker found more. Without a word, see scrollListedPartners.
     * Otherwise, the scroll event goes to the PoS.
     */
    onScroll() {
        const worker = this.workerPartnerSearch;
        if (!worker) {
            return this.scrollListedPartners() || super.onScroll(...arguments);
        }
        const content = this.modalContent();
        if (
            content &&
            content.scrollTop + content.offsetHeight >= content.scrollHeight * 0.8 &&
            worker.search.results(worker.query)?.more
        ) {
            const word = normalize(this.state.query.trim());
            this.state.partnerPages = { word, pages: worker.query.limit / PARTNER_PAGE + 1 };
        }
    },
});

/** Whether a barcode is the one of a record in memory; for a packaging, with its product */
const isInMemory = (models, { model, values }) =>
    values.some((barcode) => {
        const record = models[model].getBy("barcode", barcode);
        return record && (model !== "product.uom" || record.product_id);
    });

patch(PosCategory.prototype, {
    /**
     * In "new" mode, also a category whose products are only in the local database.
     *
     * @returns {boolean}
     */
    get hasProductsToShow() {
        return (
            super.hasProductsToShow ||
            this.getAllChildren().some((category) => category.hasLocalProducts)
        );
    },
});

patch(ProductScreen.prototype, {
    /** In "new" mode, the next page of products once the list is scrolled near its end */
    setup() {
        super.setup(...arguments);
        if (getStorageEngine() !== "new") {
            return;
        }
        const onScroll = this.onScroll;
        this.onScroll = (event) => {
            onScroll(event);
            const { scrollTop, clientHeight, scrollHeight } = event.target;
            if (
                !this.searchWord &&
                !this.pos.config.iface_group_by_categ &&
                scrollTop + clientHeight >= scrollHeight * 0.8
            ) {
                this.pos.data.productPages?.next(this.pos.selectedCategory?.id || 0);
            }
        };
    },
    /**
     * In "new" mode, a product missing in memory is loaded from the local database, if it keeps
     * it: the PoS then finds it in memory, without asking the server.
     *
     * @param {{ base_code: string }} code the barcode scanned
     * @returns {Promise<?Object>} the product
     */
    _getProductByBarcode(code) {
        const search = productBarcodeSearch(code.base_code);
        if (
            getStorageEngine() !== "new" ||
            search.some((request) => isInMemory(this.pos.models, request))
        ) {
            return super._getProductByBarcode(...arguments);
        }
        return this.pos.data
            .loadMissingFromCache({}, search)
            .then(() => super._getProductByBarcode(...arguments));
    },
    /**
     * In "new" mode, a customer missing in memory: as _getProductByBarcode.
     *
     * @param {{ code: string }} code the barcode scanned
     * @returns {Promise<?Object>} the customer
     */
    _getPartnerByBarcode(code) {
        const search = { model: "res.partner", field: "barcode", values: [code.code] };
        if (getStorageEngine() !== "new" || isInMemory(this.pos.models, search)) {
            return super._getPartnerByBarcode(...arguments);
        }
        return this.pos.data
            .loadMissingFromCache({}, [search])
            .then(() => super._getPartnerByBarcode(...arguments));
    },
});
