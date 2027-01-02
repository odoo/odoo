import { defineLivechatModels } from "@im_livechat/../tests/livechat_test_helpers";
import { BrowsingHistoryPlugin } from "@im_livechat/core/web/browsing_history_plugin";
import {
    actionPanel,
    click,
    contains,
    insertText,
    openDiscuss,
    start,
    startServer,
    MENU_ACTIVE_IDS,
} from "@mail/../tests/mail_test_helpers";
import { withGuest } from "@mail/../tests/mock_server/mail_mock_server";
import { advanceTime, describe, expect, mockDate, press, test } from "@odoo/hoot";
import { queryOne, waitFor, waitForNone } from "@odoo/hoot-dom";
import { Command, mockService, onRpc, serverState } from "@web/../tests/web_test_helpers";
import { serializeDate, today } from "@web/core/l10n/dates";
import { rpc } from "@web/core/network/rpc";
import { getOrigin } from "@web/core/utils/urls";

describe.current.tags("desktop");
defineLivechatModels();

test("livechat note is loaded when opening the channel info list", async () => {
    const pyEnv = await startServer();
    const userId = pyEnv["res.users"].create({ name: "James" });
    pyEnv["res.partner"].create({
        name: "James",
        user_ids: [userId],
    });
    const countryId = pyEnv["res.country"].create({ code: "be", name: "Belgium" });
    const guestId = pyEnv["mail.guest"].create({
        name: "Visitor #20",
    });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        country_id: countryId,
        channel_type: "livechat",
        livechat_note: "<p>Initial note<br/>Second line</p>",
    });
    await start();
    await openDiscuss(channelId);
    await contains(`${actionPanel("Information")} textarea`, {
        value: "Initial note\nSecond line",
    });
});

test("chatbot answers are listed in channel info list", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor #20" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
    });
    const selectionStepId = pyEnv["chatbot.script.step"].create({
        step_type: "question_selection",
    });
    const emailStepId = pyEnv["chatbot.script.step"].create({ step_type: "question_email" });
    const answerId = pyEnv["chatbot.script.answer"].create({ name: "I have a technical issue" });
    pyEnv["chatbot.message"].create([
        {
            discuss_channel_id: channelId,
            script_step_id: selectionStepId,
            user_script_answer_id: answerId,
        },
        {
            discuss_channel_id: channelId,
            script_step_id: emailStepId,
            user_raw_answer: "<p>test@example.com</p>",
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await waitFor("h6:text('Chatbot answers'):count(1)");
    await waitFor(
        ".o-livechat-ChannelInfoList-chatbotAnswer:text('I have a technical issue'):count(1)"
    );
    await waitFor(".o-livechat-ChannelInfoList-chatbotAnswer:text('test@example.com'):count(1)");
});

test("free input chatbot answer is rendered as plain text", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor #20" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
    });
    const stepId = pyEnv["chatbot.script.step"].create({ step_type: "free_input_single" });
    pyEnv["chatbot.message"].create({
        discuss_channel_id: channelId,
        script_step_id: stepId,
        user_raw_answer: "<p>Ticket 344</p>",
    });
    await start();
    await openDiscuss(channelId);
    // markup would add a block element, breaking centering with the icon and truncation
    await waitFor(
        ".o-livechat-ChannelInfoList-chatbotAnswer:text('Ticket 344'):not(:has(*)):count(1)"
    );
});

test("shows country and language in channel info list", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Batman" });
    const countryId = pyEnv["res.country"].create({ code: "go", name: "Gotham" });
    const languageId = pyEnv["res.lang"].create({ code: "gu_IN", name: "Gujarati" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ partner_id: partnerId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
        country_id: countryId,
        livechat_lang_id: languageId,
    });
    await start();
    await openDiscuss(channelId);
    await contains("h6", { text: "Country & Language" });
    await contains("span[title='Language']", { text: "Gujarati" });
    const [country] = pyEnv["res.country"].search_read([["id", "=", countryId]]);
    await waitFor(
        `.o_country_flag[data-src*='/country_flags/${country.code.toLowerCase()}.png']:count(1)`
    );
});

