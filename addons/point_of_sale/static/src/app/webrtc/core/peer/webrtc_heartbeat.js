import { WebRtcTimer } from "@point_of_sale/app/webrtc/core/utils/webrtc_timer";

// Timeouts
const PING_INTERVAL = 10000;
const HEARTBEAT_TIMEOUT = 30000;

/**
 * The heartbeat on the data channel of a peer: pings the other device
 * regularly, and reports it silent if nothing is received for a while.
 */
export class WebRtcHeartbeat {
    pingTimer = null;
    silenceTimer = new WebRtcTimer();

    /**
     * @param {Object} params
     * @param {string} params.id - id of the other device
     * @param {import("@point_of_sale/app/webrtc/logs/webrtc_logger").WebRtcLogger} params.logger
     * @param {(channel: RTCDataChannel) => boolean} params.isCurrent - the
     *  channel is still the one of the open connection
     * @param {() => void} params.onSilent - nothing received for `HEARTBEAT_TIMEOUT`
     */
    constructor({ id, logger, isCurrent, onSilent }) {
        Object.assign(this, { id, logger, isCurrent, onSilent });
    }

    /**
     * @param {RTCDataChannel} channel
     */
    start(channel) {
        if (!this.isCurrent(channel)) {
            return;
        }
        clearInterval(this.pingTimer);
        this.pingTimer = setInterval(() => this.send(channel, "ping"), PING_INTERVAL);
        this.resetSilenceTimer(channel);
    }

    /**
     * Reports the other device silent if nothing more is received on
     * `channel` within `HEARTBEAT_TIMEOUT`.
     *
     * @param {RTCDataChannel} channel
     */
    resetSilenceTimer(channel) {
        if (!this.isCurrent(channel)) {
            return;
        }
        this.silenceTimer.set(HEARTBEAT_TIMEOUT, () => {
            if (this.isCurrent(channel)) {
                this.onSilent();
            }
        });
    }

    /**
     * Sends a ping or a pong, if `channel` is open.
     *
     * @param {RTCDataChannel} channel
     * @param {"ping"|"pong"} type
     */
    send(channel, type) {
        if (channel.readyState !== "open") {
            return;
        }
        try {
            channel.send(JSON.stringify({ type }));
        } catch (error) {
            this.logger.logError(`Failed to send a ${type}`, error, this.id);
        }
    }

    stop() {
        clearInterval(this.pingTimer);
        this.pingTimer = null;
        this.silenceTimer.clear();
    }
}
