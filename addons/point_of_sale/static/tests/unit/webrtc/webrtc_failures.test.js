import { describe, expect, test } from "@odoo/hoot";
import { advanceTime } from "@odoo/hoot-mock";
import { runAllTimers, waitUntil } from "@odoo/hoot-dom";
import { makeServerError } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { addBusServiceListeners, waitForChannels } from "@bus/../tests/bus_test_helpers";
import { webrtcChannel, webrtcSignalType } from "@point_of_sale/app/webrtc/webrtc_signaling";
import { definePosModels } from "../data/generate_model_definitions";
import {
    ATTEMPT_TIMEOUT,
    HEARTBEAT_TIMEOUT,
    HELLO,
    MARGIN,
    PING_INTERVAL,
    RESTART_DELAY,
    RETRY_DELAYS,
    T1,
    T2,
    acceptOffer,
    connectFrom,
    connectTo,
    countErrors,
    dropWebsocket,
    dropWebsocketBriefly,
    holdServer,
    lastSent,
    loggedErrors,
    receiveAnswer,
    receiveSignal,
    sendOnBus,
    setPageVisibility,
    setupWebrtc,
    startDevice,
} from "./webrtc_test_utils";

// Device under test: T1 (offers), or T2 with `setupWebrtc({ id: T2 })` (answers).

definePosModels();

