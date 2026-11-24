import { WebRtcRetry } from "@point_of_sale/app/webrtc/webrtc_retry";

/**
 * Announces this device to all the devices of the config, so that they
 * connect to it: retried with growing delays if it fails, and again when the
 * bus comes back, as the last announce may have been lost meanwhile.
 */
export class WebRtcAnnouncer {
    shouldAnnounceAgain = false;
    stopped = false;
    retry = new WebRtcRetry();

    /**
     * @param {Object} params
     * @param {(message: Object) => Promise<void>} params.signal - sends a
     *  signaling message through the server
     * @param {import("./logs/webrtc_logger").WebRtcLogger} params.logger
     */
    constructor({ signal, logger }) {
        Object.assign(this, { signal, logger });
    }

    /**
     * Tells all the devices of the config that this one is here, retrying
     * later if it fails.
     *
     * @returns {Promise<void>}
     */
    async tryAnnounce() {
        this.stopped = false;
        this.shouldAnnounceAgain = false;
        this.retry.timer.clear();
        try {
            await this.signal({ type: "announce" });
            this.retry.reset();
        } catch (error) {
            if (this.stopped) {
                return;
            }
            this.shouldAnnounceAgain = true;
            this.logger.logError("Failed to announce", error);
            this.retryLater();
        }
    }

    /**
     * Schedules the next `tryAnnounce` after a failure, with growing delays,
     * and gives up after the last one.
     */
    retryLater() {
        const delay = this.retry.fail();
        if (delay === null) {
            this.logger.log("lifecycle", `announce: gave up after ${this.retry.failures} attempts`);
            this.retry.reset();
            return;
        }
        this.logger.log("lifecycle", `announcing again in ${delay / 1000} s`);
        this.retry.timer.set(delay, () => this.tryAnnounce());
    }

    /**
     * The bus is disconnected: the announces sent meanwhile may be lost.
     */
    onBusDisconnected() {
        this.shouldAnnounceAgain = true;
    }

    /**
     * Announces the device again when the bus is back, if its last announce
     * may have been lost meanwhile.
     */
    onBusConnected() {
        if (!this.shouldAnnounceAgain) {
            return;
        }
        this.logger.log("lifecycle", "bus connected again");
        this.tryAnnounce();
    }

    /**
     * Cancels the pending retry, and the one of an announce being sent.
     */
    stop() {
        this.stopped = true;
        this.retry.reset();
    }
}
