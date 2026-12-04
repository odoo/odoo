import { signal, Plugin, usePlugin, markRaw, proxy, onWillStart, useListener } from "@odoo/owl";
import { BusPlugin } from "@bus/services/bus_plugin";
import { ORM } from "@web/core/orm_plugin";
import { Mutex } from "@web/core/utils/concurrency";
import { debounce } from "@web/core/utils/timing";
import IndexedDB from "../models/utils/indexed_db";
import SqliteDB, { getSqliteMode, mirrorIndexedDBToSqlite } from "../models/utils/sqlite_db";
import { DataServiceOptions } from "../models/data_service_options";
import { getOnNotified, uuidv4 } from "@point_of_sale/utils";
import {
    ConnectionLostError,
    ConnectionAbortedError,
    rpc,
    rpcBus,
    RPCError,
} from "@web/core/network/rpc";
import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import DeviceIdentifierSequence from "../utils/devices_identifier_sequence";
import { logPosMessage } from "../utils/pretty_console_log";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { registerPythonTemplate } from "../utils/convert_python_template";
import { Base, createRelatedModels } from "@point_of_sale/app/models/related_models";
import { registry } from "@web/core/registry";
import { services } from "@web/core/services";
import { DebugModePlugin } from "@web/core/debug_mode_plugin";

const { DateTime } = luxon;
const CONSOLE_COLOR = "#28ffeb";
// Requests that can be safely aborted and replayed: read-only ones and
// idempotent calls (sync_from_ui matches existing orders by uuid).
const HEARTBEAT_INTERVAL = 10000;
const HEARTBEAT_RETRY_INTERVAL = 3000;
const HEARTBEAT_TIMEOUT = 10000;
const HEARTBEAT_MAX_FAILED_ATTEMPTS = 3;

export class PosDataPlugin extends Plugin {
    // Must stay above LocalizationPlugin (10) since loading records needs translations.
    static sequence = 20;

    debugMode = usePlugin(DebugModePlugin);
    bus = usePlugin(BusPlugin);
    orm = usePlugin(ORM);
    dialog = usePlugin(DialogPlugin);
    syncInProgress = signal(false);
    dataLoadedFromCache = signal(false);
    localUnsyncedPaidOrderUuids = signal.Set(new Set()); // UUIDs of paid orders written to IndexedDB but not yet confirmed synced to the server.
    storageFailureDialogShown = false;
    network = proxy({
        warningTriggered: false,
        offline: false,
        loading: true,
        unsyncData: [],
        failedStorages: new Set(), // Storages whose last write failed: "IndexedDB", "localStorage"
    });

    setup() {
        this.relations = [];
        this.channels = [];
        this.records = {};
        this.connectivity = {
            failedAttempts: 0,
            promises: new Map(),
            current: null,
            timeout: null,
        };

        this.mutex = markRaw(new Mutex());
        this.indexedDBMutex = markRaw(new Mutex());
        this.opts = new DataServiceOptions();
        this.debouncedSynchronizeLocalDataInIndexedDB = debounce(
            this.synchronizeLocalDataInIndexedDB.bind(this),
            300
        );

        this.initializeWebsocket();
        this.bus.addEventListener("BUS:CONNECT", this.reconnectWebSocket.bind(this));
        useListener(window, "offline", () => this.goOffline());
        useListener(window, "online", () => this.heartbeat());
        useListener(rpcBus, "RPC:RESPONSE", (ev) => this.onRpcResponse(ev.detail));

        onWillStart(async () => this._onWillStart());
    }

    async _onWillStart() {
        // No heartbeat before loading: a slow ping would load stale data from IndexedDB.
        // An unreachable server makes load_data fail fast and fallback on local data.
        await this.initializeDeviceIdentifier();
        await this.initializeDataRelation();
        this.heartbeat();
    }

    async initializeDeviceIdentifier() {
        this.device = new DeviceIdentifierSequence({ orm: this.orm });
        await this.device.initialize();
    }

    scheduleHeartbeat() {
        clearTimeout(this.connectivity.timeout);
        const probablyOffline = this.connectivity.failedAttempts || this.network.offline;
        const delay = probablyOffline ? HEARTBEAT_RETRY_INTERVAL : HEARTBEAT_INTERVAL;
        this.connectivity.timeout = setTimeout(() => this.heartbeat(), delay);
    }

    onRpcResponse({ error }) {
        if (error instanceof ConnectionAbortedError) {
            return;
        }
        if (error instanceof ConnectionLostError) {
            if (!this.connectivity.failedAttempts) {
                this.heartbeat();
            }
        } else if (this.network.offline) {
            this.heartbeat();
        } else {
            this.connectivity.failedAttempts = 0;
            this.scheduleHeartbeat();
        }
    }

    goOffline() {
        this.network.offline = true;
        for (const promise of this.connectivity.promises.values()) {
            promise?.abort?.();
        }
        this.connectivity.promises.clear();
    }

