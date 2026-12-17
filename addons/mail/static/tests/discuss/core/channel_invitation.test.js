import {
    actionPanel,
    click,
    contains as mailContains,
    defineMailModels,
    insertText,
    mockGetMedia,
    openDiscuss,
    setupChatHub,
    start,
    startServer,
    MENU_ACTIVE_IDS,
} from "@mail/../tests/mail_test_helpers";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { describe, test, waitFor, waitForNone } from "@odoo/hoot";
import { mockDate } from "@odoo/hoot-mock";
import {
    Command,
    contains,
    getService,
    serverState,
    withUser,
} from "@web/../tests/web_test_helpers";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { user } from "@web/core/user";

describe.current.tags("desktop");
defineMailModels();

test("Can invite people from member panel", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        email: "testpartner@odoo.com",
        name: "TestPartner",
    });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // wait for auto-open of this panel
    await contains("button[title='Add People']:count(1)").click();
});

test("can invite users in channel from chat window", async () => {
    mockDate("2025-01-01 12:00:00", +1);
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        email: "testpartner@odoo.com",
        name: "TestPartner",
    });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_type: "channel",
    });
    setupChatHub({ opened: [channelId] });
    await start();
    // dropdown requires an extra delay before click (because handler is registered in useEffect)
    await waitFor("[title='Open Actions Menu']:count(1)");
    await contains("[title='Open Actions Menu']:count(1)").click();
    await contains(".o-dropdown-item:text('Invite People'):count(1)").click();
    const invitePanel = actionPanel('Invite people to the channel "TestChannel"');
    await waitFor(`${invitePanel}:count(1)`);
    await contains(
        ".o-discuss-ChannelInvitation-selectable:has(:text('TestPartner')):count(1)"
    ).click();
    await contains(`${invitePanel} button:text('Invite'):enabled:count(1)`).click();
    await waitForNone(invitePanel);
    const [{ date }] = pyEnv["mail.message"].search_read([["res_id", "=", channelId]]);
    const time = deserializeDateTime(date).toLocaleString(luxon.DateTime.TIME_SIMPLE, {
        locale: user.lang,
    });
    await waitFor(
        `.o-mail-Thread .o-mail-NotificationMessage:text('Mitchell Admin invited TestPartner to the channel${time}'):count(1)`
    );
});

test("should be able to search for a new user to invite from an existing chat", async () => {
    const pyEnv = await startServer();
    const partnerId_1 = pyEnv["res.partner"].create({
        email: "testpartner@odoo.com",
        name: "TestPartner",
    });
    const partnerId_2 = pyEnv["res.partner"].create({
        email: "testpartner2@odoo.com",
        name: "TestPartner2",
    });
    pyEnv["res.users"].create({ partner_id: partnerId_1 });
    pyEnv["res.users"].create({ partner_id: partnerId_2 });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId_1 }),
        ],
        channel_type: "channel",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // wait for auto-open of this panel
    await contains("button[title='Add People']:count(1)").click();
    await insertText(".o-discuss-ChannelInvitation-search", "TestPartner2");
    await waitFor(".o-discuss-ChannelInvitation-selectable:has(:text('TestPartner2')):count(1)");
});

test("Can quick unselect people from the channel invitation", async () => {
    const pyEnv = await startServer();
    const partnerId_1 = pyEnv["res.partner"].create({
        email: "testpartner@odoo.com",
        name: "TestPartner",
    });
    const partnerId_2 = pyEnv["res.partner"].create({
        email: "testpartner2@odoo.com",
        name: "TestPartner2",
    });
    pyEnv["res.users"].create({ partner_id: partnerId_1 });
    pyEnv["res.users"].create({ partner_id: partnerId_2 });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId_1 }),
        ],
        channel_type: "channel",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // wait for auto-open of this panel
    await click("button[title='Add People']");
    await click(".o-discuss-ChannelInvitation-selectable:has(:text('TestPartner2'))");
    await click(".o-discuss-ChannelInvitation-selectable:has(:text('TestPartner2')).o-selected");
    const selectedButtonsSelector = ".o-discuss-ChannelInvitation-selectedList button";
    await waitFor(`${selectedButtonsSelector}:count(1)`);
    await waitFor(".o-discuss-ChannelInvitation-selectedList button:text(TestPartner2):count(1)");
    await waitFor(
        ".o-discuss-ChannelInvitation-selectedList button:text(TestPartner2) [data-icon='close_small']:count(1)"
    );
    await click(".o-discuss-ChannelInvitation-selectedList button:text(TestPartner2)");
    await click(
        ".o-discuss-ChannelInvitation-selectable:has(:text('TestPartner2')):not(.o-selected)"
    );
    await waitForNone(selectedButtonsSelector);
});

