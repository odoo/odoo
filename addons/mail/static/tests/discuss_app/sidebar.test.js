import {
    click,
    contains,
    defineMailModels,
    hover,
    insertText,
    isDiscussSidebarCategoryFolded,
    listenStoreFetch,
    openDiscuss,
    openFormView,
    setDiscussSidebarCategoryFoldState,
    setupChatHub,
    start,
    startServer,
    triggerHotkey,
    waitStoreFetch,
} from "@mail/../tests/mail_test_helpers";
import { toRawValue } from "@mail/utils/common/local_storage";
import { DiscussApp } from "@mail/core/public_web/discuss_app/discuss_app_model";
import { makeRecordFieldLocalId } from "@mail/model/misc";
import { describe, expect, test, waitFor } from "@odoo/hoot";
import { animationFrame, drag, press, queryFirst, rightClick } from "@odoo/hoot-dom";
import { advanceTime, mockDate } from "@odoo/hoot-mock";
import { Command, getService, onRpc, serverState, withUser } from "@web/../tests/web_test_helpers";
import { browser } from "@web/core/browser/browser";

import { deserializeDateTime } from "@web/core/l10n/dates";
import { rpc } from "@web/core/network/rpc";
import { getOrigin } from "@web/core/utils/urls";
import { range } from "@web/core/utils/numbers";

describe.current.tags("desktop");
defineMailModels();

test("Display discuss categories", async () => {
    const pyEnv = await startServer();
    const [categoryId1, categoryId2] = pyEnv["discuss.category"].create([
        { name: "rd" },
        { name: "services" },
    ]);
    pyEnv["discuss.channel"].create([
        {
            name: "general",
            channel_type: "channel",
        },
        {
            name: "rd-Discuss",
            channel_type: "channel",
            discuss_category_id: categoryId1,
        },
        {
            name: "office",
            channel_type: "channel",
            discuss_category_id: categoryId2,
        },
    ]);
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarCategory:text('Channels')");
    await contains(".o-mail-DiscussSidebarCategory:text('rd')");
    await contains(".o-mail-DiscussSidebarCategory:text('services')");
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('rd-Discuss')", {
        after: [".o-mail-DiscussSidebarCategory:text('rd')"],
        before: [".o-mail-DiscussSidebarCategory:text('services')"],
    });
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('office')", {
        after: [".o-mail-DiscussSidebarCategory:text('rd')"],
        before: [".o-mail-DiscussSidebarCategory:text('Channels')"],
    });
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('general')", {
        after: [".o-mail-DiscussSidebarCategory:text('services')"],
    });
});

test("toggling category button hide category items", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    await start();
    await openDiscuss("mail.box_inbox");
    await contains("button.o-active:text('Inbox')");
    await contains(".o-mail-DiscussSidebarChannel");
    await click(
        ":nth-child(1 of .o-mail-DiscussSidebarCategory) .o-mail-DiscussSidebarCategory-icon"
    );
    await contains(".o-mail-DiscussSidebarChannel", { count: 0 });
});

test("toggling category button does not hide active category items", async () => {
    const pyEnv = await startServer();
    const [channelId] = pyEnv["discuss.channel"].create([
        { name: "abc", channel_type: "channel" },
        { name: "def", channel_type: "channel" },
    ]);
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-DiscussSidebarChannel", { count: 2 });
    await contains(".o-mail-DiscussSidebarChannel.o-active");
    await click(
        ":nth-child(1 of .o-mail-DiscussSidebarCategory) .o-mail-DiscussSidebarCategory-icon"
    );
    await contains(".o-mail-DiscussSidebarChannel");
    await contains(".o-mail-DiscussSidebarChannel.o-active");
});

test("toggling category button does not hide active sub thread", async () => {
    const pyEnv = await startServer();
    const mainChannelId = pyEnv["discuss.channel"].create({ name: "Main Channel" });
    const subChannelId = pyEnv["discuss.channel"].create({
        name: "Sub Channel",
        parent_channel_id: mainChannelId,
    });
    await start();
    await openDiscuss(subChannelId);
    await contains(".o-mail-DiscussSidebar-item:has(:text('Main Channel'))");
    await contains(".o-mail-DiscussSidebar-item:has(:text('Sub Channel'))");
    await click(".o-mail-DiscussSidebar button:text('Channels')");
    await contains(".o-mail-DiscussSidebar-item:has(:text('Main Channel'))");
    await contains(".o-mail-DiscussSidebar-item:has(:text('Sub Channel'))");
});

