import { expirableStorage } from "@im_livechat/core/common/expirable_storage";
import {
    defineLivechatModels,
    loadDefaultEmbedConfig,
} from "@im_livechat/../tests/livechat_test_helpers";
import {
    click,
    onRpcBefore,
    patchUiSize,
    setupChatHub,
    SIZES,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { storeHandlerRegistry } from "@mail/../tests/mock_server/store_handler";
import { toRawValue } from "@mail/utils/common/local_storage";
import { describe, expect, test } from "@odoo/hoot";
import { waitFor, waitForNone } from "@odoo/hoot-dom";
import { mockTouch } from "@odoo/hoot-mock";
import { Command, patchWithCleanup, serverState } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineLivechatModels();

const LANGUAGES = {
    translationDefaultLang: "en",
    translationLanguages: [
        ["en", "English"],
        ["es", "Spanish"],
        ["fr", "French"],
        ["he", "Hebrew"],
    ],
};

/**
 * @param {Object} [param0]
 * @param {boolean} [param0.hasAgentLanguages]
 * @param {() => Object|undefined} [param0.onLanguages] store values of the languages, none when they failed to load
 * @param {string} [param0.pickedLang] language picked before the page is loaded
 */
async function startVisitorTranslation({
    hasAgentLanguages = true,
    onLanguages = () => LANGUAGES,
    pickedLang,
} = {}) {
    patchWithCleanup(storeHandlerRegistry.handlers, {
        store_translate_languages(store) {
            const values = onLanguages();
            if (values) {
                store.add_global_values(values);
            }
        },
    });
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const [, frenchId, spanishId] = pyEnv["res.lang"].create([
        { code: "en_US", name: "English" },
        { code: "fr_FR", name: "French" },
        { code: "es_ES", name: "Spanish" },
    ]);
    pyEnv["res.partner"].write([serverState.partnerId], { lang: "en_US" });
    if (hasAgentLanguages) {
        pyEnv["res.users"].write([serverState.userId], {
            livechat_lang_ids: [frenchId, spanishId],
        });
    }
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "¿Cómo estás?",
        model: "discuss.channel",
        res_id: channelId,
    });
    expirableStorage.setItem(
        "im_livechat.saved_state",
        JSON.stringify({
            store: { "discuss.channel": [{ id: channelId }] },
            persisted: true,
            livechatUserId: serverState.publicUserId,
        })
    );
    if (pickedLang) {
        localStorage.setItem(
            `mail.thread,discuss.channel AND ${channelId}:livechatTranslationLang`,
            toRawValue(pickedLang)
        );
    }
    setupChatHub({ opened: [channelId] });
    await start({
        authenticateAs: { ...pyEnv["mail.guest"].read(guestId)[0], _name: "mail.guest" },
    });
}

function onTranslate() {
    onRpcBefore("/mail/message/translate", ({ message_ids, target_lang }) => {
        expect.step(`translate ${message_ids.length} message into ${target_lang}`);
        return Object.fromEntries(
            message_ids.map((id) => [id, { body: "<p>Comment ça va ?</p>", lang_name: "Spanish" }])
        );
    });
}

test("visitor sees the languages of the agent and the one messages are translated into", async () => {
    await startVisitorTranslation();
    await waitFor(
        ".o-livechat-LivechatTranslationNotice:has(:text('Mitchell Admin speaks English, French, Spanish.'))"
    );
    await waitFor(
        ".o-livechat-LivechatTranslationNotice-lang:text('Messages you receive are translated into English')"
    );
});

test("visitor translates the messages into the language picked in the header", async () => {
    onTranslate();
    await startVisitorTranslation();
    await waitFor(".o-mail-Message-content:has(:text('¿Cómo estás?'))");
    await click(".o-mail-ChatWindow-header .o-mail-ActionList-button[title='Translate']");
    await click(".o-livechat-LivechatTranslationMenu [data-lang='fr']");
    await expect.waitForSteps(["translate 1 message into fr"]);
    await waitFor(
        ".o-mail-Message-content:has(:text('Comment ça va ?')) .o-livechat-Message-translated[title='Translated from Spanish to French']"
    );
    await waitFor(
        ".o-mail-Message-content:has(:text('Comment ça va ?')):not(:text(/Translated from/))"
    );
    await waitFor(
        ".o-livechat-LivechatTranslationNotice-lang:text('Messages you receive are translated into French')"
    );
    await waitFor(".o-livechat-Message-translation[dir='ltr'] .o-livechat-Message-translated");
    await click(".o-mail-ChatWindow-header .o-mail-ActionList-button[title='Translate']");
    await click(".o-livechat-LivechatTranslationMenu [data-lang='he']");
    await expect.waitForSteps(["translate 1 message into he"]);
    await waitFor(".o-livechat-Message-translation[dir='rtl'] .o-livechat-Message-translated");
});

