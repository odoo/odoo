import {
    click,
    contains as mailContains,
    defineMailModels,
    hover,
    insertText,
    listenStoreFetch,
    openDiscuss,
    openFormView,
    openMessagingMenu,
    rightClick,
    setupChatHub,
    start,
    startServer,
    triggerHotkey,
    waitStoreFetch,
    MENU_ACTIVE_IDS,
} from "@mail/../tests/mail_test_helpers";
import {
    containsTextInComposer,
    insertTextInComposer,
} from "@mail/../tests/mail_test_helpers_composer";
import { PEEK_TAB_DELAY } from "@mail/core/public_web/messaging_menu/messaging_menu";
import { PEEK_CLOSE_DELAY, PEEK_DELAY } from "@mail/utils/common/hooks";
import { toRawValue } from "@mail/utils/common/local_storage";
import { describe, expect, mockTouch, test, waitFor } from "@odoo/hoot";
import {
    animationFrame,
    freezeTime,
    leave,
    manuallyDispatchProgrammaticEvent,
    press,
    queryOne,
    waitForNone,
} from "@odoo/hoot-dom";
import { advanceTime, mockDate } from "@odoo/hoot-mock";
import {
    Command,
    contains,
    getService,
    mockService,
    onRpc,
    serverState,
} from "@web/../tests/web_test_helpers";

import { deserializeDateTime } from "@web/core/l10n/dates";
import { rpc } from "@web/core/network/rpc";
import { getOrigin } from "@web/core/utils/urls";
import { range } from "@web/core/utils/numbers";

describe.current.tags("desktop");
defineMailModels();

test("sidebar shows draft indicator and drafts are sorted first", async () => {
    const pyEnv = await startServer();
    const [zuluId, alphaId] = pyEnv["discuss.channel"].create([
        { name: "Zulu", channel_type: "channel" },
        { name: "Alpha", channel_type: "channel" },
    ]);
    pyEnv["mail.message"].create({
        body: "Hi",
        message_type: "comment",
        model: "discuss.channel",
        res_id: alphaId,
    });
    await start();
    await openDiscuss(zuluId);
    await insertTextInComposer(".o-mail-Composer", "Hello");
    await waitFor(
        ".o-mail-NotificationItem:has(:text('Zulu')) .text-danger:text('Draft'):count(1)"
    );
    await waitFor(
        ".o-mail-NotificationItem:has(:text('Zulu')) .o-mail-MessagingMenuItem-body:text('Hello')"
    );
    await mailContains(".o-mail-NotificationItem:has(:text('Zulu'))", {
        before: [".o-mail-NotificationItem:has(:text('Alpha'))"],
    });
    await contains(".o-mail-NotificationItem:has(:text('Alpha')):count(1)").click();
    await waitFor(".o-mail-DiscussContent-threadName:value(Alpha):count(1)");
    await waitFor(
        ".o-mail-NotificationItem:has(:text('Zulu')) .text-danger:text('Draft'):count(1)"
    );
    await waitFor(
        ".o-mail-NotificationItem:has(:text('Zulu')) .o-mail-MessagingMenuItem-body:text('Hello')"
    );
    await mailContains(".o-mail-NotificationItem:has(:text('Zulu'))", {
        before: [".o-mail-NotificationItem:has(:text('Alpha'))"],
    });
    await contains(".o-mail-NotificationItem:has(:text('Zulu')):count(1)").click();
    await waitFor(".o-mail-DiscussContent-threadName:value(Zulu):count(1)");
    await containsTextInComposer(".o-mail-Composer", "Hello");
    await mailContains(".o-mail-NotificationItem:has(:text('Zulu'))", {
        before: [".o-mail-NotificationItem:has(:text('Alpha'))"],
    });
    await press("Enter");
    await waitFor(".o-mail-Message-content:text('Hello')");
    await contains(".o-mail-NotificationItem:has(:text('Alpha')):count(1)").click();
    await waitFor(".o-mail-DiscussContent-threadName:value(Alpha):count(1)");
    await waitFor(
        ".o-mail-NotificationItem:has(:text('Zulu')) .o-mail-MessagingMenuItem-body:text('You: Hello')"
    );
    await waitForNone(".o-mail-NotificationItem:has(:text('Zulu')) .text-danger:text('Draft')");
});

test("sidebar loads a draft channel first even when older than a full page", async () => {
    const pyEnv = await startServer();
    const draftId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        last_interest_dt: "2020-01-01 00:00:00",
        name: "Drafty",
    });
    pyEnv["discuss.channel"].create(
        range(0, 20).map((i) => ({
            channel_type: "channel",
            last_interest_dt: "2025-01-01 00:00:00",
            name: `Recent ${i}`,
        }))
    );
    localStorage.setItem(`discuss.channel,${draftId}:draftPreview`, toRawValue("Not sent yet"));
    await start();
    await openDiscuss();
    await contains(".o-mail-MessagingMenu-tab[data-id='channel']:count(1)").click();
    await waitFor(
        ".o-mail-NotificationItem:has(:text('Drafty')) .text-danger:text('Draft'):count(1)"
    );
    await mailContains(".o-mail-NotificationItem:has(:text('Drafty'))", {
        before: [".o-mail-NotificationItem:has(:text('Recent 19'))"],
    });
});

