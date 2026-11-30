import { waitForChannels } from "@bus/../tests/bus_test_helpers";

import { defineLivechatModels } from "@im_livechat/../tests/livechat_test_helpers";

import {
    click,
    contains,
    openDiscuss,
    openFormView,
    start,
    startServer,
    MENU_ACTIVE_IDS,
} from "@mail/../tests/mail_test_helpers";
import { StorePlugin } from "@mail/core/common/store_plugin";

import { makeRecordFieldLocalId } from "@mail/model/misc";
import { PEEK_DELAY } from "@mail/utils/common/hooks";
import { toRawValue } from "@mail/utils/common/local_storage";

import { describe, expect, test, tick } from "@odoo/hoot";
import { advanceTime, hover, waitFor, waitForNone } from "@odoo/hoot-dom";
import { mockDate } from "@odoo/hoot-mock";

import { rpc } from "@web/core/network/rpc";
import {
    Command,
    getService,
    mockService,
    onRpc,
    serverState,
} from "@web/../tests/web_test_helpers";

defineLivechatModels();
describe.current.tags("desktop");

test("Show looking for help in the sidebar", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: pyEnv["res.groups"]
            .search_read([["id", "=", serverState.groupLivechatId]])
            .map(({ id }) => id),
        notification_type: "inbox",
    });
    const bobPartnerId = pyEnv["res.partner"].create({
        name: "bob",
        user_ids: [Command.create({ name: "bob" })],
    });
    const bobChannelId = pyEnv["discuss.channel"].create({
        channel_type: "livechat",
        channel_member_ids: [],
        livechat_status: "need_help",
    });
    pyEnv["discuss.channel.member"].create({
        channel_id: bobChannelId,
        partner_id: bobPartnerId,
        livechat_member_type: "visitor",
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.LIVECHAT);
    await click("button:text('Help Needed')");
    await waitFor(".o-mail-MessagingMenuItem:has(:text(bob)):count(1)");
    await waitForChannels(["im_livechat.looking_for_help"]);
    await rpc("/im_livechat/session/update_status", {
        channel_id: bobChannelId,
        livechat_status: "in_progress",
    });
    await waitForNone(".o-mail-MessagingMenuItem:has(:text(bob))");
    await rpc("/im_livechat/session/update_status", {
        channel_id: bobChannelId,
        livechat_status: "need_help",
    });
    await click(".o-mail-NotificationItem:has(:text(bob))");
    await waitFor(".o-mail-NotificationItem.o-active:has(:text(bob)):count(1)");
    await waitForChannels([`discuss.channel_${bobChannelId}`]);
    await rpc("/im_livechat/session/update_status", {
        channel_id: bobChannelId,
        livechat_status: "in_progress",
    });
    await waitFor(".o-livechat-LivechatStatusSelection .o-inProgress.active:count(1)");
    await click("button:text('All')");
    await waitFor(".o-mail-MessagingMenuItem:has(:text(bob)):count(1)");
});

test("Looking for help chats are listed above own chats, the longest waiting first", async () => {
    mockDate("2023-01-03 14:00:00");
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: pyEnv["res.groups"]
            .search_read([["id", "=", serverState.groupLivechatId]])
            .map(({ id }) => id),
    });
    const [waitingGuestId, recentGuestId, ownGuestId] = pyEnv["mail.guest"].create([
        { name: "Visitor Waiting" },
        { name: "Visitor Recent" },
        { name: "Visitor Own" },
    ]);
    const waitingChannelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [],
        channel_type: "livechat",
        livechat_looking_for_help_since_dt: "2023-01-03 13:30:00",
        livechat_status: "need_help",
    });
    const recentChannelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [],
        channel_type: "livechat",
        livechat_looking_for_help_since_dt: "2023-01-03 13:50:00",
        livechat_status: "need_help",
    });
    const ownChannelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
        ],
        channel_type: "livechat",
        livechat_status: "in_progress",
    });
    pyEnv["discuss.channel.member"].create([
        { channel_id: waitingChannelId, guest_id: waitingGuestId, livechat_member_type: "visitor" },
        { channel_id: recentChannelId, guest_id: recentGuestId, livechat_member_type: "visitor" },
        { channel_id: ownChannelId, guest_id: ownGuestId, livechat_member_type: "visitor" },
    ]);
    // The newest message would list the most recent request first.
    pyEnv["mail.message"].create([
        {
            author_guest_id: ownGuestId,
            body: "Hello",
            date: "2023-01-03 13:00:00",
            model: "discuss.channel",
            res_id: ownChannelId,
        },
        {
            author_guest_id: waitingGuestId,
            body: "Still there?",
            date: "2023-01-03 13:30:00",
            model: "discuss.channel",
            res_id: waitingChannelId,
        },
        {
            author_guest_id: recentGuestId,
            body: "Help",
            date: "2023-01-03 13:50:00",
            model: "discuss.channel",
            res_id: recentChannelId,
        },
    ]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.LIVECHAT);
    await waitFor(`
        .o-mail-MessagingMenu-sectionTitle:contains('Looking for help')
        + .o-mail-MessagingMenuItem:has(:text('Visitor Waiting'))
        + .o-mail-MessagingMenuItem:has(:text('Visitor Recent'))
        + .o-mail-MessagingMenu-sectionTitle:text('My chats')
        + .o-mail-MessagingMenuItem:has(:text('Visitor Own'))
    `);
});

