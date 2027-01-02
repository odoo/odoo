import { waitNotifications } from "@bus/../tests/bus_test_helpers";

import {
    assertMessagingMenuFilter,
    click,
    contains as mailContains,
    defineMailModels,
    insertText,
    listenStoreFetch,
    openDiscuss,
    openMessagingMenu,
    start,
    startServer,
    triggerEvents,
    MENU_ACTIVE_IDS,
    mockGetMedia,
} from "@mail/../tests/mail_test_helpers";
import {
    MENU_TABS,
    MessagingMenu,
} from "@mail/core/public_web/messaging_menu/messaging_menu_model";
import { MessagingMenuTab } from "@mail/core/public_web/messaging_menu/messaging_menu_tab_model";
import { MessagingMenuUIState } from "@mail/core/public_web/messaging_menu/messaging_menu_ui_state_model";
import { fields } from "@mail/model/export";
import { makeRecordFieldLocalId } from "@mail/model/misc";
import { messagingMenuHelpers } from "@mail/../tests/mock_server/controllers/discuss/messaging_menu";
import { toRawValue } from "@mail/utils/common/local_storage";

import { describe, expect, mockPermission, test } from "@odoo/hoot";
import {
    hover,
    leave,
    pointerDown,
    pointerUp,
    press,
    rightClick,
    waitFor,
    waitForNone,
    waitUntil,
} from "@odoo/hoot-dom";
import { animationFrame, mockDate } from "@odoo/hoot-mock";

import {
    Command,
    contains,
    getService,
    mockService,
    serverState,
    withUser,
} from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

describe.current.tags("desktop");
defineMailModels();

test("chat tab displays message when empty", async () => {
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(".o-mail-MessagingMenuEmpty .fw-bold:text('No messages yet!'):count(1)");
    await waitFor(
        ".o-mail-MessagingMenuEmpty :text('Chat with your coworkers on desktop or on mobile.'):count(1)"
    );
});

for (const [tabName, tabId, channelValues, [unreadName, readName]] of [
    ["chats", MENU_ACTIVE_IDS.CHAT, { channel_type: "chat" }, ["Alice", "Bob"]],
    ["channels", MENU_ACTIVE_IDS.CHANNEL, { channel_type: "channel" }, ["Alpha", "Beta"]],
    [
        "meetings",
        MENU_ACTIVE_IDS.MEETING,
        { channel_type: "group", default_display_mode: "video_full_screen" },
        ["Standup", "Retro"],
    ],
]) {
    test(`unread filter shows only unread ${tabName}`, async () => {
        const names = [unreadName, readName];
        const pyEnv = await startServer();
        const partnerIds = pyEnv["res.partner"].create(names.map((name) => ({ name })));
        const channelIds = pyEnv["discuss.channel"].create(
            names.map((name, i) => ({
                ...channelValues,
                name,
                channel_member_ids: [
                    Command.create({ partner_id: serverState.partnerId, is_pinned: true }),
                    Command.create({ partner_id: partnerIds[i] }),
                ],
            }))
        );
        const [, readMessageId] = pyEnv["mail.message"].create(
            channelIds.map((channelId, i) => ({
                author_id: partnerIds[i],
                body: "hello",
                model: "discuss.channel",
                res_id: channelId,
            }))
        );
        const [readMemberId] = pyEnv["discuss.channel.member"].search([
            ["channel_id", "=", channelIds[1]],
            ["partner_id", "=", serverState.partnerId],
        ]);
        // The second conversation is marked read: its separator is past its last message.
        pyEnv["discuss.channel.member"].write([readMemberId], {
            new_message_separator: readMessageId + 1,
        });
        await start();
        await openMessagingMenu(tabId);
        await assertMessagingMenuFilter("Unread", [unreadName], names);
    });
}

test("group filter shows only group chats", async () => {
    const pyEnv = await startServer();
    const [aliceId, bobId] = pyEnv["res.partner"].create([{ name: "Alice" }, { name: "Bob" }]);
    pyEnv["discuss.channel"].create([
        {
            channel_type: "chat",
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: aliceId }),
            ],
        },
        {
            name: "Team",
            channel_type: "group",
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId, is_pinned: true }),
                Command.create({ partner_id: aliceId }),
                Command.create({ partner_id: bobId }),
            ],
        },
    ]);
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await assertMessagingMenuFilter("Group", ["Team"], ["Alice", "Team"]);
});

test("thread filter shows only channel threads", async () => {
    const pyEnv = await startServer();
    const generalId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_type: "channel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, is_pinned: true }),
        ],
    });
    pyEnv["discuss.channel"].create({
        name: "Bug thread",
        parent_channel_id: generalId,
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, is_pinned: true }),
        ],
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await assertMessagingMenuFilter("Thread", ["Bug thread"], ["General", "Bug thread"]);
});

test("active filter with no match shows a neutral empty state, not the tab onboarding", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({
        name: "General",
        channel_type: "channel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, is_pinned: true }),
        ],
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenuItem:count(1)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('General')):count(1)");
    await contains("button:text(Thread):count(1)").click();
    await waitFor("button.o-active:text(Thread):count(1)");
    await waitFor(
        ".o-mail-MessagingMenuEmpty:has(:text('No conversation matches this filter.')):count(1)"
    );
});

test("plugin filter narrows a tab's content, ANDed with the chip filter", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const [aliceId, bobId] = pyEnv["res.partner"].create([{ name: "Alice" }, { name: "Bob" }]);
    const [aliceUnreadId, aliceReadId, bobUnreadId] = pyEnv["mail.message"].create([
        {
            author_id: aliceId,
            body: "hello",
            model: "res.partner",
            needaction: true,
            res_id: aliceId,
        },
        {
            author_id: aliceId,
            body: "old news",
            model: "res.partner",
            needaction: false,
            res_id: aliceId,
        },
        { author_id: bobId, body: "hi", model: "res.partner", needaction: true, res_id: bobId },
    ]);
    pyEnv["mail.notification"].create(
        [aliceUnreadId, aliceReadId, bobUnreadId].map((mail_message_id) => ({
            read_date: mail_message_id === aliceReadId ? "2019-01-01 10:30:00" : false,
            mail_message_id,
            notification_status: "sent",
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        }))
    );
    patch(messagingMenuHelpers, {
        _get_menu_tab_filter_domain(env, tab_id, filter_id) {
            if (tab_id === "notification" && filter_id === "test_author_alice") {
                return [["author_id", "=", aliceId]];
            }
            return super._get_menu_tab_filter_domain(env, tab_id, filter_id);
        },
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.NOTIFICATION);
    await waitFor("button.o-active:text(Unread):count(1)");
    await contains(".o-mail-MessagingMenu-filter:text(All):count(1)").click();
    await waitFor("button.o-active:text(All):count(1)");
    await waitFor(".o-mail-MessagingMenuItem:count(3)");
    getService("mail.store").messagingMenuSystrayState.setPluginFilter("test.author", {
        id: "test_author_alice",
        includesMessage: (msg) => msg.author_id?.id === aliceId,
    });
    await waitFor(".o-mail-MessagingMenuItem:count(2)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Alice: hello')):count(1)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Alice: old news')):count(1)");
    await contains("button:text(Unread):count(1)").click();
    await waitFor("button.o-active:text(Unread):count(1)");
    await waitFor(".o-mail-MessagingMenuItem:count(1)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Alice: hello')):count(1)");
});

