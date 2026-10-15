import {
    click,
    contains,
    defineMailModels,
    insertText,
    listenStoreFetch,
    openDiscuss,
    openFormView,
    openMessagingMenu,
    setupChatHub,
    start,
    startServer,
    triggerHotkey,
    waitStoreFetch,
    MENU_ACTIVE_IDS,
} from "@mail/../tests/mail_test_helpers";
import { PEEK_DELAY } from "@mail/utils/common/hooks";
import { describe, expect, mockTouch, test, waitFor } from "@odoo/hoot";
import {
    animationFrame,
    hover,
    leave,
    manuallyDispatchProgrammaticEvent,
    press,
    queryOne,
    rightClick,
    waitForNone,
} from "@odoo/hoot-dom";
import { advanceTime, mockDate } from "@odoo/hoot-mock";
import {
    Command,
    getService,
    mockService,
    onRpc,
    serverState,
} from "@web/../tests/web_test_helpers";

import { deserializeDateTime } from "@web/core/l10n/dates";
import { rpc } from "@web/core/network/rpc";
import { getOrigin } from "@web/core/utils/urls";
import { range } from "@web/core/utils/numbers";

describe.current.tags("desktop");
defineMailModels();

test("default thread rendering", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelIds = pyEnv["discuss.channel"].create([
        { name: "General", channel_type: "channel" },
        { name: "MyGroup", channel_type: "group" },
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "chat",
        },
    ]);
    pyEnv["mail.message"].create({
        body: "Bookmarked message",
        bookmarked_partner_ids: [serverState.partnerId],
        model: "discuss.channel",
        res_id: channelIds[0],
    });
    await start();
    await openDiscuss();
    await contains(".o-mail-MessagingMenu-tab:has(:text('Notifications'))");
    await click(".o-mail-MessagingMenu-tab[data-id='notification']");
    await contains(".o-mail-MessagingMenu-tab.active:has(:text('Notifications'))");
    await contains(".o-mail-MessagingMenuEmpty:has(:text('You\\'re all caught up!'))");
    await click(".o-mail-MessagingMenu-tab[data-id='channel']");
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await contains(
        ".o-mail-MessagingMenuItem:has(.o-mail-NotificationItem.o-active):has(:text('General'))"
    );
    await contains(".o-mail-Thread:has(:text('Welcome to #General!'))");
    await click(".o-mail-MessagingMenu-tab[data-id='chat']");
    await click(".o-mail-NotificationItem:has(:text('MyGroup'))");
    await contains(
        ".o-mail-MessagingMenuItem:has(.o-mail-NotificationItem.o-active):has(:text('MyGroup'))"
    );
    await click(".o-mail-NotificationItem:has(:text('Demo'))");
    await contains(
        ".o-mail-MessagingMenuItem:has(.o-mail-NotificationItem.o-active):has(:text('Demo'))"
    );
    await contains(".o-mail-Thread:has(:text('Demo'))");
});

test("sidebar: can open chat actions", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, channel_role: "owner" }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss();
    await contains(".o-mail-MessagingMenuItem");
    await contains(".o-mail-MessagingMenuItem:has(:text('Demo'))");
    await contains(".o-mail-MessagingMenuItem img[alt='Thread Image']");
    await click("[title='Chat Actions']");
    await waitFor(".o-dropdown-item:count(8)", { timeout: 3000 });
    await waitFor(".o-mail-ActionList-group:count(4)");
    const group = range(0, 4).map((i) => `.o-mail-ActionList-group:eq(${i})`);
    await waitFor(`${group[0]} .o-dropdown-item:count(2)`);
    await waitFor(`${group[0]} .o-dropdown-item:eq(0):text('Start Video Call')`);
    await waitFor(`${group[0]} .o-dropdown-item:eq(1):text('Start Call')`);
    await waitFor(`${group[1]} .o-dropdown-item:count(2)`);
    await waitFor(`${group[1]} .o-dropdown-item:eq(0):text('Invite People')`);
    await waitFor(`${group[1]} .o-dropdown-item:eq(1):text('Add to Favorites')`);
    await waitFor(`${group[2]} .o-dropdown-item:count(3)`);
    await waitFor(`${group[2]} .o-dropdown-item:eq(0):text('Mute Conversation')`);
    await waitFor(`${group[2]} .o-dropdown-item:eq(1):text('View Recordings')`);
    await waitFor(`${group[2]} .o-dropdown-item:eq(2):text('Advanced Settings')`);
    await waitFor(`${group[3]} .o-dropdown-item:count(1)`);
    await waitFor(`${group[3]} .o-dropdown-item:text('Hide Until New Message')`);
    await contains(".o-mail-MessagingMenuItem .badge", { count: 0 });
    await click(".o-mail-DiscussApp-sidebar");
    await contains(".o-dropdown-item", { count: 0 });
    // Can also right-click to see messaging menu item actions
    await rightClick(".o-mail-MessagingMenuItem");
    await contains(".o-mail-MessagingMenuItem[data-right-clicking]");
    await waitFor(".o-dropdown-item:count(8)");
});

test("sidebar: dispatch recording action", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, channel_role: "owner" }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    const expectedAction = {
        type: "ir.actions.act_window",
        res_model: "discuss.call.history",
        views: [[false, "form"]],
        res_id: 42,
    };
    onRpc("discuss.channel", "action_view_recordings", ({ args }) => {
        expect(args).toEqual([[channelId]]);
        expect.step("action_view_recordings");
        return expectedAction;
    });
    mockService("action", {
        doAction(action) {
            if (action.res_model !== "discuss.call.history") {
                return super.doAction(...arguments);
            }
            expect(action).toEqual(expectedAction);
            expect.step("doAction");
        },
    });
    await start();
    await openDiscuss();
    await click("[title='Chat Actions']");
    const recordingGroup = ".o-mail-ActionList-group:eq(2)";
    await waitFor(`${recordingGroup} .o-dropdown-item:eq(0):text('Mute Conversation')`);
    await waitFor(`${recordingGroup} .o-dropdown-item:eq(1):text('View Recordings')`);
    await waitFor(`${recordingGroup} .o-dropdown-item:eq(2):text('Advanced Settings')`);
    await click(`${recordingGroup} .o-dropdown-item:eq(1)`);
    await expect.waitForSteps(["action_view_recordings", "doAction"]);
});

