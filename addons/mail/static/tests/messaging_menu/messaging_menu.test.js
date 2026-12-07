import {
    click,
    contains as mailContains,
    defineMailModels,
    insertText,
    listenStoreFetch,
    MENU_ACTIVE_IDS,
    onRpcBefore,
    openDiscuss,
    openMessagingMenu,
    patchBrowserNotification,
    patchUiSize,
    scroll,
    SIZES,
    start,
    startServer,
    triggerEvents,
    triggerHotkey,
    waitStoreFetch,
} from "@mail/../tests/mail_test_helpers";
import { Store } from "@mail/../tests/mock_server/store";
import { makeRecordFieldLocalId } from "@mail/model/misc";
import { Store as StoreModel } from "@mail/model/store";
import { toRawValue } from "@mail/utils/common/local_storage";

import {
    describe,
    expect,
    mockPermission,
    queryOne,
    rightClick,
    test,
    waitFor,
    waitForNone,
} from "@odoo/hoot";
import { press } from "@odoo/hoot-dom";
import { animationFrame, mockUserAgent } from "@odoo/hoot-mock";
import {
    Command,
    contains,
    getService,
    mockService,
    serverState,
    withUser,
} from "@web/../tests/web_test_helpers";

import { deserializeDateTime } from "@web/core/l10n/dates";
import { rpc } from "@web/core/network/rpc";
import { getOrigin } from "@web/core/utils/urls";

describe.current.tags("desktop");
defineMailModels();

test("should have messaging menu button in systray", async () => {
    await start();
    await waitFor(".o_menu_systray i[aria-label='Messages']:count(1)");
    await waitForNone(".o-mail-MessagingMenu");
    await waitFor(".o_menu_systray i[aria-label='Messages'][data-icon='forum'].oi:count(1)");
});

test("ALT+SHIFT+D toggles the messaging menu", async () => {
    await start();
    await triggerHotkey("alt+shift+d");
    await waitFor(".o-mail-MessagingMenuInDropdown:count(1)");
    await triggerHotkey("alt+shift+d");
    await waitForNone(".o-mail-MessagingMenuInDropdown");
});

test("light user can start a chat from the messaging menu", async () => {
    serverState.isRegularUser = false;
    await start();
    await openMessagingMenu();
    await waitFor(".o-mail-MessagingMenu-tab.active:text('Chats')");
    await waitFor("button:has([data-icon='add']):text('Chat')");
});

test("messaging menu should have topbar buttons", async () => {
    await start();
    await openMessagingMenu();
    await waitFor(".o-mail-MessagingMenu:count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:count(3)");
    await waitFor(".o-mail-MessagingMenu-tab.active:text('Chats'):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:not(.active):text('Meetings'):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:not(.active):text('Channels'):count(1)");
    await waitFor("button:has([data-icon='add']):text('Chat'):count(1)");
});

test("counter is taking into account failure notification", async () => {
    mockPermission("notifications", "denied");
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ display_name: "general" });
    const messageId = pyEnv["mail.message"].create({
        model: "discuss.channel",
        res_id: channelId,
        record_name: "general",
    });
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], {
        seen_message_id: messageId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "exception",
        notification_type: "email",
    });
    await start();
    await waitFor(".o-mail-MessagingMenuInDropdown-counter:text('2'):count(1)");
});

test("rendering with chat push notification default permissions", async () => {
    mockPermission("notifications", "default");
    const pyEnv = await startServer();
    const [odoobot] = pyEnv["res.partner"].read(serverState.odoobotId);
    await start();
    await waitFor(".o-mail-MessagingMenuInDropdown-counter:count(1)");
    await waitFor(".o-mail-MessagingMenuInDropdown-counter:text('1'):count(1)");
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(".o-mail-NotificationItem:count(1)");
    await waitFor(
        `.o-mail-NotificationItem img[data-src='${getOrigin()}/web/image/res.partner/${
            serverState.odoobotId
        }/avatar_128?unique=${deserializeDateTime(odoobot.write_date).ts}']:count(1)`
    );
    await waitFor(".o-mail-NotificationItem-name:text('Turn on notifications'):count(1)");
});

test("can quickly dismiss 'Turn on notification' suggestion", async () => {
    mockPermission("notifications", "prompt");
    const IS_NOTIFICATION_PERMISSION_LS = makeRecordFieldLocalId(
        StoreModel.localId(),
        "isNotificationPermissionDismissed"
    );
    await start();
    await waitFor(".o-mail-MessagingMenuInDropdown-counter:text('1'):count(1)");
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(".o-mail-NotificationItem:has(:text('Turn on notifications')):count(1)");
    expect(localStorage.getItem(IS_NOTIFICATION_PERMISSION_LS)).toBe(null);
    expect(getService("mail.store").isNotificationPermissionDismissed).toBe(false);
    await contains(
        ".o-mail-NotificationItem:contains(Turn on notifications) [title='Dismiss']:count(1)"
    ).click();
    await waitForNone(".o-mail-NotificationItem:has(:text('Turn on notifications'))");
    await waitForNone(".o-mail-MessagingMenuInDropdown-counter");
    expect(localStorage.getItem(IS_NOTIFICATION_PERMISSION_LS)).toBe(toRawValue(true));
    expect(getService("mail.store").isNotificationPermissionDismissed).toBe(true);
});

