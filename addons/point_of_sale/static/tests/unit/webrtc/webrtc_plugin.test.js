import { describe, expect, test } from "@odoo/hoot";
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";
import { definePosModels } from "../data/generate_model_definitions";
import {
    HELLO,
    MAX_TEXT_LENGTH,
    T1,
    T2,
    T3,
    acceptOffer,
    addMessageHandlerOnStart,
    connectFrom,
    connectTo,
    lastSent,
    loggedErrors,
    messageLogs,
    receiveSignal,
    setupWebrtc,
    startDevice,
} from "./webrtc_test_utils";

// Device under test: T1 (offers), or T2 with `setupWebrtc({ id: T2 })` (answers).

definePosModels();
describe.current.tags("desktop");

describe("messages", () => {
    // The broadcasts here are WebRTC only (`relay: false`): the relay is tested apart.

    test("sends a message only to the devices whose channel is open, and logs the others", async () => {
        // Not kept for later: a late message could be outdated.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const pc2 = await connectTo(webrtc, T2);
        // T3 announces itself: its connection is in progress.
        await receiveSignal(webrtc, { type: "announce", from: T3 });
        await expect.waitForSteps(["announce to all", `offer to ${T2}`, `offer to ${T3}`]);
        const pc3 = webrtc.peers.get(T3).pc;
        expect(pc3.channel.readyState).toBe("connecting");
        webrtc.broadcast({ type: "log", text: "Hi" }, { relay: false });
        expect(pc2.channel.messages.at(-1)).toEqual({ type: "log", text: "Hi" });
        expect(pc3.channel.sent).toEqual([]);
        expect(messageLogs(webrtc)).toEqual([
            `sent "${HELLO}"`,
            `sent "Hi"`,
            `not sent "Hi": channel connecting`,
        ]);
        // T3's channel opens: it gets only HELLO.
        await acceptOffer(webrtc, T3);
        expect(pc3.channel.messages).toEqual([{ type: "log", text: HELLO }]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("ignores an invalid message and keeps the connection, cuts a long text in the logs", async () => {
        // E.g. a device running another version of the PoS.
        setupWebrtc();
        const { configNetwork: webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.channel.receiveRaw("not json");
        pc.channel.receiveRaw("null");
        // No type; a log text that isn't a string is logged as one.
        pc.channel.receive({ type: 1 });
        pc.channel.receive({ type: "log" });
        pc.channel.receive({ type: "log", text: 5 });
        pc.channel.receive({ type: "log", text: "Hi" });
        // A long text (e.g. a whole order note): cut in the logs, but sent whole.
        const text = "a".repeat(MAX_TEXT_LENGTH - 10) + "b".repeat(20);
        const cut = `"${"a".repeat(MAX_TEXT_LENGTH - 10)}${"b".repeat(10)}…" (${
            MAX_TEXT_LENGTH + 10
        } chars)`;
        webrtc.broadcast({ type: "log", text }, { relay: false });
        pc.channel.receive({ type: "log", text });
        expect(pc.channel.messages.at(-1)).toEqual({ type: "log", text });
        expect(messageLogs(webrtc)).toEqual([
            `sent "${HELLO}"`,
            ...Array(3).fill("ignored invalid message"),
            `received "undefined"`,
            `received "5"`,
            `received "Hi"`,
            `sent ${cut}`,
            `received ${cut}`,
        ]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("passes a message to the only handler of its type, with its device, and keeps the connection when the handler fails or is missing", async () => {
        setupWebrtc();
        const received = [];
        addMessageHandlerOnStart("foo", (message, peerId) => received.push([message, peerId]));
        // One feature's bug must not break the channel for the others.
        addMessageHandlerOnStart("fail", () => {
            throw new Error("Handler bug");
        });
        const { configNetwork: webrtc } = await startDevice();
        // E.g. two features using the same type by mistake: the first handler is kept.
        expect(() => webrtc.messages.addHandler("foo", () => {})).toThrow(
            'WebRTC: a handler already exists for "foo"'
        );
        // A message arriving before its handler would be lost.
        expect(() => webrtc.addMessageHandler("bar", () => {})).toThrow(
            'WebRTC: handler "bar" added after the network started'
        );
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        pc.channel.receive({ type: "fail", value: 1 });
        pc.channel.receive({ type: "fail", value: 2 });
        pc.channel.receive({ type: "foo", value: 1 });
        // E.g. sent by a newer version of the PoS: ignored.
        pc.channel.receive({ type: "bar" });
        expect(received).toEqual([[{ type: "foo", value: 1 }, T2]]);
        expect(loggedErrors(webrtc)).toEqual(
            Array(2).fill('Failed to handle the message of type "fail": Handler bug')
        );
        expect(messageLogs(webrtc)).toEqual([`sent "${HELLO}"`, `ignored "bar": no handler`]);
        expect(webrtc.peers.get(T2).pc).toBe(pc);
        expect(pc.closed).toBe(false);
    });

    test("ignores the messages of a replaced connection", async () => {
        // A message still on its way must not affect the replacing connection.
        setupWebrtc({ id: T2 });
        const { configNetwork: webrtc } = await startDevice();
        const oldPc = await connectFrom(webrtc, T1);
        const oldChannel = webrtc.peers.get(T1).channel;
        // T1 rebuilds the connection: a new offer replaces the old one.
        const pc = await connectFrom(webrtc, T1, { attempt: 2 });
        await expect.waitForSteps(["announce to all", `answer to ${T1}`, `answer to ${T1}`]);
        expect(oldPc.closed).toBe(true);
        // Closed, the old channel drops messages: only one already on its way could come.
        expect(oldChannel.readyState).toBe("closed");
        const deliver = (message) => oldChannel.onmessage({ data: JSON.stringify(message) });
        deliver({ type: "log", text: "Old" });
        deliver({ type: "bye" });
        expect(webrtc.peers.get(T1)?.pc).toBe(pc);
        expect(pc.closed).toBe(false);
        expect(webrtc.peerStates().get(T1)).toBe("connected");
        expect(messageLogs(webrtc)).not.toInclude(`received "Old"`);
        expect(loggedErrors(webrtc)).toEqual([]);
    });
});

describe("device id", () => {
    // Only ids ending with the session's tag are relayed: no impersonation.
    const TAG = "0123456789abcdef";
    const ID = new RegExp(`^[0-9a-f]{8}-[0-9a-f-]{27}\\.${TAG}$`);

    test("ends with the tag of its session, which the logs leave out, also with a new id back from the back/forward cache", async () => {
        patch(session, { pos_webrtc_session_tag: TAG });
        setupWebrtc({ id: null });
        const { configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        expect(webrtc.id).toMatch(ID);
        expect(lastSent("announce").from).toBe(webrtc.id);
        expect(webrtc.logger.shortId(webrtc.id)).toBe(webrtc.id.slice(0, 8));
        const firstId = webrtc.id;
        window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
        window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
        expect(webrtc.id).not.toBe(firstId);
        expect(webrtc.id).toMatch(ID);
        await expect.waitForSteps(["announce to all"]);
        expect(lastSent("announce").from).toBe(webrtc.id);
    });
});