test("editing livechat note and visitor language is synced between tabs", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: [serverState.groupLivechatId],
    });
    const userId = pyEnv["res.users"].create({ name: "James" });
    pyEnv["res.partner"].create({
        name: "James",
        user_ids: [userId],
    });
    const countryId = pyEnv["res.country"].create({ code: "be", name: "Belgium" });
    const guestId = pyEnv["mail.guest"].create({
        name: "Visitor #20",
    });
    const [englishId] = pyEnv["res.lang"].create([
        { active: true, code: "en_US", name: "English (US)" },
        { active: false, code: "fr_FR", name: "French" },
    ]);
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        country_id: countryId,
        channel_type: "livechat",
        livechat_lang_id: englishId,
        livechat_note: "<p>Initial note</p>",
    });
    const tab1 = await start({ asTab: true });
    const tab2 = await start({ asTab: true, waitUntilSubscribe: false });
    await openDiscuss(channelId, { target: tab1 });
    await openDiscuss(channelId, { target: tab2 });
    await contains(`${tab1.selector} ${actionPanel("Information")} textarea`, {
        value: "Initial note",
    });
    await contains(`${tab2.selector} ${actionPanel("Information")} textarea`, {
        value: "Initial note",
    });
    await insertText(`${tab1.selector} ${actionPanel("Information")} textarea`, "Updated note", {
        replace: true,
    });
    queryOne(`${tab1.selector} ${actionPanel("Information")} textarea`).blur(); // Trigger the blur event to save the note
    await contains(`${tab2.selector} ${actionPanel("Information")} textarea`, {
        value: "Updated note",
    }); // Note should be synced with bus
    const langInput = `${actionPanel("Information")} .o-livechat-ChannelInfoList-lang input`;
    await waitFor(`${tab1.selector} ${langInput}:value(English (US))`);
    await waitFor(`${tab2.selector} ${langInput}:value(English (US))`);
    await click(`${tab1.selector} ${langInput}`);
    await click(".o_select_menu_item:text('French')");
    await waitFor(`${tab2.selector} ${langInput}:value(French)`);
});

test("shows live chat status in discuss sidebar", async () => {
    const pyEnv = await startServer();
    const userId = pyEnv["res.users"].create({ name: "James" });
    pyEnv["res.partner"].create({
        name: "James",
        user_ids: [userId],
    });
    const countryId = pyEnv["res.country"].create({ code: "be", name: "Belgium" });
    const guestId = pyEnv["mail.guest"].create({
        name: "Visitor #20",
    });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        country_id: countryId,
        channel_type: "livechat",
        livechat_status: "in_progress",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Information")} button.active:text('In progress'):count(1)`);
    await click(`${actionPanel("Information")} button`, { text: "Looking for help" });
    await contains(`${actionPanel("Information")} button.active`, { text: "Looking for help" });
    await waitFor(
        ".o-mail-MessagingMenuItem:has(:text('Visitor #20')) [title='Looking for help']:count(1)"
    );
});

test("editing livechat status is synced between tabs", async () => {
    const pyEnv = await startServer();
    const userId = pyEnv["res.users"].create({ name: "James" });
    pyEnv["res.partner"].create({
        name: "James",
        user_ids: [userId],
    });
    const countryId = pyEnv["res.country"].create({ code: "be", name: "Belgium" });
    const guestId = pyEnv["mail.guest"].create({
        name: "Visitor #20",
    });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        country_id: countryId,
        channel_type: "livechat",
        livechat_status: "in_progress",
    });
    const tab1 = await start({ asTab: true });
    const tab2 = await start({ asTab: true, waitUntilSubscribe: false });
    await openDiscuss(channelId, { target: tab1 });
    await openDiscuss(channelId, { target: tab2 });
    await contains(`${tab1.selector} ${actionPanel("Information")} button.active`, {
        text: "In progress",
    });
    await contains(`${tab2.selector} ${actionPanel("Information")} button.active`, {
        text: "In progress",
    });
    await click(`${tab1.selector} ${actionPanel("Information")} button`, {
        text: "Looking for help",
    });
    await contains(`${tab1.selector} ${actionPanel("Information")} button.active`, {
        text: "Looking for help",
    });
    await contains(`${tab2.selector} ${actionPanel("Information")} button.active`, {
        text: "Looking for help",
    }); // Status should be synced with bus
});

