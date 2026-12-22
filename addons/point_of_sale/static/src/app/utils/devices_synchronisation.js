import { Domain } from "@web/core/domain";
import { logPosMessage } from "./pretty_console_log";
import { debounce } from "@web/core/utils/timing";
import { location } from "@web/core/browser/browser";

const CONSOLE_COLOR = "#b56be3";
/**
 * Class representing the synchronization of records.
 * This class handles the setup and management of dynamic (flexible) models
 * that can be created in the frontend and static models that are predefined.
 */
export default class DevicesSynchronisation {
    constructor(dynamicModels, staticModels, posStore) {
        this.setup(dynamicModels, staticModels, posStore);
    }

    /**
     * Setup the record synchronization with dynamic and static models.
     * @param {Array} dynamicModels - Models that can be created in the frontend.
     * @param {Array} staticModels - Predefined models that are static.
     * @param {Object} posStore - The posStore instance.
     */
    setup(dynamicModels, staticModels, posStore) {
        this.dynamicModels = new Set(dynamicModels);
        this.staticModels = new Set(staticModels);
        this.orderNotifications = new Map();
        this.activeSound = null;

        this.pos = posStore;
        this.sound = posStore.soundEffects;
        this.notification = posStore.notification;
        this.models = posStore.models;
        this.inSync = false;
        this.nextSync = null;
        this.debounceReadDataFromServer = debounce(this.readDataFromServer.bind(this), 300);

        // Connect websocket to receive synchronisation notification
        this.pos.data.connectWebSocket("SYNCHRONISATION", this.collect.bind(this));
        this.pos.data.connectWebSocket("SNOOZE_NOTIFICATION", (orderId) =>
            this.snoozeNotification(orderId)
        );
    }

    /**
     * When an order is received from another device, display a notification to the user.
     * @param {Object} order - The order object received from another device.
     */
    displayNotification(order, { message, name, onClick }, sound = "order-receive-tone") {
        if (this.orderNotifications.has(order.id)) {
            return;
        }
        if (!this.activeSound) {
            this.activeSound = sound;
            this.sound.play(sound, { loop: true, volume: 1 });
        }
        const closeNotification = this.notification.add(message, {
            type: "success",
            sticky: true,
            buttons: [{ name, onClick }],
            onClose: () => this.snoozeNotification(order.id, true),
        });
        this.orderNotifications.set(order.id, closeNotification);
    }

    /**
     * When another device snoozes a notification for an order.
     * @param {Number} orderId - The ID of the order for which the notification was snoozed.
     */
    snoozeNotification(orderId, notify = false) {
        const closeNotification = this.orderNotifications.get(orderId);
        if (!closeNotification) {
            return;
        }
        if (this.activeSound) {
            this.sound.stop(this.activeSound);
            this.activeSound = null;
        }
        // Delete before closing: onClose calls back into this method.
        this.orderNotifications.delete(orderId);
        closeNotification();
        if (notify) {
            this.pos.data.call("pos.order", "snooze_notification", [orderId]);
        }
    }

    /**
     * Dispatch the synchronization of records.
     * This method will dispatch the synchronization of records to the
     * backend to inform others devices that a record has been updated,
     * @param {Object} data - The data that needs to be synchronized.
     */
    async dispatch(data) {
        const recordIds = Object.entries(data).reduce((acc, [model, records]) => {
            if (!this.staticModels.has(model)) {
                return acc;
            }
            acc[model] = records.map((record) => record.id);
            return acc;
        }, {});

        logPosMessage("Synchronisation", "dispatch", "Disptaching synchronization", CONSOLE_COLOR);
        await this.pos.data.call("pos.config", "notify_synchronisation", [
            odoo.pos_config_id,
            odoo.pos_session_id,
            this.pos.device.identifier,
            recordIds,
        ]);
    }

