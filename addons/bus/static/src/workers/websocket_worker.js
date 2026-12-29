import { BoundedSet, debounce, Logger } from "@bus/workers/bus_worker_utils";

/**
 * Type of events that can be sent from the worker to its clients.
 *
 * @typedef { 'BUS:CONNECT' | 'BUS:RECONNECT' | 'BUS:DISCONNECT' | 'BUS:RECONNECTING' | 'BUS:NOTIFICATION' | 'BUS:INITIALIZED' | 'BUS:OUTDATED' | 'BUS:SUBSCRIPTION_OUTDATED' | 'BUS:WORKER_UPGRADE' | 'BUS:LEAVE_RESPONSE' | BUS:LAST_ID_RESET | 'BUS:WORKER_STATE_UPDATED' | 'BUS:PROVIDE_LOGS' } WorkerEvent
 */

/**
 * Type of action that can be sent from the client to the worker.
 *
 * @typedef {'BUS:ADD_CHANNEL' | 'BUS:DELETE_CHANNEL' | 'BUS:FORCE_UPDATE_CHANNELS' | 'BUS:INITIALIZE_CONNECTION' | 'BUS:REQUEST_LOGS' | 'BUS:SEND' | 'BUS:SET_LOGGING_ENABLED' | 'BUS:LEAVE' | 'BUS:STOP' | 'BUS:START'} WorkerAction
 */

export const WEBSOCKET_CLOSE_CODES = Object.freeze({
    CLEAN: 1000,
    GOING_AWAY: 1001,
    PROTOCOL_ERROR: 1002,
    INCORRECT_DATA: 1003,
    ABNORMAL_CLOSURE: 1006,
    INCONSISTENT_DATA: 1007,
    MESSAGE_VIOLATING_POLICY: 1008,
    MESSAGE_TOO_BIG: 1009,
    EXTENSION_NEGOTIATION_FAILED: 1010,
    SERVER_ERROR: 1011,
    RESTART: 1012,
    TRY_LATER: 1013,
    BAD_GATEWAY: 1014,
    SESSION_EXPIRED: 4001,
    KEEP_ALIVE_TIMEOUT: 4002,
    RECONNECTING: 4003,
    CLOSING_HANDSHAKE_ABORTED: 4004,
});
export const WORKER_STATE = Object.freeze({
    CONNECTED: "CONNECTED",
    DISCONNECTED: "DISCONNECTED",
    IDLE: "IDLE",
    CONNECTING: "CONNECTING",
});
// Application-level ping/pong payload (browsers don't expose websocket ping/pong).
const PING_PONG_MESSAGE = new Uint8Array([0x00]);
const MAXIMUM_RECONNECT_DELAY = 120_000;
// Don't wait to reconnect: keep-alive shouldn't be noticed, and the closing
// handshake was aborted because the client explicitly tried to connect while
// the socket was stuck in the closing state.
const IMMEDIATE_RECONNECT_CLOSE_CODES = [
    WEBSOCKET_CLOSE_CODES.KEEP_ALIVE_TIMEOUT,
    WEBSOCKET_CLOSE_CODES.CLOSING_HANDSHAKE_ABORTED,
];
const UUID = Date.now().toString(36) + Math.random().toString(36).substring(2);
const logger = new Logger("bus_websocket_worker");

/**
 * This class regroups the logic necessary in order for the
 * SharedWorker/Worker to work. Indeed, Safari and some minor browsers
 * do not support SharedWorker. In order to solve this issue, a Worker
 * is used in this case. The logic is almost the same than the one used
 * for SharedWorker and this class implements it.
 */
export class WebsocketWorker {
    static OUTGOING_BATCH_DELAY = 500;
    INITIAL_RECONNECT_DELAY = 1000;
    RECONNECT_JITTER = 30000;
    CONNECTION_CHECK_DELAY = 60_000;
    CONNECTION_CHECK_PONG_TIMEOUT = 15_000;

    /**
     * @type {Set<number>} Notifications ids that were already received. Used to
     * guaarantee at-most-once delivery.
     */
    seenNotificationIds = new BoundedSet(10_000);

