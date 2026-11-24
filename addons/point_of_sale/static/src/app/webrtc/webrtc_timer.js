/**
 * A single timeout that can be replaced or cancelled, and tells whether it is
 * still pending.
 */
export class WebRtcTimer {
    timeout = null;

    /**
     * @returns {boolean} whether the callback is still to be called
     */
    get isPending() {
        return this.timeout !== null;
    }

    /**
     * Calls `callback` after `delay` ms, replacing the pending one.
     *
     * @param {number} delay - in ms
     * @param {() => void} callback
     */
    set(delay, callback) {
        this.clear();
        this.timeout = setTimeout(() => {
            this.timeout = null;
            callback();
        }, delay);
    }

    /**
     * Cancels the pending callback.
     */
    clear() {
        clearTimeout(this.timeout);
        this.timeout = null;
    }
}