test("sub threads are sorted with last_interest_dt", async () => {
    const pyEnv = await startServer();
    const mainChannelId = pyEnv["discuss.channel"].create({ name: "Main Channel" });
    const [subChannelId1] = pyEnv["discuss.channel"].create([
        {
            name: "Sub Channel_1",
            parent_channel_id: mainChannelId,
            last_interest_dt: "2021-01-02 12:00:00",
        },
        {
            name: "Sub Channel_2",
            parent_channel_id: mainChannelId,
            last_interest_dt: "2021-01-01 12:00:00",
        },
        {
            name: "Sub Channel_3",
            parent_channel_id: mainChannelId,
            last_interest_dt: "2021-01-03 12:00:00",
        },
    ]);
    await start();
    await openDiscuss(subChannelId1);
    await contains(".o-mail-DiscussSidebarChannel-subChannel", { count: 3 });
    await contains(".o-mail-DiscussSidebarChannel-subChannel:text('Sub Channel_3')", {
        before: [".o-mail-DiscussSidebarChannel-subChannel:text('Sub Channel_1')"],
    });
    await contains(".o-mail-DiscussSidebarChannel-subChannel:text('Sub Channel_1')", {
        before: [".o-mail-DiscussSidebarChannel-subChannel:text('Sub Channel_2')"],
    });
});

test("channel - command: should have view command when category is unfolded", async () => {
    await start();
    await openDiscuss();
    await contains("[title='View or join channels']");
});

test("Category fold is locally persistent (saved in local storage)", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["discuss.channel"].create([
        { name: "Main Channel" },
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "chat",
        },
    ]);
    setDiscussSidebarCategoryFoldState("channels", true);
    setDiscussSidebarCategoryFoldState("chats", true);
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarCategory:contains('Channels') i.oi-chevron-right");
    await click(".o-mail-DiscussSidebarCategory-toggler:contains('Channels')");
    await contains(".o-mail-DiscussSidebarCategory:contains('Channels') i.oi-chevron-down");
    await contains(".o-mail-DiscussSidebarCategory:contains('Direct messages') i.oi-chevron-right"); // unchanged
    expect(isDiscussSidebarCategoryFolded("channels")).toBe(false);
    expect(isDiscussSidebarCategoryFolded("chats")).toBe(true); // unchanged
    await click(".o-mail-DiscussSidebarCategory-toggler:contains('Channels')");
    await contains(".o-mail-DiscussSidebarCategory:contains('Channels') i.oi-chevron-right");
    await contains(".o-mail-DiscussSidebarCategory:contains('Direct messages') i.oi-chevron-right"); // unchanged
    expect(isDiscussSidebarCategoryFolded("channels")).toBe(true);
    expect(isDiscussSidebarCategoryFolded("chats")).toBe(true); // unchanged
    await click(".o-mail-DiscussSidebarCategory-toggler:contains('Direct messages')");
    await contains(".o-mail-DiscussSidebarCategory:contains('Direct messages') i.oi-chevron-down");
    await contains(".o-mail-DiscussSidebarCategory:contains('Channels') i.oi-chevron-right"); // unchanged
    expect(isDiscussSidebarCategoryFolded("channels")).toBe(true); // unchanged
    expect(isDiscussSidebarCategoryFolded("chats")).toBe(false);
    await click(".o-mail-DiscussSidebarCategory-toggler:contains('Channels')");
    await contains(".o-mail-DiscussSidebarCategory:contains('Direct messages') i.oi-chevron-down");
    await contains(".o-mail-DiscussSidebarCategory:contains('Channels') i.oi-chevron-down");
    expect(isDiscussSidebarCategoryFolded("channels")).toBe(false);
    expect(isDiscussSidebarCategoryFolded("chats")).toBe(false);
});