    /**
     * Collect the synchronization of records.
     * This method will collect the synchronization of records from the backend
     * to update the records in the frontend.
     * @param {Object} data - The data that needs to be synchronized.
     * @param {String} data.device_identifier - Session login number.
     * @param {Number} data.session_id - Current session id.
     * @param {Object} data.static_records - Records data that need to be synchronized.
     */
    async collect(data) {
        const { static_records, deleted_record_ids, session_id, device_identifier } = data;
        // Another device already opened the next session, it is safe to reload on it.
        if (
            this.pos.session.state === "closed" &&
            session_id &&
            session_id != odoo.pos_session_id
        ) {
            return location.reload();
        }
        const isSameDevice = isSamePosDevice(session_id, device_identifier, this.pos);

        logPosMessage(
            "Synchronisation",
            "collect",
            `Incoming synchronization from ${isSameDevice ? "this" : "another"} device`,
            CONSOLE_COLOR
        );

        if (isSameDevice) {
            return;
        }

        if (Object.keys(static_records).length) {
            this.processStaticRecords(static_records);
        }
        if (deleted_record_ids && Object.keys(deleted_record_ids).length) {
            this.processDeletedRecords(deleted_record_ids);
        }

        return this.debounceReadDataFromServer();
    }

    /**
     * Read data from the server.
     * This method will read the data from the server to update the records in the frontend
     * and synchronize the records with other devices.
     */
    async readDataFromServer() {
        const serverOpenOrders = this.pos.getOpenOrders().filter((o) => o.isSynced);
        const { domain, recordIds } = this.constructOrdersDomain(serverOpenOrders);
        let response = {};
        if (this.inSync) {
            // The running read may miss the latest changes, so re-read to be sure
            this.nextSync ||= this.inSync
                .catch(() => {})
                .then(() => {
                    this.nextSync = null;
                    return this.readDataFromServer();
                });
            return this.nextSync;
        }

        // A cancellation accepted during the read still comes back as open
        const cancelledOrderIds = [...this.pos.pendingOrder["delete"]];
        try {
            this.inSync = this.pos.data.call("pos.config", "read_config_open_orders", [
                odoo.pos_config_id,
                domain,
                recordIds,
            ]);
            response = await this.inSync;
        } catch (error) {
            logPosMessage(
                "Synchronisation",
                "readDataFromServer",
                `Error reading open orders data from server: ${error}`,
                CONSOLE_COLOR
            );
            return;
        } finally {
            this.inSync = false;
        }

        if (Object.keys(response.dynamic_records).length) {
            this.dropOrders(response.dynamic_records, [
                ...cancelledOrderIds,
                ...this.pos.pendingOrder["delete"],
            ]);
            // The draft version of the server must not overwrite an order paid offline
            const serverPaymentUuids = new Set(
                (response.dynamic_records["pos.payment"] || []).map((p) => p.uuid)
            );
            const serverOrders = response.dynamic_records["pos.order"] || [];
            const ordersPaidOffline = serverOrders.filter((vals) => {
                const order = this.models["pos.order"].get(vals.id);
                return (
                    order?.isUnsyncedPaid &&
                    vals.state === "draft" &&
                    order.payment_ids.some((p) => !p.isSynced && !serverPaymentUuids.has(p.uuid))
                );
            });
            this.dropOrders(
                response.dynamic_records,
                ordersPaidOffline.map((vals) => vals.id)
            );
            const missing = await this.pos.data.missingRecursive(response.dynamic_records);
            const { dynamicR, staticR } = Object.entries(missing).reduce(
                (acc, [model, records]) => {
                    if (this.dynamicModels.has(model)) {
                        acc.dynamicR[model] = records;
                    } else if (this.staticModels.has(model)) {
                        acc.staticR[model] = records;
                    }
                    return acc;
                },
                { dynamicR: {}, staticR: {} }
            );

            this.processStaticRecords(staticR);
            const res = await this.processDynamicRecords(dynamicR);
            if (res && res["pos.order"]?.length > 0) {
                const config = this.pos.config;
                const session = this.pos.session;

                for (const order of res["pos.order"]) {
                    order.config_id = config;
                    order.session_id = session;
                }
            }
        }

        if (Object.keys(response.deleted_record_ids).length) {
            this.processDeletedRecords(response.deleted_record_ids);
        }
    }

