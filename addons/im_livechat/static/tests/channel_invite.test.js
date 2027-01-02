import {
    actionPanel,
    click,
    contains,
    MENU_ACTIVE_IDS,
    openDiscuss,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, mockDate, test } from "@odoo/hoot";
import { waitFor, waitForNone } from "@odoo/hoot-dom";
import { Command, serverState } from "@web/../tests/web_test_helpers";
import { defineLivechatModels } from "./livechat_test_helpers";

describe.current.tags("desktop");
defineLivechatModels();

test("Can invite a partner to a livechat channel", async () => {
    mockDate("2023-01-03 12:00:00", +1);
    const pyEnv = await startServer();
    const langIds = pyEnv["res.lang"].create([
        { code: "en_US", name: "English" },
        { code: "fr_FR", name: "French" },
        { code: "de_DE", name: "German" },
    ]);
    const expertiseIds = pyEnv["im_livechat.expertise"].create([
        { name: "pricing" },
        { name: "events" },
    ]);
    pyEnv["res.partner"].write([serverState.partnerId], { user_livechat_username: "Mitch (FR)" });
    const userId = pyEnv["res.users"].create({
        name: "James",
        livechat_lang_ids: langIds,
        livechat_expertise_ids: expertiseIds,
    });
    pyEnv["res.partner"].create({
        lang: "en_US",
        name: "James",
        user_ids: [userId],
    });
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor 20" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "Visitor 20",
        channel_member_ids: [
            Command.create({
                partner_id: serverState.partnerId,
                last_interest_dt: "2021-01-03 12:00:00",
                livechat_member_type: "agent",
            }),
            Command.create({
                guest_id: guestId,
                last_interest_dt: "2021-01-03 12:00:00",
                livechat_member_type: "visitor",
            }),
        ],
        channel_type: "livechat",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Information")}:count(1)`); // wait for auto-open of this panel
    await click("button[title='Members']");
    await click("button[title='Add People']");
    await click("input", {
        parent: [".o-discuss-ChannelInvitation-selectable", { text: "James" }],
    });
    await waitFor(
        ".o-discuss-ChannelInvitation-selectable:contains('James English French German pricing events'):count(1)"
    );
    await click("button:enabled", { text: "Invite" });
    await contains(".o-mail-NotificationMessage", {
        text: "Mitch (FR) invited James to the channel1:00 PM",
    });
    await waitForNone(".o-discuss-ChannelInvitation");
    await contains(".o-discuss-ChannelMember", { text: "James" });
});

test("Available operators come first", async () => {
    const pyEnv = await startServer();
    pyEnv["res.partner"].create({
        name: "Harry",
        user_ids: [pyEnv["res.users"].create({ name: "Harry", im_status: "offline" })],
    });
    const ronId = pyEnv["res.partner"].create({
        name: "Ron",
        user_ids: [pyEnv["res.users"].create({ name: "Available operator", im_status: "online" })],
    });
    pyEnv["im_livechat.channel"].create({
        available_operator_ids: [Command.create({ partner_id: ronId })],
    });
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor #1" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Information")}:count(1)`); // wait for auto-open of this panel
    await click("button[title='Members']");
    await click("button[title='Add People']");
    await waitFor(".o-discuss-ChannelInvitation-selectable:count(2)");
    await contains(":nth-child(1 of .o-discuss-ChannelInvitation-selectable)", { text: "Ron" });
    await contains(":nth-child(2 of .o-discuss-ChannelInvitation-selectable)", { text: "Harry" });
});