test("rendering with chat push notification permissions denied", async () => {
    mockPermission("notifications", "denied");
    await start();
    await openMessagingMenu();
    await waitForNone(".o-mail-MessagingMenuInDropdown-counter");
    await waitFor(".o-mail-MessagingMenu-tab:count(3)");
    await waitForNone(".o-mail-MessagingMenu-tab :text('Notifications')");
});

test("rendering with chat push notification permissions accepted", async () => {
    mockPermission("notifications", "granted");
    await start();
    await openMessagingMenu();
    await waitFor(".o-mail-MessagingMenu:count(1)");
    await waitForNone(".o-mail-MessagingMenuInDropdown-counter");
    await waitFor(".o-mail-MessagingMenu-tab:count(3)");
    await waitForNone(".o-mail-MessagingMenu-tab :text('Notifications')");
});

test("respond to notification prompt (denied)", async () => {
    patchBrowserNotification("denied");
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await contains(".o-mail-NotificationItem:count(1)").click();
    await waitFor(
        ".o_notification:has(.o_notification_bar.bg-warning):text('Notifications blocked. Odoo will not send notifications on this device.'):count(1)"
    );
    await waitForNone(".o-mail-MessagingMenuInDropdown-counter");
    await openMessagingMenu();
    await waitFor(".o-mail-MessagingMenu-tab:count(3)");
    await waitForNone(".o-mail-MessagingMenu-tab :text('Notifications')");
});

test("respond to notification prompt (granted)", async () => {
    patchBrowserNotification("granted");
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await contains(".o-mail-NotificationItem:count(1)").click();
    await waitFor(
        ".o_notification:has(.o_notification_bar.bg-success):text('Notifications allowed. Odoo will send notifications on this device!'):count(1)"
    );
});

test("no suggestion to enable chat push notifications in mobile app", async () => {
    mockPermission("notifications", "default");
    // simulate Android Odoo App
    mockUserAgent("Chrome/0.0.0 Android (OdooMobile; Linux; Android 13; Odoo TestSuite)");
    await start();
    await openMessagingMenu();
    await waitForNone(".o-mail-MessagingMenuInDropdown-counter");
    await waitFor(".o-mail-MessagingMenu-tab:count(3)");
    await waitForNone(".o-mail-MessagingMenu-tab :text('Notifications')");
});

test("Is closed after clicking on new chat", async () => {
    await start();
    await openMessagingMenu();
    await contains("button:has([data-icon='add']):text('Chat'):count(1)").click();
    await waitForNone(".o-mail-MessagingMenu");
});

test("grouped notifications by document", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    const [messageId_1, messageId_2] = pyEnv["mail.message"].create([
        {
            message_type: "email",
            model: "res.partner",
            res_id: partnerId,
        },
        {
            message_type: "email",
            model: "res.partner",
            res_id: partnerId,
        },
    ]);
    pyEnv["mail.notification"].create([
        {
            mail_message_id: messageId_1,
            notification_status: "exception",
            notification_type: "email",
        },
        {
            mail_message_id: messageId_2,
            notification_status: "bounce",
            notification_type: "email",
        },
    ]);
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitForNone(".o-mail-Chatter");
    await click(".o-mail-NotificationItem:has(:text('Email Failure: Contact'))", {
        contains: [".badge:text('2')"],
    });
    await waitFor(".o-mail-Chatter:count(1)");
});

