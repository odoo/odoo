import { describe, expect, test } from "@odoo/hoot";
import { runAllTimers, waitUntil } from "@odoo/hoot-dom";
import { advanceTime } from "@odoo/hoot-mock";
import { makeServerError } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { WebRtcPlugin } from "@point_of_sale/app/webrtc/webrtc_plugin";
import { definePosModels } from "../data/generate_model_definitions";
import {
    MARGIN,
    MAX_HANDLED_IDS,
    MAX_RETRY_DELAY,
    RETRY_DELAYS,
    T1,
    T2,
    T3,
    connectTo,
    countErrors,
    dropWebsocket,
    dropWebsocketBriefly,
    hasLog,
    holdServer,
    loggedErrors,
    receiveRelay,
    receiveSignal,
    setupWebrtc,
    startDevice,
} from "./webrtc_test_utils";

// Device under test: T1. The messages go over WebRTC to the open channels, and through the
// server to the other devices.

definePosModels();

describe("receiving relayed messages", () => {
    /**
     * @returns {Object[][]} [message, from] of each message the "foo" handler got
     */
    function listen(webrtc) {
        const received = [];
        webrtc.addMessageHandler("foo", (message, from) => received.push([message, from]));
        return received;
    }

    test("passes a relayed message to the handler of its type, with the device it comes from", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const received = listen(webrtc);
        await receiveRelay(webrtc, { from: T2, message: { type: "foo", value: 1 } });
        expect(received).toEqual([[{ type: "foo", value: 1 }, T2]]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("ignores its own relayed messages", async () => {
        // The server relays to every device of the config, the sender included.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const received = listen(webrtc);
        await receiveRelay(webrtc, { from: T1, message: { type: "foo" } });
        expect(received).toEqual([]);
    });

    test("ignores the relayed copy of a message received over WebRTC", async () => {
        // Each device handles a message once, whatever the route.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const received = listen(webrtc);
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.channel.receive({ type: "foo", value: 1 });
        await receiveRelay(webrtc, { from: T2, message: { type: "foo", value: 1 }, exclude: [T1] });
        expect(received).toEqual([[{ type: "foo", value: 1 }, T2]]);
    });

    test("handles a relayed message that only reached other devices over WebRTC", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const received = listen(webrtc);
        await receiveRelay(webrtc, { from: T2, message: { type: "foo" }, exclude: [T3] });
        expect(received).toEqual([[{ type: "foo" }, T2]]);
    });

    test("checks every excluded device, not only the first one", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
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
    });

    test("handles a message once, whatever the route and the number of its copies", async () => {
        // A copy over WebRTC, one relayed, one relayed again (its request seemed lost).
        setupWebrtc();
        const { webrtc } = await startDevice();
        const received = listen(webrtc);
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const message = { type: "foo", value: 1, messageId: "m1" };
        pc.channel.receive(message);
        await receiveRelay(webrtc, { from: T2, message });
        await receiveRelay(webrtc, { from: T2, message });
        // Without its id.
        expect(received).toEqual([[{ type: "foo", value: 1 }, T2]]);
        const copies = webrtc.logger
            .logs()
            .filter((log) => log.text === `ignored copy of a message of type "foo" from ${T2}`);
        expect(copies).toHaveLength(2);
    });

    test("handles again a message whose id was forgotten", async () => {
        // Only the ids of the last messages are kept.
        setupWebrtc();
        const { webrtc } = await startDevice();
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
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        await receiveRelay(webrtc, { from: T2, message: { type: "bye" } });
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(webrtc.logger.logs().map((log) => log.text)).toInclude(
            `ignored relayed bye from ${T2}`
        );
    });

    test("ignores a relayed message of an unknown type", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveRelay(webrtc, { from: T2, message: { type: "order" } });
        expect(webrtc.logger.logs().map((log) => log.text)).toInclude(
            `ignored message of type "order" from ${T2}`
        );
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("logs the error of a failing handler, and keeps receiving relayed messages", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const received = [];
        webrtc.addMessageHandler("foo", (message) => {
            received.push(message);
            throw new Error("Handler bug");
        });
        await receiveRelay(webrtc, { from: T2, message: { type: "foo", value: 1 } });
        await receiveRelay(webrtc, { from: T2, message: { type: "foo", value: 2 } });
        expect(received).toEqual([
            { type: "foo", value: 1 },
            { type: "foo", value: 2 },
        ]);
        expect(loggedErrors(webrtc)).toEqual(
            Array(2).fill('Failed to handle the message of type "foo": Handler bug')
        );
    });

    test("receives relayed messages without WebRTC", async () => {
        // E.g. an old or kiosk browser: the other devices still reach it.
        setupWebrtc();
        patch(window, { RTCPeerConnection: undefined });
        const { webrtc } = await startDevice();
        const received = listen(webrtc);
        await receiveRelay(webrtc, { from: T2, message: { type: "foo" } });
        expect(received).toEqual([[{ type: "foo" }, T2]]);
        expect(webrtc.peers.size).toBe(0);
    });

    test("still ignores the relayed copies meant for its previous id", async () => {
        // Its page restored from the back/forward cache, it takes a new id while copies sent to
        // (or from) the previous one are still on their way.
        setupWebrtc({ id: null });
        const { webrtc } = await startDevice();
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

    /**
     * @returns {Object[]} [message, exclude] of each message the server relayed
     */
    function relayed(relay) {
        return relay.sent.map(({ message, exclude }) => [message, exclude]);
    }

    /**
     * @returns {number} number of times the device logged exactly `text`
     */
    function countLogs(webrtc, text) {
        return webrtc.logger.logs().filter((log) => log.text === text).length;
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
        const { relay } = setupWebrtc();
        const { webrtc } = await startDevice();
        const pc2 = await connectTo(webrtc, T2);
        // T3 announces itself: its channel isn't open yet.
        await receiveSignal(webrtc, { type: "announce", from: T3 });
        await expect.waitForSteps(["announce to all", `offer to ${T2}`, `offer to ${T3}`]);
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
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        webrtc.broadcast(HI);
        webrtc.broadcast(AGAIN);
        await waitUntil(() => relay.sent.length === 2);
        const ids = pc.channel.sent.filter((message) => message.messageId);
        expect(ids.map(({ messageId }) => messageId)).toEqual(relay.messageIds);
        expect(new Set(relay.messageIds).size).toBe(2);
        expect(relay.messageIds.every((id) => typeof id === "string")).toBe(true);
    });

    test("relays a message to every device when none is connected", async () => {
        const { relay } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        webrtc.broadcast(HI);
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[HI, []]]);
    });

    test("relays a message to a device whose channel closed", async () => {
        // The channel broke: the device didn't get the message over WebRTC.
        const { relay } = setupWebrtc();
        const { webrtc } = await startDevice();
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
        const { webrtc } = await startDevice();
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
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        webrtc.broadcast(HI, { relay: false });
        expect(pc.channel.messages.at(-1)).toEqual(HI);
        // Relayed in order: once "Again" is, "Hi" would have been.
        webrtc.broadcast(AGAIN);
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[AGAIN, [T2]]]);
    });

    test("relays messages without WebRTC", async () => {
        // E.g. an old or kiosk browser: it still reaches the other devices.
        const { relay } = setupWebrtc();
        patch(window, { RTCPeerConnection: undefined });
        const { webrtc } = await startDevice();
        webrtc.broadcast(HI);
        await waitUntil(() => relay.sent.length);
        expect(relay.sent).toEqual([
            { config_id: odoo.pos_config_id, sender: T1, message: HI, exclude: [] },
        ]);
    });

    test("logs a message the server refuses, and doesn't send it again", async () => {
        // Sending it again would be refused again.
        const { relay } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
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
        const { webrtc } = await startDevice();
        await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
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

    test("relays a pending message once the server is back, without WebRTC", async () => {
        const { relay } = setupWebrtc();
        patch(window, { RTCPeerConnection: undefined });
        const { webrtc } = await startDevice();
        relay.reachable = false;
        webrtc.broadcast(HI);
        await waitUntil(() => hasLog(webrtc, PENDING_HI));
        relay.reachable = true;
        await dropWebsocket();
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[HI, []]]);
    });

    test("keeps a message pending while the server is still unreachable", async () => {
        // The websocket may come back before the HTTP requests go through.
        const { relay } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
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
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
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
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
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

    test("sends a message while another is being relayed only once that one is", async () => {
        // A second request at the same time would send the first message again.
        const { relay } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const release = holdServer(relay);
        webrtc.broadcast(HI);
        webrtc.broadcast(AGAIN);
        await waitUntil(() => relay.waiting);
        await runAllTimers();
        expect(relay.waiting).toBe(1);
        release();
        await waitUntil(() => hasLog(webrtc, 'relayed "Again", except to 0 devices'));
        await runAllTimers();
        expect(relayed(relay)).toEqual([
            [HI, []],
            [AGAIN, []],
        ]);
    });

    test("retries a pending message after 1, 2, 4 and 8 s, then every 8 s", async () => {
        // The request failed while the websocket stayed up (e.g. a 502 while the server
        // restarts): neither the bus nor a next message would send it.
        const { relay } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // The bus connects on the first timers: its flush would shift the retries.
        await runAllTimers();
        relay.reachable = false;
        webrtc.broadcast(HI);
        await waitUntil(() => relay.lost === 1);
        for (const delay of [...RETRY_DELAYS, MAX_RETRY_DELAY, MAX_RETRY_DELAY]) {
            const lost = relay.lost;
            await advanceTime(delay - MARGIN);
            expect(relay.lost).toBe(lost);
            await advanceTime(MARGIN);
            await waitUntil(() => relay.lost === lost + 1);
        }
        relay.reachable = true;
        await advanceTime(MAX_RETRY_DELAY);
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[HI, []]]);
        expect(countLogs(webrtc, PENDING_HI)).toBe(1);
    });

    test("retries again after 1 s once a message is relayed", async () => {
        const { relay } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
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
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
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

    test("relays a message sent before it started, once started", async () => {
        // E.g. a notification closed while the PoS still loads its data.
        const { relay } = setupWebrtc();
        patch(WebRtcPlugin.prototype, {
            start(params) {
                this.broadcast(HI);
                return super.start(params);
            },
        });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await waitUntil(() => relay.sent.length);
        expect(relay.sent).toEqual([
            { config_id: odoo.pos_config_id, sender: T1, message: HI, exclude: [] },
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("relays a pending message however long the server was unreachable", async () => {
        // No expiry yet: no message type is outdated after a while.
        const { relay } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        relay.reachable = false;
        webrtc.broadcast(HI);
        await waitUntil(() => hasLog(webrtc, PENDING_HI));
        await advanceTime(60 * 60 * 1000);
        relay.reachable = true;
        await dropWebsocket();
        await expect.waitForSteps(["announce to all"]);
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[HI, []]]);
    });
});