    constructor(name) {
        this.active = true;
        this.channelsByClient = new Map();
        this.connectRetryDelay = this.INITIAL_RECONNECT_DELAY;
        this.connectTimeout = null;
        this.currentDB = null;
        /** @type {number|false|null} null when not known yet. */
        this.currentUID = null;
        this.isReconnecting = false;
        /** Whether the current websocket sent its first subscription. */
        this.isSubscribed = false;
        this.lastChannelSubscription = null;
        this.lastNotificationId = null;
        /** @type {?{force: boolean, minId: number|null}} */
        this.nextSubscribeData = null;
        this.loggingEnabled = null;
        this.messageWaitQueue = [];
        this.name = name;
        this.newestStartTs = undefined;
        this.state = WORKER_STATE.IDLE;
        /** @type {?string} Version of the worker that replaces this one. */
        this.upgradeVersion = null;
        this.websocketURL = "";

        this._debouncedSendToServer = debounce(
            this._sendToServer,
            WebsocketWorker.OUTGOING_BATCH_DELAY
        );
        this._onWebsocketClose = this._onWebsocketClose.bind(this);
        this._onWebsocketError = this._onWebsocketError.bind(this);
        this._onWebsocketMessage = this._onWebsocketMessage.bind(this);
        this._onWebsocketOpen = this._onWebsocketOpen.bind(this);

        globalThis.addEventListener("error", ({ error }) => {
            const params = error instanceof Error ? [error.constructor.name, error.stack] : [error];
            this._logDebug("Unhandled error", ...params);
        });
        globalThis.addEventListener("unhandledrejection", ({ reason }) => {
            const params =
                reason instanceof Error ? [reason.constructor.name, reason.stack] : [reason];
            this._logDebug("Unhandled rejection", params);
        });
    }

    //--------------------------------------------------------------------------
    // Public
    //--------------------------------------------------------------------------

    /**
     * Send the message to all the clients that are connected to the
     * worker.
     *
     * @param {WorkerEvent} type Event to broadcast to connected
     * clients.
     * @param {Object} data
     */
    broadcast(type, data) {
        this._logDebug("broadcast", type, data);
        for (const client of this.channelsByClient.keys()) {
            client.postMessage({
                type,
                data: data === undefined ? data : JSON.parse(JSON.stringify(data)),
            });
        }
    }

    /**
     * Register a client handled by this worker.
     *
     * @param {MessagePort} messagePort
     */
    registerClient(messagePort) {
        messagePort.addEventListener("message", (ev) => {
            this._onClientMessage(messagePort, ev.data);
        });
        this.channelsByClient.set(messagePort, []);
    }

    /**
     * Send message to the given client.
     *
     * @param {number} client
     * @param {WorkerEvent} type
     * @param {Object} data
     */
    sendToClient(client, type, data) {
        if (type !== "BUS:PROVIDE_LOGS") {
            this._logDebug("sendToClient", type, data);
        }
        client.postMessage({
            type,
            data: data === undefined ? data : JSON.parse(JSON.stringify(data)),
        });
    }

    //--------------------------------------------------------------------------
    // PRIVATE
    //--------------------------------------------------------------------------

    /**
     * Called when a message is posted to the worker by a client (i.e. a
     * MessagePort connected to this worker).
     *
     * @param {MessagePort} client
     * @param {Object} message
     * @param {WorkerAction} [message.action]
     * Action to execute.
     * @param {Object|undefined} [message.data] Data required by the
     * action.
     */
    _onClientMessage(client, { action, data }) {
        this._logDebug("_onClientMessage", action, data);
        switch (action) {
            case "BUS:SEND": {
                if (data["event_name"] === "update_presence") {
                    this._debouncedSendToServer(data);
                } else {
                    this._sendToServer(data);
                }
                return;
            }
            case "BUS:START":
                return this._start();
            case "BUS:STOP":
                return this._stop();
            case "BUS:LEAVE":
                return this._leave(client);
            case "BUS:ADD_CHANNEL":
                return this._addChannel(client, data);
            case "BUS:DELETE_CHANNEL":
                return this._deleteChannel(client, data);
            case "BUS:FORCE_UPDATE_CHANNELS":
                return this._scheduleUpdateChannels({ force: true, fromId: data?.fromId });
            case "BUS:SET_LOGGING_ENABLED":
                this.loggingEnabled = data;
                break;
            case "BUS:REQUEST_LOGS":
                logger.getLogs().then((logs) => {
                    const workerInfo = {
                        UUID,
                        active: this.active,
                        channels: [
                            ...new Set([].concat.apply([], [...this.channelsByClient.values()])),
                        ].sort(),
                        db: this.currentDB,
                        is_reconnecting: this.isReconnecting,
                        last_subscription: this.lastChannelSubscription,
                        name: this.name,
                        number_of_clients: this.channelsByClient.size,
                        reconnect_delay: this.connectRetryDelay,
                        uid: this.currentUID,
                        websocket_url: this.websocketURL,
                    };
                    this.sendToClient(client, "BUS:PROVIDE_LOGS", { workerInfo, logs });
                });
                break;
            case "BUS:INITIALIZE_CONNECTION":
                return this._initializeConnection(client, data);
        }
    }

