/**
 * Bus channel of a terminal and its customer displays: the config's access
 * token (the displays are public pages).
 *
 * @param {string} accessToken - of the config
 * @returns {string}
 */
export function customerDisplayChannel(accessToken) {
    return accessToken;
}

/**
 * Notification type of the signaling messages of the terminal `identifier`.
 *
 * @param {string} accessToken - of the config
 * @param {string} identifier - of the terminal
 * @returns {string}
 */
export function customerDisplaySignalType(accessToken, identifier) {
    return `${accessToken}-CUSTOMER_DISPLAY_WEBRTC_SIGNAL-${identifier}`;
}

/**
 * Notification type of the messages relayed from the terminal `identifier`.
 *
 * @param {string} accessToken - of the config
 * @param {string} identifier - of the terminal
 * @returns {string}
 */
export function customerDisplayRelayType(accessToken, identifier) {
    return `${accessToken}-CUSTOMER_DISPLAY_WEBRTC_RELAY-${identifier}`;
}
