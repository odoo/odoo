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
    pasteMulti,
} from "@mail/../tests/mail_test_helpers";
import {
    advanceTime,
    describe,
    expect,
    mockDate,
    queryOne,
    test,
    waitFor,
    waitForNone,
} from "@odoo/hoot";
import {
    Command,
    contains,
    getService,
    onRpc,
    serverState,
    withUser,
} from "@web/../tests/web_test_helpers";
import { parseClipboard } from "@mail/discuss/core/common/channel_invitation_clipboard";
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
    await contains("[title='Open Actions Menu']:count(1)").click();
    await contains(".o-dropdown-item:text('Invite People'):count(1)").click();
    const invitePanel = actionPanel('Invite people');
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
        getService("mail.store").fetchStoreData("/discuss/channel/add_members", {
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
    await advanceTime(250); // search debounce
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

const SEARCH = ".o-discuss-ChannelInvitation-search";
const SELECTED = ".o-discuss-ChannelInvitation-selectedList button";

/**
 * Creates partners with users from `partners`, a group chat with the current partner and the
 * ones of `members`, then opens its invite panel.
 * @param {Object} [param0]
 * @param {{ name: string, email: string }[]} [param0.partners]
 * @param {number[]} [param0.members] indexes in `partners`
 */
async function openInvitePanel({ partners = [], members = [] } = {}) {
    const pyEnv = await startServer();
    const partnerIds = pyEnv["res.partner"].create(partners);
    pyEnv["res.users"].create(partnerIds.map((partner_id) => ({ partner_id })));
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [serverState.partnerId, ...members.map((i) => partnerIds[i])].map(
            (partner_id) => Command.create({ partner_id })
        ),
        channel_type: "group",
    });
    await start();
    await openDiscuss(channelId);
    await click("button[title='Chat Actions']");
    await click(".o-dropdown-item:text('Invite People')");
}

/** @param {...string} cells one per row */
function htmlTable(...cells) {
    return `<table>${cells.map((cell) => `<tr><td>${cell}</td></tr>`).join("")}</table>`;
}

test("Pasted plain text lines in the invite form should be joined with commas", async () => {
    await openInvitePanel();
    await pasteMulti(SEARCH, { "text/plain": "test1\ntest2\n test3" });
    await mailContains(SEARCH, { value: "test1,test2,test3" });
});

test("Pasted html table (coming from spreadsheets) in the invite form should be joined with commas", async () => {
    await openInvitePanel();
    await pasteMulti(SEARCH, { "text/html": htmlTable("test1", "test2", "test3") });
    await mailContains(SEARCH, { value: "test1,test2,test3" });
});

test("Text typed while the paste request is pending is kept", async () => {
    const def = Promise.withResolvers();
    onRpc("res.partner", "search_for_channel_invite", async ({ args, kwargs, parent }) => {
        if (JSON.stringify([args, kwargs]).includes("new1@test.com")) {
            await def.promise;
        }
        return parent();
    });
    await openInvitePanel();
    await pasteMulti(SEARCH, { "text/plain": "new1@test.com\nnew2@test.com" });
    await insertText(SEARCH, "typed");
    def.resolve();
    await waitFor(`${SELECTED}:count(2)`);
    await mailContains(SEARCH, { value: "typed" });
});

test("parseClipboard reads cells from the clipboard", () => {
    const clipboard = (data) => ({
        types: Object.keys(data),
        getData: (type) => data[type],
    });
    const table = htmlTable("test1", "test2", "test3");
    const cases = [
        [{ "text/plain": "test1\ntest2\n test3" }, ["test1", "test2", "test3"]],
        [{ "text/html": table }, ["test1", "test2", "test3"]],
        [
            {
                "text/html":
                    "<table><tr><td>test1</td><td>test2</td></tr><tr><td>test3</td><td>test4</td></tr></table>",
            },
            ["test1", "test2", "test3", "test4"],
        ],
        [
            { "text/html": `${table}<p>other element</p>`, "text/plain": "test4\ntest5\n test6" },
            ["test4", "test5", "test6"],
        ],
        [
            { "text/html": table + table, "text/plain": "test7\ntest8\n test9" },
            ["test7", "test8", "test9"],
        ],
        [
            { "text/html": "<p>test1</p><p>test2</p>", "text/plain": "test4\ntest5\n test6" },
            ["test4", "test5", "test6"],
        ],
        [{ "text/html": htmlTable("test1", " test2 ", "", "test3") }, ["test1", "test2", "test3"]],
        [{ "text/plain": "test1\n\n test2 \n test3" }, ["test1", "test2", "test3"]],
        [{ "text/html": htmlTable("Doe, John", "Jane Smith") }, ["Doe, John", "Jane Smith"]],
        [{ "text/plain": "Doe, John\nJane Smith" }, ["Doe, John", "Jane Smith"]],
        [
            { "text/html": `<table><tr><th>Name</th></tr><tr><td>test1</td></tr></table>` },
            ["test1"],
        ],
        [{ "text/uri-list": "x" }, null],
    ];
    for (const [data, expected] of cases) {
        expect(parseClipboard(clipboard(data))).toEqual(expected, {
            message: JSON.stringify(data),
        });
    }
});

test("Pasting on selected text, should replace the selection with the pasted text", async () => {
    await openInvitePanel();
    await insertText(SEARCH, "test1");
    queryOne(SEARCH).setSelectionRange(1, 4);
    await pasteMulti(SEARCH, { "text/plain": "test2\ntest3" });
    await mailContains(SEARCH, { value: "t,test2,test3,1" });
});