test("Category fold is crosstab synced", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    setDiscussSidebarCategoryFoldState("channels", true);
    const env1 = await start({ asTab: true });
    const env2 = await start({ asTab: true, waitUntilSubscribe: false });
    await openDiscuss(undefined, { target: env1 });
    await openDiscuss(undefined, { target: env2 });
    await contains(
        `${env1.selector} .o-mail-DiscussSidebarCategory:contains('Channels') i.oi-chevron-right`
    );
    await contains(
        `${env2.selector} .o-mail-DiscussSidebarCategory:contains('Channels') i.oi-chevron-right`
    );
    await click(`${env2.selector} .o-mail-DiscussSidebarCategory-toggler:contains('Channels')`);
    await contains(
        `${env1.selector} .o-mail-DiscussSidebarCategory:contains('Channels') i.oi-chevron-down`
    );
    await contains(
        `${env2.selector} .o-mail-DiscussSidebarCategory:contains('Channels') i.oi-chevron-down`
    );
});

test("channel - command: should have view command when category is folded", async () => {
    setDiscussSidebarCategoryFoldState("channels", true);
    await start();
    await openDiscuss();
    await click(".o-mail-DiscussSidebarCategory-channel .btn:text('Channels')");
    await contains("[title='View or join channels']");
});

test("sidebar: inbox with counter", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    pyEnv["mail.notification"].create({
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    await start();
    await openDiscuss();
    await contains("button:has(:text('Inbox'))", { contains: [".badge:text('1')"] });
});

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
    await openDiscuss("mail.box_inbox");
    await contains("button:text('Inbox')");
    await contains("button:has(:text('Bookmarks'))");
    await contains("button:text('History')");
    await contains(".o-mail-DiscussSidebar-item:has(:text('General'))");
    await contains("button.o-active:text('Inbox')");
    await contains(".o-mail-Thread:text('You're all caught up!')");
    await click("button:has(:text('Bookmarks'))");
    await contains("button.o-active:has(:text('Bookmarks'))");
    await contains(".o-mail-Message", { text: "Bookmarked message" });
    await click("button:text('History')");
    await contains("button.o-active:text('History')");
    await contains(
        ".o-mail-Thread:text('No history messages Messages marked as read will appear in the history.')"
    );
    await click(".o-mail-DiscussSidebarChannel-itemName:text('General')");
    await contains(".o-mail-DiscussSidebar-item.o-active:text('General')");
    await contains(".o-mail-Thread:has(:text('Welcome to #General!'))");
    await click(".o-mail-DiscussSidebarChannel-itemName:text('MyGroup')");
    await contains(".o-mail-DiscussSidebar-item.o-active:text('MyGroup')");
    await click(".o-mail-DiscussSidebarChannel-itemName:text('Demo')");
    await contains(".o-mail-DiscussSidebar-item.o-active:text('Demo')");
    await contains(".o-mail-Thread:has(:text('Demo'))");
});

test("sidebar: basic chat rendering", async () => {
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
    await contains(".o-mail-DiscussSidebarChannel");
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('Demo')");
    await contains(".o-mail-DiscussSidebarChannel img[alt='Thread Image']");
    await click("[title='Chat Actions']");
    await waitFor(".o-dropdown-item:count(7)", { timeout: 3000 });
    await waitFor(".o-mail-ActionList-group:count(4)");
    const group = range(0, 4).map((i) => `.o-mail-ActionList-group:eq(${i})`);
    await waitFor(`${group[0]} .o-dropdown-item:count(2)`);
    await waitFor(`${group[0]} .o-dropdown-item:eq(0):text('Start Video Call')`);
    await waitFor(`${group[0]} .o-dropdown-item:eq(1):text('Start Call')`);
    await waitFor(`${group[1]} .o-dropdown-item:count(2)`);
    await waitFor(`${group[1]} .o-dropdown-item:eq(0):text('Invite People')`);
    await waitFor(`${group[1]} .o-dropdown-item:eq(1):text('Add to Favorites')`);
    await waitFor(`${group[2]} .o-dropdown-item:count(2)`);
    await waitFor(`${group[2]} .o-dropdown-item:eq(0):text('Mute Conversation')`);
    await waitFor(`${group[2]} .o-dropdown-item:eq(1):text('Advanced Settings')`);
    await waitFor(`${group[3]} .o-dropdown-item:count(1)`);
    await waitFor(`${group[3]} .o-dropdown-item:text('Hide Until New Message')`);
    await contains(".o-mail-DiscussSidebarChannel .badge", { count: 0 });
});