    /**
     * Handle an internal message, sent by the server to this worker.
     *
     * @param {{type: string, internal: true, payload: any}} param0
     */
    _onServerMessage({ type, payload }) {
        switch (type) {
            case "bus/subscription_outdated":
                this.broadcast("BUS:SUBSCRIPTION_OUTDATED");
                return;
            case "bus/last_id_reset": {
                const newLastSeenId = payload;
                this.lastNotificationId = newLastSeenId;
                this.seenNotificationIds = new BoundedSet(
                    10_000,
                    [...this.seenNotificationIds].filter((id) => id <= newLastSeenId)
                );
                return;
            }
        }
    }

    /**
     * Add a channel for the given client. If this channel is not yet
     * known, update the subscription on the server.
     *
     * @param {MessagePort} client
     * @param {string} channel
     */
    _addChannel(client, channel) {
        this.channelsByClient.get(client).push(channel);
        this._scheduleUpdateChannels();
    }

    /**
     * Remove a channel for the given client. If this channel is not
     * used anymore, update the subscription on the server.
     *
     * @param {MessagePort} client
     * @param {string} channel
     */
    _deleteChannel(client, channel) {
        const clientChannels = this.channelsByClient.get(client);
        if (!clientChannels) {
            return;
        }
        const channelIndex = clientChannels.indexOf(channel);
        if (channelIndex !== -1) {
            clientChannels.splice(channelIndex, 1);
            this._scheduleUpdateChannels();
        }
    }

    /**
     * Remove the given client from this worker client list as well as
     * its channels. If some of its channels are not used anymore,
     * update the subscription on the server. The client receives its state
     * back, for the worker that might replace this one.
     *
     * @param {MessagePort} client
     */
    _leave(client) {
        this.sendToClient(client, "BUS:LEAVE_RESPONSE", {
            channels: this.channelsByClient.get(client) ?? [],
            lastNotificationId: this.lastNotificationId,
        });
        this.channelsByClient.delete(client);
        this._scheduleUpdateChannels();
    }

    /**
     * Initialize a client connection to this worker.
     *
     * @param {Object} param0
     * @param {string} [param0.db] Database name.
     * @param {?number} param0.lastNotificationId Last notification id
     * known by the client.
     * @param {String} [param0.websocketURL] URL of the websocket endpoint.
     * @param {Number|false|undefined} [param0.uid] Current user id
     *     - Number: user is logged whether on the frontend/backend.
     *     - false: user is not logged.
     *     - undefined: not available (e.g. livechat support page)
     * @param {Number} param0.startTs Timestamp of start of bus service sender.
     */
    _initializeConnection(client, { db, lastNotificationId, uid, websocketURL, startTs }) {
        if (this.upgradeVersion) {
            this.sendToClient(client, "BUS:WORKER_STATE_UPDATED", this.state);
            this.sendToClient(client, "BUS:WORKER_UPGRADE", this.upgradeVersion);
            return;
        }
        const isStale = this.newestStartTs > startTs;
        if (!isStale) {
            this.newestStartTs = startTs;
            this.websocketURL = websocketURL;
            this.lastNotificationId ??= lastNotificationId;
            const uidChanged =
                uid !== undefined && this.currentUID !== null && this.currentUID !== uid;
            const dbChanged = Boolean(db && this.currentDB && this.currentDB !== db);
            if (uid !== undefined || dbChanged) {
                this.currentUID = uid ?? null;
            }
            if (db) {
                this.currentDB = db;
            }
            if (uidChanged || dbChanged) {
                this.websocket?.close(WEBSOCKET_CLOSE_CODES.CLEAN);
                this.channelsByClient.forEach((_, key) => this.channelsByClient.set(key, []));
            }
        }
        this.sendToClient(client, "BUS:WORKER_STATE_UPDATED", this.state);
        this.sendToClient(client, "BUS:INITIALIZED");
        if (!this.active) {
            this.sendToClient(client, "BUS:OUTDATED");
        }
    }

