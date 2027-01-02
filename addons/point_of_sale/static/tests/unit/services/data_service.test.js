import { test, expect, describe } from "@odoo/hoot";
import { Deferred } from "@odoo/hoot-mock";
import { getFilledOrder, setupPosEnv } from "../utils";
import { definePosModels } from "../data/generate_model_definitions";
import { onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";

definePosModels();

describe("data_service", () => {
    test("localDeleteCascade", async () => {
        const store = await setupPosEnv();
        const data = store.data;
        const order = await getFilledOrder(store);

        expect(store.models["pos.order"].length).toBe(1);
        expect(store.models["pos.order.line"].length).toBe(2);
        data.localDeleteCascade(order);
        expect(store.models["pos.order"].length).toBe(0);
        expect(store.models["pos.order.line"].length).toBe(0);
    });

    test("websocket reconnections don't duplicate the notification listeners", async () => {
        const store = await setupPosEnv();
        const bus = store.data.bus;
        let addedListeners = 0;
        patchWithCleanup(bus, {
            addChannel(channel) {
                if (channel === odoo.access_token) {
                    expect.step("addChannel");
                }
                return super.addChannel(...arguments);
            },
            subscribe() {
                addedListeners++;
                return super.subscribe(...arguments);
            },
            unsubscribe() {
                addedListeners--;
                return super.unsubscribe(...arguments);
            },
        });

        // Going offline then online again triggers a "BUS:CONNECT" event on each reconnection
        bus.trigger("BUS:CONNECT");
        bus.trigger("BUS:CONNECT");
        expect.verifySteps(["addChannel", "addChannel"]);
        expect(addedListeners).toBe(0);
    });

    test("stays offline until the server answers", async () => {
        const store = await setupPosEnv();
        const answer = new Deferred();
        onRpc("/pos/ping", () => answer);
        store.data.network.offline = true;

        const check = store.data.checkConnectivity();
        expect(store.data.network.offline).toBe(true);
        answer.resolve(true);
        await check;
        expect(store.data.network.offline).toBe(false);

        // An error is also an answer
        onRpc("/pos/ping", () => {
            throw new Error("Session expired");
        });
        store.data.network.offline = true;
        await store.data.checkConnectivity();
        expect(store.data.network.offline).toBe(false);
    });
});
