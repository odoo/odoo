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
    animationFrame,
    describe,
    expect,
    mockDate,
    mockTouch,
    queryFirst,
    test,
    waitFor,
    waitForNone,
} from "@odoo/hoot";

import { Command, contains, onRpc } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("can add, replace, and remove emojis to a poll option", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer-html:focus:count(1)");
    await contains(".o-mail-Composer button[title='More Actions']:count(1)").click();
    await contains(".o-dropdown-item:text('Create Poll'):count(1)").click();
    await waitFor(".modal-header:text('Create Poll'):count(1)");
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
    await waitFor(".o-mail-Composer-html:focus:count(1)");
    await contains(".o-mail-Composer button[title='More Actions']:count(1)").click();
    await contains(".o-dropdown-item:text('Create Poll'):count(1)").click();
    await waitFor(".modal-header:text('Create Poll'):count(1)");
    await waitFor("input[name='poll_question']:focus:count(1)");
    await contains("button:text('Add another option'):count(1)").click();
    await waitFor(".o-mail-CreatePollOptionDialog:eq(2) input:focus:count(1)");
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
    await waitFor(`.o-tooltip:text('${longLabel}'):count(1)`);
    await hover(".o-mail-PollOption span:text('Short')");
    await advanceTime(1000);
    await waitForNone(".o-tooltip");
    await contains(".o-mail-Poll a:text('View results'):count(1)").click();
    await waitFor(".o-mail-PollOption div > span.text-truncate:count(2)");
    await waitForNone(".o-tooltip");
    await hover(`.o-mail-PollOption span:text('${longLabel}')`);
    await waitFor(`.o-tooltip:text('${longLabel}'):count(1)`);
    await contains(".o-mail-Poll-totalVotes:text('0 votes')").click();
    await hover(`.o-mail-PollVotesPanel span:text('${longLabel}')`);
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
    await waitFor(`.o-tooltip:text('${longLabel}'):count(1)`);
    await waitFor(".o-mail-PollOption input:not(:checked):count(2)");
    await contains(`.o-mail-PollOption span:text('${longLabel}'):count(1)`).click();
    await waitFor(".o-mail-PollOption input:checked:count(1)");
});

test("option vote count opens the voters list on that option", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        body: "",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    const partnerId = pyEnv["res.partner"].create({ name: "Marc Demo" });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId });
    pyEnv["mail.poll"].create({
        option_ids: [
            Command.create({ option_label: "Salad" }),
            Command.create({ option_label: "Burger", number_of_votes: 1 }),
        ],
        poll_question: "Where do we go for the team lunch?",
        start_message_id: messageId,
    });
    const [burgerId] = pyEnv["mail.poll.option"].search([["option_label", "=", "Burger"]]);
    pyEnv["mail.poll.vote"].create({ option_id: burgerId, user_id: userId });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Poll a:text('View results')").click();
    await contains(
        ".o-mail-PollOption:has(:text('Burger')) .o-mail-PollOption-votes:text('1 vote')"
    ).click();
    await waitFor(".o-mail-PollVotesPanel .o-mail-TabHeader.o-active:has(:text('Burger'))");
    await waitFor(".o-mail-PollVotesPanel span:text('Marc Demo')");
    await contains(".modal .btn-close").click();
    await waitForNone(".o-mail-PollVotesPanel");
    await contains(
        ".o-mail-PollOption:has(:text('Salad')) .o-mail-PollOption-votes:text('0 votes')"
    ).click();
    await waitFor(".o-mail-PollVotesPanel .o-mail-TabHeader.o-active:has(:text('Salad'))");
    await waitFor(".o-mail-PollVotesPanel :text('There are no votes for this answer')");
    await contains(".modal .btn-close").click();
    await waitForNone(".o-mail-PollVotesPanel");
    await contains(".o-mail-Poll-totalVotes:text('1 vote')").click();
    await waitFor(".o-mail-PollVotesPanel .o-mail-TabHeader.o-active:has(:text('Salad'))");
});