test("sidebar: open pinned channel", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await contains(".o-mail-Composer-input[placeholder='Message #General…']");
    await contains(".o-mail-DiscussContent-threadName", { value: "General" });
});

test("sidebar: open channel and leave it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    onRpc("discuss.channel", "action_unfollow", ({ args }) => {
        expect.step("action_unfollow");
        expect(args[0]).toBe(channelId);
    });
    setupChatHub({ opened: [channelId] });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await contains(".o-mail-DiscussContent-threadName", { value: "General" });
    await expect.waitForSteps([]);
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Leave Conversation')");
    await click(".o_dialog button:text('Leave Conversation')");
    await contains(".o-mail-MessagingMenuItem:has(:text('General'))", { count: 0 });
    await contains(".o-mail-DiscussContent:text(No conversation selected.)");
    await expect.waitForSteps(["action_unfollow"]);
});

test.tags("focus required");
test("chat - channel should count unread message", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["res.users"].create({ partner_id: partnerId, im_status: "offline" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ message_unread_counter: 1, partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss();
    await contains(".o-mail-MessagingMenu-tab:has(:text('Chats')) .o-discuss-badge:text(1)");
    await contains(".o-mail-NotificationItem:has(:text('Demo')) .o-discuss-badge:text(1)");
    await click(".o-mail-NotificationItem:has(:text('Demo'))");
    await contains(".o-mail-Message");
    await contains(".o-discuss-badge", { count: 0 });
});

test.tags("focus required");
test("mark channel as seen on last message visible", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        channel_member_ids: [
            Command.create({ message_unread_counter: 1, partner_id: serverState.partnerId }),
        ],
    });
    pyEnv["mail.message"].create({
        body: "not empty",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem.o-interest:has(:text(test))");
    await contains(".o-mail-Message");
    await contains(".o-mail-NotificationItem.o-interest:has(:text(test))", { count: 0 });
});

test("sidebar: public channel rendering", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({
        name: "channel1",
        channel_type: "channel",
        group_public_id: false,
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-MessagingMenuItem:has(:text('channel1'))", {
        contains: ["[data-icon='public']"],
    });
});

test("channel - avatar: should have correct avatar", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        avatar_cache_key: "notaDateCache",
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-MessagingMenuItem img");
    await contains(
        `img[data-src='${getOrigin()}/web/image/discuss.channel/${channelId}/avatar_128?unique=notaDateCache']`
    );
});

test("channel - avatar: should update avatar url from bus", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        avatar_cache_key: "notaDateCache",
        name: "test",
    });
    await start();
    await openDiscuss(channelId);
    await contains(
        `img[data-src='${getOrigin()}/web/image/discuss.channel/${channelId}/avatar_128?unique=notaDateCache']`,
        { count: 2 }
    );
    await getService("orm").call("discuss.channel", "write", [
        [channelId],
        { image_128: "This field does not matter" },
    ]);
    const result = pyEnv["discuss.channel"].search_read([["id", "=", channelId]]);
    const newCacheKey = result[0]["avatar_cache_key"];
    await contains(
        `img[data-src='${getOrigin()}/web/image/discuss.channel/${channelId}/avatar_128?unique=${newCacheKey}']`,
        { count: 3 }
    );
});

test("chat - avatar: should have correct avatar", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["res.users"].create({ partner_id: partnerId, im_status: "offline" });
    const partner = pyEnv["res.partner"].search_read([["id", "=", partnerId]])[0];
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss();
    await contains(".o-mail-MessagingMenuItem img");
    await contains(
        `img[data-src='${getOrigin()}/web/image/res.partner/${partnerId}/avatar_128?unique=${
            deserializeDateTime(partner.write_date).ts
        }']`
    );
});

test("chat should be sorted by last activity time", async () => {
    const pyEnv = await startServer();
    const [demo_id, yoshi_id] = pyEnv["res.partner"].create([{ name: "Demo" }, { name: "Yoshi" }]);
    pyEnv["res.users"].create([{ partner_id: demo_id }, { partner_id: yoshi_id }]);
    pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [
                Command.create({
                    last_interest_dt: "2000-01-01 10:00:00",
                    partner_id: serverState.partnerId,
                }),
                Command.create({ partner_id: demo_id }),
            ],
            channel_type: "chat",
        },
        {
            channel_member_ids: [
                Command.create({
                    last_interest_dt: "2000-02-01 10:00:00",
                    partner_id: serverState.partnerId,
                }),
                Command.create({ partner_id: yoshi_id }),
            ],
            channel_type: "chat",
        },
    ]);
    await start();
    await openDiscuss();
    await contains(".o-mail-MessagingMenuItem:has(:text('Yoshi'))", {
        before: [".o-mail-MessagingMenuItem:has(:text('Demo'))"],
    });
    await click(".o-mail-NotificationItem:has(:text('Demo'))");
    await insertText(".o-mail-Composer-input[placeholder='Message Demo…']", "Blabla");
    await press("Enter");
    await contains(".o-mail-Message:has(:text('Blabla'))");
    await contains(".o-mail-MessagingMenuItem:has(:text('Demo'))", {
        before: [".o-mail-MessagingMenuItem:has(:text('Yoshi'))"],
    });
});