test("Looking for help section folds and lists 5 chats before showing the others", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: pyEnv["res.groups"]
            .search_read([["id", "=", serverState.groupLivechatId]])
            .map(({ id }) => id),
    });
    for (const minute of [1, 2, 3, 4, 5, 6, 7]) {
        const guestId = pyEnv["mail.guest"].create({ name: `Visitor ${minute}` });
        const channelId = pyEnv["discuss.channel"].create({
            channel_member_ids: [],
            channel_type: "livechat",
            livechat_looking_for_help_since_dt: `2023-01-03 13:0${minute}:00`,
            livechat_status: "need_help",
        });
        pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            guest_id: guestId,
            livechat_member_type: "visitor",
        });
    }
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.LIVECHAT);
    await contains(".o-mail-MessagingMenuItem", { count: 5 });
    await contains(".o-mail-MessagingMenuItem:has(:text('Visitor 5'))");
    await contains(".o-mail-MessagingMenuItem:has(:text('Visitor 6'))", { count: 0 });
    await click("button:text('Show 2 more')");
    await contains(".o-mail-MessagingMenuItem", { count: 7 });
    await click(".o-mail-MessagingMenu-sectionTitle[aria-expanded='true']");
    await contains(".o-mail-MessagingMenu-sectionTitle[aria-expanded='false']");
    await contains(".o-mail-MessagingMenuItem", { count: 0 });
    const livechatTab = getService(StorePlugin).store.messagingMenu.livechatTab;
    expect(
        localStorage.getItem(makeRecordFieldLocalId(livechatTab.localId, "foldedChannelSectionIds"))
    ).toBe(toRawValue(["looking_for_help"]));
    await click(".o-mail-MessagingMenu-sectionTitle[aria-expanded='false']");
    await contains(".o-mail-MessagingMenuItem", { count: 5 });
    await contains("button:text('Show 2 more')");
});

test("Own chats load when chats looking for help fill the first page", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: pyEnv["res.groups"]
            .search_read([["id", "=", serverState.groupLivechatId]])
            .map(({ id }) => id),
    });
    for (let i = 1; i <= 20; i++) {
        const guestId = pyEnv["mail.guest"].create({ name: `Visitor ${i}` });
        const channelId = pyEnv["discuss.channel"].create({
            channel_member_ids: [],
            channel_type: "livechat",
            livechat_status: "need_help",
        });
        pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            guest_id: guestId,
            livechat_member_type: "visitor",
        });
    }
    const ownGuestId = pyEnv["mail.guest"].create({ name: "Visitor Own" });
    const ownChannelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
        ],
        channel_type: "livechat",
        livechat_status: "in_progress",
    });
    pyEnv["discuss.channel.member"].create({
        channel_id: ownChannelId,
        guest_id: ownGuestId,
        livechat_member_type: "visitor",
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.LIVECHAT);
    await contains("button:text('Show 15 more')");
    await waitFor(`
        .o-mail-MessagingMenu-sectionTitle:text('My chats')
        + .o-mail-MessagingMenuItem:has(:text('Visitor Own'))
    `);
});