test("default thread rendering", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelIds = pyEnv["discuss.channel"].create([
        { name: "General", channel_type: "channel" },
        { name: "MyGroup", channel_type: "group" },
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "chat",
        },
    ]);
    pyEnv["mail.message"].create({
        body: "Bookmarked message",
        bookmarked_partner_ids: [serverState.partnerId],
        model: "discuss.channel",
        res_id: channelIds[0],
    });
    await start();
    await openDiscuss();
    await waitFor(".o-mail-MessagingMenu-tab:has(:text('Notifications')):count(1)");
    await contains(".o-mail-MessagingMenu-tab[data-id='notification']:count(1)").click();
    await waitFor(".o-mail-MessagingMenu-tab.active:has(:text('Notifications')):count(1)");
    await waitFor(`.o-mail-MessagingMenuEmpty:has(:text("You're all caught up!")):count(1)`);
    await contains(".o-mail-MessagingMenu-tab[data-id='channel']:count(1)").click();
    await contains(".o-mail-NotificationItem:has(:text('General')):count(1)").click();
    await waitFor(
        ".o-mail-MessagingMenuItem:has(.o-mail-NotificationItem.o-active):has(:text('General')):count(1)"
    );
    await waitFor(".o-mail-Thread:has(:text('Welcome to #General!')):count(1)");
    await contains(".o-mail-MessagingMenu-tab[data-id='chat']:count(1)").click();
    await contains(".o-mail-NotificationItem:has(:text('MyGroup')):count(1)").click();
    await waitFor(
        ".o-mail-MessagingMenuItem:has(.o-mail-NotificationItem.o-active):has(:text('MyGroup')):count(1)"
    );
    await contains(".o-mail-NotificationItem:has(:text('Demo')):count(1)").click();
    await waitFor(
        ".o-mail-MessagingMenuItem:has(.o-mail-NotificationItem.o-active):has(:text('Demo')):count(1)"
    );
    await waitFor(".o-mail-Thread:has(:text('Demo')):count(1)");
});

test("sidebar: can open chat actions", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss();
    await waitFor(".o-mail-MessagingMenuItem:count(1)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Demo')):count(1)");
    await waitFor(".o-mail-MessagingMenuItem img[alt='Thread Image']:count(1)");
    await click("[title='Chat Actions']");
    await waitFor(".o-dropdown-item:count(7)", { timeout: 3000 });
    await waitFor(".o-mail-ActionList-group:count(4)");
    const group = range(0, 4).map((i) => `.o-mail-ActionList-group:eq(${i})`);
    await waitFor(`${group[0]} .o-dropdown-item:count(2)`);
    await waitFor(`${group[0]} .o-dropdown-item:eq(0):text('Start Video Call')`);
    await waitFor(`${group[0]} .o-dropdown-item:eq(1):text('Start Call')`);
    await waitFor(`${group[1]} .o-dropdown-item:count(2)`);
    await waitFor(`${group[1]} .o-dropdown-item:eq(0):text('Invite People')`);
    await waitFor(`${group[1]} .o-dropdown-item:eq(1):text('Add to Favorites')`);
    await waitFor(`${group[2]} .o-dropdown-item:count(2)`);
    await waitFor(`${group[2]} .o-dropdown-item:eq(0):text('Mute Conversation')`);
    await waitFor(`${group[2]} .o-dropdown-item:eq(1):text('View Recordings')`);
    await waitFor(`${group[3]} .o-dropdown-item:count(1)`);
    await waitFor(`${group[3]} .o-dropdown-item:text('Hide Until New Message')`);
    await waitForNone(".o-mail-MessagingMenuItem .badge");
    await click(".o-mail-DiscussApp-sidebar");
    await waitForNone(".o-dropdown-item");
    // Can also right-click to see messaging menu item actions
    await rightClick(".o-mail-MessagingMenuItem");
    await waitFor(".o-mail-MessagingMenuItem[data-right-clicking]:count(1)");
    await waitFor(".o-dropdown-item:count(7)");
});

test("sidebar: dispatch recording action", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    const expectedAction = {
        type: "ir.actions.act_window",
        res_model: "discuss.call.history",
        views: [[false, "form"]],
        res_id: 42,
    };
    onRpc("discuss.channel", "action_view_recordings", ({ args }) => {
        expect(args).toEqual([[channelId]]);
        expect.step("action_view_recordings");
        return expectedAction;
    });
    mockService("action", {
        doAction(action) {
            if (action.res_model !== "discuss.call.history") {
                return super.doAction(...arguments);
            }
            expect(action).toEqual(expectedAction);
            expect.step("doAction");
        },
    });
    await start();
    await openDiscuss();
    await click("[title='Chat Actions']");
    const recordingGroup = ".o-mail-ActionList-group:eq(2)";
    await waitFor(`${recordingGroup} .o-dropdown-item:eq(0):text('Mute Conversation')`);
    await waitFor(`${recordingGroup} .o-dropdown-item:eq(1):text('View Recordings')`);
    await click(`${recordingGroup} .o-dropdown-item:eq(1)`);
    await expect.waitForSteps(["action_view_recordings", "doAction"]);
});

test("sidebar: open pinned channel", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await waitFor(".o-mail-Composer [o-we-hint-text='Message #General…']:count(1)");
    await mailContains(".o-mail-DiscussContent-threadName", { value: "General" });
});

test("sidebar: open channel and leave it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    onRpc("discuss.channel", "action_unfollow", ({ args }) => {
        expect.step("action_unfollow");
        expect(args[0]).toBe(channelId);
    });
    setupChatHub({ opened: [channelId] });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await mailContains(".o-mail-DiscussContent-threadName", { value: "General" });
    await expect.waitForSteps([]);
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Leave Conversation')");
    await click(".o_dialog button:text('Leave Conversation')");
    await waitForNone(".o-mail-MessagingMenuItem:has(:text('General'))");
    await waitFor(".o-mail-DiscussContent:text(No conversation selected.):count(1)");
    await expect.waitForSteps(["action_unfollow"]);
});