test("failure notification only shown when no filter is selected", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    const messageId = pyEnv["mail.message"].create({
        message_type: "email",
        model: "res.partner",
        res_id: partnerId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "exception",
        notification_type: "email",
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(".o-mail-NotificationItem:has(:text('Email Failure: Contact')):count(1)");
    await contains(".o-mail-MessagingMenu-filter:text('Unread'):count(1)").click();
    await waitForNone(".o-mail-NotificationItem:has(:text('Email Failure: Contact'))");
    await contains(".o-mail-MessagingMenu-filter:text('All'):count(1)").click();
    await waitFor(".o-mail-NotificationItem:has(:text('Email Failure: Contact')):count(1)");
});

test("'Turn on notifications' suggestion only shown when no filter is selected", async () => {
    mockPermission("notifications", "prompt");
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(".o-mail-NotificationItem:has(:text('Turn on notifications')):count(1)");
    await contains(".o-mail-MessagingMenu-filter:text('Unread'):count(1)").click();
    await waitForNone(".o-mail-NotificationItem:has(:text('Turn on notifications'))");
    await contains(".o-mail-MessagingMenu-filter:text('All'):count(1)").click();
    await waitFor(".o-mail-NotificationItem:has(:text('Turn on notifications')):count(1)");
});

test("grouped notifications by document model", async () => {
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([{}, {}]);
    const [messageId_1, messageId_2] = pyEnv["mail.message"].create([
        {
            message_type: "email",
            model: "res.partner",
            res_id: partnerId_1,
        },
        {
            message_type: "email",
            model: "res.partner",
            res_id: partnerId_2,
        },
    ]);
    pyEnv["mail.notification"].create([
        {
            mail_message_id: messageId_1,
            notification_status: "exception",
            notification_type: "email",
        },
        {
            mail_message_id: messageId_2,
            notification_status: "bounce",
            notification_type: "email",
        },
    ]);
    mockService("action", {
        doAction(action) {
            expect.step("do_action");
            expect(action.name).toBe("Mail Failures");
            expect(action.type).toBe("ir.actions.act_window");
            expect(action.view_mode).toBe("kanban,list,form");
            expect(JSON.stringify(action.views)).toBe(
                JSON.stringify([
                    [false, "kanban"],
                    [false, "list"],
                    [false, "form"],
                ])
            );
            expect(action.target).toBe("current");
            expect(action.res_model).toBe("res.partner");
            expect(JSON.stringify(action.domain)).toBe(
                JSON.stringify([["message_has_error", "=", true]])
            );
        },
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await click(".o-mail-NotificationItem:has(:text('Email Failure: Contact'))", {
        contains: [".badge:text('2')"],
    });
    await expect.waitForSteps(["do_action"]);
});

test("multiple grouped notifications by document model, sorted by the most recent message of each group", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    const companyId = pyEnv["res.company"].create({});
    const [messageId_1, messageId_2] = pyEnv["mail.message"].create([
        {
            message_type: "email",
            model: "res.partner",
            res_id: partnerId,
        },
        {
            message_type: "email",
            model: "res.company",
            res_id: companyId,
        },
    ]);
    pyEnv["mail.notification"].create([
        {
            mail_message_id: messageId_1,
            notification_status: "exception",
            notification_type: "email",
        },
        {
            mail_message_id: messageId_1,
            notification_status: "exception",
            notification_type: "email",
        },
        {
            mail_message_id: messageId_2,
            notification_status: "bounce",
            notification_type: "email",
        },
        {
            mail_message_id: messageId_2,
            notification_status: "bounce",
            notification_type: "email",
        },
    ]);
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(".o-mail-NotificationItem:count(2)");
    await waitFor(".o-mail-NotificationItem-name:eq(0):text('Email Failure: Company'):count(1)");
    await waitFor(".o-mail-NotificationItem-name:eq(1):text('Email Failure: Contact'):count(1)");
});

test("non-failure notifications are ignored", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    const messageId = pyEnv["mail.message"].create({
        message_type: "email",
        model: "res.partner",
        res_id: partnerId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "ready",
        notification_type: "email",
    });
    await start();
    await openMessagingMenu();
    await waitFor(".o-mail-MessagingMenu-tab:count(3)");
    await waitForNone(".o-mail-MessagingMenu-tab :text('Notifications')");
});

test("mark unread channel as read", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ message_unread_counter: 1, partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        name: "My Channel",
    });
    const [messagId_1] = pyEnv["mail.message"].create([
        { author_id: partnerId, body: "not empty", model: "discuss.channel", res_id: channelId },
        { author_id: partnerId, body: "not empty", model: "discuss.channel", res_id: channelId },
    ]);
    const [currentMemberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([currentMemberId], { seen_message_id: messagId_1 });
    onRpcBefore("/discuss/channel/mark_as_read", (args) => expect.step("mark_as_read"));
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await triggerEvents(".o-mail-NotificationItem.o-interest", ["mouseenter"]);
    await click(".o-mail-MessagingMenu-actions button");
    await click(".o-dropdown-item:text('Mark Read')");
    await waitFor(".o-mail-NotificationItem:not(.o-interest):count(1)");
    await expect.waitForSteps(["mark_as_read"]);
    await triggerEvents(".o-mail-NotificationItem", ["mouseenter"]);
    await waitForNone(".o-mail-NotificationItem [title='Mark As Read']");
    await waitForNone(".o-mail-ChatWindow");
});

test("mark failure as read", async () => {
    const pyEnv = await startServer();
    const messageId = pyEnv["mail.message"].create({ message_type: "email" });
    pyEnv["discuss.channel"].create({
        name: "General",
        message_ids: [messageId],
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, seen_message_id: messageId }),
        ],
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "exception",
        notification_type: "email",
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await triggerEvents(".o-mail-NotificationItem", ["mouseenter"], {
        contains: [
            [".o-mail-NotificationItem-name:text('Email Failure: Discussion Channel')"],
            [
                ".o-mail-NotificationItem-text:text('An error occurred when sending an email on “General”')",
            ],
        ],
    });
    await click("[title='Mark As Read']", {
        parent: [".o-mail-NotificationItem:has(:text('Email Failure: Discussion Channel'))"],
    });
    await waitForNone(".o-mail-NotificationItem:text('Email Failure: Discussion Channel')");
    await waitForNone(
        ".o-mail-NotificationItem:text('An error occurred when sending an email on “General”')"
    );
});