test("Can unpin chat channel", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ channel_type: "chat" });
    await start();
    await openDiscuss();
    await contains(".o-mail-MessagingMenuItem:has(:text('Mitchell Admin'))");
    await click("[title='Chat Actions']");
    await click(".o-dropdown-item:text('Hide Until New Message')");
    await contains(".o-mail-MessagingMenuItem:has(:text('Mitchell Admin'))", { count: 0 });
});

test("No 'Hide Until New Message' on conversation with self in call", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Partner1" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["partner_id", "=", partnerId],
        ["channel_id", "=", channelId],
    ]);
    pyEnv["discuss.channel.rtc.session"].create({
        channel_id: channelId,
        channel_member_id: memberId,
    });
    await start();
    await openDiscuss(channelId);
    await click("button[title='Join Call']");
    await contains(".o-discuss-Call.o-selfInCall");
    await click("[title='Chat Actions']");
    await contains(".o-dropdown-item:text('Invite People')");
    await contains(".o-dropdown-item:text('Hide Until New Message')", { count: 0 });
    await click("button[title='Disconnect']");
    await contains(".o-discuss-Call.o-selfInCall", { count: 0 });
    await click("[title='Chat Actions']");
    await contains(".o-dropdown-item:text('Hide Until New Message')");
});

test("opening a hidden channel re-pins it", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create([
        {
            channel_type: "channel",
            name: "InitialChannel",
        },
        {
            channel_type: "channel",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    unpin_dt: "2021-01-01 12:00:00",
                }),
            ],
            name: "General",
        },
    ]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-MessagingMenuItem:has(:text('InitialChannel'))");
    await contains(".o-mail-MessagingMenuItem:has(:text('General'))", { count: 0 });
    await triggerHotkey("control+k");
    await click(".o-mail-DiscussCommand-nameContainer:text('General')");
    await contains(".o-mail-MessagingMenuItem:has(:text('General'))");
});

test("Can leave channel", async () => {
    mockDate("2023-01-03 12:00:00");
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_type: "channel",
        channel_member_ids: [
            Command.create({
                partner_id: serverState.partnerId,
                last_interest_dt: "2021-01-03 12:00:00",
            }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-MessagingMenuItem:has(:text('General'))");
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Leave Conversation')");
    await click(".o_dialog button:text('Leave Conversation')");
    await contains(".o-mail-MessagingMenuItem:has(:text('General'))", { count: 0 });
});

test("Leaving channel does not open another conversation", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["discuss.channel"].create({ name: "Sales" });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-DiscussContent-threadName", { value: "General" });
    await contains(
        ".o-mail-MessagingMenuItem:has(.o-mail-NotificationItem.o-active):has(:text('General'))"
    );
    await contains(".o-mail-NotificationItem.o-active");
    await click(".o-mail-MessagingMenuItem:has(:text('General')) [title='Channel Actions']");
    await click(".o-dropdown-item:contains('Leave Conversation')");
    await click(".o_dialog button:text('Leave Conversation')");
    await contains(".o-mail-MessagingMenuItem:has(:text('General'))", { count: 0 });
    await contains(".o-mail-MessagingMenuItem:has(:text('Sales'))");
    await contains(".o-mail-DiscussContent:text(No conversation selected.)");
    await contains(".o-mail-NotificationItem.o-active", { count: 0 });
});

test("Do no channel_info after unpin", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    listenStoreFetch("discuss.channel");
    setupChatHub({ opened: [channelId] });
    await start();
    // ensure onRpc is at least set up properly (because then it is asserted negatively)
    await waitStoreFetch("discuss.channel");
    await openDiscuss(channelId);
    await click("[title='Chat Actions']");
    await click(".o-dropdown-item:contains('Hide Until New Message')");
    rpc("/mail/message/post", {
        thread_id: channelId,
        thread_model: "discuss.channel",
        post_data: {
            body: "Hello world",
            message_type: "comment",
        },
    });
    // weak test, no guarantee that we waited long enough for the potential rpc to be done
    await animationFrame();
    await waitStoreFetch();
});

test.tags("focus required");
test("Tab unread counter up to date after mention is marked as seen", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Chuck" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "group",
    });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        model: "discuss.channel",
        res_id: channelId,
        body: "@Mitchell Admin",
        needaction: true,
    });
    pyEnv["mail.notification"].create([
        {
            mail_message_id: messageId,
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
    ]);
    await start();
    await openDiscuss();
    await contains(".o-mail-MessagingMenuItem .o-discuss-badge");
    await click(".o-mail-NotificationItem");
    await contains(".o-mail-MessagingMenuItem .o-discuss-badge", { count: 0 });
});

test("Unpinning channel closes its chat window", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "Sales" });
    await start();
    await openFormView("discuss.channel");
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem");
    await contains(".o-mail-ChatWindow-displayName:text('Sales')");
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Leave Conversation')");
    await openFormView("discuss.channel");
    await contains(".o-mail-ChatWindow-displayName:text('Sales')", { count: 0 });
});

test.tags("focus required");
test("Update channel data via bus notification", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "Sales",
        channel_type: "channel",
        create_uid: serverState.userId,
    });
    const env1 = await start({ asTab: true });
    const env2 = await start({ asTab: true, waitUntilSubscribe: false });
    await openDiscuss(channelId, { target: env1 });
    await openDiscuss(channelId, { target: env2 });
    await contains(`${env1.selector} .o-mail-MessagingMenuItem:has(:text('Sales'))`);
    await insertText(`${env1.selector} .o-mail-DiscussContent-threadName`, "test");
    await triggerHotkey("Enter");
<<<<<<< 98404abb395b4354a0719855d2b9f7765df26c32
    await contains(`${env2.selector} .o-mail-MessagingMenuItem:has(:text('Salestest'))`);
||||||| fe880c214b0d6817ea0974b3527d6f0a01db6da9
    await contains(`${env2.selector} .o-mail-DiscussSidebarChannel-itemName:text('Salestest')`);
});

