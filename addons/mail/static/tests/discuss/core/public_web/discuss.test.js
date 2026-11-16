import { waitUntilSubscribe } from "@bus/../tests/bus_test_helpers";
import { WebsocketWorker } from "@bus/workers/websocket_worker";
import {
    click,
    defineMailModels,
    MENU_ACTIVE_IDS,
    openDiscuss,
    openMessagingMenu,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, expect, test, waitFor, waitForNone } from "@odoo/hoot";
import { mockDate } from "@odoo/hoot-mock";
import { Command, mockService, serverState, withUser } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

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
    await waitFor(".o-mail-DiscussContent-threadName[title='Sales']:count(1)");
    navigator.serviceWorker.dispatchEvent(
        new MessageEvent("message", {
            data: { action: "OPEN_CHANNEL", data: { id: generalId } },
        })
    );
    await waitFor(".o-mail-DiscussContent-threadName[title='General']:count(1)");
});

test("notify message to user as non member", async () => {
    patch(WebsocketWorker, { OUTGOING_BATCH_DELAY: 500 });
    patch(window, {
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
    await waitFor(".o-mail-Message:has(:text('Hello!')):count(1)");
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
    await waitFor(".o-mail-DiscussContent-header:has(:text('05:30 PM local time')):count(1)");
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
    patch(navigator.serviceWorker, {
        controller: {
            postMessage: ({ type, payload }) => expect.step(`${type} ${payload.correlationId}`),
        },
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenuItem:has(:text('General')):count(1)");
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

test("show correspondent status message in DM header", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["res.users"].create({ partner_id: partnerId, status_message: "Off on Wednesdays" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        ".o-mail-DiscussContent-header .o-mail-DiscussContent-statusSubtitle:text('Off on Wednesdays'):count(1)"
    );
});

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
    patch(parent.document, { hasFocus: () => true });
    patch(navigator.serviceWorker, {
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
    await waitFor(".o-mail-ChatWindow:has(:text('General')):count(1)");
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-DiscussContent:text(No conversation selected.):count(1)");
    await waitForNone(".o-mail-ChatWindow");
    await withUser(johnUser, () =>
        rpc("/mail/message/post", {
            post_data: { body: "Hello!", message_type: "comment" },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await waitFor(".o-mail-NotificationItem:has(:text('John: Hello!')):count(1)");
    const messageId = Math.max(
        ...pyEnv["mail.message"].search([
            ["model", "=", "discuss.channel"],
            ["res_id", "=", channelId],
        ])
    );
    requestDisplay("hidden chat window", messageId);
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await waitFor(".o-mail-NotificationItem.o-active:has(:text('General')):count(1)");
    requestDisplay("displayed in Discuss", messageId);
    await expect.waitForSteps(["notification-display-response displayed in Discuss"]);
});
