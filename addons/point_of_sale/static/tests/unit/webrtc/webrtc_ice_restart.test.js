import { describe, expect, test } from "@odoo/hoot";
import { advanceTime } from "@odoo/hoot-mock";
import { runAllTimers, waitUntil } from "@odoo/hoot-dom";
import { makeServerError } from "@web/../tests/web_test_helpers";
import { definePosModels } from "../data/generate_model_definitions";
import { fakeCandidate, fakeSdp, sentCandidate } from "./webrtc_fakes";
import {
    ATTEMPT_TIMEOUT,
    HEARTBEAT_TIMEOUT,
    HELLO,
    MARGIN,
    RESTART_DELAY,
    RETRY_DELAYS,
    T1,
    T2,
    acceptOffer,
    acceptRestart,
    allSent,
    connectFrom,
    connectTo,
    countErrors,
    dropWebsocket,
    dropWebsocketBriefly,
    hangWhenClosed,
    hasLog,
    holdCreateAnswer,
    holdLocalDescription,
    holdServer,
    lastSent,
    loggedErrors,
    receiveAnswer,
    receiveCandidates,
    receiveRestartOffer,
    receiveSignal,
    receiveSignals,
    restartOfferMessage,
    setupWebrtc,
    startDevice,
} from "./webrtc_test_utils";

// Device under test: T1 (offers), or T2 with `setupWebrtc({ id: T2 })` (answers).

definePosModels();

