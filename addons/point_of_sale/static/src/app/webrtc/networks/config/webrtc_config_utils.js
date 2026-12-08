/**
 * Bus channel of the signaling and relayed messages of a config.
 *
 * @param {number} configId
 * @returns {string}
 */
export function webrtcChannel(configId) {
    return `pos.config_webrtc_${configId}`;
}

/**
 * Notification type of the signaling messages of a config.
 *
 * @param {number} configId
 * @returns {string}
 */
export function webrtcSignalType(configId) {
    return `WEBRTC_SIGNAL-${configId}`;
}

/**
 * Notification type of the relayed messages of a config.
 *
 * @param {number} configId
 * @returns {string}
 */
export function webrtcRelayType(configId) {
    return `WEBRTC_RELAY-${configId}`;
}
