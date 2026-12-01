import { waitUntilSubscribe } from "@bus/../tests/bus_test_helpers";
import { WebsocketWorker } from "@bus/workers/websocket_worker";
import {
    click,
    contains,
    defineMailModels,
    MENU_ACTIVE_IDS,
    openDiscuss,
    openMessagingMenu,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, expect, test } from "@odoo/hoot";
import { mockDate } from "@odoo/hoot-mock";
import {
    Command,
    mockService,
    patchWithCleanup,
    serverState,
    withUser,
} from "@web/../tests/web_test_helpers";

import { rpc } from "@web/core/network/rpc";

describe.current.tags("desktop");
defineMailModels();

test("open channel in discuss from push notification", async () => {
    const pyEnv = await startServer();
    const [generalId, salesId] = pyEnv["discuss.channel"].create([
        { name: "General" },
        { name: "Sales" },
    ]);
    await start();
    await openDiscuss(salesId);
    await contains(".o-mail-DiscussContent-threadName[title='Sales']");
    navigator.serviceWorker.dispatchEvent(
        new MessageEvent("message", {
            data: { action: "OPEN_CHANNEL", data: { id: generalId } },
        })
    );
    await contains(".o-mail-DiscussContent-threadName[title='General']");
});

test("notify message to user as non member", async () => {
    patchWithCleanup(WebsocketWorker, { OUTGOING_BATCH_DELAY: 500 });
    patchWithCleanup(window, {
        Notification: class Notification {
            static get permission() {
                return "granted";
            }
            constructor() {
                expect.step("push notification");
            }
            addEventListener() {}
        },
    });
    mockService("multi_tab", { isOnMainTab: () => true });
    const pyEnv = await startServer();
    const johnUser = pyEnv["res.users"].create({ name: "John" });
    const johnPartner = pyEnv["res.partner"].create({ name: "John", user_ids: [johnUser] });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [Command.create({ partner_id: johnPartner })],
    });
    await start();
    await Promise.all([openDiscuss(channelId), waitUntilSubscribe(`discuss.channel_${channelId}`)]);
    await withUser(johnUser, () =>
        rpc("/mail/message/post", {
            post_data: { body: "Hello!", message_type: "comment" },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await contains(".o-mail-Message:has(:text('Hello!'))");
    expect.verifySteps(["push notification"]);
});

test("show correspondent local time in DM header when timezones differ", async () => {
    mockDate("2026-01-01 12:00:00");
    const pyEnv = await startServer();
    pyEnv["res.partner"].write([serverState.partnerId], { tz: "Europe/Brussels" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo", tz: "Asia/Kolkata" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-DiscussContent-header:has(:text('17:30 local time'))");
});

test("discard push notification of already seen channel message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const [seenMessageId, unseenMessageId] = pyEnv["mail.message"].create([
        { body: "Seen", model: "discuss.channel", res_id: channelId },
        { body: "Unseen", model: "discuss.channel", res_id: channelId },
    ]);
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { seen_message_id: seenMessageId });
    patchWithCleanup(navigator.serviceWorker, {
        controller: {
            postMessage: ({ type, payload }) => expect.step(`${type} ${payload.correlationId}`),
        },
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-MessagingMenuItem:has(:text('General'))");
    for (const [correlationId, messageId] of [
        ["unseen", unseenMessageId],
        ["seen", seenMessageId],
    ]) {
        navigator.serviceWorker.dispatchEvent(
            new MessageEvent("message", {
                data: {
                    type: "notification-display-request",
                    payload: {
                        correlationId,
                        model: "discuss.channel",
                        res_id: channelId,
                        message_id: messageId,
                    },
                },
            })
        );
    }
    await expect.waitForSteps(["notification-display-response seen"]);
});
<<<<<<< a7040006d363f3d14c51f99eae2383ee2239177c