test("sidebar: show loading on initial opening", async () => {
    // This could load a lot of data (all pinned conversations)
    const { promise, resolve } = Promise.withResolvers();
    listenStoreFetch("channels_as_member", {
        async onRpc() {
            expect.step("before channels_as_member");
            await promise;
        },
    });
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss();
    await contains(
        ".o-mail-DiscussSidebarCategory:contains('Channels') .fa.fa-circle-o-notch.fa-spin"
    );
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('General')", { count: 0 });
    await expect.waitForSteps(["before channels_as_member"]);
    resolve();
    await waitStoreFetch("channels_as_member");
    await contains(
        ".o-mail-DiscussSidebarCategory:contains('Channels') .fa.fa-circle-o-notch.fa-spin",
        { count: 0 }
    );
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('General')");
});

test("Can make sidebar smaller", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebar");
    const normalWidth = queryFirst(".o-mail-DiscussSidebar").getBoundingClientRect().width;
    await (
        await drag(".o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel_handle")
    ).drop(".o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel_handle", {
        position: { x: 0 },
    });
    await contains(".o-mail-DiscussSidebar.o-compact");
    const compactWidth = queryFirst(".o-mail-DiscussSidebar").getBoundingClientRect().width;
    expect(normalWidth).toBeGreaterThan(compactWidth);
    expect(normalWidth).toBeGreaterThan(compactWidth / 2, {
        message: "compact mode is at least twice smaller than nomal mode",
    });
});

async function hoverFloatingPanelThenLeave(trigger, panelContent) {
    await hover(trigger);
    await contains(`.o-mail-DiscussSidebar-floatingMenu ${panelContent}`);
    await hover(`.o-mail-DiscussSidebar-floatingMenu ${panelContent}`);
    await advanceTime(500);
    await contains(`.o-mail-DiscussSidebar-floatingMenu ${panelContent}`);
    await hover(".o-mail-DiscussSidebar-floatingMenu");
    await advanceTime(500);
    await contains(`.o-mail-DiscussSidebar-floatingMenu ${panelContent}`);
    await hover(".o-mail-DiscussContent");
    await contains(".o-mail-DiscussSidebar-floatingMenu", { count: 0 });
}

test("Compact sidebar channel panel closes when the mouse leaves it", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "general", channel_type: "channel" });
    await start();
    getService("mail.store").discuss.isSidebarCompact = true;
    await openDiscuss();
    await hoverFloatingPanelThenLeave(".o-mail-DiscussSidebarChannel", "span:text('general')");
});

test("Compact sidebar sub-channel panel closes when the mouse leaves it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "Main Channel" });
    const subChannelId = pyEnv["discuss.channel"].create({
        name: "Sub Channel",
        parent_channel_id: channelId,
    });
    await start();
    getService("mail.store").discuss.isSidebarCompact = true;
    await openDiscuss(subChannelId);
    await hoverFloatingPanelThenLeave(
        ".o-mail-DiscussSidebarSubchannel",
        ".user-select-none:text('Sub Channel')"
    );
});

test("Compact sidebar category panel closes when the mouse leaves it", async () => {
    await start();
    getService("mail.store").discuss.isSidebarCompact = true;
    await openDiscuss();
    await hoverFloatingPanelThenLeave(
        ".o-mail-DiscussSidebarCategory-channel",
        "span:text('Channels')"
    );
});

test("Compact sidebar mailbox panel closes when the mouse leaves it", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    await start();
    getService("mail.store").discuss.isSidebarCompact = true;
    await openDiscuss();
    await hoverFloatingPanelThenLeave(
        ".o-mail-Mailbox[data-mailbox-id='inbox']",
        "span:text('Inbox')"
    );
});

test("Compact sidebar meeting panel closes when the mouse leaves it", async () => {
    await start();
    getService("mail.store").discuss.isSidebarCompact = true;
    await openDiscuss();
    await hoverFloatingPanelThenLeave(
        ".o-mail-DiscussSidebar button[data-hotkey='m']",
        "span:text('New Meeting')"
    );
});

test("Sidebar compact is locally persistent (saved in local storage)", async () => {
    const DISCUSS_SIDEBAR_COMPACT_LS = makeRecordFieldLocalId(
        DiscussApp.localId(),
        "isSidebarCompact"
    );
    browser.localStorage.setItem(DISCUSS_SIDEBAR_COMPACT_LS, toRawValue(true));
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebar.o-compact");
    await (
        await drag(".o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel_handle")
    ).drop(".o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel_handle", {
        position: { x: 1000 },
    });
    await contains(".o-mail-DiscussSidebar:not(.o-compact)");
    expect(browser.localStorage.getItem(DISCUSS_SIDEBAR_COMPACT_LS)).toBe(null);
    await (
        await drag(".o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel_handle")
    ).drop(".o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel_handle", {
        position: { x: 0 },
    });
    await contains(".o-mail-DiscussSidebar.o-compact");
    expect(browser.localStorage.getItem(DISCUSS_SIDEBAR_COMPACT_LS)).toBe(toRawValue(true));
});

test("Compact sidebar search panel opens on hover and closes when the mouse leaves it", async () => {
    const DISCUSS_SIDEBAR_COMPACT_LS = makeRecordFieldLocalId(
        DiscussApp.localId(),
        "isSidebarCompact"
    );
    browser.localStorage.setItem(DISCUSS_SIDEBAR_COMPACT_LS, toRawValue(true));
    await start();
    await openDiscuss();
    await hover(".o-mail-DiscussSearch-inputContainer");
    await contains(".o-mail-DiscussSidebar-floatingMenu span:text('Search conversations')");
    await hover(".o-mail-DiscussSidebar-floatingMenu span:text('Search conversations')");
    await advanceTime(500);
    await contains(".o-mail-DiscussSidebar-floatingMenu span:text('Search conversations')");
    await hover(".o-mail-DiscussContent");
    await contains(".o-mail-DiscussSidebar-floatingMenu", { count: 0 });
});