describe("failure and reconnection", () => {
    // A connection that can't be restarted is rebuilt, with the usual retries.

    test("asks the other device for an offer when the connection fails before it was ever connected (bigger id)", async () => {
        // Never sends an offer itself: else both devices could send each other one.
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            attempt: 1,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        const { pc: oldPc } = webrtc.peers.get(T1);
        // The connection fails: closed at once.
        oldPc.setConnectionState("failed");
        expect(oldPc.closed).toBe(true);
        expect(webrtc.peers.has(T1)).toBe(false);
        // 1 s later: an announce to T1, not an offer.
        await advanceTime(RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`announce to ${T1}`]);
        // T1 sends an offer: T2 answers, connected again.
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            attempt: 2,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await expect.waitForSteps([`answer to ${T1}`]);
        const { pc } = webrtc.peers.get(T1);
        pc.receiveChannel();
        expect(pc).not.toBe(oldPc);
        expect(webrtc.peerStates().get(T1)).toBe("connected");
        // Nothing else, ever.
        await runAllTimers();
        expect.verifySteps([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("reconnects when the data channel closes while the connection is up", async () => {
        // E.g. an unacknowledged message, or closed without a bye: the devices can't talk.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const oldPc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        oldPc.channel.closeFromOtherSide();
        expect(oldPc.closed).toBe(true);
        expect(webrtc.peers.has(T2)).toBe(false);
        // 1 s later: a new offer, answered: connected again.
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
        const pc = await acceptOffer(webrtc, T2);
        expect(pc).not.toBe(oldPc);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("waits longer before each reconnection, and gives up after 5 attempts", async () => {
        // E.g. the other device is off: the new connections fail too.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const firstPc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        firstPc.channel.closeFromOtherSide();
        // Attempts 2 to 5, 1, 2, 4, 8 s after each failure: answered, then failed.
        for (const delay of RETRY_DELAYS) {
            await advanceTime(delay - MARGIN);
            expect.verifySteps([]);
            await advanceTime(MARGIN);
            await expect.waitForSteps([`offer to ${T2}`]);
            const { pc } = webrtc.peers.get(T2);
            await receiveAnswer(webrtc, lastSent("offer"));
            await waitUntil(() => pc.signalingState === "stable");
            pc.setConnectionState("failed");
        }
        // Attempt 5 failed too: T1 gives up.
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(0);
        expect(webrtc.peerStates().has(T2)).toBe(false);
        // T2 announces itself again: T1 tries again.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
    });

    test("waits the shortest delay again once reconnected", async () => {
        // The failures before a successful reconnection don't count anymore.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const firstPc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        // The channel breaks: the connection is rebuilt.
        firstPc.channel.closeFromOtherSide();
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
        const pc = await acceptOffer(webrtc, T2);
        // The new connection works.
        webrtc.broadcast({ type: "text", text: "Hi" });
        expect(pc.channel.messages).toEqual([
            { type: "text", text: HELLO },
            { type: "text", text: "Hi" },
        ]);
        // Its channel breaks too: 1 s again before the next offer, not 2 s.
        pc.channel.closeFromOtherSide();
        await advanceTime(RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`offer to ${T2}`]);
    });

    test("shows the device as reconnecting while waiting for the next attempt", async () => {
        // Shown as reconnecting in the debug popup, not as left.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.channel.closeFromOtherSide();
        expect(webrtc.peerStates().get(T2)).toBe("reconnecting");
        // The new attempt starts: the state of its connection.
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(webrtc.peerStates().get(T2)).toBe("new");
        // Its offer isn't answered: reconnecting again.
        await advanceTime(ATTEMPT_TIMEOUT);
        expect(webrtc.peerStates().get(T2)).toBe("reconnecting");
    });

    test("doesn't reconnect to a device that leaves", async () => {
        // A leaving device says bye first, else it looks like a broken channel.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.channel.receive({ type: "bye" });
        pc.channel.closeFromOtherSide();
        expect(pc.closed).toBe(true);
        expect(webrtc.peers.has(T2)).toBe(false);
        expect(webrtc.peerStates().has(T2)).toBe(false);
        // Never an offer.
        await runAllTimers();
        expect.verifySteps([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("says goodbye to the other devices when it leaves", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const channel = pc.channel;
        webrtc.stop("pagehide");
        expect(channel.messages.at(-1)).toEqual({ type: "bye" });
        expect(channel.readyState).toBe("closed");
        expect(pc.closed).toBe(true);
        expect(loggedErrors(webrtc)).toEqual([]);
    });
});

describe("giving up for good", () => {
    // Retries of one device don't restart the attempts of the other: only an announce to all does.

    test("keeps counting the failures when the other device asks for an offer during the retry delay", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: offer 1, never answered.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        await advanceTime(ATTEMPT_TIMEOUT);
        expect(webrtc.peers.has(T2)).toBe(false);
        // Before the 1 s delay ends, T2 (retrying) asks for an offer: offer 2 at once.
        await receiveSignal(webrtc, { type: "announce", from: T2, to: T1 });
        await expect.waitForSteps([`offer to ${T2}`]);
        // Never answered either: second failure, so 2 s before offer 3.
        await advanceTime(ATTEMPT_TIMEOUT);
        await advanceTime(RETRY_DELAYS[1] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`offer to ${T2}`]);
    });

    test("keeps counting the failures when its websocket reconnects before it gave up", async () => {
        // Only the given up attempts start over, else a flaky websocket never gives up.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: offers 1 to 3, never answered.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        for (const delay of RETRY_DELAYS.slice(0, 2)) {
            await advanceTime(ATTEMPT_TIMEOUT + delay);
            await expect.waitForSteps([`offer to ${T2}`]);
        }
        // Websocket reconnects while offer 3 waits (wide margins: real reconnection time).
        await dropWebsocketBriefly();
        await expect.waitForSteps(["announce to all"]);
        // Offer 3 not answered: third failure, 4 s before offer 4.
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[1] - 1000);
        expect.verifySteps([]);
        await advanceTime(RETRY_DELAYS[2]);
        await expect.waitForSteps([`offer to ${T2}`]);
    });

    test("doesn't start over when the other device asks for an offer after it gave up", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: 5 offers, never answered, then T1 gives up.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        for (const delay of RETRY_DELAYS) {
            await advanceTime(ATTEMPT_TIMEOUT + delay);
            await expect.waitForSteps([`offer to ${T2}`]);
        }
        await advanceTime(ATTEMPT_TIMEOUT);
        expect(webrtc.peers.size).toBe(0);
        // T2, still retrying, asks for an offer: T1 sends one...
        await receiveSignal(webrtc, { type: "announce", from: T2, to: T1 });
        await expect.waitForSteps([`offer to ${T2}`]);
        // ... but doesn't retry it.
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0]);
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(0);
        expect(webrtc.peerStates().has(T2)).toBe(false);
    });

    test("doesn't start over when the other device sends an offer after it gave up", async () => {
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 announces itself: T2 asks 5 times for an offer, then gives up.
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await runAllTimers();
        await expect.waitForSteps(Array(5).fill(`announce to ${T1}`));
        // T1, still retrying, sends an offer: T2 answers it...
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            attempt: 1,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await expect.waitForSteps([`answer to ${T1}`]);
        webrtc.peers.get(T1).pc.setConnectionState("connecting");
        // ... the connection never gets connected, and T2 doesn't retry it.
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0]);
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(0);
        expect(webrtc.peerStates().has(T1)).toBe(false);
    });

    test("keeps counting the failures when the other device sends an offer during the retry delay", async () => {
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const offer = (attempt) => ({
            type: "offer",
            from: T1,
            to: T2,
            attempt,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        // Offer 1 answered, the connection never gets connected.
        await receiveSignal(webrtc, offer(1));
        await expect.waitForSteps([`answer to ${T1}`]);
        webrtc.peers.get(T1).pc.setConnectionState("connecting");
        await advanceTime(ATTEMPT_TIMEOUT);
        expect(webrtc.peers.has(T1)).toBe(false);
        // Before the 1 s delay ends, T1 (retrying) sends offer 2: answered, never connected.
        await receiveSignal(webrtc, offer(2));
        await expect.waitForSteps([`answer to ${T1}`]);
        webrtc.peers.get(T1).pc.setConnectionState("connecting");
        // Second failure: 2 s before T2 asks for an offer.
        await advanceTime(ATTEMPT_TIMEOUT);
        await advanceTime(RETRY_DELAYS[1] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`announce to ${T1}`]);
    });

    test("starts over when the other device announces itself to all after it gave up (smaller id)", async () => {
        // E.g. its websocket reconnected: its network may have changed.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        for (const delay of RETRY_DELAYS) {
            await advanceTime(ATTEMPT_TIMEOUT + delay);
            await expect.waitForSteps([`offer to ${T2}`]);
        }
        await advanceTime(ATTEMPT_TIMEOUT);
        // T2 announces itself to all: a new offer, shortest delay.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`offer to ${T2}`]);
    });

    test("announces itself again when its page is shown after both devices gave up", async () => {
        // E.g. a frozen background tab: no bus reconnection, nobody would announce.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: 5 offers, never answered, then T1 gives up.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        for (const delay of RETRY_DELAYS) {
            await advanceTime(ATTEMPT_TIMEOUT + delay);
            await expect.waitForSteps([`offer to ${T2}`]);
        }
        await advanceTime(ATTEMPT_TIMEOUT);
        expect(webrtc.peers.size).toBe(0);
        // Hidden: nothing. Shown again: an announce to all.
        await setPageVisibility("hidden");
        expect.verifySteps([]);
        await setPageVisibility("visible");
        await expect.waitForSteps(["announce to all"]);
        // T2 starts over and asks for an offer: sent.
        await receiveSignal(webrtc, { type: "announce", from: T2, to: T1 });
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("doesn't announce itself when its page is shown after it left", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        webrtc.stop("pagehide");
        await setPageVisibility("visible");
        await runAllTimers();
        expect.verifySteps([]);
    });

    test("starts over when the other device announces itself to all after it gave up (bigger id)", async () => {
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 announces itself: T2 asks 5 times for an offer, then gives up.
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await runAllTimers();
        await expect.waitForSteps(Array(5).fill(`announce to ${T1}`));
        // T1 announces itself to all: T2 asks again, shortest delay.
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await expect.waitForSteps([`announce to ${T1}`]);
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`announce to ${T1}`]);
    });

    test("starts over when its own websocket reconnects after it gave up (smaller id)", async () => {
        // Its network may have changed: it announces itself, T2 asks for an offer.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        for (const delay of RETRY_DELAYS) {
            await advanceTime(ATTEMPT_TIMEOUT + delay);
            await expect.waitForSteps([`offer to ${T2}`]);
        }
        await advanceTime(ATTEMPT_TIMEOUT);
        await dropWebsocket();
        await expect.waitForSteps(["announce to all"]);
        // Forgotten: a device gone for good would be kept forever.
        expect(webrtc.retries.has(T2)).toBe(false);
        // T2 asks for an offer: sent, and retried after the shortest delay.
        await receiveSignal(webrtc, { type: "announce", from: T2, to: T1 });
        await expect.waitForSteps([`offer to ${T2}`]);
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`offer to ${T2}`]);
    });

    test("starts over when its own websocket reconnects after it gave up (bigger id)", async () => {
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await runAllTimers();
        await expect.waitForSteps(Array(5).fill(`announce to ${T1}`));
        await dropWebsocket();
        await expect.waitForSteps(["announce to all"]);
        expect(webrtc.retries.has(T1)).toBe(false);
        // T1's offer is answered, never connected: T2 asks again after the shortest delay.
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            attempt: 1,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await expect.waitForSteps([`answer to ${T1}`]);
        webrtc.peers.get(T1).pc.setConnectionState("connecting");
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`announce to ${T1}`]);
    });

    test("keeps the timeout of an offer sent after it gave up when its websocket reconnects", async () => {
        // Else a lost answer would block the connection, and the announces be ignored.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        for (const delay of RETRY_DELAYS) {
            await advanceTime(ATTEMPT_TIMEOUT + delay);
            await expect.waitForSteps([`offer to ${T2}`]);
        }
        await advanceTime(ATTEMPT_TIMEOUT);
        // T2, still retrying, asks for an offer, then the websocket drops and reconnects.
        await receiveSignal(webrtc, { type: "announce", from: T2, to: T1 });
        await expect.waitForSteps([`offer to ${T2}`]);
        await dropWebsocketBriefly();
        await expect.waitForSteps(["announce to all"]);
        // No answer: the offer times out, retried after the shortest delay.
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
    });

    test("keeps the timeout of an answer sent after it gave up when its websocket reconnects", async () => {
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await runAllTimers();
        await expect.waitForSteps(Array(5).fill(`announce to ${T1}`));
        // T1, still retrying, sends an offer: answered, then the websocket reconnects.
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            attempt: 1,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await expect.waitForSteps([`answer to ${T1}`]);
        webrtc.peers.get(T1).pc.setConnectionState("connecting");
        await dropWebsocketBriefly();
        await expect.waitForSteps(["announce to all"]);
        // Never connected: times out, T2 asks again after the shortest delay.
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0]);
        await expect.waitForSteps([`announce to ${T1}`]);
    });
});