test("Manage expertises from channel info list", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write([serverState.userId], {
        group_ids: [serverState.groupLivechatManagerId, serverState.groupLivechatId],
    });
    const userId = pyEnv["res.users"].create({ name: "James" });
    pyEnv["res.partner"].create({ name: "James", user_ids: [userId] });
    const countryId = pyEnv["res.country"].create({ code: "be", name: "Belgium" });
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor #20" });
    const expertiseIds = pyEnv["im_livechat.expertise"].create([{ name: "pricing" }]);
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        country_id: countryId,
        channel_type: "livechat",
        livechat_expertise_ids: expertiseIds,
    });
    await start();
    await openDiscuss(channelId);
    await contains(`${actionPanel("Information")} .o_tag`, { text: "pricing" });
    await insertText(".o-livechat-ExpertiseTagsAutocomplete input", "events");
    await click("a", { text: 'Create "events"' });
    await contains(`${actionPanel("Information")} .o_tag`, { text: "events" });
    await click(".o-livechat-ExpertiseTagsAutocomplete input");
    await press("Backspace");
    await contains(`${actionPanel("Information")} .o_tag`, { text: "events", count: 0 });
    await press("Backspace");
    await contains(`${actionPanel("Information")} .o_tag`, { text: "pricing", count: 0 });
    await waitFor(
        ".o-livechat-ExpertiseTagsAutocomplete input[placeholder='Add expertise']:count(1)"
    );
    await click("a", { text: "events" });
    await contains(`${actionPanel("Information")} .o_tag`, { text: "events" });
});

test("Can download transcript from channel info panel", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor #20" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
        livechat_end_dt: serializeDate(today().plus({ days: -1 })),
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        `a[href='${getOrigin()}/im_livechat/download_transcript/${channelId}']:text(Download):count(1)`
    );
    await waitFor(
        ".o-livechat-BrowsingHistory div:text('Recent page views are unavailable after the conversation has ended.')"
    );
});

test("Disable actions for non-livechat users", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor #20" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
        livechat_status: "in_progress",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-livechat-LivechatStatusSelection button:text(In progress):disabled");
    await waitFor(".o-livechat-LivechatStatusSelection button:text(Looking for help):disabled");
    await waitFor("textarea[placeholder='Add your notes here...']:disabled");
    await waitFor(".o-livechat-ExpertiseTagsAutocomplete.o-disabled");
    await waitForNone(".o-livechat-BrowsingHistory");
});

test("info panel toggle state persists across chats", async () => {
    const pyEnv = await startServer();
    const [guestId1, guestId2] = pyEnv["mail.guest"].create([
        { name: "Visitor 1" },
        { name: "Visitor 2" },
    ]);
    pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    livechat_member_type: "agent",
                }),
                Command.create({ guest_id: guestId1, livechat_member_type: "visitor" }),
            ],
            channel_type: "livechat",
        },
        {
            channel_member_ids: [
                Command.create({
                    partner_id: serverState.partnerId,
                    livechat_member_type: "agent",
                }),
                Command.create({ guest_id: guestId2, livechat_member_type: "visitor" }),
            ],
            channel_type: "livechat",
        },
    ]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.LIVECHAT);
    await click(".o-mail-NotificationItem:has(:text('Visitor 1'))");
    await waitFor(`${actionPanel("Information")}:count(1)`);
    await click("button[name='livechat-info']");
    await waitForNone(actionPanel("Information"));
    await click(".o-mail-NotificationItem:has(:text('Visitor 2'))");
    await waitFor(".o-mail-DiscussContent-threadName[title='Visitor 2']:count(1)");
    await waitForNone(actionPanel("Information"));
    await click("button[name='livechat-info']");
    await waitFor(`${actionPanel("Information")}:count(1)`);
    await click(".o-mail-NotificationItem:has(:text('Visitor 1'))");
    await waitFor(".o-mail-DiscussContent-threadName[title='Visitor 1']:count(1)");
    await waitFor(`${actionPanel("Information")}:count(1)`);
});

