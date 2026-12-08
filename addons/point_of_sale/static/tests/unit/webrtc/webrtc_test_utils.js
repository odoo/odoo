import { after, expect } from "@odoo/hoot";
import { advanceTime } from "@odoo/hoot-mock";
import { manuallyDispatchProgrammaticEvent, runAllTimers, waitUntil } from "@odoo/hoot-dom";
import { MockServer, makeServerError, onRpc } from "@web/../tests/web_test_helpers";
import { omit } from "@web/core/utils/objects";
import { patch } from "@web/core/utils/patch";
import { waitForChannels } from "@bus/../tests/bus_test_helpers";
import { WEBSOCKET_CLOSE_CODES } from "@bus/workers/websocket_worker";
import { WebRtcConfigNetwork } from "@point_of_sale/app/webrtc/networks/config/webrtc_config_network";
import { WebRtcCustomerDisplayTerminalNetwork } from "@point_of_sale/app/webrtc/networks/customer_display/webrtc_customer_display_network";
import {
    customerDisplayChannel,
    customerDisplaySignalType,
} from "@point_of_sale/app/webrtc/networks/customer_display/webrtc_customer_display_utils";
import {
    webrtcChannel,
    webrtcRelayType,
    webrtcSignalType,
} from "@point_of_sale/app/webrtc/networks/config/webrtc_config_utils";
import { WebRtcLogger } from "@point_of_sale/app/webrtc/logs/webrtc_logger";
import { setupPosEnv } from "../utils";
import { FakeRTCPeerConnection, fakeSdp, sentCandidate } from "./webrtc_fakes";

// Real plugin and bus, fake RTCPeerConnection; the other devices are simulated on the bus.

// Device ids
export const T0 = "device0"; // smaller than the others
export const T1 = "device1";
export const T2 = "device2";
export const T3 = "device3";

// Messages
export const HELLO = "Hello";

// Timeouts
export const ATTEMPT_TIMEOUT = 15000;
export const RETRY_DELAYS = [1000, 2000, 4000, 8000];
export const MAX_RETRY_DELAY = 8000;
export const RESTART_DELAY = 5000;

// Heartbeat
export const PING_INTERVAL = 10000;
export const HEARTBEAT_TIMEOUT = 30000;

// Margin before the end of a delay (the real time also flows)
export const MARGIN = 500;

// Ids of the last messages handled, as in the plugin
export const MAX_HANDLED_IDS = 500;

// Relay limits, as on the server
const MAX_ID_LENGTH = 64;
const MAX_EXCLUDED = 100;
const MAX_MESSAGE_SIZE = 1024 * 1024;

// ----- Setup ----- //

// Signaling messages sent by the device under test, in order
let sentMessages = [];

// Where the other devices' signals go: the config's network by default
let signalTarget = configSignalTarget;

/**
 * @returns {{ channel: string, type: string, role?: string }} bus channel and
 *  notification type of the config's signals
 */
function configSignalTarget() {
    const configId = odoo.pos_config_id;
    return { channel: webrtcChannel(configId), type: webrtcSignalType(configId) };
}

/**
 * Prepares the device under test before `setupPosEnv`, with the signaling and
 * relay routes on the bus, driven by `server` and `relay` (a step per signal).
 *
 * @param {Object} [params]
 * @param {string|null} [params.id] - id of the device under test (null: a real one)
 * @returns {{ server: {
 *  reachable: boolean,
 *  error: Error|null,
 *  held: Promise|null,
 *  waiting: number,
 * }, relay: {
 *  reachable: boolean,
 *  error: Error|null,
 *  held: Promise|null,
 *  waiting: number,
 *  sent: { config_id: number, sender: string, message: Object, exclude: string[] }[],
 *  messageIds: (string|undefined)[],
 *  lost: number,
 * } }}
 */
