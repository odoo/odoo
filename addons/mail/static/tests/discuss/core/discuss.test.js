import { stepWorkerActions } from "@bus/../tests/bus_test_helpers";
import { onWebsocketEvent } from "@bus/../tests/mock_websocket";
import { BusPlugin } from "@bus/services/bus_plugin";
import { WebsocketWorker } from "@bus/workers/websocket_worker";
import {
    actionPanel,
    defineMailModels,
    openDiscuss,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, expect, test } from "@odoo/hoot";
import { advanceTime, freezeTime, tick, waitFor, waitForNone } from "@odoo/hoot-dom";
import { contains, getService, makeTestApp } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

describe.current.tags("desktop");
defineMailModels();

test("Member list and Pinned Messages Panel menu are exclusive", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // member list open by default
    await contains("[title='Pinned Messages']:count(1)").click();
    await waitFor(`${actionPanel("Pinned Messages")}:count(1)`);
    await waitForNone(actionPanel("Members"));
});

test("subscribe to presence channels according to store data", async () => {
    // Channel updates are batched until time is explicitly advanced
    freezeTime();
    let startBus;
    patch(BusPlugin.prototype, {
        setup() {
            super.setup();
            startBus = () => this.start();
        },
    });
    await makeTestApp();
    const store = getService("mail.store");
    stepWorkerActions(["BUS:ADD_CHANNEL", "BUS:DELETE_CHANNEL"]);
    getService(BusPlugin).addEventListener("BUS:CONNECT", () => expect.step("BUS:CONNECT"));
    onWebsocketEvent("subscribe", (data) => expect.step(`subscribe - [${data.channels}]`));
    // Should not subscribe to presences as bus service is not started.
    store["res.partner"].insert({ id: 1, name: "Partner 1", user_ids: [1] });
    store["res.partner"].insert({ id: 2, name: "Partner 2", user_ids: [2] });
    store["res.users"].insert({ id: 1, name: "User 1" });
    store["res.users"].insert({ id: 2, name: "User 2" });
    await tick();
    expect.waitForSteps([]);
    // Starting the bus should subscribe to known presence channels.
    startBus();
    await expect.waitForSteps(["BUS:ADD_CHANNEL", "BUS:ADD_CHANNEL", "BUS:CONNECT"]);
    await advanceTime(WebsocketWorker.OUTGOING_BATCH_DELAY);
    expect.verifySteps(["subscribe - [odoo-presence-res.users_1,odoo-presence-res.users_2]"]);
    // Discovering new presence channels should refresh the subscription.
    store["mail.guest"].insert({ id: 1 });
    await expect.waitForSteps(["BUS:ADD_CHANNEL"]);
    await advanceTime(WebsocketWorker.OUTGOING_BATCH_DELAY);
    expect.verifySteps([
        "subscribe - [odoo-presence-mail.guest_1,odoo-presence-res.users_1,odoo-presence-res.users_2]",
    ]);
    // Updating "im_status_access_token" should replace the token-less channel.
    store["mail.guest"].insert({ id: 1, im_status_access_token: "token" });
    await expect.waitForSteps(["BUS:DELETE_CHANNEL", "BUS:ADD_CHANNEL"]);
    await advanceTime(WebsocketWorker.OUTGOING_BATCH_DELAY);
    expect.verifySteps([
        "subscribe - [odoo-presence-mail.guest_1-token,odoo-presence-res.users_1,odoo-presence-res.users_2]",
    ]);
});
