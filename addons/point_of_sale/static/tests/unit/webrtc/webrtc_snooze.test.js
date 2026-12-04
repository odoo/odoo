import { describe, expect, test } from "@odoo/hoot";
import { waitUntil } from "@odoo/hoot-dom";
import { advanceTime } from "@odoo/hoot-mock";
import { onRpc } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { definePosModels } from "../data/generate_model_definitions";
import {
    MARGIN,
    T2,
    connectTo,
    loggedErrors,
    receiveRelay,
    setupWebrtc,
    startDevice,
} from "./webrtc_test_utils";

// Device under test: T1. An order notification closed on a device is closed on the others,
// over WebRTC or through the server.

definePosModels();

// Orders with a notification
const ORDER = { id: 7 };
const OTHER_ORDER = { id: 8 };

// How long an order snoozed on another device doesn't notify
const SNOOZED_ORDER_DELAY = 5 * 60 * 1000;

// Relayed after the checked messages: once it is, they would have been.
const DONE = { type: "text", text: "Done" };

/**
 * Replaces the sound and the notifications of the device synchronisation by
 * fakes. Like the real service, closing a notification calls its `onClose`.
 *
 * @param {Object} deviceSync
 * @returns {{ open: Set<number>, playing: string|null, stopped: string[] }}
 *  ids of the orders with an open notification, sound playing, sounds stopped
 */
function fakeNotifications(deviceSync) {
    const state = { open: new Set(), playing: null, stopped: [] };
    patch(deviceSync, {
        sound: {
            play: (sound) => (state.playing = sound),
            stop: (sound) => {
                state.stopped.push(sound);
                state.playing = null;
            },
        },
        notification: {
            add: (orderId, options) => {
                state.open.add(orderId);
                return () => state.open.delete(orderId) && options.onClose?.();
            },
        },
    });
    return state;
}

/**
 * Shows the notification of `order`, its id as message.
 *
 * @param {Object} deviceSync
 * @param {{ id: number }} order
 */
function notify(deviceSync, order) {
    deviceSync.displayNotification(order, { message: order.id, name: "Review", onClick() {} });
}

/**
 * The user closes the notification of `order`.
 *
 * @param {Object} deviceSync
 * @param {{ id: number }} order
 */
function closeByUser(deviceSync, order) {
    deviceSync.orderNotifications.get(order.id)();
}

/**
 * @param {import("./webrtc_fakes").FakeRTCPeerConnection} pc
 * @returns {Object[]} snooze messages sent over the channel of `pc`
 */
function snoozesSent(pc) {
    return pc.channel.messages.filter((message) => message.type === "snooze");
}