test("different discuss.channel are not grouped", async () => {
    const pyEnv = await startServer();
    const [channelId_1, channelId_2] = pyEnv["discuss.channel"].create([
        { name: "Channel_1" },
        { name: "Channel_2" },
    ]);
    const [messageId_1, messageId_2] = pyEnv["mail.message"].create([
        {
            message_type: "email",
            model: "discuss.channel",
            res_id: channelId_1,
        },
        {
            message_type: "email",
            model: "discuss.channel",
            res_id: channelId_2,
        },
    ]);
    pyEnv["mail.notification"].create([
        {
            mail_message_id: messageId_1,
            notification_status: "exception",
            notification_type: "email",
        },
        {
            mail_message_id: messageId_1,
            notification_status: "exception",
            notification_type: "email",
        },
        {
            mail_message_id: messageId_2,
            notification_status: "bounce",
            notification_type: "email",
        },
        {
            mail_message_id: messageId_2,
            notification_status: "bounce",
            notification_type: "email",
        },
    ]);
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(
        ".o-mail-NotificationItem:has(:text(Email Failure: Discussion Channel)):count(2)"
    );
    await click(".o-mail-NotificationItem-name:eq(0):text('Email Failure: Discussion Channel')");
    await waitFor(".o-mail-ChatWindow:count(1)");
});

test("mobile: active icon is highlighted", async () => {
    patchUiSize({ size: SIZES.SM });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(".o-mail-MessagingMenu-tab.active:text('Chats'):count(1)");
});

test("open chat window from preview", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "test" });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-NotificationItem:count(1)").click();
    await waitFor(".o-mail-ChatWindow:count(1)");
});

test("context menu anchor does not cover messaging menu items", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "test" });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenuItem:count(1)");
    await rightClick(".o-mail-MessagingMenuItem");
    await waitFor(".o-mail-MessagingMenu .o-mail-MessagingMenuItem-contextMenuAnchor:count(1)");
    const contextMenuAnchorRect = queryOne(
        ".o-mail-MessagingMenuItem-contextMenuAnchor"
    ).getBoundingClientRect();
    // A sized anchor can overflow the item and intercept clicks intended for the item.
    expect(contextMenuAnchorRect.width).toBe(0);
    expect(contextMenuAnchorRect.height).toBe(0);
});

test("Counter is updated when receiving new message", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Albert" });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await openDiscuss();
    withUser(userId, () =>
        rpc("/mail/message/post", {
            thread_id: channelId,
            thread_model: "discuss.channel",
            post_data: {
                body: "Hello world",
                message_type: "comment",
            },
            context: {
                partnerId,
            },
        })
    );
    await waitFor(".o-mail-MessagingMenuInDropdown-counter:text('1'):count(1)");
});

test("basic rendering", async () => {
    mockPermission("notifications", "denied");
    await start();
    await waitFor(".o_menu_systray .dropdown-toggle:has(i[aria-label='Messages']):count(1)");
    expect('.o_menu_systray .dropdown-toggle:has(i[aria-label="Messages"]):first').not.toHaveClass(
        "show"
    );
    await waitFor(".o_menu_systray i[aria-label='Messages']:count(1)");
    await waitFor('.o_menu_systray i[aria-label="Messages"][data-icon="forum"].oi:count(1)');
    await waitForNone(".o-mail-MessagingMenu");
    await contains(
        ".o_menu_systray .dropdown-toggle:has(i[aria-label='Messages']):count(1)"
    ).click();
    await waitFor('.o_menu_systray .dropdown:has(i[aria-label="Messages"]).show:count(1)');
    await waitFor(".o-mail-MessagingMenu:count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:count(3)");
    await waitFor(".o-mail-MessagingMenu-tab.active:text(Chats):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:not(.active):text(Channels):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:not(.active):text(Meetings):count(1)");
    await contains(
        ".o_menu_systray .dropdown-toggle:has(i[aria-label='Messages']):count(1)"
    ).click();
    await waitForNone(".o-dropdown--menu");
    expect('.o_menu_systray .dropdown-toggle:has(i[aria-label="Messages"]):first').not.toHaveClass(
        "show"
    );
});

test("switch tab", async () => {
    await start();
    await openMessagingMenu();
    await waitFor(".o-mail-MessagingMenu-tab.active:text('Chats'):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:not(.active):text('Channels'):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:not(.active):text('Meetings'):count(1)");
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenu-tab:not(.active):text('Chats'):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab.active:text('Channels'):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:not(.active):text('Meetings'):count(1)");
    await openMessagingMenu(MENU_ACTIVE_IDS.MEETING);
    await waitFor(".o-mail-MessagingMenu-tab:not(.active):text('Chats'):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:not(.active):text('Channels'):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab.active:text('Meetings'):count(1)");
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(".o-mail-MessagingMenu-tab.active:text('Chats'):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:not(.active):text('Channels'):count(1)");
    await waitFor(".o-mail-MessagingMenu-tab:not(.active):text('Meetings'):count(1)");
});

test("channel preview: basic rendering", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "<p>test<br/>hi</p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem:count(1)");
    await waitFor(".o-mail-NotificationItem img:count(1)");
    await waitFor(".o-mail-NotificationItem-name:text('General'):count(1)");
    await waitFor(".o-mail-NotificationItem-text:text('Demo: test hi'):count(1)");
});

test("chat preview should not display correspondent name in body", async () => {
    // DM chat with demo, the conversation is named "Demo" and body is simply message content
    // not prefix like "Demo:"
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo", email: "demo@odoo.com" });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await contains(
        ".o_menu_systray .dropdown-toggle:has(i[aria-label='Messages']):count(1)"
    ).click();
    await withUser(userId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "<p>test</p>",
                message_type: "comment",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-NotificationItem:count(1)");
    await waitFor(".o-mail-NotificationItem img:count(1)");
    await waitFor(".o-mail-NotificationItem-name:text('Demo'):count(1)");
    await waitFor(".o-mail-NotificationItem-text:text('test'):count(1)");
    expect(".o-mail-NotificationItem-text:only").toHaveText("test"); // exactly
});