test("create new chat from chat tab", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "TestPartner" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await contains("button:has([data-icon='add']):text(Chat):count(1)").click();
    await waitFor(".o-discuss-ChannelInvitation:count(1)");
    await contains(
        ".o-discuss-ChannelInvitation-selectable:has(:text('TestPartner')):count(1)"
    ).click();
    await contains("button:text('Create Chat'):enabled:count(1)").click();
    await waitForNone(".o-discuss-ChannelInvitation");
    await waitFor(".o-mail-ChatWindow-displayName:text('TestPartner'):count(1)");
});

test("create new group chat from chat tab", async () => {
    const pyEnv = await startServer();
    const [partner1Id, partner2Id] = pyEnv["res.partner"].create([
        { name: "TestPartner1" },
        { name: "TestPartner2" },
    ]);
    pyEnv["res.users"].create({ partner_id: partner1Id });
    pyEnv["res.users"].create({ partner_id: partner2Id });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await contains("button:has([data-icon='add']):text(Chat):count(1)").click();
    await waitFor(".o-discuss-ChannelInvitation:count(1)");
    await contains(
        ".o-discuss-ChannelInvitation-selectable:has(:text('TestPartner1')):count(1)"
    ).click();
    await contains(
        ".o-discuss-ChannelInvitation-selectable:has(:text('TestPartner2')):count(1)"
    ).click();
    await contains("button:text('Create Chat'):enabled:count(1)").click();
    await waitForNone(".o-discuss-ChannelInvitation");
    await waitFor(
        ".o-mail-ChatWindow-displayName:text('Mitchell Admin, TestPartner1, and TestPartner2'):count(1)"
    );
});

test("meeting tab displays message when empty", async () => {
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.MEETING);
    await waitFor(
        ".o-mail-MessagingMenuEmpty .fw-bold:text('No video conference planned!'):count(1)"
    );
    await waitFor(
        ".o-mail-MessagingMenuEmpty:contains('Collaborate with coworkers and customers in video calls.'):count(1)"
    );
    await waitFor(".o-mail-MessagingMenuEmpty:contains('No install needed.'):count(1)");
});

test("create new meeting from meeting tab", async () => {
    mockGetMedia();
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.MEETING);
    await contains("button:text(Meeting):count(1)").click();
    await contains(".o-dropdown-item:text('Start Now'):count(1)").click();
    await waitFor(".o-mail-Meeting:count(1)");
});

test("channel tab opens the channels in a dialog", async () => {
    mockService("action", {
        doAction: (action) =>
            expect.step(`${action.xml_id} ${action.target} ${action.context.dialog_size}`),
        loadAction: async (xmlId) => ({ xml_id: xmlId, target: "current" }),
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await contains("button[title='New channel']:text(Channel):count(1)").click();
    await expect.waitForSteps(["mail.discuss_channel_action new extra-large"]);
});

test("join most popular channel from empty channel tab", async () => {
    const pyEnv = await startServer();
    const [partner1, partner2] = pyEnv["res.partner"].create([
        { name: "User 1" },
        { name: "User 2" },
    ]);
    pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: partner1 }),
            Command.create({ partner_id: partner2 }),
        ],
    });
    pyEnv["discuss.channel"].create({
        name: "Sales",
        channel_member_ids: [Command.create({ partner_id: partner1 })],
    });
    mockService("action", {
        doAction(action) {
            expect.step("mail.discuss_channel_action");
            expect(action).toBe("mail.discuss_channel_action");
        },
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenu .o-mail-MessagingMenuEmpty:count(1)");
    await waitFor(".o-mail-MessagingMenuEmptyChannel-popularChannels :text(General):count(1)");
    await waitFor(
        ".o-mail-MessagingMenuEmptyChannel-popularChannels :text('2 followers'):count(1)"
    );
    await waitFor(".o-mail-MessagingMenuEmptyChannel-popularChannels :text(Sales):count(1)");
    await waitFor(".o-mail-MessagingMenuEmptyChannel-popularChannels :text('1 follower'):count(1)");
    await contains("button:text('Find more channels'):count(1)").click();
    await expect.waitForSteps(["mail.discuss_channel_action"]);
    await waitForNone(".o-mail-MessagingMenu");
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor("button:text(Follow):count(2)");
    await contains(
        ".o-mail-MessagingMenuEmptyChannel-popularChannels:has(:text(General)) button:text(Follow):count(1)"
    ).click();
    await waitFor(".o-mail-NotificationItem-name:text(General):count(1)");
});

test("tabs sort items by last_interest_dt", async () => {
    mockDate("2023-01-03 12:00:00");
    const pyEnv = await startServer();
    const [, betaId] = pyEnv["discuss.channel"].create([
        {
            name: "Alpha",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    last_interest_dt: "2026-01-01 00:00:00",
                }),
            ],
        },
        {
            name: "Beta",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    last_interest_dt: "2025-01-01 00:00:00",
                }),
            ],
        },
        {
            name: "Gamma",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    last_interest_dt: "2024-01-01 00:00:00",
                }),
            ],
        },
    ]);
    pyEnv["discuss.channel"].create({
        name: "Sub",
        parent_channel_id: betaId,
        channel_member_ids: [
            Command.create({
                partner_id: serverState.partnerId,
                last_interest_dt: "2024-06-01 00:00:00",
            }),
        ],
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem:count(4)");
    await waitFor(".o-mail-NotificationItem-name:eq(0):text(Alpha):count(1)");
    await waitFor(".o-mail-NotificationItem-name:eq(1):text(Beta):count(1)");
    await waitFor(".o-mail-NotificationItem-name:eq(2):has(:text(Sub)):count(1)");
    await waitFor(".o-mail-NotificationItem-name:eq(3):text(Gamma):count(1)");
});

