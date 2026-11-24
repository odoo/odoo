/**
 * One event of the WebRTC plugin, shown in the debug popup.
 */
export class WebRtcLog {
    // Unique id of the next log, in creation order.
    static nextId = 1;

    /**
     * @param {Object} params
     * @param {keyof import("./webrtc_logger").LOG_TYPES} params.type
     * @param {string} params.text
     * @param {string|null} params.peer - id of the device it is about
     */
    constructor({ type, text, peer }) {
        Object.assign(this, { type, text, peer });
        this.id = WebRtcLog.nextId++;
        this.time = new Date();
    }
}