test("filtered previews", async () => {
    const pyEnv = await startServer();
    const [channelId_1, channelId_2] = pyEnv["discuss.channel"].create([
        { channel_type: "chat" },
        { name: "channel1" },
    ]);
    pyEnv["mail.message"].create([
        {
            model: "discuss.channel", // to link message to channel
            res_id: channelId_1, // id of related channel
        },
        {
            model: "discuss.channel", // to link message to channel
            res_id: channelId_2, // id of related channel
        },
    ]);
    await start();
    await openMessagingMenu();
    await waitFor(
        ".o-mail-MessagingMenu-tab.active:has(:text('Chats')) .o-mail-MessagingMenu-tabCounter:text(1):count(1)"
    );
    await waitFor(
        ".o-mail-MessagingMenu-tab:has(:text('Channels')) .o-mail-MessagingMenu-tabCounter:text(1):count(1)"
    );
    await waitFor(".o-mail-NotificationItem-name:text('Mitchell Admin'):count(1)");
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem-name:text('channel1'):count(1)");
});

test("no code injection in message body preview from sanitized message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({});
    pyEnv["mail.message"].create({
        body: "<p>&lt;em&gt;&shoulnotberaised&lt;/em&gt;&lt;script&gt;throw new Error('CodeInjectionError');&lt;/script&gt;</p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(
        ".o-mail-NotificationItem-text:text('You: <em>&shoulnotberaised</em><script>throw new Error('CodeInjectionError');</script>'):count(1)"
    );
    await waitForNone(".o-mail-NotificationItem-text script");
});

test("<br/> tags in message body preview are transformed in spaces", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({});
    pyEnv["mail.message"].create({
        body: "<p>a<br/>b<br>c<br   />d<br     ></p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem-text:text('You: a b c d'):count(1)");
});

test("Messaging menu notification body of chat should show author name once", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo User" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "<p>Hey!</p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openMessagingMenu();
    await waitFor(".o-mail-NotificationItem-name:text('Demo User'):count(1)");
    await mailContains(".o-mail-NotificationItem-text", { textContent: "Hey!" });
});

test("OdooBot chat added at init messaging still shows its last message", async () => {
    // `init_messaging` adds the OdooBot chat to the store without its last message, so the
    // messaging menu has to fetch it rather than consider the channel already loaded.
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: serverState.odoobotId }),
        ],
    });
    pyEnv["mail.message"].create({
        author_id: serverState.odoobotId,
        body: "<p>Welcome!</p>",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openMessagingMenu();
    await mailContains(".o-mail-NotificationItem-text", { textContent: "Welcome!" });
});

test("fetching the bottom of a channel marks its last message as fetched", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ channel_type: "channel" });
    const messageIds = pyEnv["mail.message"].create(
        ["First message", "Second message", "Latest message"].map((body) => ({
            body,
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        }))
    );
    await start();
    const store = getService("mail.store");
    const channel = store["discuss.channel"].insert({ id: channelId });
    expect(channel.last_message_fetched).toBe(false);
    await store.fetchStoreData("/discuss/channel/messages", {
        channel_id: channelId,
        fetch_params: { around: messageIds[0], limit: 2 },
    });
    expect(channel.last_message_fetched).toBe(false);
    await store.fetchStoreData("/discuss/channel/messages", { channel_id: channelId });
    expect(channel.last_message_fetched).toBe(true);
});

test("Group chat should be displayed inside the chat section of the messaging menu", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ channel_type: "group" });
    await start();
    await openMessagingMenu();
    await waitFor(".o-mail-NotificationItem:count(1)");
});

test("click on preview should mark as read and open the thread", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Frodo Baggins" });
    const messageId = pyEnv["mail.message"].create({
        model: "res.partner",
        body: "not empty",
        author_id: serverState.odoobotId,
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
    await openMessagingMenu(MENU_ACTIVE_IDS.NOTIFICATION);
    await waitFor(".o-mail-NotificationItem-name:text('Frodo Baggins'):count(1)");
    await waitForNone(".o-mail-Chatter");
    await contains(".o-mail-NotificationItem-name:text('Frodo Baggins'):count(1)").click();
    await waitFor(".o-mail-Chatter:count(1)");
    await openMessagingMenu();
    await waitForNone(".o-mail-NotificationItem-name:text('Frodo Baggins')");
});

test("preview should display last needaction message preview even if there is a more recent message that is not needaction in the thread", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Stranger" });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "I am the oldest but needaction",
        model: "res.partner",
        needaction: true,
        res_id: partnerId,
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "I am more recent",
        model: "res.partner",
        res_id: partnerId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.NOTIFICATION);
    await waitFor(
        ".o-mail-NotificationItem-text:text('Stranger: I am the oldest but needaction'):count(1)"
    );
});