test("Invitation form should display channel group restriction", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        email: "testpartner@odoo.com",
        name: "TestPartner",
    });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const groupId = pyEnv["res.groups"].create({
        name: "testGroup",
    });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_type: "channel",
        group_public_id: groupId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // wait for auto-open of this panel
    await contains("button[title='Add People']:count(1)").click();
    await mailContains(
        ".o-discuss-ChannelInvitation div:text('Access restricted to group \"testGroup\"')",
        {
            after: ["button [data-icon='content_copy']"],
        }
    );
});

test("should be able to create a new group chat from an existing chat", async () => {
    const pyEnv = await startServer();
    const partnerId_1 = pyEnv["res.partner"].create({
        email: "testpartner@odoo.com",
        name: "TestPartner",
    });
    const partnerId_2 = pyEnv["res.partner"].create({
        email: "testpartner2@odoo.com",
        name: "TestPartner2",
    });
    pyEnv["res.users"].create({ partner_id: partnerId_1 });
    pyEnv["res.users"].create({ partner_id: partnerId_2 });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId_1 }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-DiscussContent-header button[title='Invite People']:count(1)").click();
    await waitFor(`${actionPanel("Invite people")}:count(1)`);
    await insertText(".o-discuss-ChannelInvitation-search", "TestPartner2");
    await contains(
        ".o-discuss-ChannelInvitation-selectable:has(:text('TestPartner2')):count(1)"
    ).click();
    await contains("button:text('Create Group Chat'):enabled:count(1)").click();
    await waitForNone(actionPanel("Invite people"));
    await waitFor(
        ".o-mail-NotificationItem:has(:text('Mitchell Admin, TestPartner, and TestPartner2')):count(1)"
    );
});

test("unnamed group chat should display correct name just after being invited", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        email: "jane@example.com",
        name: "Jane",
    });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId });
    const [, channelId] = pyEnv["discuss.channel"].create([
        { name: "General" },
        {
            channel_member_ids: [Command.create({ partner_id: partnerId })],
            channel_type: "group",
        },
    ]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem:has(:text('General')):count(1)");
    await contains(".o-mail-MessagingMenu-tab[data-id='chat']:count(1)").click();
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Chats')).active:count(1)");
    await waitForNone(".o-mail-NotificationItem:has(:text('Jane and Mitchell Admin'))");
    const currentUserId = serverState.userId;
    await withUser(userId, () =>
        getService(StorePlugin).store.fetchStoreData("/discuss/channel/add_members", {
            channel_id: channelId,
            user_ids: [currentUserId],
        })
    );
    await waitFor(".o-mail-NotificationItem:has(:text('Jane and Mitchell Admin')):count(1)");
});

test("invite user to self chat opens DM chat with user", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "TestGuest" });
    const partnerId_1 = pyEnv["res.partner"].create({
        email: "testpartner@odoo.com",
        name: "TestPartner",
    });
    pyEnv["res.users"].create({ partner_id: partnerId_1 });
    const [selfChatId] = pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
            channel_type: "chat",
        },
        {
            channel_member_ids: [
                Command.create({ partner_id: partnerId_1 }),
                Command.create({ partner_id: serverState.partnerId }),
            ],
            channel_type: "group",
        },
        {
            // group chat with guest as correspondent for coverage of no crash
            channel_member_ids: [
                Command.create({ guest_id: guestId }),
                Command.create({ partner_id: serverState.partnerId }),
            ],
            channel_type: "group",
        },
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId_1 }),
            ],
            channel_type: "chat",
        },
    ]);
    await start();
    await openDiscuss(selfChatId);
    await waitFor(".o-mail-NotificationItem:has(:text('Mitchell Admin')):count(1)"); // self-chat
    await waitFor(".o-mail-NotificationItem:has(:text('TestPartner and Mitchell Admin')):count(1)");
    await waitFor(".o-mail-NotificationItem:has(:text('TestGuest and Mitchell Admin')):count(1)");
    await waitFor(".o-mail-NotificationItem:has(:text('TestPartner')):count(1)");
    await contains(".o-mail-DiscussContent-header button[title='Invite People']:count(1)").click();
    await insertText(".o-discuss-ChannelInvitation-search", "TestPartner");
    await contains(
        ".o-discuss-ChannelInvitation-selectable:has(:text('TestPartner')):count(1)"
    ).click();
    await contains("button:contains('Go to Conversation'):enabled:count(1)").click();
    await waitFor(".o-mail-NotificationItem.o-active:has(:text('TestPartner')):count(1)");
});