test("Live chat taken by another operator is listed in my chats until no longer displayed", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: pyEnv["res.groups"]
            .search_read([["id", "=", serverState.groupLivechatId]])
            .map(({ id }) => id),
    });
    const [takenGuestId, waitingGuestId, ownGuestId] = pyEnv["mail.guest"].create([
        { name: "Visitor Taken" },
        { name: "Visitor Waiting" },
        { name: "Visitor Own" },
    ]);
    const [takenChannelId, waitingChannelId] = pyEnv["discuss.channel"].create([
        { channel_member_ids: [], channel_type: "livechat", livechat_status: "need_help" },
        { channel_member_ids: [], channel_type: "livechat", livechat_status: "need_help" },
    ]);
    const ownChannelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
        ],
        channel_type: "livechat",
        livechat_status: "in_progress",
    });
    pyEnv["discuss.channel.member"].create([
        { channel_id: takenChannelId, guest_id: takenGuestId, livechat_member_type: "visitor" },
        { channel_id: waitingChannelId, guest_id: waitingGuestId, livechat_member_type: "visitor" },
        { channel_id: ownChannelId, guest_id: ownGuestId, livechat_member_type: "visitor" },
    ]);
    await start();
    await openDiscuss(takenChannelId);
    await contains(".o-mail-NotificationItem.o-active:has(:text('Visitor Taken'))");
    await waitForChannels(["im_livechat.looking_for_help", `discuss.channel_${takenChannelId}`]);
    await rpc("/im_livechat/session/update_status", {
        channel_id: takenChannelId,
        livechat_status: "in_progress",
    });
    await contains(".o-livechat-LivechatStatusSelection .o-inProgress.active");
    await waitFor(`
        .o-mail-MessagingMenu-sectionTitle:contains('Looking for help')
        + .o-mail-MessagingMenuItem:has(:text('Visitor Waiting'))
        + .o-mail-MessagingMenu-sectionTitle:text('My chats')
        + .o-mail-MessagingMenuItem:has(.o-mail-NotificationItem.o-active:has(:text('Visitor Taken')))
        + .o-mail-MessagingMenuItem:has(:text('Visitor Own'))
    `);
    await click(".o-mail-NotificationItem:has(:text('Visitor Own'))");
    await contains(".o-mail-NotificationItem.o-active:has(:text('Visitor Own'))");
    await contains(".o-mail-NotificationItem:has(:text('Visitor Taken'))", { count: 0 });
});

test("Own chat looking for help stays in my chats with an exclamation point", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: pyEnv["res.groups"]
            .search_read([["id", "=", serverState.groupLivechatId]])
            .map(({ id }) => id),
    });
    const [waitingGuestId, ownGuestId] = pyEnv["mail.guest"].create([
        { name: "Visitor Waiting" },
        { name: "Visitor Own" },
    ]);
    const waitingChannelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [],
        channel_type: "livechat",
        livechat_status: "need_help",
    });
    const ownChannelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
        ],
        channel_type: "livechat",
        livechat_status: "need_help",
    });
    pyEnv["discuss.channel.member"].create([
        { channel_id: waitingChannelId, guest_id: waitingGuestId, livechat_member_type: "visitor" },
        { channel_id: ownChannelId, guest_id: ownGuestId, livechat_member_type: "visitor" },
    ]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.LIVECHAT);
    await waitFor(`
        .o-mail-MessagingMenu-sectionTitle:contains('Looking for help')
        + .o-mail-MessagingMenuItem:has(:text('Visitor Waiting'))
        + .o-mail-MessagingMenu-sectionTitle:text('My chats')
        + .o-mail-MessagingMenuItem:has(:text('Visitor Own'))
    `);
    await contains(
        ".o-mail-MessagingMenuItem:has(:text('Visitor Own')) .o-livechat-LivechatStatusLabel.o-help [data-icon='error']"
    );
});

test("Show join button when help is required and self is not a member", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: pyEnv["res.groups"]
            .search_read([["id", "=", serverState.groupLivechatId]])
            .map(({ id }) => id),
    });
    const bobPartnerId = pyEnv["res.partner"].create({
        name: "bob",
        user_ids: [Command.create({ name: "bob" })],
    });
    const channel = pyEnv["discuss.channel"].create({
        channel_type: "livechat",
        channel_member_ids: [Command.create({ partner_id: bobPartnerId })],
        livechat_status: "need_help",
    });
    await start();
    await openDiscuss(channel);
    await contains(".o-livechat-LivechatStatusSelection .active", { text: "Looking for help" });
    await click("button[name='join-channel']");
    await contains(".o-livechat-LivechatStatusSelection .active", { text: "In progress" });
    await waitForNone("button[name='join-livechat-needing-help']");
    await click(".o-livechat-LivechatStatusSelection button", { text: "Looking for help" });
    await contains(".o-livechat-LivechatStatusSelection .active", { text: "Looking for help" });
    // Now that we are members, the button is not shown, even if help is required.
    await waitForNone("button[name='join-channel']");
});

test("Show notification when joining a channel that already received help", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({
        name: "bob",
        user_ids: [Command.create({ name: "bob" })],
    });
    // Simulate another agent attempting to join the channel to provide help at the same time,
    // but succeeding just before the current agent (server returns false when it happens).
    onRpc("discuss.channel", "livechat_join_channel_needing_help", () => false);
    const channel = pyEnv["discuss.channel"].create({
        channel_type: "livechat",
        channel_member_ids: [Command.create({ partner_id: bobPartnerId })],
        livechat_status: "need_help",
    });
    await start();
    mockService("notification", {
        add: (message, options) => expect.step(`${options.type} - ${message}`),
    });
    await openDiscuss(channel);
    await contains(".o-livechat-LivechatStatusSelection .active", { text: "Looking for help" });
    await click("button[name='join-channel']");
    expect.waitForSteps(["warning - Someone has already joined this conversation"]);
    await click("[title='Chat Actions']");
});

