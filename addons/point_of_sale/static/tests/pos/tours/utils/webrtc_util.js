/* global posmodel */

import { patch } from "@web/core/utils/patch";
import { cookie } from "@web/core/browser/cookie";
import { session } from "@web/session";

// Helpers of the WebRTC tours, run at the same time in several browsers (see `test_webrtc.py`).

// Devices (id `<name>.<session tag>`; no "-" or "." in names, the logs cut there)
export const T1 = "device1";
export const T2 = "device2";
export const T3 = "device3";

// Cookies
const TEST_ID_KEY = "webrtc_test_id"; // device id
const NO_RTC_KEY = "webrtc_test_no_rtc"; // set on a device whose browser has no WebRTC

// Messages
const HELLO = "Hello"; // sent when a data channel opens

// Timeouts
export const LEAVE_TIMEOUT = 30000;
export const SERVER_BACK_TIMEOUT = 45000; // the bus waits 5 s, then up to 31 s more
const WAIT_TIMEOUT = 8000; // below the step timeout, so its error shows

function deviceName(id) {
    return id?.split(".")[0];
}

// ----- Patches ----- //

/**
 * Patches the WebRTC plugins once their module loads (some tours resume in the backend),
 * only on the devices of the WebRTC tests: the other tours load this file too.
 */
export function patchWebrtcForTests() {
    if (!cookie.get(TEST_ID_KEY)) {
        return;
    }
    if (cookie.get(NO_RTC_KEY)) {
        // Like an old browser: the device only gets the relayed messages.
        window.RTCPeerConnection = undefined;
    }
    whenModuleLoaded(
        "@point_of_sale/app/webrtc/networks/config/webrtc_config_network",
        ({ WebRtcConfigNetwork }) =>
            patch(WebRtcConfigNetwork.prototype, {
                // Device id from the cookie, so the tests know who sends the offer.
                generateId() {
                    const name = cookie.get(TEST_ID_KEY);
                    // The tag of the session, which the server checks.
                    return name
                        ? `${name}.${session.pos_webrtc_session_tag}`
                        : super.generateId(...arguments);
                },
                // Keeps the signaling messages being sent (see `waitSignalingSent`).
                signal() {
                    const promise = super.signal(...arguments);
                    this.pendingSignals ??= new Set();
                    const remove = () => this.pendingSignals.delete(promise);
                    this.pendingSignals.add(promise);
                    promise.then(remove, remove);
                    return promise;
                },
                // "Hello" on open, to know the data channel works both ways.
                onPeerOpen(peer) {
                    super.onPeerOpen(...arguments);
                    peer.send({ type: "text", text: HELLO });
                },
            })
    );
    whenModuleLoaded("@point_of_sale/app/webrtc/logs/webrtc_logger", ({ WebRtcLogger }) =>
        patch(WebRtcLogger.prototype, {
            // Errors only logged: `console.error` would fail the tour.
            logError(text, error, peer = null) {
                this.add("error", `${text}: ${error?.message || error}`, peer);
            },
        })
    );
}

function whenModuleLoaded(name, callback) {
    const module = odoo.loader.modules.get(name);
    if (module) {
        callback(module);
        return;
    }
    odoo.loader.bus.addEventListener("module-started", ({ detail }) => {
        if (detail.moduleName === name) {
            callback(detail.module);
        }
    });
}

// ----- Popup ----- //

export function openDebugPopup() {
    return {
        content: "Open the WebRTC debug popup",
        trigger: ".o-debug-widget-btn[data-tooltip='WebRTC debug']",
        run: "click",
    };
}

export function openTab(name) {
    return {
        content: `Open the ${name} tab`,
        trigger: `.modal .nav-link:contains(${name})`,
        run: "click",
    };
}

function connectedPeerSelector(peer) {
    return `.modal .o_webrtc_peer[data-id^='${peer}.'] .badge.text-bg-success:contains(connected)`;
}

function logSelector({ type, peer, text, textStart, textPart }) {
    let selector = `.modal .o_webrtc_log[data-type='${type}']`;
    if (peer) {
        selector += `[data-peer^='${peer}.']`;
    }
    if (text) {
        selector += `[data-text='${text}']`;
    }
    if (textStart) {
        selector += `[data-text^='${textStart}']`;
    }
    if (textPart) {
        selector += `[data-text*='${textPart}']`;
    }
    return selector;
}

