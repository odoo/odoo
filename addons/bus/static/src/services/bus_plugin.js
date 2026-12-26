import { EventBus, Plugin, signal, useListener, usePlugin, useScope } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { session } from "@web/session";
import { services } from "@web/core/services";
import { useEnv } from "@web/owl2/utils";
import { MultiTabPlugin } from "@bus/multi_tab_plugin";
import { BusParametersPlugin } from "@bus/bus_parameters_plugin";
import { WorkerPlugin } from "@bus/services/worker_plugin";

// List of worker events that should not be broadcasted.
const INTERNAL_EVENTS = new Set([
    "BUS:INITIALIZED",
    "BUS:NOTIFICATION",
    "BUS:PROVIDE_LOGS",
    "BUS:WORKER_UPGRADE",
    "BUS:LEAVE_RESPONSE",
]);
// Slightly delay the reconnection when coming back online as the network is not
// ready yet and the exponential backoff would delay the reconnection by a lot.
export const BACK_ONLINE_RECONNECT_DELAY = 5000;

/**
 * Communicate with a SharedWorker in order to provide a single websocket
 * connection shared across multiple tabs.
 *
 *  @emits BUS:CONNECT
 *  @emits BUS:DISCONNECT
 *  @emits BUS:RECONNECT
 *  @emits BUS:RECONNECTING
 *  @emits BUS:WORKER_STATE_UPDATED
 *  @emits BUS:OUTDATED
 *  @emits BUS:SUBSCRIPTION_OUTDATED
 */
export class BusPlugin extends Plugin {
    #multiTab = usePlugin(MultiTabPlugin);
    #params = usePlugin(BusParametersPlugin);
    #workerService = usePlugin(WorkerPlugin);
    #pluginManager = useScope().pluginManager;
    env = useEnv();

    /** @type {?Promise<void>} */
    #workerInitPromise = null;
    /** @type {(value?: void) => void | null} */
    #resolveWorkerInit = null;
    #backOnlineTimeout = null;
    #isUpgrading = false;
    #bus = new EventBus();
    #notificationBus = new EventBus();
    #subscribeFnToWrapper = new Map();

    startedAt = null;
    isActive = signal(false);
    workerState = signal(null);

