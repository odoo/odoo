import { RATING } from "@im_livechat/core/common/feedback_panel";
import {
    click,
    contains,
    insertText,
    onRpcBefore,
    openDiscuss,
    openFormView,
    openMessagingMenu,
    patchUiSize,
    setupChatHub,
    start,
    startServer,
    MENU_ACTIVE_IDS,
    actionPanel,
} from "@mail/../tests/mail_test_helpers";
import { withGuest } from "@mail/../tests/mock_server/mail_mock_server";
import { expect, test, waitFor, waitForNone } from "@odoo/hoot";
import { waitUntil } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { Command, getService, serverState } from "@web/../tests/web_test_helpers";
import { rpc } from "@web/core/network/rpc";
import { defineLivechatModels } from "./livechat_test_helpers";
import { serializeDate, today } from "@web/core/l10n/dates";

defineLivechatModels();

test.tags("mobile");
test("can fold livechat chat windows in mobile", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Visitor" });
    pyEnv["res.users"].create([{ partner_id: partnerId }]);
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({
                unpin_dt: false,
                partner_id: serverState.partnerId,
                livechat_member_type: "agent",
            }),
            Command.create({ partner_id: partnerId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.LIVECHAT);
    await click(".o-mail-NotificationItem", { text: "Visitor" });
    await click(".o-mail-ChatWindow-header [title*='Fold']", {
        parent: [".o-mail-ChatWindow", { text: "Visitor" }],
    });
    await waitFor(".o-mail-ChatBubble:count(1)");
});

test.tags("desktop");
test("closing a chat window with no message from admin side unpins it", async () => {
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "Partner 1" },
        { name: "Partner 2" },
    ]);
    pyEnv["res.users"].create([{ partner_id: partnerId_1 }, { partner_id: partnerId_2 }]);
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({
                unpin_dt: false,
                partner_id: serverState.partnerId,
                livechat_member_type: "agent",
            }),
            Command.create({ partner_id: partnerId_1, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
    });
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({
                unpin_dt: false,
                partner_id: serverState.partnerId,
                livechat_member_type: "agent",
            }),
            Command.create({ partner_id: partnerId_2, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
        livechat_end_dt: serializeDate(today()),
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.LIVECHAT);
    await click(".o-mail-NotificationItem:has(:text('Partner 2'))");
    await click(".o-mail-ChatWindow-header [title*='Close Chat Window']", {
        parent: [".o-mail-ChatWindow", { text: "Partner 2" }],
    });
    await openDiscuss(MENU_ACTIVE_IDS.LIVECHAT);
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Partner 1')):count(1)");
    await waitForNone(".o-mail-MessagingMenuItem:has(:text('Partner 2'))");
});

test.tags("desktop", "focus required");
test("Focus should not be stolen when a new livechat open", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor 12" });
    const channelIds = pyEnv["discuss.channel"].create([
        { name: "general" },
        {
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    livechat_member_type: "agent",
                }),
                Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
            ],
            channel_type: "livechat",
        },
    ]);
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem", { text: "general" });
    await contains(".o-mail-ChatWindow", { text: "general" });
    await waitFor(
        ".o-mail-Composer:has([o-we-hint-text='Message #general…']) .o-mail-Composer-html:focus:count(1)"
    );
    withGuest(guestId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "hu",
                message_type: "comment",
                subtype_xmlid: "mail.mt_comment",
            },
            thread_id: channelIds[1],
            thread_model: "discuss.channel",
        })
    );
    await contains(".o-mail-ChatWindow", { text: "Visitor 12" });
    await animationFrame();
    await waitFor(
        ".o-mail-Composer:has([o-we-hint-text='Message #general…']) .o-mail-Composer-html:focus:count(1)"
    );
});

test("do not ask confirmation if other operators are present", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor #12" });
    const otherOperatorId = pyEnv["res.partner"].create({ name: "John" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
            Command.create({ partner_id: otherOperatorId, livechat_member_type: "agent" }),
        ],
        channel_type: "livechat",
    });
    setupChatHub({ opened: [channelId] });
    await start();
    await waitFor(".o-mail-ChatWindow:count(1)");
    await click("[title*='Close Chat Window']");
    await waitForNone(".o-mail-ChatWindow");
});

