import { describe, expect, test } from "@odoo/hoot";
import { waitUntil } from "@odoo/hoot-dom";
import { advanceTime } from "@odoo/hoot-mock";
import { patch } from "@web/core/utils/patch";
import { definePosModels } from "../data/generate_model_definitions";
import { fakeNotifications } from "./webrtc_fakes";
import {
    MARGIN,
    T2,
    closeByUser,
    connectTo,
    hearFrom,
    loggedErrors,
    notify,
    receiveRelay,
    relayed,
    setupWebrtc,
    snoozesSent,
    startDevice,
} from "./webrtc_test_utils";

// Device under test: T1. An order notification closed on a device is closed on the others,
// over WebRTC or through the server.

definePosModels();
describe.current.tags("desktop");

// Orders with a notification
const ORDER = { id: 7 };
const OTHER_ORDER = { id: 8 };

// How long a snooze from another device is kept, unused
const SNOOZED_ORDER_DELAY = 5 * 60 * 1000;

// Relayed after the checked messages: once it is, they would have been.
const DONE = { type: "log", text: "Done" };

describe("order notifications", () => {
    test("snoozes a notification closed by the user on the other devices", async () => {
        const { relay } = setupWebrtc();
        const { deviceSync, configNetwork: webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        await hearFrom(webrtc);
        const state = fakeNotifications(deviceSync);
        notify(deviceSync, ORDER);
        expect(state.playing).toBe("order-receive-tone");
        closeByUser(deviceSync, ORDER);
        expect([...state.open]).toEqual([]);
        expect(state.stopped).toEqual(["order-receive-tone"]);
        const snooze = { type: "snooze", orderId: ORDER.id };
        expect(snoozesSent(pc)).toEqual([snooze]);
        await waitUntil(() => relay.sent.length);
        expect(relayed(relay)).toEqual([[snooze, [T2]]]);
        // Only a snooze from another device is remembered: a change of the order notifies again.
        notify(deviceSync, ORDER);
        expect([...state.open]).toEqual([ORDER.id]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("closes the notification snoozed on another device, and stops the sound", async () => {
        // Over WebRTC or through the server, the same handler. Closed here without being sent
        // again: the other devices got it from the sender.
        const { relay } = setupWebrtc();
        const { deviceSync, configNetwork: webrtc } = await startDevice();
        const pc = await connectTo(webrtc, T2);
        await expect.waitForSteps(["announce to all", `offer to ${T2}`]);
        await hearFrom(webrtc);
        const state = fakeNotifications(deviceSync);
        notify(deviceSync, ORDER);
        pc.channel.receive({ type: "snooze", orderId: ORDER.id });
        expect([...state.open]).toEqual([]);
        expect(state.stopped).toEqual(["order-receive-tone"]);
        webrtc.broadcast(DONE);
        await waitUntil(() => relay.sent.length);
        expect(snoozesSent(pc)).toEqual([]);
        expect(relay.sent.map(({ message }) => message)).toEqual([DONE]);
        // Not remembered: a change of the order notifies again.
        notify(deviceSync, ORDER);
        expect([...state.open]).toEqual([ORDER.id]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("ignores a snooze without a valid order id", async () => {
        setupWebrtc();
        const { deviceSync, configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const snoozed = [];
        patch(deviceSync, { rememberSnoozedOrder: (orderId) => snoozed.push(orderId) });
        for (const orderId of [String(ORDER.id), 7.5, null, undefined, ORDER.id]) {
            await receiveRelay(webrtc, { sender: T2, message: { type: "snooze", orderId } });
        }
        // Only the last one is an order id.
        expect(snoozed).toEqual([ORDER.id]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("skips once an order snoozed on another device before it notified here, without touching the other notifications", async () => {
        // The snooze came before this device synced the order, or after it was closed here.
        setupWebrtc();
        const { deviceSync, configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const state = fakeNotifications(deviceSync);
        const snooze = { type: "snooze", orderId: ORDER.id };
        await receiveRelay(webrtc, { sender: T2, message: snooze });
        // The other orders still notify.
        notify(deviceSync, OTHER_ORDER);
        expect([...state.open]).toEqual([OTHER_ORDER.id]);
        // Snoozed again: the other notification stays open, with its sound.
        await receiveRelay(webrtc, { sender: T2, message: snooze });
        expect([...state.open]).toEqual([OTHER_ORDER.id]);
        expect(state.playing).toBe("order-receive-tone");
        expect(state.stopped).toEqual([]);
        // The order notifies: skipped.
        notify(deviceSync, ORDER);
        expect([...state.open]).toEqual([OTHER_ORDER.id]);
        // Skipped once: a change of the order notifies again.
        notify(deviceSync, ORDER);
        expect([...state.open]).toEqual([OTHER_ORDER.id, ORDER.id]);
        expect(loggedErrors(webrtc)).toEqual([]);
    });

    test("forgets a snooze still unused 5 minutes after the last one of the order", async () => {
        // E.g. a second snooze of an order already closed here.
        setupWebrtc();
        const { deviceSync, configNetwork: webrtc } = await startDevice();
        await expect.waitForSteps(["announce to all"]);
        const state = fakeNotifications(deviceSync);
        const snooze = { type: "snooze", orderId: ORDER.id };
        // Snoozed again before the 5 minutes: still skipped 5 minutes after the first one.
        await receiveRelay(webrtc, { sender: T2, message: snooze });
        await advanceTime(SNOOZED_ORDER_DELAY - MARGIN);
        await receiveRelay(webrtc, { sender: T2, message: snooze });
        await advanceTime(MARGIN);
        notify(deviceSync, ORDER);
        expect([...state.open]).toEqual([]);
        // Snoozed, unused for 5 minutes: forgotten, the order notifies.
        await receiveRelay(webrtc, { sender: T2, message: snooze });
        await advanceTime(SNOOZED_ORDER_DELAY);
        notify(deviceSync, ORDER);
        expect([...state.open]).toEqual([ORDER.id]);
    });
});