test.tags("focus required");
test("chat - channel should count unread message", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["res.users"].create({ partner_id: partnerId, im_status: "offline" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ message_unread_counter: 1, partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss();
    await waitFor(
        ".o-mail-MessagingMenu-tab:has(:text('Chats')) .o-discuss-badge:text(1):count(1)"
    );
    await waitFor(".o-mail-NotificationItem:has(:text('Demo')) .o-discuss-badge:text(1):count(1)");
    await click(".o-mail-NotificationItem:has(:text('Demo'))");
    await waitFor(".o-mail-Message:count(1)");
    await waitForNone(".o-discuss-badge");
});

test.tags("focus required");
test("mark channel as seen on last message visible", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        channel_member_ids: [
            Command.create({ message_unread_counter: 1, partner_id: serverState.partnerId }),
        ],
    });
    pyEnv["mail.message"].create({
        body: "not empty",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-NotificationItem.o-interest:has(:text(test)):count(1)").click();
    await waitFor(".o-mail-Message:count(1)");
    await waitForNone(".o-mail-NotificationItem.o-interest:has(:text(test))");
});

test("sidebar: public channel rendering", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({
        name: "channel1",
        channel_type: "channel",
        group_public_id: false,
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await mailContains(".o-mail-MessagingMenuItem:has(:text('channel1'))", {
        contains: ["[data-icon='public']"],
    });
});

test("channel - avatar: should have correct avatar", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        avatar_cache_key: "notaDateCache",
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenuItem img:count(1)");
    await waitFor(
        `img[data-src='${getOrigin()}/web/image/discuss.channel/${channelId}/avatar_128?unique=notaDateCache']:count(1)`
    );
});

test("channel - avatar: should update avatar url from bus", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        avatar_cache_key: "notaDateCache",
        name: "test",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        `img[data-src='${getOrigin()}/web/image/discuss.channel/${channelId}/avatar_128?unique=notaDateCache']:count(2)`
    );
    await getService("orm").call("discuss.channel", "write", [
        [channelId],
        { image_128: "This field does not matter" },
    ]);
    const result = pyEnv["discuss.channel"].search_read([["id", "=", channelId]]);
    const newCacheKey = result[0]["avatar_cache_key"];
    await waitFor(
        `img[data-src='${getOrigin()}/web/image/discuss.channel/${channelId}/avatar_128?unique=${newCacheKey}']:count(3)`
    );
});

test("chat - avatar: should have correct avatar", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["res.users"].create({ partner_id: partnerId, im_status: "offline" });
    const partner = pyEnv["res.partner"].search_read([["id", "=", partnerId]])[0];
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss();
    await waitFor(".o-mail-MessagingMenuItem img:count(1)");
    await waitFor(
        `img[data-src='${getOrigin()}/web/image/res.partner/${partnerId}/avatar_128?unique=${
            deserializeDateTime(partner.write_date).ts
        }']:count(1)`
    );
});

test("chat should be sorted by last activity time", async () => {
    const pyEnv = await startServer();
    const [demo_id, yoshi_id] = pyEnv["res.partner"].create([{ name: "Demo" }, { name: "Yoshi" }]);
    pyEnv["res.users"].create([{ partner_id: demo_id }, { partner_id: yoshi_id }]);
    pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [
                Command.create({
                    last_interest_dt: "2000-01-01 10:00:00",
                    partner_id: serverState.partnerId,
                }),
                Command.create({ partner_id: demo_id }),
            ],
            channel_type: "chat",
        },
        {
            channel_member_ids: [
                Command.create({
                    last_interest_dt: "2000-02-01 10:00:00",
                    partner_id: serverState.partnerId,
                }),
                Command.create({ partner_id: yoshi_id }),
            ],
            channel_type: "chat",
        },
    ]);
    await start();
    await openDiscuss();
    await mailContains(".o-mail-MessagingMenuItem:has(:text('Yoshi'))", {
        before: [".o-mail-MessagingMenuItem:has(:text('Demo'))"],
    });
    await contains(".o-mail-NotificationItem:has(:text('Demo')):count(1)").click();
    // post a new message on the last channel
    await waitFor(".o-mail-Composer [o-we-hint-text='Message Demo…']:count(1)");
    await insertTextInComposer(".o-mail-Composer", "Blabla");
    await press("Enter");
    await waitFor(".o-mail-Message:has(:text('Blabla')):count(1)");
    await mailContains(".o-mail-MessagingMenuItem:has(:text('Demo'))", {
        before: [".o-mail-MessagingMenuItem:has(:text('Yoshi'))"],
    });
});

test("Can unpin chat channel", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ channel_type: "chat" });
    await start();
    await openDiscuss();
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Mitchell Admin')):count(1)");
    await click("[title='Chat Actions']");
    await click(".o-dropdown-item:text('Hide Until New Message')");
    await waitForNone(".o-mail-MessagingMenuItem:has(:text('Mitchell Admin'))");
});

test("No 'Hide Until New Message' on conversation with self in call", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Partner1" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["partner_id", "=", partnerId],
        ["channel_id", "=", channelId],
    ]);
    pyEnv["discuss.channel.rtc.session"].create({
        channel_id: channelId,
        channel_member_id: memberId,
    });
    await start();
    await openDiscuss(channelId);
    await click("button[title='Join Call']");
    await waitFor(".o-discuss-Call.o-selfInCall:count(1)");
    await click("[title='Chat Actions']");
    await waitFor(".o-dropdown-item:text('Invite People'):count(1)");
    await waitForNone(".o-dropdown-item:text('Hide Until New Message')");
    await click("button[title='Disconnect']");
    await waitForNone(".o-discuss-Call.o-selfInCall");
    await click("[title='Chat Actions']");
    await waitFor(".o-dropdown-item:text('Hide Until New Message'):count(1)");
});

test("sidebar opens the invitation of a channel in a dialog", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:text('Invite People')");
    await waitFor(".modal .o-discuss-ChannelActionDialog .modal-title:text('General'):count(1)");
    await waitFor(".modal .o-discuss-ChannelInvitation-search:count(1)");
    await click(".modal .btn-close");
    await waitForNone(".modal");
});

