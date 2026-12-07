import {
    click,
    contains,
    defineMailModels,
    hover,
    insertText,
    listenStoreFetch,
    onRpcAfter,
    openDiscuss,
    start,
    startServer,
    waitStoreFetch,
} from "@mail/../tests/mail_test_helpers";
import { describe, expect, test } from "@odoo/hoot";
import { mockDate, animationFrame } from "@odoo/hoot-mock";
import { Command, serverState, withUser } from "@web/../tests/web_test_helpers";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { rpc } from "@web/core/network/rpc";
import { user } from "@web/core/user";

describe.current.tags("desktop");
defineMailModels();

test("navigate to sub channel", async () => {
    mockDate("2025-01-01 12:00:00", +1);
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    // Should access sub-thread after its creation.
    await contains(".o-mail-DiscussContent-threadName", { value: "General" });
    await click("button[title='Threads']");
    await click("button[aria-label='Create Thread']");
    await contains(".o-mail-DiscussContent-threadName", { value: "New Thread" });
    // Should access sub-thread when clicking on the menu.
    await click(".o-mail-DiscussSidebarChannel", { name: "General" });
    await contains(".o-mail-DiscussContent-threadName", { value: "General" });
    await click("button[title='Threads']");
    await click(".o-mail-SubChannelPreview .o-mail-SubChannelPreview-name:text('New Thread')");
    await contains(".o-mail-DiscussContent-threadName", { value: "New Thread" });
    // Should access sub-thread when clicking on the notification.
    await click(".o-mail-DiscussSidebarChannel", { name: "General" });
    await contains(".o-mail-DiscussContent-threadName", { value: "New Thread" });
    const messages = pyEnv["mail.message"].search_read([["message_type", "=", "notification"]]);
    const time = deserializeDateTime(messages.at(-1).date).toLocaleString(
        luxon.DateTime.TIME_SIMPLE,
        { locale: user.lang }
    );
    await contains(
        `.o-mail-NotificationMessage:text('${serverState.partnerName} started a thread: New Thread.${time}')`
    );
    await click(".o-mail-NotificationMessage a:text('New Thread')");
    await contains(".o-mail-DiscussContent-threadName", { value: "New Thread" });
});

test("can manually unpin a sub-thread", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    // Open thread so this is pinned
    await contains(".o-mail-DiscussContent-threadName", { value: "General" });
    await click("button[title='Threads']");
    await click("button[aria-label='Create Thread']");
    await contains(".o-mail-DiscussContent-threadName", { value: "New Thread" });
    await click("[title='Thread Actions']");
    await click(".o-dropdown-item:text('Hide Until New Message')");
    await contains(".o-mail-DiscussSidebarChannel-itemName:text('New Thread')", { count: 0 });
});

test("create sub thread from existing message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        model: "discuss.channel",
        res_id: channelId,
        body: "<p>Selling a training session and selling the products after the training session is more efficient.</p>",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message-actions [title='Expand']");
    await click(".o-dropdown-item:contains('Create Thread')");
    await contains(".o-mail-DiscussContent-threadName", {
        value: "Selling a training session and",
    });
    await contains(
        ".o-mail-Message:has(:text('Selling a training session and selling the products after the training session is more efficient.'))"
    );
    await click(".o-mail-DiscussSidebarChannel", { name: "General" });
    await click(".o-mail-Message-actions [title='Expand']");
    await contains(".o-dropdown-item:contains('Create Thread')", { count: 0 });
    await contains(".o-mail-SubChannelPreview:contains('Selling a training session and')");
    await click(".o-mail-SubChannelPreview:contains('Selling a training session and')");
    await contains(".o-mail-DiscussContent-threadName", {
        value: "Selling a training session and",
    });
    await contains(".o-mail-SubChannelPreview:contains('Selling a training session and')", {
        count: 0,
    });
});

test("should allow creating a thread from an existing thread", async () => {
    mockDate("2025-01-01 12:00:00", +1);
    const pyEnv = await startServer();
    const parent_channel_id = pyEnv["discuss.channel"].create({ name: "General" });
    const sub_channel_id = pyEnv["discuss.channel"].create({
        name: "sub channel",
        parent_channel_id: parent_channel_id,
    });
    pyEnv["mail.message"].create({
        model: "discuss.channel",
        res_id: sub_channel_id,
        body: "<p>hello alex</p>",
    });
    await start();
    await openDiscuss(sub_channel_id);
    await click(".o-mail-Message-actions [title='Expand']");
    await click(".o-dropdown-item:contains('Create Thread')");
    await contains(".o-mail-DiscussContent-threadName", { value: "hello alex" });
    await click(".o-mail-DiscussSidebarChannel", { name: "General" });
    await contains(
        ".o-mail-NotificationMessage:text('" +
            serverState.partnerName +
            " started a thread: hello alex.1:00 PM')"
    );
});