test("messages are loaded with their translation in the language picked before a reload", async () => {
    onTranslate();
    patchWithCleanup(storeHandlerRegistry.handlers, {
        store_get_discuss_channel_messages(store, { channel_id, translation_lang }) {
            super.store_get_discuss_channel_messages(...arguments);
            expect.step(`load messages in ${translation_lang}`);
            const MailMessage = this.env["mail.message"];
            store.add(
                MailMessage.browse(MailMessage.search([["res_id", "=", channel_id]])),
                (res) => {
                    res.attr("translationValue", ["markup", "<p>Comment ça va ?</p>"]);
                    res.attr("translationSource", "Spanish");
                }
            );
        },
    });
    await startVisitorTranslation({ pickedLang: "fr" });
    await expect.waitForSteps(["load messages in fr"]);
    await waitFor(
        ".o-mail-Message-content:has(:text('Comment ça va ?')) .o-livechat-Message-translated[title='Translated from Spanish to French']"
    );
});

test("language messages are translated into is pinned under View Original", async () => {
    onTranslate();
    await startVisitorTranslation();
    await click(
        ".o-mail-ChatWindow-header .o-mail-ActionList-button[title='Translate'][aria-expanded='false']"
    );
    await waitFor(
        ".o-livechat-LivechatTranslationMenu .o-dropdown-item:eq(1)[aria-checked='true']:text('English')"
    );
    await waitForNone(".o-livechat-LivechatTranslationMenu-languages [data-lang='en']");
    await waitFor(
        ".o-livechat-LivechatTranslationMenu-languages .o-dropdown-item:eq(0):text('French')"
    );
    await waitFor(
        ".o-livechat-LivechatTranslationMenu-languages .o-dropdown-item:eq(1):text('Hebrew')"
    );
    await waitFor(
        ".o-livechat-LivechatTranslationMenu-languages .o-dropdown-item:eq(2):text('Spanish')"
    );
    await click(".o-livechat-LivechatTranslationMenu [data-lang='fr']");
    await expect.waitForSteps(["translate 1 message into fr"]);
    await click(".o-mail-ChatWindow-header .o-mail-ActionList-button[title='Translate']");
    await waitFor(
        ".o-livechat-LivechatTranslationMenu .o-dropdown-item:eq(1)[aria-checked='true']:text('French')"
    );
    await waitFor(".o-livechat-LivechatTranslationMenu-languages [data-lang='en']");
    await waitForNone(".o-livechat-LivechatTranslationMenu-languages [data-lang='fr']");
});

test("agent languages are not shown when the agent did not set them", async () => {
    await startVisitorTranslation({ hasAgentLanguages: false });
    await waitFor(
        ".o-livechat-LivechatTranslationNotice-lang:text('Messages you receive are translated into English')"
    );
    await waitForNone(".o-livechat-LivechatTranslationNotice:text(/Mitchell Admin speaks/)");
});

test("visitor goes back to the original messages from the notice", async () => {
    onTranslate();
    await startVisitorTranslation();
    await click(
        ".o-mail-ChatWindow-header .o-mail-ActionList-button[title='Translate'][aria-expanded='false']"
    );
    await click(".o-livechat-LivechatTranslationMenu [data-lang='fr']");
    await expect.waitForSteps(["translate 1 message into fr"]);
    await waitFor(".o-mail-Message-content:has(:text('Comment ça va ?'))");
    await click(".o-livechat-LivechatTranslationNotice-lang");
    await click(".o-livechat-LivechatTranslationMenu .o-dropdown-item:text('View Original')");
    await waitFor(".o-mail-Message-content:has(:text('¿Cómo estás?'))");
    await waitFor(".o-livechat-LivechatTranslationNotice:text(/Mitchell Admin speaks/)");
    await waitForNone(".o-livechat-LivechatTranslationNotice-lang");
});

test("original messages are checked when there is no language to translate into", async () => {
    await startVisitorTranslation({
        onLanguages: () => ({ ...LANGUAGES, translationDefaultLang: null }),
    });
    await waitFor(".o-livechat-LivechatTranslationNotice:text(/Mitchell Admin speaks/)");
    await click(".o-mail-ChatWindow-header .o-mail-ActionList-button[title='Translate']");
    await waitFor(
        ".o-livechat-LivechatTranslationMenu .o-dropdown-item[aria-checked='true']:text('View Original')"
    );
});

test("on a small screen, languages that failed to load are requested again when the menu opens from the actions menu", async () => {
    mockTouch(true);
    patchUiSize({ size: SIZES.SM });
    let failed = false;
    await startVisitorTranslation({
        onLanguages: () => {
            expect.step("load languages");
            if (!failed) {
                failed = true;
                return;
            }
            return LANGUAGES;
        },
    });
    await expect.waitForSteps(["load languages"]);
    await click(".o-mail-ChatWindow-header [title='Open Actions Menu']");
    await click(".o-dropdown--menu button[name='translate']");
    await expect.waitForSteps(["load languages"]);
    await waitFor(".o-livechat-LivechatTranslationMenu [data-lang='fr']:text('French')");
});