export function setupWebrtc({ id = T1 } = {}) {
    const server = { reachable: true, error: null, held: null, waiting: 0 };
    const relay = {
        reachable: true,
        error: null,
        held: null,
        waiting: 0,
        sent: [],
        messageIds: [],
        lost: 0,
    };
    sentMessages = [];
    signalTarget = configSignalTarget;
    // `id: null`: the device builds its ids as in real life.
    if (id) {
        patch(WebRtcConfigNetwork.prototype, {
            generateId: () => id,
        });
    }
    patch(WebRtcConfigNetwork.prototype, {
        onPeerOpen(peer) {
            super.onPeerOpen(...arguments);
            peer.send({ type: "text", text: HELLO });
        },
    });
    patch(WebRtcLogger.prototype, {
        logError(text, error, peer = null) {
            this.add("error", `${text}: ${error?.message || error}`, peer);
        },
    });
    patch(window, { RTCPeerConnection: FakeRTCPeerConnection });
    onRpc("/pos/webrtc/signal", async (request) => {
        if (server.held) {
            server.waiting++;
            await server.held;
            server.waiting--;
        }
        if (server.error) {
            throw server.error;
        }
        if (!server.reachable) {
            throw makeServerError({ message: "Server unreachable" });
        }
        const { params } = await request.json();
        const { message } = params;
        expect.step(`${message.type} to ${message.to || "all"}`);
        sentMessages.push(message);
        sendOnBus(message);
        return true;
    });
    onRpc("/pos/webrtc/relay", async (request) => {
        // Unreachable when sent, even if reachable again once released.
        const reachable = relay.reachable;
        if (relay.held) {
            relay.waiting++;
            await relay.held;
            relay.waiting--;
        }
        if (relay.error) {
            throw relay.error;
        }
        if (!reachable) {
            // Like a proxy without the server behind: `rpc` throws a ConnectionLostError.
            relay.lost++;
            return new Response("Bad Gateway", { status: 502 });
        }
        const { params } = await request.json();
        if (!isValidRelay(params)) {
            throw makeServerError({ type: "ValidationError", message: "Invalid relay" });
        }
        const { messageId, ...content } = params.message;
        relay.sent.push({ ...params, message: content });
        relay.messageIds.push(messageId);
        // Relayed to every device of the config, the sender included.
        const { config_id, sender, message, exclude } = params;
        MockServer.env["bus.bus"]._sendone(webrtcChannel(config_id), webrtcRelayType(config_id), {
            from: sender,
            message,
            exclude,
        });
        return true;
    });
    return { server, relay };
}

/**
 * Prepares a terminal (id `T1`) before `setupPosEnv`, its displays simulated
 * on the bus (role `customer_display` unless a message sets one).
 *
 * @returns {{ sent: { identifier: number, sender: string, message: Object, exclude: string[] }[] }}
 *  `relay`: the messages relayed through the server, without their id
 */
export function setupCustomerDisplayWebrtc() {
    const relay = { sent: [] };
    sentMessages = [];
    patch(WebRtcCustomerDisplayTerminalNetwork.prototype, {
        generateId: () => T1,
    });
    patch(window, { RTCPeerConnection: FakeRTCPeerConnection });
    onRpc("/pos/webrtc/customer_display/signal", async (request) => {
        const { params } = await request.json();
        sentMessages.push(params.message);
        return true;
    });
    onRpc("/pos/webrtc/customer_display/relay", async (request) => {
        const { params } = await request.json();
        relay.sent.push({ ...params, message: omit(params.message, "messageId") });
        return true;
    });
    return relay;
}

/** Starts the PoS, and waits for its terminal to listen to its displays. */
export async function startTerminal() {
    const store = await setupPosEnv();
    const { accessToken, identifier } = store.customerDisplay.network.signaling;
    const channel = customerDisplayChannel(accessToken);
    signalTarget = () => ({
        channel,
        type: customerDisplaySignalType(accessToken, identifier),
        role: "customer_display",
    });
    // Back to the config's network for the next tests, which may not call `setupWebrtc`.
    after(() => (signalTarget = configSignalTarget));
    await waitForChannels([channel]);
    return store;
}

/**
 * Whether the relay route accepts `params`, checked like the server (except the
 * session tag), so that a test can't pass with a request the server refuses.
 *
 * @param {Object} params
 * @returns {boolean}
 */