describe("heartbeat", () => {
    // A connection can look fine while the other device is gone: closed if no pong for too long.

    function hasPeerLog(webrtc, peerId, text) {
        return webrtc.logger
            .logs()
            .some((log) => log.type === "peer" && log.peer === peerId && log.text === text);
    }

    test("pings the other devices every 10 s", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        await advanceTime(PING_INTERVAL - MARGIN);
        expect(pc.channel.pings).toBe(0);
        await advanceTime(MARGIN);
        expect(pc.channel.pings).toBe(1);
        await advanceTime(PING_INTERVAL);
        expect(pc.channel.pings).toBe(2);
    });

    test("keeps a connection whose pings are answered, without logging them", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const logCount = webrtc.logger.logs().length;
        // Four times the heartbeat timeout.
        await advanceTime(4 * HEARTBEAT_TIMEOUT);
        expect(pc.channel.pings).toBeGreaterThan(10);
        expect.verifySteps([]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        // A ping every 10 s would drown the other logs.
        expect(webrtc.logger.logs().length).toBe(logCount);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("answers the pings of the other devices at once, without logging them", async () => {
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await connectFrom(webrtc, T1);
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        const { channel } = webrtc.peers.get(T1);
        const logCount = webrtc.logger.logs().length;
        channel.receive({ type: "ping" });
        expect(channel.sent.at(-1)).toEqual({ type: "pong" });
        expect(webrtc.logger.logs().length).toBe(logCount);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    for (const id of [T1, T2]) {
        const side = id === T1 ? "smaller id" : "bigger id";
        const peerId = id === T1 ? T2 : T1;
        test(`reconnects to a connected device that stops answering the pings (${side})`, async () => {
            setupWebrtc({ id });
            const { webrtc } = await startDevice();
            const oldPc =
                id === T1 ? await connectTo(webrtc, peerId) : await connectFrom(webrtc, peerId);
            await expect.waitForSteps([
                "announce to all",
                id === T1 ? `offer to ${peerId}` : `answer to ${peerId}`,
            ]);
            const { channel: oldChannel } = webrtc.peers.get(peerId);
            // First ping answered, then silence while still connected.
            await advanceTime(PING_INTERVAL);
            expect(oldChannel.pings).toBe(1);
            oldChannel.answerPings = false;
            // 30 s after the last pong: closed, and shown as reconnecting.
            await advanceTime(HEARTBEAT_TIMEOUT - MARGIN);
            expect(oldPc.closed).toBe(false);
            expect(webrtc.peerStates().get(peerId)).toBe("connected");
            await advanceTime(MARGIN);
            expect(oldPc.closed).toBe(true);
            expect(oldChannel.readyState).toBe("closed");
            expect(webrtc.peers.has(peerId)).toBe(false);
            expect(webrtc.peerStates().get(peerId)).toBe("reconnecting");
            expect(hasPeerLog(webrtc, peerId, "closed: no heartbeat")).toBe(true);
            // 1 s later: a new offer from the smaller id, an announce from the bigger one.
            await advanceTime(RETRY_DELAYS[0]);
            let pc;
            if (id === T1) {
                await expect.waitForSteps([`offer to ${T2}`]);
                pc = await acceptOffer(webrtc, T2);
            } else {
                await expect.waitForSteps([`announce to ${T1}`]);
                pc = await connectFrom(webrtc, T1, { attempt: 2 });
                await expect.waitForSteps([`answer to ${T1}`]);
            }
            expect(pc).not.toBe(oldPc);
            // The new connection has its own heartbeat: the old one doesn't close it.
            const { channel } = webrtc.peers.get(peerId);
            await advanceTime(2 * HEARTBEAT_TIMEOUT);
            expect(channel.pings).toBeGreaterThan(0);
            expect.verifySteps([]);
            expect(webrtc.peers.get(peerId).pc).toBe(pc);
            expect(webrtc.peerStates().get(peerId)).toBe("connected");
            expect(loggedErrors(webrtc)).toEqual([]);
        });
    }

    test("reconnects to a device disconnected for longer than the heartbeat timeout", async () => {
        // Longer than a hiccup: "failed" may come much later, or never.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const oldPc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        // No pong, disconnected 3 s after opening: restarts don't hit the heartbeat timeout.
        oldPc.channel.answerPings = false;
        const cut = 3000;
        await advanceTime(cut);
        oldPc.setConnectionState("disconnected");
        // 5 s later: restarted, and again every 5 s as T2 never answers.
        const restarts = Math.floor((HEARTBEAT_TIMEOUT - cut) / RESTART_DELAY);
        for (let i = 0; i < restarts; i++) {
            await advanceTime(RESTART_DELAY);
            await expect.waitForSteps([`offer to ${T2}`]);
            expect(lastSent("offer").restart).toBe(true);
        }
        // 30 s after the channel opened: closed.
        await advanceTime(HEARTBEAT_TIMEOUT - cut - restarts * RESTART_DELAY - MARGIN);
        expect(oldPc.closed).toBe(false);
        expect(webrtc.peerStates().get(T2)).toBe("disconnected");
        await advanceTime(MARGIN);
        expect(oldPc.closed).toBe(true);
        expect(webrtc.peerStates().get(T2)).toBe("reconnecting");
        expect(hasPeerLog(webrtc, T2, "closed: no heartbeat")).toBe(true);
        // 1 s later: an offer for a new connection, answered: connected again.
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(lastSent("offer").restart).toBe(undefined);
        const pc = await acceptOffer(webrtc, T2);
        expect(pc).not.toBe(oldPc);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        expect(loggedErrors(webrtc)).toEqual([]);
        // The restart planned before the close doesn't touch the new connection.
        await runAllTimers();
        expect.verifySteps([]);
        expect(pc.iceRestarts).toBe(0);
    });

    test("counts any data received as a sign of life, even invalid", async () => {
        // E.g. another PoS version: it is still there.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.channel.answerPings = false;
        // 20 s after the channel opened: invalid data.
        await advanceTime(20000);
        pc.channel.receiveRaw("not json");
        // Closed 30 s after it, not 30 s after the channel opened.
        await advanceTime(HEARTBEAT_TIMEOUT - MARGIN);
        expect(pc.closed).toBe(false);
        await advanceTime(MARGIN);
        expect(pc.closed).toBe(true);
        expect(webrtc.peerStates().get(T2)).toBe("reconnecting");
    });

    test("stops pinging a device that leaves", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        await advanceTime(PING_INTERVAL);
        const peer = webrtc.peers.get(T2);
        const { channel } = pc;
        channel.receive({ type: "bye" });
        channel.closeFromOtherSide();
        // The channel is closed: it would count no ping anyway.
        expect([peer.heartbeat.pingTimer, peer.heartbeat.silenceTimer]).toEqual([null, null]);
        const pings = channel.pings;
        await advanceTime(2 * HEARTBEAT_TIMEOUT);
        expect(channel.pings).toBe(pings);
        expect.verifySteps([]);
        expect(webrtc.peerStates().has(T2)).toBe(false);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("stops pinging when it leaves", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const peer = webrtc.peers.get(T2);
        webrtc.stop("pagehide");
        expect([peer.heartbeat.pingTimer, peer.heartbeat.silenceTimer]).toEqual([null, null]);
        await advanceTime(2 * HEARTBEAT_TIMEOUT);
        expect(pc.channel.pings).toBe(0);
        expect(loggedErrors(webrtc)).toEqual([]);
    });
});

describe("degraded environments", () => {
    /**
     * Starts the device, its first announce failing once the bus is connected
     * (the bus won't reconnect by itself). Call before the PoS starts.
     */
    async function startWithFailedAnnounce(server) {
        let busConnected = false;
        addBusServiceListeners(["BUS:CONNECT", () => (busConnected = true)]);
        const { promise, resolve } = Promise.withResolvers();
        server.held = promise;
        server.reachable = false;
        const { webrtc } = await startDevice();
        await waitUntil(() => busConnected && server.waiting === 1);
        server.held = null;
        resolve();
        await waitUntil(() => countErrors(webrtc, "Failed to announce") > 0);
        expect(countErrors(webrtc, "Failed to announce")).toBe(1);
        return webrtc;
    }

    test("does nothing without WebRTC, and says it once", async () => {
        // E.g. an old or kiosk browser: the PoS works without the connections.
        setupWebrtc();
        patch(window, { RTCPeerConnection: undefined });
        const { webrtc } = await startDevice();
        // An announce reaching this tab (e.g. shared bus): nothing happens.
        webrtc.bus.addChannel(webrtcChannel(odoo.pos_config_id));
        await waitForChannels([webrtcChannel(odoo.pos_config_id)]);
        webrtc.bus.subscribe(webrtcSignalType(odoo.pos_config_id), () => expect.step("received"));
        sendOnBus({ type: "announce", from: T2 });
        await expect.waitForSteps(["received"]);
        // Still relayed through the server: tested apart.
        webrtc.broadcast({ type: "text", text: "Hi" }, { relay: false });
        // Websocket reconnects, page back from the bfcache: still nothing.
        await dropWebsocket();
        await webrtc.resume();
        await runAllTimers();
        // No announce either: the other devices would try to connect to it.
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(0);
        expect(webrtc.logger.logs().map(({ type, text }) => `${type}: ${text}`)).toEqual([
            "lifecycle: WebRTC not supported by this browser",
        ]);
    });

    test("announces itself again when its announce fails while the bus is connected", async () => {
        // E.g. a server error: no bus reconnection would announce it again.
        const { server } = setupWebrtc();
        await startWithFailedAnnounce(server);
        server.reachable = true;
        await advanceTime(RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps(["announce to all"]);
        // Announced: nothing else, ever.
        await runAllTimers();
        expect.verifySteps([]);
    });

    test("waits longer before announcing itself again, and gives up after 5 attempts", async () => {
        // The bus reconnection announces it again, as when the server is down.
        const { server } = setupWebrtc();
        const webrtc = await startWithFailedAnnounce(server);
        // Announces 2 to 5: 1, 2, 4, 8 s after the previous failure.
        let failures = 1;
        for (const delay of RETRY_DELAYS) {
            await advanceTime(delay - MARGIN);
            expect(countErrors(webrtc, "Failed to announce")).toBe(failures);
            await advanceTime(MARGIN);
            failures++;
            await waitUntil(() => countErrors(webrtc, "Failed to announce") === failures);
        }
        // Then it gives up.
        await runAllTimers();
        expect(countErrors(webrtc, "Failed to announce")).toBe(5);
        // The websocket reconnects: it announces itself again.
        server.reachable = true;
        await dropWebsocket();
        await expect.waitForSteps(["announce to all"]);
    });

    test("stops announcing itself again when it leaves", async () => {
        // E.g. the page is hidden while retrying: its id is dead.
        const { server } = setupWebrtc();
        const webrtc = await startWithFailedAnnounce(server);
        server.reachable = true;
        webrtc.stop("pagehide");
        await runAllTimers();
        expect.verifySteps([]);
    });

    test("ignores the signals received after it leaves, until it comes back", async () => {
        // E.g. an announce received before the page is frozen: no new connection.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        webrtc.stop("pagehide");
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(0);
        // Back from the back/forward cache: announced, and connects again.
        webrtc.resume();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("doesn't retry an announce that fails after it leaves", async () => {
        // The request was sent before leaving: its failure must not announce the device again.
        const { server } = setupWebrtc();
        const release = holdServer(server);
        const { webrtc } = await startDevice();
        await waitUntil(() => server.waiting === 1);
        webrtc.stop("pagehide");
        server.reachable = false;
        release();
        await waitUntil(() => server.waiting === 0);
        server.reachable = true;
        await runAllTimers();
        expect.verifySteps([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("doesn't announce itself again when its websocket reconnects after it leaves", async () => {
        // Its id is dead: the other devices must not connect to it.
        setupWebrtc();
        let reconnected = false;
        addBusServiceListeners(["BUS:RECONNECT", () => (reconnected = true)]);
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        webrtc.stop("pagehide");
        await dropWebsocketBriefly();
        await waitUntil(() => reconnected);
        await runAllTimers();
        expect.verifySteps([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("gives up sending offers that the server rejects", async () => {
        // E.g. the session expired: offers fail at once, don't send them forever.
        const { server } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        server.error = makeServerError({
            errorName: "odoo.http.SessionExpiredException",
            message: "Session expired",
        });
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await waitUntil(() => countErrors(webrtc, "Failed to send the offer") === 1);
        // Offers 2 to 5: 1, 2, 4, 8 s after the previous failure.
        let failures = 1;
        for (const delay of RETRY_DELAYS) {
            await advanceTime(delay);
            failures++;
            await waitUntil(() => countErrors(webrtc, "Failed to send the offer") === failures);
        }
        // Then it gives up.
        await runAllTimers();
        expect(countErrors(webrtc, "Failed to send the offer")).toBe(5);
        expect(webrtc.peers.size).toBe(0);
        expect(webrtc.peerStates().has(T2)).toBe(false);
    });

    test("gives up asking for an offer when the server rejects it", async () => {
        // Same thing for the bigger id, asking the other device for an offer.
        const { server } = setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        server.error = makeServerError({
            errorName: "odoo.http.SessionExpiredException",
            message: "Session expired",
        });
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await waitUntil(() => countErrors(webrtc, "Failed to announce") === 1);
        // Announces 2 to 5: 15 s + 1, 2, 4, 8 s after the previous one.
        let failures = 1;
        for (const delay of RETRY_DELAYS) {
            await advanceTime(ATTEMPT_TIMEOUT + delay);
            failures++;
            await waitUntil(() => countErrors(webrtc, "Failed to announce") === failures);
        }
        // Then it gives up.
        await runAllTimers();
        expect(countErrors(webrtc, "Failed to announce")).toBe(5);
        expect(webrtc.peerStates().has(T1)).toBe(false);
    });

    test("gives up a connection that never gets connected (smaller id)", async () => {
        // E.g. unreachable networks: answered, but stuck "connecting".
        setupWebrtc();
        const { webrtc } = await startDevice();
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        // Attempts 1 to 5: answered after 10 s, given up 15 s later, retried after 1, 2, 4, 8 s.
        for (const delay of [...RETRY_DELAYS, null]) {
            const { pc } = webrtc.peers.get(T2);
            await advanceTime(10000);
            await receiveAnswer(webrtc, lastSent("offer"));
            await waitUntil(() => pc.signalingState === "stable");
            pc.setConnectionState("connecting");
            await advanceTime(ATTEMPT_TIMEOUT - MARGIN);
            expect(pc.closed).toBe(false);
            await advanceTime(MARGIN);
            expect(pc.closed).toBe(true);
            if (delay === null) {
                break;
            }
            expect(webrtc.peerStates().get(T2)).toBe("reconnecting");
            await advanceTime(delay);
            await expect.waitForSteps([`offer to ${T2}`]);
        }
        // Then it gives up.
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(0);
        expect(webrtc.peerStates().has(T2)).toBe(false);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("gives up a connection that never gets connected (bigger id)", async () => {
        // Else the connection stays and the other device's announces are ignored.
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            attempt: 1,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        const { pc } = webrtc.peers.get(T1);
        pc.setConnectionState("connecting");
        await advanceTime(ATTEMPT_TIMEOUT - MARGIN);
        expect(pc.closed).toBe(false);
        await advanceTime(MARGIN);
        expect(pc.closed).toBe(true);
        expect(webrtc.peerStates().get(T1)).toBe("reconnecting");
        // 1 s later: an announce to T1, not an offer.
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`announce to ${T1}`]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });
});