describe("order notifications", () => {
    test("snoozes a notification closed by the user on the other devices", async () => {
        // The server no longer relays it through a model method.
        let snoozeRpcs = 0;
        onRpc("pos.order", "snooze_notification", () => snoozeRpcs++);
        const { relay } = setupWebrtc();
        const { deviceSync, webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const state = fakeNotifications(deviceSync);
        notify(deviceSync, ORDER);
        expect(state.playing).toBe("order-receive-tone");
        closeByUser(deviceSync, ORDER);
        expect([...state.open]).toEqual([]);
        expect(state.stopped).toEqual(["order-receive-tone"]);
        const snooze = { type: "snooze", orderId: ORDER.id };
        expect(snoozesSent(pc)).toEqual([snooze]);
        await waitUntil(() => relay.sent.length);
        expect(relay.sent.map(({ message, exclude }) => [message, exclude])).toEqual([
            [snooze, [T2]],
        ]);
        expect(snoozeRpcs).toBe(0);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("closes the notification snoozed on another device over WebRTC, and stops the sound", async () => {
        // Closed here without being sent again: the other devices got it from the sender.
        const { relay } = setupWebrtc();
        const { deviceSync, webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        const state = fakeNotifications(deviceSync);
        notify(deviceSync, ORDER);
        pc.channel.receive({ type: "snooze", orderId: ORDER.id });
        expect([...state.open]).toEqual([]);
        expect(state.stopped).toEqual(["order-receive-tone"]);
        webrtc.broadcast(DONE);
        await waitUntil(() => relay.sent.length);
        expect(snoozesSent(pc)).toEqual([]);
        expect(relay.sent.map(({ message }) => message)).toEqual([DONE]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("closes the notification snoozed on another device through the server", async () => {
        const { relay } = setupWebrtc();
        const { deviceSync, webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const state = fakeNotifications(deviceSync);
        notify(deviceSync, ORDER);
        await receiveRelay(webrtc, { from: T2, message: { type: "snooze", orderId: ORDER.id } });
        expect([...state.open]).toEqual([]);
        expect(state.stopped).toEqual(["order-receive-tone"]);
        webrtc.broadcast(DONE);
        await waitUntil(() => relay.sent.length);
        expect(relay.sent.map(({ message }) => message)).toEqual([DONE]);
    });

    test("ignores the snooze of an order without notification on this device", async () => {
        // E.g. already closed here, or never shown.
        setupWebrtc();
        const { deviceSync, webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const state = fakeNotifications(deviceSync);
        notify(deviceSync, ORDER);
        await receiveRelay(webrtc, {
            from: T2,
            message: { type: "snooze", orderId: OTHER_ORDER.id },
        });
        expect([...state.open]).toEqual([ORDER.id]);
        expect(state.playing).toBe("order-receive-tone");
        expect(state.stopped).toEqual([]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("ignores a snooze without a valid order id", async () => {
        setupWebrtc();
        const { deviceSync, webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const snoozed = [];
        patch(deviceSync, { snoozeNotification: (orderId) => snoozed.push(orderId) });
        for (const orderId of [String(ORDER.id), 7.5, null, undefined, ORDER.id]) {
            await receiveRelay(webrtc, { from: T2, message: { type: "snooze", orderId } });
        }
        // Only the last one is an order id.
        expect(snoozed).toEqual([ORDER.id]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("doesn't notify an order snoozed on another device before it arrived here", async () => {
        // The snooze came over WebRTC before this device synced the order.
        setupWebrtc();
        const { deviceSync, webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const state = fakeNotifications(deviceSync);
        await receiveRelay(webrtc, { from: T2, message: { type: "snooze", orderId: ORDER.id } });
        notify(deviceSync, ORDER);
        expect([...state.open]).toEqual([]);
        expect(state.playing).toBe(null);
        // The other orders still notify.
        notify(deviceSync, OTHER_ORDER);
        expect([...state.open]).toEqual([OTHER_ORDER.id]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("notifies a snoozed order again 5 minutes after the snooze", async () => {
        setupWebrtc();
        const { deviceSync, webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const state = fakeNotifications(deviceSync);
        await receiveRelay(webrtc, { from: T2, message: { type: "snooze", orderId: ORDER.id } });
        await advanceTime(SNOOZED_ORDER_DELAY - MARGIN);
        notify(deviceSync, ORDER);
        expect([...state.open]).toEqual([]);
        await advanceTime(MARGIN);
        notify(deviceSync, ORDER);
        expect([...state.open]).toEqual([ORDER.id]);
    });

    test("counts the 5 minutes from the last snooze of an order", async () => {
        setupWebrtc();
        const { deviceSync, webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const state = fakeNotifications(deviceSync);
        const snooze = { type: "snooze", orderId: ORDER.id };
        await receiveRelay(webrtc, { from: T2, message: snooze });
        await advanceTime(SNOOZED_ORDER_DELAY - MARGIN);
        await receiveRelay(webrtc, { from: T2, message: snooze });
        await advanceTime(MARGIN);
        notify(deviceSync, ORDER);
        expect([...state.open]).toEqual([]);
    });

    test("notifies again an order whose notification the user closed here", async () => {
        // Only a snooze from another device is remembered.
        setupWebrtc();
        const { deviceSync, webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const state = fakeNotifications(deviceSync);
        notify(deviceSync, ORDER);
        closeByUser(deviceSync, ORDER);
        notify(deviceSync, ORDER);
        expect([...state.open]).toEqual([ORDER.id]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });
});