    /**
     * The browser will be considered as offline after 3 failed heartbeat attempts.
     * After 1 successful heartbeat, the browser will be considered online again.
     */
    async heartbeat() {
        if (this.connectivity.current) {
            return;
        }

        clearTimeout(this.connectivity.timeout);
        this.connectivity.current = rpc("/pos/ping", {}, { silent: true });
        const timer = setTimeout(() => this.connectivity.current.abort(), HEARTBEAT_TIMEOUT);
        let reachable = true;

        try {
            await this.connectivity.current;
        } catch (error) {
            // Any other error means the server answered, so it is reachable
            reachable = !(
                error instanceof ConnectionLostError || error instanceof ConnectionAbortedError
            );
        } finally {
            clearTimeout(timer);
            this.connectivity.current = null;
        }

        if (!reachable) {
            this.connectivity.failedAttempts += 1;
            if (
                this.connectivity.failedAttempts >= HEARTBEAT_MAX_FAILED_ATTEMPTS &&
                !this.network.offline
            ) {
                this.goOffline();
            }
            this.scheduleHeartbeat();
            return;
        }

        this.connectivity.failedAttempts = 0;
        this.network.warningTriggered = false;

        // Back online detection is based on whether the network was previously offline.
        // Its used to know when dispatching the "pos-network-online" event.
        const backOnline = this.network.offline;
        if (backOnline) {
            this.network.offline = false;
        }
        this.scheduleHeartbeat();

        // Listeners expect offline operations to be replayed before being notified
        try {
            await this.syncData();
        } catch (error) {
            logPosMessage(
                "DataService",
                "heartbeat",
                "Failed to replay offline operations",
                CONSOLE_COLOR,
                [error]
            );
        }

        if (backOnline) {
            window.dispatchEvent(new CustomEvent("pos-network-online"));
        }
    }

    initializeWebsocket() {
        this.onNotified = getOnNotified(this.bus, odoo.access_token);
    }

    reconnectWebSocket() {
        this.initializeWebsocket();
    }

    connectWebSocket(channel, method) {
        this.channels.push({
            channel,
            method,
        });

        this.onNotified(channel, method);
    }

    get databaseName() {
        return `point-of-sale-${odoo.pos_config_id}-${odoo.info?.db}`;
    }

    async resetIndexedDB() {
        // Remove data_server_date since it's used to determine the last time the data was loaded
        await this.indexedDB.reset();
    }

    async deleteRecordsInIndexedDB(model, ids) {
        return await this.indexedDB.delete(model, ids);
    }

    requestPersistentStorage() {
        // Ask the browser to exempt this origin's storage (incl. indexedDB) from
        // automatic eviction under disk pressure. Best-effort: the browser may
        // deny (or prompt, on Firefox), so don't await it in the startup path.
        if (navigator.storage?.persist) {
            navigator.storage.persisted().then(async (persisted) => {
                const granted = persisted || (await navigator.storage.persist());
                logPosMessage(
                    "DataService",
                    "requestPersistentStorage",
                    `Persistent storage ${granted ? "granted" : "denied by the browser"}`,
                    CONSOLE_COLOR
                );
            });
        }
    }

    async initIndexedDB(relations) {
        this.requestPersistentStorage();
        // This method initializes indexedDB with all models loaded into the PoS. The default key is ID.
        // But some models have another key configured in data_service_options.js. These models are
        // generally those that can be created in the frontend.
        const allModelNames = Array.from(
            new Set([...Object.keys(relations), ...Object.keys(this.opts.databaseTable)])
        );
        const models = allModelNames.map((model) => {
            const key = this.opts.databaseTable[model]?.key || "id";
            return [key, model];
        });

        const sqliteMode = getSqliteMode();
        // PoC: SQLite replaces IndexedDB (?pos_sqlite=only). Once it failed, stick to
        // IndexedDB for the whole session: initIndexedDB is called twice during loading.
        if (sqliteMode === "only" && !this.sqliteFailed) {
            if (await this.initSqliteStorage(models)) {
                return;
            }
        }

        // Ensure previous connection is closed to avoid blocking silently
        if (this.indexedDB?.db) {
            this.indexedDB.db.close();
        }

        await new Promise((resolve) => {
            this.indexedDB = new IndexedDB(this.databaseName, false, models, resolve, this.dialog);
        });
        if (sqliteMode === "mirror") {
            this.initSqliteMirror(models);
        }
    }

    /**
     * Start the SQLite worker, or re-init its schema if it is already running.
     * The worker is reused: the OPFS access handles are exclusive, a new worker would
     * fail to open the pool until the previous one has released them.
     */
    startSqlite(models) {
        if (this.sqliteDB) {
            this.sqliteDB.ready = this.sqliteDB.init(models);
        } else {
            this.sqliteDB = markRaw(new SqliteDB(this.databaseName, models));
        }
        return this.sqliteDB.ready;
    }

    /**
     * PoC (?pos_sqlite=only): use SQLite WASM + OPFS as the PoS storage instead of
     * IndexedDB. Falls back on IndexedDB (with an alert) if SQLite cannot be opened.
     *
     * @returns {Promise<boolean>} true if SQLite is used
     */
    async initSqliteStorage(models) {
        try {
            await this.startSqlite(models);
            this.indexedDB = this.sqliteDB;
            return true;
        } catch (error) {
            this.sqliteFailed = true;
            logPosMessage(
                "DataService",
                "initSqliteStorage",
                `SQLite unavailable, falling back on IndexedDB: ${error.message}`,
                CONSOLE_COLOR,
                [],
                true
            );
            window.alert(
                "[PoC SQLite] SQLite storage could not be opened, IndexedDB is used instead " +
                    "(its data may be older than the SQLite one).\n" +
                    "Is the PoS already open in another tab?\n\n" +
                    error.message
            );
            return false;
        }
    }