test("Compact sidebar search panel closes when clicking search", async () => {
    const DISCUSS_SIDEBAR_COMPACT_LS = makeRecordFieldLocalId(
        DiscussApp.localId(),
        "isSidebarCompact"
    );
    browser.localStorage.setItem(DISCUSS_SIDEBAR_COMPACT_LS, toRawValue(true));
    await start();
    await openDiscuss();
    await hover(".o-mail-DiscussSearch-inputContainer");
    await contains(".o-mail-DiscussSidebar-floatingMenu span:text('Search conversations')");
    await click(".o-mail-DiscussSearch-inputContainer");
    await contains(".o_command_palette");
    await contains(".o-mail-DiscussSidebar-floatingMenu", { count: 0 });
    await hover(".o_command_palette");
    await press("Escape");
    await contains(".o_command_palette", { count: 0 });
    await hover(".o-mail-DiscussSearch-inputContainer");
    await contains(".o-mail-DiscussSidebar-floatingMenu span:text('Search conversations')");
});

test("Compact sidebar search panel closes when the mouse goes to the command palette", async () => {
    const DISCUSS_SIDEBAR_COMPACT_LS = makeRecordFieldLocalId(
        DiscussApp.localId(),
        "isSidebarCompact"
    );
    browser.localStorage.setItem(DISCUSS_SIDEBAR_COMPACT_LS, toRawValue(true));
    await start();
    await openDiscuss();
    await hover(".o-mail-DiscussSearch-inputContainer");
    await contains(".o-mail-DiscussSidebar-floatingMenu span:text('Search conversations')");
    await press(["control", "k"]);
    await hover(".o_command_palette");
    await contains(".o-mail-DiscussSidebar-floatingMenu", { count: 0 });
});

test("Sidebar compact is crosstab synced", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        create_uid: serverState.userId,
        name: "General",
    });
    const env1 = await start({ asTab: true });
    const env2 = await start({ asTab: true, waitUntilSubscribe: false });
    await openDiscuss(channelId, { target: env1 });
    await openDiscuss(channelId, { target: env2 });
    await contains(`${env1.selector} .o-mail-DiscussSidebar:not(.o-compact)`);
    await contains(`${env2.selector} .o-mail-DiscussSidebar:not(.o-compact)`);
    await (
        await drag(
            `.o-mail-Discuss-asTabContainer[data-as-tab-id='${env1.discussAsTabId}']
            .o-mail-DiscussSidebar-resizablePanelContainer
            .o_resizable_panel_handle`
        )
    ).drop(
        `.o-mail-Discuss-asTabContainer[data-as-tab-id='${env1.discussAsTabId}']
        .o-mail-DiscussSidebar-resizablePanelContainer
        .o_resizable_panel_handle`,
        { position: { x: 0 } }
    );
    await contains(`${env1.selector} .o-mail-DiscussSidebar.o-compact`);
    await contains(`${env2.selector} .o-mail-DiscussSidebar.o-compact`);
=======
    await contains(`${env2.selector} .o-mail-DiscussSidebarChannel-itemName:text('Salestest')`);
});

test("sidebar: show loading on initial opening", async () => {
    // This could load a lot of data (all pinned conversations)
    const { promise, resolve } = Promise.withResolvers();
    listenStoreFetch("channels_as_member", {
        async onRpc() {
            expect.step("before channels_as_member");
            await promise;
        },
    });
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss();
    await contains(
        ".o-mail-DiscussSidebarCategory:contains('Channels') .fa.fa-circle-o-notch.fa-spin"
    );
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('General')", { count: 0 });
    await expect.waitForSteps(["before channels_as_member"]);
    resolve();
    await waitStoreFetch("channels_as_member");
    await contains(
        ".o-mail-DiscussSidebarCategory:contains('Channels') .fa.fa-circle-o-notch.fa-spin",
        { count: 0 }
    );
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('General')");
});

test("Can make sidebar smaller", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebar");
    const normalWidth = queryFirst(".o-mail-DiscussSidebar").getBoundingClientRect().width;
    await (
        await drag(".o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel_handle")
    ).drop(".o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel_handle", {
        position: { x: 0 },
    });
    await contains(".o-mail-DiscussSidebar.o-compact");
    const compactWidth = queryFirst(".o-mail-DiscussSidebar").getBoundingClientRect().width;
    expect(normalWidth).toBeGreaterThan(compactWidth);
    expect(normalWidth).toBeGreaterThan(compactWidth / 2, {
        message: "compact mode is at least twice smaller than nomal mode",
    });
});

async function hoverFloatingPanelThenLeave(trigger, panelContent) {
    await hover(trigger);
    await contains(`.o-mail-DiscussSidebar-floatingMenu ${panelContent}`);
    await hover(`.o-mail-DiscussSidebar-floatingMenu ${panelContent}`);
    await advanceTime(500);
    await contains(`.o-mail-DiscussSidebar-floatingMenu ${panelContent}`);
    await hover(".o-mail-DiscussSidebar-floatingMenu");
    await advanceTime(500);
    await contains(`.o-mail-DiscussSidebar-floatingMenu ${panelContent}`);
    await hover(".o-mail-DiscussContent");
    await contains(".o-mail-DiscussSidebar-floatingMenu", { count: 0 });
}

test("Compact sidebar channel panel closes when the mouse leaves it", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "general", channel_type: "channel" });
    await start();
    getService("mail.store").discuss.isSidebarCompact = true;
    await openDiscuss();
    await hoverFloatingPanelThenLeave(".o-mail-DiscussSidebarChannel", "span:text('general')");
});