    dropOrders(records, orderIds) {
        // Their lines, payments, ... too: missingRecursive would load the orders back from them
        const toDrop = [["pos.order", new Set(orderIds)]];
        while (toDrop.length) {
            const [model, ids] = toDrop.pop();
            const dropped = records[model]?.filter((vals) => ids.has(vals.id)) || [];
            if (!dropped.length) {
                continue;
            }
            records[model] = records[model].filter((vals) => !ids.has(vals.id));
            for (const field of Object.values(this.pos.data.relations[model])) {
                if (field.type === "one2many") {
                    toDrop.push([
                        field.relation,
                        new Set(dropped.flatMap((vals) => vals[field.name])),
                    ]);
                }
            }
        }
    }

    /**
     * Process the static records.
     * This method will process the static records to update the records in the frontend.
     * @param {Object} staticRecords - Records data that need to be synchronized.
     */
    processStaticRecords(staticRecords) {
        return this.models.connectNewData(staticRecords);
    }

    /**
     * Process the dynamic records.
     * This method will process the dynamic records to update the records in the frontend.
     * @param {Object} dynamicRecords - Record write dates by ids and models.
     */
    async processDynamicRecords(dynamicRecords) {
        return this.models.connectNewData(dynamicRecords);
    }

    /**
     * Process the deleted records.
     * This method will process the deleted records to update the records in the frontend.
     * @param {Object} deletedRecords - Ids of inexisting records in the backend by models.
     */
    processDeletedRecords(deletedRecords) {
        for (const [model, ids] of Object.entries(deletedRecords)) {
            const records = this.models[model].readMany(ids);
            this.models[model].deleteMany(records.filter(Boolean), { silent: true });
        }
    }

    /**
     * Get the open orders.
     * This method will get local open orders with a server id.
     * @returns {Array} - Array of domain conditions.
     */
    constructOrdersDomain() {
        const dynamicModels = this.dynamicModels;
        const recordsToCheck = Array.from(dynamicModels).reduce((acc, model) => {
            acc[model] = this.models[model].filter(
                (r) => !this.pos.data.opts.databaseTable[model]?.condition(r)
            );
            return acc;
        }, {});

        const recordIdsByModel = {};
        const domainByModel = Object.entries(recordsToCheck).reduce((acc, [model, records]) => {
            const serverRecs = records.filter((r) => r.isSynced);
            const ids = serverRecs.map((r) => r.id);
            const config = this.pos.config;
            const domains = [];

            if (ids.length === 0 && model !== "pos.order") {
                return acc;
            }

            recordIdsByModel[model] = ids;
            for (const record of serverRecs) {
                const recordDateTime = record.write_date.plus({ seconds: 1 }).toUTC();
                const recordDateTimeString = recordDateTime.toFormat("yyyy-MM-dd HH:mm:ss", {
                    numberingSystem: "latn",
                });

                let domain = new Domain([
                    ["id", "=", record.id],
                    ["write_date", ">=", recordDateTimeString],
                ]);

                if (model === "pos.order") {
                    domain = Domain.or([
                        domain,
                        new Domain([
                            ["id", "=", record.id],
                            ["state", "!=", record.state],
                        ]),
                    ]);
                }

                domains.push(domain);
            }

            let domain = Domain.or(domains);
            if (model === "pos.order") {
                domain = Domain.or([
                    domain,
                    new Domain([
                        ["id", "not in", ids],
                        ["state", "=", "draft"],
                        ["config_id", "in", [config.id, ...config.raw.trusted_config_ids]],
                    ]),
                ]);

                acc[model] = domain.toList();
            }

            return acc;
        }, {});

        return { domain: domainByModel, recordIds: recordIdsByModel };
    }
}

export function isSamePosDevice(session_id, device_identifier, posStore) {
    return odoo.pos_session_id != session_id || device_identifier == posStore.device.identifier;
}