test("all tab lists the pinned channels of the user, sorted by last_interest_dt", async () => {
    mockDate("2023-01-03 12:00:00");
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["discuss.channel"].create([
        {
            name: "Unpinned",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    last_interest_dt: "2022-06-01 00:00:00",
                    unpin_dt: "2022-12-01 00:00:00",
                }),
            ],
            last_interest_dt: "2022-06-01 00:00:00",
        },
        {
            name: "Pinned",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    last_interest_dt: "2022-01-01 00:00:00",
                }),
            ],
            last_interest_dt: "2022-01-01 00:00:00",
        },
        {
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    last_interest_dt: "2022-03-01 00:00:00",
                }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "chat",
            last_interest_dt: "2022-03-01 00:00:00",
        },
        { name: "Not a member", channel_member_ids: [Command.create({ partner_id: partnerId })] },
    ]);
    await start();
    await openDiscuss();
    await waitFor(".o-mail-MessagingMenuItem:count(2)");
    await waitFor(".o-mail-MessagingMenuItem:eq(0):has(:text(Demo)):count(1)");
    await waitFor(".o-mail-MessagingMenuItem:eq(1):has(:text(Pinned)):count(1)");
    await click(".o-mail-NotificationItem:has(:text(Demo))");
    await waitFor(".o-mail-DiscussContent-threadName[title='Demo']:count(1)");
    await waitFor(".o-mail-MessagingMenu-tab[data-id='all'].active:count(1)");
    await click(".o-mail-MessagingMenu-tab[data-id='channel']");
    await waitForNone(".o-mail-DiscussContent-threadName");
    await click(".o-mail-MessagingMenu-tab[data-id='all']");
    await waitFor(".o-mail-DiscussContent-threadName[title='Demo']:count(1)");
});

test("all tab hides the channel types unchecked in its filter", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const [generalId] = pyEnv["discuss.channel"].create([
        { name: "General" },
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "chat",
        },
    ]);
    const hiddenTypesKey = makeRecordFieldLocalId(
        MessagingMenu.localId(),
        "allTabHiddenChannelTypes"
    );
    localStorage.setItem(hiddenTypesKey, toRawValue(["chat"]));
    await start();
    await openDiscuss();
    await waitFor(".o-mail-MessagingMenu-tab[data-id='all'].active:count(1)");
    await waitFor(".o-mail-MessagingMenuItem:count(1)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text(General)):count(1)");
    await click(".o-mail-MessagingMenu-allTabTypeFilter");
    await waitFor(
        ".o-mail-MessagingMenu-allTabType[aria-checked=false]:text(Direct messages):count(1)"
    );
    await click(".o-mail-MessagingMenu-allTabType:text(Direct messages)");
    await waitFor(".o-mail-MessagingMenuItem:count(2)");
    await click(".o-mail-MessagingMenu-allTabType:text(Channels)");
    await waitFor(".o-mail-MessagingMenuItem:count(1)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text(Demo)):count(1)");
    expect(localStorage.getItem(hiddenTypesKey)).toBe(toRawValue(["channel"]));
    await click(".o-mail-NotificationItem:has(:text(Demo))");
    await waitFor(".o-mail-DiscussContent-threadName[title='Demo']:count(1)");
    await waitFor(".o-mail-MessagingMenu-tab[data-id='all'].active:count(1)");
    // A conversation of a hidden type is not in the all tab: its own tab shows it.
    await openDiscuss(generalId);
    await waitFor(".o-mail-DiscussContent-threadName[title='General']:count(1)");
    await waitFor(".o-mail-MessagingMenu-tab[data-id='channel'].active:count(1)");
});

test("all tab counter leaves out the channel types unchecked in its filter", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const chatId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, message_unread_counter: 1 }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "hello",
        model: "discuss.channel",
        res_id: chatId,
    });
    localStorage.setItem(
        makeRecordFieldLocalId(MessagingMenu.localId(), "allTabHiddenChannelTypes"),
        toRawValue(["chat"])
    );
    await start();
    await openDiscuss();
    await waitFor(".o-mail-MessagingMenu-tab[data-id='chat'] .badge:text(1):count(1)");
    await waitForNone(".o-mail-MessagingMenu-tab[data-id='all'] .badge");
    await click(".o-mail-MessagingMenu-allTabTypeFilter");
    await click(".o-mail-MessagingMenu-allTabType:text(Direct messages)");
    await waitFor(".o-mail-MessagingMenu-tab[data-id='all'] .badge:text(1):count(1)");
});

test("all tab stays active after a reload when the user works in it", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const chatId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    localStorage.setItem(
        makeRecordFieldLocalId(MessagingMenuUIState.localId("discuss.sidebar"), "isAllTabPicked"),
        toRawValue(true)
    );
    await start();
    await openDiscuss(chatId);
    await waitFor(".o-mail-DiscussContent-threadName[title='Demo']:count(1)");
    await waitFor(".o-mail-MessagingMenu-tab[data-id='all'].active:count(1)");
});

test("favorite channels are displayed first", async () => {
    mockDate("2023-01-03 12:00:00");
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create([
        {
            name: "Alpha",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    last_interest_dt: "2022-06-01 00:00:00",
                }),
            ],
        },
        {
            name: "Gamma",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    last_interest_dt: "2021-01-01 00:00:00",
                    is_favorite: true,
                }),
            ],
        },
    ]);
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenuItem:count(2)");
    await waitFor(
        ".o-mail-MessagingMenuItem:eq(0):has(:text(Gamma):has([data-icon='star'])):count(1)"
    );
    await waitFor(".o-mail-MessagingMenuItem:eq(1):has(:text('Alpha')):count(1)");
});

test("channel tab counter: initial unread count combines with loaded channels state", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const [channel1Id, channel2Id] = pyEnv["discuss.channel"].create([
        {
            name: "Alpha",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    message_unread_counter: 1,
                }),
                Command.create({ partner_id: partnerId }),
            ],
        },
        {
            name: "Beta",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    message_unread_counter: 1,
                }),
                Command.create({ partner_id: partnerId }),
            ],
        },
    ]);
    pyEnv["mail.message"].create([
        { author_id: partnerId, body: "msg", model: "discuss.channel", res_id: channel1Id },
        { author_id: partnerId, body: "msg", model: "discuss.channel", res_id: channel2Id },
    ]);
    await start();
    await openMessagingMenu();
    // From init_counter_ids before channels are loaded.
    await waitFor(
        ".o-mail-MessagingMenu-tab:has(:text('Channels')) .o-mail-MessagingMenu-tabCounter:text(2):count(1)"
    );
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenuItem:count(2)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Alpha')):count(1)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Beta')):count(1)");
    // No double count after channels load.
    await waitFor(
        ".o-mail-MessagingMenu-tab:has(:text('Channels')) .o-mail-MessagingMenu-tabCounter:text(2):count(1)"
    );
    await triggerEvents(".o-mail-NotificationItem.o-interest:first", ["mouseenter"]);
    // Respond to mark as read.
    await click(".o-mail-MessagingMenu-actions:eq(0) button");
    await click(".o-dropdown-item:text(Mark Read)");
    await waitFor(
        ".o-mail-MessagingMenu-tab:has(:text('Channels')) .o-mail-MessagingMenu-tabCounter:text(1):count(1)"
    );
});

