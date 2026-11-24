import { describe, expect, test } from "@odoo/hoot";
import { advanceTime } from "@odoo/hoot-mock";
import { runAllTimers, waitUntil } from "@odoo/hoot-dom";
import { makeServerError } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { addBusServiceListeners, lockWebsocketConnect } from "@bus/../tests/bus_test_helpers";
import { definePosModels } from "../data/generate_model_definitions";
import { setupPosEnv } from "../utils";
import { FakeRTCPeerConnection, fakeCandidate, fakeSdp, sentCandidate } from "./webrtc_fakes";
import {
    ATTEMPT_TIMEOUT,
    HELLO,
    MARGIN,
    RETRY_DELAYS,
    T1,
    T2,
    T3,
    acceptOffer,
    allSent,
    connectTo,
    countErrors,
    dropWebsocket,
    goOfflineThenOnline,
    hangWhenClosed,
    hasLog,
    holdLocalDescription,
    holdServer,
    lastSent,
    loggedErrors,
    receiveAnswer,
    receiveCandidates,
    receiveSignal,
    receiveSignals,
    setupWebrtc,
    startDevice,
} from "./webrtc_test_utils";

// Device under test: T1 (offers), or T2 with `setupWebrtc({ id: T2 })` (answers).

definePosModels();

describe("announcing again", () => {
    test("announces itself once when it starts", async () => {
        // The first connection of the websocket is not a reconnection.
        addBusServiceListeners(["BUS:CONNECT", () => expect.step("BUS:CONNECT")]);
        setupWebrtc();
        await setupPosEnv();
        await expect.waitForSteps(["announce to all", "BUS:CONNECT"], { ignoreOrder: true });
        // Nothing else, ever.
        await runAllTimers();
        expect.verifySteps([]);
    });

    test("announces itself again when the websocket reconnects", async () => {
        // E.g. the server restarted: the other devices may have missed it.
        setupWebrtc();
        await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await dropWebsocket();
        await expect.waitForSteps(["announce to all"]);
    });

    test("announces itself again when back online", async () => {
        // The bus restarts when back online: a new connection, not a reconnection.
        setupWebrtc();
        await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await goOfflineThenOnline();
        await expect.waitForSteps(["announce to all"]);
    });

    test("keeps its connections when the websocket reconnects", async () => {
        // The connections don't use the server: only the announces happen again.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        // T1's websocket reconnects: it announces itself again.
        await dropWebsocket();
        await expect.waitForSteps(["announce to all"]);
        // T2's too: its announce is ignored.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await runAllTimers();
        expect.verifySteps([]);
        // Same connection, still connected.
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
    });

    test("announces itself once the server is reachable, if it couldn't when it started", async () => {
        // The websocket can't connect: don't wait for the bus (`startDevice`).
        const { server } = setupWebrtc();
        server.reachable = false;
        const unlockWebsocket = lockWebsocketConnect();
        const { webrtc } = await setupPosEnv();
        // The announce and its retries fail: only the websocket connection can announce it now.
        for (const delay of RETRY_DELAYS) {
            await waitUntil(() => hasLog(webrtc, `announcing again in ${delay / 1000} s`));
            await advanceTime(delay);
        }
        await waitUntil(() => hasLog(webrtc, "announce: gave up after 5 attempts"));
        expect.verifySteps([]);
        // The server is back: the websocket connects, and T1 announces itself.
        server.reachable = true;
        unlockWebsocket();
        await runAllTimers();
        await expect.waitForSteps(["announce to all"]);
    });
});