    /**
     * PoC: mirror every IndexedDB write into SQLite WASM + OPFS (enable with ?pos_sqlite=1).
     * Never blocks nor breaks the IndexedDB flow.
     */
    initSqliteMirror(models) {
        try {
            this.startSqlite(models).catch(() => {});
            mirrorIndexedDBToSqlite(this.indexedDB, this.sqliteDB);
        } catch (error) {
            logPosMessage(
                "DataService",
                "initSqliteMirror",
                `SQLite mirror disabled: ${error.message}`,
                CONSOLE_COLOR,
                [],
                true
            );
        }
    }

    /**
     * @param {Object<string, Object[]>} recordsByModel records serialized for IndexedDB
     * @returns {Promise<boolean>} whether every record was written
     */
    async writeLocalRecords(recordsByModel) {
        const failedModels = [];
        for (const [model, records] of Object.entries(recordsByModel)) {
            if (!(await this.indexedDB.create(model, records))) {
                failedModels.push(model);
            }
        }
        if (!failedModels.length) {
            return true;
        }
        this.reportStorageFailure(
            "IndexedDB",
            `Could not write ${failedModels.join(", ")} in IndexedDB: records only exist in memory`
        );
        return false;
    }

    /**
     * Data that could not be saved on this device only lives in this tab: show it in the
     * navbar until the storage is written again, and warn the cashier once.
     * @param {"IndexedDB"|"localStorage"} storage
     */
    reportStorageFailure(storage, message) {
        this.network.failedStorages.add(storage);
        logPosMessage("DataService", "reportStorageFailure", message, CONSOLE_COLOR, [], true);
        if (!this.storageFailureDialogShown) {
            this.storageFailureDialogShown = true;
            this.dialog.add(AlertDialog, {
                title: _t("Orders Could Not Be Saved Locally"),
                body: _t(
                    "Some orders could not be saved on this device and only exist in this browser tab. Do not reload or close this page before they have been synced."
                ),
            });
        }
    }

    async synchronizeLocalDataInIndexedDB() {
        return this.indexedDBMutex.exec(async () => await this._synchronizeLocalDataInIndexedDB());
    }

    /**
     * Private method that synchronizes local data and state in indexedDB.
     * DO NOT CALL THIS METHOD DIRECTLY, use synchronizeLocalDataInIndexedDB instead.
     */
    async _synchronizeLocalDataInIndexedDB() {
        // This methods will synchronize local data and state in indexedDB. This methods is mostly
        // used with models like pos.order, pos.order.line, pos.payment etc. These models are created
        // in the frontend and are not loaded from the backend.
        const modelsParams = Object.entries(this.opts.databaseTable);
        const data = {};
        const dataToKeep = {};
        const putRecords = (model, records) => {
            const key = this.opts.databaseTable[model].key;
            data[model] = records.map((r) => r.serializeForIndexedDB());
            dataToKeep[model] = new Set(records.map((r) => r[key]));
        };
        let orderlinesToKeep = [];

        for (const [model, params] of modelsParams) {
            if (!params.getRecordsBasedOnLines) {
                const recordsToPut = this.models[model]
                    .getAll()
                    .filter((record) => !params.condition(record));
                if (model === "pos.order.line") {
                    orderlinesToKeep = recordsToPut;
                }
                putRecords(model, recordsToPut);
            }
        }

        for (const [model, params] of modelsParams) {
            if (params.getRecordsBasedOnLines) {
                const recordsToPut = params.getRecordsBasedOnLines(orderlinesToKeep) || [];
                putRecords(model, [
                    ...new Map(recordsToPut.map((r) => [r[params.key], r])).values(),
                ]);
            }
        }

        if (!(await this.writeLocalRecords(data))) {
            // Pruning would delete the records that could not be written
            return data;
        }
        this.network.failedStorages.delete("IndexedDB");

        this.indexedDB.readAll(Object.keys(this.opts.databaseTable)).then((idbData) => {
            if (!idbData) {
                return;
            }

            for (const [model, records] of Object.entries(idbData)) {
                const key = this.opts.databaseTable[model].key;
                const keysToDelete = [];

                for (const record of records) {
                    const localRecord = this.models[model].get(record.id);
                    if (!localRecord || !dataToKeep[model].has(record[key])) {
                        keysToDelete.push(record[key]);
                    }
                }

                if (model === "pos.order") {
                    const idbOrdersByUuid = new Map(records.map((r) => [r[key], r]));
                    for (const trackedUuid of [...this.localUnsyncedPaidOrderUuids()]) {
                        const idbRecord = idbOrdersByUuid.get(trackedUuid);
                        if (!idbRecord) {
                            logPosMessage(
                                "IndexedDB",
                                "localUnsyncedPaidOrderUuids",
                                `Paid order ${trackedUuid} is flagged but not found in IndexedDB — potential data loss`,
                                CONSOLE_COLOR,
                                [],
                                true
                            );
                            continue;
                        }
                        const localRecord = this.models[model].get(idbRecord.id);
                        if (idbRecord.state === "paid" || !localRecord?.isUnsyncedPaid) {
                            // Remove guard when either:
                            // - the order is confirmed in IndexedDB in paid state (safe on reload), or
                            // - the order is no longer unsynced in memory (synced to server).
                            this.localUnsyncedPaidOrderUuids().delete(trackedUuid);
                        } else {
                            logPosMessage(
                                "IndexedDB",
                                "localUnsyncedPaidOrderUuids",
                                `Paid order ${trackedUuid} is in IndexedDB but has state "${idbRecord.state}" instead of "paid"`,
                                CONSOLE_COLOR,
                                [],
                                true
                            );
                        }
                    }
                }

                if (keysToDelete.length) {
                    this.indexedDB.delete(model, keysToDelete);
                }
            }
        });

        return data;
    }