test("opening a hidden channel re-pins it", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create([
        {
            channel_type: "channel",
            name: "InitialChannel",
        },
        {
            channel_type: "channel",
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    unpin_dt: "2021-01-01 12:00:00",
                }),
            ],
            name: "General",
        },
    ]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenuItem:has(:text('InitialChannel')):count(1)");
    await waitForNone(".o-mail-MessagingMenuItem:has(:text('General'))");
    await triggerHotkey("control+k");
    await contains(".o-mail-DiscussCommand-nameContainer:text('General'):count(1)").click();
    await waitFor(".o-mail-MessagingMenuItem:has(:text('General')):count(1)");
});

test("Can leave channel", async () => {
    mockDate("2023-01-03 12:00:00");
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_type: "channel",
        channel_member_ids: [
            Command.create({
                partner_id: serverState.partnerId,
                last_interest_dt: "2021-01-03 12:00:00",
            }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-MessagingMenuItem:has(:text('General')):count(1)");
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Leave Conversation')");
    await click(".o_dialog button:text('Leave Conversation')");
    await waitForNone(".o-mail-MessagingMenuItem:has(:text('General'))");
});

test("sidebar: switching tab re-opens the last conversation of the tab", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["discuss.channel"].create([
        { name: "General" },
        { name: "Sales" },
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "chat",
        },
    ]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHAT);
    await waitFor(".o-mail-DiscussContent:text(No conversation selected.):count(1)");
    await click(".o-mail-NotificationItem:has(:text('Demo'))");
    await waitFor(".o-mail-DiscussContent-threadName:value(Demo):count(1)");
    await click(".o-mail-MessagingMenu-tab[data-id=channel]");
    await waitFor(".o-mail-DiscussContent:text(No conversation selected.):count(1)");
    await click(".o-mail-NotificationItem:has(:text('Sales'))");
    await waitFor(".o-mail-DiscussContent-threadName:value(Sales):count(1)");
    await click(".o-mail-MessagingMenu-tab[data-id=chat]");
    await waitFor(".o-mail-DiscussContent-threadName:value(Demo):count(1)");
    await click(".o-mail-MessagingMenu-tab[data-id=channel]");
    await waitFor(".o-mail-DiscussContent-threadName:value(Sales):count(1)");
});

test("Leaving channel does not open another conversation", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["discuss.channel"].create({ name: "Sales" });
    await start();
    await openDiscuss(channelId);
    await mailContains(".o-mail-DiscussContent-threadName", { value: "General" });
    await waitFor(
        ".o-mail-MessagingMenuItem:has(.o-mail-NotificationItem.o-active):has(:text('General')):count(1)"
    );
    await waitFor(".o-mail-NotificationItem.o-active:count(1)");
    await click(".o-mail-MessagingMenuItem:has(:text('General')) [title='Channel Actions']");
    await click(".o-dropdown-item:contains('Leave Conversation')");
    await click(".o_dialog button:text('Leave Conversation')");
    await waitForNone(".o-mail-MessagingMenuItem:has(:text('General'))");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Sales')):count(1)");
    await waitFor(".o-mail-DiscussContent:text(No conversation selected.):count(1)");
    await waitForNone(".o-mail-NotificationItem.o-active");
});

test("Do no channel_info after unpin", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    listenStoreFetch("discuss.channel");
    setupChatHub({ opened: [channelId] });
    await start();
    // ensure onRpc is at least set up properly (because then it is asserted negatively)
    await waitStoreFetch("discuss.channel");
    await openDiscuss(channelId);
    await click("[title='Chat Actions']");
    await click(".o-dropdown-item:contains('Hide Until New Message')");
    rpc("/mail/message/post", {
        thread_id: channelId,
        thread_model: "discuss.channel",
        post_data: {
            body: "Hello world",
            message_type: "comment",
        },
    });
    // weak test, no guarantee that we waited long enough for the potential rpc to be done
    await animationFrame();
    await waitStoreFetch();
});

test.tags("focus required");
test("Tab unread counter up to date after mention is marked as seen", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Chuck" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "group",
    });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        model: "discuss.channel",
        res_id: channelId,
        body: "@Mitchell Admin",
        needaction: true,
    });
    pyEnv["mail.notification"].create([
        {
            mail_message_id: messageId,
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
    ]);
    await start();
    await openDiscuss();
    await waitFor(".o-mail-MessagingMenuItem .o-discuss-badge:count(1)");
    await click(".o-mail-NotificationItem");
    await waitForNone(".o-mail-MessagingMenuItem .o-discuss-badge");
});

test("Unpinning channel closes its chat window", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "Sales" });
    await start();
    await openFormView("discuss.channel");
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem");
    await waitFor(".o-mail-ChatWindow-displayName:text('Sales'):count(1)");
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Leave Conversation')");
    await openFormView("discuss.channel");
    await waitForNone(".o-mail-ChatWindow-displayName:text('Sales')");
});

test.tags("focus required");
test("Update channel data via bus notification", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "Sales",
        channel_type: "channel",
        create_uid: serverState.userId,
    });
    const env1 = await start({ asTab: true });
    const env2 = await start({ asTab: true, waitUntilSubscribe: false });
    await openDiscuss(channelId, { target: env1 });
    await openDiscuss(channelId, { target: env2 });
    await waitFor(`${env1.selector} .o-mail-MessagingMenuItem:has(:text('Sales')):count(1)`);
    await insertText(`${env1.selector} .o-mail-DiscussContent-threadName`, "test");
    await triggerHotkey("Enter");
    await waitFor(`${env2.selector} .o-mail-MessagingMenuItem:has(:text('Salestest')):count(1)`);
});

