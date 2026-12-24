import {
    click,
    contains,
    defineMailModels,
    hover,
    openDiscuss,
    start,
    startServer,
    triggerEvents,
} from "@mail/../tests/mail_test_helpers";
import { describe, mockTouch, test } from "@odoo/hoot";

import { Command, serverState } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("can add emojis to a poll option", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Composer button[title='More Actions']");
    await click(".o-dropdown-item:text('Start a Poll')");
    await contains(".modal-header:text('Create a poll')");
    await click(".o-mail-CreatePollOptionDialog:first .fa-smile-o");
    await click(".o-Emoji:contains('😀')");
    await contains(".o-mail-CreatePollOptionDialog input:eq(0)", { value: "😀" });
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
    await click(".o-mail-Composer button[title='More Actions']");
    await contains(".o-dropdown-item:text('Start a Poll')");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message .o-mail-Composer button[title='More Actions']");
    await contains(".o-dropdown-item:text('Attach Files')");
    await contains(".o-dropdown-item:text('Start a Poll')", { count: 0 });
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
    await contains(`.o-tooltip:text('${longLabel}')`);
    await hover(".o-mail-PollOption span:text('Short')");
    await contains(".o-mail-PollOption span[data-tooltip='']:text('Short')");
    await click(".o-mail-Poll a:text('View results')");
    await contains(".o-mail-PollOption div > span.text-truncate", { count: 2 });
    await contains(".o-tooltip", { count: 0 });
    await hover(`.o-mail-PollOption span:text('${longLabel}')`);
    await contains(`.o-tooltip:text('${longLabel}')`);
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
    await contains(".o-mail-PollOption i.fa-info-circle:count(1)");
    await triggerEvents(`.o-mail-PollOption i[data-tooltip='${longLabel}']`, [
        "touchstart",
        "touchend",
        "click",
    ]);
    await contains(`.o-tooltip:text('${longLabel}')`);
    await contains(".o-mail-PollOption input:not(:checked)", { count: 2 });
    await click(`.o-mail-PollOption span:text('${longLabel}')`);
    await contains(".o-mail-PollOption input:checked");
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
    await click(".o-mail-Poll a:text('1 vote')");
    const [channel] = pyEnv["discuss.channel"].browse(channelId);
    pyEnv["bus.bus"]._sendone(channel, "mail.record/insert", {
        "mail.poll.vote": [{ id: 1, option_id: burgerId, user_id: serverState.userId }],
    });
    await contains(".modal span:text('Mitchell Admin')");
    pyEnv["bus.bus"]._sendone(channel, "mail.record/insert", {
        "mail.poll": [{ id: pollId, _DELETE: true }],
    });
    await contains(".modal", { count: 0 });
});
