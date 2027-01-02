import {
    mailCanAddMessageReactionMobile,
    mailCanCopyTextToClipboardMobile,
} from "@mail/../tests/mail_shared_tests";
import {
    SIZES,
    MENU_ACTIVE_IDS,
    actionPanel,
    assertChatHub,
    contains as mailContains,
    defineMailModels,
    openDiscuss,
    openFormView,
    openListView,
    openMessagingMenu,
    patchUiSize,
    setupChatHub,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { insertTextInComposer } from "@mail/../tests/mail_test_helpers_composer";
import { LONG_PRESS_DELAY } from "@mail/utils/common/hooks";
import { describe, expect, test } from "@odoo/hoot";
import {
    advanceTime,
    animationFrame,
    pointerDown,
    press,
    queryAllRects,
    waitFor,
    waitForNone,
} from "@odoo/hoot-dom";
import { mockTouch, mockUserAgent } from "@odoo/hoot-mock";

import { location } from "@web/core/browser/browser";
import { Command, contains, serverState } from "@web/../tests/web_test_helpers";

describe.current.tags("mobile");
defineMailModels();

test("can leave channel in mobile", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-ChatWindow-moreActions:text('General'):count(1)").click();
    await waitFor(".o-dropdown-item:text('Leave Conversation'):count(1)");
});

test("going back from a chat opened in the systray shows the record underneath", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Lead customer" });
    const [, salesId] = pyEnv["discuss.channel"].create([{ name: "General" }, { name: "Sales" }]);
    setupChatHub({ folded: [salesId] });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openFormView("res.partner", partnerId);
    await waitFor(".o-mail-ChatBubble:count(1)");
    expect(".o-mail-ChatBubble[name='Sales']").toHaveCount(1);
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenu:count(1)");
    await contains(".o-mail-NotificationItem:has(:text('General')):count(1)").click();
    await waitFor(".o-mail-ChatWindow:count(1)");
    await waitForNone(".o-mail-MessagingMenu");
    await contains(".o-mail-ChatWindow-header [title='Back']:count(1)").click();
    await waitForNone(".o-mail-ChatWindow");
    await animationFrame();
    expect(".o-mail-MessagingMenu").toHaveCount(0);
    expect(".o-mail-ChatBubble").toHaveCount(1);
    expect(".o-mail-ChatBubble[name='Sales']").toHaveCount(1);
    expect(".o_form_view").toHaveCount(1);
    assertChatHub({ folded: [salesId] });
});

test("an open panel closes with an arrow while the header goes back with a chevron", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-ChatWindow-moreActions:text('General'):count(1)").click();
    await contains(".o-dropdown-item:text('Members'):count(1)").click();
    await waitFor(`${actionPanel("Members")}:count(1)`);
    expect(".o-mail-ChatWindow-header [title='Back'] [data-icon='arrow_back_ios_new']").toHaveCount(
        1
    );
    expect(`${actionPanel("Members")} .o-mail-ActionPanel-headerRow button`).toHaveCount(1);
    expect(`${actionPanel("Members")} .o-mail-ActionPanel-headerRow button`).toHaveAttribute(
        "title",
        "Close panel"
    );
    await contains(`${actionPanel("Members")} [data-icon='west']:count(1)`).click();
    await waitForNone(actionPanel("Members"));
    await waitFor(".o-mail-ChatWindow .o-mail-Thread:count(1)");
    await contains(".o-mail-ChatWindow-moreActions:text('General'):count(1)").click();
    await contains(".o-dropdown-item:text('Members'):count(1)").click();
    await waitFor(`${actionPanel("Members")}:count(1)`);
    await contains(".o-mail-ChatWindow-header [title='Back']:count(1)").click();
    await waitForNone(".o-mail-ChatWindow");
});

test("going back from a thread shows the channel it was opened from", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const subChannelId = pyEnv["discuss.channel"].create({
        name: "Moving boxes",
        parent_channel_id: channelId,
    });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-ChatWindow-moreActions:text('General'):count(1)").click();
    await contains(".o-dropdown-item:text('Threads'):count(1)").click();
    await contains(".o-mail-SubChannelPreview:has(:text('Moving boxes')):count(1)").click();
    await waitFor(".o-mail-ChatWindow-displayName:text('Moving boxes'):count(1)");
    assertChatHub({ opened: [subChannelId], folded: [channelId] });
    await contains(".o-mail-ChatWindow-header [title='Back']:count(1)").click();
    await waitFor(".o-mail-ChatWindow-displayName:text('General'):count(1)");
    assertChatHub({ opened: [channelId] });
    await contains(".o-mail-ChatWindow-header [title='Back']:count(1)").click();
    await waitForNone(".o-mail-ChatWindow");
    assertChatHub({});
});