function isValidRelay({ sender, message, exclude }) {
    const isId = (value) =>
        typeof value === "string" && value.length > 0 && value.length <= MAX_ID_LENGTH;
    return (
        isId(sender) &&
        typeof message?.type === "string" &&
        message.type.length > 0 &&
        Array.isArray(exclude) &&
        exclude.length <= MAX_EXCLUDED &&
        exclude.every(isId) &&
        new TextEncoder().encode(JSON.stringify(message)).length <= MAX_MESSAGE_SIZE
    );
}

/** `setLocalDescription` waits for `releaseLocalDescription`. */
export function holdLocalDescription() {
    patch(FakeRTCPeerConnection, { holdLocalDescription: true });
}

/** `createAnswer` waits for `releaseCreateAnswer`. */
export function holdCreateAnswer() {
    patch(FakeRTCPeerConnection, { holdCreateAnswer: true });
}

/** The operations pending when a peer connection closes never settle. */
export function hangWhenClosed() {
    patch(FakeRTCPeerConnection, { pendingWhenClosed: "hang" });
}

/**
 * Holds the signaling (or relay) requests until the returned function is
 * called.
 *
 * @param {{ held: Promise|null }} server - `server` (or `relay`) from `setupWebrtc`
 * @returns {() => void} lets the requests go on
 */
export function holdServer(server) {
    const { promise, resolve } = Promise.withResolvers();
    server.held = promise;
    return () => {
        server.held = null;
        resolve();
    };
}

/**
 * @param {string} type
 * @returns {Object[]} signaling messages of that type sent by the device under
 *  test, in order
 */
export function allSent(type) {
    return sentMessages.filter((message) => message.type === type);
}

/**
 * @param {string} type
 * @returns {Object|undefined} last signaling message of that type sent by the
 *  device under test
 */
export function lastSent(type) {
    return sentMessages.findLast((message) => message.type === type);
}

/** Starts the PoS, and waits for the device to listen to the bus. */
export async function startDevice() {
    const store = await setupPosEnv();
    // Listened to even without WebRTC, for the relayed messages.
    await waitForChannels([webrtcChannel(odoo.pos_config_id)]);
    return store;
}

/** Sends a signaling message on the bus, without waiting for its receipt. */
export function sendOnBus(message) {
    sendManyOnBus([message]);
}

/**
 * Sends signaling messages on the bus in one batch, like the server replaying
 * the ones missed while the websocket was down.
 *
 * @param {Object[]} messages
 */
function sendManyOnBus(messages) {
    // Channel access is tested on the real server.
    const { channel, type, role } = signalTarget();
    MockServer.env["bus.bus"]._sendmany(
        messages.map((message) => [channel, type, role ? { role, ...message } : message])
    );
}

/**
 * Sends a message relayed by the server from another device, and waits for the
 * device under test to receive it (handled or ignored).
 *
 * @param {Object} webrtc
 * @param {Object} params
 * @param {string} params.from - the sending device
 * @param {Object} params.message
 * @param {string[]} [params.exclude] - the devices it reached over WebRTC
 */
export async function receiveRelay(webrtc, { from, message, exclude = [] }) {
    const configId = odoo.pos_config_id;
    const type = webrtcRelayType(configId);
    const { promise, resolve } = Promise.withResolvers();
    // Subscribed after the plugin: called once the plugin got it.
    const onRelay = () => resolve();
    webrtc.bus.subscribe(type, onRelay);
    MockServer.env["bus.bus"]._sendone(webrtcChannel(configId), type, { from, message, exclude });
    await promise;
    webrtc.bus.unsubscribe(type, onRelay);
}

// ----- Other devices ----- //

/**
 * Sends a signaling message from another device, and waits for the device
 * under test to receive it.
 */
export async function receiveSignal(webrtc, message) {
    await receiveSignals(webrtc, [message]);
}

/**
 * Sends signaling messages from other devices in one batch, and waits for
 * their receipt.
 *
 * @param {Object} webrtc
 * @param {Object[]} messages
 */
export async function receiveSignals(webrtc, messages) {
    const texts = messages.map((message) => {
        const from = webrtc.logger.shortId(message.from);
        const description = webrtc.logger.describeSignal(message);
        return `received ${description} from ${from}${message.to ? "" : " to all"}`;
    });
    const expected = new Map();
    for (const text of texts) {
        expected.set(text, (expected.get(text) ?? countLogs(webrtc, text)) + 1);
    }
    sendManyOnBus(messages);
    await waitUntil(() => [...expected].every(([text, count]) => countLogs(webrtc, text) >= count));
}

