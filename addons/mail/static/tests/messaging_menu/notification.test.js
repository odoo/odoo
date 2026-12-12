import {
    click,
    contains as mailContains,
    defineMailModels,
    openMessagingMenu,
    start,
    startServer,
    triggerEvents,
    MENU_ACTIVE_IDS,
} from "@mail/../tests/mail_test_helpers";
import { describe, expect, test } from "@odoo/hoot";
import { advanceTime, waitFor, waitForNone } from "@odoo/hoot-dom";
import { mockDate } from "@odoo/hoot-mock";
import {
    Command,
    contains,
    mockService,
    serverState,
    withUser,
} from "@web/../tests/web_test_helpers";
import { rpc } from "@web/core/network/rpc";

describe.current.tags("desktop");
defineMailModels();

test("basic layout", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({});
    const messageId = pyEnv["mail.message"].create({
        date: "2019-01-01 10:30:00",
        message_type: "email",
        model: "discuss.channel",
        res_id: channelId,
    });
    pyEnv["mail.notification"].create([
        {
            mail_message_id: messageId,
            notification_status: "exception",
            notification_type: "email",
        },
        {
            mail_message_id: messageId,
            notification_status: "exception",
            notification_type: "email",
        },
    ]);
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await mailContains(".o-mail-NotificationItem", {
        contains: [
            [".o-mail-NotificationItem-name:text('Email Failure: Discussion Channel')"],
            [".o-mail-NotificationItem-counter:text('2')"],
            [".o-mail-NotificationItem-date:text('Jan 1')"],
            [".o-mail-NotificationItem-text:text('An error occurred when sending an email')"],
        ],
    });
});