    async synchronizeServerDataInIndexedDB(serverData = {}) {
        for (const [model, data] of Object.entries(serverData)) {
            // Failures are logged by IndexedDB.create
            await this.indexedDB.create(model, data);
        }
    }

    async getLocalDataFromIndexedDB(data = false) {
        // Used to retrieve models containing states from the indexedDB.
        // This method will load the records directly via loadData.
        const models = Object.keys(this.opts.databaseTable);

        if (!data) {
            data = await this.indexedDB.readAll(models);
        }

        if (!data) {
            return;
        }

        const preLoadData = await this.preLoadData(data);
        const missing = await this.missingRecursive(preLoadData);

        const serverProductIds = this.models["product.product"].map((p) => p.id);
        const databaseProductIds = missing["product.product"]?.map((p) => p.id) ?? [];
        const loadedProductIds = new Set([...databaseProductIds, ...serverProductIds]);
        if (missing["pos.order.line"]) {
            missing["pos.order.line"] = missing["pos.order.line"].filter((line) =>
                loadedProductIds.has(line.product_id)
            );
        }

        const results = this.models.loadConnectedData(missing, []);

        await this.checkAndDeleteMissingOrders(results);

        return results;
    }

    async getCachedServerDataFromIndexedDB() {
        // Used to load models that have not yet been loaded into related_models.
        // These models have been sent to the indexedDB directly after the RPC load_data.
        const data = await this.indexedDB.readAll();
        const results = {};

        for (const name in data) {
            results[name] = data[name];
        }

        return results;
    }

    async getCachedServerIdsFromIndexedDB(models = []) {
        const allModels = this.indexedDB.dbStores.map((store) => store[1]);
        const modelsToIgnore = allModels.filter((model) => !models.includes(model));
        const data = await this.indexedDB.readAllExceptStores(modelsToIgnore);
        const results = {};

        for (const name in data) {
            results[name] = data[name].reduce((acc, item) => {
                if (typeof item.id === "number") {
                    // deserializeDateTime(item.write_date) is precise to the second,
                    // we can divide by 1000 without losing precision.
                    // Timestamp in Python is giving timestamp in seconds,
                    // we will thus compare both in seconds.
                    const date = deserializeDateTime(item.write_date).ts / 1000 || 0; // seconds since epoch
                    acc[item.id] = date;
                }
                return acc;
            }, {});
        }

        return results;
    }

    initFieldsAndRelations(params) {
        const modelClasses = {};
        const fields = {};
        const relations = {};
        const dependencies = {};
        for (const [model, values] of Object.entries(params)) {
            dependencies[model] = values.dependencies;
            relations[model] = values.relations;
            fields[model] = values.fields;
        }

        for (const posModel of registry.category("pos_available_models").getAll()) {
            const pythonModel = posModel.pythonModel;
            modelClasses[pythonModel] = posModel;
            relations[pythonModel] ??= {};
        }

        const { models, baseData } = createRelatedModels(relations, modelClasses, this.opts);

        this.baseData = baseData;
        this.dependencies = dependencies;
        this.fields = fields;
        this.relations = relations;
        this.models = proxy(models);
    }

    async loadInitialData() {
        // Here the order is important. We first init the indexedDB with stored params
        // about the models loaded in the PoS. Then we load the data from the server
        // and init the indexedDB with the new params. We then init the related models
        // with the more up to date params we have. Finally, we write the data we have
        // in the indexedDB.

        let params = {};

        if (odoo.debug === "assets") {
            window.performance.mark("pos_data_service_init");
        }

        let localData = {};
        let recordsWriteDate = {};
        let data;

        const key = `pos_data_params_${odoo.pos_config_id}`;
        params = JSON.parse(localStorage.getItem(key));
        if (params) {
            await this.initIndexedDB(params);
            localData = await this.getCachedServerDataFromIndexedDB();
        }
        this.dataLoadedFromCache.set(true);

        try {
            if (!this.network.offline) {
                if (this.indexedDB) {
                    recordsWriteDate = await this.getCachedServerIdsFromIndexedDB();
                }

                const testLocalData = {
                    models: Object.keys(recordsWriteDate),
                    records: recordsWriteDate,
                    search_params: {},
                };
                data = await this.orm.call("pos.session", "load_data", [
                    odoo.pos_session_id,
                    testLocalData,
                ]);
                params = this.getFieldsAndRelations(data);
                localStorage.setItem(key, JSON.stringify(params));
                await this.initIndexedDB(params);
                this.dataLoadedFromCache.set(true);
            }
        } catch (error) {
            return this.handleLoadingDataError(error, localData);
        } finally {
            // No params: nothing cached and nothing loaded. Throwing here would hide the
            // error of the loading.
            if (params) {
                this.initFieldsAndRelations(params);
            }
        }

        if (!data) {
            // Already known as offline (ex: a failed RPC before the loading): load_data was not
            // even tried, so handleLoadingDataError did not check the cached data.
            this.assertUsableCachedSession(
                localData,
                new Error(
                    `The Point of Sale cannot start offline: no data of session ${odoo.pos_session_id} is stored on this device. Connect to the server to load it.`
                )
            );
            return localData;
        }

        try {
            await this.syncInitialData(data, localData);
        } catch (error) {
            return this.handleLoadingDataError(error, localData);
        }

        return localData;
    }