/**
 * Logs of the given type, from the logger: the popup shows new logs only once rendered.
 */
function getLogs(type) {
    return posmodel.configNetwork.logger.logs().filter((log) => log.type === type);
}

// ----- Actions ----- //

function broadcastHi() {
    return [
        openTab("Actions"),
        {
            content: 'Broadcast "Hi"',
            trigger: ".modal button.control-button:contains(Broadcast):enabled",
            run: "click",
        },
    ];
}

/**
 * Broadcasts any text through the plugin (the popup button only sends "Hi"),
 * over WebRTC only, like the popup button.
 */
export function broadcast(text) {
    return {
        content: `Broadcast "${text}"`,
        trigger: ".modal",
        run: () => posmodel.configNetwork.broadcast({ type: "text", text }, { relay: false }),
    };
}

/**
 * Sends `text` to the other devices, over WebRTC and through the server.
 */
export function sayToAll(text) {
    return {
        content: `Say "${text}" to all the devices`,
        trigger: ".modal",
        run: () => posmodel.configNetwork.broadcast({ type: "text", text }),
    };
}

/**
 * Sends `text` through the server only, and waits for the server to have it: the
 * server relays in order, so the messages relayed before arrived.
 */
export function relayOnly(text) {
    return {
        content: `Relay "${text}" through the server only`,
        trigger: ".modal",
        run: () => {
            const { relay } = posmodel.configNetwork;
            relay.send({ type: "text", text }, []);
            return waitFor(() => !relay.pending.length, `"${text}" not relayed`);
        },
    };
}

/**
 * Cuts the device from the server with a simulated `offline` event: the bus
 * closes its websocket until `reconnectServer`.
 */
export function cutServer() {
    return {
        content: "Cut the device from the server",
        trigger: ".modal",
        run: () =>
            new Promise((resolve) => {
                posmodel.configNetwork.bus.addEventListener("BUS:DISCONNECT", resolve, {
                    once: true,
                });
                window.dispatchEvent(new Event("offline"));
            }),
    };
}

/**
 * Reconnects a device cut by `cutServer`, and waits for it to announce itself
 * again. The logs must have been cleared before.
 */
export function reconnectServer() {
    return [
        {
            content: "Reconnect the device to the server",
            trigger: ".modal",
            run: () => window.dispatchEvent(new Event("online")),
        },
        openTab("Logs"),
        {
            content: "Wait for the device to announce itself again",
            trigger: logSelector({ type: "signal", text: "sent announce to all" }),
            timeout: SERVER_BACK_TIMEOUT,
        },
    ];
}

/**
 * Clears the logs and waits for the popup to show it. The old logs are marked,
 * as the popup may never be empty.
 */
export function clearLogs() {
    return [
        openTab("Logs"),
        {
            content: "Mark the logs shown before the clear",
            trigger: ".modal",
            run: () => {
                for (const element of document.querySelectorAll(".modal .o_webrtc_log")) {
                    element.classList.add("o_webrtc_log_cleared");
                }
            },
        },
        {
            content: "Clear the logs",
            trigger: ".modal .o_webrtc_clear_logs:enabled",
            run: "click",
        },
        {
            content: "Wait for the logs to be cleared",
            trigger: ".modal:not(:has(.o_webrtc_log_cleared))",
        },
    ];
}

/**
 * The connection to the device `name`, from the plugin.
 */
function getPeer(name) {
    const peer = [...posmodel.configNetwork.peers.values()].find(
        (peer) => deviceName(peer.id) === name
    );
    if (!peer) {
        throw new Error(`No connection to ${name}`);
    }
    return peer;
}

/**
 * Restarts ICE on the connection to `peer` (a real network cut can't be made
 * locally), and checks that it started.
 */
export function restartIce(peer) {
    return {
        content: `Restart ICE on the connection to ${peer}`,
        trigger: ".modal",
        run: async () => {
            const { id, attempt } = getPeer(peer);
            await posmodel.configNetwork.restart(id);
            if (getPeer(peer).attempt === attempt) {
                throw new Error(`The restart of the connection to ${peer} didn't start`);
            }
        },
    };
}

// ----- Waits ----- //

/**
 * Resolves once `condition` (sync or async) returns true, rejects after
 * `timeout` ms.
 */