test("Compact sidebar sub-channel panel closes when the mouse leaves it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "Main Channel" });
    const subChannelId = pyEnv["discuss.channel"].create({
        name: "Sub Channel",
        parent_channel_id: channelId,
    });
    await start();
    getService("mail.store").discuss.isSidebarCompact = true;
    await openDiscuss(subChannelId);
    await hoverFloatingPanelThenLeave(
        ".o-mail-DiscussSidebarSubchannel",
        ".user-select-none:text('Sub Channel')"
    );
});

test("Compact sidebar category panel closes when the mouse leaves it", async () => {
    await start();
    getService("mail.store").discuss.isSidebarCompact = true;
    await openDiscuss();
    await hoverFloatingPanelThenLeave(
        ".o-mail-DiscussSidebarCategory-channel",
        "span:text('Channels')"
    );
});

test("Compact sidebar mailbox panel closes when the mouse leaves it", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    await start();
    getService("mail.store").discuss.isSidebarCompact = true;
    await openDiscuss();
    await hoverFloatingPanelThenLeave(
        ".o-mail-Mailbox[data-mailbox-id='inbox']",
        "span:text('Inbox')"
    );
});

test("Compact sidebar meeting panel closes when the mouse leaves it", async () => {
    await start();
    getService("mail.store").discuss.isSidebarCompact = true;
    await openDiscuss();
    await hoverFloatingPanelThenLeave(
        ".o-mail-DiscussSidebar button[data-hotkey='m']",
        "span:text('New Meeting')"
    );
});

test("Sidebar compact is locally persistent (saved in local storage)", async () => {
    const DISCUSS_SIDEBAR_COMPACT_LS = makeRecordFieldLocalId(
        DiscussApp.localId(),
        "isSidebarCompact"
    );
    browser.localStorage.setItem(DISCUSS_SIDEBAR_COMPACT_LS, toRawValue(true));
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebar.o-compact");
    await (
        await drag(".o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel_handle")
    ).drop(".o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel_handle", {
        position: { x: 1000 },
    });
    await contains(".o-mail-DiscussSidebar:not(.o-compact)");
    expect(browser.localStorage.getItem(DISCUSS_SIDEBAR_COMPACT_LS)).toBe(null);
    await (
        await drag(".o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel_handle")
    ).drop(".o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel_handle", {
        position: { x: 0 },
    });
    await contains(".o-mail-DiscussSidebar.o-compact");
    expect(browser.localStorage.getItem(DISCUSS_SIDEBAR_COMPACT_LS)).toBe(toRawValue(true));
});

test("Compact sidebar search panel opens on hover and closes when the mouse leaves it", async () => {
    const DISCUSS_SIDEBAR_COMPACT_LS = makeRecordFieldLocalId(
        DiscussApp.localId(),
        "isSidebarCompact"
    );
    browser.localStorage.setItem(DISCUSS_SIDEBAR_COMPACT_LS, toRawValue(true));
    await start();
    await openDiscuss();
    await hover(".o-mail-DiscussSearch-inputContainer");
    await contains(".o-mail-DiscussSidebar-floatingMenu span:text('Search conversations')");
    await hover(".o-mail-DiscussSidebar-floatingMenu span:text('Search conversations')");
    await advanceTime(500);
    await contains(".o-mail-DiscussSidebar-floatingMenu span:text('Search conversations')");
    await hover(".o-mail-DiscussContent");
    await contains(".o-mail-DiscussSidebar-floatingMenu", { count: 0 });
});

test("Compact sidebar search panel closes when clicking search", async () => {
    const DISCUSS_SIDEBAR_COMPACT_LS = makeRecordFieldLocalId(
        DiscussApp.localId(),
        "isSidebarCompact"
    );
    browser.localStorage.setItem(DISCUSS_SIDEBAR_COMPACT_LS, toRawValue(true));
    await start();
    await openDiscuss();
    await hover(".o-mail-DiscussSearch-inputContainer");
    await contains(".o-mail-DiscussSidebar-floatingMenu span:text('Search conversations')");
    await click(".o-mail-DiscussSearch-inputContainer");
    await contains(".o_command_palette");
    await contains(".o-mail-DiscussSidebar-floatingMenu", { count: 0 });
    await hover(".o_command_palette");
    await press("Escape");
    await contains(".o_command_palette", { count: 0 });
    await hover(".o-mail-DiscussSearch-inputContainer");
    await contains(".o-mail-DiscussSidebar-floatingMenu span:text('Search conversations')");
});

test("Compact sidebar search panel closes when the mouse goes to the command palette", async () => {
    const DISCUSS_SIDEBAR_COMPACT_LS = makeRecordFieldLocalId(
        DiscussApp.localId(),
        "isSidebarCompact"
    );
    browser.localStorage.setItem(DISCUSS_SIDEBAR_COMPACT_LS, toRawValue(true));
    await start();
    await openDiscuss();
    await hover(".o-mail-DiscussSearch-inputContainer");
    await contains(".o-mail-DiscussSidebar-floatingMenu span:text('Search conversations')");
    await press(["control", "k"]);
    await hover(".o_command_palette");
    await contains(".o-mail-DiscussSidebar-floatingMenu", { count: 0 });
});