describe("signaling races", () => {
    for (const replyFirst of [false, true]) {
        const order = replyFirst ? "reply first" : "announce first";
        test(`two devices announce at the same time: smaller id (${order})`, async () => {
            // Both start at once: one offer only, the reply may overtake the announce to all.
            setupWebrtc();
            const { webrtc } = await startDevice();
            await expect.waitForSteps(["announce to all"]);
            // T2's announce to all, and its reply to T1's announce.
            const announces = [
                { type: "announce", from: T2 },
                { type: "announce", from: T2, to: T1 },
            ];
            if (replyFirst) {
                announces.reverse();
            }
            // First announce: T1 sends the offer.
            await receiveSignal(webrtc, announces[0]);
            await expect.waitForSteps([`offer to ${T2}`]);
            const { pc } = webrtc.peers.get(T2);
            // Second announce: ignored, no second offer.
            await receiveSignal(webrtc, announces[1]);
            // Less than the time given to the answer.
            await advanceTime(1000);
            expect.verifySteps([]);
            expect(webrtc.peers.get(T2).pc).toBe(pc);
            expect(pc.closed).toBe(false);
            // T2 answers: connected.
            await receiveAnswer(webrtc, lastSent("offer"));
            await waitUntil(() => pc.signalingState === "stable");
            pc.setConnectionState("connected");
            pc.channel.open();
            expect(webrtc.peers.size).toBe(1);
            expect(webrtc.peerStates().get(T2)).toBe("connected");
            expect(pc.channel.messages).toEqual([{ type: "text", text: HELLO }]);
            // Nothing else, ever.
            await runAllTimers();
            expect.verifySteps([]);
        });
    }

    test("two devices announce at the same time: bigger id", async () => {
        // Replies to the smaller id's announce, never sends an offer itself.
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 announces itself: T2 replies with an announce, not an offer.
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await expect.waitForSteps([`announce to ${T1}`]);
        // T1 sends the offer: T2 answers.
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await expect.waitForSteps([`answer to ${T1}`]);
        // The channel created by T1 opens: connected.
        const { pc } = webrtc.peers.get(T1);
        const channel = pc.receiveChannel();
        expect(webrtc.peers.size).toBe(1);
        expect(webrtc.peerStates().get(T1)).toBe("connected");
        expect(channel.messages).toEqual([{ type: "text", text: HELLO }]);
        // Nothing else, ever.
        await runAllTimers();
        expect.verifySteps([]);
    });

    test("ignores the answer to an attempt that was replaced", async () => {
        // Late answer of a replaced attempt: it describes the old connection.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // First attempt: T2 announces itself, T1 sends an offer.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const oldOffer = lastSent("offer");
        // Second attempt, before any answer: a new offer.
        webrtc.connect(T2);
        await expect.waitForSteps([`offer to ${T2}`]);
        const newOffer = lastSent("offer");
        expect(newOffer.attempt).not.toBe(oldOffer.attempt);
        const { pc } = webrtc.peers.get(T2);
        // The answer to the first offer arrives: ignored.
        await receiveAnswer(webrtc, oldOffer, "old answer");
        // Less than the time given to the answer.
        await advanceTime(1000);
        expect(pc.signalingState).toBe("have-local-offer");
        expect(pc.remoteDescription).toBe(null);
        // The answer to the second offer arrives: applied, connected.
        await receiveAnswer(webrtc, newOffer, "new answer");
        await waitUntil(() => pc.signalingState === "stable");
        expect(pc.remoteDescription.sdp).toBe("new answer");
        pc.setConnectionState("connected");
        pc.channel.open();
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        expect(pc.channel.messages).toEqual([{ type: "text", text: HELLO }]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    for (const pending of ["reject", "hang"]) {
        test(`sends no offer when the peer is closed while the offer is prepared (pending operations ${pending} once closed)`, async () => {
            // E.g. the page is hidden while the offer is prepared.
            setupWebrtc();
            if (pending === "hang") {
                hangWhenClosed();
            }
            holdLocalDescription();
            const { webrtc } = await startDevice();
            await expect.waitForSteps(["announce to all"]);
            // T2 announces itself: T1 prepares its offer.
            await receiveSignal(webrtc, { type: "announce", from: T2 });
            await waitUntil(() => webrtc.peers.get(T2)?.pc.releaseLocalDescription);
            const { pc } = webrtc.peers.get(T2);
            // The page is hidden meanwhile: the connection closes.
            webrtc.stop("pagehide");
            // The offer would be ready: no offer, no error.
            pc.releaseLocalDescription();
            await runAllTimers();
            expect.verifySteps([]);
            expect(webrtc.peers.size).toBe(0);
            expect(loggedErrors(webrtc)).toEqual([]);
        });
    }

    for (const pending of ["reject", "hang"]) {
        test(`sends no answer when the peer is closed while the answer is prepared (pending operations ${pending} once closed)`, async () => {
            setupWebrtc({ id: T2 });
            if (pending === "hang") {
                hangWhenClosed();
            }
            holdLocalDescription();
            const { webrtc } = await startDevice();
            await expect.waitForSteps(["announce to all"]);
            // T1 sends an offer: T2 prepares its answer.
            await receiveSignal(webrtc, {
                type: "offer",
                from: T1,
                to: T2,
                attempt: 1,
                sdp: { type: "offer", sdp: "fake offer" },
            });
            await waitUntil(() => webrtc.peers.get(T1)?.pc.releaseLocalDescription);
            const { pc } = webrtc.peers.get(T1);
            // The page is hidden meanwhile: the connection closes.
            webrtc.stop("pagehide");
            // The answer would be ready: no answer, no error.
            pc.releaseLocalDescription();
            await runAllTimers();
            expect.verifySteps([]);
            expect(webrtc.peers.size).toBe(0);
            expect(loggedErrors(webrtc)).toEqual([]);
        });
    }

    test("sends no offer when the peer is closed right after the offer is ready", async () => {
        setupWebrtc();
        holdLocalDescription();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: T1 prepares its offer.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await waitUntil(() => webrtc.peers.get(T2)?.pc.releaseLocalDescription);
        const { pc } = webrtc.peers.get(T2);
        // The page is hidden once the offer is ready, before it is sent.
        pc.onLocalDescriptionSet = () => webrtc.stop("pagehide");
        pc.releaseLocalDescription();
        await runAllTimers();
        expect.verifySteps([]);
        expect(pc.closed).toBe(true);
        expect(webrtc.peers.size).toBe(0);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends no answer when the peer is closed right after the answer is ready", async () => {
        setupWebrtc({ id: T2 });
        holdLocalDescription();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 sends an offer: T2 prepares its answer.
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            attempt: 1,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await waitUntil(() => webrtc.peers.get(T1)?.pc.releaseLocalDescription);
        const { pc } = webrtc.peers.get(T1);
        // The page is hidden once the answer is ready, before it is sent.
        pc.onLocalDescriptionSet = () => webrtc.stop("pagehide");
        pc.releaseLocalDescription();
        await runAllTimers();
        expect.verifySteps([]);
        expect(pc.closed).toBe(true);
        expect(webrtc.peers.size).toBe(0);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    for (const pending of ["reject", "hang"]) {
        test(`answers only the last of two offers received back to back (pending operations ${pending} once closed)`, async () => {
            // The second offer replaces the first while its answer is prepared: never sent.
            setupWebrtc({ id: T2 });
            if (pending === "hang") {
                hangWhenClosed();
            }
            holdLocalDescription();
            const { webrtc } = await startDevice();
            await expect.waitForSteps(["announce to all"]);
            const offer = (attempt) => ({
                type: "offer",
                from: T1,
                to: T2,
                attempt,
                sdp: { type: "offer", sdp: `offer ${attempt}` },
            });
            // Offer 1: T2 prepares its answer.
            await receiveSignal(webrtc, offer(1));
            await waitUntil(() => webrtc.peers.get(T1)?.pc.releaseLocalDescription);
            const oldPc = webrtc.peers.get(T1).pc;
            const releaseOld = oldPc.releaseLocalDescription;
            // Offer 2, meanwhile: a new connection replaces the first one.
            await receiveSignal(webrtc, offer(2));
            await waitUntil(() => webrtc.peers.get(T1)?.pc.releaseLocalDescription);
            const { pc } = webrtc.peers.get(T1);
            expect(pc).not.toBe(oldPc);
            expect(oldPc.closed).toBe(true);
            // Both answers would be ready: a single answer, to offer 2.
            releaseOld();
            pc.releaseLocalDescription();
            await expect.waitForSteps([`answer to ${T1}`]);
            pc.receiveChannel();
            await runAllTimers();
            expect.verifySteps([]);
            expect(lastSent("answer").attempt).toBe(2);
            expect(pc.remoteDescription.sdp).toBe("offer 2");
            expect(webrtc.peers.size).toBe(1);
            expect(loggedErrors(webrtc)).toEqual([]);
        });
    }

    test("ignores a second answer to the same offer", async () => {
        // E.g. the server replays the answer after a websocket reconnection.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        await receiveAnswer(webrtc, lastSent("offer"), "second answer");
        const reason = "no offer pending (stable)";
        expect(hasLog(webrtc, `ignored answer from ${T2}: ${reason}`)).toBe(true);
        expect(pc.remoteDescription.sdp).toBe(fakeSdp("fake answer"));
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        await runAllTimers();
        expect.verifySteps([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("ignores the second of two answers to the same offer received together", async () => {
        // E.g. a restart answered twice: applying the second would close the connection.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const offer = lastSent("offer");
        const { pc } = webrtc.peers.get(T2);
        const answer = {
            type: "answer",
            from: T2,
            to: T1,
            attempt: offer.attempt,
            sdp: { type: "answer", sdp: fakeSdp("fake answer") },
        };
        await receiveSignals(webrtc, [answer, answer]);
        await waitUntil(() => pc.signalingState === "stable");
        expect(hasLog(webrtc, `ignored answer from ${T2}: already answered`)).toBe(true);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        pc.setConnectionState("connected");
        pc.channel.open();
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        await runAllTimers();
        expect.verifySteps([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });
});

describe("lost signaling and timeouts", () => {
    test("retries when the answer never comes back", async () => {
        // The offer or answer is lost (server restarted, websocket reconnecting...).
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: T1 sends an offer, never answered.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const { pc: oldPc } = webrtc.peers.get(T2);
        // No answer for 15 s: the attempt is closed.
        await advanceTime(ATTEMPT_TIMEOUT - MARGIN);
        expect(oldPc.closed).toBe(false);
        await advanceTime(MARGIN);
        expect(oldPc.closed).toBe(true);
        expect(webrtc.peers.has(T2)).toBe(false);
        // 1 s later: a new offer.
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
        // T2 answers it: connected.
        const { pc } = webrtc.peers.get(T2);
        await receiveAnswer(webrtc, lastSent("offer"));
        await waitUntil(() => pc.signalingState === "stable");
        pc.setConnectionState("connected");
        pc.channel.open();
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        // No more retries.
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("retries when the connection is up but its data channel never opens (smaller id)", async () => {
        // Else connected without a channel: the announces of the other device are ignored, stuck.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const { pc: oldPc } = webrtc.peers.get(T2);
        await receiveAnswer(webrtc, lastSent("offer"));
        await waitUntil(() => oldPc.signalingState === "stable");
        oldPc.setConnectionState("connected");
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        // The channel never opens: 15 s after the answer, the attempt is closed.
        await advanceTime(ATTEMPT_TIMEOUT - MARGIN);
        expect(oldPc.closed).toBe(false);
        await advanceTime(MARGIN);
        expect(oldPc.closed).toBe(true);
        expect(webrtc.peers.has(T2)).toBe(false);
        // 1 s later: a new offer, and this time the channel opens.
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
        const pc = await acceptOffer(webrtc, T2);
        expect(pc).not.toBe(oldPc);
        expect(pc.channel.messages).toEqual([{ type: "text", text: HELLO }]);
        // No more retries.
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("asks for a new offer when the connection is up but its data channel never opens (bigger id)", async () => {
        // The channel of the other device never arrives: the attempt still times out.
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
        await receiveSignal(webrtc, offer(1));
        await expect.waitForSteps([`answer to ${T1}`]);
        const { pc: oldPc } = webrtc.peers.get(T1);
        oldPc.setConnectionState("connected");
        expect(webrtc.peerStates().get(T1)).toBe("connected");
        // No channel: 15 s after the answer, the attempt is closed.
        await advanceTime(ATTEMPT_TIMEOUT - MARGIN);
        expect(oldPc.closed).toBe(false);
        await advanceTime(MARGIN);
        expect(oldPc.closed).toBe(true);
        expect(webrtc.peers.has(T1)).toBe(false);
        // 1 s later: an announce to T1, not an offer.
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`announce to ${T1}`]);
        // T1 sends a new offer: the channel arrives this time.
        await receiveSignal(webrtc, offer(2));
        await expect.waitForSteps([`answer to ${T1}`]);
        const { pc } = webrtc.peers.get(T1);
        expect(pc).not.toBe(oldPc);
        pc.receiveChannel();
        expect(webrtc.peerStates().get(T1)).toBe("connected");
        // No more announces.
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.get(T1).pc).toBe(pc);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("ignores an answer that comes after its attempt timed out", async () => {
        // The answer took more than 15 s: its connection is closed, the retry goes on.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const offer = lastSent("offer");
        const { pc } = webrtc.peers.get(T2);
        await advanceTime(ATTEMPT_TIMEOUT);
        expect(pc.closed).toBe(true);
        // The late answer: ignored.
        await receiveAnswer(webrtc, offer);
        expect(hasLog(webrtc, `ignored answer from ${T2}: no connection`)).toBe(true);
        expect(pc.remoteDescription).toBe(null);
        expect(loggedErrors(webrtc)).toEqual([]);
        // 1 s after the timeout: a new offer.
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(lastSent("offer").attempt).toBe(offer.attempt + 1);
    });

    test("waits longer before each retry, and gives up after 5 attempts", async () => {
        // E.g. the other device crashed: don't send it offers forever.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: offer 1, never answered.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        // Offers 2 to 5: each one 15 s + 1, 2, 4, 8 s after the previous one.
        for (const delay of RETRY_DELAYS) {
            await advanceTime(ATTEMPT_TIMEOUT + delay - MARGIN);
            expect.verifySteps([]);
            await advanceTime(MARGIN);
            await expect.waitForSteps([`offer to ${T2}`]);
        }
        // Offer 5 isn't answered either: T1 gives up.
        await advanceTime(ATTEMPT_TIMEOUT);
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(0);
        // T2 announces itself again: T1 tries again.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
    });

    test("announces itself again when its reply to an announce gets no offer", async () => {
        // The bigger id replies to the announce and waits for the offer: the reply can be lost too.
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 announces itself: T2 replies, and gets no offer.
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await expect.waitForSteps([`announce to ${T1}`]);
        // 15 s + 1 s later: T2 replies again.
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`announce to ${T1}`]);
        // T1 sends its offer: T2 answers.
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            attempt: 1,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await expect.waitForSteps([`answer to ${T1}`]);
        webrtc.peers.get(T1).pc.receiveChannel();
        // No more announces.
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(1);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("stops announcing itself to a device that never sends an offer", async () => {
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 announces itself: T2 replies (1), and gets no offer.
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await expect.waitForSteps([`announce to ${T1}`]);
        // Replies 2 to 5: each one 15 s + 1, 2, 4, 8 s after the previous one.
        for (const delay of RETRY_DELAYS) {
            await advanceTime(ATTEMPT_TIMEOUT + delay);
            await expect.waitForSteps([`announce to ${T1}`]);
        }
        // Then T2 gives up.
        await runAllTimers();
        expect.verifySteps([]);
    });

    test("closes the connection and retries when the answer can't be applied", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: T1 sends an offer.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        // T2's answer is invalid: error logged, the connection closes.
        const { pc: oldPc } = webrtc.peers.get(T2);
        oldPc.setRemoteDescription = async () => {
            throw new Error("invalid answer");
        };
        await receiveAnswer(webrtc, lastSent("offer"));
        await waitUntil(() => oldPc.closed);
        expect(webrtc.peers.has(T2)).toBe(false);
        expect(loggedErrors(webrtc)).toEqual(["Failed to apply the answer: invalid answer"]);
        // 1 s later: a new offer.
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
        // T2 answers it: connected.
        const { pc } = webrtc.peers.get(T2);
        await receiveAnswer(webrtc, lastSent("offer"));
        await waitUntil(() => pc.signalingState === "stable");
        pc.setConnectionState("connected");
        expect(webrtc.peerStates().get(T2)).toBe("connected");
    });

    test("closes the connection when the offer can't be applied", async () => {
        // Else the connection stays, and the next announce of the other device is ignored.
        setupWebrtc({ id: T2 });
        // Every offer is invalid.
        patch(FakeRTCPeerConnection.prototype, {
            async setRemoteDescription() {
                throw new Error("invalid offer");
            },
        });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 sends an offer: error logged, no answer, the connection closes.
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            attempt: 1,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await waitUntil(() => loggedErrors(webrtc).length);
        expect(loggedErrors(webrtc)).toEqual(["Failed to send the answer: invalid offer"]);
        expect(webrtc.peers.size).toBe(0);
        // T1 announces itself again: not ignored, T2 replies.
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await expect.waitForSteps([`announce to ${T1}`]);
    });

    test("closes the connection when the answer can't be sent, and lets the other device retry", async () => {
        // The other device retries with a new offer: the bigger id doesn't ask for one.
        const { server } = setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        server.error = makeServerError({ message: "Server error" });
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            attempt: 1,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await waitUntil(() => countErrors(webrtc, "Failed to send the answer") === 1);
        expect(webrtc.peers.size).toBe(0);
        // No announce to T1, ever.
        server.error = null;
        await runAllTimers();
        expect.verifySteps([]);
    });
});

describe("candidates", () => {
    test("sends the offer without waiting for the candidates", async () => {
        // Sent as found: the browser may take seconds to find them all.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: T1 sends its offer at once.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(lastSent("offer").sdp).toEqual({ type: "offer", sdp: fakeSdp("fake offer") });
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends the answer without waiting for the candidates", async () => {
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 sends an offer: T2 answers at once.
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            attempt: 1,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await expect.waitForSteps([`answer to ${T1}`]);
        expect(lastSent("answer")).toEqual({
            type: "answer",
            from: T2,
            to: T1,
            attempt: 1,
            sdp: { type: "answer", sdp: fakeSdp("fake answer") },
        });
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends the candidates found before the offer is sent in one message, after it", async () => {
        // Only sent once the server relayed the offer, so that it arrives first.
        const { server } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: T1's offer request is slow.
        const release = holdServer(server);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await waitUntil(() => server.waiting === 1);
        // Meanwhile, the browser finds 2 candidates.
        const { pc } = webrtc.peers.get(T2);
        pc.emitCandidate(fakeCandidate(1));
        pc.emitCandidate(fakeCandidate(2));
        // The offer request returns: the 2 candidates follow, together.
        release();
        await expect.waitForSteps([`offer to ${T2}`, `candidate to ${T2}`]);
        expect(lastSent("candidate")).toEqual({
            type: "candidate",
            from: T1,
            to: T2,
            attempt: lastSent("offer").attempt,
            candidates: [sentCandidate(1), sentCandidate(2)],
        });
        // Logged once the request returns, after the step of the server.
        const text = `sent 2 candidate(s) to ${T2}`;
        await waitUntil(() => hasLog(webrtc, text));
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends each candidate found after the offer at once", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: T1 sends its offer, no candidate found yet.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const { pc } = webrtc.peers.get(T2);
        // Each candidate found is sent on its own.
        pc.emitCandidate(fakeCandidate(1));
        await expect.waitForSteps([`candidate to ${T2}`]);
        pc.emitCandidate(fakeCandidate(2));
        await expect.waitForSteps([`candidate to ${T2}`]);
        expect(allSent("candidate").map((message) => message.candidates)).toEqual([
            [sentCandidate(1)],
            [sentCandidate(2)],
        ]);
        expect(lastSent("candidate").attempt).toBe(lastSent("offer").attempt);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends the candidates after the answer, with the number of the offer", async () => {
        const { server } = setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 sends offer 3: T2's answer request is slow.
        const release = holdServer(server);
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            attempt: 3,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await waitUntil(() => server.waiting === 1);
        // Meanwhile, the browser finds a candidate.
        const { pc } = webrtc.peers.get(T1);
        pc.emitCandidate(fakeCandidate(1));
        // The answer request returns: the candidate follows.
        release();
        await expect.waitForSteps([`answer to ${T1}`, `candidate to ${T1}`]);
        // A candidate found later is sent at once.
        pc.emitCandidate(fakeCandidate(2));
        await expect.waitForSteps([`candidate to ${T1}`]);
        expect(allSent("candidate")).toEqual([
            { type: "candidate", from: T2, to: T1, attempt: 3, candidates: [sentCandidate(1)] },
            { type: "candidate", from: T2, to: T1, attempt: 3, candidates: [sentCandidate(2)] },
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends at most 20 candidates per message", async () => {
        // The server refuses bigger messages.
        const { server } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const release = holdServer(server);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await waitUntil(() => server.waiting === 1);
        // 25 candidates found while the offer is sent.
        const { pc } = webrtc.peers.get(T2);
        const indexes = Array.from({ length: 25 }, (_, i) => i + 1);
        for (const index of indexes) {
            pc.emitCandidate(fakeCandidate(index));
        }
        // Sent in 2 messages: 20, then 5, in the order found.
        release();
        await expect.waitForSteps([`offer to ${T2}`, `candidate to ${T2}`, `candidate to ${T2}`]);
        expect(allSent("candidate").map((message) => message.candidates)).toEqual([
            indexes.slice(0, 20).map((index) => sentCandidate(index)),
            indexes.slice(20).map((index) => sentCandidate(index)),
        ]);
    });

    test("doesn't send the end of the candidates", async () => {
        // End of gathering (null or empty candidate): nothing to send.
        const { server } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const release = holdServer(server);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await waitUntil(() => server.waiting === 1);
        // While the offer is sent: an empty candidate, then a real one.
        const { pc } = webrtc.peers.get(T2);
        pc.emitCandidate(fakeCandidate(1, { candidate: "" }));
        pc.emitCandidate(fakeCandidate(2));
        release();
        await expect.waitForSteps([`offer to ${T2}`, `candidate to ${T2}`]);
        // After: the end of the gathering, then a late candidate.
        pc.emitCandidate(null);
        pc.emitCandidate(fakeCandidate(3));
        await expect.waitForSteps([`candidate to ${T2}`]);
        expect(allSent("candidate").map((message) => message.candidates)).toEqual([
            [sentCandidate(2)],
            [sentCandidate(3)],
        ]);
    });

    test("sends the missing fields of a candidate as null", async () => {
        // The server expects the 4 fields: an undefined one would be dropped.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const { pc } = webrtc.peers.get(T2);
        pc.emitCandidate(fakeCandidate(1, { sdpMid: undefined, usernameFragment: undefined }));
        await expect.waitForSteps([`candidate to ${T2}`]);
        expect(lastSent("candidate").candidates).toEqual([
            { ...sentCandidate(1), sdpMid: null, usernameFragment: null },
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("doesn't send the candidates of a connection closed while its offer is sent", async () => {
        // E.g. the page is hidden while the offer request runs.
        const { server } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const release = holdServer(server);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await waitUntil(() => server.waiting === 1);
        // A candidate is found, then the page is hidden: the connection closes.
        webrtc.peers.get(T2).pc.emitCandidate(fakeCandidate(1));
        webrtc.stop("pagehide");
        // The offer request returns: the candidate isn't sent.
        release();
        await expect.waitForSteps([`offer to ${T2}`]);
        await waitUntil(() => hasLog(webrtc, `sent offer to ${T2}`));
        await runAllTimers();
        expect.verifySteps([]);
        expect(allSent("candidate")).toEqual([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends only the candidates of the new connection when the offer is replaced", async () => {
        // Candidates of a replaced attempt must not reach the other device.
        const { server } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const release = holdServer(server);
        // First attempt: its offer request runs, a candidate is found.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await waitUntil(() => server.waiting === 1);
        webrtc.peers.get(T2).pc.emitCandidate(fakeCandidate(1));
        // Second attempt meanwhile: its offer request runs, a candidate is found.
        webrtc.connect(T2);
        await waitUntil(() => server.waiting === 2);
        webrtc.peers.get(T2).pc.emitCandidate(fakeCandidate(2));
        // Both requests return: only the candidate of the second attempt is sent.
        release();
        await expect.waitForSteps([`offer to ${T2}`, `offer to ${T2}`, `candidate to ${T2}`]);
        const [, newOffer] = allSent("offer");
        expect(allSent("candidate")).toEqual([
            {
                type: "candidate",
                from: T1,
                to: T2,
                attempt: newOffer.attempt,
                candidates: [sentCandidate(2)],
            },
        ]);
    });

    test("doesn't send the candidates of an offer that failed, and sends those of the retry", async () => {
        const { server } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const release = holdServer(server);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await waitUntil(() => server.waiting === 1);
        // A candidate is found while the offer request runs, then it fails.
        webrtc.peers.get(T2).pc.emitCandidate(fakeCandidate(1));
        server.error = makeServerError({ message: "Server error" });
        release();
        await waitUntil(() => loggedErrors(webrtc).length);
        expect(loggedErrors(webrtc)).toEqual(["Failed to send the offer: Server error"]);
        // 1 s later, the retry: a new offer, with its own candidates only.
        server.error = null;
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
        webrtc.peers.get(T2).pc.emitCandidate(fakeCandidate(2));
        await expect.waitForSteps([`candidate to ${T2}`]);
        expect(allSent("candidate")).toEqual([
            {
                type: "candidate",
                from: T1,
                to: T2,
                attempt: lastSent("offer").attempt,
                candidates: [sentCandidate(2)],
            },
        ]);
    });

    test("keeps the connection when candidates can't be sent", async () => {
        // The other candidates may be enough; if not, the attempt times out.
        const { server } = setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const { pc } = webrtc.peers.get(T2);
        // The request of a candidate fails: only logged.
        server.error = makeServerError({ message: "Server error" });
        pc.emitCandidate(fakeCandidate(1));
        await waitUntil(() => loggedErrors(webrtc).length);
        expect(loggedErrors(webrtc)).toEqual(["Failed to send candidates: Server error"]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(webrtc.peerStates().get(T2)).not.toBe("reconnecting");
        // The next candidate is sent, and the answer still connects.
        server.error = null;
        pc.emitCandidate(fakeCandidate(2));
        await expect.waitForSteps([`candidate to ${T2}`]);
        expect(lastSent("candidate").candidates).toEqual([sentCandidate(2)]);
        await acceptOffer(webrtc, T2);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        await runAllTimers();
        expect.verifySteps([]);
    });

    test("adds the candidates of the other device to the current connection", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 sends its offer, T2 answers, then sends its candidates.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const offer = lastSent("offer");
        const { pc } = webrtc.peers.get(T2);
        await receiveAnswer(webrtc, offer);
        await waitUntil(() => pc.signalingState === "stable");
        await receiveCandidates(webrtc, { from: T2, attempt: offer.attempt, indexes: [1, 2] });
        // Added in order.
        await waitUntil(() => pc.remoteCandidates.length === 2);
        expect(pc.remoteCandidates).toEqual([sentCandidate(1), sentCandidate(2)]);
        expect(hasLog(webrtc, `received 2 candidate(s) from ${T2}`)).toBe(true);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("adds the candidates of the offer while its answer is sent", async () => {
        // The other device's candidates can arrive before the answer request returns.
        const { server } = setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const release = holdServer(server);
        await receiveSignal(webrtc, {
            type: "offer",
            from: T1,
            to: T2,
            attempt: 1,
            sdp: { type: "offer", sdp: "fake offer" },
        });
        await waitUntil(() => server.waiting === 1);
        // T1's candidates arrive while the answer request runs: added.
        const { pc } = webrtc.peers.get(T1);
        await receiveCandidates(webrtc, { from: T1, attempt: 1, indexes: [1] });
        await waitUntil(() => pc.remoteCandidates.length === 1);
        expect(pc.remoteCandidates).toEqual([sentCandidate(1)]);
        // The answer request returns: same connection.
        release();
        await expect.waitForSteps([`answer to ${T1}`]);
        expect(webrtc.peers.get(T1).pc).toBe(pc);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("ignores the candidates of an attempt that was replaced", async () => {
        // E.g. late candidates of a timed out attempt.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const oldOffer = lastSent("offer");
        // A new attempt replaces it.
        webrtc.connect(T2);
        await expect.waitForSteps([`offer to ${T2}`]);
        const newOffer = lastSent("offer");
        const { pc } = webrtc.peers.get(T2);
        // T2 answers the new offer: its candidates follow the answer.
        await receiveAnswer(webrtc, newOffer);
        await waitUntil(() => pc.signalingState === "stable");
        // Candidates for the first attempt arrive: ignored.
        await receiveCandidates(webrtc, { from: T2, attempt: oldOffer.attempt, indexes: [1] });
        const reason = `old attempt (${oldOffer.attempt}, current ${newOffer.attempt})`;
        expect(hasLog(webrtc, `ignored candidates from ${T2}: ${reason}`)).toBe(true);
        // Candidates for the current attempt: added, alone.
        await receiveCandidates(webrtc, { from: T2, attempt: newOffer.attempt, indexes: [2] });
        await waitUntil(() => pc.remoteCandidates.length);
        expect(pc.remoteCandidates).toEqual([sentCandidate(2)]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("ignores the candidates of a device it has no connection with", async () => {
        // E.g. late candidates once the connection was closed.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveCandidates(webrtc, { from: T3, attempt: 1, indexes: [1] });
        expect(hasLog(webrtc, `ignored candidates from ${T3}: no connection`)).toBe(true);
        expect(webrtc.peers.has(T3)).toBe(false);
        expect(webrtc.peerStates().has(T3)).toBe(false);
        await runAllTimers();
        expect.verifySteps([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("keeps the connection and adds the other candidates when one is refused", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const offer = lastSent("offer");
        const { pc } = webrtc.peers.get(T2);
        // The browser refuses the first candidate.
        const addIceCandidate = pc.addIceCandidate;
        pc.addIceCandidate = async (candidate) => {
            if (candidate.candidate === sentCandidate(1).candidate) {
                throw new Error("invalid candidate");
            }
            return addIceCandidate.call(pc, candidate);
        };
        await receiveAnswer(webrtc, offer);
        await waitUntil(() => pc.signalingState === "stable");
        await receiveCandidates(webrtc, { from: T2, attempt: offer.attempt, indexes: [1, 2] });
        // Logged, the second one is added, and the connection still opens.
        await waitUntil(() => loggedErrors(webrtc).length && pc.remoteCandidates.length);
        expect(loggedErrors(webrtc)).toEqual(["Failed to add a candidate: invalid candidate"]);
        expect(pc.remoteCandidates).toEqual([sentCandidate(2)]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        pc.setConnectionState("connected");
        pc.channel.open();
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        expect(pc.channel.messages).toEqual([{ type: "text", text: HELLO }]);
    });
});
