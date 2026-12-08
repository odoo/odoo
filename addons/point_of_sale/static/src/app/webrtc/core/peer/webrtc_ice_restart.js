import { WebRtcRetry } from "@point_of_sale/app/webrtc/core/utils/webrtc_retry";
import { WebRtcTimer } from "@point_of_sale/app/webrtc/core/utils/webrtc_timer";

/**
 * The ICE restart state of a peer: whether a restart is in progress, the
 * timer starting one after a disconnection, and the retries of its offer.
 */
export class WebRtcIceRestart {
    inProgress = false;
    timer = new WebRtcTimer();
    retry = new WebRtcRetry();

    /**
     * The connection works again: ends the restart and forgets its failures.
     */
    onConnected() {
        this.inProgress = false;
        this.retry.reset();
    }

    /**
     * Cancels the timers, when the connection is closed.
     */
    stop() {
        this.timer.clear();
        this.retry.timer.clear();
    }
}
