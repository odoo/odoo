import { waitUntilSubscribe } from "@bus/../tests/bus_test_helpers";
import { expirableStorage } from "@im_livechat/core/common/expirable_storage";
import {
    defineLivechatModels,
    loadDefaultEmbedConfig,
    postLivechatMessage,
} from "@im_livechat/../tests/livechat_test_helpers";
import {
    click,
    contains,
    focus,
    hover,
    listenStoreFetch,
    mailModels,
    onRpcBefore,
    setupChatHub,
    start,
    startServer,
    waitStoreFetch,
} from "@mail/../tests/mail_test_helpers";
import { describe, expect, test } from "@odoo/hoot";
import { Command, serverState, withUser } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

import { queryFirst, waitFor, waitForNone } from "@odoo/hoot-dom";
import { rpc } from "@web/core/network/rpc";

describe.current.tags("desktop");
defineLivechatModels();

test("new message from operator displays unread counter", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor 11" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
    });
    expirableStorage.setItem(
        "im_livechat.saved_state",
        JSON.stringify({
            store: { "discuss.channel": [{ id: channelId }] },
            persisted: true,
            livechatUserId: serverState.publicUserId,
        })
    );
    setupChatHub({ opened: [channelId] });
    const userId = serverState.userId;
    listenStoreFetch([
        "init_messaging",
        "init_livechat",
        "discuss.channel",
        "/discuss/channel/messages",
    ]);
    patch(document, {
        set title(value) {
            const match = value.match(/^\((\d+)\) .*/);
            if (match) {
                expect.step(`set_counters:discuss:${match[1]}`);
            }
        },
    });
    await start({
        authenticateAs: { ...pyEnv["mail.guest"].read(guestId)[0], _name: "mail.guest" },
    });
    await waitStoreFetch([
        "init_messaging",
        "init_livechat",
        "discuss.channel",
        "/discuss/channel/messages",
    ]);
    // Composer is autofocused: blur it so that the new message is not immediately read.
    await waitFor(".o-mail-Composer-html:focus:count(1)");
    queryFirst(".o-mail-Composer-html").blur();
    // send after init_messaging because bus subscription is done after init_messaging
    await withUser(userId, () =>
        rpc("/mail/message/post", {
            post_data: { body: "Are you there?", message_type: "comment" },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await contains(".o-mail-ChatWindow-counter", { text: "1" });
    await expect.waitForSteps(["set_counters:discuss:1"]);
});

test.tags("focus required");
test("focus on unread livechat marks it as read", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    const userId = serverState.userId;
    listenStoreFetch(["init_messaging", "init_livechat"]);
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await waitStoreFetch(["init_messaging", "init_livechat"]);
    await click(".o-livechat-LivechatButton");
    // Wait for bus subscription to be done after persisting the thread:
    // presence of the message is not enough (temporary message).
    const subscribed = waitUntilSubscribe();
    await postLivechatMessage("Hello World!");
    await subscribed;
    await contains(".o-mail-Message-content", { text: "Hello World!" });
    const [channelId] = pyEnv["discuss.channel"].search([
        ["channel_type", "=", "livechat"],
        [
            "channel_member_ids",
            "in",
            pyEnv["discuss.channel.member"].search([["guest_id", "=", pyEnv.cookie.get("dgid")]]),
        ],
    ]);
    queryFirst(".o-mail-Composer-html").blur();
    // send after init_messaging because bus subscription is done after init_messaging
    await withUser(userId, () =>
        rpc("/mail/message/post", {
            post_data: { body: "Are you there?", message_type: "comment" },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await contains(".o-mail-ChatWindow-counter", { text: "1" });
    await contains(".o-mail-Message", { text: "Are you there?" });
    await focus(".o-mail-Composer-html");
    await waitForNone(".o-mail-ChatWindow-counter");
});
test("new message from operator is automatically translated", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor 11" });
    const agentUserId = serverState.userId;
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
    });
    expirableStorage.setItem(
        "im_livechat.saved_state",
        JSON.stringify({
            store: { "discuss.channel": [{ id: channelId }] },
            persisted: true,
            livechatUserId: serverState.publicUserId,
        })
    );
    setupChatHub({ opened: [channelId] });
    listenStoreFetch([
        "init_messaging",
        "init_livechat",
        "discuss.channel",
        "/discuss/channel/messages",
    ]);
    onRpcBefore("/mail/message/translate", ({ message_ids: [messageId] }) => {
        expect.step("translate_request");
        return { [messageId]: { body: "How are you?", lang_name: "English", error: null } };
    });
    await start({
        authenticateAs: { ...pyEnv["mail.guest"].read(guestId)[0], _name: "mail.guest" },
    });
    await waitStoreFetch([
        "init_messaging",
        "init_livechat",
        "discuss.channel",
        "/discuss/channel/messages",
    ]);
    await withUser(agentUserId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "¿Cómo estás?",
                message_type: "comment",
                subtype_xmlid: "mail.mt_comment",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await expect.waitForSteps(["translate_request"]);
    await waitFor(".o-mail-Message-content:contains('How are you?'):count(1)");
});

test("translated messages from operator stay translated after reload", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor 11" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
    });
    const messageId = pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "¿Cómo estás?",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    patch(mailModels.MailMessage.prototype, {
        _store_message_fields(res) {
            super._store_message_fields(...arguments);
            // mock: the translation stored in the language of the visitor
            res.attr("translationValue", ["markup", "How are you?"], {
                predicate: (m) => m.id === messageId,
            });
            res.attr("translationSource", "Spanish", { predicate: (m) => m.id === messageId });
        },
    });
    expirableStorage.setItem(
        "im_livechat.saved_state",
        JSON.stringify({
            store: { "discuss.channel": [{ id: channelId }] },
            persisted: true,
            livechatUserId: serverState.publicUserId,
        })
    );
    setupChatHub({ opened: [channelId] });
    onRpcBefore("/mail/message/translate", () => expect.step("translate_request"));
    await start({
        authenticateAs: { ...pyEnv["mail.guest"].read(guestId)[0], _name: "mail.guest" },
    });
    await waitFor(
        ".o-mail-Message:has(.o-mail-Message-body:text('How are you?')) .o-livechat-Message-translated[title='Translated from Spanish']"
    );
    await hover(".o-mail-Message:contains('How are you?')");
    await click(".o-mail-Message:contains('How are you?') [title='Expand']");
    await click(".o-dropdown-item:contains('Initial Language')");
    await contains(".o-mail-Message-body:text('¿Cómo estás?')");
    expect.verifySteps([]);
});