test("view sub thread of a message when not a member of the sub thread", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        model: "discuss.channel",
        res_id: channelId,
        body: "<p>Hello world</p>",
    });
    pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: partnerId })],
        from_message_id: messageId,
        name: "Bob's thread",
        parent_channel_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message-actions [title='Expand']");
    await click(".o-dropdown-item:contains('View Thread')");
    await contains(".o-mail-DiscussContent-threadName", { value: "Bob's thread" });
});

test("preview of sub thread of a message when not a member of the sub thread", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        model: "discuss.channel",
        res_id: channelId,
        body: "<p>Hello world</p>",
    });
    const subChannelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: partnerId })],
        from_message_id: messageId,
        name: "Bob's thread",
        parent_channel_id: channelId,
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "<p>Hello Bob</p>",
        model: "discuss.channel",
        res_id: subChannelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-SubChannelPreview:has(span:text('Bob\\'s thread'))");
    await contains(".o-mail-SubChannelPreview-lastMessage:text('Bob: Hello Bob')");
    await click(".o-mail-SubChannelPreview");
    await contains(".o-mail-DiscussContent-threadName", { value: "Bob's thread" });
    await contains(".o-mail-DiscussContent-header span:text('General')");
});

test("preview of sub thread whose message has no author", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        author_id: false,
        body: "<p>Hello world</p>",
        email_from: "bob@example.com",
        model: "discuss.channel",
        res_id: channelId,
    });
    pyEnv["discuss.channel"].create({
        from_message_id: messageId,
        name: "Bob's thread",
        parent_channel_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await click("button[title='Threads']");
    await contains(".o-mail-SubChannelPreview:has(span:text('Bob\\'s thread'))");
    await contains(
        ".o-mail-SubChannelPreview-lastMessage img[data-src='/mail/static/src/img/smiley/avatar.jpg']"
    );
    await contains(
        ".o-mail-SubChannelPreview-lastMessage span:text('bob@example.com:') + span:text('Hello world')"
    );
});

test("preview of sub thread whose email message has no author", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        author_id: false,
        body: "<p>Hello world</p>",
        email_from: "bob@example.com",
        message_type: "email",
        model: "discuss.channel",
        res_id: channelId,
    });
    pyEnv["discuss.channel"].create({
        from_message_id: messageId,
        name: "Bob's thread",
        parent_channel_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await click("button[title='Threads']");
    await contains(".o-mail-SubChannelPreview:has(span:text('Bob\\'s thread'))");
    await contains(
        ".o-mail-SubChannelPreview-lastMessage img[data-src*='mail/static/src/img/email_icon.png']"
    );
});

test("view sub thread of a group message when not a member of the sub thread", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const groupId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "group",
    });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "<p>Hello world</p>",
        model: "discuss.channel",
        res_id: groupId,
    });
    pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: partnerId })],
        from_message_id: messageId,
        name: "Bob's thread",
        parent_channel_id: groupId,
    });
    await start();
    await openDiscuss(groupId);
    await contains(".o-mail-SubChannelPreview:has(span:text('Bob\\'s thread'))");
    await click(".o-mail-Message-actions [title='Expand']");
    await click(".o-dropdown-item:text('View Thread')");
    await contains(".o-mail-DiscussContent-threadName", { value: "Bob's thread" });
});

test("view sub thread created by another user from an open channel", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const userId = pyEnv["res.users"].create({ name: "Bob", partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        name: "General",
    });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "<p>Hello world</p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message-body:text('Hello world')");
    await withUser(userId, () =>
        rpc("/discuss/channel/sub_channel/create", {
            from_message_id: messageId,
            parent_channel_id: channelId,
        })
    );
    await contains(".o-mail-SubChannelPreview:has(span:text('Hello world'))");
    await click(
        ".o-mail-Message:has(.o-mail-Message-body:text('Hello world')) .o-mail-Message-actions [title='Expand']"
    );
    await click(".o-dropdown-item:contains('View Thread')");
    await contains(".o-mail-DiscussContent-threadName", { value: "Hello world" });
});

