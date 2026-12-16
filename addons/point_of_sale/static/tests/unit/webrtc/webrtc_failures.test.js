import { describe, expect, test } from "@odoo/hoot";
import { advanceTime } from "@odoo/hoot-mock";
import { runAllTimers, waitUntil } from "@odoo/hoot-dom";
import { addBusServiceListeners } from "@bus/../tests/bus_test_helpers";
import { definePosModels } from "../data/generate_model_definitions";
import {
    ATTEMPT_TIMEOUT,
    BUS_RECONNECT_DELAY,
    HEARTBEAT_TIMEOUT,
    HELLO,
    MARGIN,
    PING_INTERVAL,
    RESTART_ANSWER_TIMEOUT,
    RESTART_DELAY,
    RETRY_DELAYS,
    T1,
    T2,
    T3,
    acceptOffer,
    connectTo,
    dropWebsocket,
    dropWebsocketBriefly,
    hasPeerLog,
    holdServer,
    lastSent,
    loggedErrors,
    offerMessage,
    receiveSignal,
    retryUntilGivenUp,
    setPageVisibility,
    setupWebrtc,
    startDevice,
    startWithFailedAnnounce,
} from "./webrtc_test_utils";

// Device under test: T1 (offers), or T2 with `setupWebrtc({ id: T2 })` (answers).

definePosModels();
describe.current.tags("desktop");

describe("failure and reconnection", () => {
    // A connection that can't be restarted is rebuilt, with the usual retries.

    test("reconnects when the data channel closes, waiting the shortest delay again once reconnected", async () => {
        // The failures before a successful reconnection don't count anymore.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const firstPc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        // The channel breaks (e.g. closed without a bye): closed, rebuilt 1 s later.
        firstPc.channel.closeFromOtherSide();
        expect(firstPc.closed).toBe(true);
        expect(webrtc.peers.has(T2)).toBe(false);
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
        const pc = await acceptOffer(webrtc, T2);
        expect(pc).not.toBe(firstPc);
        // The new connection works.
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        expect(pc.channel.messages).toEqual([{ type: "log", text: HELLO }]);
        // Its channel breaks too: 1 s again before the next offer, not 2 s.
        pc.channel.closeFromOtherSide();
        await advanceTime(RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`offer to ${T2}`]);
    });

    test("doesn't reconnect to a device that leaves, says goodbye when it leaves, and stops pinging them", async () => {
        // A leaving device says bye first, else it looks like a broken channel.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        const otherPc = await connectTo(webrtc, T3);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`, `offer to ${T3}`]);
        await advanceTime(PING_INTERVAL);
        // T2 leaves: closed, and forgotten.
        const peer = webrtc.peers.get(T2);
        const { channel } = pc;
        channel.receive({ type: "bye" });
        channel.closeFromOtherSide();
        expect(pc.closed).toBe(true);
        expect(webrtc.peers.has(T2)).toBe(false);
        expect(webrtc.peerStates().has(T2)).toBe(false);
        // The channel is closed: it would count no ping anyway.
        expect([peer.heartbeat.pingTimer, peer.heartbeat.silenceTimer.isPending]).toEqual([
            null,
            false,
        ]);
        const pings = channel.pings;
        // Never an offer to T2, nor a ping.
        await advanceTime(2 * HEARTBEAT_TIMEOUT);
        expect.verifySteps([]);
        expect(channel.pings).toBe(pings);
        // T1 leaves: says bye to T3, and closes its connection.
        const otherPeer = webrtc.peers.get(T3);
        const otherChannel = otherPc.channel;
        webrtc.stop("pagehide");
        expect(otherChannel.messages.at(-1)).toEqual({ type: "bye" });
        expect(otherChannel.readyState).toBe("closed");
        expect(otherPc.closed).toBe(true);
        expect([otherPeer.heartbeat.pingTimer, otherPeer.heartbeat.silenceTimer.isPending]).toEqual(
            [null, false]
        );
        const otherPings = otherChannel.pings;
        // Nothing else, ever.
        await advanceTime(2 * HEARTBEAT_TIMEOUT);
        await runAllTimers();
        expect.verifySteps([]);
        expect([channel.pings, otherChannel.pings]).toEqual([pings, otherPings]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });
});

