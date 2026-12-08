import { BusPlugin } from "@bus/services/bus_plugin";
import {
    actionPanel,
    defineMailModels,
    openDiscuss,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, expect, test, waitFor } from "@odoo/hoot";
import { contains } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

describe.current.tags("desktop");
defineMailModels();

test("Channel subscription is renewed when channel is manually added", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General", channel_member_ids: [] });
    await start();
<<<<<<< 70b25d83915d895dc2818372ab5cc6188b15b04a
    patch(BusPlugin.prototype, {
        forceUpdateChannels() {
            expect.step("update-channels");
            return super.forceUpdateChannels(...arguments);
||||||| 42816fa84feaa6cfe1bd5f1cc29ce00be25b387a
    mockService("bus_service", {
        forceUpdateChannels() {
            expect.step("update-channels");
=======
    mockService("bus_service", {
        forceUpdateChannels({ fromId } = {}) {
            expect.step(fromId ? "update-channels-joined" : "update-channels");
>>>>>>> f0e11aa3dbaf10cdba49170f9dabada9e16b6f13
        },
    });
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // wait for auto-open of this panel
    await contains("[title='Add People']:count(1)").click();
    await contains(
        ".o-discuss-ChannelInvitation-selectable:has(:text('Mitchell Admin')):count(1)"
    ).click();
    await contains("button:text('Invite'):enabled:count(1)").click();
    await expect.waitForSteps(["update-channels", "update-channels-joined"], {
        ignoreOrder: true,
    });
});
