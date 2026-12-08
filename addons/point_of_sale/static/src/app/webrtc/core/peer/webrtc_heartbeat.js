// Timeouts
const PING_INTERVAL = 10000;
const HEARTBEAT_TIMEOUT = 30000;

/**
 * The heartbeat on the data channel of a peer: pings the other device
 * regularly, and reports it silent if nothing is received for a while.
 */
export class WebRtcHeartbeat {
    pingTimer = null;
    silenceTimer = null;

    /**
     * @param {Object} params
     * @param {string} params.id - id of the other device
     * @param {import("./logs/webrtc_logger").WebRtcLogger} params.logger
     * @param {(channel: RTCDataChannel) => boolean} params.isCurrent - the
     *  channel is still the one of the open connection
     * @param {() => void} params.onSilent - nothing received for `HEARTBEAT_TIMEOUT`
     */
    constructor({ id, logger, isCurrent, onSilent }) {
        Object.assign(this, { id, logger, isCurrent, onSilent });
    }

    /**
     * Pings the other device regularly, and reports it silent if nothing is
     * received for `HEARTBEAT_TIMEOUT`.
     *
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
        clearTimeout(this.silenceTimer);
        this.silenceTimer = setTimeout(() => {
            if (this.isCurrent(channel)) {
                this.onSilent();
            }
        }, HEARTBEAT_TIMEOUT);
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

    /**
     * Stops pinging the other device and watching its silence.
     */
    stop() {
        clearInterval(this.pingTimer);
        clearTimeout(this.silenceTimer);
        this.pingTimer = null;
        this.silenceTimer = null;
    }
}
