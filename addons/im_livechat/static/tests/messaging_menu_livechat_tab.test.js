import { waitForChannels } from "@bus/../tests/bus_test_helpers";

import { defineLivechatModels } from "@im_livechat/../tests/livechat_test_helpers";

import {
    click,
    contains,
    openDiscuss,
    openMessagingMenu,
    start,
    startServer,
    MENU_ACTIVE_IDS,
} from "@mail/../tests/mail_test_helpers";
import { withGuest } from "@mail/../tests/mock_server/mail_mock_server";

import { animationFrame, describe, expect, mockDate, test } from "@odoo/hoot";
import { waitFor, waitForNone } from "@odoo/hoot-dom";

import { Command, mockService, serverState } from "@web/../tests/web_test_helpers";
import { rpc } from "@web/core/network/rpc";

describe.current.tags("desktop");
defineLivechatModels();

test("live chat tab is hidden from users with neither live chat access nor session", async () => {
    await start();
    await openMessagingMenu();
    await waitFor(".o-mail-MessagingMenu-tab[data-id='chat']:count(1)");
    await animationFrame();
    await waitForNone(".o-mail-MessagingMenu-tab[data-id='livechat']");
});

test("live chat tab appears when a session of a non-operator gets pinned", async () => {
    mockDate("2023-01-03 12:00:00"); // so that it's after last interest (mock server is in 2019 by default!)
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({
                unpin_dt: "2021-01-01 12:00:00",
                last_interest_dt: "2021-01-01 10:00:00",
                livechat_member_type: "agent",
                partner_id: serverState.partnerId,
            }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
    });
    await start();
    await openMessagingMenu();
    await waitFor(".o-mail-MessagingMenu-tab[data-id='chat']:count(1)");
    await animationFrame();
    await waitForNone(".o-mail-MessagingMenu-tab[data-id='livechat']");
    await withGuest(guestId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "Hello, I need help!",
                message_type: "comment",
                subtype_xmlid: "mail.mt_comment",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await openMessagingMenu(MENU_ACTIVE_IDS.LIVECHAT);
    await waitFor(".o-mail-NotificationItem:has(:text('Visitor')):count(1)");
});

test("live chat tab displays kanban action when empty", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: pyEnv["res.groups"]
            .search_read([["id", "=", serverState.groupLivechatId]])
            .map(({ id }) => id),
    });
    mockService("action", { doAction: (action) => expect.step(action) });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.LIVECHAT);
    await waitFor(".o-mail-MessagingMenuEmpty .fw-bold:text('No Livechat Session!'):count(1)");
    await waitFor(
        ".o-mail-MessagingMenuEmpty :text('Engage with visitors to convert leads or offer services.'):count(1)"
    );
    await click(".o-mail-MessagingMenuEmpty button:text(Connect)");
    await expect.waitForSteps(["im_livechat.im_livechat_channel_action"]);
});

test("live chat tab display live chat channels", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor 11" });
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.LIVECHAT);
    await contains(".o-mail-NotificationItem", { text: "Visitor 11" });
});

test("live chat tab has a need help filter", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: pyEnv["res.groups"]
            .search_read([["id", "=", serverState.groupLivechatId]])
            .map(({ id }) => id),
    });
    const [guest1, guest2] = pyEnv["mail.guest"].create([
        { name: "Visitor #1" },
        { name: "Visitor #2" },
    ]);
    pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    livechat_member_type: "agent",
                }),
                Command.create({ guest_id: guest1, livechat_member_type: "visitor" }),
            ],
            channel_type: "livechat",
            livechat_status: "need_help",
        },
        {
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    livechat_member_type: "agent",
                }),
                Command.create({ guest_id: guest2, livechat_member_type: "visitor" }),
            ],
            channel_type: "livechat",
            livechat_status: "in_progress",
        },
    ]);
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.LIVECHAT);
    await waitFor(".o-mail-NotificationItem:count(2)");
    await waitFor(".o-mail-NotificationItem:has(:text('Visitor #1')):count(1)");
    await waitFor(".o-mail-NotificationItem:has(:text('Visitor #2')):count(1)");
    await click("button:text('Help needed')");
    await waitForChannels(["im_livechat.looking_for_help"]);
    await waitFor(".o-mail-NotificationItem:count(1)");
    await waitFor(".o-mail-NotificationItem:has(:text('Visitor #1')):count(1)");
});