test("Redirect to the thread containing the bookmark and highlight the message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        model: "discuss.channel",
        res_id: channelId,
        body: "<p>Hello there!!!</p>",
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await waitFor(".o-mail-Message:count(1)");
    await rightClick(".o-mail-Message");
    await click(".o-dropdown-item:contains('Bookmark')");
    await click(".o-mail-MessagingMenu-tab[data-id='bookmark']:has(.badge:text(1))");
    await waitFor(".o-mail-MessagingMenu-tab.active:has(:text('Bookmarks')):count(1)");
    await click(".o-mail-NotificationItem:has(:text('You: Hello there!!!'))");
    await waitFor(".o-mail-NotificationItem:has(:text('General')):count(1)");
    await waitFor(".o-mail-Message.o-highlighted:has(:text('Hello there!!!')):count(1)");
});

test("Sidebar channels show correct notification counter based on settings", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users.settings"].create({
        user_id: serverState.userId,
        channel_notifications: "all",
    });
    const partnerId = pyEnv["res.partner"].create({ name: "Chuck" });
    const mentionsChannelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
        name: "Mentions",
    });
    const regularChannelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
        name: "Regular",
    });
    const mentionMessageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        model: "discuss.channel",
        res_id: mentionsChannelId,
        body: "@Mitchell Admin",
        needaction: true,
    });
    pyEnv["mail.notification"].create([
        {
            mail_message_id: mentionMessageId,
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
    ]);
    pyEnv["mail.message"].create([
        {
            author_id: partnerId,
            model: "discuss.channel",
            res_id: mentionsChannelId,
            body: "test",
        },
        {
            author_id: partnerId,
            model: "discuss.channel",
            res_id: regularChannelId,
            body: "test",
        },
    ]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Mentions')) .badge:text('2'):count(1)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Regular')) .badge:text('1'):count(1)");
    rpc("/discuss/settings/custom_notifications", { custom_notifications: false }); // default: @mention only
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Mentions')) .badge:text('1'):count(1)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Regular')) .badge.o-empty:count(1)");
    rpc("/discuss/settings/custom_notifications", { custom_notifications: "no_notif" });
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Mentions')) .badge.o-empty:count(1)");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Regular')) .badge.o-empty:count(1)");
});

test("add and remove channel from favorites updates sidebar", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({
        name: "General",
        channel_type: "channel",
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click(
        ".o-mail-NotificationItem:has(:text('General')) .o-mail-MessagingMenu-actions button"
    );
    await click(".o-dropdown-item:contains('Add to Favorites')");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('General')) [data-icon='star']:count(1)");
    await click(
        ".o-mail-NotificationItem:has(:text('General')) .o-mail-MessagingMenu-actions button"
    );
    await click(".o-dropdown-item:contains('Remove from Favorites')");
    await waitForNone(".o-mail-MessagingMenuItem:has(:text('General')) [data-icon='star']");
});

test("Muted group chats show notification counter from mentions-only", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Chuck" });
    const [channelId_1, channelId_2] = pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "group",
            name: "Sales Team",
        },
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "group",
            name: "Development Team",
        },
    ]);
    const messageIds = pyEnv["mail.message"].create([
        {
            author_id: partnerId,
            model: "discuss.channel",
            res_id: channelId_2,
            body: "@Mitchell Admin",
            needaction: true,
        },
        {
            author_id: partnerId,
            model: "discuss.channel",
            res_id: channelId_1,
            body: "test",
        },
        {
            author_id: partnerId,
            model: "discuss.channel",
            res_id: channelId_2,
            body: "test",
        },
    ]);
    pyEnv["mail.notification"].create([
        {
            mail_message_id: messageIds[0],
            notification_type: "inbox",
            res_partner_id: serverState.partnerId,
        },
    ]);
    await start();
    await openDiscuss();
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Sales Team')) .badge:text('1'):count(1)");
    await waitFor(
        ".o-mail-MessagingMenuItem:has(:text('Development Team')) .badge:text('2'):count(1)"
    );
    rpc("/discuss/settings/mute", { minutes: -1, channel_id: channelId_1 });
    rpc("/discuss/settings/mute", { minutes: -1, channel_id: channelId_2 });
    await waitForNone(".o-mail-MessagingMenuItem:has(:text('Sales Team')) .badge");
    await waitFor(
        ".o-mail-MessagingMenuItem:has(:text('Development Team')) .badge:text('1'):count(1)"
    );
});

test("sidebar list hides and shows back", async () => {
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click("button[title='Collapse sidebar']");
    await waitFor(".o-mail-DiscussApp-sidebar.o-collapsed button[title='Expand sidebar']:count(1)");
    await click("button[title='Expand sidebar']");
    await waitFor(
        ".o-mail-DiscussApp-sidebar:not(.o-collapsed) button[title='Collapse sidebar']:count(1)"
    );
});

test("the sidebar toggle does not show the hidden sidebar list, unlike the tabs", async () => {
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await hover("button[title='Collapse sidebar']");
    await click("button[title='Collapse sidebar']");
    await waitFor(".o-mail-DiscussApp-sidebar.o-collapsed button[title='Expand sidebar']:count(1)");
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(".o-mail-MessagingMenu-container:not(.o-peek)").toHaveCount(1);
    expect(".o-mail-MessagingMenu-container.o-peek").toHaveCount(0);
    await hover(".o-mail-DiscussContent");
    await hover("button[title='Expand sidebar']");
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(".o-mail-MessagingMenu-container:not(.o-peek)").toHaveCount(1);
    expect(".o-mail-MessagingMenu-container.o-peek").toHaveCount(0);
    await hover(".o-mail-MessagingMenu-tab[data-id='channel']");
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-MessagingMenu-container.o-peek:count(1)");
});

