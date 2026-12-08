import { describe, expect, test } from "@odoo/hoot";
import { runAllTimers, waitUntil } from "@odoo/hoot-dom";
import { advanceTime } from "@odoo/hoot-mock";
import { makeServerError } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { WebRtcConfigNetwork } from "@point_of_sale/app/webrtc/networks/config/webrtc_config_network";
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
    dropWebsocketBriefly,
    hasLog,
    hearFrom,
    holdServer,
    loggedErrors,
    offerMessage,
    receiveRelay,
    receiveSignal,
    setupWebrtc,
    startDevice,
} from "./webrtc_test_utils";

// Device under test: T1. The messages go over WebRTC to the open channels, and through the
// server to the other devices.

definePosModels();
describe.current.tags("desktop");

describe("receiving relayed messages", () => {
    /**
     * @returns {Object[][]} [message, from] of each message the "foo" handler got
     */
    function listen(webrtc) {
        const received = [];
        webrtc.addMessageHandler("foo", (message, from) => received.push([message, from]));
        return received;
    }

    test("ignores its own relayed messages", async () => {
        // The server relays to every device of the config, the sender included.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const received = listen(webrtc);
        await receiveRelay(webrtc, { from: T1, message: { type: "foo" } });
        expect(received).toEqual([]);
    });

    test("passes a relayed message to the handler of its type, with the device it comes from, unless this device is excluded", async () => {
        // The excluded devices got it over WebRTC: every one of them is checked, not only the first.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const received = listen(webrtc);
        await receiveRelay(webrtc, {
            from: T2,
            message: { type: "foo", value: 1 },
            exclude: [T3, T1],
        });
        await receiveRelay(webrtc, {
            from: T2,
            message: { type: "foo", value: 2 },
            exclude: [T3, "device4"],
        });
        expect(received).toEqual([[{ type: "foo", value: 2 }, T2]]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("handles a message once, whatever the route and the number of its copies", async () => {
        // A copy over WebRTC, one relayed, one relayed again (its request seemed lost).
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const received = listen(webrtc);
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const message = { type: "foo", value: 1, messageId: "m1" };
        pc.channel.receive(message);
        await receiveRelay(webrtc, { from: T2, message });
        await receiveRelay(webrtc, { from: T2, message });
        // Without its id.
        expect(received).toEqual([[{ type: "foo", value: 1 }, T2]]);
        expect(countLogs(webrtc, `ignored copy of a message of type "foo" from ${T2}`)).toBe(2);
    });

    test("handles again a message whose id was forgotten", async () => {
        // Only the ids of the last messages are kept.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const received = listen(webrtc);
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
        await receiveRelay(webrtc, { from: T2, message: { type: "bye" } });
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(hasLog(webrtc, `ignored relayed bye from ${T2}`)).toBe(true);
    });

    test("still ignores the relayed copies meant for its previous id", async () => {
        // Its page restored from the back/forward cache, it takes a new id while copies sent to
        // (or from) the previous one are still on their way.
        setupWebrtc({ id: null });
        const { configNetwork: webrtc } = await startDevice();
        const received = listen(webrtc);
        const previousId = webrtc.id;
        webrtc.stop("pagehide");
        webrtc.resume();
        await expect.waitForSteps(["announce to all", "announce to all"]);
        expect(webrtc.id).not.toBe(previousId);
        // Received over WebRTC before leaving.
        await receiveRelay(webrtc, { from: T2, message: { type: "foo" }, exclude: [previousId] });
        // Sent by itself before leaving.
        await receiveRelay(webrtc, { from: previousId, message: { type: "foo" } });
        expect(received).toEqual([]);
    });
});

describe("sending messages through the server", () => {
    const HI = { type: "text", text: "Hi" };
    const AGAIN = { type: "text", text: "Again" };
    const PENDING_HI = 'relay of "Hi" pending: server unreachable';

    function relayed(relay) {
        return relay.sent.map(({ message, exclude }) => [message, exclude]);
    }

    /**
     * @returns {number[]} delays (ms) of the retries planned by the relay of
     *  the device, in order
     */
    function recordRetryDelays(webrtc) {
        const delays = [];
        const { timer } = webrtc.relay.retry;
        const set = timer.set.bind(timer);
        patch(timer, {
            set: (delay, callback) => {
                delays.push(delay);
                set(delay, callback);
            },
        });
        return delays;
    }

    test("relays a message to every device but the ones reached over WebRTC", async () => {
        // T3 never answers (e.g. no WebRTC): still relayed to once T1 gave up connecting to it.
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await receiveSignal(webrtc, { type: "announce", from: T3 });
        await expect.waitForSteps(["announce to all", `offer to ${T3}`]);
        for (const delay of RETRY_DELAYS) {
            await advanceTime(ATTEMPT_TIMEOUT + delay);
            await expect.waitForSteps([`offer to ${T3}`]);
        }
        await advanceTime(ATTEMPT_TIMEOUT);
        await waitUntil(() => hasLog(webrtc, "gave up after 5 attempts"));
        const pc2 = await connectTo(webrtc, T2);
        await expect.waitForSteps([`offer to ${T2}`]);
        webrtc.broadcast(HI);
        expect(pc2.channel.messages.at(-1)).toEqual(HI);
        await waitUntil(() => hasLog(webrtc, 'relayed "Hi", except to 1 devices'));
        expect(relay.sent).toEqual([
            { config_id: odoo.pos_config_id, sender: T1, message: HI, exclude: [T2] },
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends a message with the same id on every route, a new one for each message", async () => {
        // The receivers handle each message once (see "receiving relayed messages").
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        await hearFrom(webrtc);
        webrtc.broadcast(HI);
        webrtc.broadcast(AGAIN);
        await waitUntil(() => relay.sent.length === 2);
        const ids = pc.channel.sent.filter((message) => message.messageId);
        expect(ids.map(({ messageId }) => messageId)).toEqual(relay.messageIds);
        expect(new Set(relay.messageIds).size).toBe(2);
        expect(relay.messageIds.every((id) => typeof id === "string")).toBe(true);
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

    test("relays a message to a device it failed to send it to over WebRTC", async () => {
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
    });

    test("doesn't relay a message sent over WebRTC only", async () => {
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        await hearFrom(webrtc);
        webrtc.broadcast(HI, { relay: false });
        expect(pc.channel.messages.at(-1)).toEqual(HI);
        // Relayed in order: once "Again" is, "Hi" would have been.
        webrtc.broadcast(AGAIN);
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[AGAIN, [T2]]]);
    });

    test("announces itself without WebRTC, asks for the offers instead of answering them, and relays to the devices heard from", async () => {
        // E.g. an old or kiosk browser: it still reaches the other devices, and they reach it.
        const { relay } = setupWebrtc();
        patch(window, { RTCPeerConnection: undefined });
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // Received first: the relayed copy of its own message would end `receiveRelay`.
        const received = [];
        webrtc.addMessageHandler("foo", (message, from) => received.push([message, from]));
        await receiveRelay(webrtc, { from: T2, message: { type: "foo" } });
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
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0]);
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(0);
        expect(loggedErrors(webrtc)).toEqual([]);
        expect(countLogs(webrtc, "WebRTC not supported by this browser")).toBe(1);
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
        await dropWebsocketBriefly();
        await expect.waitForSteps(["announce to all"]);
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[HI, [T2]]]);
    });

    test("keeps a message pending while the server is still unreachable", async () => {
        // The websocket may come back before the HTTP requests go through.
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await hearFrom(webrtc);
        relay.reachable = false;
        webrtc.broadcast(HI);
        await waitUntil(() => hasLog(webrtc, PENDING_HI));
        await dropWebsocket();
        await expect.waitForSteps(["announce to all"]);
        await waitUntil(() => relay.lost >= 2);
        // Logged once.
        expect(countLogs(webrtc, PENDING_HI)).toBe(1);
        relay.reachable = true;
        await dropWebsocket();
        await expect.waitForSteps(["announce to all"]);
        await waitUntil(() => relay.sent.length);
        await runAllTimers();
        // Sent once.
        expect(relayed(relay)).toEqual([[HI, []]]);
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
        await waitUntil(() => hasLog(webrtc, 'relayed "Again", except to 0 devices'));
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
        await waitUntil(() => hasLog(webrtc, 'relay of "Again" pending: server unreachable'));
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
        const last = { type: "text", text: "Last" };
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

    test("retries a pending message after 1, 2, 4 and 8 s, then every 8 s", async () => {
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
    });

    test("retries again after 1 s once a message is relayed", async () => {
        const { relay } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await hearFrom(webrtc);
        // The bus connects on the first timers: its flush would shift the retries.
        await runAllTimers();
        relay.reachable = false;
        webrtc.broadcast(HI);
        await waitUntil(() => relay.lost === 1);
        await advanceTime(RETRY_DELAYS[0]);
        await waitUntil(() => relay.lost === 2);
        relay.reachable = true;
        await advanceTime(RETRY_DELAYS[1]);
        await waitUntil(() => relay.sent.length);
        relay.reachable = false;
        webrtc.broadcast(AGAIN);
        await waitUntil(() => relay.lost === 3);
        await advanceTime(RETRY_DELAYS[0] - MARGIN);
        expect(relay.lost).toBe(3);
        await advanceTime(MARGIN);
        await waitUntil(() => relay.lost === 4);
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

    test("relays a message sent before it started, once a device is heard from", async () => {
        // E.g. a notification closed while the PoS still loads its data: the other devices
        // reply to its announce later.
        const { relay } = setupWebrtc();
        patch(WebRtcConfigNetwork.prototype, {
            start(params) {
                this.broadcast(HI);
                return super.start(params);
            },
        });
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        expect(relay.sent).toEqual([]);
        await hearFrom(webrtc);
        await waitUntil(() => relay.sent.length);
        expect(relay.sent).toEqual([
            { config_id: odoo.pos_config_id, sender: T1, message: HI, exclude: [] },
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });
});