test("Invite sidebar action has the correct title for group chats", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "group",
    });
    await start();
    await openDiscuss(channelId);
    await click("button[title='Chat Actions']");
    await click(".o-dropdown-item:text('Invite People')");
    await waitFor(".modal-title:text('Mitchell Admin and Demo'):count(1)");
});

test("invite email from chat invites it to the new group chat", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "TestPartner" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const chatId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(chatId);
    await click(".o-mail-DiscussContent-header button[title='Invite People']");
    await insertText(".o-discuss-ChannelInvitation-search", "john@test.com");
    await click(".o-discuss-ChannelInvitation-selectable:has(:text('john@test.com'))");
    await click("button:text('Create Group Chat'):enabled");
    await waitFor(".o-discuss-ChannelMember:has(:text('john@test.com')):count(1)");
    await waitFor(".o-discuss-ChannelMember:has(:text('Invitation Pending')):count(1)");
});

test("Create group chat transfers active call to new group chat", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "TestPartner1" },
        { name: "TestPartner2" },
    ]);
    pyEnv["res.users"].create([{ partner_id: partnerId_1 }, { partner_id: partnerId_2 }]);
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId_1 }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-DiscussContent-header button[title='Start Call']:count(1)").click();
    await waitFor(".o-discuss-CallParticipantCard:count(1)");
    await contains(".o-discuss-CallActionList button[title='Turn camera on']:count(1)").click();
    await waitFor(".o-discuss-CallActionList button[title='Turn camera off']:count(1)");
    await waitFor(".o-discuss-CallActionList button[title='Mute']:count(1)");
    await contains(".o-discuss-CallActionList button[title='Voice Settings']:count(1)").click();
    await contains(".o-discuss-QuickVoiceSettings button:text('Deafen'):count(1)").click();
    await waitFor(".o-discuss-CallActionList button[title='Undeafen']:count(1)");

    await contains(".o-mail-DiscussContent-header button[title='Invite People']:count(1)").click();
    await contains(".o-discuss-ChannelInvitation-selectable:text('TestPartner2'):count(1)").click();
    await contains(
        ".o-discuss-ChannelInvitation-invitationBox button:text('Create Group Chat'):enabled:count(1)"
    ).click();
    await waitFor(
        ".o-mail-DiscussContent-threadName:value('Mitchell Admin, TestPartner1, and TestPartner2'):count(1)"
    );
    await waitFor(".o-discuss-CallParticipantCard:count(1)");
    await waitFor(".o-discuss-CallActionList button[title='Turn camera off']:count(1)");
    // undeafening must give the microphone back, as it would have in the old call
    await contains(".o-discuss-CallActionList button[title='Undeafen']:count(1)").click();
    await waitFor(".o-discuss-CallActionList button[title='Mute']:count(1)");

    await openDiscuss(channelId);
    // only shown once the old chat's call is empty
    await waitFor(".o-mail-DiscussContent-header button[title='Start Call']:count(1)");
});