test("hovering the tabs shows the hidden sidebar list until the pointer leaves", async () => {
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click("button[title='Collapse sidebar']");
    await waitFor(".o-mail-DiscussApp-sidebar.o-collapsed:count(1)");
    await hover(".o-mail-MessagingMenu-tab[data-id='channel']");
    await advanceTime(PEEK_DELAY);
    await waitFor(
        ".o-mail-DiscussApp-sidebar.o-collapsed .o-mail-MessagingMenu-container.o-peek:count(1)"
    );
    await hover(".o-mail-MessagingMenu .o-mail-SearchInput input");
    await hover(".o-mail-DiscussContent");
    await advanceTime(PEEK_CLOSE_DELAY);
    await waitFor(
        ".o-mail-DiscussApp-sidebar.o-collapsed .o-mail-MessagingMenu-container:not(.o-peek):count(1)"
    );
});

test("hovering the tab navigation around the tabs does not show the hidden sidebar list", async () => {
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click("button[title='Collapse sidebar']");
    await waitFor(".o-mail-DiscussApp-sidebar.o-collapsed:count(1)");
    await hover(".o-mail-MessagingMenu-navbar");
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(".o-mail-MessagingMenu-container:not(.o-peek)").toHaveCount(1);
    expect(".o-mail-MessagingMenu-container.o-peek").toHaveCount(0);
    await hover(".o-mail-MessagingMenu-tab[data-id='chat']");
    await hover(".o-mail-MessagingMenu-navbar");
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(".o-mail-MessagingMenu-container:not(.o-peek)").toHaveCount(1);
    expect(".o-mail-MessagingMenu-container.o-peek").toHaveCount(0);
    expect(".o-mail-MessagingMenu-tab[data-id='chat']:not(.o-peeked)").toHaveCount(1);
    expect(".o-mail-MessagingMenu-tab.o-peeked").toHaveCount(0);
    await hover(".o-mail-MessagingMenu-tab[data-id='chat']");
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-MessagingMenu-container.o-peek:count(1)");
});

test("shown sidebar list hides once the pointer is around the tabs, unless it reaches another tab", async () => {
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click("button[title='Collapse sidebar']");
    await waitFor(".o-mail-DiscussApp-sidebar.o-collapsed:count(1)");
    await hover(".o-mail-MessagingMenu-tab[data-id='chat']");
    await advanceTime(PEEK_DELAY);
    await waitFor(
        ".o-mail-MessagingMenu-container.o-peek .o-mail-MessagingMenu-tab.o-peeked[data-id='chat']:count(1)"
    );
    await hover(".o-mail-MessagingMenu-navbar");
    await hover(".o-mail-MessagingMenu-tab[data-id='channel']");
    await advanceTime(PEEK_CLOSE_DELAY);
    await waitFor(
        ".o-mail-MessagingMenu-container.o-peek .o-mail-MessagingMenu-tab[data-id='chat']:not(.o-peeked):count(1)"
    );
    expect(".o-mail-MessagingMenu-tab.o-peeked[data-id='channel']").toHaveCount(1);
    await hover(".o-mail-MessagingMenu-tab[data-id='chat']");
    await advanceTime(PEEK_TAB_DELAY);
    await waitFor(".o-mail-MessagingMenu-tab.o-peeked[data-id='chat']:count(1)");
    await hover(".o-mail-MessagingMenu-navbar");
    await advanceTime(PEEK_CLOSE_DELAY);
    await waitFor(
        ".o-mail-MessagingMenu-container:not(.o-peek) .o-mail-MessagingMenu-tab[data-id='chat']:not(.o-peeked):count(1)"
    );
    expect(".o-mail-MessagingMenu-container.o-peek").toHaveCount(0);
    expect(".o-mail-MessagingMenu-tab.o-peeked").toHaveCount(0);
});

test("shown sidebar list changes to a hovered tab once the pointer rests on it, not on each tab passed", async () => {
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click("button[title='Collapse sidebar']");
    await waitFor(".o-mail-DiscussApp-sidebar.o-collapsed:count(1)");
    await hover(".o-mail-MessagingMenu-tab[data-id='chat']");
    await advanceTime(PEEK_DELAY);
    await waitFor(
        ".o-mail-MessagingMenu-container.o-peek .o-mail-MessagingMenu-tab.o-peeked[data-id='chat']:count(1)"
    );
    freezeTime();
    await hover(".o-mail-MessagingMenu-tab[data-id='channel']");
    await hover(".o-mail-MessagingMenu-tab[data-id='meeting']");
    await advanceTime(PEEK_TAB_DELAY - 1);
    await animationFrame();
    expect(".o-mail-MessagingMenu-tab.o-peeked[data-id='chat']").toHaveCount(1);
    expect(".o-mail-MessagingMenu-tab.o-peeked").toHaveCount(1);
    await advanceTime(1);
    await waitFor(
        ".o-mail-MessagingMenu-container.o-peek .o-mail-MessagingMenu-tab.o-peeked[data-id='meeting']:count(1)"
    );
    expect(".o-mail-MessagingMenu-tab.o-peeked").toHaveCount(1);
});

