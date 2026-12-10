import { defineLivechatModels } from "@im_livechat/../tests/livechat_test_helpers";
import { click, contains, openDiscuss, start, startServer } from "@mail/../tests/mail_test_helpers";
import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, waitFor, waitForNone, waitUntil } from "@odoo/hoot-dom";
import { Command, serverState } from "@web/../tests/web_test_helpers";
import { rpc } from "@web/core/network/rpc";
import { serializeDateTime } from "@web/core/l10n/dates";

const { DateTime } = luxon;

describe.current.tags("desktop");
defineLivechatModels();

/**
 * A portal customer ("Joel") chatting with the operator (the default test user)
 * in a live chat, seen from the customer's Discuss.
 */
async function setupPortalLivechat({ livechat_end_dt, chatbot = false } = {}) {
    const pyEnv = await startServer();
    const joelUid = pyEnv["res.users"].create({
        name: "Joel",
        share: true,
        login: "joel",
        password: "joel",
    });
    const joelPid = pyEnv["res.partner"].create({ name: "Joel", user_ids: [joelUid] });
    pyEnv["res.partner"].write(serverState.partnerId, { user_livechat_username: "Mitchell" });
    const livechatChannelId = pyEnv["im_livechat.channel"].create({
        name: "Support",
        review_link: "https://www.odoo.com",
        user_ids: [serverState.userId],
    });
    let chatbotStepId = false;
    let members = [
        Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
        Command.create({ partner_id: joelPid, livechat_member_type: "visitor" }),
    ];
    if (chatbot) {
        const botPid = pyEnv["res.partner"].create({ name: "Helper Bot" });
        const scriptId = pyEnv["chatbot.script"].create({
            title: "Helper Bot",
            operator_partner_id: botPid,
        });
        chatbotStepId = pyEnv["chatbot.script.step"].create({
            chatbot_script_id: scriptId,
            message: "Describe your issue please.",
            step_type: "free_input_single",
        });
        members = [
            Command.create({ partner_id: botPid, livechat_member_type: "bot" }),
            Command.create({ partner_id: joelPid, livechat_member_type: "visitor" }),
        ];
    }
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: members,
        channel_type: "livechat",
        chatbot_current_step_id: chatbotStepId,
        livechat_channel_id: livechatChannelId,
        livechat_end_dt: livechat_end_dt ? serializeDateTime(livechat_end_dt) : false,
        create_uid: joelUid,
    });
    pyEnv["mail.message"].create({
        author_id: joelPid,
        body: "Hello, I need help",
        model: "discuss.channel",
        res_id: channelId,
    });
    return { channelId, joelPid, pyEnv };
}

function isMember(pyEnv, channelId, partnerId) {
    return (
        pyEnv["discuss.channel.member"].search([
            ["channel_id", "=", channelId],
            ["partner_id", "=", partnerId],
        ]).length > 0
    );
}

test("visitor closing the live chat in Discuss ends it and keeps the conversation", async () => {
    const { channelId, joelPid, pyEnv } = await setupPortalLivechat();
    await start({ authenticateAs: { login: "joel", password: "joel" } });
    await openDiscuss(channelId);
    await click(".o-mail-DiscussContent-header [title='Chat Actions'], [title='Chat Actions']");
    await click(".o-dropdown-item:contains('Close Conversation')");
    await waitFor(
        ".modal-header:has(:text('Leaving will end the live chat with Mitchell. Are you sure you want to continue?')):count(1)"
    );
    await click(".modal button:contains('Yes, leave conversation')");
    await waitFor(".o-livechat-FeedbackPanel:has(:text('Did we correctly answer your question?'))");
    const [channel] = pyEnv["discuss.channel"].browse(channelId);
    expect(Boolean(channel.livechat_end_dt)).toBe(true);
    expect(isMember(pyEnv, channelId, joelPid)).toBe(true);
    await click(`.o-livechat-FeedbackPanel img[alt="3"]`);
    await click(".o-livechat-FeedbackPanel button:contains('Send')");
    await waitFor(".o-livechat-FeedbackPanel:has(:text('Thank you for your feedback'))");
    await waitUntil(() => pyEnv["discuss.channel"].browse(channelId)[0].livechat_rating === "3");
    await click(".o-livechat-FeedbackPanel button:contains('Close')");
    await waitFor("span:text('This live chat conversation has ended.')");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Mitchell')):count(1)");
});