test("live chat tab has an unread filter", async () => {
    const pyEnv = await startServer();
    const [guest1, guest2] = pyEnv["mail.guest"].create([
        { name: "Visitor #1" },
        { name: "Visitor #2" },
    ]);
    const [chat1Id, chat2Id] = pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    is_pinned: true,
                    livechat_member_type: "agent",
                }),
                Command.create({ guest_id: guest1, livechat_member_type: "visitor" }),
            ],
            channel_type: "livechat",
        },
        {
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    is_pinned: true,
                    livechat_member_type: "agent",
                }),
                Command.create({ guest_id: guest2, livechat_member_type: "visitor" }),
            ],
            channel_type: "livechat",
        },
    ]);
    const [, chat2MessageId] = pyEnv["mail.message"].create([
        { author_guest_id: guest1, body: "hello", model: "discuss.channel", res_id: chat1Id },
        { author_guest_id: guest2, body: "hi", model: "discuss.channel", res_id: chat2Id },
    ]);
    const [chat2MemberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", chat2Id],
        ["partner_id", "=", serverState.partnerId],
    ]);
    // Visitor #2's session is marked read: its separator is past its last message.
    pyEnv["discuss.channel.member"].write([chat2MemberId], {
        new_message_separator: chat2MessageId + 1,
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.LIVECHAT);
    await waitFor(".o-mail-NotificationItem:count(2)");
    await waitFor(".o-mail-NotificationItem:has(:text('Visitor #1')):count(1)");
    await waitFor(".o-mail-NotificationItem:has(:text('Visitor #2')):count(1)");
    await click("button:text('Unread')");
    await waitFor("button.o-active:text('Unread'):count(1)");
    await waitFor(".o-mail-NotificationItem:count(1)");
    await waitFor(".o-mail-NotificationItem:has(:text('Visitor #1')):count(1)");
    await click("button:text('All')");
    await waitFor("button.o-active:text('All'):count(1)");
    await waitFor(".o-mail-NotificationItem:count(2)");
    await waitFor(".o-mail-NotificationItem:has(:text('Visitor #1')):count(1)");
    await waitFor(".o-mail-NotificationItem:has(:text('Visitor #2')):count(1)");
});

test("light user's messaging menu only has the discuss tabs", async () => {
    serverState.isRegularUser = false;
    await start();
    await openMessagingMenu();
    await waitFor(".o-mail-MessagingMenu-tab:count(3)");
    await waitFor(".o-mail-MessagingMenu-tab[data-id='chat']:count(1)");
    await waitFor(".o-mail-MessagingMenu-tab[data-id='channel']:count(1)");
    await waitFor(".o-mail-MessagingMenu-tab[data-id='meeting']:count(1)");
});

test("light user taking part in a session sees the live chat tab", async () => {
    serverState.isRegularUser = false;
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor" });
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.LIVECHAT);
    await waitFor(".o-mail-NotificationItem:has(:text('Visitor')):count(1)");
});

test("portal user without session does not see the live chat tab", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], { share: true });
    await start();
    await openDiscuss();
    await waitFor(".o-mail-Discuss .o-mail-MessagingMenu-tab[data-id='channel']:count(1)");
    await animationFrame();
    await waitForNone(".o-mail-Discuss .o-mail-MessagingMenu-tab[data-id='livechat']");
});

test("portal user taking part in a session sees the live chat tab", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], { share: true });
    const operatorPartnerId = pyEnv["res.partner"].create({ name: "Operator" });
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "visitor" }),
            Command.create({ partner_id: operatorPartnerId, livechat_member_type: "agent" }),
        ],
        channel_type: "livechat",
    });
    await start();
    await openDiscuss();
    await waitFor(".o-mail-Discuss .o-mail-MessagingMenu-tab[data-id='livechat']:count(1)");
});

test("live chat tab of a non-operator has no connect action when empty", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.LIVECHAT);
    await waitFor(".o-mail-NotificationItem:has(:text('Visitor')):count(1)");
    // The session is deleted while the page is open: the tab stays until reload, empty.
    pyEnv["discuss.channel"].unlink([channelId]);
    await waitFor(".o-mail-MessagingMenuEmpty .fw-bold:text('No Livechat Session!'):count(1)");
    await waitForNone(".o-mail-MessagingMenuEmpty button:text(Connect)");
});