test("mark all conversations of a tab as read, loaded or not, once confirmed", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const [alphaId, betaId, chatId] = pyEnv["discuss.channel"].create([
        {
            name: "Alpha",
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId, message_unread_counter: 1 }),
                Command.create({ partner_id: partnerId }),
            ],
        },
        {
            name: "Beta",
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId, message_unread_counter: 1 }),
                Command.create({ partner_id: partnerId }),
            ],
        },
        {
            channel_type: "chat",
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId, message_unread_counter: 1 }),
                Command.create({ partner_id: partnerId }),
            ],
        },
    ]);
    pyEnv["mail.message"].create(
        [alphaId, betaId, chatId].map((res_id) => ({
            author_id: partnerId,
            body: "msg",
            model: "discuss.channel",
            res_id,
        }))
    );
    await start();
    await openMessagingMenu();
    const channelsCounter =
        ".o-mail-MessagingMenu-tab:has(:text('Channels')) .o-mail-MessagingMenu-tabCounter";
    const chatsCounter =
        ".o-mail-MessagingMenu-tab:has(:text('Chats')) .o-mail-MessagingMenu-tabCounter";
    await waitFor(`${channelsCounter}:text(2):count(1)`);
    await waitFor(`${chatsCounter}:text(1):count(1)`);
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.CHANNEL}']`);
    await click(".o-dropdown-item:text('Mark all read')");
    await waitFor(".modal-title:text('Mark all read'):count(1)");
    await waitFor(
        `.modal-body:text('Are you sure you want to mark all "Channels" as read?'):count(1)`
    );
    await click(".modal-footer button:text(Discard)");
    await waitForNone(".modal");
    await waitFor(`${channelsCounter}:text(2):count(1)`);
    await animationFrame();
    await waitFor(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.CHANNEL}']:count(1)`);
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.CHANNEL}']`);
    await click(".o-dropdown-item:text('Mark all read')");
    await click(".modal-footer button:text(Confirm)");
    await waitForNone(".modal");
    await waitForNone(channelsCounter);
    await waitFor(`${chatsCounter}:text(1):count(1)`);
    await waitFor(".o-mail-MessagingMenu:count(1)");
});

test("mark all conversations of a tab as read clears needactions of messages not loaded", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "Alpha",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, is_pinned: true }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    const messageIds = pyEnv["mail.message"].create(
        ["old", "new"].map((body) => ({
            author_id: partnerId,
            body,
            model: "discuss.channel",
            needaction: true,
            res_id: channelId,
        }))
    );
    pyEnv["mail.notification"].create(
        messageIds.map((mail_message_id) => ({
            mail_message_id,
            notification_status: "sent",
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        }))
    );
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    const alphaCounter =
        ".o-mail-MessagingMenuItem:has(:text('Alpha')) .o-mail-NotificationItem-counter";
    await waitFor(`${alphaCounter}:text(2):count(1)`);
    const channelsCounter =
        ".o-mail-MessagingMenu-tab:has(:text('Channels')) .o-mail-MessagingMenu-tabCounter";
    await waitFor(`${channelsCounter}:text(1):count(1)`);
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.CHANNEL}']`);
    await click(".o-dropdown-item:text('Mark all read')");
    await click(".modal-footer button:text(Confirm)");
    await waitForNone(channelsCounter);
    await waitForNone(alphaCounter);
    expect(".o-mail-MessagingMenuItem:has(:text('Alpha'))").toHaveCount(1);
});

test("mark all conversations of a tab as read removes the channels shown for their needactions", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelIds = pyEnv["discuss.channel"].create(
        ["Alpha", "Beta", "Gamma"].map((name) => ({
            name,
            channel_member_ids: [
                Command.create({
                    last_interest_dt: "2021-01-01 10:00:00",
                    partner_id: serverState.partnerId,
                    unpin_dt: "2021-01-01 12:00:00",
                }),
                Command.create({ partner_id: partnerId }),
            ],
            last_interest_dt: "2021-01-01 10:00:00",
        }))
    );
    const messageIds = pyEnv["mail.message"].create(
        channelIds.flatMap((res_id) =>
            ["old", "new"].map((body) => ({
                author_id: partnerId,
                body,
                model: "discuss.channel",
                needaction: true,
                res_id,
            }))
        )
    );
    pyEnv["mail.notification"].create(
        messageIds.map((mail_message_id) => ({
            mail_message_id,
            notification_status: "sent",
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        }))
    );
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenuItem:count(3)");
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.CHANNEL}']`);
    await click(".o-dropdown-item:text('Mark all read')");
    await click(".modal-footer button:text(Confirm)");
    await waitForNone(".o-mail-MessagingMenuItem");
});

test("mark all conversations of a tab as read includes the open one marked as unread", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "Alpha",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "Hello",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:has(:text('Hello')):count(1)");
    await hover(".o-mail-Message:has(:text('Hello'))");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Mark as Unread')");
    const channelsTab = `.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.CHANNEL}']`;
    await waitFor(`${channelsTab} .o-mail-MessagingMenu-tabCounter:text(1):count(1)`);
    await rightClick(channelsTab);
    await click(".o-dropdown-item:text('Mark all read'):enabled");
    await click(".modal-footer button:text(Confirm)");
    await waitForNone(`${channelsTab} .o-mail-MessagingMenu-tabCounter`);
    await rightClick(channelsTab);
    await waitFor(".o-dropdown-item:text('Mark all read'):disabled:count(1)");
});

test("mark all notifications as read from the context menu of their tab", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "msg",
        model: "res.partner",
        needaction: true,
        res_id: partnerId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    await start();
    await openMessagingMenu();
    const notificationsCounter =
        ".o-mail-MessagingMenu-tab:has(:text('Notifications')) .o-mail-MessagingMenu-tabCounter";
    await waitFor(`${notificationsCounter}:text(1):count(1)`);
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.NOTIFICATION}']`);
    await click(".o-dropdown-item:text('Mark all read')");
    await click(".modal-footer button:text(Confirm)");
    await waitForNone(notificationsCounter);
});

test("tab without read state has no context menu", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello",
        bookmarked_partner_ids: [serverState.partnerId],
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openMessagingMenu();
    await waitFor(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.BOOKMARK}']:count(1)`);
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.BOOKMARK}']`);
    await animationFrame();
    await waitForNone(".o-dropdown-item:text('Mark all read')");
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.CHANNEL}']`);
    await waitFor(".o-dropdown-item:text('Mark all read'):count(1)");
});