test("sidebar: show pinned channel", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('General')");
});

test("sidebar: open pinned channel", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss();
    await click(".o-mail-DiscussSidebarChannel-itemName:text('General')");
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
    await openDiscuss();
    await click(".o-mail-DiscussSidebarChannel-itemName:text('General')");
    await contains(".o-mail-DiscussContent-threadName", { value: "General" });
    await expect.waitForSteps([]);
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Leave Channel')");
    await click("button:text('Leave Conversation')");
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('General')", { count: 0 });
    await contains(".o-mail-DiscussContent-threadName", { value: "Inbox" });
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
    await contains(".o-discuss-badge:text('1')");
    await click(".o-mail-DiscussSidebarChannel-itemName:text('Demo')");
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
    await openDiscuss();
    await click(".o-mail-DiscussSidebarChannel.o-unread:text('test')");
    await contains(".o-mail-DiscussSidebarChannel:not(.o-unread):text('test')");
});

test.tags("focus required");
test("focused channel is not shown as unread on receiving a message", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        name: "General",
    });
    const { promise: markAsRead, resolve: resolveMarkAsRead } = Promise.withResolvers();
    onRpc("/discuss/channel/mark_as_read", async () => {
        expect.step("mark_as_read");
        await markAsRead;
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Composer.o-focused");
    await contains(".o-mail-Thread-empty:has(:text('This is the start of the #General channel'))");
    await withUser(bobUserId, () =>
        rpc("/mail/message/post", {
            post_data: { body: "Hello", message_type: "comment" },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await contains(".o-mail-Message-content:has(:text('Hello'))");
    await expect.waitForSteps(["mark_as_read"]);
    await contains(".o-mail-DiscussSidebarChannel:not(.o-unread):has(:text('General'))");
    await contains(".o-mail-DiscussSidebarChannel-itemName:not(.o-fw-600):text('General')");
    await contains(
        ".o-mail-DiscussSidebarChannel:has(:text('General')) .o-mail-DiscussSidebar-unreadIndicator",
        { count: 0 }
    );
    resolveMarkAsRead();
});

test.tags("focus required");
test("channel left unread while its thread was focused stays unread in sidebar", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        name: "General",
    });
    pyEnv["discuss.channel"].create({ name: "Other" });
    onRpc("/discuss/channel/mark_as_read", () => expect.step("mark_as_read"));
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Composer.o-focused");
    await contains(".o-mail-Thread-empty:has(:text('This is the start of the #General channel'))");
    queryFirst(".o-mail-Thread").focus();
    await contains(".o-mail-Thread.o-focused");
    await withUser(bobUserId, () =>
        rpc("/mail/message/post", {
            post_data: { body: "Hello", message_type: "comment" },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await contains(".o-mail-Message-content:has(:text('Hello'))");
    await click(".o-mail-DiscussSidebarChannel:has(:text('Other'))");
    await contains(".o-mail-DiscussSidebarChannel.o-active:has(:text('Other'))");
    await contains(".o-mail-DiscussSidebarChannel.o-unread:has(:text('General'))");
    await contains(
        ".o-mail-DiscussSidebarChannel:has(:text('General')) .o-mail-DiscussSidebar-unreadIndicator"
    );
    await expect.waitForSteps([]);
});

test("channel - counter: should not have a counter if the category is unfolded and without needaction messages", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarCategory", {
        contains: [["i.oi.oi-chevron-down"], ["span:text('Channels')"], [".badge", { count: 0 }]],
    });
});

test("channel - counter: should not have a counter if the category is unfolded and with needaction messages", async () => {
    const pyEnv = await startServer();
    const [channelId_1, channelId_2] = pyEnv["discuss.channel"].create([
        { name: "channel1" },
        { name: "channel2" },
    ]);
    const [messageId_1, messageId_2] = pyEnv["mail.message"].create([
        {
            body: "message 1",
            model: "discuss.channel",
            res_id: channelId_1,
        },
        {
            body: "message_2",
            model: "discuss.channel",
            res_id: channelId_2,
        },
    ]);
    pyEnv["mail.notification"].create([
        {
            mail_message_id: messageId_1,
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
        {
            mail_message_id: messageId_2,
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
    ]);
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarCategory", {
        contains: [["i.oi.oi-chevron-down"], ["span:text('Channels')"], [".badge", { count: 0 }]],
    });
});