    async syncInitialData(data, localData) {
        await this.cleanLocalData(data, localData);
        this.synchronizeServerDataInIndexedDB(localData);
    }

    async cleanOldModels(localData, data) {
        // Remove data related to models previously loaded but not anymore.
        // This can happen when uninstalling a module.
        const allModelNames = Object.keys(data);
        const existingStoreNames = new Set(
            this.indexedDB.dbStores.map(([, storeName]) => storeName)
        );
        for (const [model, values] of Object.entries(localData)) {
            if (!allModelNames.includes(model)) {
                if (existingStoreNames.has(model)) {
                    const idsToRemove = values.map((r) => r.id);
                    await this.indexedDB.delete(model, idsToRemove);
                }
                delete localData[model];
            }
        }
    }

    async cleanLocalData(data, localData) {
        await this.cleanOldModels(localData, data);
        for (const [model, values] of Object.entries(data)) {
            let local = localData[model] || [];

            if (this.opts.uniqueModels.includes(model) && values.records.length > 0) {
                this.indexedDB.delete(
                    model,
                    local.map((r) => r.id)
                );
                localData[model] = values.records;
            } else {
                const dataToRemove = values.to_remove || [];
                if (dataToRemove.length > 0) {
                    local = local.filter((r) => !dataToRemove.includes(r.id));
                    this.indexedDB.delete(model, dataToRemove);
                }
                localData[model] = local.concat(values.records);
            }
        }
    }

    /**
     * Starting on the cached data requires the session of the page: without it, the start
     * would go on and crash later (ex: in closeOtherTabs). Throws `error` when it is missing.
     */
    assertUsableCachedSession(localData, error) {
        const hasUsableSession = localData["pos.session"]?.some(
            (record) => record.id === parseInt(odoo.pos_session_id)
        );
        if (!hasUsableSession) {
            logPosMessage(
                "DataService",
                "loadInitialData",
                `Cannot load session ${odoo.pos_session_id} and no usable cached session is available.`,
                CONSOLE_COLOR,
                [],
                true
            );
            throw error;
        }
    }

    handleLoadingDataError(error, localData) {
        this.assertUsableCachedSession(localData, error);

        if (error instanceof ConnectionLostError) {
            // Server unreachable, start silently on the cached data
            this.network.offline = true;
            return localData;
        }

        let message = _t("An error occurred while loading the Point of Sale: \n");
        if (error instanceof RPCError) {
            message += error.data.message;
        } else {
            message += error.message;
        }
        window.alert(message);
        return localData;
    }

    getFieldsAndRelations(data) {
        const response = {};
        for (const [model, values] of Object.entries(data)) {
            response[model] = {
                dependencies: values.dependencies,
                fields: values.fields,
                relations: values.relations,
            };
        }
        return response;
    }

    async initData() {
        const data = await this.loadInitialData();
        for (const template of data["ir.ui.view"] || []) {
            if (template._template) {
                registerPythonTemplate(template.key, "", template._template);
            }
        }
        const order = data["pos.order"] || [];
        const orderlines = data["pos.order.line"] || [];
        const posPrepOrder = data["pos.prep.order"] || [];
        const posPrepLine = data["pos.prep.line"] || [];

        delete data["pos.order"];
        delete data["pos.order.line"];
        delete data["pos.prep.order"];
        delete data["pos.prep.line"];

        this.models.loadConnectedData(data, this.modelToLoad);
        this.models.loadConnectedData(
            {
                "pos.order": order,
                "pos.order.line": orderlines,
                "pos.prep.order": posPrepOrder,
                "pos.prep.line": posPrepLine,
            },
            []
        );
    }

    async initializeDataRelation() {
        await this.initData();
        await this.getLocalDataFromIndexedDB();
        this.initListeners();

        if (this.debugMode.isActive("assets")) {
            window.performance.mark("pos_data_service_init_end");
            this.debugInfos();
        }

        this.network.loading = false;
    }

    debugInfos() {
        const measure = window.performance.measure(
            "pos_loading",
            "pos_data_service_init",
            "pos_data_service_init_end"
        );

        logPosMessage(
            "DataService",
            "debugInfos",
            `PosDataService initialized in ${measure.duration.toFixed(2)}ms`,
            CONSOLE_COLOR
        );
    }

    initListeners() {
        for (const dynamicModel of this.opts.dynamicModels) {
            if (!this.models[dynamicModel]) {
                continue;
            }

            this.models[dynamicModel].addEventListener(
                "update",
                this.debouncedSynchronizeLocalDataInIndexedDB.bind(this)
            );
        }

        const ignore = Object.keys(this.opts.databaseTable);
        for (const model of Object.keys(this.relations)) {
            if (ignore.includes(model)) {
                continue;
            }

            this.models[model].addEventListener("delete", (params) => {
                this.indexedDB.delete(model, [params.key]);
            });

            this.models[model].addEventListener("update", (params) => {
                const record = this.models[model].get(params.id)?.raw;
                if (!record) {
                    return; // the record may be deleted
                }
                for (const [key, value] of Object.entries(record)) {
                    if (value instanceof Base) {
                        record[key] = value.id;
                    } else if (Array.isArray(value) && value[0] instanceof Base) {
                        record[key] = value.map((v) => v.id);
                    }
                }

                this.synchronizeServerDataInIndexedDB({ [model]: [record] });
            });
        }
    }

