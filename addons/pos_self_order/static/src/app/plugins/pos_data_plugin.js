import { PosDataPlugin } from "@point_of_sale/app/plugins/pos_data_plugin";
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";
import { rpc } from "@web/core/network/rpc";

export const unpatchSelf = patch(PosDataPlugin.prototype, {
    async loadInitialData() {
        if (odoo.debug === "assets") {
            window.performance.mark("pos_data_service_init");
        }
        const configId = session.data.config_id;
        const data = await rpc(`/pos-self/data/${parseInt(configId)}`, {
            access_token: odoo.access_token,
        });
        const params = this.getFieldsAndRelations(data);
        await this.initIndexedDB(params);
        const localData = await this.getCachedServerDataFromIndexedDB();
        this.initFieldsAndRelations(params);
        await this.syncInitialData(data, localData);
        return Object.fromEntries(Object.entries(data).map(([key, value]) => [key, value.records]));
    },
    get databaseName() {
        return `pos-self-order-${odoo.access_token}`;
    },
    onRpcResponse() {
        return false;
    },
    scheduleHeartbeat() {
        return false;
    },
    goOffline() {
        return false;
    },
    heartbeat() {
        return false;
    },
    async initializeDeviceIdentifier() {
        return false;
    },
    requestPersistentStorage() {
        // Nothing critical in indexedDB here; don't prompt customers' devices.
    },
    showStorageFailureDialog() {
        // Written for the cashier: the customer can do nothing with it
    },
    initIndexedDB() {
        return session.data.self_ordering_mode === "mobile"
            ? super.initIndexedDB(...arguments)
            : true;
    },
    async resetIndexedDB() {
        return session.data.self_ordering_mode === "mobile"
            ? await super.resetIndexedDB(...arguments)
            : true;
    },
    initListeners() {
        return session.data.self_ordering_mode === "mobile"
            ? super.initListeners(...arguments)
            : true;
    },
    synchronizeLocalDataInIndexedDB() {
        return session.data.self_ordering_mode === "mobile"
            ? super.synchronizeLocalDataInIndexedDB(...arguments)
            : true;
    },
    async synchronizeServerDataInIndexedDB(serverData = {}) {
        return session.data.self_ordering_mode === "mobile"
            ? super.synchronizeServerDataInIndexedDB(...arguments)
            : true;
    },
    async getCachedServerDataFromIndexedDB() {
        return session.data.self_ordering_mode === "mobile"
            ? await super.getCachedServerDataFromIndexedDB(...arguments)
            : {};
    },
    async getLocalDataFromIndexedDB() {
        return session.data.self_ordering_mode === "mobile"
            ? await super.getLocalDataFromIndexedDB(...arguments)
            : {};
    },
    async getCachedServerIdsFromIndexedDB(models = []) {
        return session.data.self_ordering_mode === "mobile"
            ? await super.getCachedServerIdsFromIndexedDB(...arguments)
            : {};
    },
    async cleanOldModels(localData, data) {
        return session.data.self_ordering_mode === "mobile"
            ? await super.cleanOldModels(...arguments)
            : true;
    },
    async cleanLocalData(data, localData) {
        return session.data.self_ordering_mode === "mobile"
            ? await super.cleanLocalData(...arguments)
            : true;
    },
    async missingRecursive(recordMap) {
        return recordMap;
    },
    async checkAndDeleteMissingOrders(results) {},
    async deleteRecordsInIndexedDB(model, ids) {
        return session.data.self_ordering_mode === "mobile"
            ? await super.deleteRecordsInIndexedDB(...arguments)
            : true;
    },
});