test("channel - counter: should not have a counter if category is folded and without needaction messages", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({});
    setDiscussSidebarCategoryFoldState("channels", true);
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarCategory", {
        contains: [["i.oi.oi-chevron-right"], ["span:text('Channels')"], [".badge", { count: 0 }]],
    });
});

test("channel - counter: should have correct value of needaction threads if category is folded and with needaction messages", async () => {
    const pyEnv = await startServer();
    const [channelId_1, channelId_2] = pyEnv["discuss.channel"].create([
        { name: "Channel_1" },
        { name: "Channel_2" },
    ]);
    const [messageId_1, messageId_2] = pyEnv["mail.message"].create([
        {
            body: "message 1",
            model: "discuss.channel",
            res_id: channelId_1,
        },
        {
            body: "message_2",
            model: "discuss.channel",
            res_id: channelId_2,
        },
    ]);
    pyEnv["mail.notification"].create([
        {
            mail_message_id: messageId_1,
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
        {
            mail_message_id: messageId_2,
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
    ]);
    setDiscussSidebarCategoryFoldState("channels", true);
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarCategory", {
        contains: [["i.oi.oi-chevron-right"], ["span:text('Channels')"], [".badge:text('2')"]],
    });
});

test("channel - counter: should count needaction sub threads if category is folded", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "Main Channel" });
    const subChannelId = pyEnv["discuss.channel"].create({
        name: "Sub Channel",
        parent_channel_id: channelId,
    });
    const messageId = pyEnv["mail.message"].create({
        body: "Hello @Mitchell Admin",
        model: "discuss.channel",
        partner_ids: [serverState.partnerId],
        res_id: subChannelId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    setDiscussSidebarCategoryFoldState("channels", true);
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarCategory", {
        contains: [["i.oi.oi-chevron-right"], ["span:text('Channels')"], [".badge:text('1')"]],
    });
});

test("chat - counter: should not have a counter if the category is unfolded and without unread messages", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ message_unread_counter: 0, partner_id: serverState.partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarCategory", {
        contains: [
            ["i.oi.oi-chevron-down"],
            ["span:text('Direct messages')"],
            [".badge", { count: 0 }],
        ],
    });
});

test("chat - counter: should not have a counter if the category is unfolded and with unread messages", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({
                message_unread_counter: 10,
                partner_id: serverState.partnerId,
            }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarCategory", {
        contains: [
            ["i.oi.oi-chevron-down"],
            ["span:text('Direct messages')"],
            [".badge", { count: 0 }],
        ],
    });
});

test("chat - counter: should not have a counter if category is folded and without unread messages", async () => {
    const pyEnv = await startServer();
    setDiscussSidebarCategoryFoldState("chats", true);
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ message_unread_counter: 0, partner_id: serverState.partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarCategory", {
        contains: [
            ["i.oi.oi-chevron-right"],
            ["span:text('Direct messages')"],
            [".badge", { count: 0 }],
        ],
    });
});

test("chat - counter: should have correct value of unread threads if category is folded and with unread messages", async () => {
    const pyEnv = await startServer();
    setDiscussSidebarCategoryFoldState("chats", true);
    const bobUserId = pyEnv["res.users"].create({ name: "Bob" });
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob", user_id: bobUserId.id });
    const channelIds = pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: bobPartnerId.id }),
            ],
            channel_type: "chat",
        },
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: bobPartnerId.id }),
            ],
            channel_type: "chat",
        },
    ]);
    pyEnv["mail.message"].create([
        {
            author_id: bobPartnerId,
            body: `hello channel 1`,
            model: "discuss.channel",
            res_id: channelIds[0],
            message_type: "comment",
        },
        {
            author_id: bobPartnerId,
            body: "hello channel 2",
            model: "discuss.channel",
            res_id: channelIds[1],
            message_type: "comment",
        },
    ]);
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarCategory", {
        contains: [
            ["i.oi.oi-chevron-right"],
            ["span:text('Direct messages')"],
            [".badge:text('2')"],
        ],
    });
});

