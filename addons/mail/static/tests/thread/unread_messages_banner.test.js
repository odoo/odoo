import {
    click,
    contains as mailContains,
    defineMailModels,
    focus,
    hover,
    openDiscuss,
    patchUiSize,
    scroll,
    SIZES,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, expect, test } from "@odoo/hoot";
import { queryRect, waitFor, waitForNone, waitUntil } from "@odoo/hoot-dom";
import { mockUserAgent, tick } from "@odoo/hoot-mock";
import {
    Command,
    contains,
    getService,
    onRpc,
    serverState,
    withUser,
} from "@web/../tests/web_test_helpers";
import { rpc } from "@web/core/network/rpc";

describe.current.tags("desktop");
defineMailModels();

test("show unread messages banner when there are unread messages", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    for (let i = 0; i < 30; ++i) {
        pyEnv["mail.message"].create({
            author_id: bobPartnerId,
            body: `message ${i}`,
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(30)");
    await waitFor("span:text('30 new messages Mark as Read'):count(1)");
});

test("mark thread as read from unread messages banner", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    for (let i = 0; i < 30; ++i) {
        pyEnv["mail.message"].create({
            author_id: bobPartnerId,
            body: `message ${i}`,
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(30)");
    await click("span:text('Mark as Read')", {
        parent: ["span:text('30 new messages Mark as Read')"],
    });
});

test("reset new message separator from unread messages banner", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    for (let i = 0; i < 30; ++i) {
        pyEnv["mail.message"].create({
            author_id: bobPartnerId,
            body: `message ${i}`,
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    pyEnv["discuss.channel.member"].search([
        ["partner_id", "=", serverState.partnerId],
        ["channel_id", "=", channelId],
    ]);
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(30)");
    await waitFor(".o-mail-Message:has(:text('message 0')):count(1)");
    const { top } = queryRect(".o-mail-Thread-content");
    await click("span:text('Mark as Read')", {
        parent: ["span:text('30 new messages Mark as Read')"],
    });
    await waitForNone("span:text('30 new messages Mark as Read')");
    expect(".o-mail-Thread-content").toHaveRect({ top });
});

test("remove banner when scrolling to bottom", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    for (let i = 0; i < 50; ++i) {
        pyEnv["mail.message"].create({
            author_id: bobPartnerId,
            body: `message ${i}`,
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    onRpc("/discuss/channel/mark_as_read", () => expect.step("mark_as_read"));
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(30)");
    await waitFor(".o-mail-Composer.o-focused:count(1)");
    await focus(".o-mail-Thread");
    await waitFor(".o-mail-Thread-banner:has(:text('50 new messages')):count(1)");
    await tick(); // wait for the scroll to first unread to complete
    await scroll(".o-mail-Thread", "bottom");
    await waitFor(".o-mail-Message:count(50)");
    // Banner is still present as there are more messages to load so we did not
    // reach the actual bottom.
    await waitFor(".o-mail-Thread-banner:has(:text('50 new messages')):count(1)");
    await scroll(".o-mail-Thread", "bottom");
    await waitForNone(".o-mail-Thread-banner:has(:text('50 new messages'))");
    await expect.waitForSteps(["mark_as_read"]);
});

test("remove banner when opening thread at the bottom", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const [channelId] = pyEnv["discuss.channel"].create([{ name: "general" }, { name: "sales" }]);
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const messageId = pyEnv["mail.message"].create({
        author_id: bobPartnerId,
        body: `Hello World`,
        model: "discuss.channel",
        res_id: channelId,
    });
    const [selfMemberId] = pyEnv["discuss.channel.member"].search([
        ["partner_id", "=", serverState.partnerId],
        ["channel_id", "=", channelId],
    ]);
    pyEnv["discuss.channel.member"].write([selfMemberId], { new_message_separator: messageId + 1 });
    await start();
    await openDiscuss(channelId);
    await hover(".o-mail-Message:has(:text('Hello World'))");
    await click("[title='Expand']", { parent: [".o-mail-Message:has(:text('Hello World'))"] });
    await contains(".o-dropdown-item:contains('Mark as Unread'):count(1)").click();
    await waitFor(".o-mail-Thread-banner:has(:text('1 new message')):count(1)");
    await contains(".o-mail-NotificationItem:has(:text('sales')):count(1)").click();
    await waitFor(".o-mail-DiscussContent-threadName[title='sales']:count(1)");
    await contains(".o-mail-NotificationItem:has(:text('general')):count(1)").click();
    await waitFor(".o-mail-DiscussContent-threadName[title='general']:count(1)");
    await waitForNone(".o-mail-Thread-banner:has(:text('1 new message'))");
});

test("keep banner after mark as unread when scrolling to bottom", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        name: "general",
    });
    for (let i = 0; i < 30; ++i) {
        pyEnv["mail.message"].create({
            author_id: bobPartnerId,
            body: `message ${i}`,
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    await start();
    await openDiscuss(channelId);
    await hover(".o-mail-Message:has(:text('message 29'))");
    await click("[title='Expand']", { parent: [".o-mail-Message:has(:text('message 29'))"] });
    await contains(".o-dropdown-item:text('Mark as Unread'):count(1)").click();
    await waitFor(".o-mail-Thread-banner:has(:text('1 new message')):count(1)");
    await focus(".o-mail-Thread");
    const channel = getService("mail.store")["discuss.channel"].get(channelId);
    await scroll(".o-mail-Thread", "bottom");
    await waitUntil(() => !channel.loadNewer);
    // The browser dispatches no scroll event when scrollTop does not change.
    await scroll(".o-mail-Thread", "top");
    await scroll(".o-mail-Thread", "bottom");
    await waitUntil(() => channel.scrollTop === "bottom");
    await withUser(bobUserId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "message 30",
                message_type: "comment",
                subtype_xmlid: "mail.mt_comment",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-Message:has(:text('message 30')):count(1)");
    await waitFor(".o-mail-Thread-banner:has(:text('2 new messages')):count(1)");
});

test("sidebar and banner counters display same value", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
    });
    for (let i = 0; i < 30; ++i) {
        pyEnv["mail.message"].create({
            author_id: bobPartnerId,
            body: `message ${i}`,
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    await start();
    await openDiscuss();
    await mailContains(".o-discuss-badge:text('30')", {
        parent: [".o-mail-MessagingMenuItem:has(:text('Bob'))"],
    });
    await contains(".o-mail-NotificationItem:has(:text('Bob')):count(1)").click();
    await waitFor(".o-mail-Thread-banner:has(:text('30 new messages')):count(1)");
    await waitFor(".o-discuss-badge:text('30'):count(1)");
    await withUser(bobUserId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "Hello!",
                message_type: "comment",
                subtype_xmlid: "mail.mt_comment",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-Thread-banner:has(:text('31 new messages')):count(1)");
    await mailContains(".o-discuss-badge:text('31')", {
        parent: [".o-mail-MessagingMenuItem:has(:text('Bob'))"],
    });
});

test("mobile: mark as read when opening chat", async () => {
    mockUserAgent("android");
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "bob" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
    });
    pyEnv["mail.message"].create({
        body: "Hello!",
        model: "discuss.channel",
        author_id: bobPartnerId,
        res_id: channelId,
    });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss();
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Chats')) .badge:text(1):count(1)");
    await contains("button:has(.badge:contains('1')):has(:text('Chats')):count(1)").click();
    await waitFor(".o-mail-NotificationItem:has(.badge:contains(1)):has(:text('bob')):count(1)");
    await contains(".o-mail-NotificationItem:has(:text('bob')):count(1)").click();
    await waitFor(".o-mail-Message:count(1)");
    await waitFor(".o-mail-Thread[data-focused]:count(1)");
    await waitFor(".o-mail-Composer:not(.o-focused):count(1)");
    await contains(".o-mail-ChatWindow-header [title*='Close Chat Window']:count(1)").click();
    await waitForNone(".o-mail-NotificationItem:has(.badge:contains(1)):has(:text('bob'))");
});

test("show banner for new message after thread was read from another device", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
    });
    let lastMessageId;
    for (let i = 0; i < 20; ++i) {
        lastMessageId = pyEnv["mail.message"].create({
            author_id: serverState.partnerId,
            body: `message ${i}`.repeat(100),
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    await start();
    await openDiscuss();
    await contains(".o-mail-MessagingMenu-tab[data-id='channel']:count(1)").click();
    await contains(".o-mail-NotificationItem:has(:text('General')):count(1)").click();
    await waitFor(".o-mail-Thread-banner:has(:text('20 new messages')):count(1)");
    await contains(".o-mail-Thread-banner span:text('Mark as Read'):count(1)").click();
    await waitForNone(".o-mail-Thread-banner");
    // Simulate mark as read from another device.
    await rpc("/discuss/channel/mark_as_read", {
        channel_id: channelId,
        last_message_id: lastMessageId,
    });
    await withUser(bobUserId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "Hello!",
                message_type: "comment",
                subtype_xmlid: "mail.mt_comment",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-Thread-banner:has(:text('1 new message')):count(1)");
});

test.tags("focus required");
test("keep banner for messages received while scrolled up", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
    });
    let lastMessageId;
    for (let i = 0; i < 20; ++i) {
        lastMessageId = pyEnv["mail.message"].create({
            author_id: bobPartnerId,
            body: `message ${i}`.repeat(100),
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    const [selfMemberId] = pyEnv["discuss.channel.member"].search([
        ["partner_id", "=", serverState.partnerId],
        ["channel_id", "=", channelId],
    ]);
    pyEnv["discuss.channel.member"].write([selfMemberId], {
        new_message_separator: lastMessageId + 1,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(20)");
    await waitFor(".o-mail-Composer.o-focused:count(1)");
    await mailContains(".o-mail-Thread", { scroll: "bottom" });
    await scroll(".o-mail-Thread", 0);
    const store = getService("mail.store");
    const channel = store["discuss.channel"].get(channelId);
    await waitUntil(() => channel.scrollTop === 0);
    await withUser(bobUserId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "Hello!",
                message_type: "comment",
                subtype_xmlid: "mail.mt_comment",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-Thread-banner:has(:text('1 new message')):count(1)");
    await withUser(bobUserId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "Hello again!",
                message_type: "comment",
                subtype_xmlid: "mail.mt_comment",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-Thread-banner:has(:text('2 new messages')):count(1)");
});

test.tags("focus required");
test("banner does not cover the author of a long new message", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
    });
    for (let i = 0; i < 20; ++i) {
        pyEnv["mail.message"].create({
            author_id: serverState.partnerId,
            body: `message ${i}`,
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    onRpc("/discuss/channel/mark_as_read", () => expect.step("mark_as_read"));
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(20)");
    await waitFor(".o-mail-Composer.o-focused:count(1)");
    await contains(".o-mail-Thread-banner span:text('Mark as Read'):count(1)").click();
    await expect.waitForSteps(["mark_as_read"]);
    await waitForNone(".o-mail-Thread-banner");
    await scroll(".o-mail-Thread", "bottom");
    const channel = getService("mail.store")["discuss.channel"].get(channelId);
    await waitUntil(() => channel.scrollTop === "bottom");
    document.activeElement.blur();
    await waitFor(".o-mail-Thread:not([data-focused])");
    await withUser(bobUserId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "Long message ".repeat(1000),
                message_type: "comment",
                subtype_xmlid: "mail.mt_comment",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-Thread-banner:has(:text('1 new message')):count(1)");
    await waitUntil(() => typeof channel.scrollTop === "number");
    expect(queryRect(".o-mail-Message-author:text('Bob')").top).toBeGreaterThan(
        queryRect(".o-mail-Thread-banner").bottom - 1
    );
});