    async execute({
        type,
        model,
        ids,
        values,
        method,
        queue,
        args = [],
        kwargs = {},
        fields = [],
        options = [],
        uuid = uuidv4(),
    }) {
        this.network.loading = true;

        try {
            if (this.network.offline) {
                throw new ConnectionLostError();
            }

            let promise = null;
            let limitedFields = false;
            if (fields.length === 0) {
                fields = this.fields[model] || [];
            }

            if (
                this.fields[model] &&
                fields.sort().join(",") !== this.fields[model].sort().join(",")
            ) {
                limitedFields = true;
            }

            switch (type) {
                case "write":
                    promise = this.orm.write(model, ids, values, {
                        context: { device_identifier: this.device.identifier },
                    });
                    break;
                case "delete":
                    promise = this.orm.unlink(model, ids, {
                        context: { device_identifier: this.device.identifier },
                    });
                    break;
                case "call":
                    promise = this.orm.call(model, method, args, kwargs);
                    break;
                case "read":
                    queue = false;
                    promise = this.orm.read(model, ids, fields, {
                        ...options,
                        load: false,
                    });
                    break;
                case "search_read":
                    queue = false;
                    promise = this.orm.searchRead(model, args, fields, {
                        ...options,
                        load: false,
                    });
            }

            // A non-idempotent request may already have been processed by the
            // server, aborting and replaying it could apply it twice.
            const isAbortableMethod = type === "call" && this.opts.abortableMethods.has(method);
            if (this.opts.abortableTypes.has(type) || isAbortableMethod) {
                this.connectivity.promises.set(uuid, promise);
            }

            let result;
            try {
                result = await promise;
            } finally {
                this.connectivity.promises.delete(uuid);
            }

            if (type === "create") {
                const response = await this.orm.create(model, values, {
                    context: { device_identifier: this.device.identifier },
                });
                values[0].id = response[0];
                result = values;
            }

            const nonExistentRecords = [];
            if (limitedFields) {
                const X2MANY_TYPES = new Set(["many2many", "one2many"]);

                for (const record of result) {
                    const localRecord = this.models[model].get(record.id);

                    if (localRecord) {
                        const formattedForUpdate = {};
                        for (const [field, value] of Object.entries(record)) {
                            const fieldsParams = this.relations[model][field];

                            if (!fieldsParams) {
                                logPosMessage(
                                    "DataService",
                                    "execute",
                                    "Warning, attempt to load a non-existent field.",
                                    CONSOLE_COLOR
                                );
                                continue;
                            }

                            if (X2MANY_TYPES.has(fieldsParams.type)) {
                                formattedForUpdate[field] = value
                                    .filter((id) => this.models[fieldsParams.relation].get(id))
                                    .map((id) => [
                                        "link",
                                        this.models[fieldsParams.relation].get(id),
                                    ]);
                            } else if (fieldsParams.type === "many2one") {
                                if (this.models[fieldsParams.relation].get(value)) {
                                    formattedForUpdate[field] = [
                                        "link",
                                        this.models[fieldsParams.relation].get(value),
                                    ];
                                }
                            } else {
                                formattedForUpdate[field] = value;
                            }
                        }

                        localRecord.update(formattedForUpdate, { omitUnknownField: true });
                        this.synchronizeServerDataInIndexedDB({ [model]: [localRecord.raw] });
                    } else {
                        nonExistentRecords.push(record);
                    }
                }

                if (nonExistentRecords.length) {
                    logPosMessage(
                        "DataService",
                        "execute",
                        "Warning, attempt to load a non-existent record with limited fields.",
                        CONSOLE_COLOR
                    );
                    result = nonExistentRecords;
                }
            }

            if (
                this.models[model] &&
                this.opts.autoLoadedOrmMethods.includes(type) &&
                (!limitedFields || nonExistentRecords.length)
            ) {
                const data = await this.missingRecursive({ [model]: result });
                this.synchronizeServerDataInIndexedDB(data);
                const results = this.models.connectNewData(data);
                result = results[model];
            } else if (type === "write") {
                const localRecord = this.models[model].get(ids[0]);
                if (localRecord) {
                    localRecord.update(values, { omitUnknownField: true });
                    this.synchronizeServerDataInIndexedDB({ [model]: [localRecord.raw] });
                }
            }

            if (result === null || result === undefined) {
                // if request does not return something, we consider it went well
                return true;
            }
            return result;
        } catch (err) {
            // Requests are only aborted by the heartbeat when the server is unreachable
            const error = err instanceof ConnectionAbortedError ? new ConnectionLostError() : err;
            let throwErr = true;
            const uuids = this.network.unsyncData.map((d) => d.uuid);
            if (
                queue &&
                !uuids.includes(uuid) &&
                method !== "sync_from_ui" &&
                error instanceof ConnectionLostError
            ) {
                this.network.unsyncData.push({
                    args: [...arguments],
                    date: DateTime.now(),
                    try: 1,
                    uuid: uuidv4(),
                });

                throwErr = false;
            }

            if (throwErr) {
                throw error;
            }
        } finally {
            this.network.loading = false;
        }
    }