test("favorite channels should be ordered case insensitive alphabetically", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create([
        {
            name: "Xyz",
            channel_member_ids: [
                Command.create({ is_favorite: true, partner_id: serverState.partnerId }),
            ],
        },
        {
            name: "abc",
            channel_member_ids: [
                Command.create({ is_favorite: true, partner_id: serverState.partnerId }),
            ],
        },
        {
            name: "Abc",
            channel_member_ids: [
                Command.create({ is_favorite: true, partner_id: serverState.partnerId }),
            ],
        },
        {
            name: "Est",
            channel_member_ids: [
                Command.create({ is_favorite: true, partner_id: serverState.partnerId }),
            ],
        },
        {
            name: "Xyz",
            channel_member_ids: [
                Command.create({ is_favorite: true, partner_id: serverState.partnerId }),
            ],
        },
        {
            name: "Équipe",
            channel_member_ids: [
                Command.create({ is_favorite: true, partner_id: serverState.partnerId }),
            ],
        },
        {
            name: "époque",
            channel_member_ids: [
                Command.create({ is_favorite: true, partner_id: serverState.partnerId }),
            ],
        },
    ]);
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarChannel:text('abc'):eq(0)", { textContent: "abc" });
    await contains(".o-mail-DiscussSidebarChannel:text('abc'):eq(1)", { textContent: "Abc" });
    await contains(".o-mail-DiscussSidebarChannel:text('Abc')", {
        before: [".o-mail-DiscussSidebarChannel:text('époque')"],
        count: 2,
    });
    await contains(".o-mail-DiscussSidebarChannel:text('époque')", {
        before: [".o-mail-DiscussSidebarChannel:text('Équipe')"],
    });
    await contains(".o-mail-DiscussSidebarChannel:text('Équipe')", {
        before: [".o-mail-DiscussSidebarChannel:text('Est')"],
    });
    await contains(".o-mail-DiscussSidebarChannel:text('Est')", {
        before: [".o-mail-DiscussSidebarChannel:text('Xyz')", { count: 2 }],
    });
});

test("sidebar channels should be ordered case insensitive alphabetically", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create([
        { name: "Xyz" },
        { name: "abc" },
        { name: "Abc" },
        { name: "Est" },
        { name: "Xyz" },
        { name: "Équipe" },
        { name: "époque" },
    ]);
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarChannel:text('abc'):eq(0)", { textContent: "abc" });
    await contains(".o-mail-DiscussSidebarChannel:text('abc'):eq(1)", { textContent: "Abc" });
    await contains(".o-mail-DiscussSidebarChannel:text('époque')", {
        before: [".o-mail-DiscussSidebarChannel:text('Équipe')"],
    });
    await contains(".o-mail-DiscussSidebarChannel:text('Équipe')", {
        before: [".o-mail-DiscussSidebarChannel:text('Est')"],
    });
    await contains(".o-mail-DiscussSidebarChannel:text('Est')", {
        before: [".o-mail-DiscussSidebarChannel:text('Xyz')", { count: 2 }],
    });
});

test("sidebar: public channel rendering", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({
        name: "channel1",
        channel_type: "channel",
        group_public_id: false,
    });
    await start();
    await openDiscuss();
    await contains("button:text('channel1')", { contains: [".fa-globe"] });
});

test("channel - avatar: should have correct avatar", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        avatar_cache_key: "notaDateCache",
    });
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarChannel img");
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

test("channel - states: the active category item should be visible even if the category is closed", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    pyEnv["discuss.channel"].create({ name: "channel1" });
    await start();
    await openDiscuss();
    await click("button:text('channel1')");
    await contains(".o-mail-DiscussSidebarChannel-container:text('channel1')");
    await click(".o-mail-DiscussSidebarCategory .btn:text('Channels')");
    await contains(".o-mail-DiscussSidebarCategory-channel .oi-chevron-right");
    await contains("button:text('channel1')");
    await click("button:text('Inbox')");
    await contains("button:text('channel1')", { count: 0 });
});