test("unread filter shows its empty state once a partly loaded tab is marked as read", async () => {
    patch(MessagingMenuTab, { LOAD_MORE_LIMIT: 1 });
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelIds = pyEnv["discuss.channel"].create(
        ["Alpha", "Beta", "Gamma"].map((name) => ({
            name,
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId, message_unread_counter: 1 }),
                Command.create({ partner_id: partnerId }),
            ],
        }))
    );
    pyEnv["mail.message"].create(
        channelIds.map((res_id) => ({
            author_id: partnerId,
            body: "msg",
            model: "discuss.channel",
            res_id,
        }))
    );
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await contains("button:text(Unread):count(1)").click();
    await waitFor("button.o-active:text(Unread):count(1)");
    await waitFor(".o-mail-MessagingMenuItem");
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.CHANNEL}']`);
    await click(".o-dropdown-item:text('Mark all read')");
    await click(".modal-footer button:text(Confirm)");
    await waitForNone(".o-mail-MessagingMenuItem");
    await waitFor(
        ".o-mail-MessagingMenuEmpty:text('No conversation matches this filter.'):count(1)"
    );
});

test("right-clicking another tab moves the context menu to that tab", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "Alpha",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, message_unread_counter: 1 }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "msg",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openMessagingMenu();
    await waitFor(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.CHAT}']:count(1)`);
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.CHAT}']`);
    await waitFor(".o-dropdown-item:text('Mark all read'):count(1)");
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.CHANNEL}']`);
    await animationFrame();
    await waitFor(".o-dropdown-item:text('Mark all read'):count(1)");
    await click(".o-dropdown-item:text('Mark all read')");
    await waitFor(
        `.modal-body:text('Are you sure you want to mark all "Channels" as read?'):count(1)`
    );
});

test("tab navigation skips the closed context menu of a tab", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem:has(:text('General'))");
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.CHANNEL}']`);
    await waitFor(".o-dropdown-item:text('Mark all read'):count(1)");
    await contains(".o-mail-SearchInput input").click();
    await waitForNone(".o-dropdown-item:text('Mark all read')");
    expect(".o-mail-SearchInput input").toBeFocused();
    for (let i = 0; i < 2; i++) {
        await press(["Shift", "Tab"]);
        await animationFrame();
    }
    expect(".o-mail-MessagingMenu-tab:last").toBeFocused();
});

test("mark the conversations of the selected filter as read from the more actions", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelIds = pyEnv["discuss.channel"].create(
        ["chat", "group"].map((channel_type) => ({
            channel_type,
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId, message_unread_counter: 1 }),
                Command.create({ partner_id: partnerId }),
            ],
        }))
    );
    pyEnv["mail.message"].create(
        channelIds.map((res_id) => ({
            author_id: partnerId,
            body: "msg",
            model: "discuss.channel",
            res_id,
        }))
    );
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    const chatsCounter =
        ".o-mail-MessagingMenu-tab:has(:text('Chats')) .o-mail-MessagingMenu-tabCounter";
    await waitFor(`${chatsCounter}:text(2):count(1)`);
    await click(".o-mail-MessagingMenu-moreActions");
    await waitFor(".o-dropdown-item:text('Mark all read'):count(1)");
    await click(".o-mail-MessagingMenu-moreActions");
    await waitForNone(".o-dropdown-item:text('Mark all read')");
    await contains(".o-mail-MessagingMenu-filter:text(Group)").click();
    await waitFor(".o-mail-MessagingMenu-filter.o-active:text(Group):count(1)");
    await click(".o-mail-MessagingMenu-moreActions");
    await click(".o-dropdown-item:text('Mark shown as read'):enabled");
    await waitFor(
        `.modal-body:text('Are you sure you want to mark all "Chats" matching "Group" as read?'):count(1)`
    );
    await click(".modal-footer button:text(Confirm)");
    await waitForNone(".modal");
    await waitFor(`${chatsCounter}:text(1):count(1)`);
    await click(".o-mail-MessagingMenu-moreActions");
    await waitFor(".o-dropdown-item:text('Mark shown as read'):disabled:count(1)");
});

test("mark the conversations found by the search as read from the more actions", async () => {
    const pyEnv = await startServer();
    const [demoId, otherId] = pyEnv["res.partner"].create([{ name: "Demo" }, { name: "Other" }]);
    // The search matches the name shown, the correspondent's, not the `name` of the chat.
    const channelIds = pyEnv["discuss.channel"].create(
        [demoId, otherId].map((partnerId) => ({
            name: "Hidden name",
            channel_type: "chat",
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId, message_unread_counter: 1 }),
                Command.create({ partner_id: partnerId }),
            ],
        }))
    );
    pyEnv["mail.message"].create(
        channelIds.map((res_id) => ({
            author_id: serverState.partnerId,
            body: "msg",
            model: "discuss.channel",
            res_id,
        }))
    );
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    const chatsCounter =
        ".o-mail-MessagingMenu-tab:has(:text('Chats')) .o-mail-MessagingMenu-tabCounter";
    await waitFor(`${chatsCounter}:text(2):count(1)`);
    await insertText(".o-mail-DiscussSearch input", "Hidden");
    await waitFor(".o-mail-MessagingMenuEmpty:text('No results for \"Hidden\".'):count(1)");
    await click(".o-mail-MessagingMenu-moreActions");
    await waitFor(".o-dropdown-item:text('Mark shown as read'):disabled:count(1)");
    await click(".o-mail-MessagingMenu-moreActions");
    await waitForNone(".o-dropdown-item");
    await insertText(".o-mail-DiscussSearch input", "Demo", { replace: true });
    await waitFor(".o-mail-MessagingMenuItem-name:text('Demo'):count(1)");
    await waitFor(".o-mail-MessagingMenuItem:count(1)");
    await click(".o-mail-MessagingMenu-moreActions");
    await click(".o-dropdown-item:text('Mark shown as read'):enabled");
    await waitFor(".modal-title:text('Mark shown as read'):count(1)");
    await waitFor(
        `.modal-body:text('Are you sure you want to mark all "Chats" for "Demo" as read?'):count(1)`
    );
    await click(".modal-footer button:text(Confirm)");
    await waitForNone(".modal");
    await waitFor(`${chatsCounter}:text(1):count(1)`);
    await click(".o-mail-MessagingMenu-moreActions");
    await waitFor(".o-dropdown-item:text('Mark shown as read'):disabled:count(1)");
});