test("Create group chat does not transfer call when in another channel's call", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "TestPartner1" },
        { name: "TestPartner2" },
    ]);
    pyEnv["res.users"].create([{ partner_id: partnerId_1 }, { partner_id: partnerId_2 }]);
    const generalId = pyEnv["discuss.channel"].create({ name: "General" });
    const chatId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId_1 }),
        ],
        channel_type: "chat",
    });
    const [memberId_1] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", chatId],
        ["partner_id", "=", partnerId_1],
    ]);
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: memberId_1,
        channel_id: chatId,
    });
    await start();
    await openDiscuss(generalId);
    await contains(".o-mail-DiscussContent-header button[title='Start Call']:count(1)").click();
    await waitFor(".o-discuss-CallParticipantCard:count(1)");

    await openDiscuss(chatId);
    await waitFor(".o-mail-DiscussContent-header button[title='Join the Call']:count(1)");
    await contains(".o-mail-DiscussContent-header button[title='Invite People']:count(1)").click();
    await contains(".o-discuss-ChannelInvitation-selectable:text('TestPartner2'):count(1)").click();
    await contains(
        ".o-discuss-ChannelInvitation-invitationBox button:text('Create Group Chat'):enabled:count(1)"
    ).click();
    await waitFor(
        ".o-mail-DiscussContent-threadName:value('Mitchell Admin, TestPartner1, and TestPartner2'):count(1)"
    );
    await waitFor(".o-mail-DiscussContent-header button[title='Start Call']:count(1)");

    await openDiscuss(generalId);
    await waitFor(".o-discuss-CallParticipantCard:count(1)");
});

test("Create group chat joins the call of the chat when not in a call", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "TestPartner1" },
        { name: "TestPartner2" },
    ]);
    pyEnv["res.users"].create([{ partner_id: partnerId_1 }, { partner_id: partnerId_2 }]);
    const chatId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId_1 }),
        ],
        channel_type: "chat",
    });
    const [memberId_1] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", chatId],
        ["partner_id", "=", partnerId_1],
    ]);
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: memberId_1,
        channel_id: chatId,
    });
    await start();
    await openDiscuss(chatId);
    await waitFor(".o-mail-DiscussContent-header button[title='Join the Call']:count(1)");
    await contains(".o-mail-DiscussContent-header button[title='Invite People']:count(1)").click();
    await contains(".o-discuss-ChannelInvitation-selectable:text('TestPartner2'):count(1)").click();
    await contains(
        ".o-discuss-ChannelInvitation-invitationBox button:text('Create Group Chat'):enabled:count(1)"
    ).click();
    await waitFor(
        ".o-mail-DiscussContent-threadName:value('Mitchell Admin, TestPartner1, and TestPartner2'):count(1)"
    );
    await waitFor(".o-discuss-CallParticipantCard:count(1)");
});

test("Create group chat from the meeting view stays in the meeting view", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "TestPartner1" },
        { name: "TestPartner2" },
    ]);
    pyEnv["res.users"].create([{ partner_id: partnerId_1 }, { partner_id: partnerId_2 }]);
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId_1 }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await contains(
        ".o-mail-DiscussContent-header button[title='Start Video Call']:count(1)"
    ).click();
    await contains(".o-mail-Meeting button[title='More']:count(1)").click();
    await contains(".o-mail-ActionList-button[name='invite-people']:count(1)").click();
    await contains(".o-discuss-ChannelInvitation-selectable:text('TestPartner2'):count(1)").click();
    await contains(
        ".o-discuss-ChannelInvitation-invitationBox button:text('Create Group Chat'):enabled:count(1)"
    ).click();
    await waitFor(
        ".o-mail-DiscussContent-threadName:value('Mitchell Admin, TestPartner1, and TestPartner2'):count(1)"
    );
    await waitFor(".o-mail-Meeting .o-discuss-CallParticipantCard:count(1)");
});

test("Go to conversation from self chat transfers active call to the existing chat", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "TestPartner" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const [selfChatId] = pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
            channel_type: "chat",
        },
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "chat",
        },
    ]);
    await start();
    await openDiscuss(selfChatId);
    await contains(".o-mail-DiscussContent-header button[title='Start Call']:count(1)").click();
    await waitFor(".o-discuss-CallParticipantCard:count(1)");

    await contains(".o-mail-DiscussContent-header button[title='Invite People']:count(1)").click();
    await contains(".o-discuss-ChannelInvitation-selectable:text('TestPartner'):count(1)").click();
    await contains(
        ".o-discuss-ChannelInvitation-invitationBox button:text('Go to conversation'):enabled:count(1)"
    ).click();
    await waitFor(".o-mail-DiscussContent-threadName:value('TestPartner'):count(1)");
    await waitFor(".o-discuss-CallParticipantCard:count(1)");
});
