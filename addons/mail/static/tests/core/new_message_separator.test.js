import { waitNotifications } from "@bus/../tests/bus_test_helpers";
import {
    click,
    contains as mailContains,
    defineMailModels,
    hover,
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
import { StorePlugin } from "@mail/core/common/store_plugin";
import { Thread } from "@mail/core/common/thread_model";
import { insertTextInComposer } from "@mail/../tests/mail_test_helpers_composer";
import { ChannelMember } from "@mail/discuss/core/common/channel_member_model";
import { describe, expect, test } from "@odoo/hoot";
import {
    click as hootClick,
    press,
    queryFirst,
    waitFor,
    waitForNone,
    waitUntil,
} from "@odoo/hoot-dom";
import { advanceTime, mockDate } from "@odoo/hoot-mock";
import {
    Command,
    contains,
    getService,
    makeKwArgs,
    onRpc,
    serverState,
    withUser,
} from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

import { rpc } from "@web/core/network/rpc";

describe.current.tags("desktop");
defineMailModels();

test("keep new message separator when message is deleted", async () => {
    const pyEnv = await startServer();
    const generalId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create([
        {
            body: "message 0",
            message_type: "comment",
            model: "discuss.channel",
            author_id: serverState.partnerId,
            res_id: generalId,
        },
        {
            body: "message 1",
            message_type: "comment",
            model: "discuss.channel",
            author_id: serverState.partnerId,
            res_id: generalId,
        },
    ]);
    await start();
    await openDiscuss(generalId);
    await waitFor(".o-mail-Message:count(2)");
    await waitFor(".o-mail-Composer-html:focus:count(1)");
    await contains(".o_navbar").click(); // click away
    await waitFor(".o-mail-Composer-html:not(:focus):count(1)");
    await hover(".o-mail-Message:has(:text('message 0'))");
    await click("[title='Expand']", {
        parent: [".o-mail-Message:has(:text('message 0'))"],
    });
    await contains(".o-dropdown-item:contains('Mark as Unread'):count(1)").click();
    await waitFor(".o-mail-Thread-newMessage ~ .o-mail-Message:has(:text('message 0')):count(1)");
    await hover(".o-mail-Message:has(:text('message 0'))");
    await click("[title='Expand']", {
        parent: [".o-mail-Message:has(:text('message 0'))"],
    });
    await contains(".o-dropdown-item:contains('Delete'):count(1)").click();
    await contains(".modal button:text('Delete'):count(1)").click();
    await waitForNone(".o-mail-Message:has(:text('message 0'))");
    await waitFor(".o-mail-Thread-newMessage ~ .o-mail-Message:has(:text('message 1')):count(1)");
});

test("new message separator is not shown if all messages are new", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    for (let i = 0; i < 5; i++) {
        pyEnv["mail.message"].create({
            author_id: bobPartnerId,
            body: `message ${i}`,
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(5)");
    await waitForNone(".o-mail-Thread-newMessage span:text('New')");
});

test("new message separator is shown after first mark as read, on receiving new message", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        channel_type: "chat",
    });
    pyEnv["mail.message"].create({
        author_id: bobPartnerId,
        body: `Message 0`,
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:has(:text('Message 0')):count(1)");
    await waitForNone(".o-mail-Thread-newMessage:has(:text('New'))");
    await withUser(bobUserId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "Message 1",
                message_type: "comment",
                subtype_xmlid: "mail.mt_comment",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-Thread-newMessage ~ .o-mail-Message:has(:text('Message 1')):count(1)");
    await waitFor(".o-mail-Thread-newMessage:has(:text('New')):count(1)");
});

test("keep new message separator until user goes back to the thread", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Foreigner partner" });
    const [channelId] = pyEnv["discuss.channel"].create([
        {
            name: "test",
            channel_member_ids: [
                Command.create({ partner_id: partnerId }),
                Command.create({ partner_id: serverState.partnerId }),
            ],
        },
        { name: "Other" },
    ]);
    const messageIds = pyEnv["mail.message"].create([
        {
            author_id: partnerId,
            body: "Message body 1",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: partnerId,
            body: "Message body 2",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    // simulate that there is at least one read message in the channel
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { new_message_separator: messageIds[0] + 1 });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Thread:count(1)");
    await waitFor(
        ".o-mail-Thread-newMessage ~ .o-mail-Message:has(:text('Message body 2')):count(1)"
    );
    await waitFor(".o-mail-Thread-newMessage:contains('New'):count(1)");
    await hootClick(document.body); // Force "focusin" back on the textarea
    await hootClick(".o-mail-Composer-html");
    await waitNotifications([
        "mail.record/insert",
        (n) => n["discuss.channel.member"][0].new_message_separator,
    ]);
    await contains(".o-mail-NotificationItem:has(:text('Other')):count(1)").click();
    await mailContains(".o-mail-DiscussContent-threadName", { value: "Other" });
    await contains(".o-mail-NotificationItem:has(:text('test')):count(1)").click();
    await mailContains(".o-mail-DiscussContent-threadName", { value: "test" });
    await waitFor(".o-mail-Message:has(:text('Message body 2')):count(1)");
    await waitForNone(".o-mail-Thread-newMessage:contains('New')");
});

test("show new message separator on receiving new message when out of odoo focus", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Foreigner partner" });
    const userId = pyEnv["res.users"].create({
        name: "Foreigner user",
        partner_id: partnerId,
    });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ message_unread_counter: 0, partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
        name: "General",
    });
    const messageId = pyEnv["mail.message"].create({
        body: "not empty",
        model: "discuss.channel",
        res_id: channelId,
    });
    // simulate that there is at least one read message in the channel
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { new_message_separator: messageId + 1 });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Thread:count(1)");
    await waitForNone(".o-mail-Thread-newMessage:contains('New')");
    // simulate receiving a message
    await withUser(userId, () =>
        rpc("/mail/message/post", {
            post_data: { body: "hu", message_type: "comment", subtype_xmlid: "mail.mt_comment" },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-Message:has(:text('hu')):count(1)");
    await waitFor(".o-mail-Thread-newMessage:contains('New'):count(1)");
    await waitFor(".o-mail-Thread-newMessage ~ .o-mail-Message:has(:text('hu')):count(1)");
});

test("keep new message separator until current user sends a message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "hello");
    await triggerHotkey("Enter");
    await waitFor(".o-mail-Message:has(:text('hello')):count(1)");
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Mark as Unread')");
    await waitFor(".o-mail-Thread-newMessage:contains('New'):count(1)");
    await insertTextInComposer(".o-mail-Composer", "hey!");
    await press("Enter");
    await waitFor(".o-mail-Message:count(2)");
    await waitForNone(".o-mail-Thread-newMessage:contains('New')");
});

test("keep new message separator when switching between chat window and discuss of same thread", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ channel_type: "channel", name: "General" });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem-name:text('General')");
    await insertTextInComposer(".o-mail-Composer", "Very important message!");
    await triggerHotkey("Enter");
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Mark as Unread')");
    await waitFor(".o-mail-Thread-newMessage:count(1)");
    // dropdown requires an extra delay before click (because handler is registered in useEffect)
    await waitFor("[title='Open Actions Menu']:count(1)");
    await click("[title='Open Actions Menu']");
    await click(".o-dropdown-item:text('Open in Discuss')");
    await mailContains(".o-mail-DiscussContent-threadName", { value: "General" });
    await waitFor(".o-mail-Thread-newMessage:count(1)");
    await openFormView("res.partner", serverState.partnerId);
    await waitFor(".o-mail-ChatWindow-header:has(:text('General')):count(1)");
    await waitFor(".o-mail-Thread-newMessage:count(1)");
});