test("mark all meetings as read from their tab marks the ones of its counter", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelIds = pyEnv["discuss.channel"].create([
        {
            name: "Standup",
            channel_type: "group",
            default_display_mode: "video_full_screen",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    is_pinned: true,
                    message_unread_counter: 1,
                }),
                Command.create({ partner_id: partnerId }),
            ],
        },
        {
            name: "Retro",
            channel_type: "group",
            create_date: "2021-01-01 10:00:00",
            default_display_mode: "video_full_screen",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    is_pinned: true,
                    message_unread_counter: 1,
                }),
                Command.create({ partner_id: partnerId }),
            ],
        },
    ]);
    pyEnv["mail.message"].create(
        channelIds.map((res_id) => ({
            author_id: partnerId,
            body: "msg",
            model: "discuss.channel",
            res_id,
        }))
    );
    await start();
    await openMessagingMenu();
    const meetingsCounter =
        ".o-mail-MessagingMenu-tab:has(:text('Meetings')) .o-mail-MessagingMenu-tabCounter";
    await waitFor(`${meetingsCounter}:text(1):count(1)`);
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.MEETING}']`);
    await click(".o-dropdown-item:text('Mark all read'):enabled");
    await waitFor(
        `.modal-body:text('Are you sure you want to mark all "Meetings" matching "Today" as read?'):count(1)`
    );
    await click(".modal-footer button:text(Confirm)");
    await waitForNone(meetingsCounter);
    await click(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.MEETING}']`);
    await waitFor(".o-mail-MessagingMenu-filter.o-active:text(Today):count(1)");
    await contains(".o-mail-MessagingMenu-filter:text(Unread)").click();
    await waitFor(".o-mail-MessagingMenu-filter.o-active:text(Unread):count(1)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Retro')):count(1)");
    await waitForNone(".o-mail-MessagingMenuItem:has(:text('Standup'))");
    expect(".o-mail-MessagingMenuItem").toHaveCount(1);
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.MEETING}']`);
    await waitFor(".o-dropdown-item:text('Mark all read'):disabled:count(1)");
});

test("mark the all tab as read leaves out the channel types unchecked in its filter", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelIds = pyEnv["discuss.channel"].create(
        ["chat", "channel"].map((channel_type) => ({
            channel_type,
            name: "General",
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId, message_unread_counter: 1 }),
                Command.create({ partner_id: partnerId }),
            ],
        }))
    );
    pyEnv["mail.message"].create(
        channelIds.map((res_id) => ({
            author_id: partnerId,
            body: "msg",
            model: "discuss.channel",
            res_id,
        }))
    );
    localStorage.setItem(
        makeRecordFieldLocalId(MessagingMenu.localId(), "allTabHiddenChannelTypes"),
        toRawValue(["chat"])
    );
    await start();
    await openMessagingMenu();
    const counter = (tabId) => `.o-mail-MessagingMenu-tab[data-id='${tabId}'] .badge`;
    await waitFor(`${counter(MENU_TABS.ALL)}:text(1):count(1)`);
    await waitFor(`${counter(MENU_TABS.CHANNEL)}:text(1):count(1)`);
    await waitFor(`${counter(MENU_TABS.CHAT)}:text(1):count(1)`);
    await rightClick(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.ALL}']`);
    await click(".o-dropdown-item:text('Mark all read')");
    await waitFor(
        `.modal-body:text('Are you sure you want to mark all "All" matching "Groups and Channels" as read?'):count(1)`
    );
    await click(".modal-footer button:text(Confirm)");
    await waitForNone(".modal");
    await waitForNone(counter(MENU_TABS.ALL));
    await waitForNone(counter(MENU_TABS.CHANNEL));
    await waitFor(`${counter(MENU_TABS.CHAT)}:text(1):count(1)`);
});

test("message tab counter: initial unread count decrements after marking loaded message as read", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const [messageId1, messageId2] = pyEnv["mail.message"].create([
        {
            author_id: partnerId,
            body: "msg 1",
            model: "res.partner",
            needaction: true,
            res_id: partnerId,
        },
        {
            author_id: partnerId,
            body: "msg 2",
            model: "res.partner",
            needaction: true,
            res_id: partnerId,
        },
    ]);
    pyEnv["mail.notification"].create([
        {
            mail_message_id: messageId1,
            notification_status: "sent",
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
        {
            mail_message_id: messageId2,
            notification_status: "sent",
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
    ]);
    await start();
    await openMessagingMenu();
    // From init_counter_ids before messages are loaded.
    await waitFor(
        ".o-mail-MessagingMenu-tab:has(:text('Notifications')) .o-mail-MessagingMenu-tabCounter:text(2):count(1)"
    );
    await openMessagingMenu(MENU_ACTIVE_IDS.NOTIFICATION);
    await waitFor(".o-mail-MessagingMenuItem:count(2)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Demo: msg 1')):count(1)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Demo: msg 2')):count(1)");
    // Respond to mark as read.
    await waitFor(
        ".o-mail-MessagingMenu-tab:has(:text('Notifications')) .o-mail-MessagingMenu-tabCounter:text(2):count(1)"
    );
    await triggerEvents(".o-mail-MessagingMenuItem:first", ["mouseenter"]);
    await click(".o-mail-MessagingMenu-actions:eq(0) button");
    await click(".o-dropdown-item:text('Mark as Read')");
    await waitFor(
        ".o-mail-MessagingMenu-tab:has(:text('Notifications')) .o-mail-MessagingMenu-tabCounter:text(1):count(1)"
    );
});

test("message tab counter: initial unread count decrements after marking unloaded message as read", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const [messageId1, messageId2] = pyEnv["mail.message"].create([
        {
            author_id: partnerId,
            body: "msg 1",
            model: "res.partner",
            needaction: true,
            res_id: partnerId,
        },
        {
            author_id: partnerId,
            body: "msg 2",
            model: "res.partner",
            needaction: true,
            res_id: partnerId,
        },
    ]);
    pyEnv["mail.notification"].create([
        {
            mail_message_id: messageId1,
            notification_status: "sent",
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
        {
            mail_message_id: messageId2,
            notification_status: "sent",
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
    ]);
    await start();
    await openMessagingMenu();
    // From init_counter_ids before messages are loaded.
    await waitFor(
        ".o-mail-MessagingMenu-tab:has(:text('Notifications')) .o-mail-MessagingMenu-tabCounter:text(2):count(1)"
    );
    // Simulate mark as read from another device.
    await getService("orm").call("mail.message", "set_message_done", [[messageId1]]);
    await waitFor(
        ".o-mail-MessagingMenu-tab:has(:text('Notifications')) .o-mail-MessagingMenu-tabCounter:text(1):count(1)"
    );
});

test("marking unloaded message as read when notifications are handled by email", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "msg",
        model: "res.partner",
        needaction: true,
        res_id: partnerId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    await start();
    await openMessagingMenu();
    await waitFor(".o-mail-MessagingMenu-tab:count(4)");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('All')):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Chats')):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Channels')):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Meetings')):count(1)");
    // Notifications are handled by email: no tab counts them.
    await waitForNone(".o-mail-MessagingMenu-tab:has(:text('Notifications'))");
    // Simulate mark as read from another device.
    await getService("orm").call("mail.message", "set_message_done", [[messageId]]);
    await waitNotifications(["mail.message/mark_as_read"]);
});

test("inbox tab displays message when empty", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.NOTIFICATION);
    await waitFor(`.o-mail-MessagingMenuEmpty .fw-bold:text("You're all caught up!"):count(1)`);
    await waitFor(
        ".o-mail-MessagingMenuEmpty :text('Notifications of the documents you follow will appear here.'):count(1)"
    );
});