test("show push notification of a channel whose open chat window Discuss hides", async () => {
    const pyEnv = await startServer();
    const johnUser = pyEnv["res.users"].create({ name: "John" });
    const johnPartner = pyEnv["res.partner"].create({ name: "John", user_ids: [johnUser] });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: johnPartner }),
        ],
    });
    patchWithCleanup(parent.document, { hasFocus: () => true });
    patchWithCleanup(navigator.serviceWorker, {
        controller: {
            postMessage: ({ type, payload }) => expect.step(`${type} ${payload.correlationId}`),
        },
    });
    const requestDisplay = (correlationId, messageId) =>
        navigator.serviceWorker.dispatchEvent(
            new MessageEvent("message", {
                data: {
                    type: "notification-display-request",
                    payload: {
                        correlationId,
                        model: "discuss.channel",
                        res_id: channelId,
                        message_id: messageId,
                    },
                },
            })
        );
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await contains(".o-mail-ChatWindow:has(:text('General'))");
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-DiscussContent:text(No conversation selected.)");
    await contains(".o-mail-ChatWindow", { count: 0 });
    await withUser(johnUser, () =>
        rpc("/mail/message/post", {
            post_data: { body: "Hello!", message_type: "comment" },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await contains(".o-mail-NotificationItem:has(:text('John: Hello!'))");
    const messageId = Math.max(
        ...pyEnv["mail.message"].search([
            ["model", "=", "discuss.channel"],
            ["res_id", "=", channelId],
        ])
    );
    requestDisplay("hidden chat window", messageId);
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await contains(".o-mail-NotificationItem.o-active:has(:text('General'))");
    requestDisplay("displayed in Discuss", messageId);
    await expect.waitForSteps(["notification-display-response displayed in Discuss"]);
});
||||||| abc102da06c3c2cbffe1e030a00f028c7d480ae3
=======

test("show push notification of channel in chat window hidden by Discuss", async () => {
    const pyEnv = await startServer();
    const johnUser = pyEnv["res.users"].create({ name: "John" });
    const johnPartner = pyEnv["res.partner"].create({ name: "John", user_ids: [johnUser] });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: johnPartner }),
        ],
    });
    patchWithCleanup(parent.document, { hasFocus: () => true });
    patchWithCleanup(navigator.serviceWorker, {
        controller: {
            postMessage: ({ type, payload }) => expect.step(`${type} ${payload.correlationId}`),
        },
    });
    const requestDisplay = (correlationId, messageId) =>
        navigator.serviceWorker.dispatchEvent(
            new MessageEvent("message", {
                data: {
                    type: "notification-display-request",
                    payload: {
                        correlationId,
                        model: "discuss.channel",
                        res_id: channelId,
                        message_id: messageId,
                    },
                },
            })
        );
    const subscribed = waitUntilSubscribe();
    await start();
    await click(".o_menu_systray i[aria-label='Messages']");
    await click(".o-mail-NotificationItem", { text: "General" });
    await contains(".o-mail-ChatWindow", { text: "General" });
    await contains(".o-mail-ChatWindow .o-mail-Thread-empty", {
        text: "This is the start of the #General channel",
    });
    await openDiscuss("mail.box_inbox");
    await contains(".o-mail-DiscussContent-threadName[title='Inbox']");
    await contains(".o-mail-ChatWindow", { count: 0 });
    await subscribed;
    await withUser(johnUser, () =>
        rpc("/mail/message/post", {
            post_data: { body: "Hello!", message_type: "comment" },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await contains(".o-mail-DiscussSidebarChannel.o-unread", { text: "General" });
    const messageId = Math.max(
        ...pyEnv["mail.message"].search([
            ["model", "=", "discuss.channel"],
            ["res_id", "=", channelId],
        ])
    );
    requestDisplay("hidden chat window", messageId);
    await click(".o-mail-DiscussSidebarChannel", { text: "General" });
    await contains(".o-mail-DiscussSidebarChannel.o-active", { text: "General" });
    requestDisplay("displayed in Discuss", messageId);
    await expect.waitForSteps(["notification-display-response displayed in Discuss"]);
});
>>>>>>> 47edb87408fd1c1fff0e8e01910f7eab8ab82ca5