test("show new message separator when message is received in chat window", async () => {
    mockDate("2023-01-03 12:00:00"); // so that it's after last interest (mock server is in 2019 by default!)
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const userId = pyEnv["res.users"].create({ name: "Foreigner user", partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({
                unpin_dt: "2021-01-01 12:00:00",
                last_interest_dt: "2021-01-01 10:00:00",
                partner_id: serverState.partnerId,
            }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    const messageId = pyEnv["mail.message"].create({
        body: "not empty",
        model: "discuss.channel",
        res_id: channelId,
    });
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { new_message_separator: messageId + 1 });
    setupChatHub({ opened: [channelId] });
    await start();
    // simulate receiving a message
    withUser(userId, () =>
        rpc("/mail/message/post", {
            post_data: { body: "hu", message_type: "comment" },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-ChatWindow:count(1)");
    await waitFor(".o-mail-Message:count(2)");
    await waitFor(".o-mail-Thread-newMessage:contains('New'):contains('New'):count(1)");
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('hu')):count(1)");
});

test("show new message separator when message is received while chat window is closed", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const userId = pyEnv["res.users"].create({
        name: "Foreigner user",
        partner_id: partnerId,
    });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    const messageId = pyEnv["mail.message"].create({
        body: "not empty",
        model: "discuss.channel",
        res_id: channelId,
    });
    // simulate that there is at least one read message in the channel
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { new_message_separator: messageId + 1 });
    setupChatHub({ opened: [channelId] });
    listenStoreFetch(["init_messaging", "/discuss/channel/messages"]);
    await start();
    await waitStoreFetch(["init_messaging", "/discuss/channel/messages"]);

    await contains(".o-mail-ChatWindow-header [title*='Close Chat Window']:count(1)").click();
    await waitForNone(".o-mail-ChatWindow");
    // send after init_messaging because bus subscription is done after init_messaging
    // simulate receiving a message
    await withUser(userId, () =>
        rpc("/mail/message/post", {
            post_data: { body: "hu", message_type: "comment" },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-ChatBubble:count(1)");
    await waitFor(".o-mail-ChatBubble-counter:text('1'):count(1)");
    await contains(".o-mail-ChatBubble:count(1)").click();
    await waitFor(".o-mail-Thread-newMessage:contains('New'):count(1)");
});

test("new member's separator should be at the bottom of existing messages after being invited", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    const demoPartnerId = pyEnv["res.partner"].create({ name: "Newbie" });
    await start();
    await getService(StorePlugin).store.fetchStoreData("/discuss/channel/add_members", {
        channel_id: channelId,
        partner_ids: [demoPartnerId],
    });
    const [insertedMember] = pyEnv["discuss.channel.member"].search_read([
        ["channel_id", "=", channelId],
        ["partner_id", "=", demoPartnerId],
    ]);
    const [lastMessageId = 0] = pyEnv["mail.message"].search(
        [
            ["model", "=", "discuss.channel"],
            ["res_id", "=", channelId],
        ],
        makeKwArgs({ limit: 1, order: "id DESC" })
    );
    expect(insertedMember.new_message_separator).toBe(lastMessageId + 1);
});

test("pending mark as read does not revert a later mark as unread", async () => {
    // Regression test for the discuss.meeting_view tour flake (runbot 941491).
    const firstMarkAsReadDef = Promise.withResolvers();
    let markAsReadCount = 0;
    onRpc("/discuss/channel/mark_as_read", async () => {
        markAsReadCount++;
        if (markAsReadCount === 1) {
            // Keep the request in flight, like under CI load, and skip its
            // server effects so that the mark as unread has the last word.
            await firstMarkAsReadDef.promise;
            return true;
        }
    });
    onRpc("/discuss/channel/set_new_message_separator", () =>
        expect.step("set_new_message_separator")
    );
    patch(Thread.prototype, {
        handleMarkAsRead() {
            expect.step("handle_mark_as_read");
            return super.handleMarkAsRead(...arguments);
        },
        markAsReadRpc() {
            expect.step("mark_as_read_rpc");
            return super.markAsReadRpc(...arguments);
        },
    });
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        channel_type: "group",
        name: "Meeting",
    });
    const messageId = pyEnv["mail.message"].create({
        author_id: bobPartnerId,
        body: "Hello everyone!",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { new_message_separator: messageId + 1 });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:has(:text('Hello everyone!')):count(1)");
    await expect.waitForSteps(["handle_mark_as_read", "mark_as_read_rpc"]);
    // Request a second mark as read, queued until the first one completes.
    queryFirst(".o-mail-Composer-html").blur();
    await contains(".o-mail-Composer-html:count(1)").click();
    await hover(".o-mail-Message:has(:text('Hello everyone!'))");
    await click("[title='Expand']", {
        parent: [".o-mail-Message:has(:text('Hello everyone!'))"],
    });
    await contains(".o-dropdown-item:contains('Mark as Unread'):count(1)").click();
    await waitFor(".o-mail-Thread-newMessage:count(1)");
    firstMarkAsReadDef.resolve();
    await expect.waitForSteps(["set_new_message_separator"]);
    await waitUntil(
        () =>
            pyEnv["discuss.channel.member"].search_read([["id", "=", memberId]])[0]
                .new_message_separator === messageId
    );
});

test("mark as unread waits for the mark as read in flight", async () => {
    // Regression test for the discuss.meeting_view tour flake (runbot 944432).
    // A mark as read sent before the click on "Mark as Unread" can reach the
    // server after it.
    const markAsReadDef = Promise.withResolvers();
    onRpc("/discuss/channel/mark_as_read", async () => {
        expect.step("mark_as_read");
        // Keep the request in flight, like under CI load.
        await markAsReadDef.promise;
    });
    onRpc("/discuss/channel/set_new_message_separator", () =>
        expect.step("set_new_message_separator")
    );
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        channel_type: "group",
        name: "Meeting",
    });
    const messageId = pyEnv["mail.message"].create({
        author_id: bobPartnerId,
        body: "Hello everyone!",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { new_message_separator: messageId + 1 });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:has(:text('Hello everyone!')):count(1)");
    await expect.waitForSteps(["mark_as_read"]);
    await hover(".o-mail-Message:has(:text('Hello everyone!'))");
    await click("[title='Expand']", {
        parent: [".o-mail-Message:has(:text('Hello everyone!'))"],
    });
    await contains(".o-dropdown-item:contains('Mark as Unread'):count(1)").click();
    await waitFor(".o-mail-Thread-newMessage:count(1)");
    expect.verifySteps([]);
    markAsReadDef.resolve();
    await expect.waitForSteps(["set_new_message_separator"]);
    await waitUntil(
        () =>
            pyEnv["discuss.channel.member"].search_read([["id", "=", memberId]])[0]
                .new_message_separator === messageId
    );
    await waitFor(".o-mail-Thread-newMessage:count(1)");
});

async function waitForChannelRead(channelId) {
    const channel = getService(StorePlugin).store["discuss.channel"].get(channelId);
    await waitUntil(
        () =>
            channel.self_member_id.message_unread_counter === 0 &&
            channel.self_member_id.new_message_separator > channel.newestPersistentMessage.id
    );
}

function postMessageAs(userId, channelId, body) {
    return withUser(userId, () =>
        rpc("/mail/message/post", {
            post_data: { body, message_type: "comment", subtype_xmlid: "mail.mt_comment" },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
}

test("keep new message separator when message is received while reading new messages", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        channel_type: "chat",
    });
    const [readMessageId] = pyEnv["mail.message"].create([
        {
            author_id: bobPartnerId,
            body: "Message 0",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: bobPartnerId,
            body: "Message 1",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { new_message_separator: readMessageId + 1 });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 1')):count(1)");
    await waitForChannelRead(channelId);
    await postMessageAs(bobUserId, channelId, "Message 2");
    await waitFor(".o-mail-Message:has(:text('Message 2')):count(1)");
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 1')):count(1)");
    await waitFor(".o-mail-Thread-newMessage:count(1)");
});

test("move new message separator to message received while away from the page", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        channel_type: "chat",
    });
    const [readMessageId] = pyEnv["mail.message"].create([
        {
            author_id: bobPartnerId,
            body: "Message 0",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: bobPartnerId,
            body: "Message 1",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { new_message_separator: readMessageId + 1 });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 1')):count(1)");
    await waitForChannelRead(channelId);
    patch(parent.document, { hasFocus: () => false });
    window.dispatchEvent(new Event("blur"));
    await postMessageAs(bobUserId, channelId, "Message 2");
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 2')):count(1)");
    await waitFor(".o-mail-Thread-newMessage:count(1)");
});

test("move new message separator to important notification received while away from the page", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        channel_type: "chat",
    });
    const [readMessageId] = pyEnv["mail.message"].create([
        {
            author_id: bobPartnerId,
            body: "Message 0",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: bobPartnerId,
            body: "Message 1",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { new_message_separator: readMessageId + 1 });
    const importantSubtypeId = pyEnv["mail.message.subtype"].create({
        name: "Important Notification",
        subtype_xmlid: "mail.mt_important_notification",
    });
    // Send the important notification subtype, which the mock server lacks.
    patch(pyEnv["res.users"], {
        _init_store_data(store) {
            super._init_store_data(...arguments);
            store.add_global_values({ mt_important_notification: importantSubtypeId });
        },
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 1')):count(1)");
    await waitForChannelRead(channelId);
    patch(parent.document, { hasFocus: () => false });
    window.dispatchEvent(new Event("blur"));
    await withUser(bobUserId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "Bob started a call",
                message_type: "notification",
                subtype_xmlid: "mail.mt_important_notification",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await postMessageAs(bobUserId, channelId, "Message 2");
    await waitFor(".o-mail-Message:has(:text('Message 2')):count(1)");
    await waitFor(
        ".o-mail-Thread-newMessage + .o-mail-NotificationMessage:has(:text('Bob started a call')):count(1)"
    );
    await waitFor(".o-mail-Thread-newMessage:count(1)");
});

test("move new message separator to message received after a while, once silent", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        channel_type: "chat",
    });
    const [readMessageId] = pyEnv["mail.message"].create([
        {
            author_id: bobPartnerId,
            body: "Message 0",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: bobPartnerId,
            body: "Message 1",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { new_message_separator: readMessageId + 1 });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 1')):count(1)");
    await waitForChannelRead(channelId);
    await advanceTime(ChannelMember.NEW_MESSAGE_SEPARATOR_STALE_DELAY / 2);
    await postMessageAs(bobUserId, channelId, "Message 2");
    await waitFor(".o-mail-Message:has(:text('Message 2')):count(1)");
    await waitForChannelRead(channelId);
    // separator shown for a while, but the conversation was not silent
    await advanceTime(ChannelMember.NEW_MESSAGE_SEPARATOR_STALE_DELAY / 2);
    await postMessageAs(bobUserId, channelId, "Message 3");
    await waitFor(".o-mail-Message:has(:text('Message 3')):count(1)");
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 1')):count(1)");
    await waitForChannelRead(channelId);
    await advanceTime(ChannelMember.NEW_MESSAGE_SEPARATOR_STALE_DELAY);
    await postMessageAs(bobUserId, channelId, "Message 4");
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 4')):count(1)");
    await waitFor(".o-mail-Thread-newMessage:count(1)");
});

test("move new message separator to message received after a while, when not focused", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        channel_type: "chat",
    });
    const [readMessageId] = pyEnv["mail.message"].create([
        {
            author_id: bobPartnerId,
            body: "Message 0",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: bobPartnerId,
            body: "Message 1",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { new_message_separator: readMessageId + 1 });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 1')):count(1)");
    await waitForChannelRead(channelId);
    await waitFor(".o-mail-Composer-html:focus:count(1)"); // autofocus on mount
    queryFirst(".o-mail-Composer-html").blur();
    await postMessageAs(bobUserId, channelId, "Message 2");
    await waitFor(".o-mail-Message:has(:text('Message 2')):count(1)");
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 1')):count(1)");
    await hootClick(".o-mail-Composer-html");
    await waitForChannelRead(channelId);
    await waitFor(".o-mail-Composer-html:focus:count(1)"); // focus from the click
    queryFirst(".o-mail-Composer-html").blur();
    await advanceTime(ChannelMember.NEW_MESSAGE_SEPARATOR_STALE_DELAY);
    await postMessageAs(bobUserId, channelId, "Message 3");
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 3')):count(1)");
    await waitFor(".o-mail-Thread-newMessage:count(1)");
});

test("keep new message separator shown above a reply for a while, when not focused", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        channel_type: "chat",
    });
    const [readMessageId] = pyEnv["mail.message"].create([
        {
            author_id: bobPartnerId,
            body: "Message 0",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: bobPartnerId,
            body: "Message 1",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { new_message_separator: readMessageId + 1 });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 1')):count(1)");
    await waitForChannelRead(channelId);
    await insertTextInComposer(".o-mail-Composer", "Message 2");
    await press("Enter");
    await waitFor(".o-mail-Message:has(:text('Message 2')):count(1)");
    await advanceTime(ChannelMember.NEW_MESSAGE_SEPARATOR_STALE_DELAY / 2);
    await postMessageAs(bobUserId, channelId, "Message 3");
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 3')):count(1)");
    await waitForChannelRead(channelId);
    // separator shown above Message 3 for half the delay, but set past Message 2 for the full delay
    await advanceTime(ChannelMember.NEW_MESSAGE_SEPARATOR_STALE_DELAY / 2);
    await waitFor(".o-mail-Composer-html:focus:count(1)");
    queryFirst(".o-mail-Composer-html").blur();
    await postMessageAs(bobUserId, channelId, "Message 4");
    await waitFor(".o-mail-Message:has(:text('Message 4')):count(1)");
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 3')):count(1)");
    await waitFor(".o-mail-Thread-newMessage:count(1)");
});

test("hide read new message separator after being away from the page for a while", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ name: "Bob", partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        channel_type: "chat",
    });
    const [readMessageId] = pyEnv["mail.message"].create([
        {
            author_id: bobPartnerId,
            body: "Message 0",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: bobPartnerId,
            body: "Message 1",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { new_message_separator: readMessageId + 1 });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 1')):count(1)");
    await waitForChannelRead(channelId);
    let hasFocus = false;
    patch(parent.document, { hasFocus: () => hasFocus });
    window.dispatchEvent(new Event("blur"));
    await advanceTime(ChannelMember.NEW_MESSAGE_SEPARATOR_STALE_DELAY / 2);
    hasFocus = true;
    window.dispatchEvent(new Event("focus"));
    await advanceTime(ChannelMember.NEW_MESSAGE_SEPARATOR_STALE_DELAY);
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 1')):count(1)");
    hasFocus = false;
    window.dispatchEvent(new Event("blur"));
    await advanceTime(ChannelMember.NEW_MESSAGE_SEPARATOR_STALE_DELAY);
    await waitForNone(".o-mail-Thread-newMessage");
    await postMessageAs(bobUserId, channelId, "Message 2");
    await waitFor(".o-mail-Thread-newMessage + .o-mail-Message:has(:text('Message 2')):count(1)");
});
