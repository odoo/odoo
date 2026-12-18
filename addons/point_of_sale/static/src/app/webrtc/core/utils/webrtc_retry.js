import { WebRtcTimer } from "@point_of_sale/app/webrtc/core/utils/webrtc_timer";

// Delays between the attempts
const RETRY_DELAYS = [1000, 2000, 4000, 8000];

/**
 * The retries of an announce or connection: counts the failures for growing
 * delays, with one timer for the current attempt's timeout or the next delay.
 */
export class WebRtcRetry {
    failures = 0;
    timer = new WebRtcTimer();

    get exhausted() {
        return this.failures > RETRY_DELAYS.length;
    }

    /**
     * Counts a failure.
     *
     * @returns {number|null} the delay before the next attempt (ms), or null
     *  once all the attempts are used
     */
    fail() {
        this.failures++;
        return RETRY_DELAYS[this.failures - 1] ?? null;
    }

    /**
     * Counts a failure and calls `callback` after the next delay, unless all
     * the attempts are used.
     *
     * @param {() => void} callback
     * @returns {number|null} the delay (ms), or null once given up
     */
    schedule(callback) {
        const delay = this.fail();
        if (delay !== null) {
            this.timer.set(delay, callback);
        }
        return delay;
    }

    /**
     * Cancels the timer and forgets the failures: starts again from the
     * shortest delay.
     */
    reset() {
        this.timer.clear();
        this.failures = 0;
    }
}

/**
 * The retries of the connections to the other devices, by device id.
 *
 * @extends {Map<string, WebRtcRetry>}
 */
export class WebRtcRetries extends Map {
    /**
     * The retries of `peerId`, created if needed.
     *
     * @param {string} peerId
     * @returns {WebRtcRetry}
     */
    getOrCreate(peerId) {
        if (!this.has(peerId)) {
            this.set(peerId, new WebRtcRetry());
        }
        return this.get(peerId);
    }

    /**
     * Cancels the timer of `peerId` and forgets its failures.
     *
     * @param {string} peerId
     */
    forget(peerId) {
        this.get(peerId)?.timer.clear();
        this.delete(peerId);
    }
}