test("bookmark tab is only shown when there are bookmarked messages", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "<p>Hello there!</p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-MessagingMenu-tab:count(4)");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('All')):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Chats')):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Channels')):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Meetings')):count(1)");
    await waitFor(".o-mail-Message:count(1)");
    await rightClick(".o-mail-Message");
    await click(".o-dropdown-item:contains(Bookmark)");
    await waitFor(".o-mail-MessagingMenu-tab:count(5)");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Bookmarks')):has(.badge:text(1)):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Chats')):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Channels')):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Meetings')):count(1)");
    await click(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.BOOKMARK}']`);
    await waitFor(".o-mail-MessagingMenuItem .o-mail-NotificationItem-name:text(General):count(1)");
    await waitFor(
        ".o-mail-MessagingMenuItem .o-mail-NotificationItem-text:text('You: Hello there!'):count(1)"
    );
});

test("undo a bookmark removed from the bookmark tab", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "<p>Hello there!</p>",
        bookmarked_partner_ids: [serverState.partnerId],
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.BOOKMARK);
    await hover(
        await waitFor(".o-mail-MessagingMenuItem:has(:text('You: Hello there!')):count(1)")
    );
    await click(".o-mail-MessagingMenuItem [title='Message Actions']");
    await click(".o-dropdown-item:text('Remove from Bookmarks')");
    await waitFor(".o_notification:has(:text('Bookmark removed')):count(1)");
    await click(".o_notification button:text('Undo')");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Bookmarks')):has(.badge:text(1)):count(1)");
    await waitForNone(".o_notification");
});

test("active tab is assigned again when another flow writes it", async () => {
    await start();
    const store = getService("mail.store");
    const state = store.messagingMenuSystrayState;
    const [firstTab, secondTab] = store.messagingMenu.sortedVisibleTabs;
    expect(store.messagingMenu.bookmarkTab.canBeShown).toBe(false);
    state.activeTab = secondTab;
    expect(state.activeTab?.id).toBe(secondTab.id);
    state.activeTab = firstTab;
    state.activeTab = undefined;
    expect(state.activeTab?.id).toBe(firstTab.id);
    state.activeTab = store.messagingMenu.bookmarkTab;
    expect(state.activeTab?.id).toBe(firstTab.id);
});

test("can search messages", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "This is a message",
        model: "discuss.channel",
        res_id: channelId,
        bookmarked_partner_ids: [serverState.partnerId],
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.BOOKMARK);
    await waitFor(".o-mail-MessagingMenuItem:has(:text('You: This is a message')):count(1)");
    await insertText(".o-mail-DiscussSearch input", "message");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('You: This is a message')):count(1)");
    await insertText(".o-mail-DiscussSearch input", "something different", { replace: true });
    await waitFor(
        ".o-mail-MessagingMenuEmpty:text('No results for \"something different\".'):count(1)"
    );
    // Switching tabs clears the search.
    await contains(`.o-mail-MessagingMenu-tab[data-id='${MENU_TABS.CHAT}']:count(1)`).click();
    await mailContains(".o-mail-DiscussSearch input", { value: "" });
});

test("search messages ignores the tags of the text formats", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "<p>Some <strong>bold</strong> text</p>",
        model: "discuss.channel",
        res_id: channelId,
        bookmarked_partner_ids: [serverState.partnerId],
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.BOOKMARK);
    await waitFor(".o-mail-MessagingMenuItem:has(:text('You: Some bold text')):count(1)");
    await insertText(".o-mail-DiscussSearch input", "bold");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('You: Some bold text')):count(1)");
    await insertText(".o-mail-DiscussSearch input", "strong", { replace: true });
    await waitFor(".o-mail-MessagingMenuEmpty:text('No results for \"strong\".'):count(1)");
});

test("search messages on the text of their preview and body, not on their markup", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: '<p>Visit <a href="https://www.odoo.com">our website</a></p>',
        bookmarked_partner_ids: [serverState.partnerId],
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.BOOKMARK);
    await waitFor(
        ".o-mail-MessagingMenuItem:has(:text('You: Visit https://www.odoo.com')):count(1)"
    );
    await insertText(".o-mail-DiscussSearch input", "href");
    await animationFrame();
    await waitFor(".o-mail-MessagingMenuEmpty:text('No results for \"href\".'):count(1)");
    await insertText(".o-mail-DiscussSearch input", "odoo.com", { replace: true });
    await animationFrame();
    await waitFor(
        ".o-mail-MessagingMenuItem:has(:text('You: Visit https://www.odoo.com')):count(1)"
    );
    await insertText(".o-mail-DiscussSearch input", "website", { replace: true });
    await animationFrame();
    await waitFor(
        ".o-mail-MessagingMenuItem:has(:text('You: Visit https://www.odoo.com')):count(1)"
    );
});

test("push notification request stays on the chat tab regardless of user notification preference", async () => {
    mockPermission("notifications", "prompt");
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(
        ".o-mail-MessagingMenu-tab:has(:text('Chats')) .o-mail-MessagingMenu-tabCounter:text(1):count(1)"
    );
    await waitFor(".o-mail-NotificationItem-name:text('Turn on notifications'):count(1)");
    getService("mail.store").self_user.notification_type = "inbox";
    await waitFor(
        ".o-mail-MessagingMenu-tab:has(:text('Chats')) .o-mail-MessagingMenu-tabCounter:text(1):count(1)"
    );
    await waitFor(".o-mail-NotificationItem-name:text('Turn on notifications'):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Notifications')):count(1)");
    await openMessagingMenu(MENU_ACTIVE_IDS.NOTIFICATION);
    await waitFor(`.o-mail-MessagingMenuEmpty:has(:text("You're all caught up!")):count(1)`);
});

test("convert meeting to group chat (self)", async () => {
    const pyEnv = await startServer();
    const channelIds = pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId, channel_role: "owner" }),
            ],
            channel_type: "group",
            default_display_mode: "video_full_screen",
            name: "Meeting 1",
        },
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId, channel_role: "owner" }),
            ],
            channel_type: "group",
            default_display_mode: "video_full_screen",
            name: "Meeting 2",
        },
    ]);
    await start();
    await openDiscuss(channelIds[0]);
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Meetings')).active:count(1)");
    await waitFor(".o-mail-MessagingMenuItem:count(2)");
    await waitFor(".o-mail-MessagingMenuItem .o-active:has(:text('Meeting 1')):count(1)");
    await click(".o-mail-MessagingMenuItem:has(:text('Meeting 2')) [title='Chat Actions']");
    await click(".o-dropdown-item:text('Convert to Chat')");
    await waitFor(".o-mail-MessagingMenuItem:count(1)");
    await click(".o-mail-MessagingMenuItem:has(:text('Meeting 1')) [title='Chat Actions']");
    await click(".o-dropdown-item:text('Convert to Chat')");
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Chats')).active:count(1)");
    await waitFor(".o-mail-MessagingMenuItem:count(2)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Meeting 1')):count(1)");
    await waitFor(
        `.o-mail-NotificationMessage:has(:text('${serverState.partnerName} converted this meeting into a group chat')):count(1)`
    );
});

