import {
    click,
    defineMailModels,
    hover,
    listenStoreFetch,
    openDiscuss,
    start,
    startServer,
    triggerEvents,
    waitStoreFetch,
} from "@mail/../tests/mail_test_helpers";
import { PEEK_DELAY } from "@mail/utils/common/hooks";
import {
    advanceTime,
    animationFrame,
    describe,
    expect,
    mockDate,
    mockTouch,
    pointerDown,
    pointerUp,
    queryAllValues,
    queryRect,
    test,
    waitFor,
    waitForNone,
} from "@odoo/hoot";

import { editTime, getPickerCell } from "@web/../tests/core/datetime/datetime_test_helpers";
import { Command, contains, getService, onRpc, serverState } from "@web/../tests/web_test_helpers";
import { OPEN_DELAY, SHOW_AFTER_DELAY } from "@web/core/tooltip/tooltip_plugin";

describe.current.tags("desktop");
defineMailModels();

/**
 * @param {Object} [param0]
 * @param {string} [param0.question]
 * @param {string[]} [param0.options]
 */
async function openCreatePollDialog({ question, options = [] } = {}) {
    await waitFor(".o-mail-Composer-html:focus:count(1)");
    await contains(".o-mail-Composer button[title='More Actions']:count(1)").click();
    await contains(".o-dropdown-item:text('Create Poll'):count(1)").click();
    await waitFor(".modal-header:text('Create Poll'):count(1)");
    if (question) {
        await contains("input[name='poll_question']").edit(question);
    }
    for (const [index, label] of options.entries()) {
        await contains(`.o-mail-CreatePollOptionDialog:eq(${index}) input`).edit(label);
    }
}

/** @param {string} label */
async function selectPollDuration(label) {
    await contains("button[name='poll_duration']").click();
    await contains(`.o-dropdown-item:text('${label}')`).click();
}

test("can add, replace, and remove emojis to a poll option", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await openCreatePollDialog();
    await contains(
        ".o-mail-CreatePollOptionDialog:first [data-icon='sentiment_satisfied']:count(1)"
    ).click();
    await contains(".o-Emoji:text('😀'):count(1)").click();
    await contains(".o-mail-CreatePollOptionDialog:first span:text('😀'):count(1)").click();
    await contains(".o-dropdown-item:text('Replace Emoji'):count(1)").click();
    await contains(".o-Emoji:text('😁'):count(1)").click();
    await contains(".o-mail-CreatePollOptionDialog:first span:text('😁'):count(1)").click();
    await contains(".o-dropdown-item:text('Remove Emoji'):count(1)").click();
    await waitFor(
        ".o-mail-CreatePollOptionDialog:first [data-icon='sentiment_satisfied']:count(1)"
    );
});

test("poll creation should be disabled during message editing", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer-html:focus:count(1)");
    await click(".o-mail-Composer button[title='More Actions']");
    await waitFor(".o-dropdown-item:text('Create Poll'):count(1)");
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(".o-mail-Message .o-mail-Composer-html:focus:count(1)");
    await click(".o-mail-Message .o-mail-Composer button[title='More Actions']");
    await waitFor(".o-dropdown-item:text('Attach Files'):count(1)");
    await waitForNone(".o-dropdown-item:text('Create Poll')");
});

test.tags("focus required");
test("autofocus question on poll opening and user-added options", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await openCreatePollDialog();
    await waitFor("input[name='poll_question']:focus:count(1)");
    await contains("button:text('Add another option'):count(1)").click();
    await waitFor(".o-mail-CreatePollOptionDialog:eq(2) input:focus:count(1)");
});