test("going back from a thread does not open its channel when it was folded", async () => {
    const pyEnv = await startServer();
    const customerId = pyEnv["res.partner"].create({ name: "Lead customer" });
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["discuss.channel"].create({ name: "Moving boxes", parent_channel_id: channelId });
    setupChatHub({ folded: [channelId] });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openFormView("res.partner", customerId);
    await waitFor(".o-mail-ChatBubble[name='General']:count(1)");
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-NotificationItem:has(:text('Moving boxes')):count(1)").click();
    await waitFor(".o-mail-ChatWindow-displayName:text('Moving boxes'):count(1)");
    await contains(".o-mail-ChatWindow-header [title='Back']:count(1)").click();
    await waitForNone(".o-mail-ChatWindow");
    await animationFrame();
    expect(".o-mail-ChatWindow").toHaveCount(0);
    expect(".o-mail-ChatBubble[name='General']").toHaveCount(1);
    expect(".o_form_view").toHaveCount(1);
    assertChatHub({ folded: [channelId] });
});

test("going back unwinds chat windows in the order they covered each other", async () => {
    const pyEnv = await startServer();
    const customerId = pyEnv["res.partner"].create({ name: "Lead customer" });
    const demoPartnerId = pyEnv["res.partner"].create({ name: "Marc Demo" });
    pyEnv["res.users"].create({ partner_id: demoPartnerId });
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const subChannelId = pyEnv["discuss.channel"].create({
        name: "Moving boxes",
        parent_channel_id: channelId,
    });
    pyEnv["mail.message"].create({
        author_id: demoPartnerId,
        body: "We need about 40 boxes.",
        message_type: "comment",
        model: "discuss.channel",
        res_id: subChannelId,
    });
    setupChatHub({ opened: [channelId] });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openFormView("res.partner", customerId);
    await contains(".o-mail-ChatWindow-moreActions:text('General'):count(1)").click();
    await contains(".o-dropdown-item:text('Threads'):count(1)").click();
    await contains(".o-mail-SubChannelPreview:has(:text('Moving boxes')):count(1)").click();
    await waitFor(".o-mail-ChatWindow-displayName:text('Moving boxes'):count(1)");
    await contains(".o-mail-Message-avatar:count(1)").click();
    await contains(".o_avatar_card button:text('Send message'):count(1)").click();
    await waitFor(".o-mail-ChatWindow-displayName:text('Marc Demo'):count(1)");
    await contains(".o-mail-ChatWindow-header [title='Back']:count(1)").click();
    await waitFor(".o-mail-ChatWindow-displayName:text('Moving boxes'):count(1)");
    assertChatHub({ opened: [subChannelId], folded: [channelId] });
    await contains(".o-mail-ChatWindow-header [title='Back']:count(1)").click();
    await waitFor(".o-mail-ChatWindow-displayName:text('General'):count(1)");
    assertChatHub({ opened: [channelId] });
    await contains(".o-mail-ChatWindow-header [title='Back']:count(1)").click();
    await waitForNone(".o-mail-ChatWindow");
    expect(".o_form_view").toHaveCount(1);
    assertChatHub({});
});

test("calls are in the header of the chat window rather than in its menu", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Marc Demo" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-ChatWindow-header .o-mail-ActionList-button:count(2)");
    expect(".o-mail-ChatWindow-header .o-mail-ActionList-button:eq(0)").toHaveAttribute(
        "title",
        "Start Video Call"
    );
    expect(".o-mail-ChatWindow-header .o-mail-ActionList-button:eq(1)").toHaveAttribute(
        "title",
        "Start Call"
    );
    await contains(".o-mail-ChatWindow-moreActions:count(1)").click();
    await waitFor(".o-dropdown-item:count(9)");
    expect(".o-dropdown-item:text('Attachments')").toHaveCount(1);
    expect(".o-dropdown-item:text('Pinned Messages')").toHaveCount(1);
    expect(".o-dropdown-item:text('Search Messages')").toHaveCount(1);
    expect(".o-dropdown-item:text('Invite People')").toHaveCount(1);
    expect(".o-dropdown-item:text('Add to Favorites')").toHaveCount(1);
    expect(".o-dropdown-item:text('Voice & Video Settings')").toHaveCount(1);
    expect(".o-dropdown-item:text('Mute Conversation')").toHaveCount(1);
    expect(".o-dropdown-item:text('View Recordings')").toHaveCount(1);
    expect(".o-dropdown-item:text('Hide Until New Message')").toHaveCount(1);
});

test("enter key should create a newline in composer", async () => {
    mockUserAgent("android");
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "Test\n");
    await press("Enter");
    await insertTextInComposer(".o-mail-Composer", "Other");
    await contains("[data-icon='send']:count(1)").click();
    await mailContains(".o-mail-Message-body:has(br)", { textContent: "TestOther" });
});

