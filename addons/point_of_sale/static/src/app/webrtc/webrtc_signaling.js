import { rpc } from "@web/core/network/rpc";

/**
 * Bus channel of the signaling messages of a config.
 *
 * @param {number} configId
 * @returns {string}
 */
export function webrtcChannel(configId) {
    return `pos.config_webrtc_${configId}`;
}

/**
 * Notification type of the signaling messages of a config.
 *
 * @param {number} configId
 * @returns {string}
 */
export function webrtcSignalType(configId) {
    return `WEBRTC_SIGNAL-${configId}`;
}

/**
 * The signaling messages between the devices of a config, relayed by the
 * server: sent with a route, received on the bus.
 */
export class WebRtcSignaling {
    configId = null;

    /**
     * @param {Object} params
     * @param {import("@bus/services/bus_plugin").BusPlugin} params.bus
     * @param {import("./logs/webrtc_logger").WebRtcLogger} params.logger
     * @param {() => string} params.getId - id of this device
     * @param {(message: Object) => void} params.onSignal - receives the
     *  messages for this device
     */
    constructor({ bus, logger, getId, onSignal }) {
        Object.assign(this, { bus, logger, getId, onSignal });
    }

    /**
     * Listens to the signaling messages of `configId`.
     *
     * @param {number} configId
     */
    start(configId) {
        this.configId = configId;
        this.bus.addChannel(webrtcChannel(configId));
        this.bus.subscribe(webrtcSignalType(configId), (message) => this.receive(message));
    }

    /**
     * Sends a signaling message to the other devices through the server.
     * Rejects if the server can't be reached.
     *
     * @param {Object} message - { type, to?, ... }, without `from`
     * @returns {Promise<void>}
     */
    async send(message) {
        await rpc("/pos/webrtc/signal", {
            config_id: this.configId,
            message: { ...message, from: this.getId() },
        });
        const to = message.to ? this.logger.shortId(message.to) : "all";
        const description = this.logger.describeSignal(message);
        this.logger.log("signal", `sent ${description} to ${to}`, message.to);
    }

    /**
     * Passes a message from the bus to `onSignal`, ignoring the ones that are
     * from this device or for another one.
     *
     * @param {Object} message - { type, from, to?, ... }
     */
    receive(message) {
        const id = this.getId();
        if (message.from === id || (message.to && message.to !== id)) {
            return;
        }
        const from = this.logger.shortId(message.from);
        const toAll = message.to ? "" : " to all";
        const description = this.logger.describeSignal(message);
        this.logger.log("signal", `received ${description} from ${from}${toAll}`, message.from);
        this.onSignal(message);
    }
}