test.tags("desktop");
test("Show livechats with new message in chat hub even when in discuss app)", async () => {
    // Chat hub show conversations with new message only when outside of discuss app by default.
    // Live chats are special in that agents are expected to see their ongoing conversations at all
    // time. Closing chat window ends the conversation. Hence the livechat always are shown on chat hub.
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor 11" });
    const [livechatId, channelId] = pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    livechat_member_type: "agent",
                }),
                Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
            ],
            channel_type: "livechat",
        },
        {
            channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
            channel_type: "channel",
            name: "general",
        },
    ]);
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "<p>Test</p>",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:contains('Test'):count(1)");
    // simulate livechat visitor sending a message
    await withGuest(guestId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "Hello, I need help!",
                message_type: "comment",
                subtype_xmlid: "mail.mt_comment",
            },
            thread_id: livechatId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Live Chats')) .badge:text(1):count(1)");
    await openFormView("res.partner", serverState.partnerId);
    await waitFor(".o-mail-ChatWindow-header:contains('Visitor 11'):count(1)");
});

test("livechat: non-member can close immediately", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor ABC" });
    const PartnerId = pyEnv["res.partner"].create({ name: "Agent" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: PartnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
    });
    await start();
    setupChatHub({ opened: [channelId] });
    await waitFor(".o-mail-ChatWindow:count(1)");
    await click("[title*='Close Chat Window']");
    await waitForNone(".o-mail-ChatWindow");
});

test("Can close all livechat chat windows at once", async () => {
    const pyEnv = await startServer();
    const guestId_1 = pyEnv["mail.guest"].create({ name: "Visitor #1" });
    const guestId_2 = pyEnv["mail.guest"].create({ name: "Visitor #2" });
    const channelIds = pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    livechat_member_type: "agent",
                }),
                Command.create({ guest_id: guestId_1, livechat_member_type: "visitor" }),
            ],
            channel_type: "livechat",
        },
        {
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    livechat_member_type: "agent",
                }),
                Command.create({ guest_id: guestId_2, livechat_member_type: "visitor" }),
            ],
            channel_type: "livechat",
        },
    ]);
    patchUiSize({ width: 1920 });
    setupChatHub({ opened: channelIds });
    await start();
    await waitFor(".o-mail-ChatWindow:count(2)");
    await click("button[title='Chat Options']");
    await click(".o-dropdown-item:text('Close all conversations')");
    await click("button:text('Yes, leave conversation')", {
        parent: [".o-mail-ChatWindow:contains('Visitor #1')"],
    });
    await click("button:text('Yes, leave conversation')", {
        parent: [".o-mail-ChatWindow:contains('Visitor #2')"],
    });
    await waitForNone(".o-mail-ChatWindow");
});

test.tags("desktop", "focus required");
test("Opening ended livechat and seeing last messages automatically marks it as read", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
        livechat_end_dt: serializeDate(today()),
    });
    for (let i = 0; i < 2; i++) {
        pyEnv["mail.message"].create({
            author_guest_id: guestId,
            body: "test message".repeat(10),
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    const { promise, resolve } = Promise.withResolvers();
    onRpcBefore("/discuss/channel/mark_as_read", async () => await promise);
    setupChatHub({ folded: [channelId] });
    await start();
    await click(".o-mail-ChatBubble[name='Visitor']");
    await waitFor(".o-mail-ChatWindow .o-mail-Message:count(2)");
    await waitFor("span:text('This live chat conversation has ended.'):count(1)");
    await waitFor(".o-mail-ChatWindow .o-mail-Thread[data-focused]:count(1)");
    await waitFor(".o-mail-Thread-banner:has(:text('2 new messages')):count(1)");
    resolve();
    await waitForNone(".o-mail-Thread-banner");
});

test.tags("desktop");
test("Change livechat status from the actions menu of the chat window", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: pyEnv["res.groups"]
            .search_read([["id", "=", serverState.groupLivechatId]])
            .map(({ id }) => id),
    });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({
                guest_id: pyEnv["mail.guest"].create({ name: "Visitor 11" }),
                livechat_member_type: "visitor",
            }),
        ],
        channel_type: "livechat",
        livechat_status: "need_help",
    });
    setupChatHub({ opened: [channelId] });
    await start();
    const needHelpLabel = ".o-mail-ChatWindow .o-livechat-LivechatStatusLabel.o-help";
    await waitFor(`${needHelpLabel}:count(1)`);
    await click("[title='Open Actions Menu']");
    await click(".o-dropdown--menu button[name='livechat-status']");
    await waitFor(
        ".o-dropdown--menu .o-livechat-LivechatStatusSelection .active:text('Looking for help'):count(1)"
    );
    await click(".o-livechat-LivechatStatusSelection button:text('In progress')");
    await waitForNone(needHelpLabel);
    await waitForNone(".o-dropdown--menu");
    await click("[title='Open Actions Menu']");
    await waitFor(
        ".o-dropdown--menu button[name='livechat-status'] .o-mail-ActionList-actionLabel:text('In progress'):count(1)"
    );
    await waitForNone(actionPanel("Information"));
});