async function waitFor(condition, description, timeout = WAIT_TIMEOUT) {
    const end = Date.now() + timeout;
    while (!(await condition())) {
        if (Date.now() > end) {
            throw new Error(`Timeout: ${description}`);
        }
        await new Promise((resolve) => setTimeout(resolve, 100));
    }
}

// ICE ufrags of each peer connection (see `waitIceRestarted`)
const iceCredentials = new Map();

/**
 * The ICE username fragments of the local and remote descriptions of `pc`.
 *
 * @param {RTCPeerConnection} pc
 * @returns {{ local: string|undefined, remote: string|undefined }}
 */
function getIceUfrags(pc) {
    const ufragOf = (description) => description?.sdp.match(/a=ice-ufrag:(\S+)/)?.[1];
    return { local: ufragOf(pc.localDescription), remote: ufragOf(pc.remoteDescription) };
}

/**
 * Remembers the ICE credentials of the connection to `peer`, for the next
 * `waitIceRestarted`. To do before the restart starts, on both devices.
 */
export function rememberIceCredentials(peer) {
    return {
        content: `Remember the ICE credentials of the connection to ${peer}`,
        trigger: ".modal",
        run: () => {
            const { pc } = getPeer(peer);
            if (pc.signalingState !== "stable") {
                throw new Error(`The connection to ${peer} is being negotiated`);
            }
            iceCredentials.set(peer, getIceUfrags(pc));
        },
    };
}

/**
 * Waits for the connection to `peer` to be restarted: connected, with new ICE
 * credentials on both sides. Not the path in use: the browser may keep the old one.
 */
export function waitIceRestarted(peer) {
    return {
        content: `Wait for the connection to ${peer} to be restarted with new ICE credentials`,
        trigger: ".modal",
        run: () => {
            const before = iceCredentials.get(peer);
            if (!before) {
                throw new Error(
                    `No ICE credentials remembered for ${peer}: call rememberIceCredentials first`
                );
            }
            return waitFor(() => {
                const { pc } = getPeer(peer);
                if (pc.signalingState !== "stable" || pc.connectionState !== "connected") {
                    return false;
                }
                const current = getIceUfrags(pc);
                if (current.local === before.local || current.remote === before.remote) {
                    return false;
                }
                iceCredentials.set(peer, current);
                return true;
            }, `the connection to ${peer} has no new ICE credentials`);
        },
    };
}

export function waitPeersConnected(peers) {
    return [
        openTab("Peers"),
        ...peers.map((peer) => ({
            content: `Wait for ${peer} to be connected`,
            trigger: connectedPeerSelector(peer),
        })),
        // "Hello" received: the channel is open on both sides.
        openTab("Logs"),
        ...peers.map((peer) => ({
            content: `Wait for the data channel with ${peer} to be open`,
            trigger: logSelector({ type: "message", peer, textStart: `received "${HELLO}"` }),
        })),
    ];
}

/**
 * Waits for the announce of `peer` to be ignored, since this device is
 * already connected to it.
 */
export function waitAnnounceIgnored(peer, { timeout } = {}) {
    return [
        openTab("Logs"),
        {
            content: `Wait for the announce of ${peer} to be ignored`,
            trigger: logSelector({
                type: "signal",
                text: `ignored announce from ${peer}: existing connection (connected)`,
            }),
            timeout,
        },
    ];
}

/**
 * Waits for the signaling messages being sent: they are only logged once sent.
 */
function waitSignalingSent() {
    return {
        content: "Wait for the signaling messages being sent",
        trigger: ".modal",
        run: () => Promise.allSettled(posmodel.configNetwork.pendingSignals ?? []),
    };
}

export function waitMessageFrom(peers, text, { timeout } = {}) {
    return [
        openTab("Logs"),
        ...peers.map((peer) => ({
            content: `Wait for the "${text}" of ${peer}`,
            trigger: logSelector({
                type: "message",
                peer,
                text: `received "${text}" from ${peer}`,
            }),
            timeout,
        })),
    ];
}

/**
 * Waits for `peer` to be removed because it closed the data channel, while
 * `remaining` stay connected.
 */