test("Attachment-only message preview shows file type icon", async () => {
    const pyEnv = await startServer();
    const partners = pyEnv["res.partner"].create([
        { name: "Partner1" },
        { name: "Partner2" },
        { name: "Partner3" },
        { name: "Partner4" },
        { name: "Partner5" },
    ]);
    const channelIds = pyEnv["discuss.channel"].create([
        { name: "Channel1" },
        { name: "Channel2" },
        { name: "Channel3" },
        { name: "Channel4" },
        { name: "Channel5" },
    ]);
    const attachments = [
        {
            mimetype: "audio/mpeg",
            name: "voicemessage",
            icon: "mic",
            text: "Voice Message",
            voice_ids: [Command.create({ display_name: "voicemessage" })],
        },
        { mimetype: "video/mp4", name: "Video.mp4", icon: "videocam", text: "Video.mp4" },
        { mimetype: "application/pdf", name: "File.pdf", icon: "description", text: "File.pdf" },
        { mimetype: "image/jpeg", name: "Image.jpeg", icon: "image", text: "Image.jpeg" },
        { mimetype: "audio/mpeg", name: "Audio.mp3", icon: "headphones", text: "Audio.mp3" },
    ];

    pyEnv["mail.message"].create(
        attachments.map((attachment, i) => ({
            attachment_ids: [
                Command.create({
                    mimetype: attachment.mimetype,
                    name: attachment.name,
                    res_id: channelIds[i],
                    res_model: "discuss.channel",
                    voice_ids: attachment.voice_ids || [],
                }),
            ],
            author_id: partners[i],
            body: "",
            model: "discuss.channel",
            res_id: channelIds[i],
        }))
    );
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem:eq(0) i[data-icon='headphones']:count(1)");
    await waitFor(".o-mail-NotificationItem:eq(0):has(:text('Partner5: Audio.mp3')):count(1)");
    await waitFor(".o-mail-NotificationItem:eq(1) i[data-icon='image']:count(1)");
    await waitFor(".o-mail-NotificationItem:eq(1):has(:text('Partner4: Image.jpeg')):count(1)");
    await waitFor(".o-mail-NotificationItem:eq(2) i[data-icon='description']:count(1)");
    await waitFor(".o-mail-NotificationItem:eq(2):has(:text('Partner3: File.pdf')):count(1)");
    await waitFor(".o-mail-NotificationItem:eq(3) i[data-icon='videocam']:count(1)");
    await waitFor(".o-mail-NotificationItem:eq(3):has(:text('Partner2: Video.mp4')):count(1)");
    await waitFor(".o-mail-NotificationItem:eq(4) i[data-icon='mic']:count(1)");
    await waitFor(".o-mail-NotificationItem:eq(4):has(:text('Partner1: Voice Message')):count(1)");
});

test("Attachment-only message preview shows file names (2 files)", async () => {
    const pyEnv = await startServer();
    const partner1 = pyEnv["res.partner"].create({ name: "Partner" });
    const channel1 = pyEnv["discuss.channel"].create({ name: "test" });
    pyEnv["mail.message"].create({
        attachment_ids: [
            Command.create({
                mimetype: "application/pdf",
                name: "File.pdf",
                res_id: channel1,
                res_model: "discuss.channel",
            }),
            Command.create({
                mimetype: "image/jpeg",
                name: "Image.jpeg",
                res_id: channel1,
                res_model: "discuss.channel",
            }),
        ],
        author_id: partner1,
        body: "",
        model: "discuss.channel",
        res_id: channel1,
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(
        ".o-mail-NotificationItem-text:text('Partner: File.pdf and Image.jpeg'):count(1)"
    );
});

test("Attachment-only message preview shows file names (3 files)", async () => {
    const pyEnv = await startServer();
    const partner1 = pyEnv["res.partner"].create({ name: "Partner" });
    const channel1 = pyEnv["discuss.channel"].create({ name: "test" });
    pyEnv["mail.message"].create({
        attachment_ids: [
            Command.create({
                mimetype: "application/pdf",
                name: "File.pdf",
                res_id: channel1,
                res_model: "discuss.channel",
            }),
            Command.create({
                mimetype: "image/jpeg",
                name: "Image.jpeg",
                res_id: channel1,
                res_model: "discuss.channel",
            }),
            Command.create({
                mimetype: "video/mp4",
                name: "Video.mp4",
                res_id: channel1,
                res_model: "discuss.channel",
            }),
        ],
        author_id: partner1,
        body: "",
        model: "discuss.channel",
        res_id: channel1,
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(
        ".o-mail-NotificationItem-text:text('Partner: File.pdf and 2 other attachments'):count(1)"
    );
});

test("render message preview with message seen indicator in messaging menu", async () => {
    const pyEnv = await startServer();
    const [thomas, arthur] = pyEnv["res.partner"].create([
        { name: "Thomas Shelby" },
        { name: "Arthur Shelby" },
    ]);
    const channelId = pyEnv["discuss.channel"].create({
        name: "Small Heath",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: thomas }),
            Command.create({ partner_id: arthur }),
        ],
        channel_type: "group",
    });
    const messageId = pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Peaky Blinders!",
        model: "discuss.channel",
        res_id: channelId,
    });
    const memberIds = pyEnv["discuss.channel.member"].search([["channel_id", "=", channelId]]);
    pyEnv["discuss.channel.member"].write(memberIds, { seen_message_id: false });
    const [memberId_1] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", thomas],
    ]);
    pyEnv["discuss.channel.member"].write([memberId_1], {
        seen_message_id: messageId,
    });
    await start();
    await openMessagingMenu();
    await waitFor(".o-mail-NotificationItem-text:text('You: Peaky Blinders!'):count(1)");
    await waitFor(".o-mail-MessageSeenIndicator[title='Seen by Thomas Shelby']:count(1)");
});

