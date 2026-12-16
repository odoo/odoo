import { describe, expect, test } from "@odoo/hoot";
import { advanceTime } from "@odoo/hoot-mock";
import { runAllTimers, waitUntil } from "@odoo/hoot-dom";
import { makeServerError } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { addBusServiceListeners, lockWebsocketConnect } from "@bus/../tests/bus_test_helpers";
import { definePosModels } from "../data/generate_model_definitions";
import { setupPosEnv } from "../utils";
import { fakeCandidate, fakeSdp, sentCandidate } from "./webrtc_fakes";
import {
    ATTEMPT_TIMEOUT,
    HELLO,
    MARGIN,
    MAX_CANDIDATES,
    RETRY_DELAYS,
    T1,
    T2,
    acceptOffer,
    allSent,
    countErrors,
    hangWhenClosed,
    hasLog,
    holdLocalDescription,
    holdServer,
    lastSent,
    loggedErrors,
    offerMessage,
    receiveAnswer,
    receiveCandidates,
    receiveSignal,
    receiveSignals,
    setupWebrtc,
    startDevice,
} from "./webrtc_test_utils";

// Device under test: T1 (offers), or T2 with `setupWebrtc({ id: T2 })` (answers).

definePosModels();
describe.current.tags("desktop");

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

    test("announces itself once the server is reachable, if it couldn't when it started", async () => {
        // The websocket can't connect: don't wait for the bus (`startDevice`).
        const { server } = setupWebrtc();
        server.reachable = false;
        const unlockWebsocket = lockWebsocketConnect();
        const { configNetwork: webrtc } = await setupPosEnv();
        // The announce and its retries fail: only the websocket connection can announce it now.
        for (const delay of RETRY_DELAYS) {
            await waitUntil(() => hasLog(webrtc, `announcing again in ${delay / 1000} s`));
            await advanceTime(delay);
        }
        await waitUntil(() => hasLog(webrtc, "announce: gave up after 5 attempts"));
        // The server is back: the websocket connects, and T1 announces itself.
        server.reachable = true;
        unlockWebsocket();
        await runAllTimers();
        await expect.waitForSteps(["announce to all"]);
    });
});