test("auto-open of livechat info & members panels should combine", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor" });
    pyEnv["discuss.channel"].create([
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
            channel_type: "channel",
            name: "General",
        },
    ]);
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await waitFor(`${actionPanel("Members")}:count(1)`);
    await click(".o-mail-MessagingMenu-tab[data-id='livechat']");
    await click(".o-mail-NotificationItem:has(:text('Visitor'))");
    await waitForNone(actionPanel("Members"));
    await waitFor(`${actionPanel("Information")}:count(1)`);
    await click("button[name='livechat-info']");
    await waitForNone(actionPanel("Information"));
    await waitForNone(actionPanel("Members"));
    await click(".o-mail-MessagingMenu-tab[data-id='channel']");
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await waitFor(`${actionPanel("Members")}:count(1)`);
    await waitForNone(actionPanel("Information"));
    await click("button[name='member-list']");
    await waitForNone(actionPanel("Members"));
    await waitForNone(actionPanel("Information"));
    await click(".o-mail-MessagingMenu-tab[data-id='livechat']");
    await click(".o-mail-NotificationItem:has(:text('Visitor'))");
    await click("button[name='livechat-info']");
    await waitFor(`${actionPanel("Information")}:count(1)`);
    await waitForNone(actionPanel("Members"));
    await click("button[name='member-list']");
    await waitFor(`${actionPanel("Members")}:count(1)`);
    await waitForNone(actionPanel("Information"));
    await click(".o-mail-MessagingMenu-tab[data-id='channel']");
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await waitFor(`${actionPanel("Members")}:count(1)`);
    await waitForNone(actionPanel("Information"));
});

test("Show recent conversations in channel info list", async () => {
    mockDate("2026-01-04 12:00:00");
    const pyEnv = await startServer();
    const customerPartnerId = pyEnv["res.partner"].create({
        name: "Batman",
        user_ids: [pyEnv["res.users"].create({ name: "Batman" })],
    });
    const channelIds = pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [],
            channel_type: "livechat",
            description: "3: same interest older id",
            livechat_status: "in_progress",
            last_interest_dt: "2026-01-02 00:00:00",
        },
        {
            channel_member_ids: [],
            channel_type: "livechat",
            description: "2: same interest newer id",
            livechat_status: "in_progress",
            last_interest_dt: "2026-01-02 00:00:00",
        },
        {
            channel_member_ids: [],
            channel_type: "livechat",
            description: "1: newest ongoing",
            livechat_status: "in_progress",
            last_interest_dt: "2026-01-03 00:00:00",
        },
        {
            channel_member_ids: [],
            channel_type: "livechat",
            description: "4: oldest ongoing",
            livechat_status: "in_progress",
            last_interest_dt: "2026-01-01 00:00:00",
        },
        {
            channel_member_ids: [],
            channel_type: "livechat",
            description: "5: newest closed",
            livechat_end_dt: "2026-01-03 00:00:00",
            last_interest_dt: "2026-01-03 00:00:00",
        },
        {
            channel_member_ids: [],
            channel_type: "livechat",
            description: "6: oldest closed",
            livechat_end_dt: "2026-01-01 00:00:00",
            last_interest_dt: "2026-01-01 00:00:00",
        },
        {
            channel_member_ids: [],
            channel_type: "livechat",
            livechat_status: "in_progress",
            last_interest_dt: "2026-01-01 00:00:00",
        },
    ]);
    pyEnv["discuss.channel.member"].create(
        channelIds.map((c) => ({
            channel_id: c,
            livechat_member_type: "visitor",
            partner_id: customerPartnerId,
        }))
    );
    const recentChannelsAction = {
        type: "ir.actions.act_window",
        name: "Recent conversations",
        res_model: "discuss.channel",
        views: [[false, "list"]],
    };
    onRpc("discuss.channel", "action_recent_channels", ({ args }) => {
        expect(args).toEqual([channelIds.at(-1)]);
        expect.step("action_recent_channels");
        return recentChannelsAction;
    });
    mockService("action", {
        doAction(action, options) {
            if (action.name !== "Recent conversations") {
                return super.doAction(...arguments);
            }
            expect(action).toEqual(recentChannelsAction);
            expect(options).toEqual({ newWindow: true });
            expect.step("doAction");
        },
    });
    await start();
    await openDiscuss(channelIds.at(-1));
    await waitFor(".o-livechat-LivechatChannelInfoList-recentConversation a.btn:count(5)");
    await waitFor(
        ".o-livechat-LivechatChannelInfoList-recentConversation a.btn span:text('Conversation ongoing'):count(4)"
    );
    await waitFor(
        ".o-livechat-LivechatChannelInfoList-recentConversation a.btn:eq(0) span:text('1: newest ongoing')"
    );
    await waitFor(
        ".o-livechat-LivechatChannelInfoList-recentConversation a.btn:eq(1) span:text('2: same interest newer id')"
    );
    await waitFor(
        ".o-livechat-LivechatChannelInfoList-recentConversation a.btn:eq(2) span:text('3: same interest older id')"
    );
    await waitFor(
        ".o-livechat-LivechatChannelInfoList-recentConversation a.btn:eq(3) span:text('4: oldest ongoing')"
    );
    await waitFor(
        ".o-livechat-LivechatChannelInfoList-recentConversation a.btn:eq(4) span:text('5: newest closed')"
    );
    await click(".o-livechat-LivechatChannelInfoList-recentConversation button:text('View all')");
    await expect.waitForSteps(["action_recent_channels", "doAction"]);
});