test("poll options can be reordered", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Composer button[title='More Actions']:count(1)").click();
    await contains(".o-dropdown-item:text('Create Poll'):count(1)").click();
    await waitFor(".modal-header:text('Create Poll'):count(1)");
    await contains(".o-mail-CreatePollOptionDialog:eq(0) input").edit("Red");
    await contains(".o-mail-CreatePollOptionDialog:eq(1) input").edit("Green");
    await contains("button:text('Add another option'):count(1)").click();
    await contains(".o-mail-CreatePollOptionDialog:eq(2) input").edit("Blue");
    const dragOption = (fromIndex, toIndex) =>
        contains(
            `.o-mail-CreatePollOptionDialog:eq(${fromIndex}) .o-mail-CreatePollOptionDialog-handle`
        ).dragAndDrop(`.o-mail-CreatePollOptionDialog:eq(${toIndex})`);
    const expectOptions = (labels) =>
        expect(queryAllValues(".o-mail-CreatePollOptionDialog input")).toEqual(labels);
    expectOptions(["Red", "Green", "Blue"]);
    await dragOption(0, 2);
    expectOptions(["Green", "Blue", "Red"]);
    await dragOption(1, 0);
    expectOptions(["Blue", "Green", "Red"]);
    await dragOption(2, 1);
    expectOptions(["Blue", "Red", "Green"]);
});

test("full label of a truncated poll option is shown in a tooltip", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        body: "",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    const longLabel = "A very long poll option ".repeat(12).trim();
    pyEnv["mail.poll"].create({
        option_ids: [
            Command.create({ option_label: longLabel }),
            Command.create({ option_label: "Short" }),
        ],
        poll_question: "What do you think?",
        start_message_id: messageId,
    });
    await start();
    await openDiscuss(channelId);
    await hover(`.o-mail-PollOption span:text('${longLabel}')`);
    await advanceTime(OPEN_DELAY);
    await waitFor(`.o-tooltip:text('${longLabel}'):count(1)`);
    await hover(".o-mail-PollOption span:text('Short')");
    await advanceTime(1000);
    await waitForNone(".o-tooltip");
    await contains(".o-mail-Poll a:text('View results'):count(1)").click();
    await waitFor(".o-mail-PollOption div > span.text-truncate:count(2)");
    await waitForNone(".o-tooltip");
    await hover(`.o-mail-PollOption span:text('${longLabel}')`);
    await advanceTime(OPEN_DELAY);
    await waitFor(`.o-tooltip:text('${longLabel}'):count(1)`);
    await contains(".o-mail-Poll-totalVotes:text('0 votes')").click();
    await hover(`.o-mail-PollVotesPanel span:text('${longLabel}')`);
    await advanceTime(OPEN_DELAY);
    await waitFor(`.o-tooltip:text('${longLabel}'):count(1)`);
});

test("full label of a truncated winning option is shown in a tooltip", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const [startMessageId, endMessageId] = pyEnv["mail.message"].create(
        [1, 2].map(() => ({
            body: "",
            model: "discuss.channel",
            res_id: channelId,
            message_type: "comment",
        }))
    );
    const longLabel = "A very long poll option ".repeat(12).trim();
    const optionId = pyEnv["mail.poll.option"].create({ option_label: longLabel });
    pyEnv["mail.poll"].create({
        end_message_id: endMessageId,
        option_ids: [optionId],
        poll_question: "What do you think?",
        start_message_id: startMessageId,
        winning_option_id: optionId,
    });
    await start();
    await openDiscuss(channelId);
    await hover(`.o-mail-PollResult p:text('${longLabel}')`);
    await advanceTime(OPEN_DELAY);
    await waitFor(`.o-tooltip:text('${longLabel}'):count(1)`);
});

