import {
    click,
    defineMailModels,
    hover,
    openDiscuss,
    start,
    startServer,
    triggerEvents,
} from "@mail/../tests/mail_test_helpers";
import {
    advanceTime,
    describe,
    expect,
    mockDate,
    mockTouch,
    queryAllValues,
    test,
    waitFor,
    waitForNone,
} from "@odoo/hoot";

import { editTime, getPickerCell } from "@web/../tests/core/datetime/datetime_test_helpers";
import { Command, contains, onRpc } from "@web/../tests/web_test_helpers";
import { OPEN_DELAY, SHOW_AFTER_DELAY } from "@web/core/tooltip/tooltip_plugin";

describe.current.tags("desktop");
defineMailModels();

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
    await contains(".o-mail-Poll a:text('0 votes'):count(1)").click();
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
    await waitFor(".o-dropdown-item[aria-checked='true']:count(1):text('10 minutes')");
    await contains(".o-dropdown-item:text('1 hour')").click();
    await contains("button[name='poll_duration']:text('1 hour')").click();
    await waitFor(".o-dropdown-item[aria-checked='true']:count(1):text('1 hour')");
});

test("custom poll end time defaults to one hour from when Custom is selected", async () => {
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
    await advanceTime(30 * 60 * 1000); // 11:32
    await selectPollDuration("Custom");
    // One hour from when "Custom" is selected (11:32), rounded up to 5 minutes.
    await waitFor("input[name='poll_end_dt'][aria-label='End time']:focus");
    expect("input[name='poll_end_dt']").toHaveValue("11/27/2026 12:35");
    await waitForNone(".o-mail-CreatePollDialog-endDtLabel:visible");
    await contains("input[name='poll_question']").click();
    await waitFor(
        ".o-mail-CreatePollDialog-endDtLabel[aria-hidden='true']:text('Nov 27, 12:35 PM')"
    );
    await waitForNone("input[name='poll_end_dt']:visible");
    // Clicking the transparent input over the label opens the picker again.
    await contains("input[name='poll_end_dt']", { visible: false }).click();
    await waitFor(".o_datetime_picker");
    // The end time is sent in UTC.
    await contains(".modal-footer button:text('Post')").click();
    await expect.waitForSteps(["poll_create undefined 2026-11-27 11:35:00"]);
});

test("can type a custom end time for a poll with the keyboard", async () => {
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
    await contains("button[name='poll_duration']").press("ArrowDown");
    await contains(".o-dropdown-item:text('Custom')").press("Enter");
    await contains("input[name='poll_end_dt']").edit("11/30/2026 14:30");
    // The end time is sent in UTC.
    await contains(".modal-footer button:text('Post')").click();
    await expect.waitForSteps(["poll_create undefined 2026-11-30 13:30:00"]);
});

test("can pick a custom end time for a poll", async () => {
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
    await contains(".o_datetime_picker .o_next").click();
    await contains(getPickerCell("30", true)).click();
    await editTime("14:30");
    await contains(".o_datetime_picker button:text('Apply')").click();
    await waitFor(".o-mail-CreatePollDialog-endDtLabel:visible:text('Dec 30, 2:30 PM')");
    await contains(".modal-footer button:text('Post')").click();
    await expect.waitForSteps(["poll_create undefined 2026-12-30 13:30:00"]);
});

test("custom poll end time is required", async () => {
    mockDate("2026-11-27 10:02:00"); // 11:02 in the test timezone (UTC+1)
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    onRpc("/mail/poll/create", () => expect.step("poll_create"));
    await start();
    await openDiscuss(channelId);
    await openCreatePollDialog({ question: "Lunch?", options: ["Pizza", "Burger"] });
    await selectPollDuration("Custom");
    await waitFor(".o_datetime_picker");
    // An empty end time is not reported before posting, even back on "Custom".
    await contains("input[name='poll_end_dt']").edit("");
    await waitForNone(".text-danger:text('The end time cannot be empty.')");
    await selectPollDuration("1 hour");
    await selectPollDuration("Custom");
    await waitForNone(".text-danger:text('The end time cannot be empty.')");
    await contains(".modal-footer button:text('Post')").click();
    await waitFor(".text-danger:text('The end time cannot be empty.')");
    expect.verifySteps([]);
    await contains("input[name='poll_end_dt']").edit("11/27/2026 12:05");
    await waitForNone(".text-danger:text('The end time cannot be empty.')");
    await contains("input[name='poll_end_dt']").click();
    await contains(".o_datetime_picker button[title='Clear']").click();
    await waitFor(".text-danger:text('The end time cannot be empty.')");
});

test("custom poll end time in the past shows an error and cannot be posted", async () => {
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
    await contains("input[name='poll_end_dt']").edit("11/27/2026 10:30");
    await waitFor(".text-danger[role='alert']:text('The end time must be in the future.')");
    await waitFor("input[name='poll_end_dt'][aria-invalid='true'][aria-describedby]");
    // Posting is blocked.
    await contains(".modal-footer button:text('Post')").click();
    await selectPollDuration("1 hour");
    await waitForNone(".text-danger:text('The end time must be in the future.')");
    await waitForNone("input[name='poll_end_dt']:displayed");
    await selectPollDuration("Custom");
    await waitFor(".text-danger:text('The end time must be in the future.')");
    await selectPollDuration("1 hour");
    await contains(".modal-footer button:text('Post')").click();
    await expect.waitForSteps(["poll_create 60 undefined"]);
});
