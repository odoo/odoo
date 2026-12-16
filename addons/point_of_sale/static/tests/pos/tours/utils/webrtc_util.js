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
const STEP_TIMEOUT = 10000; // default of the tour steps
const WAIT_MARGIN = 2000; // a `waitFor` ends this much before its step, so its error shows
const POLL_INTERVAL = 100; // between two checks of a `waitFor` condition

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
                    peer.send({ type: "log", text: HELLO });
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

// ----- Logs and peers ----- //

function getLogs(type = null) {
    const logs = posmodel.configNetwork.logger.logs();
    return type ? logs.filter((log) => log.type === type) : logs;
}

// Logs already matched by a `waitLog`, which the next ones skip
const matchedLogs = new Set();

/**
 * Step waiting for a log about `peer` (any if null) whose text is `text` (or
 * matches it, if a function), not matched by a previous `waitLog`: waiting
 * twice for the same log needs it to be logged twice.
 */
function waitLog(content, peer, text) {
    const matchText = typeof text === "function" ? text : (logText) => logText === text;
    const match = (log) => deviceName(log.peer) === peer && matchText(log.text);
    return waitStep(content, () => {
        const log = getLogs().find((log) => !matchedLogs.has(log) && match(log));
        if (log) {
            matchedLogs.add(log);
        }
        return Boolean(log);
    });
}

/**
 * State of each peer, by device name.
 */
function getPeerStates() {
    return new Map(
        [...posmodel.configNetwork.peerStates()].map(([id, state]) => [deviceName(id), state])
    );
}

function isConnected(peer) {
    return getPeerStates().get(peer) === "connected";
}

function hasPeer(peer) {
    return getPeerStates().has(peer);
}

// ----- Actions ----- //

/**
 * Broadcasts `text` to the other devices, over WebRTC only, or also through
 * the server with `relay`.
 */
export function broadcast(text, { relay = false } = {}) {
    return {
        content: `Broadcast "${text}"${relay ? " over WebRTC and the server" : ""}`,
        trigger: "body",
        run: () => posmodel.configNetwork.broadcast({ type: "log", text }, { relay }),
    };
}

/**
 * Leaves the PoS with a simulated `pagehide` event, without loading another page:
 * the device says bye to the others and closes its connections.
 */
export function leavePos() {
    return {
        content: "Leave the PoS",
        trigger: "body",
        run: () => window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: false })),
    };
}

export function clearLogs() {
    return {
        content: "Clear the logs",
        trigger: "body",
        run: () => posmodel.configNetwork.logger.clear(),
    };
}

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
        trigger: "body",
        run: async () => {
            const { id, attempt } = getPeer(peer);
            await posmodel.configNetwork.restart(id);
            if (getPeer(peer).attempt === attempt) {
                throw new Error(`The restart of the connection to ${peer} didn't start`);
            }
        },
    };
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
        trigger: "body",
        run: () => {
            const { pc } = getPeer(peer);
            if (pc.signalingState !== "stable") {
                throw new Error(`The connection to ${peer} is being negotiated`);
            }
            iceCredentials.set(peer, getIceUfrags(pc));
        },
    };
}

// ----- Waits ----- //

/**
 * Resolves once `condition` (sync or async) returns true, rejects before the
 * step times out.
 */
async function waitFor(condition, description) {
    const end = Date.now() + STEP_TIMEOUT - WAIT_MARGIN;
    while (!(await condition())) {
        if (Date.now() > end) {
            throw new Error(`Timeout: ${description}`);
        }
        await new Promise((resolve) => setTimeout(resolve, POLL_INTERVAL));
    }
}

/**
 * Step waiting for `condition`, failing with `content` before the step times out.
 */
function waitStep(content, condition) {
    return {
        content,
        trigger: "body",
        run: () => waitFor(condition, content),
    };
}

/**
 * Waits for the connection to `peer` to be restarted: connected, with new ICE
 * credentials on both sides. Not the path in use: the browser may keep the old one.
 */
