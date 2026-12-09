/**
 * Bus channel of the signaling and relayed messages of a config.
 *
 * @param {number} configId
 * @returns {string}
 */
export function configChannel(configId) {
    return `pos.config_webrtc_${configId}`;
}

/**
 * Notification type of the signaling messages of a config.
 *
 * @param {number} configId
 * @returns {string}
 */
export function configSignalType(configId) {
    return `WEBRTC_CONFIG_SIGNAL-${configId}`;
}

/**
 * Notification type of the relayed messages of a config.
 *
 * @param {number} configId
 * @returns {string}
 */
export function configRelayType(configId) {
    return `WEBRTC_CONFIG_RELAY-${configId}`;
}