test("chat - states: the active category item should be visible even if the category is closed", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    pyEnv["discuss.channel"].create({ channel_type: "chat" });
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarCategory-chat .oi-chevron-down");
    await contains(".o-mail-DiscussSidebar button:text('Mitchell Admin')");
    await click("button:text('Mitchell Admin')");
    await contains("button.o-active:text('Mitchell Admin')");
    await click(".o-mail-DiscussSidebarCategory-chat .btn:text('Direct messages')");
    await contains(".o-mail-DiscussSidebarCategory-chat .oi-chevron-right");
    await contains(".o-mail-DiscussSidebar button:text('Mitchell Admin')");
    await click("button:text('Inbox')");
    await contains(".o-mail-DiscussSidebarCategory-chat .oi-chevron-right");
    await contains(".o-mail-DiscussSidebar button:text('Mitchell Admin')", { count: 0 });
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
    await contains(".o-mail-DiscussSidebarChannel img");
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
    await contains(".o-mail-DiscussSidebarChannel:text('Yoshi')", {
        before: [".o-mail-DiscussSidebarChannel:text('Demo')"],
    });
    await click(".o-mail-DiscussSidebarChannel:text('Demo')");
    // post a new message on the last channel
    await insertText(".o-mail-Composer-input[placeholder='Message Demo…']", "Blabla");
    await press("Enter");
    await contains(".o-mail-Message:has(:text('Blabla'))");
    await contains(".o-mail-DiscussSidebarChannel:text('Demo')", {
        before: [".o-mail-DiscussSidebarChannel:text('Yoshi')"],
    });
});

test("Can unpin chat channel", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ channel_type: "chat" });
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('Mitchell Admin')");
    await click("[title='Chat Actions']");
    await click(".o-dropdown-item:text('Hide Until New Message')");
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('Mitchell Admin')", { count: 0 });
});

test("No 'Hide Until New Message' on conversation with self in call", async () => {
    const pyEnv = await startServer();
    onRpc("/mail/rtc/session/notify_call_members", () => true);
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
            channel_type: "chat",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    unpin_dt: "2021-01-01 12:00:00",
                }),
            ],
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
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarChannel");
    await contains(".o-mail-DiscussSidebarChannel:has(:text('InitialChannel'))");
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('Mitchell Admin')", { count: 0 });
    await click("input[placeholder='Search']");
    await insertText(
        ".o_command_palette_search input[placeholder='Search conversations']",
        "Mitchell Admin"
    );
    await click(".o-mail-DiscussCommand-nameContainer:text('Mitchell Admin')");
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('Mitchell Admin')");
    await click("input[placeholder='Search']");
    await insertText(
        ".o_command_palette_search input[placeholder='Search conversations']",
        "General"
    );
    await click(".o-mail-DiscussCommand-nameContainer:text('General')");
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('General')");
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
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('General')");
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Leave Channel')");
    await click("button:text('Leave Conversation')");
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('General')", { count: 0 });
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
test("Group unread counter up to date after mention is marked as seen", async () => {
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
    await contains(".o-mail-DiscussSidebarChannel .o-discuss-badge");
    await click(".o-mail-DiscussSidebarChannel");
    await contains(".o-discuss-badge", { count: 0 });
});

test("Unpinning channel closes its chat window", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "Sales" });
    await start();
    await openFormView("discuss.channel");
    await click(".o_menu_systray i[aria-label='Messages']");
    await click(".o-mail-NotificationItem");
    await contains(".o-mail-ChatWindow-displayName:text('Sales')");
    await openDiscuss();
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Leave Channel')");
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
    await contains(`${env1.selector} .o-mail-DiscussSidebarChannel-itemName:text('Sales')`);
    await insertText(`${env1.selector} .o-mail-DiscussContent-threadName`, "test");
    await triggerHotkey("Enter");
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
    await openDiscuss("mail.box_inbox");
    await click(".o-mail-DiscussSidebarChannel-itemName:text('General')");
    await contains(".o-mail-Message");
    await rightClick(".o-mail-Message");
    await click(".o-dropdown-item:contains('Bookmark')");
    await click("button:has(:text('Bookmarks'))", { contains: [".badge"] });
    await click(".o-mail-Message-header a:text('#General')");
    await contains(".o-mail-DiscussSidebarChannel.o-active:text('General')");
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
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarChannel:contains(Mentions) .badge:text('2')");
    await contains(".o-mail-DiscussSidebarChannel:contains(Regular) .badge:text('1')");
    rpc("/discuss/settings/custom_notifications", { custom_notifications: false }); // default: @mention only
    await contains(".o-mail-DiscussSidebarChannel:contains(Mentions) .badge:text('1')");
    await contains(".o-mail-DiscussSidebarChannel:contains(Regular) .badge", { count: 0 });
    rpc("/discuss/settings/custom_notifications", { custom_notifications: "no_notif" });
    await contains(".o-mail-DiscussSidebarChannel:contains(Mentions) .badge", { count: 0 });
    await contains(".o-mail-DiscussSidebarChannel:contains(Regular) .badge", { count: 0 });
});

