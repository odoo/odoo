import {
    actionPanel,
    defineMailModels,
    mockGetMedia,
    openDiscuss,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, test, waitFor, waitForNone } from "@odoo/hoot";

import { Command, contains, serverState } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("Start Call in a channel stays inline (not fullscreen)", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Start Call']:count(1)").click();
    await waitFor(".o-mail-Discuss .o-discuss-Call:count(1)");
});

test("Start Video Call in a channel opens the fullscreen meeting view", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Start Video Call']:count(1)").click();
    await waitFor(".o-mail-Meeting .o-discuss-Call:count(1)");
});

test("the members of a meeting are listed with those in the call apart", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Start Video Call']:count(1)").click();
    await waitFor(".o-mail-MeetingSideActions button[title='Chat']:count(1)");
    await contains(".o-mail-MeetingSideActions button[title='Members']:count(1)").click();
    await waitFor(`${actionPanel("Members")} h6:text('In this call - 1'):count(1)`);
});

test("meeting More opens the notification settings in a closable panel", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Start Video Call']:count(1)").click();
    await contains(".o-mail-MeetingSideActions button[name^='more-action']:count(1)").click();
    await contains(".o-dropdown--menu button[name='notification-settings']:count(1)").click();
    await waitFor(`${actionPanel("Notification Settings")}:count(1)`);
    await contains(
        `${actionPanel("Notification Settings")} button[title='Close panel']:count(1)`
    ).click();
    await waitForNone(actionPanel("Notification Settings"));
});

test("Start Call in a group chat stays inline (not fullscreen)", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Marc" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "group",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Start Call']:count(1)").click();
    await waitFor(".o-mail-Discuss .o-discuss-Call:count(1)");
});

test("Start Call in a chat stays inline (not fullscreen)", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Marc" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Start Call']:count(1)").click();
    await waitFor(".o-mail-Discuss .o-discuss-Call:count(1)");
});

test("Start Video Call in a group chat opens the fullscreen meeting view", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Marc" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "group",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Start Video Call']:count(1)").click();
    await waitFor(".o-mail-Meeting .o-discuss-Call:count(1)");
});