test("tap on the info button of a truncated poll option shows its full label", async () => {
    mockTouch(true);
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        body: "",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    const longLabel = "A very long poll option ".repeat(12).trim();
    pyEnv["mail.poll"].create({
        option_ids: [
            Command.create({ option_label: longLabel }),
            Command.create({ option_label: "Short" }),
        ],
        poll_question: "What do you think?",
        start_message_id: messageId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-PollOption i.oi[data-icon='info']:count(1)");
    await triggerEvents(`.o-mail-PollOption i[data-tooltip='${longLabel}']`, [
        "touchstart",
        "touchend",
        "click",
    ]);
    await advanceTime(SHOW_AFTER_DELAY + OPEN_DELAY);
    await waitFor(`.o-tooltip:text('${longLabel}'):count(1)`);
    await waitFor(".o-mail-PollOption input:not(:checked):count(2)");
    await contains(`.o-mail-PollOption span:text('${longLabel}'):count(1)`).click();
    await waitFor(".o-mail-PollOption input:checked:count(1)");
});

test("poll duration menu exposes the selected duration as checked", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await openCreatePollDialog();
    await contains("label:text('Duration')").click();
    await waitFor(".o-dropdown-item[role='menuitemcheckbox']:count(9)");
    await waitFor(".o-dropdown-item[aria-checked='true']:text('10 minutes')");
    await contains(".o-dropdown-item:text('1 hour')").click();
    await contains("button[name='poll_duration']:text('1 hour')").click();
    await waitFor(".o-dropdown-item[aria-checked='true']:count(1):text('1 hour')");
});

test("create poll with custom end time", async () => {
    mockDate("2026-11-27 10:02:00"); // 11:02 in the test timezone (UTC+1)
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    onRpc("/mail/poll/create", async (request) => {
        const { params } = await request.json();
        expect.step(`poll_create ${params.duration} ${params.end_dt}`);
    });
    await start();
    await openDiscuss(channelId);
    await openCreatePollDialog({ question: "Lunch?", options: ["Pizza", "Burger"] });
    await advanceTime(30 * 60 * 1000);
    await contains("button[name='poll_duration']").press("ArrowDown");
    await contains(".o-dropdown-item:text('Custom')").press("Enter");
    await waitFor("input[name='poll_end_dt'][aria-label='End time']:focus");
    expect("input[name='poll_end_dt']").toHaveValue("11/27/2026 12:35 PM");
    await contains("input[name='poll_end_dt']").edit("11/30/2026 14:30");
    await contains("input[name='poll_question']").click();
    await waitFor(
        ".o-mail-CreatePollDialog-endDtLabel[aria-hidden='true']:text('Nov 30, 2:30 PM')"
    );
    await waitForNone("input[name='poll_end_dt']:visible");
    await contains("input[name='poll_end_dt']", { visible: false }).click();
    await contains(".o_datetime_picker .o_next").click();
    await contains(getPickerCell("30", true)).click();
    await editTime("15:47");
    await contains(".o_datetime_picker button:text('Apply')").click();
    await waitFor(".o-mail-CreatePollDialog-endDtLabel:text('Dec 30, 3:47 PM')");
    await contains(".modal-footer button:text('Post')").click();
    await expect.waitForSteps(["poll_create undefined 2026-12-30 14:47:00"]);
});

test("invalid custom end time blocks posting", async () => {
    mockDate("2026-11-27 10:02:00"); // 11:02 in the test timezone (UTC+1)
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    onRpc("/mail/poll/create", async (request) => {
        const { params } = await request.json();
        expect.step(`poll_create ${params.duration} ${params.end_dt}`);
    });
    await start();
    await openDiscuss(channelId);
    await openCreatePollDialog({ question: "Lunch?", options: ["Pizza", "Burger"] });
    await selectPollDuration("Custom");
    await waitFor(".o_datetime_picker .o_date_item_cell[disabled]:text(26)");
    await waitFor(".o_datetime_picker .o_date_item_cell:not([disabled]):text(27)");
    await contains("input[name='poll_end_dt']").edit("");
    await waitForNone(".text-danger:visible");
    await contains(".modal-footer button:text('Post')").click();
    await waitFor(".text-danger[role='alert']:text('The end time cannot be empty.')");
    await contains("input[name='poll_end_dt']").edit("11/27/2026 10:30");
    await waitFor(".text-danger:text('The end time must be in the future.')");
    await waitFor("input[name='poll_end_dt'][aria-invalid='true'][aria-describedby]");
    await contains(".modal-footer button:text('Post')").click();
    expect.verifySteps([]);
    // "Post" must not move when the error disappears, otherwise a click on it can be lost.
    const { y } = queryRect(".modal-footer button:text('Post')");
    await contains("input[name='poll_end_dt']", { visible: false }).edit("11/27/2026 12:05");
    await waitForNone(".text-danger:visible");
    expect(".modal-footer button:text('Post')").toHaveRect({ y });
    await contains("input[name='poll_end_dt']").click();
    await contains(".o_datetime_picker button[title='Clear']").click();
    await waitFor(".text-danger:text('The end time cannot be empty.')");
    await selectPollDuration("1 hour");
    await waitForNone("input[name='poll_end_dt']:displayed");
    await selectPollDuration("Custom");
    await waitFor(".text-danger:text('The end time cannot be empty.')");
    await selectPollDuration("1 hour");
    await contains(".modal-footer button:text('Post')").click();
    await expect.waitForSteps(["poll_create 60 undefined"]);
});

test("deleting a poll closes its voters list", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        body: "",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    const pollId = pyEnv["mail.poll"].create({
        option_ids: [
            Command.create({ option_label: "Burger", number_of_votes: 1 }),
            Command.create({ option_label: "Salad" }),
        ],
        poll_question: "Where do we go for the team lunch?",
        start_message_id: messageId,
    });
    const [burgerId] = pyEnv["mail.poll.option"].search([["option_label", "=", "Burger"]]);
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Poll a:text('1 vote'):count(1)").click();
    const [channel] = pyEnv["discuss.channel"].browse(channelId);
    pyEnv["bus.bus"]._sendone(channel, "mail.record/insert", {
        "mail.poll.vote": [{ id: 1, option_id: burgerId, user_id: serverState.userId }],
    });
    await waitFor(".modal span:text('Mitchell Admin'):count(1)");
    pyEnv["bus.bus"]._sendone(channel, "mail.record/insert", {
        "mail.poll": [{ id: pollId, _DELETE: true }],
    });
    await waitForNone(".modal");
});

