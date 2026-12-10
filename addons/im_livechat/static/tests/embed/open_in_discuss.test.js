import { waitUntilSubscribe } from "@bus/../tests/bus_test_helpers";
import {
    defineLivechatModels,
    loadDefaultEmbedConfig,
    postLivechatMessage,
} from "@im_livechat/../tests/livechat_test_helpers";
import { click, start, startServer } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { animationFrame, waitFor } from "@odoo/hoot-dom";
import { Command, patchWithCleanup, serverState } from "@web/../tests/web_test_helpers";
import { location } from "@web/core/browser/browser";
import { url } from "@web/core/utils/urls";

defineLivechatModels();

async function setupPortalUser(pyEnv) {
    const joelUid = pyEnv["res.users"].create({
        name: "Joel",
        share: true,
        login: "joel",
        password: "joel",
    });
    const joelPid = pyEnv["res.partner"].create({ name: "Joel", user_ids: [joelUid] });
    pyEnv["res.partner"].write(serverState.partnerId, { user_livechat_username: "MitchellOp" });
    return joelPid;
}

async function startPortalChat() {
    const subscribed = waitUntilSubscribe();
    await click(".o-livechat-LivechatButton");
    await waitFor(".o-mail-ChatWindow-header:text('MitchellOp'):count(1)");
    await postLivechatMessage("Hello MitchellOp!");
    await subscribed;
    await waitFor(".o-mail-Message[data-persistent]:contains('Hello MitchellOp!'):count(1)");
}

async function openActionsMenu() {
    await click(".o-mail-ChatWindow-header [title='Open Actions Menu']");
    await waitFor(".o-dropdown-item:contains('Mute Conversation')");
}

test.tags("desktop");
test("portal user opens the live chat in Discuss", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    await setupPortalUser(pyEnv);
    patchWithCleanup(location, { assign: (target) => expect.step(target) });
    await start({ authenticateAs: { login: "joel", password: "joel" }, waitUntilSubscribe: false });
    await startPortalChat();
    await openActionsMenu();
    await click(".o-dropdown-item:contains('Open in Discuss')");
    const [channel] = pyEnv["discuss.channel"].search_read([["channel_type", "=", "livechat"]]);
    await expect.waitForSteps([url(`/discuss/channel/${channel.id}`)]);
});

test.tags("desktop");
test("Open in Discuss is not offered once the live chat ended", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    await setupPortalUser(pyEnv);
    await start({ authenticateAs: { login: "joel", password: "joel" }, waitUntilSubscribe: false });
    await startPortalChat();
    await openActionsMenu();
    await waitFor(".o-dropdown-item:contains('Open in Discuss')");
    await click(".o-mail-ChatWindow-header [title='Open Actions Menu']");
    const [channel] = pyEnv["discuss.channel"].search_read([["channel_type", "=", "livechat"]]);
    // The session ends from the operator side.
    pyEnv["discuss.channel"]._close_livechat_session(channel.id);
    await waitFor("span:text('This live chat conversation has ended.')");
    await click(".o-mail-ChatWindow-header [title='Open Actions Menu']");
    await waitFor(".o-dropdown-item:contains('Leave Conversation')");
    await animationFrame();
    expect(".o-dropdown-item:contains('Open in Discuss')").toHaveCount(0);
});

test.tags("desktop");
test("guests are not offered Open in Discuss", async () => {
    await startServer();
    await loadDefaultEmbedConfig();
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    const subscribed = waitUntilSubscribe();
    await click(".o-livechat-LivechatButton");
    await postLivechatMessage("Hello!");
    await subscribed;
    await waitFor(".o-mail-Message[data-persistent]:contains('Hello!'):count(1)");
    await waitFor(".o-mail-ChatWindow-header [title='Fold']");
    await animationFrame();
    expect(".o-mail-ChatWindow-header [title='Open Actions Menu']").toHaveCount(0);
});

test.tags("desktop");
test("the website link opens the given live chat of the customer", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    const joelPid = await setupPortalUser(pyEnv);
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ partner_id: joelPid, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
    });
    pyEnv["mail.message"].create({
        author_id: joelPid,
        body: "Opened from Discuss",
        model: "discuss.channel",
        res_id: channelId,
    });
    location.search = `?livechat_channel_id=${channelId}`;
    await start({ authenticateAs: { login: "joel", password: "joel" }, waitUntilSubscribe: false });
    await waitFor(".o-mail-ChatWindow .o-mail-Message:contains('Opened from Discuss'):count(1)");
});

test.tags("desktop");
test("the website link does not open a live chat of someone else", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    await setupPortalUser(pyEnv);
    const otherPid = pyEnv["res.partner"].create({ name: "Someone else" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ partner_id: otherPid, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
    });
    location.search = `?livechat_channel_id=${channelId}`;
    await start({ authenticateAs: { login: "joel", password: "joel" }, waitUntilSubscribe: false });
    await waitFor(".o-livechat-LivechatButton:count(1)");
    await animationFrame();
    expect(".o-mail-ChatWindow").toHaveCount(0);
});

test.tags("mobile");
test("Open in Discuss is not offered on small screens", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    await setupPortalUser(pyEnv);
    await start({ authenticateAs: { login: "joel", password: "joel" }, waitUntilSubscribe: false });
    await startPortalChat();
    await click(".o-mail-ChatWindow-header [title='Open Actions Menu']");
    await waitFor(".o-dropdown-item:contains('Mute Conversation')");
    await animationFrame();
    expect(".o-dropdown-item:contains('Open in Discuss')").toHaveCount(0);
});