test("Hide 'View all' when there are at most five recent conversations", async () => {
    mockDate("2026-01-04 12:00:00");
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor" });
    const channelIds = pyEnv["discuss.channel"].create(
        Array.from({ length: 6 }, () => ({
            channel_member_ids: [],
            channel_type: "livechat",
            livechat_status: "in_progress",
            last_interest_dt: "2026-01-03 00:00:00",
        }))
    );
    pyEnv["discuss.channel.member"].create(
        channelIds.map((c) => ({
            channel_id: c,
            guest_id: guestId,
            livechat_member_type: "visitor",
        }))
    );
    await start();
    await openDiscuss(channelIds.at(-1));
    await waitFor(".o-livechat-LivechatChannelInfoList-recentConversation a.btn:count(5)");
    await waitForNone(
        ".o-livechat-LivechatChannelInfoList-recentConversation button:text('View all')"
    );
});

test("shows the visitor's browsing history in the conversation info panel", async () => {
    mockDate("2026-06-07 12:00:00", 0);
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor" });
    const partnerId = serverState.partnerId;
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "livechat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
    });
    let requestId;
    onRpc("discuss.channel", "request_browsing_history", ({ args }) => {
        expect(args[0]).toEqual([channelId]);
        requestId = args[1];
        expect.step("history requested");
    });
    await start();
    await openDiscuss(channelId);
    await expect.waitForSteps(["history requested"]);
    await waitFor(".o-livechat-BrowsingHistory div:text('Loading recent page views...')");
    await waitFor(".o-livechat-BrowsingHistory button:text('Refresh'):disabled");
    await withGuest(guestId, () =>
        rpc("/im_livechat/history", {
            channel_id: channelId,
            request_id: requestId,
            pid: partnerId,
            page_history: [
                {
                    url: "https://example.com/contact",
                    title: "Contact",
                    visit_datetime: "2026-06-07T06:07:00.000Z",
                },
            ],
        })
    );
    await waitFor(".o-livechat-BrowsingHistory a:count(1)");
    await waitFor(
        ".o-livechat-PageView:has(a[href='https://example.com/contact']:text('Contact')) .small:text('Jun 7, 6:07 AM')"
    );
    const previousRequestId = requestId;
    await click(".o-livechat-BrowsingHistory button:text('Refresh')");
    await expect.waitForSteps(["history requested"]);
    expect(requestId).not.toBe(previousRequestId);
    await waitFor(".o-livechat-BrowsingHistory button:text('Refresh'):disabled");
    await waitFor(".o-livechat-BrowsingHistory div:text('Loading recent page views...')");
    await withGuest(guestId, () =>
        rpc("/im_livechat/history", {
            channel_id: channelId,
            request_id: previousRequestId,
            pid: partnerId,
            page_history: [],
        })
    );
    await waitFor(".o-livechat-BrowsingHistory button:text('Refresh'):disabled");
    await waitFor(".o-livechat-BrowsingHistory div:text('Loading recent page views...')");
    await advanceTime(BrowsingHistoryPlugin.HISTORY_REQUEST_TIMEOUT);
    await waitFor(
        `.o-livechat-BrowsingHistory div:text("Couldn't load recent page views. The visitor may be offline.")`
    );
    await click(".o-livechat-BrowsingHistory button:text('Refresh')");
    await expect.waitForSteps(["history requested"]);
    await withGuest(guestId, () =>
        rpc("/im_livechat/history", {
            channel_id: channelId,
            request_id: requestId,
            pid: partnerId,
            page_history: [],
        })
    );
    await waitFor(".o-livechat-BrowsingHistory div:text('No recent page views available.')");
    await waitForNone(".o-livechat-BrowsingHistory a");
});