describe("giving up for good", () => {
    // Retries of one device don't restart the attempts of the other: only an announce to all does.

    test("keeps counting the failures when its websocket reconnects before it gave up", async () => {
        // Only the given up attempts start over, else a flaky websocket never gives up.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: offers 1 to 3, never answered.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        for (const delay of RETRY_DELAYS.slice(0, 2)) {
            await advanceTime(ATTEMPT_TIMEOUT + delay);
            await expect.waitForSteps([`offer to ${T2}`]);
        }
        // Websocket reconnects while offer 3 waits (wide margins: the reconnection also takes
        // real time).
        await dropWebsocketBriefly();
        await expect.waitForSteps(["announce to all"]);
        // Offer 3 not answered: third failure, 4 s before offer 4 (1 s if it started over).
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[1] - BUS_RECONNECT_DELAY);
        expect.verifySteps([]);
        await advanceTime(RETRY_DELAYS[2]);
        await expect.waitForSteps([`offer to ${T2}`]);
    });

    test("doesn't start over when the other device asks for an offer after it gave up", async () => {
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: 5 offers, never answered, then T1 gives up.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        await retryUntilGivenUp(`offer to ${T2}`);
        expect(webrtc.peers.size).toBe(0);
        // T2, still retrying, asks for an offer: T1 sends one...
        await receiveSignal(webrtc, { type: "announce", from: T2, to: T1 });
        await expect.waitForSteps([`offer to ${T2}`]);
        // ... but doesn't retry it.
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0] + MARGIN);
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(0);
        expect(webrtc.peerStates().has(T2)).toBe(false);
    });

    test("doesn't start over when the other device sends an offer after it gave up", async () => {
        setupWebrtc({ id: T2 });
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 announces itself: T2 asks 5 times for an offer, then gives up.
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await expect.waitForSteps([`announce to ${T1}`]);
        await retryUntilGivenUp(`announce to ${T1}`);
        // T1, still retrying, sends an offer: T2 answers it...
        await receiveSignal(webrtc, offerMessage(webrtc, T1));
        await expect.waitForSteps([`answer to ${T1}`]);
        webrtc.peers.get(T1).pc.setConnectionState("connecting");
        // ... the connection never gets connected, and T2 doesn't retry it.
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0] + MARGIN);
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(0);
        expect(webrtc.peerStates().has(T1)).toBe(false);
    });

    test("announces itself again when its page is shown after both devices gave up", async () => {
        // E.g. a frozen background tab: no bus reconnection, nobody would announce.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: 5 offers, never answered, then T1 gives up.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        await retryUntilGivenUp(`offer to ${T2}`);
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

    test("starts over when its own websocket reconnects after it gave up", async () => {
        // Its network may have changed: it announces itself, T2 asks for an offer.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        await retryUntilGivenUp(`offer to ${T2}`);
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

    test("keeps the timeout of an offer sent after it gave up when its websocket reconnects", async () => {
        // Else a lost answer would block the connection, and the announces be ignored.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        await retryUntilGivenUp(`offer to ${T2}`);
        // T2, still retrying, asks for an offer, then the websocket drops and reconnects.
        await receiveSignal(webrtc, { type: "announce", from: T2, to: T1 });
        await expect.waitForSteps([`offer to ${T2}`]);
        await dropWebsocketBriefly();
        await expect.waitForSteps(["announce to all"]);
        // No answer: the offer times out, retried after the shortest delay (no check before it:
        // the reconnection also takes real time).
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
    });
});

describe("heartbeat", () => {
    // A connection can look fine while the other device is gone: closed if no pong for too long.

    test("pings every 10 s and answers pings at once, without logging them, keeping the connection", async () => {
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const logCount = webrtc.logger.logs().length;
        await advanceTime(PING_INTERVAL - MARGIN);
        expect(pc.channel.pings).toBe(0);
        await advanceTime(MARGIN);
        expect(pc.channel.pings).toBe(1);
        await advanceTime(PING_INTERVAL);
        expect(pc.channel.pings).toBe(2);
        await advanceTime(4 * HEARTBEAT_TIMEOUT);
        expect(pc.channel.pings).toBeGreaterThan(10);
        expect.verifySteps([]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        // T2 pings: answered at once.
        pc.channel.receive({ type: "ping" });
        expect(pc.channel.sent.at(-1)).toEqual({ type: "pong" });
        // A ping every 10 s would drown the other logs.
        expect(webrtc.logger.logs().length).toBe(logCount);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("reconnects to a connected device that stops answering the pings", async () => {
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const oldPc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const { channel: oldChannel } = webrtc.peers.get(T2);
        // First ping answered, then silence while still connected.
        await advanceTime(PING_INTERVAL);
        expect(oldChannel.pings).toBe(1);
        oldChannel.answerPings = false;
        // 30 s after the last pong: closed, and shown as reconnecting.
        await advanceTime(HEARTBEAT_TIMEOUT - MARGIN);
        expect(oldPc.closed).toBe(false);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        await advanceTime(MARGIN);
        expect(oldPc.closed).toBe(true);
        expect(oldChannel.readyState).toBe("closed");
        expect(webrtc.peers.has(T2)).toBe(false);
        expect(webrtc.peerStates().get(T2)).toBe("reconnecting");
        expect(hasPeerLog(webrtc, T2, "closed: no heartbeat")).toBe(true);
        // 1 s later: a new offer.
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
        const pc = await acceptOffer(webrtc, T2);
        expect(pc).not.toBe(oldPc);
        // The new connection has its own heartbeat: the old one doesn't close it.
        await advanceTime(2 * HEARTBEAT_TIMEOUT);
        expect(pc.channel.pings).toBeGreaterThan(0);
        expect.verifySteps([]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("reconnects to a device disconnected for longer than the heartbeat timeout", async () => {
        // Longer than a hiccup: "failed" may come much later, or never.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const oldPc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        // No pong, disconnected 3 s after opening: restarts don't hit the heartbeat timeout.
        oldPc.channel.answerPings = false;
        const cut = 3000;
        await advanceTime(cut);
        oldPc.setConnectionState("disconnected");
        // 5 s later: restarted, and again every 5 s as T2 never answers.
        let restartTime = cut;
        let delay = RESTART_DELAY;
        while (restartTime + delay < HEARTBEAT_TIMEOUT) {
            await advanceTime(delay);
            restartTime += delay;
            await expect.waitForSteps([`offer to ${T2}`]);
            expect(lastSent("offer").restart).toBe(true);
            delay = RESTART_ANSWER_TIMEOUT;
        }
        // 30 s after the channel opened: closed.
        await advanceTime(HEARTBEAT_TIMEOUT - restartTime - MARGIN);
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
        const { configNetwork: webrtc } = await startDevice();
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
});

describe("degraded environments", () => {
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

    test("stops announcing itself again when it leaves", async () => {
        // E.g. the page is hidden while retrying: its id is dead.
        const { server } = setupWebrtc();
        const webrtc = await startWithFailedAnnounce(server);
        server.reachable = true;
        webrtc.stop("pagehide");
        await runAllTimers();
        expect.verifySteps([]);
    });

    test("doesn't announce itself nor connect after it leaves, until it comes back", async () => {
        // Its id is dead: the other devices must not connect to it.
        setupWebrtc();
        let reconnected = false;
        addBusServiceListeners(["BUS:RECONNECT", () => (reconnected = true)]);
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        webrtc.stop("pagehide");
        // Its page is shown, its websocket reconnects: no announce.
        await setPageVisibility("visible");
        await dropWebsocketBriefly();
        await waitUntil(() => reconnected);
        // An announce received before the page is frozen: no new connection.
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
        const { configNetwork: webrtc } = await startDevice();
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
});