    /**
     * Triggered when a connection is closed. If closure was not clean ,
     * try to reconnect after indicating to the clients that the
     * connection was closed.
     *
     * @param {CloseEvent} ev
     * @param {number} code  close code indicating why the connection
     * was closed.
     * @param {string} reason reason indicating why the connection was
     * closed.
     */
    _onWebsocketClose({ code, reason }) {
        clearInterval(this._connectionCheckInterval);
        clearTimeout(this._connectionCheckPongTimeout);
        this._logDebug("_onWebsocketClose", code, reason);
        this._updateState(WORKER_STATE.DISCONNECTED);
        this.lastChannelSubscription = null;
        this.isSubscribed = false;
        if (IMMEDIATE_RECONNECT_CLOSE_CODES.includes(code)) {
            this.connectRetryDelay = 0;
        }
        if (this.isReconnecting) {
            if (code === WEBSOCKET_CLOSE_CODES.CLOSING_HANDSHAKE_ABORTED) {
                // This close was triggered manually by `_start`, which discards
                // the socket right after: nothing else will retry to connect.
                this._retryConnectionWithDelay();
            }
            // Connection was not established but the close event was
            // triggered anyway. Let the onWebsocketError method handle
            // this case.
            return;
        }
        this.broadcast("BUS:DISCONNECT", { code, reason });
        if (code === WEBSOCKET_CLOSE_CODES.CLEAN) {
            if (reason === "OUTDATED_VERSION") {
                console.warn("Worker deactivated due to an outdated version.");
                this.active = false;
                this.broadcast("BUS:OUTDATED");
            } else if (reason.startsWith("WORKER_UPGRADE:")) {
                this.active = false;
                this.upgradeVersion = reason.slice("WORKER_UPGRADE:".length);
                this.broadcast("BUS:WORKER_UPGRADE", this.upgradeVersion);
            }
            // WebSocket was closed on purpose, do not try to reconnect.
            return;
        }
        // WebSocket was not closed cleanly, let's try to reconnect.
        this.broadcast("BUS:RECONNECTING", { closeCode: code });
        this.isReconnecting = true;
        if (code === WEBSOCKET_CLOSE_CODES.SESSION_EXPIRED) {
            // The next known uid is adopted, not seen as a user change.
            this.currentUID = null;
        }
        this._retryConnectionWithDelay();
    }

    /**
     * Triggered when a connection failed or failed to established.
     */
    _onWebsocketError() {
        this._logDebug("_onWebsocketError");
        this._retryConnectionWithDelay();
    }

    /**
     * Handle data received from the bus.
     *
     * @param {MessageEvent} messageEv
     */
    _onWebsocketMessage(messageEv) {
        this._restartConnectionCheckInterval();
        clearTimeout(this._connectionCheckPongTimeout);
        if (typeof messageEv.data !== "string") {
            this._logDebug("connection_check_pong");
            return;
        }
        const messages = JSON.parse(messageEv.data);
        this._logDebug("_onWebsocketMessage", messages);
        const newNotifications = [];
        for (const message of messages) {
            if (message.internal) {
                this._onServerMessage(message);
                continue;
            }
            if (this.seenNotificationIds.has(message.id)) {
                continue;
            }
            this.seenNotificationIds.add(message.id);
            newNotifications.push(message);
            this.lastNotificationId = Math.max(this.lastNotificationId, message.id);
        }
        if (newNotifications.length) {
            this.broadcast("BUS:NOTIFICATION", newNotifications);
        }
    }