    async missingRecursive(recordMap, idsMap = {}, acc = {}) {
        if (this.network.offline) {
            return acc;
        }

        const missingRecords = {};
        const recordInMapByModelIds = Object.entries(recordMap).reduce((acc, [model, records]) => {
            acc[model] = new Set(records.map((r) => r.id));
            return acc;
        }, {});

        for (const [model, records] of Object.entries(recordMap)) {
            if (!acc[model]) {
                acc[model] = records;
            } else {
                acc[model] = acc[model].concat(records);
            }

            if (!this.relations[model]) {
                continue;
            }

            const relations = Object.entries(this.relations[model]).filter(
                ([, rel]) => rel.relation && rel.type && this.models[rel.relation]
            );

            for (const [, rel] of relations) {
                if (this.opts.prohibitedAutoLoadedModels.includes(rel.relation)) {
                    continue;
                }

                if (this.opts.prohibitedAutoLoadedFields[rel.model]?.includes(rel.name)) {
                    continue;
                }

                const values = records.map((record) => record[rel.name]).flat();
                const missing = values.filter((value) => {
                    if (!value || typeof value !== "number" || idsMap[rel.relation]?.has(value)) {
                        return false;
                    }

                    const record = this.models[rel.relation].get(value);
                    return (
                        (!record || !record.id) && !recordInMapByModelIds[rel.relation]?.has(value)
                    );
                });

                if (missing.length > 0) {
                    if (!missingRecords[rel.relation]) {
                        missingRecords[rel.relation] = new Set(missing);
                    } else {
                        missingRecords[rel.relation] = new Set([
                            ...missingRecords[rel.relation],
                            ...missing,
                        ]);
                    }
                }
            }
        }

        const data = {
            models: [],
            records: {},
            search_params: {},
            only_records: true,
        };
        for (const [model, ids] of Object.entries(missingRecords)) {
            if (!idsMap[model]) {
                idsMap[model] = new Set(ids);
            } else {
                idsMap[model] = idsMap[model] = new Set([...idsMap[model], ...ids]);
            }

            const models = this.getRelatedModels(model);
            data.models.push(...models);

            const domain = [["id", "in", Array.from(ids)]];
            if (["product.product", "product.template"].includes(model)) {
                if (model === "product.product") {
                    data.search_params[model] = {
                        domain: domain,
                        context: { active_test: false },
                    };
                    data.search_params["product.template"] = {
                        domain: [["product_variant_ids", "in", Array.from(ids)]],
                        context: { active_test: false },
                    };
                } else {
                    data.search_params[model] = {
                        domain: domain,
                        context: { active_test: false },
                    };
                    data.search_params["product.product"] = {
                        domain: [["product_tmpl_id", "in", Array.from(ids)]],
                        context: { active_test: false },
                    };
                }
            } else {
                data.search_params[model] = {
                    domain: domain,
                };
            }
        }
        data.models = [...new Set(data.models)];
        data.records = await this.getCachedServerIdsFromIndexedDB(data.models);

        if (data.models.length > 0) {
            await this.callRelated(
                "pos.session",
                "load_data",
                [odoo.pos_session_id, data],
                {},
                true,
                false
            );
        }
        return acc;
    }

    async loadRecordsFromPos(
        models,
        domain = {},
        offset = {},
        limit = {},
        context = {},
        loadRelated = true
    ) {
        if (loadRelated) {
            models = new Set(models);
            for (const model of models) {
                const related = this.getRelatedModels(model);
                related.forEach((m) => models.add(m));
            }
            models = [...models];
        }
        const localData = await this.getCachedServerIdsFromIndexedDB(models);
        const search_params = {};
        for (const model of models) {
            search_params[model] = {
                domain: domain[model] || false,
                offset: offset[model] || 0,
                limit: limit[model] || false,
            };
        }
        const loadDataParams = {
            models: Array.from(models),
            records: localData,
            search_params,
            only_records: true,
        };
        return await this.callRelated(
            "pos.session",
            "load_data",
            [odoo.pos_session_id, loadDataParams],
            {
                context,
            },
            false
        );
    }

    async syncData() {
        this.syncInProgress.set(true);

        try {
            await this.mutex.exec(async () => {
                while (this.network.unsyncData.length > 0) {
                    const data = this.network.unsyncData[0];
                    const result = await this.execute({ ...data.args[0], uuid: data.uuid });

                    if (result) {
                        this.network.unsyncData.shift();
                    } else {
                        this.network.unsyncData[0].try += 1;
                        break;
                    }
                }
            });
        } finally {
            this.syncInProgress.set(false);
        }
    }

    async loadServerOrders(domain) {
        const finalizedStates = new Map(
            this.models["pos.order"].filter((o) => o.finalized).map((o) => [o.uuid, o.state])
        );
        // Let ConnectionLostError propagate: an empty result must mean the server has no such
        // orders, callers like checkAndDeleteMissingOrders delete local orders based on it.
        const result = await this.callRelated(
            "pos.order",
            "read_pos_orders",
            [domain],
            {},
            false,
            true
        );
        const config = this.models["pos.config"].get(odoo.pos_config_id);
        const session = this.models["pos.session"].get(odoo.pos_session_id);
        const orders = result["pos.order"] || [];
        for (const order of orders) {
            // A read started before the payment was committed must not reopen the order
            if (finalizedStates.has(order.uuid) && !order.finalized) {
                order.state = finalizedStates.get(order.uuid);
            }
            // Clear commands
            order.serializeForORM();
            order.config_id = config;
            order.session_id = session;
        }
        return orders;
    }

