/**
 * The signaling messages between the devices of a network, relayed by the
 * server: sent with `post` (defined by a subclass), received on the bus.
 */
export class WebRtcSignaling {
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
     * Listens to the signaling messages of the network.
     *
     * @param {Object} params - given to `getChannel` and `getNotificationType`
     */
    start(params) {
        this.bus.addChannel(this.getChannel(params));
        this.bus.subscribe(this.getNotificationType(params), (message) => this.receive(message));
    }

    /**
     * Bus channel of the signaling messages.
     *
     * @param {Object} params - given to `start`
     * @returns {string}
     */
    getChannel(params) {
        throw new Error("WebRTC: a signaling must define its channel");
    }

    /**
     * Notification type of the signaling messages, specific to the network.
     *
     * @param {Object} params - given to `start`
     * @returns {string}
     */
    getNotificationType(params) {
        throw new Error("WebRTC: a signaling must define its notification type");
    }

    /**
     * Sends a signaling message to the other devices through the server.
     * Rejects if the server can't be reached.
     *
     * @param {Object} message - { type, to?, ... }, without `from`
     * @returns {Promise<void>}
     */
    async send(message) {
        await this.post({ ...message, from: this.getId() });
        const to = message.to ? this.logger.shortId(message.to) : "all";
        const description = this.logger.describeSignal(message);
        this.logger.log("signal", `sent ${description} to ${to}`, message.to);
    }

    /**
     * Sends a signaling message to the server, which relays it on the bus.
     *
     * @param {Object} message - { type, from, to?, ... }
     * @returns {Promise<void>}
     */
    post(message) {
        throw new Error("WebRTC: a signaling must define its post");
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