export function countLogs(webrtc, text) {
    return webrtc.logger.logs().filter((log) => log.text === text).length;
}

/**
 * The other device sends the candidates `indexes` (see `sentCandidate`).
 *
 * @param {Object} webrtc
 * @param {Object} params
 * @param {string} params.from - the other device
 * @param {number} params.attempt - number of the offer they are for
 * @param {number[]} params.indexes
 * @param {string} [params.ufrag] - of the other device's description they
 *  are for: "restart<attempt>" for a restart, see `restartOfferMessage`
 */
export async function receiveCandidates(webrtc, { from, attempt, indexes, ufrag }) {
    await receiveSignal(webrtc, {
        type: "candidates",
        from,
        to: webrtc.id,
        attempt,
        candidates: indexes.map((index) => sentCandidate(index, ufrag)),
    });
}

/** Whether the device under test logged exactly `text`. */
export function hasLog(webrtc, text) {
    return webrtc.logger.logs().some((log) => log.text === text);
}

/**
 * The other device answers `offer`, with the ufrag "ufrag" ("restart<attempt>"
 * for a restart) by default.
 */
export async function receiveAnswer(webrtc, offer, sdp = null) {
    sdp ??= fakeSdp("fake answer", offer.restart ? `restart${offer.attempt}` : "ufrag");
    await receiveSignal(webrtc, {
        type: "answer",
        from: offer.to,
        to: offer.from,
        attempt: offer.attempt,
        sdp: { type: "answer", sdp },
    });
}

export function loggedErrors(webrtc) {
    return webrtc.logger
        .logs()
        .filter((log) => log.type === "error")
        .map((log) => log.text);
}

/** Number of the errors logged starting with `text`. */
export function countErrors(webrtc, text) {
    return loggedErrors(webrtc).filter((error) => error.startsWith(text)).length;
}

/**
 * `from` (smaller id) asks for an offer, as a device without WebRTC does:
 * the device under test relays to it, nothing else.
 *
 * @param {Object} webrtc
 * @param {string} [from]
 */
export async function hearFrom(webrtc, from = T0) {
    await receiveSignal(webrtc, { type: "announce", from, to: webrtc.id });
}

/**
 * Connects to `peerId` (bigger id): announce, offer, answer, channel open.
 *
 * @returns {Promise<FakeRTCPeerConnection>}
 */
export async function connectTo(webrtc, peerId) {
    await receiveSignal(webrtc, { type: "announce", from: peerId });
    await waitUntil(() => webrtc.peers.get(peerId)?.pc.signalingState === "have-local-offer");
    return acceptOffer(webrtc, peerId);
}

/**
 * The other device answers the offer of the current connection, once sent,
 * and the connection and its data channel open.
 *
 * @returns {Promise<FakeRTCPeerConnection>}
 */
export async function acceptOffer(webrtc, peerId) {
    const { pc, attempt } = webrtc.peers.get(peerId);
    const offer = await waitUntil(() => {
        const offer = lastSent("offer");
        return offer?.to === peerId && offer.attempt === attempt && offer;
    });
    await receiveAnswer(webrtc, offer);
    await waitUntil(() => pc.signalingState === "stable");
    pc.setConnectionState("connected");
    pc.channel.open();
    return pc;
}

/**
 * The other device answers the ICE restart to `peerId`, and the connection
 * is connected again (same data channel).
 *
 * @param {Object} webrtc
 * @param {string} peerId
 * @param {Object} [params]
 * @param {string[]} [params.via] - states of the connection before
 *  "connected" (e.g. "connecting", in some browsers)
 * @returns {Promise<FakeRTCPeerConnection>}
 */
export async function acceptRestart(webrtc, peerId, { via = [] } = {}) {
    const { pc, attempt } = webrtc.peers.get(peerId);
    const offer = await waitUntil(() => {
        const offer = lastSent("offer");
        return offer?.to === peerId && offer.attempt === attempt && offer.restart && offer;
    });
    await receiveAnswer(webrtc, offer);
    await waitUntil(() => pc.signalingState === "stable");
    for (const state of via) {
        pc.setConnectionState(state);
    }
    pc.setConnectionState("connected");
    return pc;
}