test("can add message reaction (mobile)", mailCanAddMessageReactionMobile);

test("can copy text to clipboard (mobile)", mailCanCopyTextToClipboardMobile);

test("Can edit message comment in chatter (mobile)", async () => {
    mockTouch(true);
    mockUserAgent("android");
    patchUiSize({ size: SIZES.SM });
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "TestPartner" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "original message",
        message_type: "comment",
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await waitFor(".o-mail-Message:has(:text('original message')):count(1)");
    await pointerDown(".o-mail-Message", { contains: "original message" });
    await advanceTime(LONG_PRESS_DELAY);
    await contains("button:text('Edit'):count(1)").click();
    await contains("button:text('Discard editing'):count(1)").click();
    await waitFor(".o-mail-Message:has(:text('original message')):count(1)");
    await pointerDown(".o-mail-Message", { contains: "original message" });
    await advanceTime(LONG_PRESS_DELAY);
    await contains("button:text('Edit'):count(1)").click();
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", "edited message", {
        replace: true,
    });
    await contains("button[title='Save editing']:count(1)").click();
    await waitFor(".o-mail-Message:has(:text('edited message (edited)')):count(1)");
});

test("Don't show chat hub in discuss app on mobile", async () => {
    mockTouch(true);
    mockUserAgent("android");
    patchUiSize({ size: SIZES.SM });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    setupChatHub({ folded: [channelId] });
    await start();
    await waitFor(".o-mail-ChatBubble:count(1)");
    await openDiscuss();
    await waitForNone(".o-mail-ChatBubble");
});

test("click on an odoo link should fold the chat window (mobile)", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({});
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", `http://${location.host}/odoo.com`);
    await contains(".o-mail-Composer button[title='Send']:count(1)").click();
    await waitFor(".o-mail-ChatWindow:count(1)");
    await contains(
        `.o-mail-Message-richBody a[href="http://${location.host}/odoo.com"]:count(1)`
    ).click();
    await waitForNone(".o-mail-ChatWindow");
    await waitForNone(".o-mail-ChatBubble");
    await openListView("discuss.channel", { res_id: channelId });
    await waitFor(".o-mail-ChatBubble:count(1)");
    assertChatHub({ folded: [channelId] });
});

test("click on a record link should fold the chat window (mobile)", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Lead customer" });
    const channelId = pyEnv["discuss.channel"].create({});
    pyEnv["mail.message"].create({
        body: `<a href="#" data-oe-model="res.partner" data-oe-id="${partnerId}">Lead customer</a>`,
        model: "discuss.channel",
        res_id: channelId,
    });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-ChatWindow:count(1)");
    await contains("a[data-oe-model='res.partner']:count(1)").click();
    await waitFor(".o_form_view:count(1)");
    await waitForNone(".o-mail-ChatWindow");
});

test("click on a pin notification link highlights the message without folding the chat window (mobile)", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({});
    const messageId = pyEnv["mail.message"].create({
        body: "Pin me",
        model: "discuss.channel",
        res_id: channelId,
    });
    await pyEnv["discuss.channel"].set_message_pin(channelId, messageId, true);
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-ChatWindow:count(1)");
    await contains("a[data-oe-type='highlight']:count(1)").click();
    await waitFor(".o-mail-Message.o-highlighted .o-mail-Message-content:text(Pin me):count(1)");
    await waitFor(".o-mail-ChatWindow:count(1)");
});

test("activity mark done popover buttons do not overlap (mobile)", async () => {
    await patchUiSize({ width: 300 });
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    pyEnv["mail.activity"].create({
        can_write: true,
        res_id: partnerId,
        res_model: "res.partner",
    });
    await start();
    await openFormView("res.partner", partnerId);
    await contains(".o-mail-Activity-markDone.btn:text('Done'):count(1)").click();
    await waitFor(".o-mail-ActivityMarkAsDone button:count(2)");
    await waitFor(
        ".o-mail-ActivityMarkAsDone button[aria-label='Done and Schedule Next']:count(1)"
    );
    await waitFor(".o-mail-ActivityMarkAsDone button[aria-label='Done']:count(1)");
    const rects = queryAllRects(".o-mail-ActivityMarkAsDone button");
    for (let i = 1; i < rects.length; i++) {
        if (Math.round(rects[i].top) === Math.round(rects[i - 1].top)) {
            expect(rects[i].left).toBeGreaterThan(rects[i - 1].right);
        } else {
            expect(rects[i].left).toBe(rects[0].left);
            expect(rects[i].top).toBeGreaterThan(rects[i - 1].bottom);
        }
    }
});
