import {
    actionPanel,
    defineMailModels,
    openDiscuss,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, expect, test, waitFor } from "@odoo/hoot";
import { contains, mockService } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("Channel subscription is renewed when channel is manually added", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General", channel_member_ids: [] });
    await start();
    mockService("bus_service", {
        forceUpdateChannels({ fromId } = {}) {
            expect.step(fromId ? "update-channels-joined" : "update-channels");
        },
    });
    await openDiscuss(channelId);
<<<<<<< 46d43e68159f5ca17df3b4473f1f1bd763251971
    await waitFor(`${actionPanel("Members")}:count(1)`); // wait for auto-open of this panel
    await contains("[title='Add People']:count(1)").click();
    await contains(
        ".o-discuss-ChannelInvitation-selectable:has(:text('Mitchell Admin')):count(1)"
    ).click();
    await contains("button:text('Invite'):enabled:count(1)").click();
    await expect.waitForSteps(["update-channels"]);
||||||| a7b7519cc3f28da9fa18b3d43b8f42ae21ae2903
    await contains(".o-discuss-ChannelMemberList"); // wait for auto-open of this panel
    await click("[title='Add People']");
    await click(".o-discuss-ChannelInvitation-selectable:has(:text('Mitchell Admin'))");
    await click("button:text('Invite'):enabled");
    await expect.waitForSteps(["update-channels"]);
=======
    await contains(".o-discuss-ChannelMemberList"); // wait for auto-open of this panel
    await click("[title='Add People']");
    await click(".o-discuss-ChannelInvitation-selectable:has(:text('Mitchell Admin'))");
    await click("button:text('Invite'):enabled");
    await expect.waitForSteps(["update-channels", "update-channels-joined"], {
        ignoreOrder: true,
    });
>>>>>>> c932c86ec11c321d6a0b073cff5801ca101264bb
});