    setup() {
        this.startedAt = luxon.DateTime.now().set({ milliseconds: 0 });
        browser.localStorage.removeItem("bus.last_notification_id");
        useListener(browser, "pagehide", ({ persisted }) => {
            if (!persisted) {
                // Page is gonna be unloaded, disconnect this client
                // from the worker.
                this.#workerService.send("BUS:LEAVE");
            }
        });
        useListener(
            browser,
            "online",
            () => {
                this.#backOnlineTimeout = browser.setTimeout(() => {
                    if (this.isActive()) {
                        this.#workerService.send("BUS:START");
                    }
                }, BACK_ONLINE_RECONNECT_DELAY);
            },
            { capture: true }
        );
        useListener(
            browser,
            "offline",
            () => {
                clearTimeout(this.#backOnlineTimeout);
                this.#workerService.send("BUS:STOP");
            },
            {
                capture: true,
            }
        );
    }

    /**
     * Handle messages received from the shared worker and fires an
     * event according to the message type.
     *
     * @param {MessageEvent} messageEv
     * @param {{type: WorkerEvent, data: any}[]}  messageEv.data
     */
    handleMessage(messageEv) {
        const { type, data } = messageEv.data;
        switch (type) {
            case "BUS:PROVIDE_LOGS": {
                const blob = new Blob([JSON.stringify(data, null, 2)], {
                    type: "application/json",
                });
                const url = URL.createObjectURL(blob);
                const a = document.createElement("a");
                a.href = url;
                a.download = `bus_logs_${luxon.DateTime.now().toFormat(
                    "yyyy-LL-dd-HH-mm-ss"
                )}.json`;
                a.click();
                URL.revokeObjectURL(url);
                break;
            }
            case "BUS:NOTIFICATION": {
                const notifications = data.map(({ id, message }) => ({ id, ...message }));
                for (const { id, type, payload } of notifications) {
                    this.#notificationBus.trigger(type, { id, payload });
                }
                break;
            }
            case "BUS:INITIALIZED": {
                this.#resolveWorkerInit();
                break;
            }
            case "BUS:WORKER_STATE_UPDATED":
                this.workerState.set(data);
                break;
            case "BUS:OUTDATED":
                this.#multiTab.unregister();
                break;
            case "BUS:WORKER_UPGRADE":
                this.#upgradeWorker(data);
                break;
        }
        if (!INTERNAL_EVENTS.has(type)) {
            this.#bus.trigger(type, data);
        }
    }

    /**
     * Start the "bus_service" workerService.
     */
    async #ensureWorkerStarted() {
        if (this.#workerInitPromise) {
            return this.#workerInitPromise;
        }
        ({ promise: this.#workerInitPromise, resolve: this.#resolveWorkerInit } =
            Promise.withResolvers());
        // The worker relays the bus notifications to the tab as soon as it connects. Plugins are
        // started in batches of increasing sequence: connect once they are all started, so that
        // those started after the bus (e.g. the ones started after the legacy services) don't
        // miss the notifications received in between.
        await this.#pluginManager?.ready;
        const started = await this.#workerService.ensureWorkerStarted();
        if (!started) {
            console.warn(
                "BusService: Real-time notifications disabled (WorkerService failed to start)."
            );
            this.#resolveWorkerInit();
            return;
        }
        await this.#workerService.registerHandler((ev) => this.handleMessage(ev));
        this.#initializeConnection();
        return this.#workerInitPromise;
    }

    #initializeConnection() {
        let uid = Array.isArray(session.user_id) ? session.user_id[0] : user.userId;
        if (!uid && uid !== undefined) {
            uid = false;
        }
        this.#workerService.send("BUS:INITIALIZE_CONNECTION", {
            websocketURL: `${this.#params.serverURL().replace("http", "ws")}/websocket?version=${
                session.bus_info.worker_version
            }`,
            db: session.db,
            lastNotificationId: session.bus_info.last_id ?? null,
            uid,
            startTs: this.startedAt.valueOf(),
        });
    }

    /**
     * @param {string} version Version of the new worker.
     */
    async #upgradeWorker(version) {
        if (this.#isUpgrading) {
            return;
        }
        this.#isUpgrading = true;
        const resolveOldWorkerInit = this.#resolveWorkerInit;
        const { promise, resolve } = Promise.withResolvers();
        this.#resolveWorkerInit = resolve;
        this.#workerInitPromise = promise.then(resolveOldWorkerInit);
        let result;
        try {
            result = await this.#workerService.upgrade(version, "BUS:LEAVE", "BUS:LEAVE_RESPONSE");
        } finally {
            this.#isUpgrading = false;
            if (!result?.started) {
                this.#resolveWorkerInit();
                this.#multiTab.unregister();
                this.#bus.trigger("BUS:OUTDATED");
            }
        }
        if (!result?.started) {
            return;
        }
        const { channels, lastNotificationId } = result.response;
        session.bus_info.last_id = lastNotificationId ?? session.bus_info.last_id;
        this.#initializeConnection();
        for (const channel of channels) {
            this.#workerService.send("BUS:ADD_CHANNEL", channel);
        }
        if (this.isActive()) {
            this.#workerService.send("BUS:START");
        }
    }

    addEventListener(type, listener, options) {
        this.#bus.addEventListener(type, listener, options);
    }

    removeEventListener(type, listener, options) {
        this.#bus.removeEventListener(type, listener, options);
    }

    async addChannel(channel) {
        this.#ensureWorkerStarted();
        // Same promise as deleteChannel: the first to wait is the first to go.
        await this.#workerInitPromise;
        this.#workerService.send("BUS:ADD_CHANNEL", channel);
        this.#workerService.send("BUS:START");
        this.isActive.set(true);
    }

    async deleteChannel(channel) {
        await this.#workerInitPromise;
        this.#workerService.send("BUS:DELETE_CHANNEL", channel);
    }

    setLoggingEnabled(isEnabled) {
        return this.#workerService.send("BUS:SET_LOGGING_ENABLED", isEnabled);
    }

    downloadLogs() {
        return this.#workerService.send("BUS:REQUEST_LOGS");
    }

    async forceUpdateChannels({ fromId } = {}) {
        await this.#ensureWorkerStarted();
        this.#workerService.send("BUS:FORCE_UPDATE_CHANNELS", { fromId });
    }

    send(eventName, data) {
        return this.#workerService.send("BUS:SEND", { event_name: eventName, data });
    }

    async start() {
        await this.#ensureWorkerStarted();
        this.#workerService.send("BUS:START");
        this.isActive.set(true);
    }

    stop() {
        this.#workerService.send("BUS:LEAVE");
        this.isActive.set(false);
    }

    /**
     * Open a new websocket connection, so that the server reads the cookies again.
     */
    restart() {
        this.#workerService.send("BUS:STOP");
        this.#workerService.send("BUS:START");
    }

    /**
     * Subscribe to a single notification type.
     *
     * @param {string} notificationType
     * @param {function} callback
     */
    subscribe(notificationType, callback) {
        const wrapper = ({ detail }) => {
            const { id, payload } = detail;
            callback(JSON.parse(JSON.stringify(payload)), { id });
        };
        this.#subscribeFnToWrapper.set(callback, wrapper);
        this.#notificationBus.addEventListener(notificationType, wrapper);

        return () => this.unsubscribe(notificationType, callback);
    }

    /**
     * Unsubscribe from a single notification type.
     *
     * @param {string} notificationType
     * @param {function} callback
     */
    unsubscribe(notificationType, callback) {
        this.#notificationBus.removeEventListener(
            notificationType,
            this.#subscribeFnToWrapper.get(callback)
        );
        this.#subscribeFnToWrapper.delete(callback);
    }
}

services.add(BusPlugin);

/**
 * -----------------------------------------------------------------------------
 * @todo owl3 migration
 * temporary - to remove when all use of the bus_service service are removed
 * -----------------------------------------------------------------------------
 */
export const busService = {
    dependencies: ["bus.parameters", "localization", "multi_tab", "worker_service"],
    start() {
        const busPlugin = usePlugin(BusPlugin);
        const busServiceWrapper = Object.create(busPlugin);
        Object.defineProperty(busServiceWrapper, "isActive", {
            get() {
                return busPlugin.isActive();
            },
        });
        Object.defineProperty(busServiceWrapper, "workerState", {
            get() {
                return busPlugin.workerState();
            },
        });
        const INTERNAL_METHODS = new Set(["constructor", "setup", "handleMessage"]);
        for (const method of Object.getOwnPropertyNames(BusPlugin.prototype)) {
            if (!INTERNAL_METHODS.has(method) && typeof busPlugin[method] === "function") {
                busServiceWrapper[method] = busPlugin[method].bind(busPlugin);
            }
        }
        return busServiceWrapper;
    },
};

registry.category("services").add("bus_service", busService);