test("shown sidebar list hides with the list of the hovered tab, not the one of the active tab", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const [channelId] = pyEnv["discuss.channel"].create([
        { name: "General", channel_type: "channel" },
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "chat",
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await click("button[title='Collapse sidebar']");
    await waitFor(".o-mail-DiscussApp-sidebar.o-collapsed:count(1)");
    await hover(".o-mail-MessagingMenu-tab[data-id='chat']");
    await advanceTime(PEEK_DELAY);
    await waitFor(
        ".o-mail-MessagingMenu-container.o-peek .o-mail-NotificationItem:has(:text('Demo')):count(1)"
    );
    await hover(".o-mail-DiscussContent");
    await advanceTime(PEEK_CLOSE_DELAY);
    await waitFor(".o-mail-MessagingMenu-container:not(.o-peek):count(1)");
    expect(".o-mail-MessagingMenu button[title='New channel']").toHaveCount(0);
    expect(".o-mail-MessagingMenu-tab.active[data-id='channel']").toHaveCount(1);
    expect(".o-mail-MessagingMenu-tab.o-peeked").toHaveCount(0);
    await hover(".o-mail-MessagingMenu-tab[data-id='channel']");
    await advanceTime(PEEK_DELAY);
    await waitFor(
        ".o-mail-MessagingMenu-container.o-peek .o-mail-NotificationItem:has(:text('General')):count(1)"
    );
    expect(".o-mail-MessagingMenu button[title='New channel']").toHaveCount(1);
    expect(".o-mail-NotificationItem:has(:text('Demo'))").toHaveCount(0);
});

test("shown sidebar list stays while the right-click menu of an item is open", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General", channel_type: "channel" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click("button[title='Collapse sidebar']");
    await waitFor(".o-mail-DiscussApp-sidebar.o-collapsed:count(1)");
    await hover(".o-mail-MessagingMenu-tab[data-id='channel']");
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-MessagingMenu-container.o-peek:count(1)");
    await rightClick(".o-mail-MessagingMenuItem:has(:text('General'))");
    await waitFor(".o-mail-MessagingMenuItem[data-right-clicking]:count(1)");
    await waitFor(".o-discuss-dropdownMenu:count(1)");
    await hover(".o-discuss-dropdownMenu");
    await hover(".o-mail-DiscussContent");
    await advanceTime(PEEK_CLOSE_DELAY);
    await waitFor(".o-mail-MessagingMenu-container.o-peek:count(1)");
    await waitFor(".o-discuss-dropdownMenu:count(1)");
    await click(".o-mail-DiscussContent");
    await waitForNone(".o-discuss-dropdownMenu");
    await waitFor(".o-mail-MessagingMenu-container:not(.o-peek):count(1)");
});

test("hovering a tab shows its list, the active tab staying the one of the conversation", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General", channel_type: "channel" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await click("button[title='Collapse sidebar']");
    await waitFor(".o-mail-DiscussApp-sidebar.o-collapsed:count(1)");
    await hover(".o-mail-MessagingMenu-tab[data-id='chat']");
    await advanceTime(PEEK_DELAY);
    await waitFor(
        ".o-mail-MessagingMenu-container.o-peek .o-mail-MessagingMenu-tab.o-peeked[data-id='chat']:count(1)"
    );
    await waitFor(".o-peek .o-mail-MessagingMenuItem:has(:text('Demo')):count(1)");
    expect(".o-peek .o-mail-MessagingMenuItem:has(:text('General'))").toHaveCount(0);
    await waitFor(".o-mail-MessagingMenu-tab.active[data-id='channel']:count(1)");
    await waitFor(".o-mail-DiscussContent-threadName:value(General):count(1)");
    await hover(".o-mail-DiscussContent");
    await advanceTime(PEEK_CLOSE_DELAY);
    await waitFor(
        ".o-mail-MessagingMenu-container:not(.o-peek) .o-mail-MessagingMenu-tab.active[data-id='channel']:count(1)"
    );
});

test("shown sidebar list stays while searching in it, until a conversation is opened from it and the pointer leaves, then shows again without the search", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General", channel_type: "channel" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click("button[title='Collapse sidebar']");
    await waitFor(".o-mail-DiscussApp-sidebar.o-collapsed:count(1)");
    await hover(".o-mail-MessagingMenu-tab[data-id='channel']");
    await advanceTime(PEEK_DELAY);
    await insertText(".o-mail-MessagingMenu .o-mail-SearchInput input", "Gen");
    await hover(".o-mail-DiscussContent");
    await advanceTime(PEEK_CLOSE_DELAY);
    await waitFor(".o-mail-MessagingMenu-container.o-peek:count(1)");
    await hover(".o-mail-NotificationItem:has(:text('General'))");
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await waitFor(".o-mail-DiscussContent-threadName:value(General):count(1)");
    await waitFor(".o-mail-MessagingMenu-container.o-peek:count(1)");
    await hover(".o-mail-DiscussContent");
    await advanceTime(PEEK_CLOSE_DELAY);
    await waitFor(".o-mail-MessagingMenu-container:not(.o-peek):count(1)");
    await hover(".o-mail-MessagingMenu-tab[data-id='channel']");
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-MessagingMenu-container.o-peek:count(1)");
    expect(".o-mail-MessagingMenu .o-mail-SearchInput input").toHaveValue("");
});

test("leaving the expanded sidebar keeps its search", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General", channel_type: "channel" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await hover(".o-mail-MessagingMenu .o-mail-SearchInput input");
    await insertText(".o-mail-MessagingMenu .o-mail-SearchInput input", "Gen");
    await waitFor(".o-mail-NotificationItem:has(:text('General')):count(1)");
    await hover(".o-mail-DiscussContent");
    await advanceTime(PEEK_CLOSE_DELAY);
    await animationFrame();
    expect(".o-mail-MessagingMenu .o-mail-SearchInput input").toHaveValue("Gen");
});

test("opening a conversation from the shown sidebar list without a mouse on it hides the list", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General", channel_type: "channel" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click("button[title='Collapse sidebar']");
    await waitFor(".o-mail-DiscussApp-sidebar.o-collapsed:count(1)");
    await click(".o-mail-MessagingMenu-tab[data-id='channel']");
    await waitFor(".o-mail-MessagingMenu-container.o-peek:count(1)");
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await waitFor(".o-mail-DiscussContent-threadName:value(General):count(1)");
    await waitFor(".o-mail-MessagingMenu-container:not(.o-peek):count(1)");
});

