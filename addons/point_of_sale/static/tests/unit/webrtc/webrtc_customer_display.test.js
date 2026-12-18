import { describe, expect, test } from "@odoo/hoot";
import { waitUntil } from "@odoo/hoot-dom";
import { advanceTime } from "@odoo/hoot-mock";
import { definePosModels } from "../data/generate_model_definitions";
import { getFilledOrder } from "../utils";
import {
    T2,
    T3,
    acceptOffer,
    connectTo,
    receiveSignal,
    sendOnBus,
    setupCustomerDisplayWebrtc,
    startTerminal,
} from "./webrtc_test_utils";

// Device under test: the terminal T1. Its customer displays are simulated on the bus.

definePosModels();
describe.current.tags("desktop");

// Delay of the customer display updates, as in the PoS
const UPDATE_DELAY = 100;

test("sends the current order to a display once heard from, through the server until its channel opens", async () => {
    const relay = setupCustomerDisplayWebrtc();
    const store = await startTerminal();
    const webrtc = store.customerDisplay.network;
    store.router.currentScreen.set("ProductScreen");
    const order = await getFilledOrder(store);

    // No display: nothing goes through the server.
    await advanceTime(UPDATE_DELAY);
    expect(relay.sent).toEqual([]);

    // Another tab of the same terminal: not a display to connect to.
    sendOnBus({ type: "announce", from: T3, role: "terminal" });
    // Display T2 connects, not the tab: it gets the order over WebRTC only.
    const pc2 = await connectTo(webrtc, T2);
    expect(webrtc.peers.has(T3)).toBe(false);

    await advanceTime(UPDATE_DELAY);
    const update = pc2.channel.messages.at(-1);
    expect(update.type).toBe("customer_display_update");
    expect(update.payload.lines).toHaveLength(2);
    expect(relay.sent).toEqual([]);

    // A display heard from gets it through the server until its channel opens, without
    // waiting for the order to change.
    await receiveSignal(webrtc, { type: "announce", from: T3 });
    await advanceTime(UPDATE_DELAY);
    await waitUntil(() => relay.sent.length);
    expect(relay.sent).toHaveLength(1);
    expect(relay.sent[0].message.type).toBe("customer_display_update");
    expect(relay.sent[0].message.payload.lines).toHaveLength(2);
    expect(relay.sent[0].exclude).toEqual([T2]);

    // Its channel opens: over WebRTC only from then on.
    await waitUntil(() => webrtc.peers.get(T3)?.pc.signalingState === "have-local-offer");
    const pc3 = await acceptOffer(webrtc, T3);
    await advanceTime(UPDATE_DELAY);
    expect(pc3.channel.messages.at(-1).type).toBe("customer_display_update");
    store.customerDisplay.sendOrder(order);
    await advanceTime(UPDATE_DELAY);
    expect(relay.sent).toHaveLength(1);
});