test("Hide 'help already received' notification when channel is not visible", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const bobPartnerId = pyEnv["res.partner"].create({
        name: "bob",
        user_ids: [Command.create({ name: "bob" })],
    });
    // Simulate another agent attempting to join the channel to provide help at the same time,
    // but succeeding just before the current agent (server returns false when it happens).
    let joinChannelPromise;
    onRpc("discuss.channel", "livechat_join_channel_needing_help", async () => {
        await joinChannelPromise;
        return false;
    });
    const channel = pyEnv["discuss.channel"].create({
        channel_type: "livechat",
        channel_member_ids: [Command.create({ partner_id: bobPartnerId })],
        livechat_status: "need_help",
    });
    await start();
    mockService("notification", {
        add: (message, options) => expect.step(`${options.type} - ${message}`),
    });
    await openDiscuss(channel);
    await contains(".o-livechat-LivechatStatusSelection .active", { text: "Looking for help" });
    await click("button[name='join-channel']");
    await tick();
    expect.waitForSteps(["warning - Someone has already joined this conversation"]);
    const { promise, resolve: resolveJoinChannel } = Promise.withResolvers();
    joinChannelPromise = promise;
    await click("button[name='join-channel']");
    await openFormView("res.partner", serverState.partner_id);
    resolveJoinChannel();
    await tick();
    expect.waitForSteps([]);
});

test("Expertise matching hint is shown in the sidebar when chat is looking for help", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: pyEnv["res.groups"]
            .search_read([["id", "=", serverState.groupLivechatId]])
            .map(({ id }) => id),
    });
    const bobPartnerId = pyEnv["res.partner"].create({
        name: "bob",
        user_ids: [Command.create({ name: "bob" })],
    });
    const janePartnerId = pyEnv["res.partner"].create({
        name: "jane",
        user_ids: [Command.create({ name: "jane" })],
    });
    const expertiseIds = pyEnv["im_livechat.expertise"].create([{ name: "pricing" }]);
    pyEnv["res.users"].write([serverState.userId], { livechat_expertise_ids: expertiseIds });
    const [bobChannelId, janeChannelId] = pyEnv["discuss.channel"].create([
        {
            channel_type: "livechat",
            channel_member_ids: [],
            livechat_status: "need_help",
            livechat_expertise_ids: expertiseIds,
        },
        {
            channel_type: "livechat",
            channel_member_ids: [],
            livechat_status: "need_help",
        },
    ]);
    pyEnv["discuss.channel.member"].create([
        { channel_id: bobChannelId, partner_id: bobPartnerId, livechat_member_type: "visitor" },
        { channel_id: janeChannelId, partner_id: janePartnerId, livechat_member_type: "visitor" },
    ]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.LIVECHAT);
    await click("button:text('Help needed')");
    await waitFor(".o-mail-MessagingMenuItem:has(:text(bob)) [title='Relevant to your expertise']");
    await waitFor(".o-mail-MessagingMenuItem:has(:text(jane))");
    await waitFor(
        ".o-mail-MessagingMenuItem:has(:text(jane)):not(:has([title='Relevant to your expertise']))"
    );
});

test("Preview of a chat looking for help shows its description", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: pyEnv["res.groups"]
            .search_read([["id", "=", serverState.groupLivechatId]])
            .map(({ id }) => id),
    });
    const bobPartnerId = pyEnv["res.partner"].create({
        name: "bob",
        user_ids: [Command.create({ name: "bob" })],
    });
    const bobChannelId = pyEnv["discuss.channel"].create({
        channel_type: "livechat",
        channel_member_ids: [],
        description: "Delivery delayed",
        livechat_status: "need_help",
    });
    pyEnv["discuss.channel.member"].create({
        channel_id: bobChannelId,
        partner_id: bobPartnerId,
        livechat_member_type: "visitor",
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.LIVECHAT);
    await click("button:text('Help needed')");
    await waitFor(
        ".o-mail-MessagingMenuItem:has(:text(bob)) span:text('Delivery delayed'):not([title]):count(1)"
    );
    await hover(".o-mail-MessagingMenuItem:has(:text(bob)) .o-mail-NotificationItem");
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-ThreadPreview-description:text('Delivery delayed'):count(1)");
});