describe("signaling races", () => {
    test("sends a single offer when both devices announce at once (smaller id)", async () => {
        // Both start at once: one offer only.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2's announce to all: T1 sends the offer.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const { pc } = webrtc.peers.get(T2);
        // T2's reply to T1's announce: ignored, no second offer.
        await receiveSignal(webrtc, { type: "announce", from: T2, to: T1 });
        await advanceTime(ATTEMPT_TIMEOUT - MARGIN);
        expect.verifySteps([]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        // T2 answers: connected.
        await acceptOffer(webrtc, T2);
        expect(webrtc.peers.size).toBe(1);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        expect(pc.channel.messages).toEqual([{ type: "log", text: HELLO }]);
        // Nothing else, ever.
        await runAllTimers();
        expect.verifySteps([]);
    });

    test("ignores the answer and the candidates of an attempt that was replaced", async () => {
        // Late answer and candidates of a replaced attempt: they describe the old connection.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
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
        const reason = `old attempt (${oldOffer.attempt}, current ${newOffer.attempt})`;
        await receiveAnswer(webrtc, oldOffer, "old answer");
        expect(hasLog(webrtc, `ignored answer: ${reason}`)).toBe(true);
        expect(pc.signalingState).toBe("have-local-offer");
        expect(pc.remoteDescription).toBe(null);
        // The answer to the second offer arrives: applied.
        await receiveAnswer(webrtc, newOffer, "new answer");
        await waitUntil(() => pc.signalingState === "stable");
        expect(pc.remoteDescription.sdp).toBe("new answer");
        // Candidates for the first attempt arrive: ignored.
        await receiveCandidates(webrtc, { from: T2, attempt: oldOffer.attempt, indexes: [1] });
        expect(hasLog(webrtc, `ignored candidates: ${reason}`)).toBe(true);
        // Candidates for the second attempt: added alone, in order.
        await receiveCandidates(webrtc, { from: T2, attempt: newOffer.attempt, indexes: [2, 3] });
        await waitUntil(() => pc.remoteCandidates.length === 2);
        expect(pc.remoteCandidates).toEqual([sentCandidate(2), sentCandidate(3)]);
        // Connected.
        pc.setConnectionState("connected");
        pc.channel.open();
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        expect(pc.channel.messages).toEqual([{ type: "log", text: HELLO }]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends no offer when the peer is closed while the offer is prepared", async () => {
        // E.g. the page is hidden while the offer is prepared.
        setupWebrtc();
        holdLocalDescription();
        const { configNetwork: webrtc } = await startDevice();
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

    test("sends no offer when the peer is closed right after the offer is ready", async () => {
        setupWebrtc();
        holdLocalDescription();
        const { configNetwork: webrtc } = await startDevice();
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
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 sends an offer: T2 prepares its answer.
        await receiveSignal(webrtc, offerMessage(webrtc, T1));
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
            const { configNetwork: webrtc } = await startDevice();
            await expect.waitForSteps(["announce to all"]);
            // Offer 1: T2 prepares its answer.
            await receiveSignal(webrtc, offerMessage(webrtc, T1, 1, { ufrag: "offer1" }));
            await waitUntil(() => webrtc.peers.get(T1)?.pc.releaseLocalDescription);
            const oldPc = webrtc.peers.get(T1).pc;
            const releaseOld = oldPc.releaseLocalDescription;
            // Offer 2, meanwhile: a new connection replaces the first one.
            await receiveSignal(webrtc, offerMessage(webrtc, T1, 2, { ufrag: "offer2" }));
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
            expect(pc.remoteDescription.sdp).toBe(fakeSdp("fake offer", "offer2"));
            expect(webrtc.peers.size).toBe(1);
            expect(loggedErrors(webrtc)).toEqual([]);
        });
    }

    test("ignores the second of two answers to the same offer received together, and a replayed answer", async () => {
        // E.g. a restart answered twice: applying the second would close the connection. Or the
        // server replays the answer after a websocket reconnection.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const offer = lastSent("offer");
        const { pc } = webrtc.peers.get(T2);
        // T2's answer arrives twice in one batch: the second is ignored.
        const answer = {
            type: "answer",
            from: T2,
            to: T1,
            attempt: offer.attempt,
            sdp: { type: "answer", sdp: fakeSdp("fake answer") },
        };
        await receiveSignals(webrtc, [answer, answer]);
        await waitUntil(() => pc.signalingState === "stable");
        expect(hasLog(webrtc, "ignored answer: already answered")).toBe(true);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        pc.setConnectionState("connected");
        pc.channel.open();
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        // The answer is replayed once connected: ignored.
        await receiveAnswer(webrtc, offer, "replayed answer");
        expect(hasLog(webrtc, "ignored answer: no offer pending (stable)")).toBe(true);
        expect(pc.remoteDescription.sdp).toBe(fakeSdp("fake answer"));
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        await runAllTimers();
        expect.verifySteps([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });
});

describe("lost signaling and timeouts", () => {
    test("retries when the connection is up but its data channel never opens (smaller id)", async () => {
        // Else connected without a channel: the announces of the other device are ignored, stuck.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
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
        expect(pc.channel.messages).toEqual([{ type: "log", text: HELLO }]);
        // No more retries.
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("asks for a new offer when the connection is up but its data channel never opens (bigger id)", async () => {
        // The channel of the other device never arrives: the attempt still times out.
        setupWebrtc({ id: T2 });
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, offerMessage(webrtc, T1));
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
        await receiveSignal(webrtc, offerMessage(webrtc, T1, 2));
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

    test("waits longer before each retry, gives up after 5 attempts, and ignores the late answer and candidates", async () => {
        // The offer or answer is lost (server restarted...), or the other device crashed: retry,
        // but don't send it offers forever.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: offer 1, not answered in time.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const offer = lastSent("offer");
        const { pc: oldPc } = webrtc.peers.get(T2);
        // No answer for 15 s: the attempt is closed.
        await advanceTime(ATTEMPT_TIMEOUT - MARGIN);
        expect(oldPc.closed).toBe(false);
        await advanceTime(MARGIN);
        expect(oldPc.closed).toBe(true);
        expect(webrtc.peers.has(T2)).toBe(false);
        // The late answer and candidates of offer 1: ignored.
        await receiveAnswer(webrtc, offer);
        expect(hasLog(webrtc, "ignored answer: no connection")).toBe(true);
        await receiveCandidates(webrtc, { from: T2, attempt: offer.attempt, indexes: [1] });
        expect(hasLog(webrtc, "ignored candidates: no connection")).toBe(true);
        expect(loggedErrors(webrtc)).toEqual([]);
        // Offer 2: 1 s after the timeout.
        await advanceTime(RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(lastSent("offer").attempt).toBe(offer.attempt + 1);
        // Offers 3 to 5: each one 15 s + 2, 4, 8 s after the previous one.
        for (const delay of RETRY_DELAYS.slice(1)) {
            await advanceTime(ATTEMPT_TIMEOUT + delay - MARGIN);
            expect.verifySteps([]);
            await advanceTime(MARGIN);
            await expect.waitForSteps([`offer to ${T2}`]);
        }
        // Offer 5 isn't answered either: T1 gives up.
        await runAllTimers();
        expect(hasLog(webrtc, "gave up after 5 attempts")).toBe(true);
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(0);
        // T2 announces itself to all again: T1 starts over, with the shortest delay.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`offer to ${T2}`]);
        // T2 answers it: connected.
        const pc = await acceptOffer(webrtc, T2);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        // No more retries.
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("replies to an announce with an announce, again when no offer comes, and gives up after 5 attempts", async () => {
        // The bigger id replies to the announce and waits for the offer, never sends one itself:
        // the reply can be lost too.
        setupWebrtc({ id: T2 });
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 announces itself: T2 replies (1) with an announce, not an offer, and gets no offer.
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await expect.waitForSteps([`announce to ${T1}`]);
        // Replies 2 to 5: each one 15 s + 1, 2, 4, 8 s after the previous one.
        for (const delay of RETRY_DELAYS) {
            await advanceTime(ATTEMPT_TIMEOUT + delay - MARGIN);
            expect.verifySteps([]);
            await advanceTime(MARGIN);
            await expect.waitForSteps([`announce to ${T1}`]);
        }
        // Then T2 gives up.
        await runAllTimers();
        expect.verifySteps([]);
        // T1 announces itself to all again: T2 starts over, with the shortest delay.
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await expect.waitForSteps([`announce to ${T1}`]);
        await advanceTime(ATTEMPT_TIMEOUT + RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`announce to ${T1}`]);
        // T1 sends its offer: T2 answers.
        await receiveSignal(webrtc, offerMessage(webrtc, T1));
        await expect.waitForSteps([`answer to ${T1}`]);
        // The channel created by T1 opens: connected.
        const channel = webrtc.peers.get(T1).pc.receiveChannel();
        expect(webrtc.peerStates().get(T1)).toBe("connected");
        expect(channel.messages).toEqual([{ type: "log", text: HELLO }]);
        // No more announces.
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.size).toBe(1);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("closes the connection when the answer can't be sent, lets the other device retry, and replies to its next announce", async () => {
        // The other device retries with a new offer: the bigger id doesn't ask for one. Else the
        // connection stays, and the next announce of the other device is ignored.
        const { server } = setupWebrtc({ id: T2 });
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 sends an offer: the answer can't be sent, the connection closes.
        server.error = makeServerError({ message: "Server error" });
        await receiveSignal(webrtc, offerMessage(webrtc, T1));
        await waitUntil(() => countErrors(webrtc, "Failed to send the answer") === 1);
        expect(loggedErrors(webrtc)).toEqual(["Failed to send the answer: Server error"]);
        expect(webrtc.peers.size).toBe(0);
        // No announce to T1, ever.
        server.error = null;
        await runAllTimers();
        expect.verifySteps([]);
        // T1 announces itself again: not ignored, T2 replies.
        await receiveSignal(webrtc, { type: "announce", from: T1 });
        await expect.waitForSteps([`announce to ${T1}`]);
    });
});

describe("candidates", () => {
    test("adds the candidates received while its answer is sent, and sends its own after it, with the number of the offer", async () => {
        // The other device's candidates can arrive before the answer request returns.
        const { server } = setupWebrtc({ id: T2 });
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T1 sends offer 3: T2's answer request is slow.
        const release = holdServer(server);
        await receiveSignal(webrtc, offerMessage(webrtc, T1, 3));
        await waitUntil(() => server.waiting === 1);
        // Meanwhile, T1's candidates arrive: added.
        const { pc } = webrtc.peers.get(T1);
        await receiveCandidates(webrtc, { from: T1, attempt: 3, indexes: [1] });
        await waitUntil(() => pc.remoteCandidates.length === 1);
        expect(pc.remoteCandidates).toEqual([sentCandidate(1)]);
        // And the browser finds a candidate.
        pc.emitCandidate(fakeCandidate(1));
        // The answer request returns: same connection, the candidate follows.
        release();
        await expect.waitForSteps([`answer to ${T1}`, `candidates to ${T1}`]);
        expect(webrtc.peers.get(T1).pc).toBe(pc);
        // A candidate found later is sent at once.
        pc.emitCandidate(fakeCandidate(2));
        await expect.waitForSteps([`candidates to ${T1}`]);
        expect(lastSent("answer")).toEqual({
            type: "answer",
            from: T2,
            to: T1,
            attempt: 3,
            sdp: { type: "answer", sdp: fakeSdp("fake answer") },
        });
        expect(allSent("candidates")).toEqual([
            { type: "candidates", from: T2, to: T1, attempt: 3, candidates: [sentCandidate(1)] },
            { type: "candidates", from: T2, to: T1, attempt: 3, candidates: [sentCandidate(2)] },
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends the candidates after the offer, at most 20 per message, then one at a time, missing fields as null", async () => {
        // Only sent once the server relayed the offer, so that it arrives first. The offer
        // doesn't wait for them: the browser may take seconds to find them all. The server
        // refuses bigger messages, and expects the 4 fields: an undefined one would be dropped.
        // The end of the gathering (null or empty candidate): nothing to send.
        const { server } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        // T2 announces itself: T1's offer request is slow.
        const release = holdServer(server);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await waitUntil(() => server.waiting === 1);
        // While the offer is sent: an empty candidate, then 25 candidates.
        const { pc } = webrtc.peers.get(T2);
        pc.emitCandidate(fakeCandidate(0, { candidate: "" }));
        const indexes = Array.from({ length: MAX_CANDIDATES + 5 }, (_, i) => i + 1);
        for (const index of indexes) {
            pc.emitCandidate(fakeCandidate(index));
        }
        // The offer request returns: the candidates follow in 2 messages, 20 then 5, in the
        // order found.
        release();
        await expect.waitForSteps([`offer to ${T2}`, `candidates to ${T2}`, `candidates to ${T2}`]);
        const { attempt, sdp } = lastSent("offer");
        expect(sdp).toEqual({ type: "offer", sdp: fakeSdp("fake offer") });
        const message = { type: "candidates", from: T1, to: T2, attempt };
        expect(allSent("candidates")).toEqual([
            {
                ...message,
                candidates: indexes.slice(0, MAX_CANDIDATES).map((index) => sentCandidate(index)),
            },
            {
                ...message,
                candidates: indexes.slice(MAX_CANDIDATES).map((index) => sentCandidate(index)),
            },
        ]);
        // After: the end of the gathering, then a late candidate without its optional fields,
        // sent at once, on its own.
        pc.emitCandidate(null);
        pc.emitCandidate(fakeCandidate(26, { sdpMid: undefined, usernameFragment: undefined }));
        await expect.waitForSteps([`candidates to ${T2}`]);
        expect(lastSent("candidates").candidates).toEqual([
            { ...sentCandidate(26), sdpMid: null, usernameFragment: null },
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends only the candidates of the new connection when the offer is replaced", async () => {
        // Candidates of a replaced attempt must not reach the other device.
        const { server } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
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
        await expect.waitForSteps([`offer to ${T2}`, `offer to ${T2}`, `candidates to ${T2}`]);
        const [, newOffer] = allSent("offer");
        expect(allSent("candidates")).toEqual([
            {
                type: "candidates",
                from: T1,
                to: T2,
                attempt: newOffer.attempt,
                candidates: [sentCandidate(2)],
            },
        ]);
    });

    test("doesn't send the candidates of an offer that failed, and sends those of the retry", async () => {
        const { server } = setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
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
        await expect.waitForSteps([`candidates to ${T2}`]);
        expect(allSent("candidates")).toEqual([
            {
                type: "candidates",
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
        const { configNetwork: webrtc } = await startDevice();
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
        await expect.waitForSteps([`candidates to ${T2}`]);
        expect(lastSent("candidates").candidates).toEqual([sentCandidate(2)]);
        await acceptOffer(webrtc, T2);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        await runAllTimers();
        expect.verifySteps([]);
    });

    test("keeps the connection and adds the other candidates when one is refused", async () => {
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps([`offer to ${T2}`]);
        const offer = lastSent("offer");
        const { pc } = webrtc.peers.get(T2);
        // The browser refuses the first candidate.
        patch(pc, {
            async addIceCandidate(candidate) {
                if (candidate.candidate === sentCandidate(1).candidate) {
                    throw new Error("invalid candidate");
                }
                return super.addIceCandidate(candidate);
            },
        });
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
        expect(pc.channel.messages).toEqual([{ type: "log", text: HELLO }]);
    });
});