test("single preview for channel if it has unread and needaction messages", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Partner1" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "Test",
        channel_member_ids: [
            Command.create({ message_unread_counter: 2, partner_id: serverState.partnerId }),
        ],
    });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "Message with needaction",
        model: "discuss.channel",
        needaction: true,
        res_id: channelId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "Most-recent Message",
        model: "discuss.channel",
        res_id: channelId,
    });

    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem:count(1)");
    await waitFor(".o-mail-NotificationItem-name:text('Test'):count(1)");
    await waitFor(".o-mail-NotificationItem .badge:text('1'):count(1)");
    await waitFor(
        ".o-mail-NotificationItem-text:text('Partner1: Message with needaction'):count(1)"
    );
});

test("chat should show unread counter on receiving new messages", async () => {
    // unread and needaction are conceptually the same in chat
    // however message_needaction_counter is not updated
    // so special care for chat to simulate needaction with unread
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Partner1" });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ message_unread_counter: 0, partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await openMessagingMenu();
    await waitFor(".o-mail-NotificationItem-name:text('Partner1'):count(1)");
    await waitForNone(".o-mail-NotificationItem .badge:text('1')");
    // simulate receiving a new message
    await withUser(userId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "Interesting idea",
                message_type: "comment",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-NotificationItem .badge:text('1'):count(1)");
});

test("preview for channel shows deleted message preview when this is most recent", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Partner1" });
    const channelId = pyEnv["discuss.channel"].create({ name: "Test" });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "message-1",
        model: "discuss.channel",
        res_id: channelId,
    });
    const messageId_2 = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "message-2",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenu:count(1)");
    await contains(".o-mail-NotificationItem:count(1)").click();
    await waitForNone(".o-mail-MessagingMenu");
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem-text:text('Partner1: message-2'):count(1)");
    // Simulate deletion of message-2
    rpc("/mail/message/update_content", {
        message_id: messageId_2,
        update_data: {
            body: "",
            attachment_ids: [],
        },
    });
    await waitFor(
        ".o-mail-NotificationItem-text:text('Partner1: This message has been removed'):count(1)"
    );
});

test("messaging menu should show new needaction messages from chatter", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Frodo Baggins" });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.NOTIFICATION);
    await waitForNone(".o-mail-NotificationItem-text:text('Frodo Baggins: @Mitchel Admin')");
    // simulate receiving a new needaction message
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "@Mitchel Admin",
        needaction: true,
        model: "res.partner",
        res_id: partnerId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    const [partner] = pyEnv["res.partner"].read(serverState.partnerId);
    pyEnv["bus.bus"]._sendone(partner, "mail.message/notification", {
        message_id: messageId,
        store_data: new Store()
            .add(pyEnv["mail.message"].browse(messageId), "_store_message_fields", {
                fields_params: { inbox_fields: true },
            })
            .as_dict(),
    });
    await waitFor(".o-mail-NotificationItem-text:text('Frodo Baggins: @Mitchel Admin'):count(1)");
});