test("remaining time is shown in days, rounded up, above 24 hours", async () => {
    mockDate("2026-01-01 10:00:00", 0);
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        body: "",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    pyEnv["mail.poll"].create({
        option_ids: [
            Command.create({ option_label: "Salad" }),
            Command.create({ option_label: "Burger" }),
        ],
        poll_end_dt: "2026-01-02 10:01:00",
        poll_question: "Where do we go for the team lunch?",
        start_message_id: messageId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Poll :text('2 days left')");
    await advanceTime(60 * 1000);
    await waitFor(".o-mail-Poll :text('24 hours left')");
});

test("option vote count previews and opens its voters", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        body: "",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    const pollId = pyEnv["mail.poll"].create({
        option_ids: [
            Command.create({ option_label: "Salad" }),
            Command.create({ option_label: "Burger", number_of_votes: 5 }),
        ],
        poll_question: "Where do we go for the team lunch?",
        start_message_id: messageId,
    });
    const [saladId, burgerId] = pyEnv["mail.poll.option"].search([["poll_id", "=", pollId]]);
    const guestId = pyEnv["mail.guest"].create({ name: "Alice" });
    pyEnv["mail.poll.vote"].create({ guest_id: guestId, option_id: burgerId });
    for (const name of ["Bob", "Carol", "Dave", "Eve"]) {
        const partnerId = pyEnv["res.partner"].create({ name });
        const userId = pyEnv["res.users"].create({ partner_id: partnerId });
        pyEnv["mail.poll.vote"].create({ option_id: burgerId, user_id: userId });
    }
    const votesLoaded = Promise.withResolvers();
    listenStoreFetch("/mail/poll_option/votes", {
        logParams: ["/mail/poll_option/votes"],
        onRpc: () => votesLoaded.promise,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Poll a:text('View results')").click();
    const burgerVotes = ".o-mail-PollOption:has(:text('Burger')) .o-mail-PollOptionVoteCount";
    const saladVotes = ".o-mail-PollOption:has(:text('Salad')) .o-mail-PollOptionVoteCount";
    const preview = ".o-mail-PollOptionVoteCount-preview";
    // a vote cast in the meantime is known before the others are loaded
    const lastVoteId = pyEnv["mail.poll.vote"].search([["option_id", "=", burgerId]]).at(-1);
    getService("mail.store").insert({
        "mail.poll.vote": [{ id: lastVoteId, option_id: burgerId }],
    });
    await hover(saladVotes);
    await advanceTime(PEEK_DELAY);
    await hover(burgerVotes);
    await advanceTime(PEEK_DELAY);
    expect(preview).toHaveCount(0);
    votesLoaded.resolve();
    await waitStoreFetch([["/mail/poll_option/votes", { poll_option_id: burgerId }]]);
    await waitFor(`${preview}:text('Alice, Bob, Carol, and 2 others')`);
    await hover(preview);
    await waitForNone(preview);
    await hover(burgerVotes);
    await advanceTime(PEEK_DELAY);
    await waitFor(preview);
    await contains(burgerVotes).click();
    await waitForNone(preview);
    await waitFor(".o-mail-PollVotesPanel span:last:text('Eve')");
    await contains(".modal .btn-close").click();
    await waitForNone(".o-mail-PollVotesPanel");
    await contains(saladVotes).click();
    await waitFor(".o-mail-PollVotesPanel :text('There are no votes for this answer')");
    await waitStoreFetch([["/mail/poll_option/votes", { poll_option_id: saladId }]]);
    await contains(".modal .btn-close").click();
    await waitForNone(".o-mail-PollVotesPanel");
    // pressed before the preview shows
    await contains(burgerVotes).click();
    await waitFor(".o-mail-PollVotesPanel");
    await advanceTime(PEEK_DELAY);
    expect(preview).toHaveCount(0);
    await contains(".modal .btn-close").click();
    await waitForNone(".o-mail-PollVotesPanel");
    await hover(burgerVotes);
    await advanceTime(PEEK_DELAY);
    await waitFor(preview);
    getService("mail.store").insert({ "mail.poll": [{ id: pollId, _DELETE: true }] });
    await waitForNone(preview);
});

test("failing to load the voters is only reported in the voters list", async () => {
    expect.errors(1);
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        body: "",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    pyEnv["mail.poll"].create({
        option_ids: [
            Command.create({ option_label: "Salad" }),
            Command.create({ option_label: "Burger", number_of_votes: 1 }),
        ],
        poll_question: "Where do we go for the team lunch?",
        start_message_id: messageId,
    });
    let response;
    listenStoreFetch("/mail/poll_option/votes", {
        onRpc: () => {
            expect.step("load voters");
            return response.promise;
        },
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Poll a:text('View results')").click();
    const burgerVotes = ".o-mail-PollOption:has(:text('Burger')) .o-mail-PollOptionVoteCount";
    response = Promise.withResolvers();
    await hover(burgerVotes);
    await advanceTime(PEEK_DELAY);
    await expect.waitForSteps(["load voters"]);
    response.reject(new Error("Cannot load the voters"));
    await animationFrame();
    expect(".o_error_dialog").toHaveCount(0);
    // pressing without releasing on the count, e.g. to scroll on a phone
    response = Promise.withResolvers();
    await pointerDown(burgerVotes);
    await expect.waitForSteps(["load voters"]);
    response.reject(new Error("Cannot load the voters"));
    await advanceTime(500);
    expect(".o_error_dialog").toHaveCount(0);
    await pointerUp(".o-mail-Poll-totalVotes");
    // the voters list opens while the request of the press is still pending
    response = Promise.withResolvers();
    await contains(burgerVotes).click();
    await waitFor(".o-mail-PollVotesPanel");
    await expect.waitForSteps(["load voters"]);
    response.reject(new Error("Cannot load the voters"));
    await waitFor(".o_error_dialog");
    expect.verifyErrors([/Cannot load the voters/]);
});