test("Sidebar compact is crosstab synced", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        create_uid: serverState.userId,
        name: "General",
    });
    const env1 = await start({ asTab: true });
    const env2 = await start({ asTab: true, waitUntilSubscribe: false });
    await openDiscuss(channelId, { target: env1 });
    await openDiscuss(channelId, { target: env2 });
    await contains(`${env1.selector} .o-mail-DiscussSidebar:not(.o-compact)`);
    await contains(`${env2.selector} .o-mail-DiscussSidebar:not(.o-compact)`);
    await (
        await drag(
            `.o-mail-Discuss-asTabContainer[data-as-tab-id='${env1.discussAsTabId}']
            .o-mail-DiscussSidebar-resizablePanelContainer
            .o_resizable_panel_handle`
        )
    ).drop(
        `.o-mail-Discuss-asTabContainer[data-as-tab-id='${env1.discussAsTabId}']
        .o-mail-DiscussSidebar-resizablePanelContainer
        .o_resizable_panel_handle`,
        { position: { x: 0 } }
    );
    await contains(`${env1.selector} .o-mail-DiscussSidebar.o-compact`);
    await contains(`${env2.selector} .o-mail-DiscussSidebar.o-compact`);
    await contains(
        `${env2.selector} .o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel[style*='width: 60px']`
    );
    const handle = `.o-mail-Discuss-asTabContainer[data-as-tab-id='${env1.discussAsTabId}']
        .o-mail-DiscussSidebar-resizablePanelContainer
        .o_resizable_panel_handle`;
    const { drop, moveTo } = await drag(handle);
    for (const x of [60, 80, 100, 150, 200]) {
        await moveTo(`.o-mail-Discuss-asTabContainer[data-as-tab-id='${env1.discussAsTabId}']`, {
            position: { x },
            relative: true,
        });
        await animationFrame();
    }
    await drop();
    await contains(`${env1.selector} .o-mail-DiscussSidebar:not(.o-compact)`);
    await contains(`${env2.selector} .o-mail-DiscussSidebar:not(.o-compact)`);
    await contains(
        `${env1.selector} .o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel:not([style*='width: 300px'])`
    );
    const { width } = queryFirst(
        `${env1.selector} .o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel`
    ).style;
    await contains(
        `${env2.selector} .o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel[style*='width: ${width}']`
    );
    const drag2 = await drag(handle);
    for (const x of [150, 80]) {
        await drag2.moveTo(
            `.o-mail-Discuss-asTabContainer[data-as-tab-id='${env1.discussAsTabId}']`,
            {
                position: { x },
                relative: true,
            }
        );
        await animationFrame();
    }
    await drag2.drop();
    await contains(`${env1.selector} .o-mail-DiscussSidebar.o-compact`);
    await contains(
        `${env2.selector} .o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel[style*='width: 60px']`
    );
    await animationFrame();
    expect(
        queryFirst(
            `${env1.selector} .o-mail-DiscussSidebar-resizablePanelContainer .o_resizable_panel`
        ).style.width
    ).not.toBe("60px");
>>>>>>> 83dbbe893b8d10df7ce1c52b5f980d95f18e2b33
});

test("Redirect to the thread containing the bookmark and highlight the message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        model: "discuss.channel",
        res_id: channelId,
        body: "<p>Hello there!!!</p>",
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await contains(".o-mail-Message");
    await rightClick(".o-mail-Message");
    await click(".o-dropdown-item:contains('Bookmark')");
    await click(".o-mail-MessagingMenu-tab[data-id='bookmark']:has(.badge:text(1))");
    await contains(".o-mail-MessagingMenu-tab.active:has(:text('Bookmarks'))");
    await click(".o-mail-NotificationItem:has(:text('You: Hello there!!!'))");
    await contains(".o-mail-NotificationItem:has(:text('General'))");
    await contains(".o-mail-Message.o-highlighted:has(:text('Hello there!!!'))");
});

test("Sidebar channels show correct notification counter based on settings", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users.settings"].create({
        user_id: serverState.userId,
        channel_notifications: "all",
    });
    const partnerId = pyEnv["res.partner"].create({ name: "Chuck" });
    const mentionsChannelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
        name: "Mentions",
    });
    const regularChannelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
        name: "Regular",
    });
    const mentionMessageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        model: "discuss.channel",
        res_id: mentionsChannelId,
        body: "@Mitchell Admin",
        needaction: true,
    });
    pyEnv["mail.notification"].create([
        {
            mail_message_id: mentionMessageId,
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
    ]);
    pyEnv["mail.message"].create([
        {
            author_id: partnerId,
            model: "discuss.channel",
            res_id: mentionsChannelId,
            body: "test",
        },
        {
            author_id: partnerId,
            model: "discuss.channel",
            res_id: regularChannelId,
            body: "test",
        },
    ]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-MessagingMenuItem:has(:text('Mentions')) .badge:text('2')");
    await contains(".o-mail-MessagingMenuItem:has(:text('Regular')) .badge:text('1')");
    rpc("/discuss/settings/custom_notifications", { custom_notifications: false }); // default: @mention only
    await contains(".o-mail-MessagingMenuItem:has(:text('Mentions')) .badge:text('1')");
    await contains(".o-mail-MessagingMenuItem:has(:text('Regular')) .badge.o-empty");
    rpc("/discuss/settings/custom_notifications", { custom_notifications: "no_notif" });
    await contains(".o-mail-MessagingMenuItem:has(:text('Mentions')) .badge.o-empty");
    await contains(".o-mail-MessagingMenuItem:has(:text('Regular')) .badge.o-empty");
});

test("add and remove channel from favorites updates sidebar", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({
        name: "General",
        channel_type: "channel",
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click(
        ".o-mail-NotificationItem:has(:text('General')) .o-mail-MessagingMenu-actions button"
    );
    await click(".o-dropdown-item:contains('Add to Favorites')");
    await contains(".o-mail-MessagingMenuItem:has(:text('General')) [data-icon='star']");
    await click(
        ".o-mail-NotificationItem:has(:text('General')) .o-mail-MessagingMenu-actions button"
    );
    await click(".o-dropdown-item:contains('Remove from Favorites')");
    await contains(".o-mail-MessagingMenuItem:has(:text('General')) [data-icon='star']", {
        count: 0,
    });
});

test("Muted group chats show notification counter from mentions-only", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Chuck" });
    const [channelId_1, channelId_2] = pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "group",
            name: "Sales Team",
        },
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "group",
            name: "Development Team",
        },
    ]);
    const messageIds = pyEnv["mail.message"].create([
        {
            author_id: partnerId,
            model: "discuss.channel",
            res_id: channelId_2,
            body: "@Mitchell Admin",
            needaction: true,
        },
        {
            author_id: partnerId,
            model: "discuss.channel",
            res_id: channelId_1,
            body: "test",
        },
        {
            author_id: partnerId,
            model: "discuss.channel",
            res_id: channelId_2,
            body: "test",
        },
    ]);
    pyEnv["mail.notification"].create([
        {
            mail_message_id: messageIds[0],
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
    ]);
    await start();
    await openDiscuss();
    await contains(".o-mail-MessagingMenuItem:has(:text('Sales Team')) .badge:text('1')");
    await contains(".o-mail-MessagingMenuItem:has(:text('Development Team')) .badge:text('2')");
    rpc("/discuss/settings/mute", { minutes: -1, channel_id: channelId_1 });
    rpc("/discuss/settings/mute", { minutes: -1, channel_id: channelId_2 });
    await contains(".o-mail-MessagingMenuItem:has(:text('Sales Team')) .badge", { count: 0 });
    await contains(".o-mail-MessagingMenuItem:has(:text('Development Team')) .badge:text('1')");
});