test("visitor is asked for feedback when the operator ends the chat, until rated", async () => {
    const { channelId, pyEnv } = await setupPortalLivechat();
    await start({ authenticateAs: { login: "joel", password: "joel" } });
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer");
    // The session ends from the operator side.
    pyEnv["discuss.channel"]._close_livechat_session(channelId);
    await click(".o-livechat-DiscussContent-giveFeedback");
    await waitFor(".o-livechat-FeedbackPanel:has(:text('Did we correctly answer your question?'))");
    // Rated from another tab: every tab stops asking.
    await rpc("/im_livechat/feedback", { channel_id: channelId, rate: 5 });
    await waitFor(".o-livechat-FeedbackPanel:has(:text('Thank you for your feedback'))");
    await click(".o-livechat-FeedbackPanel button:contains('Close')");
    await waitFor("span:text('This live chat conversation has ended.')");
    await animationFrame();
    expect(".o-livechat-DiscussContent-giveFeedback").toHaveCount(0);
});

test("first rating is kept", async () => {
    const { channelId, pyEnv } = await setupPortalLivechat({ livechat_end_dt: DateTime.now() });
    await start({ authenticateAs: { login: "joel", password: "joel" } });
    expect(await rpc("/im_livechat/feedback", { channel_id: channelId, rate: 1 })).toBe(true);
    expect(await rpc("/im_livechat/feedback", { channel_id: channelId, rate: 5 })).toBe(false);
    expect(pyEnv["discuss.channel"].browse(channelId)[0].livechat_rating).toBe("1");
});

test("no feedback asked for a chat that ended more than a day ago", async () => {
    const { channelId } = await setupPortalLivechat({
        livechat_end_dt: DateTime.now().minus({ days: 2 }),
    });
    await start({ authenticateAs: { login: "joel", password: "joel" } });
    await openDiscuss(channelId);
    await waitFor("span:text('This live chat conversation has ended.')");
    await animationFrame();
    expect(".o-livechat-DiscussContent-giveFeedback").toHaveCount(0);
});

test("removing an ended live chat from the list asks for confirmation", async () => {
    const { channelId, joelPid, pyEnv } = await setupPortalLivechat({
        livechat_end_dt: DateTime.now().minus({ days: 2 }),
    });
    await start({ authenticateAs: { login: "joel", password: "joel" } });
    await openDiscuss(channelId);
    await click("[title='Chat Actions']");
    await click(".o-dropdown-item:contains('Leave Conversation')");
    await waitFor(".modal-body:contains('This conversation will be removed from your list')");
    await click(".modal button:contains('Discard')");
    await waitForNone(".modal");
    expect(isMember(pyEnv, channelId, joelPid)).toBe(true);
    await click("[title='Chat Actions']");
    await click(".o-dropdown-item:contains('Leave Conversation')");
    await click(".modal button:contains('Remove conversation')");
    await waitForNone(".o-mail-MessagingMenuItem:has(:text('Mitchell'))");
    expect(isMember(pyEnv, channelId, joelPid)).toBe(false);
});

test("chat handled by the chatbot is read-only with a link to the website", async () => {
    const { channelId } = await setupPortalLivechat({ chatbot: true });
    await start({ authenticateAs: { login: "joel", password: "joel" } });
    await openDiscuss(channelId);
    await waitFor(
        `.o-livechat-DiscussContent-continueOnWebsite[href$='/?livechat_channel_id=${channelId}']`
    );
    await waitFor("span:text('Our chatbot is waiting for your answer on the website.')");
    expect(".o-mail-DiscussContent .o-mail-Composer").toHaveCount(0);
});

test("portal customers see customer wording when they have no live chat", async () => {
    const pyEnv = await startServer();
    const joelUid = pyEnv["res.users"].create({
        name: "Joel",
        share: true,
        login: "joel",
        password: "joel",
    });
    pyEnv["res.partner"].create({ name: "Joel", user_ids: [joelUid] });
    await start({ authenticateAs: { login: "joel", password: "joel" } });
    await openDiscuss("discuss.tab_livechat");
    await contains(".o-mail-MessagingMenuEmpty", { text: "No live chat yet" });
    expect(".o-mail-MessagingMenuEmpty:contains('Engage with visitors')").toHaveCount(0);
});
