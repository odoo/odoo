import { describe, expect, test } from "@odoo/hoot";
import { runAllTimers, waitUntil } from "@odoo/hoot-dom";
import { advanceTime } from "@odoo/hoot-mock";
import { makeServerError } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { definePosModels } from "../data/generate_model_definitions";
import {
    ATTEMPT_TIMEOUT,
    MARGIN,
    MAX_HANDLED_IDS,
    MAX_RETRY_DELAY,
    RETRY_DELAYS,
    T0,
    T1,
    T2,
    T3,
    connectTo,
    countErrors,
    countLogs,
    dropWebsocket,
    hasLog,
    hearFrom,
    holdServer,
    listenToFoo,
    loggedErrors,
    offerMessage,
    receiveRelay,
    receiveSignal,
    recordRetryDelays,
    relayed,
    retryUntilGivenUp,
    setupWebrtc,
    startDevice,
} from "./webrtc_test_utils";

// Device under test: T1. The messages go over WebRTC to the open channels, and through the
// server to the other devices.

definePosModels();
describe.current.tags("desktop");

describe("receiving relayed messages", () => {
    test("passes a relayed message to the handler of its type, with the device it comes from, unless this device sent it or is excluded", async () => {
        // The excluded devices got it over WebRTC: every one of them is checked, not only the first.
        setupWebrtc();
        const received = listenToFoo();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // The server relays to every device of the config, the sender included.
        await receiveRelay(webrtc, { sender: T1, message: { type: "foo", value: 0 } });
        await receiveRelay(webrtc, {
            sender: T2,
            message: { type: "foo", value: 1 },
            exclude: [T3, T1],
        });
        await receiveRelay(webrtc, {
            sender: T2,
            message: { type: "foo", value: 2 },
            exclude: [T3, "device4"],
        });
        expect(received).toEqual([[{ type: "foo", value: 2 }, T2]]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("handles a message once, whatever the route and the number of its copies", async () => {
        // A copy over WebRTC, one relayed, one relayed again (its request seemed lost).
        setupWebrtc();
        const received = listenToFoo();
        const { configNetwork: webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const message = { type: "foo", value: 1, messageId: "m1" };
        pc.channel.receive(message);
        await receiveRelay(webrtc, { sender: T2, message });
        await receiveRelay(webrtc, { sender: T2, message });
        // Without its id.
        expect(received).toEqual([[{ type: "foo", value: 1 }, T2]]);
        expect(countLogs(webrtc, `ignored copy of "foo"`)).toBe(2);
    });

    test("handles again a message whose id was forgotten", async () => {
        // Only the ids of the last messages are kept.
        setupWebrtc();
        const received = listenToFoo();
        const { configNetwork: webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.channel.receive({ type: "foo", messageId: "first" });
        for (let index = 1; index < MAX_HANDLED_IDS; index++) {
            pc.channel.receive({ type: "bar", messageId: `other${index}` });
        }
        pc.channel.receive({ type: "foo", messageId: "first" });
        expect(received).toHaveLength(1);
        pc.channel.receive({ type: "bar", messageId: "last" });
        pc.channel.receive({ type: "foo", messageId: "first" });
        expect(received).toHaveLength(2);
    });

    test("ignores a relayed bye, and keeps the connection", async () => {
        // A bye is about the WebRTC connection: only valid on its channel.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        await receiveRelay(webrtc, { sender: T2, message: { type: "bye" } });
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(hasLog(webrtc, "ignored relayed bye")).toBe(true);
    });

    test("still ignores the relayed copies meant for its previous id", async () => {
        // Its page restored from the back/forward cache, it takes a new id while copies sent to
        // (or from) the previous one are still on their way.
        setupWebrtc({ id: null });
        const received = listenToFoo();
        const { configNetwork: webrtc } = await startDevice();
        const previousId = webrtc.id;
        webrtc.stop("pagehide");
        webrtc.resume();
        await expect.waitForSteps(["announce to all", "announce to all"]);
        expect(webrtc.id).not.toBe(previousId);
        // Received over WebRTC before leaving.
        await receiveRelay(webrtc, { sender: T2, message: { type: "foo" }, exclude: [previousId] });
        // Sent by itself before leaving.
        await receiveRelay(webrtc, { sender: previousId, message: { type: "foo" } });
        expect(received).toEqual([]);
    });
});

describe("sending messages through the server", () => {
    const HI = { type: "log", text: "Hi" };
    const AGAIN = { type: "log", text: "Again" };
    const PENDING_HI = '"Hi" pending: server unreachable';

    test("relays a message to every device but the ones reached over WebRTC", async () => {
        // T3 never answers (e.g. no WebRTC): still relayed to once T1 gave up connecting to it.
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await receiveSignal(webrtc, { type: "announce", from: T3 });
        await expect.waitForSteps(["announce to all", `offer to ${T3}`]);
        await retryUntilGivenUp(`offer to ${T3}`);
        await waitUntil(() => hasLog(webrtc, "gave up after 5 attempts"));
        const pc2 = await connectTo(webrtc, T2);
        await expect.waitForSteps([`offer to ${T2}`]);
        webrtc.broadcast(HI);
        expect(pc2.channel.messages.at(-1)).toEqual(HI);
        await waitUntil(() => hasLog(webrtc, 'relayed "Hi" (1 excluded)'));
        expect(relay.sent).toEqual([
            { config_id: odoo.pos_config_id, sender: T1, message: HI, exclude: [T2] },
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends a message with the same id on every route, a new one for each message, and doesn't relay a WebRTC-only one", async () => {
        // The receivers handle each message once (see "receiving relayed messages").
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        await hearFrom(webrtc);
        const webrtcOnly = { type: "log", text: "WebRTC only" };
        webrtc.broadcast(HI);
        webrtc.broadcast(webrtcOnly, { relay: false });
        webrtc.broadcast(AGAIN);
        // Relayed in order: once "Again" is, the WebRTC-only one would have been.
        await waitUntil(() => relay.sent.length === 2);
        expect(pc.channel.messages.slice(-3)).toEqual([HI, webrtcOnly, AGAIN]);
        expect(relayed(relay)).toEqual([
            [HI, [T2]],
            [AGAIN, [T2]],
        ]);
        const ids = pc.channel.sent.filter((message) => message.messageId);
        const [hiId, webrtcOnlyId, againId] = ids.map(({ messageId }) => messageId);
        expect([hiId, againId]).toEqual(relay.messageIds);
        expect(new Set([hiId, webrtcOnlyId, againId]).size).toBe(3);
    });

    test("relays a message to a device whose channel closed", async () => {
        // The channel broke: the device didn't get the message over WebRTC.
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.channel.closeFromOtherSide();
        webrtc.broadcast(HI);
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[HI, []]]);
    });

    test("relays a message to a device it failed to send it to over WebRTC, logs the error and keeps the connection", async () => {
        // E.g. the send buffer of the channel is full: excluding it would lose the message.
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const pc2 = await connectTo(webrtc, T2);
        const pc3 = await connectTo(webrtc, T3);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`, `offer to ${T3}`]);
        patch(pc2.channel, {
            send() {
                // An `Error`: Hoot aborts the run on an escaping `DOMException` (no stack).
                const error = new Error("Failure to send data");
                error.name = "OperationError";
                throw error;
            },
        });
        webrtc.broadcast(HI);
        expect(pc3.channel.messages.at(-1)).toEqual(HI);
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[HI, [T3]]]);
        expect(loggedErrors(webrtc)).toEqual(['Failed to send "Hi": Failure to send data']);
        // The next message may go through.
        expect(webrtc.peers.get(T2).pc).toBe(pc2);
        expect(pc2.closed).toBe(false);
    });

    test("without WebRTC, asks for the offers, ignores the ones it gets, and relays to the devices heard from", async () => {
        // E.g. an old or kiosk browser: it still reaches the other devices, and they reach it.
        const { relay } = setupWebrtc();
        patch(window, { RTCPeerConnection: undefined });
        const received = listenToFoo();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // Received first: the relayed copy of its own message would end `receiveRelay`.
        await receiveRelay(webrtc, { sender: T2, message: { type: "foo" } });
        expect(received).toEqual([[{ type: "foo" }, T2]]);
        // T2 (bigger id) announces itself: T1 can't send an offer, it asks T2 for one.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`announce to ${T2}`]);
        // T0 (smaller id) sends an offer: ignored.
        await receiveSignal(webrtc, offerMessage(webrtc, T0));
        webrtc.broadcast(HI);
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[HI, []]]);
        // No attempt to time out: no announce again, no error.
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0] + MARGIN);
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(0);
        expect(loggedErrors(webrtc)).toEqual([]);
        expect(countLogs(webrtc, "WebRTC not supported")).toBe(1);
    });

    test("logs a message the server refuses, and doesn't send it again", async () => {
        // Sending it again would be refused again.
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await hearFrom(webrtc);
        relay.error = makeServerError({ message: "Server error" });
        webrtc.broadcast(HI);
        await waitUntil(() => countErrors(webrtc, 'Failed to relay "Hi"') === 1);
        relay.error = null;
        await dropWebsocket();
        await expect.waitForSteps(["announce to all"]);
        webrtc.broadcast(AGAIN);
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[AGAIN, []]]);
        expect(countErrors(webrtc, 'Failed to relay "Hi"')).toBe(1);
        expect(hasLog(webrtc, PENDING_HI)).toBe(false);
    });

    test("relays a message once the server is back, to the devices not reached when sent", async () => {
        // A device connected meanwhile didn't get it: excluding it would lose the message.
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        await hearFrom(webrtc);
        relay.reachable = false;
        webrtc.broadcast(HI);
        await waitUntil(() => hasLog(webrtc, PENDING_HI));
        // Not an error: the PoS works offline.
        expect(loggedErrors(webrtc)).toEqual([]);
        await connectTo(webrtc, T3);
        await expect.waitForSteps([`offer to ${T3}`]);
        relay.reachable = true;
        await advanceTime(RETRY_DELAYS[0]);
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[HI, [T2]]]);
    });

    test("relays a pending message before the next one, without waiting for the bus", async () => {
        // The request failed while the websocket stayed up: no reconnection to send it again.
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await hearFrom(webrtc);
        relay.reachable = false;
        webrtc.broadcast(HI);
        await waitUntil(() => hasLog(webrtc, PENDING_HI));
        relay.reachable = true;
        webrtc.broadcast(AGAIN);
        await waitUntil(() => hasLog(webrtc, 'relayed "Again" (0 excluded)'));
        expect(relayed(relay)).toEqual([
            [HI, []],
            [AGAIN, []],
        ]);
    });

    test("relays the pending messages one at a time, in the order they were sent", async () => {
        // In parallel, the server could relay them in another order.
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await hearFrom(webrtc);
        relay.reachable = false;
        webrtc.broadcast(HI);
        webrtc.broadcast(AGAIN);
        await waitUntil(() => hasLog(webrtc, '"Again" pending: server unreachable'));
        relay.reachable = true;
        const release = holdServer(relay);
        await dropWebsocket();
        await expect.waitForSteps(["announce to all"]);
        await waitUntil(() => relay.waiting);
        await runAllTimers();
        expect(relay.waiting).toBe(1);
        release();
        await waitUntil(() => relay.sent.length === 2);
        expect(relayed(relay)).toEqual([
            [HI, []],
            [AGAIN, []],
        ]);
    });

    test("relays only the last pending message of a type broadcast with replacePending, and the one being sent", async () => {
        // A customer display only needs the last payload. The one in flight is already on its
        // way: the next ones must not be lost with it.
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await hearFrom(webrtc);
        const other = { type: "foo" };
        const last = { type: "log", text: "Last" };
        const release = holdServer(relay);
        webrtc.broadcast(HI, { replacePending: true });
        await waitUntil(() => relay.waiting);
        webrtc.broadcast(other);
        webrtc.broadcast(AGAIN, { replacePending: true });
        webrtc.broadcast(last, { replacePending: true });
        release();
        await waitUntil(() => relay.sent.length === 3);
        await runAllTimers();
        expect(relayed(relay)).toEqual([
            [HI, []],
            [other, []],
            [last, []],
        ]);
    });

    test("retries a pending message after 1, 2, 4 and 8 s, then every 8 s, and after 1 s again once relayed", async () => {
        // The request failed while the websocket stayed up (e.g. a 502 while the server
        // restarts): neither the bus nor a next message would send it.
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await hearFrom(webrtc);
        const delays = recordRetryDelays(webrtc);
        relay.reachable = false;
        webrtc.broadcast(HI);
        const expected = [...RETRY_DELAYS, MAX_RETRY_DELAY, MAX_RETRY_DELAY];
        while (delays.length < expected.length) {
            const count = delays.length;
            await runAllTimers();
            await waitUntil(() => delays.length > count);
        }
        // The flush of the bus connecting may plan one more, in the same sequence.
        expect(delays.slice(0, expected.length)).toEqual(expected);
        relay.reachable = true;
        await runAllTimers();
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[HI, []]]);
        expect(countLogs(webrtc, PENDING_HI)).toBe(1);
        // The next pending message starts the sequence over.
        const count = delays.length;
        relay.reachable = false;
        webrtc.broadcast(AGAIN);
        await waitUntil(() => delays.length > count);
        expect(delays[count]).toBe(RETRY_DELAYS[0]);
    });

    test("sends a message again at once when its request fails after the bus came back", async () => {
        // The bus came back while the request was on its way: the server is likely back too.
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await hearFrom(webrtc);
        const delays = recordRetryDelays(webrtc);
        relay.reachable = false;
        const release = holdServer(relay);
        webrtc.broadcast(HI);
        await waitUntil(() => relay.waiting);
        relay.reachable = true;
        await dropWebsocket();
        await expect.waitForSteps(["announce to all"]);
        release();
        await waitUntil(() => relay.sent.length);
        expect(relay.lost).toBe(1);
        expect(relayed(relay)).toEqual([[HI, []]]);
        // Not after a retry delay.
        expect(delays).toEqual([]);
    });
});