test("threads panel lists sub thread created by another user", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const userId = pyEnv["res.users"].create({ name: "Bob", partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        name: "General",
    });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "<p>Hello world</p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    pyEnv["discuss.channel"].create({
        last_interest_dt: "2019-01-01 10:00:00",
        name: "Old thread",
        parent_channel_id: channelId,
    });
    onRpcAfter("/discuss/channel/sub_channel/fetch", () => expect.step("sub_channel/fetch"));
    await start();
    await openDiscuss(channelId);
    await contains(".o-discuss-ChannelMemberList"); // wait for auto-open of this panel
    await click("button[title='Threads']");
    await contains(".o-mail-SubChannelList .o-mail-SubChannelPreview-name:text('Old thread')");
    await expect.waitForSteps(["sub_channel/fetch"]);
    await withUser(userId, () =>
        rpc("/discuss/channel/sub_channel/create", {
            from_message_id: messageId,
            parent_channel_id: channelId,
        })
    );
    await contains(".o-mail-SubChannelList .o-mail-SubChannelPreview", { count: 2 });
    await contains(
        ".o-mail-SubChannelList .o-mail-SubChannelPreview:eq(0):has(span:text('Hello world'))"
    );
});

test("threads panel lists sub thread of a message not loaded yet", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const userId = pyEnv["res.users"].create({ name: "Bob", partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        name: "General",
    });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "<p>Hello world</p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "<p>Newer message</p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    const messagesDef = Promise.withResolvers();
    listenStoreFetch("/discuss/channel/messages", {
        async onRpc() {
            await messagesDef.promise;
        },
    });
    onRpcAfter("/discuss/channel/sub_channel/fetch", () => expect.step("sub_channel/fetch"));
    await start();
    await openDiscuss(channelId);
    await contains(".o-discuss-ChannelMemberList"); // wait for auto-open of this panel
    await click("button[title='Threads']");
    await expect.waitForSteps(["sub_channel/fetch"]);
    await withUser(userId, () =>
        rpc("/discuss/channel/sub_channel/create", {
            from_message_id: messageId,
            parent_channel_id: channelId,
        })
    );
    await contains(".o-mail-SubChannelList .o-mail-SubChannelPreview");
    expect(".o-mail-Message").toHaveCount(0);
    await contains(
        ".o-mail-SubChannelList .o-mail-SubChannelPreview-lastMessage:text('Bob: Hello world')"
    );
    messagesDef.resolve();
    await waitStoreFetch("/discuss/channel/messages");
    await contains(".o-mail-Message", { count: 2 });
});

test("create sub thread from existing message (slow network)", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        model: "discuss.channel",
        res_id: channelId,
        body: "<p>Selling a training session and selling the products after the training session is more efficient.</p>",
    });
    const { promise, resolve } = Promise.withResolvers();
    onRpcAfter("/discuss/channel/sub_channel/create", async () => await promise);
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message-actions [title='Expand']");
    await click(".o-dropdown-item:contains('Create Thread')");
    await animationFrame();
    resolve();
    await contains(".o-mail-DiscussContent-threadName", {
        value: "Selling a training session and",
    });
    await contains(
        ".o-mail-Message:has(:text('Selling a training session and selling the products after the training session is more efficient.'))"
    );
});

test("create sub thread from sub-thread list", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await contains(".o-discuss-ChannelMemberList"); // wait for auto-open of this panel
    await click("button[title='Threads']");
    await contains(".o-mail-SubChannelList:text('This conversation has no threads yet.')");
    await click("button[aria-label='Create Thread']");
    await contains(".o-mail-DiscussContent-threadName", { value: "New Thread" });
    await click(".o-mail-DiscussSidebarChannel", { name: "General" });
    await contains(".o-mail-DiscussContent-threadName", { value: "General" });
    await click(".o-mail-DiscussContent-header button[title='Threads']");
    await insertText(
        ".o-mail-ActionPanel:has(.o-mail-SubChannelList) .o-mail-SearchInput input",
        "MyEpicThread"
    );
    await contains(".o-mail-SubChannelList:text('No threads found.')");
    await click("button[aria-label='Create Thread']");
    await contains(".o-mail-DiscussContent-threadName", { value: "MyEpicThread" });
});

test("'Thread' menu available in threads", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
    });
    const subChannelID = pyEnv["discuss.channel"].create({
        name: "ThreadOne",
        parent_channel_id: channelId,
    });
    await start();
    await openDiscuss(subChannelID);
    await click(".o-mail-DiscussSidebarChannel-subChannel:text('ThreadOne')");
    await contains(".o-mail-DiscussContent-threadName", { value: "ThreadOne" });
    await click("button[title='Threads']");
    await insertText(".o-mail-ActionPanel input[placeholder='Search by name']", "ThreadTwo");
    await click(".o-mail-ActionPanel button:text('Create')");
    await click(".o-mail-DiscussSidebarChannel-subChannel:text('ThreadTwo')");
});