/**
 * Connects from `peerId` (smaller id): offer, answer, channel open.
 *
 * @param {Object} webrtc
 * @param {string} peerId
 * @param {Object} [params]
 * @param {number} [params.attempt] - number of the offer of the other device
 * @param {string} [params.ufrag] - declared in the sdp of the offer
 * @returns {Promise<FakeRTCPeerConnection>}
 */
export async function connectFrom(webrtc, peerId, { attempt = 1, ufrag = "ufrag" } = {}) {
    await receiveSignal(webrtc, offerMessage(webrtc, peerId, attempt, { ufrag }));
    await waitUntil(() => {
        const answer = lastSent("answer");
        return answer?.to === peerId && answer.attempt === attempt;
    });
    const { pc } = webrtc.peers.get(peerId);
    pc.receiveChannel();
    return pc;
}

/**
 * The offer sent by `from` (smaller id) to the device under test.
 *
 * @param {Object} webrtc
 * @param {string} from
 * @param {number} [attempt] - number of the offer
 * @param {Object} [params]
 * @param {string} [params.ufrag] - declared in the sdp
 */
export function offerMessage(webrtc, from, attempt = 1, { ufrag = "ufrag" } = {}) {
    const sdp = fakeSdp("fake offer", ufrag);
    return { type: "offer", from, to: webrtc.id, attempt, sdp: { type: "offer", sdp } };
}

/**
 * `from` (smaller id) sends an ICE restart offer to the device under test.
 *
 * @param {Object} webrtc
 * @param {string} from
 * @param {number} attempt - number of the restart offer
 */
export async function receiveRestartOffer(webrtc, from, attempt) {
    await receiveSignal(webrtc, restartOfferMessage(webrtc, from, attempt));
}

/**
 * The ICE restart offer sent by `from` (smaller id) to the device under test.
 *
 * @param {Object} webrtc
 * @param {string} from
 * @param {number} attempt - number of the restart offer
 * @param {Object} [params]
 * @param {string} [params.ufrag] - declared in the sdp (default:
 *  "restart<attempt>"): the connection then refuses the candidates with
 *  another ufrag
 */
export function restartOfferMessage(webrtc, from, attempt, { ufrag = `restart${attempt}` } = {}) {
    const sdp = fakeSdp("fake restart offer", ufrag);
    return {
        type: "offer",
        from,
        to: webrtc.id,
        attempt,
        restart: true,
        sdp: { type: "offer", sdp },
    };
}

// ----- Bus ----- //

/**
 * The websocket is closed abnormally (server restarted, network cut), and the
 * bus reconnects: `BUS:RECONNECT`.
 */
export async function dropWebsocket() {
    MockServer.env["bus.bus"]._simulateDisconnection(WEBSOCKET_CLOSE_CODES.ABNORMAL_CLOSURE);
    await runAllTimers();
}

/**
 * Like `dropWebsocket`, but reconnects after 1 s without running the other
 * timers.
 */
export async function dropWebsocketBriefly() {
    patch(Math, { random: () => 0 });
    MockServer.env["bus.bus"]._simulateDisconnection(WEBSOCKET_CLOSE_CODES.ABNORMAL_CLOSURE);
    await advanceTime(1000);
}

/**
 * The page is hidden or shown (tab switched, background tab frozen).
 *
 * @param {"hidden"|"visible"} state
 */
export async function setPageVisibility(state) {
    patch(document, { visibilityState: state });
    await manuallyDispatchProgrammaticEvent(document, "visibilitychange");
}

/**
 * The device goes offline then online again (sleep, Wi-Fi): the bus stops,
 * then starts again: `BUS:CONNECT`.
 */
export async function goOfflineThenOnline() {
    patch(navigator, { onLine: false });
    await manuallyDispatchProgrammaticEvent(window, "offline");
    patch(navigator, { onLine: true });
    await manuallyDispatchProgrammaticEvent(window, "online");
    await runAllTimers();
}