test("Partners invited most frequently by the current user come first", async () => {
    mockDate("2023-01-03 12:00:00");
    const pyEnv = await startServer();
    pyEnv["res.partner"].create({
        name: "John",
        user_ids: [pyEnv["res.users"].create({ name: "John", im_status: "offline" })],
    });
    pyEnv["res.partner"].create({
        name: "Albert",
        user_ids: [pyEnv["res.users"].create({ name: "Albert", im_status: "offline" })],
    });
    const guestId_1 = pyEnv["mail.guest"].create({ name: "Visitor #1" });
    pyEnv["discuss.channel"].create({
        channel_type: "livechat",
        channel_member_ids: [
            Command.create({
                partner_id: serverState.partnerId,
                last_interest_dt: "2021-01-03 12:00:00",
                livechat_member_type: "agent",
            }),
            Command.create({
                guest_id: guestId_1,
                last_interest_dt: "2021-01-03 12:00:00",
                livechat_member_type: "visitor",
            }),
        ],
    });
    const guestId_2 = pyEnv["mail.guest"].create({ name: "Visitor #2" });
    pyEnv["discuss.channel"].create({
        channel_type: "livechat",
        channel_member_ids: [
            Command.create({
                partner_id: serverState.partnerId,
                last_interest_dt: "2021-01-03 11:00:00",
                livechat_member_type: "agent",
            }),
            Command.create({
                guest_id: guestId_2,
                last_interest_dt: "2021-01-03 11:00:00",
                livechat_member_type: "visitor",
            }),
        ],
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.LIVECHAT);
    await click(".o-mail-NotificationItem:has(:text('Visitor #1'))");
    await waitFor(`${actionPanel("Information")}:count(1)`); // wait for auto-open of this panel
    await click("button[name='member-list']");
    await click("button[title='Add People']");
    await click("input", { parent: [".o-discuss-ChannelInvitation-selectable", { text: "John" }] });
    await click("button:enabled", { text: "Invite" });
    await contains(".o-discuss-ChannelMember", { text: "John" });
    await click(".o-mail-NotificationItem:has(:text('Visitor #2'))");
    await waitFor(".o-mail-DiscussContent-threadName:text('Visitor #2'):count(1)");
    await click("button[name='member-list']");
    await click("button[title='Add People']");
    await waitFor(".o-discuss-ChannelInvitation-selectable:count(2)");
    await contains(":nth-child(1 of .o-discuss-ChannelInvitation-selectable)", { text: "John" });
    await contains(":nth-child(2 of .o-discuss-ChannelInvitation-selectable)", { text: "Albert" });
});

test("shows operators are in call", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor #1" });
    const [bobPartnerId] = pyEnv["res.partner"].create([
        { name: "bob", user_ids: [Command.create({ name: "bob" })] },
        { name: "john", user_ids: [Command.create({ name: "john" })] },
    ]);
    const bobChannelId = pyEnv["discuss.channel"].create({
        channel_type: "livechat",
        channel_member_ids: [
            Command.create({ partner_id: bobPartnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
    });
    const [bobMemberId] = pyEnv["discuss.channel.member"].search([
        ["partner_id", "=", bobPartnerId],
        ["channel_id", "=", bobChannelId],
    ]);
    pyEnv["discuss.channel.rtc.session"].create({
        channel_id: bobChannelId,
        channel_member_id: bobMemberId,
    });
    pyEnv["res.partner"]._compute_is_in_call();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "livechat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Information")}:count(1)`); // wait for auto-open of this panel
    await click("button[title='Members']");
    await click("[title='Add People']");
    await waitFor(".o-discuss-ChannelInvitation-selectable:contains('bob in a call'):count(1)");
    await waitFor(".o-discuss-ChannelInvitation-selectable:contains('john'):count(1)");
    await waitForNone(".o-discuss-ChannelInvitation-selectable:contains('john in a call')");
});

test("Operator invite shows livechat_username", async () => {
    const pyEnv = await startServer();
    pyEnv["res.partner"].create({
        name: "John",
        user_ids: [pyEnv["res.users"].create({ name: "John", im_status: "offline" })],
        user_livechat_username: "Johnny",
    });
    const guestId_1 = pyEnv["mail.guest"].create({ name: "Visitor #1" });
    pyEnv["discuss.channel"].create({
        channel_type: "livechat",
        channel_member_ids: [
            Command.create({
                partner_id: serverState.partnerId,
                last_interest_dt: "2021-01-03 12:00:00",
                livechat_member_type: "agent",
            }),
            Command.create({
                guest_id: guestId_1,
                last_interest_dt: "2021-01-03 12:00:00",
                livechat_member_type: "visitor",
            }),
        ],
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.LIVECHAT);
    await click(".o-mail-NotificationItem:has(:text('Visitor #1'))");
    await waitFor(`${actionPanel("Information")}:count(1)`); // wait for auto-open of this panel
    await click("button[title='Members']");
    await click("button[title='Add People']");
    await contains("input", {
        parent: [".o-discuss-ChannelInvitation-selectable", { text: "Johnny" }],
    });
});