test("sub thread is available for channel and group, not for chat", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
    });
    pyEnv["discuss.channel"].create({
        name: "Group",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "group",
    });
    pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-discuss-ChannelMemberList"); // wait for auto-open of this panel
    await click("button[title='Threads']");
    await insertText(
        ".o-mail-ActionPanel input[placeholder='Search by name']",
        "Sub thread for channel"
    );
    await click(".o-mail-ActionPanel button:text('Create')");
    await click(".o-mail-DiscussSidebarChannel-subChannel:text('Sub thread for channel')");
    await click(".o-mail-DiscussSidebarChannel-itemName:text('Group')");
    await contains(".o-mail-DiscussContent-threadName", { value: "Group" });
    await click("button[title='Threads']");
    await insertText(
        ".o-mail-ActionPanel input[placeholder='Search by name']",
        "Sub thread for group"
    );
    await click(".o-mail-ActionPanel button:text('Create')");
    await click(".o-mail-DiscussSidebarChannel-subChannel:text('Sub thread for group')");
    await click(".o-mail-DiscussSidebarChannel-itemName:text('Demo')");
    await contains("button[title='Threads']", { count: 0 });
});

test("mention suggestions in thread match channel restrictions", async () => {
    const pyEnv = await startServer();
    const groupId = pyEnv["res.groups"].create({ name: "testGroup" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        group_public_id: groupId,
    });
    pyEnv["discuss.channel"].create({
        name: "Thread",
        parent_channel_id: channelId,
    });
    pyEnv["res.users"].write(serverState.userId, { group_ids: [Command.link(groupId)] });
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { email: "p1@odoo.com", name: "p1" },
        { email: "p2@odoo.com", name: "p2" },
    ]);
    pyEnv["res.users"].create([
        { partner_id: partnerId_1, group_ids: [Command.link(groupId)] },
        { partner_id: partnerId_2 },
    ]);
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-DiscussSidebar-item.o-active:contains('General')");
    await insertText(".o-mail-Composer-input", "@");
    await contains(".o-mail-Composer-suggestion", { count: 2 });
    await contains(".o-mail-Composer-suggestion:has(:text('Mitchell Admin'))");
    await contains(".o-mail-Composer-suggestion:has(:text('p1'))");
    await click(".o-mail-DiscussSidebarChannel-subChannel:text('Thread')");
    await contains(".o-mail-DiscussSidebar-item.o-active:text('Thread')");
    await insertText(".o-mail-Composer-input", "@");
    await contains(".o-mail-Composer-suggestion", { count: 2 });
    await contains(".o-mail-Composer-suggestion:has(:text('Mitchell Admin'))");
    await contains(".o-mail-Composer-suggestion:has(:text('p1'))");
});

test("sub-thread is visually muted when mute is active", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-DiscussContent-threadName", { value: "General" });
    await click("button[title='Threads']");
    await click("button[aria-label='Create Thread']");
    await contains(".opacity-50.o-mail-DiscussSidebar-item:contains('New Thread')", { count: 0 });
    await click(".o-mail-DiscussSidebar-item:contains('New Thread')");
    await click("button[title='Notification Settings']");
    await hover("button:has(:text('Mute Conversation'))");
    await click(".o-dropdown-item:contains('Until I turn it back on')");
    await contains(".opacity-50.o-mail-DiscussSidebar-item:contains('New Thread')");
});

test("muted channel hides sub-thread unless channel is selected or thread has unread messages", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const partnerId2 = pyEnv["res.partner"].create({ email: "p1@odoo.com", name: "p1" });
    const userId2 = pyEnv["res.users"].create({ name: "User 2", partner_id: partnerId2 });
    const partnerId = serverState.partnerId;
    const subChannelId = pyEnv["discuss.channel"].create({
        name: "New Thread",
        parent_channel_id: channelId,
        channel_member_ids: [
            Command.create({ partner_id: partnerId }),
            Command.create({ partner_id: partnerId2 }),
        ],
    });
    pyEnv["discuss.channel"].create({ name: "Other" });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-DiscussSidebar-item:contains('General')");
    await click("button[title='Notification Settings']");
    await hover("button:has(:text('Mute Conversation'))");
    await click(".o-dropdown-item:contains('Until I turn it back on')");
    await click(".o-mail-DiscussSidebar-item:contains('Other')");
    await contains(".o-mail-DiscussSidebar-item:contains('New Thread')", { count: 0 });
    await click(".o-mail-DiscussSidebar-item:contains('General')");
    await contains(".o-mail-DiscussSidebar-item:contains('New Thread')");
    await click(".o-mail-DiscussSidebar-item:contains('Other')");
    await contains(".o-mail-DiscussSidebar-item:contains('New Thread')", { count: 0 });
    withUser(userId2, () =>
        rpc("/mail/message/post", {
            post_data: { body: "Some message", message_type: "comment" },
            thread_id: subChannelId,
            thread_model: "discuss.channel",
        })
    );
    await contains(".o-mail-DiscussSidebar-item:contains('New Thread')");
});