test("clicking a tab shows the hidden sidebar list of the tab, the conversation staying open", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General", channel_type: "channel" });
    await start();
    await openDiscuss(channelId);
    await click("button[title='Collapse sidebar']");
    await waitFor(".o-mail-DiscussApp-sidebar.o-collapsed:count(1)");
    await click(".o-mail-MessagingMenu-tab[data-id='chat']");
    await waitFor(
        ".o-mail-DiscussApp-sidebar.o-collapsed .o-mail-MessagingMenu-container.o-peek .o-mail-MessagingMenu-tab.o-peeked[data-id='chat']:count(1)"
    );
    await waitFor(".o-mail-MessagingMenu-tab.active[data-id='channel']:count(1)");
    await waitFor(".o-mail-DiscussContent-threadName:value(General):count(1)");
    await click(".o-mail-DiscussContent");
    await waitFor(
        ".o-mail-MessagingMenu-container:not(.o-peek) .o-mail-MessagingMenu-tab.active[data-id='channel']:count(1)"
    );
    await waitFor(".o-mail-DiscussContent-threadName:value(General):count(1)");
});

test("hidden sidebar list has no tab looking selected without a conversation", async () => {
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenu-tab.active[data-id='channel']:count(1)");
    await click("button[title='Collapse sidebar']");
    await waitFor(".o-mail-DiscussApp-sidebar.o-collapsed:count(1)");
    await waitForNone(".o-mail-MessagingMenu-tab.active");
    await click("button[title='Expand sidebar']");
    await waitFor(".o-mail-MessagingMenu-tab.active[data-id='channel']:count(1)");
});

test("hovering a conversation of the sidebar shows a preview of its last message", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "Hello!",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss();
    await hover(".o-mail-MessagingMenuItem:has(:text('Demo')) .o-mail-NotificationItem");
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-ThreadPreview:text('Demo Hello!'):count(1)");
    expect(".o-mail-ThreadPreview-description").toHaveCount(0);
    await leave();
    await waitForNone(".o-mail-ThreadPreview");
});

test("hovering the call participants of a conversation does not show its preview", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["discuss.channel.rtc.session"].create({
        channel_id: channelId,
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: pyEnv["res.partner"].create({ name: "Demo" }),
        }),
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await hover(
        ".o-mail-MessagingMenuItem:has(:text('General')) .o-mail-MessagingMenuCallParticipants"
    );
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(".o-mail-ThreadPreview").toHaveCount(0);
    await hover(".o-mail-MessagingMenuItem:has(:text('General')) .o-mail-NotificationItem");
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-ThreadPreview:count(1)");
});

test("clicking a conversation of the sidebar closes its preview and shows none while it is open", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await hover(".o-mail-MessagingMenuItem:has(:text('General')) .o-mail-NotificationItem");
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-ThreadPreview:count(1)");
    await click(".o-mail-MessagingMenuItem:has(:text('General')) .o-mail-NotificationItem");
    await waitFor(".o-mail-DiscussContent-threadName:value(General)");
    await waitForNone(".o-mail-ThreadPreview");
    await leave();
    await hover(".o-mail-MessagingMenuItem:has(:text('General')) .o-mail-NotificationItem");
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(".o-mail-ThreadPreview").toHaveCount(0);
});

test("hovering a conversation shows no preview while a menu of the sidebar is open", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create([{ name: "General" }, { name: "Sales" }]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-MessagingMenuItem:has(:text('General')) [title='Channel Actions']");
    await waitFor(".o-discuss-dropdownMenu:count(1)");
    await hover(".o-mail-MessagingMenuItem:has(:text('Sales')) .o-mail-NotificationItem");
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(".o-mail-ThreadPreview").toHaveCount(0);
    await press("Escape");
    await waitForNone(".o-discuss-dropdownMenu");
    await leave();
    await hover(".o-mail-MessagingMenuItem:has(:text('Sales')) .o-mail-NotificationItem");
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-ThreadPreview:count(1)");
});

test("tapping a conversation of the sidebar shows no preview", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    const channelItem = ".o-mail-MessagingMenuItem:has(:text('General')) .o-mail-NotificationItem";
    mockTouch(true);
    await hover(channelItem);
    // browsers follow a tap with compatibility mouse events
    await manuallyDispatchProgrammaticEvent(queryOne(channelItem), "mouseenter");
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(".o-mail-ThreadPreview").toHaveCount(0);
    mockTouch(false);
    await leave();
    await hover(channelItem);
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-ThreadPreview:count(1)");
});

test("preview of a conversation shows its whole name and its description", async () => {
    const pyEnv = await startServer();
    const name = "Customer support for the delivery of the spring collection";
    pyEnv["discuss.channel"].create({ description: "Delays and returns", name });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await hover(`.o-mail-MessagingMenuItem:has(:text('${name}')) .o-mail-NotificationItem`);
    await advanceTime(PEEK_DELAY);
    await waitFor(`.o-mail-ThreadPreview-name:text('${name}'):count(1)`);
    expect(".o-mail-ThreadPreview-description:text('Delays and returns')").toHaveCount(1);
    expect(
        ".o-mail-ThreadPreview[data-tail-side='left'] .o-mail-ThreadPreview-tail:visible"
    ).toHaveCount(1);
    const nameEl = queryOne(".o-mail-ThreadPreview-name");
    expect(nameEl.scrollWidth).toBe(nameEl.clientWidth);
});

test("a conversation moving under a still pointer shows no preview", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    const channelItem = ".o-mail-MessagingMenuItem:has(:text('General')) .o-mail-NotificationItem";
    await waitFor(`${channelItem}:count(1)`);
    // a list reordered under a still pointer fires the enter events, but no move
    await manuallyDispatchProgrammaticEvent(queryOne(channelItem), "pointerenter");
    await manuallyDispatchProgrammaticEvent(queryOne(channelItem), "mouseenter");
    await advanceTime(PEEK_DELAY);
    await animationFrame();
    expect(channelItem).toHaveCount(1);
    expect(".o-mail-ThreadPreview").toHaveCount(0);
    await hover(channelItem);
    await advanceTime(PEEK_DELAY);
    await waitFor(".o-mail-ThreadPreview:count(1)");
});