    async checkAndDeleteMissingOrders(results) {
        if (this.network.offline || !results?.["pos.order"]) {
            return;
        }
        const ids = new Set(results["pos.order"].filter((o) => o.isSynced).map((o) => o.id));
        if (!ids.size) {
            return;
        }
        let orders;
        try {
            orders = await this.loadServerOrders([["id", "in", [...ids]]]);
        } catch (error) {
            if (error instanceof ConnectionLostError) {
                return;
            }
            throw error;
        }
        const serverIds = orders.map((r) => r.id);
        for (const id of ids) {
            if (!serverIds.includes(id)) {
                this.localDeleteCascade(this.models["pos.order"].get(id));
            }
        }
    }

    write(model, ids, vals) {
        const records = [];

        for (const id of ids) {
            const record = this.models[model].get(id);
            if (!record) {
                continue;
            }

            delete vals.id;
            record.update(vals, { omitUnknownField: true });

            const dataToUpdate = {};
            const keysToUpdate = Object.keys(vals);

            for (const key of keysToUpdate) {
                dataToUpdate[key] = vals[key];
            }

            records.push(record);
            if (typeof id === "number") {
                this.ormWrite(model, [record.id], dataToUpdate);
            }
        }

        return records;
    }

    delete(model, ids) {
        const deleted = [];
        for (const id of ids) {
            const record = this.models[model].get(id);
            deleted.push(id);
            record.delete();
        }

        this.ormDelete(model, ids);
        return deleted;
    }

    async searchRead(model, domain = [], fields = [], options = {}, queue = false) {
        return await this.execute({
            type: "search_read",
            model,
            args: domain,
            fields,
            options,
            queue,
        });
    }

    async read(model, ids, fields = [], options = [], queue = false) {
        return await this.execute({ type: "read", model, ids, fields, options, queue });
    }

    async call(model, method, args = [], kwargs = {}, queue = false) {
        return await this.execute({ type: "call", model, method, args, kwargs, queue });
    }

    // In a silent call we ignore the error and return false instead
    async silentCall(model, method, args = [], kwargs = {}, queue = false) {
        try {
            return await this.execute({ type: "call", model, method, args, kwargs, queue });
        } catch (e) {
            logPosMessage("DataService", "silentCall", "Silent call failed", CONSOLE_COLOR, [e]);
            return false;
        }
    }

    async callRelated(
        model,
        method,
        args = [],
        kwargs = {},
        queue = true,
        loadMessingRecords = false
    ) {
        let data = await this.execute({ type: "call", model, method, args, kwargs, queue });

        if (loadMessingRecords) {
            data = await this.missingRecursive(data);
        }

        if (data) {
            this.deviceSync?.dispatch && this.deviceSync.dispatch(data);
            const result = this.models.connectNewData(data);
            this.synchronizeServerDataInIndexedDB(data);
            return result;
        }
        return false;
    }

    async create(model, values, queue = true) {
        return await this.execute({ type: "create", model, values, queue });
    }

    async ormWrite(model, ids, values, queue = true) {
        const result = await this.execute({ type: "write", model, ids, values, queue });
        this.deviceSync?.dispatch &&
            this.deviceSync.dispatch({ [model]: ids.map((id) => ({ id })) });
        return result;
    }

    async ormDelete(model, ids, queue = true) {
        return await this.execute({ type: "delete", model, ids, queue });
    }

    localDeleteCascade(record, removeFromServer = false) {
        const recordModel = record.model.name;

        const relationsToDelete = Object.values(this.relations[recordModel])
            .filter((rel) => this.opts.cascadeDeleteModels.includes(rel.relation))
            .map((rel) => rel.name);
        const recordsToDelete = relationsToDelete.flatMap((relation) => record[relation] || []);

        // Delete all children records before main record
        this.deleteRecordsInIndexedDB(recordModel, [record.uuid]);
        for (const item of recordsToDelete) {
            this.deleteRecordsInIndexedDB(item.model.name, [item.uuid]);
            item.delete({ silent: !removeFromServer });
        }

        // Delete the main record
        const result = record.delete({ silent: !removeFromServer });
        return result;
    }

    async preLoadData(data) {
        return data;
    }

    getRelatedModels(model) {
        // The list of dependent models can be compare to a graph.
        // We give it a node and it gives all nodes connected to it in the graph.
        // We also add the independent nodes at the end as those should always be loaded
        // if they change.
        const graph = this.dependencies;
        const adj = {};
        for (const [model, dep_models] of Object.entries(graph)) {
            if (!adj[model]) {
                adj[model] = new Set();
            }
            for (const dep_model of dep_models) {
                if (!adj[dep_model]) {
                    adj[dep_model] = new Set();
                }
                adj[model].add(dep_model);
                adj[dep_model].add(model);
            }
        }

        const visited = new Set();
        const stack = [model];

        while (stack.length) {
            const mod = stack.pop();
            if (!visited.has(mod)) {
                visited.add(mod);
                (adj[mod] || []).forEach((dep_model) => {
                    if (!visited.has(dep_model)) {
                        stack.push(dep_model);
                    }
                });
            }
        }

        return Array.from(visited);
    }
}

services.add(PosDataPlugin);