export function waitPeerLeft(peer, remaining) {
    return [
        openTab("Peers"),
        {
            content: `Wait for ${peer} to be removed from the peers`,
            trigger: `.modal:not(:has(.o_webrtc_peer[data-id^='${peer}.']))`,
        },
        ...remaining.map((other) => ({
            content: `Check that ${other} is still connected`,
            trigger: connectedPeerSelector(other),
        })),
        openTab("Logs"),
        {
            content: `Check that ${peer} was removed because it said it leaves`,
            trigger: logSelector({ type: "peer", peer, text: "closed: left" }),
        },
    ];
}

// ----- Order notifications ----- //

// Order ids of the snoozes handled by this device (see `recordSnoozes`)
const handledSnoozes = [];
// For each snooze relayed from another device: whether it excluded this device, reached over WebRTC
const relayedSnoozes = [];

/**
 * Records the snoozes this device handles, and the relayed ones it receives,
 * before it ignores them or not.
 */
export function recordSnoozes() {
    return {
        content: "Record the snoozes received",
        trigger: ".modal",
        run: () => {
            const { configNetwork: webrtc } = posmodel;
            const handler = webrtc.messageHandlers.get("snooze");
            webrtc.messageHandlers.set("snooze", (message, peerId) => {
                handledSnoozes.push(message.orderId);
                handler(message, peerId);
            });
            const receive = webrtc.relay.receive.bind(webrtc.relay);
            webrtc.relay.receive = (payload) => {
                if (payload.message.type === "snooze" && !webrtc.isOwnId(payload.from)) {
                    relayedSnoozes.push(payload.exclude.some((id) => webrtc.isOwnId(id)));
                }
                receive(payload);
            };
        },
    };
}

function orderNotificationText(orderId) {
    return `New self order ${orderId}`;
}

/**
 * Shows the notification of a new order `orderId`, like a self order coming
 * from the server, and waits for it.
 */
export function showOrderNotification(orderId) {
    return [
        {
            content: `Show the notification of the order ${orderId}`,
            trigger: ".modal",
            run: () =>
                posmodel.deviceSync.displayNotification(
                    { id: orderId },
                    { message: orderNotificationText(orderId), name: "Review", onClick() {} }
                ),
        },
        {
            content: `Wait for the notification of the order ${orderId}`,
            trigger: `.o_notification:contains("${orderNotificationText(orderId)}")`,
        },
    ];
}

/**
 * The user closes the notification of the order `orderId`.
 */
export function closeOrderNotification(orderId) {
    return {
        content: `Close the notification of the order ${orderId}`,
        trigger: `.o_notification:contains("${orderNotificationText(
            orderId
        )}") .o_notification_close`,
        run: "click",
    };
}

/**
 * Waits for the notification of the order `orderId` to be closed.
 */
export function waitOrderNotificationClosed(orderId) {
    return {
        content: `Wait for the notification of the order ${orderId} to be closed`,
        trigger: `body:not(:has(.o_notification:contains("${orderNotificationText(orderId)}")))`,
    };
}

/**
 * Checks the snoozes handled by this device (order ids), and the relayed ones
 * it received (whether they excluded this device), since `recordSnoozes`.
 */
export function checkSnoozes({ handled, relayedExcluded }) {
    return {
        content: "Check the snoozes received",
        trigger: ".modal",
        run: () => {
            assertSameItems(handledSnoozes, handled, "Snoozes handled");
            assertSameItems(
                relayedSnoozes,
                relayedExcluded,
                "Relayed snoozes excluding this device"
            );
        },
    };
}

// ----- Checks ----- //

/**
 * Checks that the peers are exactly `peers`.
 */
function checkPeers(peers) {
    return {
        content: `Check that the peers are exactly ${peers.join(", ")}`,
        trigger: ".modal",
        run: () => {
            // Read from the plugin rather than from the popup, like `getLogs`.
            const ids = [...posmodel.configNetwork.peerStates().keys()].map(deviceName);
            assertSameItems(ids, peers, "Peers");
        },
    };
}

/**
 * Checks that the connection to `peer` was kept since the logs were cleared:
 * connected, never closed, no new "Hello".
 */
