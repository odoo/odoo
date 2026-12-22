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

import { patch } from "@web/core/utils/patch";
import { PosDataPlugin } from "@point_of_sale/app/plugins/pos_data_plugin";
import { getStorageEngine } from "@point_of_sale/app/storage_next/engine";
import { notMigrated } from "@point_of_sale/app/storage_next/not_migrated";
import { startRegisterStorage } from "@point_of_sale/app/storage_next/client/register_storage";
import { OrderStorage, prepareOrderTables } from "@point_of_sale/app/storage_next/flows/orders";

/**
 * An object with the shape of the legacy IndexedDB store, which stores nothing.
 *
 * The data plugin keeps calling it from its internal methods (e.g. cleanLocalData, which
 * both deletes stale records and builds the data the PoS starts with): writes succeed
 * without storing, reads find nothing.
 *
 * @param {(model: string) => boolean} isOrderModel whether a model holds the orders of
 *     the register (pos.order, its lines, payments...), as opposed to the server data
 */
export function createNotMigratedStore(isOrderModel) {
    const flowOf = (model) => (isOrderModel(model) ? "orders" : "boot");
    return {
        dbStores: [],
        // Read by the refresh() helper of the tours, which waits for no transaction to run
        activeTransactions: new Set(),
        async create(model, records) {
            if (records?.length) {
                notMigrated(flowOf(model), `${model} records are not stored locally`);
            }
            return true;
        },
        async delete(model, keys) {
            if (keys?.length) {
                notMigrated(flowOf(model), `${model} records are not deleted locally`);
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

patch(PosDataPlugin.prototype, {
    /**
     * In "new" mode, starts the storage of the register while the data loads.
     *
     * @returns {Promise<any>} what the data plugin returns
     */
    async initializeDataRelation() {
        if (getStorageEngine() === "new") {
            // Once per page (initIndexedDB may run twice), alongside the loading of the data:
            // the flows wait for it when they need it. A promise of the client, or of null.
            this.storage = startRegisterStorage({
                db: odoo.info.db,
                config: odoo.pos_config_id,
                files: odoo.storage_files || [],
                notification: this.notification,
            });
        }
        const result = await super.initializeDataRelation(...arguments);
        if (getStorageEngine() === "new") {
            // The fields of the models are known once the data is loaded. In the background:
            // a promise of the tables, or of null.
            this.storageTables = this.storage
                .then((storage) => storage && prepareOrderTables(storage, this.relations))
                .catch((error) => {
                    console.warn(
                        "[PoS storage: new] The tables of the orders could not be prepared:",
                        error
                    );
                    return null;
                });
            // The records of the orders, written once their tables are ready
            this.orderStorage = new OrderStorage({
                models: this.models,
                ready: Promise.all([this.storage, this.storageTables]).then(([storage, tables]) =>
                    tables ? storage : null
                ),
            });
            this.orderStorage.start();
        }
        return result;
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
    async initIndexedDB() {
        if (getStorageEngine() !== "new") {
            return super.initIndexedDB(...arguments);
        }
        this.indexedDB = createNotMigratedStore((model) => model in this.opts.databaseTable);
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