export function waitIceRestarted(peer) {
    return {
        content: `Wait for the connection to ${peer} to be restarted with new ICE credentials`,
        trigger: "body",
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

/**
 * Waits for each of `peers` to be connected with the data channel open on both
 * sides, then checks that each connection opened once.
 */
export function waitPeersConnected(peers) {
    return [
        ...peers.flatMap((peer) => [
            waitStep(`Wait for ${peer} to be connected`, () => isConnected(peer)),
            // "Hello" received: the channel is open on both sides.
            waitLog(`Wait for the data channel with ${peer} to be open`, peer, isHello),
        ]),
        {
            content: `Check that exactly one "${HELLO}" was received from each peer`,
            trigger: "body",
            run: () => {
                const senders = getLogs("message")
                    .filter((log) => isHello(log.text))
                    .map((log) => deviceName(log.peer));
                assertSameItems(senders, peers, `"${HELLO}" senders`);
            },
        },
    ];
}

/**
 * Waits for each of `peers` to be heard from without an open channel, so that
 * the broadcasts of this device go to it through the server.
 */
export function waitPeersUnreachable(peers) {
    return peers.map((peer) =>
        waitStep(`Wait for ${peer} to be reached through the server`, () =>
            [...posmodel.configNetwork.unreachable].some((id) => deviceName(id) === peer)
        )
    );
}

function isHello(text) {
    return text.startsWith(`received "${HELLO}"`);
}

/**
 * Waits for the signaling messages being sent: they are only logged once sent.
 */
function waitSignalingSent() {
    return {
        content: "Wait for the signaling messages being sent",
        trigger: "body",
        run: () => Promise.allSettled(posmodel.configNetwork.pendingSignals ?? []),
    };
}

export function waitMessageFrom(peers, text) {
    return peers.map((peer) =>
        waitLog(`Wait for the "${text}" of ${peer}`, peer, `received "${text}"`)
    );
}

/**
 * Waits for `peer` to be removed because it closed the data channel, while
 * `remaining` stay connected.
 */
export function waitPeerLeft(peer, remaining) {
    return [
        waitStep(`Wait for ${peer} to be removed from the peers`, () => !hasPeer(peer)),
        ...remaining.map((other) =>
            waitStep(`Check that ${other} is still connected`, () => isConnected(other))
        ),
        waitLog(`Check that ${peer} was removed because it said it leaves`, peer, "closed: left"),
    ];
}

// ----- Order notifications ----- //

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
            trigger: "body",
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

export function closeOrderNotification(orderId) {
    return {
        content: `Close the notification of the order ${orderId}`,
        trigger: `.o_notification:contains("${orderNotificationText(
            orderId
        )}") .o_notification_close`,
        run: "click",
    };
}

export function waitOrderNotificationClosed(orderId) {
    return {
        content: `Wait for the notification of the order ${orderId} to be closed`,
        trigger: `body:not(:has(.o_notification:contains("${orderNotificationText(orderId)}")))`,
    };
}

// ----- Checks ----- //

export function checkPeers(peers) {
    return {
        content: `Check that the peers are exactly: ${peers.join(", ") || "none"}`,
        trigger: "body",
        run: () => {
            const ids = [...posmodel.configNetwork.peerStates().keys()].map(deviceName);
            assertSameItems(ids, peers, "Peers");
        },
    };
}

/**
 * Checks that the connection to `peer` was restarted and kept since the logs
 * were cleared: peer logs are `peerLogs`, no new "Hello", no error.
 */
export function checkConnectionRestarted(peer, peerLogs) {
    return [
        waitStep(`Check that ${peer} is still connected`, () => isConnected(peer)),
        checkPeers([peer]),
        {
            content: `Check that the connection to ${peer} was restarted, and kept`,
            trigger: "body",
            run: () => {
                const texts = getLogs("peer").map((log) => log.text);
                assertSameItems(texts, peerLogs, "Peer logs");
                const hellos = getLogs("message").filter((log) => isHello(log.text));
                const errors = getLogs("error");
                if (hellos.length || errors.length) {
                    const unexpected = [...hellos, ...errors].map((log) => log.text);
                    throw new Error(`Unexpected logs: ${JSON.stringify(unexpected)}`);
                }
            },
        },
    ];
}

// Candidate logs, ignored: their number changes from run to run
const CANDIDATES_LOG = /^((sent|received) \d+ candidate\(s\)$|ignored candidates: old attempt )/;

/**
 * Checks the signaling logs of this device (`<peer>: <text>`) in any order, apart
 * from the candidates, once the messages being sent are logged.
 */
export function checkSignaling(expected) {
    return [
        waitSignalingSent(),
        {
            content: "Check the signaling messages",
            trigger: "body",
            run: () => {
                const texts = getLogs("signal")
                    .filter((log) => !CANDIDATES_LOG.test(log.text))
                    .map((log) => (log.peer ? `${deviceName(log.peer)}: ${log.text}` : log.text));
                assertSameItems(texts, expected, "Signaling messages");
            },
        },
    ];
}

/**
 * Waits for candidates sent to and received from each of `peers`.
 */
export function waitCandidates(peers) {
    const isCandidates = (direction) => (text) =>
        text.startsWith(`${direction} `) && text.endsWith(" candidate(s)");
    return peers.flatMap((peer) => [
        waitLog(`Wait for candidates sent to ${peer}`, peer, isCandidates("sent")),
        waitLog(`Wait for candidates received from ${peer}`, peer, isCandidates("received")),
    ]);
}

function assertSameItems(actual, expected, what) {
    const sortedActual = JSON.stringify([...actual].sort());
    const sortedExpected = JSON.stringify([...expected].sort());
    if (sortedActual !== sortedExpected) {
        throw new Error(`${what}: expected ${sortedExpected}, got ${sortedActual}`);
    }
}