test("can open messaging menu even if messaging is not initialized", async () => {
    mockPermission("notifications", "prompt");
    await startServer();
    const { promise, resolve } = Promise.withResolvers();
    listenStoreFetch("init_messaging", {
        async onRpc() {
            expect.step("before init_messaging");
            await promise;
        },
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(".o-mail-NotificationItem-name:text('Turn on notifications'):count(1)");
    await expect.waitForSteps(["before init_messaging"]);
    resolve();
    await waitStoreFetch("init_messaging");
});

test("Can quick search when more than 20 items", async () => {
    const pyEnv = await startServer();
    for (let id = 1; id <= 20; id++) {
        pyEnv["discuss.channel"].create({ name: `channel${id}` });
    }
    pyEnv["discuss.channel"].create([{ name: "Cool channel" }, { name: "Nice channel" }]);
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem:count(20)");
    await animationFrame();
    await scroll(".o-mail-MessagingMenu-tabContent", "bottom");
    await waitFor(".o-mail-NotificationItem:count(22)");
    await waitFor(".o-mail-NotificationItem-name:text('Cool channel'):count(1)");
    await waitFor(".o-mail-NotificationItem-name:text('Nice channel'):count(1)");
    await insertText(".o-mail-MessagingMenu input", "nice");
    await waitFor(".o-mail-NotificationItem:count(1)");
    await waitFor(".o-mail-NotificationItem-name:text('Nice channel'):count(1)");
    await contains(".o-mail-MessagingMenu .o-mail-SearchInput [title='Clear']:count(1)").click();
    await insertText(".o-mail-MessagingMenu input", "cool", { replace: true });
    await waitFor(".o-mail-NotificationItem:count(1)");
    await waitFor(".o-mail-NotificationItem-name:text('Cool channel'):count(1)");
    await insertText(".o-mail-MessagingMenu input", "no threads", { replace: true });
    await waitFor(".o-mail-MessagingMenuEmpty:text('No results for \"no threads\".'):count(1)");
    expect(".o-mail-MessagingMenu-tabContent").toHaveText('No results for "no threads".'); // tab should contain only this text
});

test("searching in the channels fetches the matching channels once", async () => {
    const pyEnv = await startServer();
    for (let id = 1; id <= 20; id++) {
        pyEnv["discuss.channel"].create({ name: `channel${id}` });
    }
    pyEnv["discuss.channel"].create({ name: "Nice channel" });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem:count(20)");
    listenStoreFetch("/mail/messaging_menu/discuss.channel/load_more");
    await insertText(".o-mail-MessagingMenu input", "nice");
    await waitFor(".o-mail-NotificationItem-name:text('Nice channel'):count(1)");
    await waitStoreFetch("/mail/messaging_menu/discuss.channel/load_more");
    await animationFrame();
    expect.verifySteps([]);
});

test("switching tabs does not search the new tab with the previous term", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    for (let id = 1; id <= 21; id++) {
        pyEnv["discuss.channel"].create({ name: `channel${id}` });
        const partnerId = pyEnv["res.partner"].create({ name: `partner${id}` });
        const messageId = pyEnv["mail.message"].create({
            author_id: partnerId,
            body: `message${id}`,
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
    }
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem:count(20)");
    listenStoreFetch([
        "/mail/messaging_menu/discuss.channel/load_more",
        "/mail/messaging_menu/mail.message/load_more",
    ]);
    await contains(".o-mail-MessagingMenu-tab[data-id='notification']").click();
    await waitStoreFetch("/mail/messaging_menu/mail.message/load_more");
    await waitFor(".o-mail-NotificationItem:count(20)");
    await insertText(".o-mail-MessagingMenu input", "hello");
    await waitStoreFetch("/mail/messaging_menu/mail.message/load_more");
    await contains(".o-mail-MessagingMenu-tab[data-id='channel']").click();
    await waitFor(".o-mail-NotificationItem:count(20)");
    await animationFrame();
    await animationFrame();
    expect.verifySteps([]);
    await insertText(".o-mail-MessagingMenu input", "nice");
    await waitStoreFetch("/mail/messaging_menu/discuss.channel/load_more");
    await contains(".o-mail-MessagingMenu-tab[data-id='notification']").click();
    await waitFor(".o-mail-NotificationItem:count(20)");
    await animationFrame();
    await animationFrame();
    expect.verifySteps([]);
});

test("failure is removed from messaging menu when message is deleted", async () => {
    const pyEnv = await startServer();
    const recipientId = pyEnv["res.partner"].create({ name: "James" });
    const messageId = pyEnv["mail.message"].create({
        body: "Hello world!",
        model: "res.partner",
        partner_ids: [recipientId],
        res_id: serverState.partnerId,
    });
    pyEnv["mail.notification"].create({
        failure_type: "mail_email_invalid",
        mail_message_id: messageId,
        notification_status: "exception",
        notification_type: "email",
        res_partner_id: serverState.partnerId,
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await mailContains(".o-mail-NotificationItem", {
        contains: [
            [
                ".o-mail-NotificationItem-name:text('Email Failure: Contact'):text('Email Failure: Contact')",
            ],
            [
                ".o-mail-NotificationItem-text:text('An error occurred when sending an email on “Mitchell Admin”')",
            ],
        ],
    });
    pyEnv["mail.message"].unlink([messageId]);
    await waitForNone(".o-mail-NotificationItem");
});

test("ensure messaging menu shows standalone inbox messages", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Partner1" });
    // no record set
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "Message with needaction",
        needaction: true,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.NOTIFICATION);
    await contains(".o-mail-NotificationItem:count(1)").click();
    await waitFor(".o-mail-NotificationItem-name:text('Partner1'):count(1)");
    await waitFor(".o-mail-NotificationItem-text:text('Message with needaction'):count(1)");
});

test("user notification from inbox redirect to record chatter", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const messageId = pyEnv["mail.message"].create({
        body: "Hello world!",
        message_type: "user_notification",
        model: "res.partner",
        needaction: true,
        res_id: serverState.partnerId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    mockService("action", {
        doAction(action) {
            expect.step(`doAction - ${action.res_model} - ${action.res_id}`);
            return super.doAction(...arguments);
        },
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.NOTIFICATION);
    await contains(
        ".o-mail-NotificationItem .o-mail-NotificationItem-text:text('You: Hello world!'):count(1)"
    ).click();
    expect.waitForSteps([`doAction - res.partner - ${serverState.partnerId}`]);
});

test("preserve message link formatting in messaging menu", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        model: "discuss.channel",
        body: `<a href="https://odoo.com/">https://odoo.com/</a>`,
        author_id: serverState.partnerId,
        res_id: channelId,
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(`.o-mail-NotificationItem-text a[href="https://odoo.com/"]:count(1)`);
});

test("allow tab navigation in messaging menu", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create([{ name: "R&D" }, { name: "General" }]);
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem:has(:text('General'))");
    await click(".o-mail-SearchInput input");
    expect(".o-mail-SearchInput input").toBeFocused();
    for (let i = 0; i < 5; i++) {
        await press("Tab");
        await animationFrame();
    }
    expect(".o-mail-NotificationItem:has(:text('R&D'))").toBeFocused();
});