test("add and remove channel from favorites updates sidebar", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({
        name: "General",
        channel_type: "channel",
    });
    const channelContainerSelector =
        ".o-mail-DiscussSidebarCategory-channel + .o-mail-DiscussSidebarCategory-channels";
    const favoriteContainerSelector =
        ".o-mail-DiscussSidebarCategory-favorite + .o-mail-DiscussSidebarCategory-channels";
    const generalChannelSelector = ".o-mail-DiscussSidebarChannel:has(:text(General))";
    await start();
    await openDiscuss();
    await click(`${channelContainerSelector} ${generalChannelSelector} button .oi-ellipsis-h`);
    await click(".o-dropdown-item:contains('Add to Favorites')");
    await click(`${favoriteContainerSelector} ${generalChannelSelector} button .oi-ellipsis-h`);
    await click(".o-dropdown-item:contains('Remove from Favorites')");
    await contains(`${channelContainerSelector} ${generalChannelSelector}`);
});

test("sidebar category toggle is visually disabled when no visible channels", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    setDiscussSidebarCategoryFoldState("channels", true);
    await start();
    await openDiscuss();
    await click(
        ".o-mail-DiscussSidebarCategory-toggler:enabled:contains('Channels') i.oi-chevron-right"
    );
    await contains(
        ".o-mail-DiscussSidebarCategory-toggler:enabled:contains('Channels') i.oi-chevron-down"
    );
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:text('Hide Until New Message')");
    await contains(
        ".o-mail-DiscussSidebarCategory-toggler:disabled:contains('Channels') i.oi-chevron-right"
    );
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
    await contains(".o-mail-DiscussSidebarChannel:contains(Sales Team) .badge:text('1')");
    await contains(".o-mail-DiscussSidebarChannel:contains(Development Team) .badge:text('2')");
    rpc("/discuss/settings/mute", { minutes: -1, channel_id: channelId_1 });
    rpc("/discuss/settings/mute", { minutes: -1, channel_id: channelId_2 });
    await contains(".o-mail-DiscussSidebarChannel:contains(Sales Team) .badge", { count: 0 });
    await contains(".o-mail-DiscussSidebarChannel:contains(Development Team) .badge:text('1')");
});

test("Sidebar sub channels show correct notification counter based on settings", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users.settings"].create({
        user_id: serverState.userId,
        channel_notifications: "all",
    });
    const partnerId = pyEnv["res.partner"].create({ name: "Chuck" });
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const subChannelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        name: "Thread",
        parent_channel_id: channelId,
    });
    const mentionMessageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        model: "discuss.channel",
        res_id: subChannelId,
        body: "@Mitchell Admin",
        needaction: true,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: mentionMessageId,
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        model: "discuss.channel",
        res_id: subChannelId,
        body: "test",
    });
    await start();
    await openDiscuss();
    await contains(".o-mail-DiscussSidebarSubchannel:contains(Thread) .badge:text('2')");
    rpc("/discuss/settings/custom_notifications", { custom_notifications: false }); // default: @mention only
    await contains(".o-mail-DiscussSidebarSubchannel:contains(Thread) .badge:text('1')");
    rpc("/discuss/settings/custom_notifications", { custom_notifications: "no_notif" });
    await contains(".o-mail-DiscussSidebarSubchannel:contains(Thread) .badge", { count: 0 });
});
