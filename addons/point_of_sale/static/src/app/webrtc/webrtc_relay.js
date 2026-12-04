import { ConnectionLostError, rpc } from "@web/core/network/rpc";
import { WebRtcRetry } from "@point_of_sale/app/webrtc/webrtc_retry";
import { webrtcChannel } from "@point_of_sale/app/webrtc/webrtc_signaling";

// Delay between the retries once the growing ones are used
const MAX_RETRY_DELAY = 8000;

/**
 * Notification type of the relayed messages of a config.
 *
 * @param {number} configId
 * @returns {string}
 */
export function webrtcRelayType(configId) {
    return `WEBRTC_RELAY-${configId}`;
}

/**
 * The messages between the devices of a config relayed by the server, for the
 * devices not reached over WebRTC: sent with a route, received on the bus.
 * Every device listens to them, WebRTC enabled or not.
 */
export class WebRtcRelay {
    configId = null;

    /** @type {{ message: Object, exclude: string[], logged: boolean }[]} */
    pending = [];
    sending = false;
    flushAgain = false;
    retry = new WebRtcRetry();

    /**
     * @param {Object} params
     * @param {import("@bus/services/bus_plugin").BusPlugin} params.bus
     * @param {import("./logs/webrtc_logger").WebRtcLogger} params.logger
     * @param {() => string} params.getId - id of this device
     * @param {(id: string) => boolean} params.isOwnId - whether `id` is one
     *  of this device, current or previous
     * @param {(from: string, message: Object) => void} params.onMessage -
     *  receives the messages for this device
     */
    constructor({ bus, logger, getId, isOwnId, onMessage }) {
        Object.assign(this, { bus, logger, getId, isOwnId, onMessage });
    }

    /**
     * Listens to the relayed messages of `configId`, and sends the ones sent
     * before.
     *
     * @param {number} configId
     */
    start(configId) {
        this.configId = configId;
        this.bus.addChannel(webrtcChannel(configId));
        this.bus.subscribe(webrtcRelayType(configId), (payload) => this.receive(payload));
        this.flush();
    }

    /**
     * Sends `message` to the devices of the config, except the ones in
     * `exclude`, after the pending messages. Kept until `start` if not
     * started yet.
     *
     * @param {Object} message - { type, ... }
     * @param {string[]} exclude - ids of the devices that already received it
     */
    send(message, exclude) {
        this.pending.push({ message, exclude, logged: false });
        this.flush();
    }

    /**
     * Sends the pending messages one at a time, so that the server relays
     * them in order. Stops at the first one that can't reach the server: it
     * and the next ones are kept for the next flush, planned with a growing
     * delay. Asked during a flush (e.g. the bus is back), flushes again at
     * once if that one can't send all.
     */
    async flush() {
        if (!this.configId) {
            return;
        }
        if (this.sending) {
            this.flushAgain = true;
            return;
        }
        this.sending = true;
        this.retry.timer.clear();
        let sentAll;
        do {
            this.flushAgain = false;
            sentAll = await this.sendPending();
        } while (!sentAll && this.flushAgain);
        this.sending = false;
        if (sentAll) {
            this.retry.reset();
        } else {
            const delay = this.retry.fail() ?? MAX_RETRY_DELAY;
            this.retry.timer.set(delay, () => this.flush());
        }
    }

    /**
     * Sends the pending messages one at a time, until one can't reach the
     * server. Logs once each message kept pending.
     *
     * @returns {Promise<boolean>} whether all were sent
     */
    async sendPending() {
        while (this.pending.length) {
            const { message, exclude } = this.pending[0];
            if (!(await this.sendOne(message, exclude))) {
                for (const entry of this.pending.filter((entry) => !entry.logged)) {
                    const description = this.logger.describeMessage(entry.message);
                    this.logger.log(
                        "message",
                        `relay of ${description} pending: server unreachable`
                    );
                    entry.logged = true;
                }
                return false;
            }
            this.pending.shift();
        }
        return true;
    }

    /**
     * Asks the server to relay `message`. A message it refuses is only
     * logged: sending it again would be refused again.
     *
     * @param {Object} message
     * @param {string[]} exclude
     * @returns {Promise<boolean>} false if the server can't be reached
     */
    async sendOne(message, exclude) {
        const description = this.logger.describeMessage(message);
        try {
            await rpc("/pos/webrtc/relay", {
                config_id: this.configId,
                sender: this.getId(),
                message,
                exclude,
            });
        } catch (error) {
            if (error instanceof ConnectionLostError) {
                return false;
            }
            this.logger.logError(`Failed to relay ${description}`, error);
            return true;
        }
        this.logger.log("message", `relayed ${description}, except to ${exclude.length} devices`);
        return true;
    }

    /**
     * Passes a message from the bus to `onMessage`, ignoring the ones from
     * this device or that it already received over WebRTC.
     *
     * @param {Object} payload
     * @param {string} payload.from
     * @param {Object} payload.message
     * @param {string[]} payload.exclude
     */
    receive({ from, message, exclude }) {
        if (this.isOwnId(from) || exclude.some((id) => this.isOwnId(id))) {
            return;
        }
        this.onMessage(from, message);
    }
}