    async _logDebug(title, ...args) {
        if (this.loggingEnabled) {
            try {
                await logger.log({
                    dt: new Date().toISOString(),
                    event: title,
                    args,
                    worker: UUID,
                });
            } catch (e) {
                console.error(e);
            }
        }
    }

    /**
     * Triggered on websocket open. Schedule the subscription of the new
     * connection, which sends the queued messages.
     */
    _onWebsocketOpen() {
        this._logDebug("_onWebsocketOpen");
        this._updateState(WORKER_STATE.CONNECTED);
        this.broadcast(this.isReconnecting ? "BUS:RECONNECT" : "BUS:CONNECT");
        this._scheduleUpdateChannels();
        this.connectRetryDelay = this.INITIAL_RECONNECT_DELAY;
        this.connectTimeout = null;
        this.isReconnecting = false;
        this._restartConnectionCheckInterval();
    }

    /**
     * Application-level ping/pong, as the browser does not expose the
     * websocket one. A dead connection (e.g. after a network change) is
     * otherwise only detected after the kernel retransmission timeout.
     * If the server does not answer in time, reconnect.
     */
    _restartConnectionCheckInterval() {
        clearInterval(this._connectionCheckInterval);
        this._connectionCheckInterval = setInterval(() => {
            if (this.websocket?.readyState === WebSocket.OPEN) {
                this.websocket.send(PING_PONG_MESSAGE);
                this._logDebug("connection_checked");
                clearTimeout(this._connectionCheckPongTimeout);
                this._connectionCheckPongTimeout = setTimeout(
                    () => this._onConnectionCheckTimeout(),
                    this.CONNECTION_CHECK_PONG_TIMEOUT
                );
            }
        }, this.CONNECTION_CHECK_DELAY);
    }

    /**
     * The server did not answer the connection check: drop the socket without
     * waiting for its closing handshake and reconnect.
     */
    _onConnectionCheckTimeout() {
        this._logDebug("connection_check_timeout");
        this._removeWebsocketListeners();
        this.websocket?.close();
        this.websocket = null;
        this._onWebsocketClose({
            code: WEBSOCKET_CLOSE_CODES.KEEP_ALIVE_TIMEOUT,
            reason: "CONNECTION_CHECK_TIMEOUT",
        });
    }

    /**
     * Try to reconnect to the server, add a random jitter to avoid thundering
     * herd problem.
     */
    _retryConnectionWithDelay() {
        clearTimeout(this.connectTimeout);
        this.connectRetryDelay =
            Math.min(this.connectRetryDelay, MAXIMUM_RECONNECT_DELAY) +
            this.RECONNECT_JITTER * Math.random();
        this._logDebug("_retryConnectionWithDelay", this.connectRetryDelay);
        this.connectTimeout = setTimeout(this._start.bind(this), this.connectRetryDelay);
    }

    /**
     * Send a message to the server through the websocket connection. Until
     * the websocket is open and subscribed, enqueue the message: the first
     * subscription of the next connection sends it. A subscription is never
     * enqueued, as each new connection subscribes on open.
     *
     * @param {{event_name: string, data: any }} message Message to send to the server.
     */
    _sendToServer(message) {
        this._logDebug("_sendToServer", message);
        const isOpen = this.websocket?.readyState === WebSocket.OPEN;
        if (message["event_name"] === "subscribe") {
            if (!isOpen) {
                return;
            }
            this.websocket.send(JSON.stringify(message));
            this.isSubscribed = true;
            for (const queuedMessage of this.messageWaitQueue) {
                this.websocket.send(JSON.stringify(queuedMessage));
            }
            this.messageWaitQueue = [];
        } else if (isOpen && this.isSubscribed) {
            this.websocket.send(JSON.stringify(message));
        } else {
            this.messageWaitQueue.push(message);
            return;
        }
        this._restartConnectionCheckInterval();
    }

    _removeWebsocketListeners() {
        this.websocket?.removeEventListener("open", this._onWebsocketOpen);
        this.websocket?.removeEventListener("message", this._onWebsocketMessage);
        this.websocket?.removeEventListener("error", this._onWebsocketError);
        this.websocket?.removeEventListener("close", this._onWebsocketClose);
    }