export function checkConnectionKept(peer) {
    return [
        openTab("Peers"),
        {
            content: `Check that ${peer} is still connected`,
            trigger: connectedPeerSelector(peer),
        },
        checkPeers([peer]),
        openTab("Logs"),
        {
            content: `Check that the connection to ${peer} was neither closed nor replaced`,
            trigger: ".modal",
            run: () => {
                const hellos = getLogs("message").filter((log) => log.text.includes(`"${HELLO}"`));
                const texts = [...getLogs("peer"), ...hellos].map((log) => log.text);
                if (texts.length) {
                    throw new Error(`Connection to ${peer} not kept: ${JSON.stringify(texts)}`);
                }
            },
        },
    ];
}

/**
 * Checks that the connection to `peer` was restarted and kept since the logs
 * were cleared: peer logs are `peerLogs`, no new "Hello", no error.
 */
export function checkConnectionRestarted(peer, peerLogs) {
    return [
        openTab("Peers"),
        {
            content: `Check that ${peer} is still connected`,
            trigger: connectedPeerSelector(peer),
        },
        checkPeers([peer]),
        openTab("Logs"),
        {
            content: `Check that the connection to ${peer} was restarted, and kept`,
            trigger: ".modal",
            run: () => {
                const texts = getLogs("peer").map((log) => log.text);
                assertSameItems(texts, peerLogs, "Peer logs");
                const hellos = getLogs("message").filter((log) => log.text.includes(`"${HELLO}"`));
                const errors = getLogs("error");
                if (hellos.length || errors.length) {
                    const unexpected = [...hellos, ...errors].map((log) => log.text);
                    throw new Error(`Unexpected logs: ${JSON.stringify(unexpected)}`);
                }
            },
        },
    ];
}

function checkOneHiFromEachPeer(peers) {
    return [
        openTab("Logs"),
        {
            content: 'Check that exactly one "Hi" was received from each peer',
            trigger: logSelector({ type: "message" }),
            run: () => {
                const senders = getLogs("message")
                    .map((log) => ({ ...log, peer: deviceName(log.peer) }))
                    .filter((log) => log.text === `received "Hi" from ${log.peer}`)
                    .map((log) => log.peer);
                assertSameItems(senders, peers, '"Hi" senders');
            },
        },
    ];
}

// Candidate logs, ignored: their number changes from run to run
const CANDIDATES_LOG =
    /^((sent|received) \d+ candidate\(s\) |ignored candidates from \S+: old attempt )/;

/**
 * Checks the signaling logs of this device in any order, apart from the
 * candidates, once the messages being sent are logged.
 */
export function checkSignaling(expected) {
    return [
        waitSignalingSent(),
        openTab("Logs"),
        {
            content: "Check the signaling messages",
            trigger: expected.length ? logSelector({ type: "signal" }) : ".modal",
            run: () => {
                const texts = getLogs("signal")
                    .map((log) => log.text)
                    .filter((text) => !CANDIDATES_LOG.test(text));
                assertSameItems(texts, expected, "Signaling messages");
            },
        },
    ];
}

/**
 * Waits for candidates sent to and received from each of `peers`.
 */
export function checkCandidates(peers) {
    return [
        openTab("Logs"),
        ...peers.flatMap((peer) => [
            {
                content: `Wait for candidates sent to ${peer}`,
                trigger: logSelector({
                    type: "signal",
                    peer,
                    textStart: "sent ",
                    textPart: " candidate(s) to ",
                }),
            },
            {
                content: `Wait for candidates received from ${peer}`,
                trigger: logSelector({
                    type: "signal",
                    peer,
                    textStart: "received ",
                    textPart: " candidate(s) from ",
                }),
            },
        ]),
    ];
}

function assertSameItems(actual, expected, what) {
    const sortedActual = JSON.stringify([...actual].sort());
    const sortedExpected = JSON.stringify([...expected].sort());
    if (sortedActual !== sortedExpected) {
        throw new Error(`${what}: expected ${sortedExpected}, got ${sortedActual}`);
    }
}

// ----- Tours ----- //

/**
 * Steps of one device connecting to the others, then saying "Hi" after the
 * devices in `hiAfter`.
 *
 * @param {Object} params
 * @param {string[]} params.peers - names of the other devices
 * @param {string[]} params.hiAfter - names of the devices saying "Hi" before this one
 */
export function connectAndSayHi({ peers, hiAfter }) {
    return [
        waitPeersConnected(peers),
        waitMessageFrom(hiAfter, "Hi"),
        broadcastHi(),
        waitMessageFrom(peers, "Hi"),
        checkOneHiFromEachPeer(peers),
    ].flat();
}