test("Pasting on selected text, should keep commas around the selection when replacing it with the pasted text", async () => {
    await openInvitePanel();
    await insertText(SEARCH, "test1,test2,test3");
    queryOne(SEARCH).setSelectionRange(6, 11);
    await pasteMulti(SEARCH, { "text/plain": "test4\ntest5" });
    await mailContains(SEARCH, { value: "test1,test4,test5,test3" });
});

test("Pasting in front of existing text, should keep the existing text after the pasted text", async () => {
    await openInvitePanel();
    await insertText(SEARCH, "test1,test2");
    queryOne(SEARCH).setSelectionRange(0, 0);
    await pasteMulti(SEARCH, { "text/plain": "test3\ntest4" });
    await mailContains(SEARCH, { value: "test3,test4,test1,test2" });
});

test("Pasting at the end of existing text, should keep the existing text before the pasted text", async () => {
    await openInvitePanel();
    await insertText(SEARCH, "test1,test2");
    queryOne(SEARCH).setSelectionRange(11, 11);
    await pasteMulti(SEARCH, { "text/plain": "test3\ntest4" });
    await mailContains(SEARCH, { value: "test1,test2,test3,test4" });
});

test("Pasting after 'email, ' should not double the comma", async () => {
    await openInvitePanel();
    await insertText(SEARCH, "new0@test.com, ");
    queryOne(SEARCH).setSelectionRange(15, 15);
    await pasteMulti(SEARCH, { "text/plain": "Jane Doe\nnew1@test.com" });
    await waitFor(`${SELECTED}:text(new1@test.com):count(1)`);
    await mailContains(SEARCH, { value: "new0@test.com,Jane Doe" });
});

test("Pasting a list selects the people it names and keeps the rest in the search", async () => {
    await openInvitePanel({
        partners: [
            { name: "John Doe", email: "john@test.com" },
            { name: "Jane Doe", email: "jane@test.com" },
            { name: "Member", email: "member@test.com" },
            { name: "Jim Doe", email: "jim@test.com" },
        ],
        members: [2],
    });
    await pasteMulti(SEARCH, {
        "text/plain": `"Doe, John" <john@test.com>, Jane jane@test.com
            member@test.com
            new1@test.com, new2@test.com
            'jim@test.com' <jim@test.com>
            Someone Unknown`,
    });
    for (const name of ["John Doe", "Jane Doe", "Jim Doe", "new1@test.com", "new2@test.com"]) {
        await waitFor(`${SELECTED}:text(${name}):count(1)`);
    }
    await waitFor(`${SELECTED}:count(5)`);
    await mailContains(SEARCH, { value: "Someone Unknown" });
    await insertText(SEARCH, "something else", { replace: true });
    await waitFor(".o-discuss-ChannelInvitation-main p:text('No one found to invite.')");
    await waitFor(`${SELECTED}:count(5)`);
});

test("Pasting lines of unquoted names holding commas, separated by semicolons, selects them all", async () => {
    await openInvitePanel({
        partners: [
            { name: "John Doe", email: "john@test.com" },
            { name: "Jane Smith", email: "jane@test.com" },
            { name: "Bob Brown", email: "bob@test.com" },
            { name: "Alice White", email: "alice@test.com" },
        ],
    });
    await pasteMulti(SEARCH, {
        "text/plain": `Doe, John <john@test.com>; Smith, Jane <jane@test.com>
            Brown, Bob <bob@test.com>; White, Alice <alice@test.com>`,
    });
    for (const name of ["John Doe", "Jane Smith", "Bob Brown", "Alice White"]) {
        await waitFor(`${SELECTED}:text(${name}):count(1)`);
    }
    await mailContains(SEARCH, { value: "" });
});

test("Pasting an address that already received an invitation leaves it in the search with a hint", async () => {
    onRpc("res.partner", "search_for_channel_invite", ({ parent }) => {
        const result = parent();
        result.emails_already_sent = result.selectable_emails.filter(
            (email) => email === "sent@test.com"
        );
        return result;
    });
    await openInvitePanel();
    await pasteMulti(SEARCH, { "text/plain": "sent@test.com\nnew1@test.com" });
    await waitFor(`${SELECTED}:text(new1@test.com):count(1)`);
    await mailContains(SEARCH, { value: "sent@test.com" });
    await waitFor(
        ".o-discuss-ChannelInvitation-selectable:has(:text('sent@test.com')):has(:text('Invitation already sent to this address')):count(1)"
    );
});

test("Pasting a name holding a comma searches it as a name", async () => {
    await openInvitePanel({ partners: [{ name: "Doe, John", email: "john@test.com" }] });
    await pasteMulti(SEARCH, { "text/plain": "Doe, John" });
    await mailContains(SEARCH, { value: "Doe, John" });
    await waitFor(".o-discuss-ChannelInvitation-selectable:has(:text('Doe, John')):count(1)");
});

test("Pasting one address among names selects only the partner owning it", async () => {
    await openInvitePanel({
        partners: [
            { name: "Ann Smith", email: "ann@example.com" },
            { name: "Joann Miller", email: "joann@example.com" },
        ],
    });
    await pasteMulti(SEARCH, { "text/plain": "Ann Smith\nann@example.com" });
    await waitFor(`${SELECTED}:text(Ann Smith):count(1)`);
    await waitFor(`${SELECTED}:count(1)`);
});

test("Typing several emails suggests them instead of selecting them", async () => {
    await openInvitePanel({ partners: [{ name: "Demo Partner", email: "demo@partner.com" }] });
    await insertText(SEARCH, "demo@partner.com,new1@test.com");
    await waitFor(
        ".o-discuss-ChannelInvitation-selectable:not(.o-selected):has(:text('new1@test.com')):count(1)"
    );
    await waitFor(
        ".o-discuss-ChannelInvitation-selectable:not(.o-selected):has(:text('Demo Partner')):count(1)"
    );
});
