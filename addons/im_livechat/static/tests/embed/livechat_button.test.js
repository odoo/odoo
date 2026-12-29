import {
    defineLivechatModels,
    loadDefaultEmbedConfig,
} from "@im_livechat/../tests/livechat_test_helpers";
import { click, setupChatHub, start, startServer } from "@mail/../tests/mail_test_helpers";
import { storeHandlerRegistry } from "@mail/../tests/mock_server/store_handler";
import { describe, test } from "@odoo/hoot";
import { waitFor, waitForNone } from "@odoo/hoot-dom";
import { Command, serverState } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { openClosePersistedChannel } from "./im_livechat_embed_shared_tests";

describe.current.tags("desktop");
defineLivechatModels();

test("open/close temporary channel", async () => {
    await startServer();
    await loadDefaultEmbedConfig();
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await waitFor(".o-livechat-LivechatButton[aria-label='Chat with us']:count(1)");
    await waitFor(
        ".o-livechat-LivechatButton [data-icon='mode_comment'][aria-hidden='true']:count(1)"
    );
    await click(".o-livechat-LivechatButton");
    await waitFor(".o-mail-ChatWindow:count(1)");
    await waitForNone(".o-livechat-LivechatButton");
    await click("[title*='Close Chat Window']");
    await waitForNone(".o-mail-ChatWindow");
    await waitFor(".o-livechat-LivechatButton:count(1)");
});

test("open/close persisted channel", openClosePersistedChannel);

test("livechat not available", async () => {
    await startServer();
    await loadDefaultEmbedConfig();
    patch(storeHandlerRegistry.handlers, {
        store_init_livechat(store) {
            super.store_init_livechat(...arguments);
            store.add_global_values({ livechat_available: false });
        },
    });
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await waitFor(".o-mail-ChatHub:count(1)");
    await waitForNone(".o-livechat-LivechatButton");
});

test("clicking on notification opens the chat", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    const btnAndTextRuleId = pyEnv["im_livechat.channel.rule"].create({
        action: "display_button_and_text",
    });
    patch(storeHandlerRegistry.handlers, {
        store_init_livechat(store) {
            super.store_init_livechat(...arguments);
            store.add(pyEnv["im_livechat.channel.rule"].browse(btnAndTextRuleId), {
                action: "display_button_and_text",
            });
            store.add_global_values({ livechat_rule: btnAndTextRuleId });
        },
    });
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await waitFor(
        ".o-livechat-LivechatButton:not([aria-label]):has(:text('Need help? Chat with us.')):count(1)"
    );
    await waitFor(
        ".o-livechat-LivechatButton [data-icon='mode_comment'][aria-hidden='true']:count(1)"
    );
    await click(".o-livechat-LivechatButton-notification", {
        text: "Need help? Chat with us.",
    });
    await waitFor(".o-mail-ChatWindow:count(1)");
});

test("can start a new live chat when acting as an agent in active live chats", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
    });
    setupChatHub({ opened: [channelId] });
    await start();
    await waitFor(".o-mail-ChatWindow:count(1)");
    await waitFor(".o-livechat-LivechatButton:count(1)");
});
