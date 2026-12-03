import {
    click,
    contains,
    defineMailModels,
    MENU_ACTIVE_IDS,
    openDiscuss,
    setupChatHub,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { Store } from "@mail/../tests/mock_server/store";
import { describe, expect, test, waitFor } from "@odoo/hoot";
import { getService, serverState } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

defineMailModels();
describe.current.tags("desktop");

for (const subscribed of [false, true]) {
    test(`record push: inbox bus notification with push subscription ${subscribed}`, async () => {
        const pyEnv = await startServer();
        pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
        const partnerId = pyEnv["res.partner"].create({ name: "Dumbledore" });
        await start();
        await openDiscuss(MENU_ACTIVE_IDS.NOTIFICATION);
        patch(window.navigator.serviceWorker, {
            async getRegistration() {
                return {
                    pushManager: {
                        async getSubscription() {
                            expect.step("get subscription");
                            return subscribed ? {} : null;
                        },
                    },
                };
            },
        });
        patch(getService("mail.out_of_focus"), {
            sendNotification() {
                expect.step("local notification");
            },
        });
        const messageId = pyEnv["mail.message"].create({
            author_id: partnerId,
            body: "Hello from the chatter",
            message_type: "comment",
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
        const [partner] = pyEnv["res.partner"].read(serverState.partnerId);
        pyEnv["bus.bus"]._sendone(partner, "mail.message/notification", {
            message_id: messageId,
            store_data: new Store()
                .add(pyEnv["mail.message"].browse(messageId), "_store_message_fields", {
                    fields_params: { inbox_fields: true },
                })
                .as_dict(),
        });
        await contains(".o-mail-MessagingMenu-tab:has(:text('Notifications')):has(.badge:text(1))");
        await expect.waitForSteps(
            subscribed ? ["get subscription"] : ["get subscription", "local notification"]
        );
    });
}

test("record push: message already read in inbox", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Dumbledore" });
    const [readMessageId, unreadMessageId] = pyEnv["mail.message"].create([
        { body: "Read message", message_type: "comment", model: "res.partner", res_id: partnerId },
        {
            body: "Unread message",
            message_type: "comment",
            model: "res.partner",
            needaction: true,
            res_id: partnerId,
        },
    ]);
    pyEnv["mail.notification"].create([
        {
            mail_message_id: readMessageId,
            notification_type: "inbox",
            read_date: "2019-01-01 10:30:00",
            res_partner_id: serverState.partnerId,
        },
        {
            mail_message_id: unreadMessageId,
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
    ]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.NOTIFICATION);
    await contains(".o-mail-MessagingMenuItem:has(:text('You: Unread message'))");
    await click("button:text('All')");
    await contains(".o-mail-MessagingMenuItem:has(:text('You: Read message'))");
    patch(parent.document, { hasFocus: () => false });
    patch(window.navigator.serviceWorker, {
        controller: {
            postMessage(message) {
                expect.step(message.payload.correlationId);
            },
        },
    });
    for (const [messageId, correlationId] of [
        [readMessageId, "read message"],
        [unreadMessageId, "unread message"],
    ]) {
        window.navigator.serviceWorker.dispatchEvent(
            new MessageEvent("message", {
                data: {
                    type: "notification-display-request",
                    payload: {
                        model: "res.partner",
                        res_id: partnerId,
                        message_id: messageId,
                        correlationId,
                    },
                },
            })
        );
    }
    expect.verifySteps(["read message"]);
});

test("channel push: reaction on an own message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Lunch at noon?",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], { seen_message_id: messageId });
    setupChatHub({ opened: [channelId] });
    await start();
    await waitFor(".o-mail-Message:has(:text('Lunch at noon?')):count(1)");
    patch(parent.document, { hasFocus: () => false });
    patch(window.navigator.serviceWorker, {
        controller: {
            postMessage(message) {
                expect.step(message.payload.correlationId);
            },
        },
    });
    for (const [pushType, correlationId] of [
        [undefined, "message"],
        ["REACTION", "reaction"],
    ]) {
        window.navigator.serviceWorker.dispatchEvent(
            new MessageEvent("message", {
                data: {
                    type: "notification-display-request",
                    payload: {
                        model: "discuss.channel",
                        res_id: channelId,
                        message_id: messageId,
                        pushType,
                        correlationId,
                    },
                },
            })
        );
    }
    expect.verifySteps(["message"]);
});