describe("network hiccup", () => {
    // Short network cut: disconnected, then connected again on its own before a restart.
    const HICCUP = 3000;

    for (const id of [T1, T2]) {
        const side = id === T1 ? "smaller id" : "bigger id";
        const peerId = id === T1 ? T2 : T1;
        test(`keeps the connection through a short network hiccup (${side})`, async () => {
            setupWebrtc({ id });
            const { webrtc } = await startDevice();
            const pc =
                id === T1 ? await connectTo(webrtc, peerId) : await connectFrom(webrtc, peerId);
            const sent = id === T1 ? `offer to ${peerId}` : `answer to ${peerId}`;
            await expect.waitForSteps(["announce to all", sent]);
            // Network cut: pings unanswered, the connection is kept, shown as disconnected.
            const { channel } = webrtc.peers.get(peerId);
            channel.answerPings = false;
            pc.setConnectionState("disconnected");
            await advanceTime(HICCUP);
            expect.verifySteps([]);
            expect(webrtc.peers.get(peerId).pc).toBe(pc);
            expect(pc.closed).toBe(false);
            expect(webrtc.peerStates().get(peerId)).toBe("disconnected");
            // The network is back: same connection, connected again.
            channel.answerPings = true;
            pc.setConnectionState("connected");
            expect(webrtc.peerStates().get(peerId)).toBe("connected");
            // Nothing else, ever.
            await runAllTimers();
            expect.verifySteps([]);
            expect(webrtc.peers.get(peerId).pc).toBe(pc);
            expect(pc.closed).toBe(false);
            expect(loggedErrors(webrtc)).toEqual([]);
        });
    }

    test("keeps sending messages while disconnected", async () => {
        // The channel stays open: the browser delivers the messages once the network is back.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const { channel } = webrtc.peers.get(T2);
        pc.setConnectionState("disconnected");
        webrtc.broadcast({ type: "text", text: "Hi" });
        expect(channel.messages).toEqual([
            { type: "text", text: HELLO },
            { type: "text", text: "Hi" },
        ]);
        // Network back: the channel didn't reopen, nothing sent again.
        pc.setConnectionState("connected");
        await runAllTimers();
        expect(channel.messages).toEqual([
            { type: "text", text: HELLO },
            { type: "text", text: "Hi" },
        ]);
        expect.verifySteps([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });
});

describe("ICE restart", () => {
    // Disconnected for long: the smaller id restarts ICE, keeping the connection and its channel.

    test("restarts the connection after 5 s disconnected", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const { channel } = webrtc.peers.get(T2);
        pc.setConnectionState("disconnected");
        await advanceTime(RESTART_DELAY - MARGIN);
        expect.verifySteps([]);
        // 5 s later: a restart offer on the same connection, with a new attempt.
        await advanceTime(MARGIN);
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(lastSent("offer")).toEqual({
            type: "offer",
            from: T1,
            to: T2,
            attempt: 2,
            restart: true,
            sdp: { type: "offer", sdp: fakeSdp("fake restart offer", "ufrag-2") },
        });
        expect(pc.iceRestarts).toBe(1);
        expect(pc.closed).toBe(false);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(webrtc.peers.get(T2).channel).toBe(channel);
        // T2 answers it: connected again, the channel didn't open again.
        await acceptRestart(webrtc, T2);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(webrtc.peers.get(T2).channel).toBe(channel);
        expect(channel.readyState).toBe("open");
        expect(channel.messages).toEqual([{ type: "text", text: HELLO }]);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        // Nothing else, ever.
        await runAllTimers();
        expect.verifySteps([]);
        expect(pc.iceRestarts).toBe(1);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    for (const via of [[], ["connecting"]]) {
        const how = via.length ? ", connecting again first" : "";
        test(`restarts the connection at once when it fails${how}`, async () => {
            // Failed: restart at once. Some browsers report "connecting" during the restart.
            setupWebrtc();
            const { webrtc } = await startDevice();
            const pc = await connectTo(webrtc, T2);
            await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
            const { channel } = webrtc.peers.get(T2);
            pc.setConnectionState("failed");
            await expect.waitForSteps([`offer to ${T2}`]);
            expect(lastSent("offer")).toMatchObject({ attempt: 2, restart: true });
            expect(pc.iceRestarts).toBe(1);
            expect(pc.closed).toBe(false);
            expect(webrtc.peers.get(T2).pc).toBe(pc);
            // T2 answers it: connected again on the same connection and channel.
            await acceptRestart(webrtc, T2, { via });
            expect(webrtc.peers.get(T2).channel).toBe(channel);
            expect(channel.messages).toEqual([{ type: "text", text: HELLO }]);
            expect(webrtc.peerStates().get(T2)).toBe("connected");
            await runAllTimers();
            expect.verifySteps([]);
            expect(webrtc.peers.get(T2).pc).toBe(pc);
            expect(loggedErrors(webrtc)).toEqual([]);
        });
    }

    test("doesn't restart a connection disconnected again after it came back", async () => {
        // Two short hiccups in a row: the 5 s count from the last one.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.setConnectionState("disconnected");
        await advanceTime(RESTART_DELAY - 2 * MARGIN);
        pc.setConnectionState("connected");
        pc.setConnectionState("disconnected");
        await advanceTime(RESTART_DELAY - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(pc.iceRestarts).toBe(1);
    });

    test("rebuilds a connection that fails before it was ever connected", async () => {
        // Nothing to keep: the restart is only for a connection that worked.
        setupWebrtc();
        const { webrtc } = await startDevice();
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const { pc: oldPc } = webrtc.peers.get(T2);
        await receiveAnswer(webrtc, lastSent("offer"));
        await waitUntil(() => oldPc.signalingState === "stable");
        oldPc.setConnectionState("failed");
        expect(oldPc.closed).toBe(true);
        expect(oldPc.iceRestarts).toBe(0);
        expect(webrtc.peers.has(T2)).toBe(false);
        // 1 s later: a new offer, for a new connection.
        await advanceTime(RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(lastSent("offer").restart).toBe(undefined);
        const pc = await acceptOffer(webrtc, T2);
        expect(pc).not.toBe(oldPc);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("restarts a disconnected connection at once when the websocket reconnects", async () => {
        // Websocket back: the network too, restart without waiting the 5 s.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const { channel } = webrtc.peers.get(T2);
        pc.setConnectionState("disconnected");
        // T1's websocket reconnects 1 s later: announce and restart race to the server.
        await dropWebsocketBriefly();
        await expect.waitForSteps(["announce to all", `offer to ${T2}`], { ignoreOrder: true });
        expect(lastSent("offer")).toMatchObject({ attempt: 2, restart: true });
        // T2's too: its announce is ignored.
        await receiveSignal(webrtc, { type: "announce", from: T2 });
        expect.verifySteps([]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        // T2 answers the restart: same connection and channel, connected.
        await acceptRestart(webrtc, T2);
        expect(webrtc.peers.get(T2).channel).toBe(channel);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        await runAllTimers();
        expect.verifySteps([]);
        expect(pc.iceRestarts).toBe(1);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("doesn't restart a connected connection when the websocket reconnects", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        await dropWebsocket();
        await expect.waitForSteps(["announce to all"]);
        await runAllTimers();
        expect.verifySteps([]);
        expect(pc.iceRestarts).toBe(0);
    });

    test("restarts only once when the connection fails while it is restarting", async () => {
        // Failed while the restart waits for its answer: the restart is kept.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.setConnectionState("disconnected");
        await advanceTime(RESTART_DELAY);
        await expect.waitForSteps([`offer to ${T2}`]);
        pc.setConnectionState("failed");
        await advanceTime(MARGIN);
        expect.verifySteps([]);
        expect(pc.iceRestarts).toBe(1);
        expect(pc.closed).toBe(false);
        // Its answer comes: connected again.
        await acceptRestart(webrtc, T2);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("keeps a connection that came back on its own before the restart answer", async () => {
        // The old path works again before the answer: no state change after it.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.setConnectionState("disconnected");
        await advanceTime(RESTART_DELAY);
        await expect.waitForSteps([`offer to ${T2}`]);
        pc.setConnectionState("connected");
        await receiveAnswer(webrtc, lastSent("offer"));
        await waitUntil(() => pc.signalingState === "stable");
        // Longer than the time given to any attempt: kept.
        await advanceTime(ATTEMPT_TIMEOUT + MARGIN);
        expect.verifySteps([]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("restarts again a connection whose restart was answered while it stayed connected", async () => {
        // E.g. a restart of a working connection: it ends with its answer, no state change.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        await webrtc.restart(T2);
        await expect.waitForSteps([`offer to ${T2}`]);
        await receiveAnswer(webrtc, lastSent("offer"));
        await waitUntil(() => pc.signalingState === "stable");
        await webrtc.restart(T2);
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(lastSent("offer")).toMatchObject({ restart: true, attempt: 3 });
        expect(pc.iceRestarts).toBe(2);
        expect(loggedErrors(webrtc)).toEqual([]);
    });
});

describe("ICE restart: bigger id", () => {
    // Only the smaller id restarts: the bigger id answers on the same connection.

    for (const state of ["disconnected", "failed"]) {
        test(`answers a restart offer on the same connection (${state})`, async () => {
            setupWebrtc({ id: T2 });
            const { webrtc } = await startDevice();
            const pc = await connectFrom(webrtc, T1);
            await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
            const { channel } = webrtc.peers.get(T1);
            pc.setConnectionState(state);
            // T1 restarts: T2 answers with the restart's attempt.
            await receiveRestartOffer(webrtc, T1, 2);
            await expect.waitForSteps([`answer to ${T1}`]);
            expect(lastSent("answer")).toEqual({
                type: "answer",
                from: T2,
                to: T1,
                attempt: 2,
                sdp: { type: "answer", sdp: fakeSdp("fake answer", "ufrag-2") },
            });
            const peer = webrtc.peers.get(T1);
            expect(peer.pc).toBe(pc);
            expect(peer.channel).toBe(channel);
            expect(peer.attempt).toBe(2);
            expect(pc.closed).toBe(false);
            expect(pc.remoteDescription.sdp).toBe(fakeSdp("fake restart offer", "restart2"));
            expect(pc.signalingState).toBe("stable");
            expect(channel.readyState).toBe("open");
            // Connected again: same channel, no new "Hello".
            pc.setConnectionState("connected");
            expect(webrtc.peerStates().get(T1)).toBe("connected");
            expect(channel.messages).toEqual([{ type: "text", text: HELLO }]);
            // Nothing else, ever.
            await runAllTimers();
            expect.verifySteps([]);
            expect(webrtc.peers.get(T1).pc).toBe(pc);
            expect(loggedErrors(webrtc)).toEqual([]);
        });

        test(`waits for the restart offer when the connection is ${state}`, async () => {
            // No restart (other device gone): the heartbeat closes it, then an announce.
            setupWebrtc({ id: T2 });
            const { webrtc } = await startDevice();
            const pc = await connectFrom(webrtc, T1);
            await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
            // Cut right after the channel opened: no pong ever.
            webrtc.peers.get(T1).channel.answerPings = false;
            pc.setConnectionState(state);
            await advanceTime(HEARTBEAT_TIMEOUT - MARGIN);
            expect.verifySteps([]);
            expect(webrtc.peers.get(T1).pc).toBe(pc);
            expect(pc.closed).toBe(false);
            expect(pc.iceRestarts).toBe(0);
            expect(webrtc.peerStates().get(T1)).toBe(state);
            // 30 s after the channel opened: closed, an announce 1 s later.
            await advanceTime(MARGIN);
            expect(pc.closed).toBe(true);
            expect(webrtc.peerStates().get(T1)).toBe("reconnecting");
            await advanceTime(RETRY_DELAYS[0]);
            await expect.waitForSteps([`announce to ${T1}`]);
            expect(loggedErrors(webrtc)).toEqual([]);
        });
    }

    test("asks for a new connection when it gets a restart offer without a connection", async () => {
        // E.g. its heartbeat closed first: a new connection can't answer a restart.
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        await receiveRestartOffer(webrtc, T1, 2);
        await expect.waitForSteps([`announce to ${T1}`]);
        expect(webrtc.peers.has(T1)).toBe(false);
        expect(allSent("answer")).toEqual([]);
        // T1 sends an offer for a new connection: T2 answers it.
        const pc = await connectFrom(webrtc, T1, { attempt: 3 });
        await expect.waitForSteps([`answer to ${T1}`]);
        expect(pc.remoteDescription.sdp).toBe(fakeSdp("fake offer"));
        expect(webrtc.peerStates().get(T1)).toBe("connected");
        // Nothing else, ever.
        await runAllTimers();
        expect.verifySteps([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("closes the connection and asks for a new one when a restart offer can't be applied", async () => {
        // The restart can't connect: don't wait for the heartbeat.
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        const pc = await connectFrom(webrtc, T1);
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        pc.setConnectionState("disconnected");
        pc.setRemoteDescription = async () => {
            throw new Error("invalid offer");
        };
        await receiveRestartOffer(webrtc, T1, 2);
        await waitUntil(() => pc.closed);
        expect(loggedErrors(webrtc)).toEqual(["Failed to answer the restart: invalid offer"]);
        expect(webrtc.peers.has(T1)).toBe(false);
        expect(webrtc.peerStates().get(T1)).toBe("reconnecting");
        expect(allSent("answer").length).toBe(1);
        // 1 s later: an announce to T1.
        await advanceTime(RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`announce to ${T1}`]);
    });

    test("keeps the connection when the restart answer can't be sent", async () => {
        // The smaller id restarts again without an answer: no new connection.
        const { server } = setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        const pc = await connectFrom(webrtc, T1);
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        const { channel } = webrtc.peers.get(T1);
        pc.setConnectionState("disconnected");
        server.error = makeServerError({ message: "Server error" });
        await receiveRestartOffer(webrtc, T1, 2);
        await waitUntil(() => countErrors(webrtc, "Failed to send the restart answer") === 1);
        expect(loggedErrors(webrtc)).toEqual(["Failed to send the restart answer: Server error"]);
        // Same connection and channel, not retried.
        const peer = webrtc.peers.get(T1);
        expect(peer.pc).toBe(pc);
        expect(peer.channel).toBe(channel);
        expect(pc.closed).toBe(false);
        expect(channel.readyState).toBe("open");
        expect(webrtc.peerStates().get(T1)).toBe("disconnected");
        expect(webrtc.retries.has(T1)).toBe(false);
        // A candidate of the unanswered restart: not sent.
        pc.emitCandidate(fakeCandidate(1));
        await advanceTime(RETRY_DELAYS[0] + MARGIN);
        expect.verifySteps([]);
        expect(allSent("candidate")).toEqual([]);
        // The smaller id restarts again: answered on the same connection.
        server.error = null;
        await receiveRestartOffer(webrtc, T1, 3);
        await expect.waitForSteps([`answer to ${T1}`]);
        expect(lastSent("answer")).toMatchObject({ to: T1, attempt: 3 });
        expect(webrtc.peers.get(T1).pc).toBe(pc);
        expect(pc.remoteDescription.sdp).toBe(fakeSdp("fake restart offer", "restart3"));
        // Its candidates follow the answer.
        pc.emitCandidate(fakeCandidate(2));
        await expect.waitForSteps([`candidate to ${T1}`]);
        expect(allSent("candidate").map(({ attempt }) => attempt)).toEqual([3]);
        pc.setConnectionState("connected");
        expect(webrtc.peerStates().get(T1)).toBe("connected");
        // Nothing else, ever.
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.get(T1).pc).toBe(pc);
        expect(loggedErrors(webrtc)).toEqual(["Failed to send the restart answer: Server error"]);
    });
});

describe("ICE restart: candidates", () => {
    // Restart candidates must reach the other device after the restart offer or answer.

    test("sends the candidates of a restart after its offer", async () => {
        const { server } = setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        // The connection fails: T1's restart offer request is slow.
        const release = holdServer(server);
        pc.setConnectionState("failed");
        await waitUntil(() => server.waiting === 1);
        // Meanwhile, the browser finds 2 candidates.
        pc.emitCandidate(fakeCandidate(1));
        pc.emitCandidate(fakeCandidate(2));
        // The offer request returns: the 2 candidates follow, together.
        release();
        await expect.waitForSteps([`offer to ${T2}`, `candidate to ${T2}`]);
        expect(lastSent("offer").restart).toBe(true);
        // A candidate found later is sent at once.
        pc.emitCandidate(fakeCandidate(3));
        await expect.waitForSteps([`candidate to ${T2}`]);
        const candidate = { type: "candidate", from: T1, to: T2, attempt: 2 };
        // With the ufrag of the restart offer.
        expect(allSent("candidate")).toEqual([
            {
                ...candidate,
                candidates: [sentCandidate(1, "ufrag-2"), sentCandidate(2, "ufrag-2")],
            },
            { ...candidate, candidates: [sentCandidate(3, "ufrag-2")] },
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("doesn't send the candidates found for the offer before its restart offer", async () => {
        // Late candidates of the old offer: refused, their ufrag being the old one.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        // Failed: T1 prepares the restart, and a candidate comes for the first offer.
        holdLocalDescription();
        pc.setConnectionState("failed");
        await waitUntil(() => pc.releaseLocalDescription);
        pc.emitCandidate(fakeCandidate(1));
        // The restart offer is sent, without the candidate.
        pc.releaseLocalDescription();
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(lastSent("offer").restart).toBe(true);
        // Later, one more for the first offer (not sent), one for the restart (sent).
        pc.emitCandidate(fakeCandidate(2, { usernameFragment: "ufrag" }));
        pc.emitCandidate(fakeCandidate(3));
        await expect.waitForSteps([`candidate to ${T2}`]);
        expect(allSent("candidate")).toEqual([
            {
                type: "candidate",
                from: T1,
                to: T2,
                attempt: 2,
                candidates: [sentCandidate(3, "ufrag-2")],
            },
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends the candidates of a restart after its answer", async () => {
        const { server } = setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        const pc = await connectFrom(webrtc, T1);
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        pc.setConnectionState("disconnected");
        // T1 restarts the connection: T2's answer request is slow.
        const release = holdServer(server);
        await receiveRestartOffer(webrtc, T1, 2);
        await waitUntil(() => server.waiting === 1);
        // Meanwhile, the browser finds 2 candidates.
        pc.emitCandidate(fakeCandidate(1));
        pc.emitCandidate(fakeCandidate(2));
        // The answer request returns: the 2 candidates follow, together.
        release();
        await expect.waitForSteps([`answer to ${T1}`, `candidate to ${T1}`]);
        // A candidate found later is sent at once.
        pc.emitCandidate(fakeCandidate(3));
        await expect.waitForSteps([`candidate to ${T1}`]);
        const candidate = { type: "candidate", from: T2, to: T1, attempt: 2 };
        // With the ufrag of the restart answer.
        expect(allSent("candidate")).toEqual([
            {
                ...candidate,
                candidates: [sentCandidate(1, "ufrag-2"), sentCandidate(2, "ufrag-2")],
            },
            { ...candidate, candidates: [sentCandidate(3, "ufrag-2")] },
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    for (const id of [T1, T2]) {
        const side = id === T1 ? "smaller id" : "bigger id";
        const peerId = id === T1 ? T2 : T1;
        test(`ignores the candidates of the connection before its restart (${side})`, async () => {
            // E.g. late candidates of the first connection.
            setupWebrtc({ id });
            const { webrtc } = await startDevice();
            let pc;
            if (id === T1) {
                // T1 restarts the connection, and T2 answers.
                pc = await connectTo(webrtc, T2);
                pc.setConnectionState("failed");
                await expect.waitForSteps(["announce to all", `offer to ${T2}`, `offer to ${T2}`]);
                await receiveAnswer(webrtc, lastSent("offer"));
                await waitUntil(() => pc.signalingState === "stable");
            } else {
                // T1 restarts the connection, and T2 answers.
                pc = await connectFrom(webrtc, T1);
                pc.setConnectionState("disconnected");
                await receiveRestartOffer(webrtc, T1, 2);
                await expect.waitForSteps([
                    "announce to all",
                    `answer to ${T1}`,
                    `answer to ${T1}`,
                ]);
            }
            // Candidates of the first connection: ignored.
            await receiveCandidates(webrtc, { from: peerId, attempt: 1, indexes: [1] });
            const reason = "old attempt (1, current 2)";
            expect(hasLog(webrtc, `ignored candidates from ${peerId}: ${reason}`)).toBe(true);
            // Candidates of the restart: added to the same connection.
            const ufrag = "restart2";
            await receiveCandidates(webrtc, { from: peerId, attempt: 2, indexes: [2], ufrag });
            await waitUntil(() => pc.remoteCandidates.length);
            expect(pc.remoteCandidates).toEqual([sentCandidate(2, ufrag)]);
            expect(webrtc.peers.get(peerId).pc).toBe(pc);
            expect(loggedErrors(webrtc)).toEqual([]);
        });
    }
});

describe("ICE restart: overlapping restart offers", () => {
    // Restart offers replayed together or overlapping: only the newer one is answered.

    test("answers only the newer of two restart offers delivered together", async () => {
        // Answering both would set an answer with no offer, and lose the connection.
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        const pc = await connectFrom(webrtc, T1);
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        const { channel } = webrtc.peers.get(T1);
        pc.setConnectionState("disconnected");
        await receiveSignals(webrtc, [
            restartOfferMessage(webrtc, T1, 2),
            restartOfferMessage(webrtc, T1, 3),
        ]);
        await expect.waitForSteps([`answer to ${T1}`]);
        expect(lastSent("answer").attempt).toBe(3);
        pc.setConnectionState("connected");
        // Nothing else, ever: same connection, same channel.
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.get(T1).pc).toBe(pc);
        expect(webrtc.peers.get(T1).channel).toBe(channel);
        expect(pc.closed).toBe(false);
        expect(pc.signalingState).toBe("stable");
        expect(channel.readyState).toBe("open");
        expect(webrtc.peerStates().get(T1)).toBe("connected");
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("doesn't send the answer to a restart offer replaced while it is prepared", async () => {
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        const pc = await connectFrom(webrtc, T1);
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        pc.setConnectionState("disconnected");
        // Offer 2: T2 prepares its answer.
        holdLocalDescription();
        await receiveRestartOffer(webrtc, T1, 2);
        await waitUntil(() => pc.releaseLocalDescription);
        // Offer 3, meanwhile.
        await receiveRestartOffer(webrtc, T1, 3);
        // Answer to offer 2 ready: not sent. T2 prepares the answer to offer 3.
        const releaseOld = pc.releaseLocalDescription;
        releaseOld();
        await waitUntil(
            () => pc.releaseLocalDescription && pc.releaseLocalDescription !== releaseOld
        );
        pc.releaseLocalDescription();
        // A single answer, to offer 3, on the same connection.
        await expect.waitForSteps([`answer to ${T1}`]);
        expect(lastSent("answer").attempt).toBe(3);
        pc.setConnectionState("connected");
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.get(T1).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("doesn't answer a restart offer replaced while its answer is created", async () => {
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        const pc = await connectFrom(webrtc, T1);
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        pc.setConnectionState("disconnected");
        // Offer 2: T2 creates its answer.
        holdCreateAnswer();
        await receiveRestartOffer(webrtc, T1, 2);
        await waitUntil(() => pc.releaseCreateAnswer);
        // Offer 3, meanwhile: applied once the answer to offer 2 is created.
        await receiveRestartOffer(webrtc, T1, 3);
        // Answer to offer 2 created: not set, not sent. T2 creates the answer to offer 3.
        const releaseOld = pc.releaseCreateAnswer;
        releaseOld();
        await waitUntil(() => pc.releaseCreateAnswer && pc.releaseCreateAnswer !== releaseOld);
        pc.releaseCreateAnswer();
        // A single answer, to offer 3, on the same connection.
        await expect.waitForSteps([`answer to ${T1}`]);
        expect(lastSent("answer").attempt).toBe(3);
        pc.setConnectionState("connected");
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.get(T1).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("adds the candidates delivered together with the newer restart offer", async () => {
        // Must reach the connection after their offer: else refused and never sent again.
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        const pc = await connectFrom(webrtc, T1, { ufrag: "first" });
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        pc.setConnectionState("disconnected");
        const candidate = { ...sentCandidate(1), usernameFragment: "restart3" };
        await receiveSignals(webrtc, [
            restartOfferMessage(webrtc, T1, 2, { ufrag: "restart2" }),
            restartOfferMessage(webrtc, T1, 3, { ufrag: "restart3" }),
            { type: "candidate", from: T1, to: T2, attempt: 3, candidates: [candidate] },
        ]);
        await expect.waitForSteps([`answer to ${T1}`]);
        expect(lastSent("answer").attempt).toBe(3);
        await waitUntil(() => pc.remoteCandidates.length);
        expect(pc.remoteCandidates).toEqual([candidate]);
        expect(pc.remoteDescription.sdp).toBe(fakeSdp("fake restart offer", "restart3"));
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("sends the candidates of the newer restart offer after its own answer", async () => {
        // Not with the older answer: the other device would refuse them.
        const { server } = setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        const pc = await connectFrom(webrtc, T1);
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        pc.setConnectionState("disconnected");
        // Offer 2: T2's answer request is slow.
        const releaseOld = holdServer(server);
        await receiveRestartOffer(webrtc, T1, 2);
        await waitUntil(() => server.waiting === 1);
        // Offer 3 meanwhile: slow answer request too, and a candidate for this answer.
        const releaseNew = holdServer(server);
        await receiveRestartOffer(webrtc, T1, 3);
        await waitUntil(() => server.waiting === 2);
        expect(pc.localDescription.sdp).toBe(fakeSdp("fake answer", "ufrag-3"));
        pc.emitCandidate(fakeCandidate(1));
        // The answer to offer 2 is sent: the candidate waits.
        releaseOld();
        await expect.waitForSteps([`answer to ${T1}`]);
        await runAllTimers();
        expect.verifySteps([]);
        // The answer to offer 3 is sent, then the candidate.
        releaseNew();
        await expect.waitForSteps([`answer to ${T1}`, `candidate to ${T1}`]);
        expect(allSent("answer").map((answer) => answer.attempt)).toEqual([1, 2, 3]);
        expect(allSent("candidate")).toEqual([
            {
                type: "candidate",
                from: T2,
                to: T1,
                attempt: 3,
                candidates: [sentCandidate(1, "ufrag-3")],
            },
        ]);
        expect(webrtc.peers.get(T1).pc).toBe(pc);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("doesn't send the candidates found for the answer to the older restart offer", async () => {
        // Late candidates of the older answer: refused, their ufrag being the old one.
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        const pc = await connectFrom(webrtc, T1);
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        pc.setConnectionState("disconnected");
        await receiveRestartOffer(webrtc, T1, 2);
        await expect.waitForSteps([`answer to ${T1}`]);
        // Offer 3: T2 prepares its answer, and a candidate comes for the answer to offer 2.
        holdLocalDescription();
        await receiveRestartOffer(webrtc, T1, 3);
        await waitUntil(() => pc.releaseLocalDescription);
        pc.emitCandidate(fakeCandidate(1));
        // The answer to offer 3 is sent, without the candidate.
        pc.releaseLocalDescription();
        await expect.waitForSteps([`answer to ${T1}`]);
        // Later, one more for the answer to offer 2 (not sent), one for offer 3 (sent).
        pc.emitCandidate(fakeCandidate(2, { usernameFragment: "ufrag-2" }));
        pc.emitCandidate(fakeCandidate(3));
        await expect.waitForSteps([`candidate to ${T1}`]);
        expect(allSent("candidate")).toEqual([
            {
                type: "candidate",
                from: T2,
                to: T1,
                attempt: 3,
                candidates: [sentCandidate(3, "ufrag-3")],
            },
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("ignores a restart offer older than the one it answers", async () => {
        // Out of order: answering the older would replace the newer.
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        const pc = await connectFrom(webrtc, T1);
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        pc.setConnectionState("disconnected");
        await receiveSignals(webrtc, [
            restartOfferMessage(webrtc, T1, 3, { ufrag: "restart3" }),
            restartOfferMessage(webrtc, T1, 2, { ufrag: "restart2" }),
        ]);
        await expect.waitForSteps([`answer to ${T1}`]);
        expect(lastSent("answer").attempt).toBe(3);
        expect(webrtc.peers.get(T1).attempt).toBe(3);
        expect(pc.remoteDescription.sdp).toBe(fakeSdp("fake restart offer", "restart3"));
        pc.setConnectionState("connected");
        // Nothing else, ever: same connection.
        await runAllTimers();
        expect.verifySteps([]);
        expect(webrtc.peers.get(T1).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("answers again a restart offer received twice, on the same connection", async () => {
        // The other device ignores the second answer.
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        const pc = await connectFrom(webrtc, T1);
        await expect.waitForSteps(["announce to all", `answer to ${T1}`]);
        const { channel } = webrtc.peers.get(T1);
        pc.setConnectionState("disconnected");
        await receiveRestartOffer(webrtc, T1, 2);
        await expect.waitForSteps([`answer to ${T1}`]);
        await receiveRestartOffer(webrtc, T1, 2);
        await expect.waitForSteps([`answer to ${T1}`]);
        expect(allSent("answer").map((answer) => answer.attempt)).toEqual([1, 2, 2]);
        const peer = webrtc.peers.get(T1);
        expect(peer.pc).toBe(pc);
        expect(peer.channel).toBe(channel);
        expect(peer.attempt).toBe(2);
        expect(pc.closed).toBe(false);
        expect(pc.signalingState).toBe("stable");
        pc.setConnectionState("connected");
        // Nothing else, ever.
        await runAllTimers();
        expect.verifySteps([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });
});

describe("ICE restart: retries and deadline", () => {
    // Failed restarts are retried on the same connection until the heartbeat rebuilds it.
    const SEND_ERROR = "Failed to send the restart offer";

    test("delivers the messages sent while restarting once", async () => {
        // The channel stays open during a restart: messages delivered once connected.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const { channel } = webrtc.peers.get(T2);
        pc.setConnectionState("failed");
        await expect.waitForSteps([`offer to ${T2}`]);
        webrtc.broadcast({ type: "text", text: "Hi" });
        await acceptRestart(webrtc, T2);
        await runAllTimers();
        expect(channel.messages).toEqual([
            { type: "text", text: HELLO },
            { type: "text", text: "Hi" },
        ]);
        expect.verifySteps([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("restarts again when the restart offer can't be sent", async () => {
        // Retried after 1, 2, 4... s, on the same connection.
        const { server } = setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const { channel } = webrtc.peers.get(T2);
        server.reachable = false;
        pc.setConnectionState("failed");
        await waitUntil(() => countErrors(webrtc, SEND_ERROR) === 1);
        // Restarts 2 and 3: 1 and 2 s after the previous failure.
        for (const [index, delay] of RETRY_DELAYS.slice(0, 2).entries()) {
            await advanceTime(delay - MARGIN);
            expect(countErrors(webrtc, SEND_ERROR)).toBe(index + 1);
            await advanceTime(MARGIN);
            await waitUntil(() => countErrors(webrtc, SEND_ERROR) === index + 2);
        }
        // The server is back: restart 4, 4 s later, is sent.
        server.reachable = true;
        await advanceTime(RETRY_DELAYS[2] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(lastSent("offer").restart).toBe(true);
        // T2 answers it: connected again, same connection and channel.
        await acceptRestart(webrtc, T2);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(webrtc.peers.get(T2).channel).toBe(channel);
        expect(pc.closed).toBe(false);
        expect(pc.iceRestarts).toBe(4);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        // Nothing else, ever.
        await runAllTimers();
        expect.verifySteps([]);
    });

    test("waits the shortest delay again once a restart connected", async () => {
        // The failures before a restart that worked don't count anymore.
        const { server } = setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        // Two restart offers fail, the third one is sent and connects.
        server.reachable = false;
        pc.setConnectionState("failed");
        await waitUntil(() => countErrors(webrtc, SEND_ERROR) === 1);
        await advanceTime(RETRY_DELAYS[0]);
        await waitUntil(() => countErrors(webrtc, SEND_ERROR) === 2);
        server.reachable = true;
        await advanceTime(RETRY_DELAYS[1]);
        await expect.waitForSteps([`offer to ${T2}`]);
        await acceptRestart(webrtc, T2);
        // Fails again with the server down: 1 s before the next restart, not 4 s.
        server.reachable = false;
        pc.setConnectionState("failed");
        await waitUntil(() => countErrors(webrtc, SEND_ERROR) === 3);
        await advanceTime(RETRY_DELAYS[0] - MARGIN);
        expect(countErrors(webrtc, SEND_ERROR)).toBe(3);
        await advanceTime(MARGIN);
        await waitUntil(() => countErrors(webrtc, SEND_ERROR) === 4);
    });

    test("restarts again when the restart offer gets no answer, and ignores the late answer", async () => {
        // E.g. the offer was lost: the other device's websocket was reconnecting.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.setConnectionState("failed");
        await expect.waitForSteps([`offer to ${T2}`]);
        const firstOffer = lastSent("offer");
        // No answer for 5 s: a new restart offer, with a new attempt.
        await advanceTime(RESTART_DELAY - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`offer to ${T2}`]);
        const secondOffer = lastSent("offer");
        expect(secondOffer).toMatchObject({ restart: true, attempt: firstOffer.attempt + 1 });
        expect(pc.iceRestarts).toBe(2);
        // The answer to the first one arrives late: ignored.
        await receiveAnswer(webrtc, firstOffer, "old answer");
        const reason = `old attempt (${firstOffer.attempt}, current ${secondOffer.attempt})`;
        expect(hasLog(webrtc, `ignored answer from ${T2}: ${reason}`)).toBe(true);
        expect(pc.signalingState).toBe("have-local-offer");
        // The answer to the second one: connected again, same connection.
        await acceptRestart(webrtc, T2);
        const sdp = fakeSdp("fake answer", `restart${secondOffer.attempt}`);
        expect(pc.remoteDescription.sdp).toBe(sdp);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        // Nothing else, ever.
        await runAllTimers();
        expect.verifySteps([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("waits for a restart that was answered until the heartbeat timeout", async () => {
        // Checking the new path: no new restart, only the heartbeat deadline.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const oldPc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        // Cut right after the channel opened: no pong ever.
        oldPc.channel.answerPings = false;
        oldPc.setConnectionState("failed");
        await expect.waitForSteps([`offer to ${T2}`]);
        await receiveAnswer(webrtc, lastSent("offer"));
        await waitUntil(() => oldPc.signalingState === "stable");
        await advanceTime(HEARTBEAT_TIMEOUT - MARGIN);
        expect.verifySteps([]);
        expect(oldPc.closed).toBe(false);
        expect(oldPc.iceRestarts).toBe(1);
        expect(webrtc.peerStates().get(T2)).toBe("failed");
        // 30 s after the channel opened: closed, a new offer 1 s later.
        await advanceTime(MARGIN);
        expect(oldPc.closed).toBe(true);
        expect(webrtc.peerStates().get(T2)).toBe("reconnecting");
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(lastSent("offer").restart).toBe(undefined);
        const pc = await acceptOffer(webrtc, T2);
        expect(pc).not.toBe(oldPc);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("stops restarting after 5 offers that can't be sent, and rebuilds the connection after the heartbeat timeout", async () => {
        // The failed restarts don't count: shortest delay for the new connection.
        const { server } = setupWebrtc();
        const { webrtc } = await startDevice();
        const oldPc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        // Cut right after the channel opened: no pong ever.
        oldPc.channel.answerPings = false;
        server.reachable = false;
        oldPc.setConnectionState("failed");
        await waitUntil(() => countErrors(webrtc, SEND_ERROR) === 1);
        // Restarts 2 to 5: 1, 2, 4, 8 s after the previous failure.
        for (const [index, delay] of RETRY_DELAYS.entries()) {
            await advanceTime(delay);
            await waitUntil(() => countErrors(webrtc, SEND_ERROR) === index + 2);
        }
        // Then no more restarts until 30 s after the channel opened.
        const elapsed = RETRY_DELAYS.reduce((sum, delay) => sum + delay, 0);
        await advanceTime(HEARTBEAT_TIMEOUT - elapsed - MARGIN);
        expect(countErrors(webrtc, SEND_ERROR)).toBe(5);
        expect(oldPc.closed).toBe(false);
        // Closed by the heartbeat. The server is back: a new offer 1 s later.
        await advanceTime(MARGIN);
        expect(oldPc.closed).toBe(true);
        server.reachable = true;
        await advanceTime(RETRY_DELAYS[0]);
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(lastSent("offer").restart).toBe(undefined);
    });

    test("restarts with all its attempts again when the websocket reconnects after a restart gave up", async () => {
        // A new restart is retried like the first one, and keeps the connection if it gets through.
        const { server } = setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const { channel } = webrtc.peers.get(T2);
        server.reachable = false;
        pc.setConnectionState("failed");
        await waitUntil(() => countErrors(webrtc, SEND_ERROR) === 1);
        // Restarts 2 to 5 can't be sent either: T1 gives up.
        for (const [index, delay] of RETRY_DELAYS.entries()) {
            await advanceTime(delay);
            await waitUntil(() => countErrors(webrtc, SEND_ERROR) === index + 2);
        }
        expect(hasLog(webrtc, "gave up restarting after 5 attempts")).toBe(true);
        // T1's websocket reconnects, the server still rejects: the restart offer fails...
        await dropWebsocketBriefly();
        await waitUntil(() => countErrors(webrtc, SEND_ERROR) === 6);
        // ... and is retried 1 s later, not given up at once.
        await advanceTime(RETRY_DELAYS[0] - MARGIN);
        expect(countErrors(webrtc, SEND_ERROR)).toBe(6);
        await advanceTime(MARGIN);
        await waitUntil(() => countErrors(webrtc, SEND_ERROR) === 7);
        // Server back: the next one, 2 s later, is sent, and the retried announce too.
        server.reachable = true;
        await advanceTime(RETRY_DELAYS[1]);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`], { ignoreOrder: true });
        expect(lastSent("offer").restart).toBe(true);
        // T2 answers it: connected again, same connection and channel.
        await acceptRestart(webrtc, T2);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(webrtc.peers.get(T2).channel).toBe(channel);
        expect(pc.closed).toBe(false);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
    });

    for (const fails of [false, true]) {
        const outcome = fails ? "fails" : "returns";
        test(`ignores the request of a replaced restart offer that ${outcome} late`, async () => {
            // Slow server: a new restart replaces this one, the old request must not touch it.
            const { server } = setupWebrtc();
            const { webrtc } = await startDevice();
            const pc = await connectTo(webrtc, T2);
            await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
            // Restart 2: its request is held.
            const releaseFirst = holdServer(server);
            pc.setConnectionState("failed");
            await waitUntil(() => server.waiting === 1);
            // No answer for 5 s: restart 3, its request held too.
            const releaseSecond = holdServer(server);
            await advanceTime(RESTART_DELAY);
            await waitUntil(() => server.waiting === 2);
            expect(pc.iceRestarts).toBe(2);
            // The browser finds a candidate of restart 3.
            pc.emitCandidate(fakeCandidate(1));
            // The request of restart 2 returns, or fails.
            if (fails) {
                server.error = makeServerError({ message: "Server error" });
            }
            releaseFirst();
            if (fails) {
                await waitUntil(() => server.waiting === 1);
                server.error = null;
            } else {
                await expect.waitForSteps([`offer to ${T2}`]);
            }
            // Nothing follows it.
            await advanceTime(RETRY_DELAYS[0] + MARGIN);
            expect.verifySteps([]);
            expect(pc.iceRestarts).toBe(2);
            // The request of restart 3 returns: its candidate follows it.
            releaseSecond();
            await expect.waitForSteps([`offer to ${T2}`, `candidate to ${T2}`]);
            expect(lastSent("offer")).toMatchObject({ attempt: 3, restart: true });
            expect(allSent("candidate")).toEqual([
                {
                    type: "candidate",
                    from: T1,
                    to: T2,
                    attempt: 3,
                    candidates: [sentCandidate(1, "ufrag-3")],
                },
            ]);
            await acceptRestart(webrtc, T2);
            expect(webrtc.peers.get(T2).pc).toBe(pc);
            expect(webrtc.peerStates().get(T2)).toBe("connected");
            expect(loggedErrors(webrtc)).toEqual([]);
        });
    }

    test("rebuilds the connection when the answer to its restart can't be applied", async () => {
        // The restart can't connect: don't wait for the heartbeat.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const oldPc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        oldPc.setConnectionState("failed");
        await expect.waitForSteps([`offer to ${T2}`]);
        oldPc.setRemoteDescription = async () => {
            throw new Error("invalid answer");
        };
        await receiveAnswer(webrtc, lastSent("offer"));
        await waitUntil(() => oldPc.closed);
        expect(loggedErrors(webrtc)).toEqual(["Failed to apply the answer: invalid answer"]);
        expect(webrtc.peers.has(T2)).toBe(false);
        expect(webrtc.peerStates().get(T2)).toBe("reconnecting");
        // 1 s later: an offer for a new connection.
        await advanceTime(RETRY_DELAYS[0] - MARGIN);
        expect.verifySteps([]);
        await advanceTime(MARGIN);
        await expect.waitForSteps([`offer to ${T2}`]);
        expect(lastSent("offer").restart).toBe(undefined);
        const pc = await acceptOffer(webrtc, T2);
        expect(pc).not.toBe(oldPc);
        expect(webrtc.peerStates().get(T2)).toBe("connected");
    });

    for (const pending of ["reject", "hang"]) {
        test(`sends no restart offer when it leaves while the offer is prepared (pending operations ${pending} once closed)`, async () => {
            setupWebrtc();
            if (pending === "hang") {
                hangWhenClosed();
            }
            const { webrtc } = await startDevice();
            const pc = await connectTo(webrtc, T2);
            await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
            holdLocalDescription();
            pc.setConnectionState("failed");
            await waitUntil(() => pc.releaseLocalDescription);
            // The page is hidden meanwhile: the connection closes.
            webrtc.stop("pagehide");
            // The offer would be ready: no offer, no error, no other restart.
            pc.releaseLocalDescription();
            await runAllTimers();
            expect.verifySteps([]);
            expect(pc.iceRestarts).toBe(1);
            expect(webrtc.peers.size).toBe(0);
            expect(loggedErrors(webrtc)).toEqual([]);
        });
    }
});

describe("ICE restart: other device without the connection", () => {
    // A device without the connection announces to the smaller id: rebuilt at once.

    for (const state of ["connected", "failed"]) {
        test(`opens a new connection at once when the other device asks for one (${state})`, async () => {
            setupWebrtc();
            const { webrtc } = await startDevice();
            const oldPc = await connectTo(webrtc, T2);
            await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
            if (state === "failed") {
                // T1 restarts the connection: T2 answers with an announce.
                oldPc.setConnectionState("failed");
                await expect.waitForSteps([`offer to ${T2}`]);
            }
            // Else T1's connection still looks connected: it didn't notice yet.
            await receiveSignal(webrtc, { type: "announce", from: T2, to: T1 });
            await expect.waitForSteps([`offer to ${T2}`]);
            expect(oldPc.closed).toBe(true);
            expect(lastSent("offer").restart).toBe(undefined);
            const pc = await acceptOffer(webrtc, T2);
            expect(pc).not.toBe(oldPc);
            expect(webrtc.peerStates().get(T2)).toBe("connected");
            expect(pc.channel.messages).toEqual([{ type: "text", text: HELLO }]);
            // Nothing else, ever.
            await runAllTimers();
            expect.verifySteps([]);
            expect(loggedErrors(webrtc)).toEqual([]);
        });
    }
});
