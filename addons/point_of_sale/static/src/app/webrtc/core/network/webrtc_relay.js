import { ConnectionLostError } from "@web/core/network/rpc";
import { WebRtcRetry } from "@point_of_sale/app/webrtc/core/utils/webrtc_retry";

// Delay between the retries once the growing ones are used
const MAX_RETRY_DELAY = 8000;

/**
 * Messages relayed by the server to the devices not reached over WebRTC:
 * sent with `post` (defined by a subclass), received on the bus by every device.
 */
export class WebRtcRelay {
    started = false;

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
     * @param {boolean} [params.held=false] - true to keep the messages until
     *  `release`
     */
    constructor({ bus, logger, getId, isOwnId, onMessage, held = false }) {
        Object.assign(this, { bus, logger, getId, isOwnId, onMessage, held });
    }

    /**
     * Listens to the relayed messages of the network, and sends the ones sent
     * before.
     *
     * @param {Object} params - given to `getChannel` and `getNotificationType`
     */
    start(params) {
        this.started = true;
        this.bus.addChannel(this.getChannel(params));
        this.bus.subscribe(this.getNotificationType(params), (payload) => this.receive(payload));
        this.flush();
    }

    /**
     * Sends the messages held since the relay was created.
     */
    release() {
        if (this.held) {
            this.held = false;
            this.flush();
        }
    }

    /**
     * Bus channel of the relayed messages.
     *
     * @param {Object} params - given to `start`
     * @returns {string}
     */
    getChannel(params) {
        throw new Error("WebRTC: a relay must define its channel");
    }

    /**
     * Notification type of the relayed messages, specific to the network.
     *
     * @param {Object} params - given to `start`
     * @returns {string}
     */
    getNotificationType(params) {
        throw new Error("WebRTC: a relay must define its notification type");
    }

    /**
     * Sends `message` to the devices of the network except `exclude`, after the
     * pending messages. Kept until `start`, and until `release` if held.
     *
     * @param {Object} message - { type, ... }
     * @param {string[]} exclude - ids of the devices that already received it
     * @param {Object} [options]
     * @param {boolean} [options.replacePending=false] - true to drop the
     *  messages of the same type still waiting, when only the last one matters
     */
    send(message, exclude, { replacePending = false } = {}) {
        if (replacePending) {
            this.dropPending(message.type);
        }
        this.pending.push({ message, exclude, logged: false });
        this.flush();
    }

    /**
     * Drops the pending messages of type `type`. One being sent still reaches
     * the server, but isn't sent again if it can't.
     *
     * @param {string} type
     */
    dropPending(type) {
        const kept = this.pending.filter(({ message }) => message.type !== type);
        const dropped = this.pending.length - kept.length;
        if (dropped) {
            this.logger.log("message", `dropped ${dropped} outdated "${type}" pending relay`);
        }
        this.pending = kept;
    }

    /**
     * Sends the pending messages in order, one at a time. Those that can't reach
     * the server are kept for a later flush, retried with growing delays.
     */
    async flush() {
        if (!this.started || this.held) {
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
            const entry = this.pending[0];
            if (!(await this.sendOne(entry.message, entry.exclude))) {
                for (const waiting of this.pending.filter((other) => !other.logged)) {
                    const description = this.logger.describeMessage(waiting.message);
                    this.logger.log(
                        "message",
                        `relay of ${description} pending: server unreachable`
                    );
                    waiting.logged = true;
                }
                return false;
            }
            this.pending = this.pending.filter((other) => other !== entry);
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
            await this.post({ sender: this.getId(), message, exclude });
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
     * Asks the server to relay a message on the bus.
     *
     * @param {Object} payload
     * @param {string} payload.sender - id of this device
     * @param {Object} payload.message
     * @param {string[]} payload.exclude
     * @returns {Promise<void>}
     */
    post(payload) {
        throw new Error("WebRTC: a relay must define its post");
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