test.tags("desktop");
test("internal user as visitor has access only to visitor thread actions", async () => {
    const pyEnv = await startServer();
    const agentId = pyEnv["res.partner"].create({ name: "Agent" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "livechat",
        channel_member_ids: [
            Command.create({ partner_id: agentId, livechat_member_type: "agent" }),
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "visitor" }),
        ],
    });
    pyEnv["mail.message"].create({
        model: "discuss.channel",
        res_id: channelId,
        author_id: agentId,
        body: "How can I help you?",
    });
    setupChatHub({ opened: [channelId] });
    await start();
    await waitFor(".o-mail-ChatWindow:count(1)");
    await waitFor(".o-mail-ChatWindow-header .o-mail-ActionList-button:count(3)");
    await waitFor(".o-mail-ChatWindow-header button[title='Translate']:count(1)");
    await waitFor(".o-mail-ChatWindow-header button[title='Fold']:count(1)");
    await waitFor(".o-mail-ChatWindow-header button[title*='Close Chat Window']:count(1)");
    await click(".o-mail-ChatWindow-moreActions");
    await waitFor(".o-dropdown-item:count(2)");
    await waitFor(".o-dropdown-item:text('Mute Conversation'):count(1)");
    await waitFor(".o-dropdown-item:text('Close Conversation'):count(1)");
});

test("internal user as visitor can submit feedback and close a reopened chat without feedback", async () => {
    const pyEnv = await startServer();
    const agentId = pyEnv["res.partner"].create({ name: "Agent" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "livechat",
        channel_member_ids: [
            Command.create({ partner_id: agentId, livechat_member_type: "agent" }),
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "visitor" }),
        ],
    });
    pyEnv["mail.message"].create({
        model: "discuss.channel",
        res_id: channelId,
        author_id: agentId,
        body: "How can I help you?",
    });
    onRpcBefore((route, args) => {
        if (route === "/im_livechat/visitor_leave_session") {
            expect.step(route);
        }
        if (route === "/im_livechat/feedback") {
            expect(args.rate).toBe(RATING.OK);
            expect(args.reason).toBe("Good job!");
            expect.step(route);
        }
    });
    setupChatHub({ opened: [channelId] });
    await start();
    await waitFor(".o-mail-ChatWindow:count(1)");
    await waitFor(".o-mail-Message-content:text('How can I help you?'):count(1)");
    await click("[title*='Close Chat Window']");
    await click(".o-livechat-CloseConfirmation-leave");
    await waitFor("p:text('Did we correctly answer your question?'):count(1)");
    await expect.waitForSteps(["/im_livechat/visitor_leave_session"]);
    await click(`img[alt="${RATING.OK}"]`);
    await insertText("textarea[placeholder='Explain your note']", "Good job!");
    await click("button:contains(Send):enabled");
    await waitFor("p:text('Thank you for your feedback'):count(1)");
    await expect.waitForSteps(["/im_livechat/feedback"]);
    const channel = getService("mail.store")["discuss.channel"].get(channelId);
    await waitUntil(() => channel.livechat_rating === String(RATING.OK));
    await click(".o-livechat-FeedbackPanel-close");
    await waitForNone(".o-mail-ChatWindow");
    await openMessagingMenu(MENU_ACTIVE_IDS.LIVECHAT);
    await click(".o-mail-NotificationItem:has(:text('Agent'))");
    await waitFor(".o-mail-ChatWindow:count(1)");
    await click("[title*='Close Chat Window']");
    await waitForNone(".o-mail-ChatWindow");
    expect.verifySteps([]);
});