    /**
     * Start the worker by opening a websocket connection.
     */
    _start() {
        this._logDebug("_start");
        if (
            !this.active ||
            [WebSocket.CONNECTING, WebSocket.OPEN].includes(this.websocket?.readyState)
        ) {
            return;
        }
        this._removeWebsocketListeners();
        if (this.websocket?.readyState === WebSocket.CLOSING) {
            // The close event didn’t trigger. Trigger manually to maintain
            // correct state and lifecycle handling.
            this._onWebsocketClose(
                new CloseEvent("close", { code: WEBSOCKET_CLOSE_CODES.CLOSING_HANDSHAKE_ABORTED })
            );
            this.websocket = null;
            return;
        }
        this._updateState(WORKER_STATE.CONNECTING);
        this.websocket = new WebSocket(this.websocketURL);
        this.websocket.addEventListener("open", this._onWebsocketOpen);
        this.websocket.addEventListener("error", this._onWebsocketError);
        this.websocket.addEventListener("message", this._onWebsocketMessage);
        this.websocket.addEventListener("close", this._onWebsocketClose);
    }

    /**
     * Stop the worker.
     */
    _stop() {
        this._logDebug("_stop");
        clearTimeout(this.connectTimeout);
        clearInterval(this._connectionCheckInterval);
        clearTimeout(this._connectionCheckPongTimeout);
        this.connectRetryDelay = this.INITIAL_RECONNECT_DELAY;
        this.isReconnecting = false;
        this.isSubscribed = false;
        this.lastChannelSubscription = null;
        const shouldBroadcastClose =
            this.websocket && this.websocket.readyState !== WebSocket.CLOSED;
        this.websocket?.close();
        this._removeWebsocketListeners();
        this.websocket = null;
        if (shouldBroadcastClose) {
            this.broadcast("BUS:DISCONNECT", { code: WEBSOCKET_CLOSE_CODES.CLEAN });
        }
    }

    /**
     * Debounced execution of the channel subscription update. Intended to be called via
     * `_scheduleUpdateChannels` only.
     */
    _debouncedUpdateChannels = debounce(() => {
        const { force, minId } = this.nextSubscribeData;
        this.nextSubscribeData = null;
        if (this.websocket?.readyState !== WebSocket.OPEN) {
            // The next connection subscribes on open.
            return;
        }
        const allTabsChannels = [
            ...new Set([].concat.apply([], [...this.channelsByClient.values()])),
        ].sort();
        const allTabsChannelsString = JSON.stringify(allTabsChannels);
        const shouldUpdateChannelSubscription =
            allTabsChannelsString !== this.lastChannelSubscription;
        if (force || shouldUpdateChannelSubscription) {
            const check_outdated = minId !== null && !this.lastChannelSubscription;
            this.lastChannelSubscription = allTabsChannelsString;
            this._sendToServer({
                event_name: "subscribe",
                data: {
                    channels: allTabsChannels,
                    check_outdated,
                    last: minId,
                },
            });
        }
    }, WebsocketWorker.OUTGOING_BATCH_DELAY);

    /**
     * Schedule a channel subscription update. The operation is debounced and may be
     * batched with other calls. The server will only be notified if the channel set has
     * changed since the last subscription, unless `force` is true.
     *
     * @param {boolean} force If true, ensures a subscription event is sent even if the
     * channel list has not changed.
     * @param {number} [fromId] Id from which the notifications of the new channels must be
     * received. The lowest id of the batch is kept.
     */
    _scheduleUpdateChannels({ force = false, fromId } = {}) {
        this.nextSubscribeData ??= { minId: this.lastNotificationId };
        this.nextSubscribeData.force ||= force;
        if (fromId < this.nextSubscribeData.minId) {
            this.nextSubscribeData.minId = fromId;
        }
        this._debouncedUpdateChannels();
    }

    /**
     * Update the worker state and broadcast the new state to its clients.
     *
     * @param {WORKER_STATE[keyof WORKER_STATE]} newState
     */
    _updateState(newState) {
        this.state = newState;
        this.broadcast("BUS:WORKER_STATE_UPDATED", newState);
    }
}
