import { describe, expect, test } from "@odoo/hoot";
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";
import { definePosModels } from "../data/generate_model_definitions";
import {
    HELLO,
    T1,
    T2,
    T3,
    connectFrom,
    connectTo,
    lastSent,
    loggedErrors,
    receiveSignal,
    setupWebrtc,
    startDevice,
} from "./webrtc_test_utils";

// Device under test: T1 (offers), or T2 with `setupWebrtc({ id: T2 })` (answers).

definePosModels();

describe("messages", () => {
    // The broadcasts here are WebRTC only (`relay: false`): the relay is tested apart.

    /**
     * @returns {string[]} texts of the message logs, sent and received
     */
    function messageLogs(webrtc) {
        return webrtc.logger
            .logs()
            .filter((log) => log.type === "message")
            .map((log) => log.text);
    }

    test("sends a message only to the devices whose channel is open, and logs the others", async () => {
        // Not kept for later: a late message could be outdated.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc2 = await connectTo(webrtc, T2);
        // T3 announces itself: its connection is in progress.
        await receiveSignal(webrtc, { type: "announce", from: T3 });
        await expect.waitForSteps(["announce to all", `offer to ${T2}`, `offer to ${T3}`]);
        const pc3 = webrtc.peers.get(T3).pc;
        expect(pc3.channel.readyState).toBe("connecting");
        webrtc.broadcast({ type: "text", text: "Hi" }, { relay: false });
        expect(pc2.channel.messages.at(-1)).toEqual({ type: "text", text: "Hi" });
        expect(pc3.channel.sent).toEqual([]);
        expect(messageLogs(webrtc)).toEqual([
            `sent "${HELLO}" to ${T2}`,
            `sent "Hi" to ${T2}`,
            `not sent "Hi" to ${T3}: channel connecting`,
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("keeps sending a message to the other devices when sending it to one fails", async () => {
        // E.g. the send buffer of the channel is full.
        setupWebrtc();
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
        webrtc.broadcast({ type: "text", text: "Hi" }, { relay: false });
        expect(pc3.channel.messages.at(-1)).toEqual({ type: "text", text: "Hi" });
        expect(loggedErrors(webrtc)).toEqual(['Failed to send "Hi": Failure to send data']);
        // The connection is kept: the next message may go through.
        expect(webrtc.peers.get(T2).pc).toBe(pc2);
        expect(pc2.closed).toBe(false);
    });

    test("cuts a long text in the logs, but sends it whole", async () => {
        // E.g. a whole order note.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const text = "a".repeat(30) + "b".repeat(20);
        const cut = `"${"a".repeat(30)}${"b".repeat(10)}…" (50 chars)`;
        webrtc.broadcast({ type: "text", text }, { relay: false });
        pc.channel.receive({ type: "text", text });
        expect(pc.channel.messages.at(-1)).toEqual({ type: "text", text });
        expect(messageLogs(webrtc)).toEqual([
            `sent "${HELLO}" to ${T2}`,
            `sent ${cut} to ${T2}`,
            `received ${cut} from ${T2}`,
        ]);
    });

    test("ignores an invalid message, and keeps the connection", async () => {
        // E.g. a device running another version of the PoS.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.channel.receiveRaw("not json");
        pc.channel.receiveRaw("null");
        // No type, or a text that isn't one.
        pc.channel.receive({ type: 1 });
        pc.channel.receive({ type: "text" });
        pc.channel.receive({ type: "text", text: 5 });
        pc.channel.receive({ type: "text", text: "Hi" });
        expect(messageLogs(webrtc)).toEqual([
            `sent "${HELLO}" to ${T2}`,
            ...Array(3).fill(`ignored invalid message from ${T2}`),
            // Checked by the handler of its type.
            ...Array(2).fill(`ignored invalid text message from ${T2}`),
            `received "Hi" from ${T2}`,
        ]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("ignores a message of an unknown type", async () => {
        // E.g. sent by a newer version of the PoS.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.channel.receive({ type: "order", order: {} });
        expect(messageLogs(webrtc)).toEqual([
            `sent "${HELLO}" to ${T2}`,
            `ignored message of type "order" from ${T2}`,
        ]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("passes a message to the handler of its type, with the device it comes from", async () => {
        setupWebrtc();
        const { webrtc } = await startDevice();
        const received = [];
        webrtc.addMessageHandler("foo", (message, peerId) => received.push([message, peerId]));
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.channel.receive({ type: "foo", value: 1 });
        pc.channel.receive({ type: "bar" });
        expect(received).toEqual([[{ type: "foo", value: 1 }, T2]]);
        expect(messageLogs(webrtc)).toEqual([
            `sent "${HELLO}" to ${T2}`,
            `ignored message of type "bar" from ${T2}`,
        ]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("refuses a second handler for the same type, and keeps the first one", async () => {
        // E.g. two features using the same type by mistake.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const received = [];
        webrtc.addMessageHandler("foo", (message) => received.push(message));
        expect(() => webrtc.addMessageHandler("foo", () => {})).toThrow(
            'WebRTC: a handler already exists for "foo"'
        );
        // Including the types of the plugin itself.
        expect(() => webrtc.addMessageHandler("bye", () => {})).toThrow(
            'WebRTC: a handler already exists for "bye"'
        );
        expect(() => webrtc.addMessageHandler("text", () => {})).toThrow(
            'WebRTC: a handler already exists for "text"'
        );
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.channel.receive({ type: "foo" });
        expect(received).toEqual([{ type: "foo" }]);
    });

    test("logs the error of a failing handler, and keeps the connection", async () => {
        // One feature's bug must not break the channel for the others.
        setupWebrtc();
        const { webrtc } = await startDevice();
        const received = [];
        webrtc.addMessageHandler("foo", (message) => {
            received.push(message);
            throw new Error("Handler bug");
        });
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.channel.receive({ type: "foo", value: 1 });
        pc.channel.receive({ type: "foo", value: 2 });
        pc.channel.receive({ type: "text", text: "Hi" });
        expect(received).toEqual([
            { type: "foo", value: 1 },
            { type: "foo", value: 2 },
        ]);
        expect(loggedErrors(webrtc)).toEqual(
            Array(2).fill('Failed to handle the message of type "foo": Handler bug')
        );
        expect(messageLogs(webrtc)).toInclude(`received "Hi" from ${T2}`);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
    });

    test("ignores the messages of a replaced connection", async () => {
        // A message still on its way must not affect the replacing connection.
        setupWebrtc({ id: T2 });
        const { webrtc } = await startDevice();
        const oldPc = await connectFrom(webrtc, T1);
        const oldChannel = webrtc.peers.get(T1).channel;
        // T1 rebuilds the connection: a new offer replaces the old one.
        const pc = await connectFrom(webrtc, T1, { attempt: 2 });
        await expect.waitForSteps(["announce to all", `answer to ${T1}`, `answer to ${T1}`]);
        expect(oldPc.closed).toBe(true);
        // Closed, the old channel drops messages: only one already on its way could come.
        expect(oldChannel.readyState).toBe("closed");
        const deliver = (message) => oldChannel.onmessage({ data: JSON.stringify(message) });
        deliver({ type: "text", text: "Old" });
        deliver({ type: "bye" });
        expect(webrtc.peers.get(T1)?.pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(webrtc.peerStates().get(T1)).toBe("connected");
        expect(messageLogs(webrtc)).not.toInclude(`received "Old" from ${T1}`);
        expect(loggedErrors(webrtc)).toEqual([]);
    });
});

describe("device id", () => {
    // Only ids ending with the session's tag are relayed: no impersonation.
    const TAG = "0123456789abcdef";
    const ID = new RegExp(`^[0-9a-f]{8}-[0-9a-f-]{27}\\.${TAG}$`);

    test("ends with the tag of its session, which the logs leave out", async () => {
        patch(session, { pos_webrtc_tag: TAG });
        setupWebrtc({ id: null });
        const { webrtc } = await startDevice();
        expect(webrtc.id).toMatch(ID);
        expect(lastSent("announce").from).toBe(webrtc.id);
        expect.verifySteps(["announce to all"]);
        expect(webrtc.logger.shortId(webrtc.id)).toBe(webrtc.id.slice(0, 8));
    });

    test("keeps the tag of its session when it takes a new id", async () => {
        // E.g. its page is restored from the back/forward cache.
        patch(session, { pos_webrtc_tag: TAG });
        setupWebrtc({ id: null });
        const { webrtc } = await startDevice();
        const firstId = webrtc.id;
        webrtc.stop("pagehide");
        webrtc.resume();
        expect(webrtc.id).not.toBe(firstId);
        expect(webrtc.id).toMatch(ID);
        await expect.waitForSteps(["announce to all", "announce to all"]);
        expect(lastSent("announce").from).toBe(webrtc.id);
    });
});