test("sync the meeting when another member converts it to a group chat", async () => {
    const pyEnv = await startServer();
    const userId = pyEnv["res.users"].create({ name: "Alice", im_status: "online" });
    const partnerId = pyEnv["res.partner"].create({ name: "Alice", user_ids: [userId] });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId, channel_role: "owner" }),
        ],
        channel_type: "group",
        default_display_mode: "video_full_screen",
        name: "Meeting 1",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Meetings')).active:count(1)");
    await waitFor(".o-mail-MessagingMenuItem .o-active:has(:text('Meeting 1')):count(1)");
    await withUser(userId, () =>
        getService("mail.store").fetchStoreData("/discuss/channel/meeting_to_group_chat", {
            channel_id: channelId,
        })
    );
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Chats')).active:count(1)");
    await waitFor(".o-mail-MessagingMenuItem .o-active:has(:text('Meeting 1')):count(1)");
    await waitFor(
        "   .o-mail-NotificationMessage:has(:text('Alice converted this meeting into a group chat')):count(1)"
    );
});

test("non app wide tab tracks its own counter but doesn't participate to the global one", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "hello",
        model: "res.partner",
        needaction: true,
        res_id: partnerId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    patch(messagingMenuHelpers, {
        _get_menu_tab_domain(env, tab_id) {
            if (tab_id === "test_not_app_wide") {
                return [["needaction", "=", true]];
            }
            return super._get_menu_tab_domain(env, tab_id);
        },
    });
    patch(MessagingMenu.prototype, {
        setup() {
            super.setup(...arguments);
            this.testTab = fields.One("MessagingMenuTab", {
                compute: () => ({
                    id: "test_not_app_wide",
                    recordType: "mail.message",
                    appWide: false,
                    includesMessage: (m) => m.needaction,
                }),
            });
        },
    });
    await start();
    const messagingMenu = getService("mail.store").messagingMenu;
    await waitUntil(() => messagingMenu.testTab.counter === 1);
    expect(messagingMenu.globalCounter).toBe(0);
});

test("tab added after boot fetches its own counter without re-fetching the others", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "hello",
        model: "res.partner",
        needaction: true,
        res_id: partnerId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    patch(messagingMenuHelpers, {
        _get_menu_tab_domain(env, tab_id) {
            if (tab_id === "test_dynamic") {
                return [["needaction", "=", true]];
            }
            return super._get_menu_tab_domain(env, tab_id);
        },
    });
    listenStoreFetch("/mail/messaging_menu/initialize_counters", {
        logParams: ["/mail/messaging_menu/initialize_counters"],
    });
    patch(MessagingMenu.prototype, {
        setup() {
            super.setup(...arguments);
            this.testDynamicOn = fields.Attr(false);
            this.testTab = fields.One("MessagingMenuTab", {
                compute() {
                    if (!this.testDynamicOn) {
                        return;
                    }
                    return {
                        id: "test_dynamic",
                        recordType: "mail.message",
                        label: "Dynamic Tab",
                        includesMessage: (m) => m.needaction,
                    };
                },
            });
        },
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.NOTIFICATION);
    await waitFor(".o-mail-MessagingMenuItem:count(1)");
    await expect.waitForSteps([
        `store fetch: /mail/messaging_menu/initialize_counters - ${JSON.stringify({
            filter_id_by_tab_id_by_record_type: {
                "mail.message": { bookmark: null, notification: "notification_unread" },
                "discuss.channel": {
                    all: null,
                    chat: null,
                    channel: null,
                    meeting: "meeting_today",
                },
            },
        })}`,
    ]);
    getService("mail.store").messagingMenu.testDynamicOn = true;
    await waitFor(
        ".o-mail-MessagingMenu-tab:has(:text('Dynamic Tab')):has(.badge:text(1)):count(1)"
    );
    await expect.waitForSteps([
        `store fetch: /mail/messaging_menu/initialize_counters - ${JSON.stringify({
            filter_id_by_tab_id_by_record_type: { "mail.message": { test_dynamic: null } },
        })}`,
    ]);
});

test("hovering the systray button preloads the menu content only once", async () => {
    listenStoreFetch("/mail/messaging_menu/discuss.channel/load_more");
    await start();
    await hover(".o_menu_systray i[aria-label='Messages']");
    await expect.waitForSteps(["store fetch: /mail/messaging_menu/discuss.channel/load_more"]);
    await leave();
    await hover(".o_menu_systray i[aria-label='Messages']");
    await openMessagingMenu();
    await waitFor(".o-mail-MessagingMenuInDropdown");
    expect.verifySteps([]);
});

test("pressing a tab preloads its content only once, before the click is completed", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "msg",
        model: "res.partner",
        needaction: true,
        res_id: partnerId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    listenStoreFetch([
        "/mail/messaging_menu/discuss.channel/load_more",
        "/mail/messaging_menu/mail.message/load_more",
    ]);
    await start();
    await openMessagingMenu();
    await expect.waitForSteps(["store fetch: /mail/messaging_menu/discuss.channel/load_more"]);
    await waitFor(".o-mail-MessagingMenu-tab[data-id='notification']");
    await pointerDown(".o-mail-MessagingMenu-tab[data-id='notification']");
    await expect.waitForSteps(["store fetch: /mail/messaging_menu/mail.message/load_more"]);
    await pointerUp(".o-mail-MessagingMenu-tab[data-id='notification']");
    await waitFor(".o-mail-MessagingMenu-tab[data-id='notification'].active");
    await pointerDown(".o-mail-MessagingMenu-tab[data-id='notification']");
    await pointerUp(".o-mail-MessagingMenu-tab[data-id='notification']");
    expect.verifySteps([]);
});

test("search on bookmark tab includes poll messages", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageIds = pyEnv["mail.message"].create(
        [0, 1].map(() => ({
            body: "",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
            bookmarked_partner_ids: [serverState.partnerId],
        }))
    );
    const optionIds = pyEnv["mail.poll.option"].create([
        { option_label: "pizza" },
        { option_label: "burger" },
    ]);
    pyEnv["mail.poll"].create({
        end_message_id: messageIds[1],
        option_ids: optionIds,
        poll_question: "what would you like to have?",
        start_message_id: messageIds[0],
        winning_option_id: optionIds[0],
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.BOOKMARK);
    await waitFor(".o-mail-MessagingMenuItem:count(2)");
    await insertText(".o-mail-DiscussSearch input", "pizza");
    await waitFor(".o-mail-MessagingMenuItem:count(2)");
    await insertText(".o-mail-DiscussSearch input", "burger", { replace: true });
    await waitFor(".o-mail-MessagingMenuItem:count(1)");
});