test("opening the voters list on a far option scrolls its tab into view", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        body: "",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    pyEnv["mail.poll"].create({
        option_ids: Array.from({ length: 25 }, (_, i) =>
            Command.create({ option_label: `Option ${i + 1}` })
        ),
        poll_question: "Which one?",
        start_message_id: messageId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Poll a:text('View results')").click();
    await contains(".o-mail-PollOption:has(:text('Option 13')) .o-mail-PollOption-votes").click();
    await waitFor(".o-mail-PollVotesPanel .o-mail-TabHeader.o-active:has(:text('Option 13'))");
    // measured once the list shows its scroll arrows, which make it shorter
    await waitFor(".o-mail-PollVotesPanel button[aria-label='Next tabs']");
    const navEl = queryFirst(".o-mail-PollVotesPanel .o-mail-Tabs-scrollContainer");
    const navRect = navEl.getBoundingClientRect();
    const headerRect = queryFirst(
        ".o-mail-PollVotesPanel .o-mail-TabHeader.o-active"
    ).getBoundingClientRect();
    expect(navEl.scrollTop).toBeGreaterThan(0);
    // 1px tolerance for sub-pixel layout
    expect(headerRect.top).toBeGreaterThan(navRect.top - 1);
    expect(headerRect.bottom).toBeLessThan(navRect.bottom + 1);
});

test("remaining time is shown in days, rounded up, above 24 hours", async () => {
    mockDate("2026-01-01 10:00:00", 0);
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const [messageId1, messageId2] = pyEnv["mail.message"].create([
        { body: "", model: "discuss.channel", res_id: channelId, message_type: "comment" },
        { body: "", model: "discuss.channel", res_id: channelId, message_type: "comment" },
    ]);
    pyEnv["mail.poll"].create([
        {
            option_ids: [
                Command.create({ option_label: "Salad" }),
                Command.create({ option_label: "Burger" }),
            ],
            poll_end_dt: "2026-01-04 10:00:00",
            poll_question: "Where do we go for the team lunch?",
            start_message_id: messageId1,
        },
        {
            option_ids: [
                Command.create({ option_label: "Monday" }),
                Command.create({ option_label: "Thursday" }),
            ],
            poll_end_dt: "2026-01-02 10:01:00",
            poll_question: "Which day for the quarterly review?",
            start_message_id: messageId2,
        },
    ]);
    await start();
    await openDiscuss(channelId);
    const lunchPoll = ".o-mail-Poll:has(:text('Where do we go for the team lunch?'))";
    const reviewPoll = ".o-mail-Poll:has(:text('Which day for the quarterly review?'))";
    await waitFor(`${lunchPoll} :text('3 days left')`);
    await waitFor(`${reviewPoll} :text('2 days left')`);
    await advanceTime(60 * 1000);
    await waitFor(`${reviewPoll} :text('24 hours left')`);
    await waitFor(`${lunchPoll} :text('3 days left')`);
});

test("hovering an option vote count previews its first voters", async () => {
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
            Command.create({ option_emoji: "🍔", option_label: "Burger", number_of_votes: 5 }),
        ],
        poll_question: "Where do we go for the team lunch?",
        start_message_id: messageId,
    });
    const [burgerId] = pyEnv["mail.poll.option"].search([["option_label", "=", "Burger"]]);
    for (const name of ["Alice", "Bob", "Carol", "Dave", "Eve"]) {
        const partnerId = pyEnv["res.partner"].create({ name });
        const userId = pyEnv["res.users"].create({ partner_id: partnerId });
        pyEnv["mail.poll.vote"].create({ option_id: burgerId, user_id: userId });
    }
    const votesLoaded = Promise.withResolvers();
    onRpc("/mail/store", async (request) => {
        const { params } = await request.json();
        if (params.fetch_params.some(([name]) => name === "/mail/poll_option/votes")) {
            expect.step("fetch votes");
            await votesLoaded.promise;
        }
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Poll a:text('View results')").click();
    const burgerVotes = ".o-mail-PollOption:has(:text('Burger')) .o-mail-PollOption-votes";
    const preview = ".o-mail-PollOptionVoteCount-preview";
    // hovering loads the voters at once, and the preview shows once they are loaded
    await hover(burgerVotes);
    await expect.waitForSteps(["fetch votes"]);
    await animationFrame();
    expect(".o-dropdown--menu").toHaveCount(0);
    votesLoaded.resolve();
    await waitFor(`${preview}:text('Alice, Bob, Carol, and 2 others')`);
    // it disappears as soon as the mouse leaves the count, even onto the preview
    await hover(preview);
    await waitForNone(preview);
    // only the count opens the voters, already loaded; pressing it closes the preview
    await hover(burgerVotes);
    await waitFor(preview);
    await contains(burgerVotes).click();
    await waitForNone(preview);
    await waitFor(".o-mail-PollVotesPanel .o-mail-TabHeader.o-active:has(:text('Burger'))");
    await waitFor(".o-mail-PollVotesPanel span:text('Eve')");
    expect.verifySteps([]);
    await contains(".modal .btn-close").click();
    await waitForNone(".o-mail-PollVotesPanel");
    // no preview, nor loading, without votes
    await hover(".o-mail-PollOption:has(:text('Salad')) .o-mail-PollOption-votes");
    await animationFrame();
    expect(preview).toHaveCount(0);
    expect.verifySteps([]);
});