test("hovering a conversation of the sidebar shows a preview of its last message", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "Hello!",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss();
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Demo')):count(1)");
    await hover(".o-mail-MessagingMenuItem:has(:text('Demo')) .o-mail-NotificationItem");
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-ThreadPreview:text('Demo Hello!'):count(1)");
    expect(".o-mail-ThreadPreview-description").toHaveCount(0);
    await leave();
    await waitForNone(".o-mail-ThreadPreview");
});

test("preview of a conversation shows its whole name and its description", async () => {
    const pyEnv = await startServer();
    const name = "Customer support for the delivery of the spring collection";
    pyEnv["discuss.channel"].create({ description: "Delays and returns", name });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(`.o-mail-MessagingMenuItem:has(:text('${name}')):count(1)`);
    await hover(`.o-mail-MessagingMenuItem:has(:text('${name}')) .o-mail-NotificationItem`);
    await advanceTime(PEEK_DELAY);
    await waitFor(`.o-mail-ThreadPreview-name:text('${name}'):count(1)`);
    expect(".o-mail-ThreadPreview-description:text('Delays and returns')").toHaveCount(1);
    expect(
        ".o-mail-ThreadPreview[data-tail-side='left'] .o-mail-ThreadPreview-tail:visible"
    ).toHaveCount(1);
    const nameEl = queryOne(".o-mail-ThreadPreview-name");
    expect(nameEl.scrollWidth).toBe(nameEl.clientWidth);
});

test("hovering the call participants of a conversation does not show its preview", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["discuss.channel.rtc.session"].create({
        channel_id: channelId,
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: pyEnv["res.partner"].create({ name: "Demo" }),
        }),
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(
        ".o-mail-MessagingMenuItem:has(:text('General')) .o-mail-MessagingMenuCallParticipants:count(1)"
    );
    await hover(".o-mail-MessagingMenuCallParticipants");
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(".o-mail-ThreadPreview").toHaveCount(0);
    await hover(".o-mail-MessagingMenuItem:has(:text('General')) .o-mail-NotificationItem");
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-ThreadPreview:count(1)");
});

test("clicking a conversation of the sidebar closes its preview and shows none while it is open", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    const channelItem = ".o-mail-MessagingMenuItem:has(:text('General')) .o-mail-NotificationItem";
    await waitFor(`${channelItem}:count(1)`);
    await hover(channelItem);
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-ThreadPreview:count(1)");
    await click(channelItem);
    await contains(".o-mail-DiscussContent-threadName", { value: "General" });
    await waitForNone(".o-mail-ThreadPreview");
    await leave();
    await hover(channelItem);
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(channelItem).toHaveCount(1);
    expect(".o-mail-ThreadPreview").toHaveCount(0);
});

test("hovering a conversation shows no preview while a menu of the sidebar is open", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create([{ name: "General" }, { name: "Sales" }]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-MessagingMenuItem:has(:text('General')) [title='Channel Actions']");
    await waitFor(".o-discuss-dropdownMenu:count(1)");
    await hover(".o-mail-MessagingMenuItem:has(:text('Sales')) .o-mail-NotificationItem");
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(".o-discuss-dropdownMenu").toHaveCount(1);
    expect(".o-mail-ThreadPreview").toHaveCount(0);
    await press("Escape");
    await waitForNone(".o-discuss-dropdownMenu");
    await leave();
    await hover(".o-mail-MessagingMenuItem:has(:text('Sales')) .o-mail-NotificationItem");
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-ThreadPreview:count(1)");
});

test("tapping a conversation of the sidebar shows no preview", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    const channelItem = ".o-mail-MessagingMenuItem:has(:text('General')) .o-mail-NotificationItem";
    await waitFor(`${channelItem}:count(1)`);
    mockTouch(true);
    await hover(channelItem);
    // browsers follow a tap with compatibility mouse events
    await manuallyDispatchProgrammaticEvent(queryOne(channelItem), "mouseenter");
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(channelItem).toHaveCount(1);
    expect(".o-mail-ThreadPreview").toHaveCount(0);
    mockTouch(false);
    await leave();
    await hover(channelItem);
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-ThreadPreview:count(1)");
});

test("a conversation moving under a still pointer shows no preview", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    const channelItem = ".o-mail-MessagingMenuItem:has(:text('General')) .o-mail-NotificationItem";
    await waitFor(`${channelItem}:count(1)`);
    // a list reordered under a still pointer fires the enter events, but no move
    await manuallyDispatchProgrammaticEvent(queryOne(channelItem), "pointerenter");
    await manuallyDispatchProgrammaticEvent(queryOne(channelItem), "mouseenter");
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(channelItem).toHaveCount(1);
    expect(".o-mail-ThreadPreview").toHaveCount(0);
    await hover(channelItem);
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-ThreadPreview:count(1)");
});