test("notification date follows the day change", async () => {
    mockDate("2023-01-03 23:59:00", 0);
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    pyEnv["mail.message"].create({
        body: "not empty",
        date: "2023-01-03 12:00:00",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem-date:text('11h'):count(1)");
    await advanceTime(2 * 60 * 1000); // past midnight
    await waitFor(".o-mail-NotificationItem-date:text('Yesterday'):count(1)");
});

test("messaging menu items show how long ago their last message was posted", async () => {
    mockDate("2023-01-10 14:00:00", 0);
    const pyEnv = await startServer();
    const lastMessageDateByChannel = {
        "Channel #1": "2023-01-10 13:55:00",
        "Channel #2": "2023-01-10 11:00:00",
        "Channel #3": "2023-01-09 20:00:00",
        "Channel #4": "2023-01-04 10:00:00",
        "Channel #5": "2023-01-02 10:00:00",
    };
    for (const [name, date] of Object.entries(lastMessageDateByChannel)) {
        const channelId = pyEnv["discuss.channel"].create({ name });
        pyEnv["mail.message"].create({
            body: "hello",
            date,
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    const dateOf = (name) =>
        `.o-mail-NotificationItem:has(:text('${name}')) .o-mail-NotificationItem-date`;
    await waitFor(`${dateOf("Channel #1")}:text('5m')`);
    await waitFor(`${dateOf("Channel #2")}:text('3h')`);
    await waitFor(`${dateOf("Channel #3")}:text('Yesterday')`);
    await waitFor(`${dateOf("Channel #4")}:text('Wed')`);
    await waitFor(`${dateOf("Channel #5")}:text('Jan 2')`);
    await advanceTime(60 * 60 * 1000);
    await waitFor(`${dateOf("Channel #1")}:text('1h')`);
});

test("mark as read", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({});
    const messageId = pyEnv["mail.message"].create({
        message_type: "email",
        model: "discuss.channel",
        res_id: channelId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "exception",
        notification_type: "email",
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await triggerEvents(".o-mail-NotificationItem-name:text('Email Failure: Discussion Channel')", [
        "mouseenter",
    ]);
    await click(".o-mail-NotificationItem-markAsRead", {
        parent: [".o-mail-NotificationItem:has(:text('Email Failure: Discussion Channel'))"],
    });
    await waitForNone(".o-mail-NotificationItem-name:text('Email Failure: Discussion Channel')");
});

test("open non-channel failure", async () => {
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
    await contains(".o-mail-NotificationItem:count(1)").click();
    await expect.waitForSteps(["do_action"]);
});

test("marked as read thread notifications are ordered by last message date", async () => {
    const pyEnv = await startServer();
    const [channelId_1, channelId_2] = pyEnv["discuss.channel"].create([
        { name: "Channel 2019" },
        { name: "Channel 2020" },
    ]);
    pyEnv["mail.message"].create([
        {
            body: "not empty",
            date: "2019-01-01 00:00:00",
            model: "discuss.channel",
            res_id: channelId_1,
        },
        {
            body: "not empty",
            date: "2020-01-01 00:00:00",
            model: "discuss.channel",
            res_id: channelId_2,
        },
    ]);
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem:count(2)");
    await waitFor(".o-mail-NotificationItem-name:eq(0):text('Channel 2020'):count(1)");
    await waitFor(".o-mail-NotificationItem-name:eq(1):text('Channel 2019'):count(1)");
});

test("thread notifications are re-ordered on receiving a new message", async () => {
    mockDate("2023-01-03 12:00:00"); // so that it's after last interest (mock server is in 2019 by default!)
    const pyEnv = await startServer();
    const bobUserId = pyEnv["res.users"].create({ name: "Bob" });
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob", user_id: bobUserId.id });
    const [channelId_1, channelId_2] = pyEnv["discuss.channel"].create([
        {
            name: "Channel 2019",
            channel_member_ids: [
                Command.create({ partner_id: bobPartnerId }),
                Command.create({ partner_id: serverState.partnerId }),
            ],
        },
        { name: "Channel 2020" },
    ]);
    pyEnv["mail.message"].create([
        {
            date: "2019-01-01 00:00:00",
            body: "some text",
            model: "discuss.channel",
            res_id: channelId_1,
        },
        {
            date: "2020-01-01 00:00:00",
            body: "some text 2",
            model: "discuss.channel",
            res_id: channelId_2,
        },
    ]);
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem:count(2)");
    await withUser(bobUserId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "<p>New message !</p>",
                message_type: "comment",
                subtype_xmlid: "mail.mt_comment",
            },
            thread_id: channelId_1,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-NotificationItem-name:eq(0):text('Channel 2019'):count(1)");
    await waitFor(".o-mail-NotificationItem-name:eq(1):text('Channel 2020'):count(1)");
    await waitFor(".o-mail-NotificationItem:count(2)");
});

test("messaging menu counter should ignore unread messages in channels that are unpinned", async () => {
    mockDate("2023-01-03 12:00:00"); // so that it's after last interest (mock server is in 2019 by default!)
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    pyEnv["discuss.channel"].create({ name: "General" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({
                unpin_dt: "2023-01-01 12:00:00",
                last_interest_dt: "2023-01-01 11:00:00",
                message_unread_counter: 1,
                partner_id: serverState.partnerId,
            }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    pyEnv["mail.message"].create([
        {
            model: "discuss.channel",
            res_id: channelId,
            author_id: partnerId,
            message_type: "email",
        },
    ]);
    await start();
    await waitFor(".o_menu_systray i[aria-label='Messages']:count(1)");
    await waitForNone(".o-mail-MessagingMenuInDropdown-counter");
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL); // fetch channels
    await waitFor(".o-mail-NotificationItem-name:text('General'):count(1)"); // ensure channels fetched
    await waitForNone(".o-mail-MessagingMenuInDropdown-counter");
});

test("subtype description should be displayed when body is empty", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Partner1" });
    const channelId = pyEnv["discuss.channel"].create({ name: "Test" });
    const subtypeId = pyEnv["mail.message.subtype"].create({ description: "hello" });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "",
        model: "discuss.channel",
        res_id: channelId,
        subtype_id: subtypeId,
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-NotificationItem-text:text('Partner1: hello'):count(1)");
});