test("show notification when clicking on deleted thread", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "Test Channel" });
    const activeThreadId = pyEnv["discuss.channel"].create({
        name: "Message 1",
        parent_channel_id: channelId,
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: `<div class="o_mail_notification"> started a thread:<a href="#" class="o_channel_redirect" data-oe-id="${activeThreadId}" data-oe-model="discuss.channel">Message 1</a></div>`,
        message_type: "notification",
        model: "discuss.channel",
        res_id: channelId,
    });
    pyEnv["discuss.channel"].unlink(activeThreadId);
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-NotificationMessage a:text('Message 1')");
    await contains(
        ".o_notification:has(.o_notification_bar.bg-danger):text('This thread is no longer available.')"
    );
});

test("Can delete channel thread as author of thread", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const subChannelID = pyEnv["discuss.channel"].create({
        name: "test thread",
        parent_channel_id: channelId,
    });
    await start();
    await openDiscuss(subChannelID);
    await contains(".o-mail-DiscussContent-threadName[title='test thread']");
    await click(".o-mail-DiscussSidebar-item:contains('test thread') [title='Thread Actions']");
    await click(".o-dropdown-item:contains('Delete Thread')");
    await click(".modal button:contains('Delete Thread')");
    await contains(".o-mail-DiscussContent-threadName[title='General']");
    await contains(
        `.o-mail-NotificationMessage :text(Mitchell Admin deleted the thread "test thread")`
    );
});

test("can mention all group chat members inside its sub-thread", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Lilibeth" });
    const groupChannelId = pyEnv["discuss.channel"].create({
        name: "Our channel",
        channel_type: "group",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    const groupSubChannelId = pyEnv["discuss.channel"].create({
        name: "New Thread",
        parent_channel_id: groupChannelId,
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
    });
    await start();
    await openDiscuss(groupSubChannelId);
    await insertText(".o-mail-Composer-input", "@");
    await contains(".o-mail-Composer-suggestion", { count: 2 });
});

test("should temporarily repin unpinned thread while it is being viewed", async () => {
    mockDate("2023-06-07T06:07:00");
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "Main Channel",
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
    });
    const [subChannelId] = pyEnv["discuss.channel"].create([
        {
            name: "Sub Channel 1",
            parent_channel_id: channelId,
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    unpin_dt: "2023-06-06 06:07:00",
                    last_interest_dt: "2023-06-05 06:07:00",
                }),
            ],
        },
        {
            name: "Sub Channel 2",
            parent_channel_id: channelId,
        },
    ]);
    await start();
    await openDiscuss(subChannelId);
    await contains(".o-mail-DiscussSidebarChannel-subChannel:eq(0):text('Sub Channel 2')");
    await contains(".o-mail-DiscussSidebarChannel-subChannel:eq(1):text('Sub Channel 1').o-active");
    await click(".o-mail-DiscussSidebarChannel-subChannel:text('Sub Channel 2')");
    await contains(".o-mail-DiscussSidebarChannel-subChannel");
    // Sub channel 1 is expired and disappears when its not active thread
    await contains(".o-mail-DiscussSidebarChannel-subChannel:text('Sub Channel 2').o-active");
    await click("button[title='Threads']");
    await contains(".o-mail-SubChannelPreview-name:eq(0):text('Sub Channel 2')");
    await contains(".o-mail-SubChannelPreview-name:eq(1):text('Sub Channel 1')");
    await click(".o-mail-SubChannelPreview-name:text('Sub Channel 1')");
    await contains(".o-mail-DiscussSidebarChannel-subChannel:eq(0):text('Sub Channel 2')");
    await contains(".o-mail-DiscussSidebarChannel-subChannel:eq(1):text('Sub Channel 1').o-active");
    // Sub channel 1 is persistently pinned when posting a message
    await insertText(".o-mail-Composer-input", "Batman");
    await click(".o-mail-Composer button[title='Send']:enabled");
    await click(".o-mail-DiscussSidebarChannel-subChannel:text('Sub Channel 2')");
    await contains(".o-mail-DiscussSidebarChannel-subChannel:eq(0):text('Sub Channel 1')");
    await contains(".o-mail-DiscussSidebarChannel-subChannel:eq(1):text('Sub Channel 2').o-active");
});
