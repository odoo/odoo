import { useSubEnv } from "@web/owl2/utils";
import {
    deleteBackward,
    insertSpace,
    pasteHtml,
    pasteText,
    tripleClick,
} from "@html_editor/../tests/_helpers/user_actions";

import {
    SIZES,
    click,
    contains as mailContains,
    defineMailModels,
    dragenterFiles,
    dropFiles,
    focus,
    hover,
    inputFiles,
    onRpcBefore,
    openDiscuss,
    openFormView,
    pasteFiles,
    patchUiSize,
    registerArchs,
    scroll,
    setIndexedDB,
    setupChatHub,
    start,
    startServer,
    triggerHotkey,
} from "@mail/../tests/mail_test_helpers";
import {
    containsSelectionInComposer,
    containsTextInComposer,
    getEditorFromComposerEl,
    insertTextInComposer,
    setSelectionInComposer,
} from "@mail/../tests/mail_test_helpers_composer";
import { htmlInsertText } from "@mail/../tests/mail_test_helpers_html";
import { advanceTime, describe, expect, queryFirst, test } from "@odoo/hoot";
import { animationFrame, tick } from "@odoo/hoot-mock";
import { Component, markup, onMounted, onWillStart, proxy, xml } from "@odoo/owl";
import {
    Command,
    contains,
    defineActions,
    destroyApp,
    getMockEnv,
    getService,
    assignDialogTestEnv,
    mountWithCleanup,
    onRpc,
    serverState,
    withUser,
} from "@web/../tests/web_test_helpers";
import { range } from "@web/core/utils/numbers";
import { patch } from "@web/core/utils/patch";
import { getOrigin } from "@web/core/utils/urls";

import { Composer, MENTION_AMOUNT_WARNING } from "@mail/core/common/composer";
import { RecordLinkPlugin } from "@mail/core/common/record_link_plugin";
import {
    click as hootClick,
    manuallyDispatchProgrammaticEvent,
    press,
    waitFor,
    waitForNone,
    waitUntil,
} from "@odoo/hoot-dom";
import { MailComposerFormController } from "@mail/chatter/web/mail_composer_form";
import { getIndexedDB } from "../mail_test_helpers";
import { waitNotifications } from "@bus/../tests/bus_test_helpers";

describe.current.tags("desktop");
defineMailModels();

function cut(editor) {
    const clipboardData = new DataTransfer();
    const cutEvent = new ClipboardEvent("cut", { clipboardData });
    editor.editable.dispatchEvent(cutEvent);
    return clipboardData;
}

test("composer text input: basic rendering when posting a message", async () => {
    await startServer();
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await contains("button:text('Send message'):enabled:count(1)").click();
    await waitFor(
        ".o-mail-Composer-html .o-we-hint[o-we-hint-text='Send a message to all followers and selected contacts…']:count(1)"
    );
});

test("composer text input: basic rendering when logging note", async () => {
    await startServer();
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await contains("button:text('Log note'):enabled:count(1)").click();
    await waitFor(
        ".o-mail-Composer-html .o-we-hint[o-we-hint-text='Log an internal note…']:count(1)"
    );
});

test("composer text input: basic rendering when linked thread is a discuss.channel", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "dofus-disco" });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer:count(1)");
    await waitFor(".o-mail-Composer-html:count(1)");
});

test("[text composer] composer text input placeholder should contain channel name when thread does not have specific correspondent", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "General",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        ".o-mail-Composer-html.odoo-editor-editable .o-we-hint[o-we-hint-text='Message #General…']:count(1)"
    );
});

test.tags("html composer");
test("composer text input placeholder should contain channel name when thread does not have specific correspondent", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "General",
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await waitFor(
        ".o-mail-Composer-html.odoo-editor-editable .o-we-hint[o-we-hint-text='Message #General…']:count(1)"
    );
});

test("[text composer] composer input placeholder in channel thread", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
    });
    const subchannelID = pyEnv["discuss.channel"].create({
        name: "ThreadFromGeneral",
        parent_channel_id: channelId,
    });
    await start();
    await openDiscuss(subchannelID);
    await waitFor(
        ".o-mail-Composer-html.odoo-editor-editable .o-we-hint[o-we-hint-text='Message \"ThreadFromGeneral\"']:count(1)"
    );
});

test.tags("html composer");
test("composer input placeholder in channel thread", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
    });
    const subchannelID = pyEnv["discuss.channel"].create({
        name: "ThreadFromGeneral",
        parent_channel_id: channelId,
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(subchannelID);
    await waitFor(
        ".o-mail-Composer-html.odoo-editor-editable .o-we-hint[o-we-hint-text='Message \"ThreadFromGeneral\"']:count(1)"
    );
});

test("[text composer] add an emoji", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "swamp-safari" });
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Add Emojis']:count(1)").click();
    await contains(".o-Emoji:text('😤'):count(1)").click();
    await waitFor(".o-mail-Composer-html.odoo-editor-editable:text('😤'):count(1)");
});

test.tags("html composer");
test("add an emoji", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "swamp-safari" });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await contains("button[title='Add Emojis']:count(1)").click();
    await contains(".o-Emoji:text('😤'):count(1)").click();
    await waitFor(".o-mail-Composer-html.odoo-editor-editable:text('😤'):count(1)");
});

test.tags("html composer");
test("press Enter with emoji suggestions inserts emoji and does not send", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "swamp-safari" });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", ":smil");
    await waitFor(".o-we-SuggestionList .o-navigable:has(:text('😃')):count(1)");
    await press("Enter");
    await containsTextInComposer(".o-mail-Composer", "😃");
});

test("[text composer] emojis are auto-substituted from text", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", ":)");
    await containsTextInComposer(".o-mail-Composer", "😊");
    await press("Enter");
    await waitFor(".o-mail-Message-body:text('😊'):count(1)");
    await insertTextInComposer(".o-mail-Composer", "x'D");
    await containsTextInComposer(".o-mail-Composer", "😂");
    await press("Enter");
    await waitFor(".o-mail-Message-body:text('😂'):count(1)");
    await insertTextInComposer(".o-mail-Composer", ">:)");
    await containsTextInComposer(".o-mail-Composer", "😈");
    await press("Enter");
    await waitFor(".o-mail-Message-body:text('😈'):count(1)");
});

test.tags("html composer");
test("emojis are auto-substituted from text", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", ":)");
    await containsTextInComposer(".o-mail-Composer", "😊");
    await press("Enter");
    await waitFor(".o-mail-Message-body:text('😊'):count(1)");
    await insertTextInComposer(".o-mail-Composer", "x'D");
    await containsTextInComposer(".o-mail-Composer", "😂");
    await press("Enter");
    await waitFor(".o-mail-Message-body:text('😂'):count(1)");
    await insertTextInComposer(".o-mail-Composer", ">:)");
    await containsTextInComposer(".o-mail-Composer", "😈");
    await press("Enter");
    await waitFor(".o-mail-Message-body:text('😈'):count(1)");
});

test.tags("focus required");
test("[text composer] Exiting emoji picker brings the focus back to the Composer textarea", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Add Emojis']:count(1)").click();
    await waitFor(".o-mail-Composer-html.odoo-editor-editable:not(:focus):count(1)");
    triggerHotkey("Escape");
    await waitFor(".o-mail-Composer-html.odoo-editor-editable:focus:count(1)");
});

test.tags("focus required", "html composer");
test("Exiting emoji picker brings the focus back to the Composer textarea", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await contains("button[title='Add Emojis']:count(1)").click();
    await waitFor(".o-mail-Composer-html.odoo-editor-editable:not(:focus):count(1)");
    triggerHotkey("Escape");
    await waitFor(".o-mail-Composer-html.odoo-editor-editable:focus:count(1)");
});

test("[text composer] add an emoji after some text", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "beyblade-room" });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "Blabla");
    await containsTextInComposer(".o-mail-Composer", "Blabla");
    await contains("button[title='Add Emojis']:count(1)").click();
    await contains(".o-Emoji:text('🤑'):count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "Blabla🤑");
});

test.tags("html composer");
test("add an emoji after some text", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "beyblade-room" });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "Blabla");
    await containsTextInComposer(".o-mail-Composer", "Blabla");
    await contains("button[title='Add Emojis']:count(1)").click();
    await contains(".o-Emoji:text('🤑'):count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "Blabla🤑");
});

test("add emoji replaces (keyboard) text selection", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "pétanque-tournament-14" });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "Blabla");
    await containsTextInComposer(".o-mail-Composer", "Blabla");
    // select all content
    const editor = getEditorFromComposerEl(".o-mail-Composer");
    await tripleClick(editor.editable.querySelector("div.o-paragraph"));
    await animationFrame(); // wait synced with model selection
    await contains("button[title='Add Emojis']:count(1)").click();
    await contains(".o-Emoji:text('🤠'):count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "🤠");
});

test("Cursor is positioned after emoji after adding it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "pétanque-tournament-14" });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "Blabla");
    await setSelectionInComposer(".o-mail-Composer", { start: 2, end: 2 });
    await animationFrame(); // wait synced with model selection
    await contains("button[title='Add Emojis']:count(1)").click();
    await contains(".o-Emoji:text('🤠'):count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "Bl🤠abla");
    await waitForNone(".o-EmojiPicker");
    const expectedPos = 2 + "🤠".length;
    await containsSelectionInComposer(".o-mail-Composer", {
        start: expectedPos,
        end: expectedPos,
    });
});

test("canned response delimiter from the More dropdown is inserted at the cursor", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "pétanque-tournament-14" });
    await start();
    getService("mail.store").hasCannedResponses = true;
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "Blabla");
    await setSelectionInComposer(".o-mail-Composer", { start: 2, end: 2 });
    await animationFrame(); // wait synced with model selection
    await click(".o-mail-Composer button[title='More Actions']");
    await click(".o-dropdown-item:text('Insert Canned Response')");
    await containsTextInComposer(".o-mail-Composer", "Bl ::abla");
});

test("canned response delimiter is inserted without extra space after a space", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "pétanque-tournament-14" });
    await start();
    getService("mail.store").hasCannedResponses = true;
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "Bl abla");
    await setSelectionInComposer(".o-mail-Composer", { start: 3, end: 3 });
    await animationFrame(); // wait synced with model selection
    await click(".o-mail-Composer button[title='More Actions']");
    await click(".o-dropdown-item:text('Insert Canned Response')");
    await containsTextInComposer(".o-mail-Composer", "Bl ::abla");
});

test("selected text is not replaced after cancelling the selection", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "pétanque-tournament-14" });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "Blabla");
    const editor = getEditorFromComposerEl(".o-mail-Composer");
    await tripleClick(editor.editable.querySelector("div.o-paragraph")); // select all content
    await animationFrame(); // wait synced with model selection
    await animationFrame(); // wait synced with model selection
    await hootClick(".o_navbar"); // click away, moving the focus out of the editable
    await animationFrame(); // wait for the composer selection to be cancelled
    await contains("button[title='Add Emojis']:count(1)").click();
    await contains(".o-Emoji:text('🤠'):count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "Blabla🤠");
});

test("emoji is inserted at the cursor after picking a suggestion", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "General",
    });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "Hello world");
    await setSelectionInComposer(".o-mail-Composer", { start: 6, end: 6 });
    await animationFrame(); // wait synced with model selection
    await insertTextInComposer(".o-mail-Composer", "@admin");
    await click(".o-mail-NavigableList-item:text('Mitchell Admin')");
    await click("button[title='Add Emojis']");
    await click(".o-Emoji:text('🤠')");
    await containsTextInComposer(
        ".o-mail-Composer",
        `Hello \uFEFF@Mitchell Admin\uFEFF\u00A0🤠world`
    );
});

test("Selection is kept when changing channel and going back to original channel", async () => {
    const pyEnv = await startServer();
    const [channelId] = pyEnv["discuss.channel"].create([
        { name: "channel1" },
        { name: "channel2" },
    ]);
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "Foo");
    await tripleClick(queryFirst(".o-mail-Composer-html .o-paragraph")); // select all content
    await animationFrame(); // synced with model selection
    await click(".o-mail-NotificationItem:has(:text('channel2'))");
    await mailContains(".o-mail-DiscussContent-threadName", { value: "channel2" });
    await click(".o-mail-NotificationItem:has(:text('channel1'))");
    await mailContains(".o-mail-DiscussContent-threadName", { value: "channel1" });
    await containsTextInComposer(".o-mail-Composer", "Foo");
    await containsSelectionInComposer(".o-mail-Composer", { start: 0, end: "Foo".length });
});

test("click on emoji button, select emoji, then re-click on button should show emoji picker", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "roblox-skateboarding" });
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Add Emojis']:count(1)").click();
    await contains(".o-Emoji:text('👺'):count(1)").click();
    await contains("button[title='Add Emojis']:count(1)").click();
    await waitFor(".o-EmojiPicker:count(1)");
});

test("keep emoji picker scroll value when re-opening it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "roblox-carsurfing" });
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Add Emojis']:count(1)").click();
    // requires an extra delay (give time for auto scroll before setting new value)
    await mailContains(".o-EmojiPicker-content", { scroll: 0 });
    await scroll(".o-EmojiPicker-content", 150);
    await contains("button[title='Add Emojis']:count(1)").click();
    await waitForNone(".o-EmojiPicker-content");
    await contains("button[title='Add Emojis']:count(1)").click();
    await mailContains(".o-EmojiPicker-content", { scroll: 150 });
});

test("reset emoji picker scroll value after an emoji is picked", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "roblox-fingerskating" });
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Add Emojis']:count(1)").click();
    // requires an extra delay (give time for auto scroll before setting new value)
    await mailContains(".o-EmojiPicker-content", { scroll: 0 });
    await scroll(".o-EmojiPicker-content", 150);
    await contains(".o-Emoji:text('😎'):count(1)").click();
    await contains("button[title='Add Emojis']:count(1)").click();
    await mailContains(".o-EmojiPicker-content", { scroll: 0 });
});

test("keep emoji picker scroll value independent if two or more different emoji pickers are used", async () => {
    const pyEnv = await startServer();
    const channelIds = pyEnv["discuss.channel"].create([
        { name: "roblox-jaywalking" },
        { name: "Sales" },
    ]);
    setupChatHub({ opened: channelIds });
    await start();
    await click("button[title='Add Emojis']", {
        parent: [".o-mail-ChatWindow:has(:text('Sales'))"],
    });
    // requires an extra delay (give time for auto scroll before setting new value)
    await mailContains(".o-EmojiPicker-content", { scroll: 0 });
    await scroll(".o-EmojiPicker-content", 200);
    await mailContains(".o-EmojiPicker-content", { scroll: 200 });
    await click("button[title='Add Emojis']", {
        parent: [".o-mail-ChatWindow:has(:text('Sales'))"],
    });
    await waitForNone(".o-EmojiPicker-content");
    await click("button[title='Add Emojis']", {
        parent: [".o-mail-ChatWindow:has(:text('roblox-jaywalking'))"],
    });
    // requires an extra delay (give time for auto scroll before setting new value)
    await mailContains(".o-EmojiPicker-content", { scroll: 0 });
    await scroll(".o-EmojiPicker-content", 150);
    await mailContains(".o-EmojiPicker-content", { scroll: 150 });
    await click("button[title='Add Emojis']", {
        parent: [".o-mail-ChatWindow:has(:text('roblox-jaywalking'))"],
    });
    await click("button[title='Add Emojis']", {
        parent: [".o-mail-ChatWindow:has(:text('Sales'))"],
    });
    await mailContains(".o-EmojiPicker-content", { scroll: 200 });
});

test("composer text input cleared on message post", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "au-secours-aidez-moi" });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "test message");
    await waitFor(".o-mail-Composer-html:text('test message'):count(1)");
    await press("Enter");
    await waitFor(".o-mail-Message:count(1)");
    await mailContains(".o-mail-Composer-html", { textContent: "" });
});

test("[text composer] send message only once when ENTER twice quickly", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "nether-picnic" });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "test message");
    press("Enter");
    press("Enter");
    await waitFor(".o-mail-Message:count(1)");
});

test.tags("html composer");
test("send message only once when ENTER twice quickly", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "nether-picnic" });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "test message");
    press("Enter");
    press("Enter");
    await waitFor(".o-mail-Message:count(1)");
});

test("Show send button in mobile", async () => {
    const pyEnv = await startServer();
    patchUiSize({ size: SIZES.SM });
    pyEnv["discuss.channel"].create({ name: "minecraft-wii-u" });
    await start();
    await openDiscuss();
    await contains("button:text('Channels'):count(1)").click();
    await contains(".o-mail-NotificationItem-name:text('minecraft-wii-u'):count(1)").click();
    await waitFor(".o-mail-Composer button[title='Send']:count(1)");
    await waitFor(".o-mail-Composer button[title='Send'] i[data-icon='send']:count(1)");
});

test("composer textarea content is retained when changing channel then going back", async () => {
    const pyEnv = await startServer();
    const [channelId] = pyEnv["discuss.channel"].create([
        { name: "minigolf-galaxy-iv" },
        { name: "epic-shrek-lovers" },
    ]);
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "According to all known laws of aviation,");
    await contains(".o-mail-NotificationItem:has(:text('epic-shrek-lovers')):count(1)").click();
    await waitFor(
        ".o-mail-Composer-html .o-we-hint[o-we-hint-text='Message #epic-shrek-lovers…']:count(1)"
    );
    await containsTextInComposer(".o-mail-Composer", "");
    await contains(".o-mail-NotificationItem:has(:text('minigolf-galaxy-iv')):count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "According to all known laws of aviation,");
    await insertTextInComposer(".o-mail-Composer", "", { replace: true });
    await waitFor(
        ".o-mail-Composer-html .o-we-hint[o-we-hint-text='Message #minigolf-galaxy-iv…']:count(1)"
    );
});

test("add an emoji after a partner mention", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        email: "testpartner@odoo.com",
        name: "TestPartner",
    });
    const channelId = pyEnv["discuss.channel"].create({
        name: "Mario Party",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await containsTextInComposer(".o-mail-Composer", "");
    await insertTextInComposer(".o-mail-Composer", "@Te");
    await contains(".o-mail-Composer-suggestion:count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@TestPartner\uFEFF\u00A0");
    await contains("button[title='Add Emojis']:count(1)").click();
    await contains(".o-Emoji:text('😊'):count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@TestPartner\uFEFF\u00A0😊");
});

test("pending mentions are kept when toggling composer", async () => {
    await startServer();
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await click("button:text('Send message')");
    await insertTextInComposer(".o-mail-Composer", "@");
    await click(".o-mail-Composer-suggestion strong:text('Mitchell Admin')");
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@Mitchell Admin\uFEFF\u00A0");
    await click("button:text('Send message')");
    await waitForNone(".o-mail-Composer");
    await click("button:text('Send message')");
    await click(".o-mail-Composer-send:enabled");
    await waitFor(".o-mail-Message-body a.o_mail_redirect:text('@Mitchell Admin'):count(1)");
});

test("composer suggestion should match with input selection", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        email: "testpartner@odoo.com",
        name: "Luigi",
    });
    const channelId = pyEnv["discuss.channel"].create({
        name: "Mario Party",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer:count(1)");
    await containsTextInComposer(".o-mail-Composer", "");
    await insertTextInComposer(".o-mail-Composer", "@");
    await waitFor(".o-mail-Composer-suggestion:has(:text('Luigi')):count(1)");
    await setSelectionInComposer(".o-mail-Composer", {
        start: queryFirst(".o-mail-Composer-html").textContent.length,
        end: queryFirst(".o-mail-Composer-html").textContent.length,
    });
    await waitFor(".o-mail-Composer-suggestion:has(:text('Luigi')):count(1)");
});

test('[text composer] do not post message on channel with "SHIFT-Enter" keyboard shortcut', async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "Test");
    await waitForNone(".o-mail-Message");
    triggerHotkey("shift+Enter");
    await tick(); // weak test, no guarantee that we waited long enough for the potential message to be posted
    await waitForNone(".o-mail-Message");
});

test.tags("html composer");
test("do not post message on channel with 'SHIFT-Enter' keyboard shortcut", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "Test");
    await waitForNone(".o-mail-Message");
    triggerHotkey("shift+Enter");
    await tick(); // Wait for potential message posting
    await waitForNone(".o-mail-Message");
});

test('[text composer] post message on channel with "Enter" keyboard shortcut', async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "Test");
    await waitForNone(".o-mail-Message");
    await press("Enter");
    await waitFor(".o-mail-Message:count(1)");
    await insertTextInComposer(".o-mail-Composer", "test");
    await press("Enter", { isComposing: true });
    await animationFrame();
    await waitFor(".o-mail-Message:count(1)");
});

test.tags("html composer");
test("post message on channel with 'Enter' keyboard shortcut", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "Test");
    await waitForNone(".o-mail-Message");
    await press("Enter");
    await waitFor(".o-mail-Message:count(1)");
    await insertTextInComposer(".o-mail-Composer", "test");
    await press("Enter", { isComposing: true });
    await animationFrame();
    await waitFor(".o-mail-Message:count(1)");
});

/** @param {HTMLElement} editable */
async function pressShiftEnter(editable) {
    await press("shift+Enter");
    // the browser follows a Shift+Enter keydown with this input
    await manuallyDispatchProgrammaticEvent(editable, "beforeinput", {
        inputType: "insertLineBreak",
    });
}

test.tags("html composer");
test("Shift+Enter adds a list item or leaves the list from an empty one, Enter posts the list", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    const composerService = getService("mail.composer");
    composerService.setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html.odoo-editor-editable");
    const editor = {
        document,
        editable: document.querySelector(".o-mail-Composer-html.odoo-editor-editable"),
    };
    await htmlInsertText(editor, "-");
    await insertSpace(editor);
    await htmlInsertText(editor, "Apple");
    await waitFor(".o-mail-Composer-html ul > li:only-child:text('Apple')");
    await pressShiftEnter(editor.editable);
    await htmlInsertText(editor, "Banana");
    await waitFor(".o-mail-Composer-html ul > li:first-child:text('Apple')");
    await waitFor(".o-mail-Composer-html ul > li:last-child:text('Banana')");
    await pressShiftEnter(editor.editable);
    await pressShiftEnter(editor.editable);
    await htmlInsertText(editor, "Total");
    await waitFor(".o-mail-Composer-html ul + *:text('Total')");
    await press("Enter");
    await waitFor(".o-mail-Message-body ul > li:first-child:text('Apple')");
    await waitFor(".o-mail-Message-body ul > li:last-child:text('Banana')");
    await waitFor(".o-mail-Message-body ul + *:text('Total')");
});

test.tags("html composer");
test("Backspace right after a list shorthand keeps the typed text", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    const composerService = getService("mail.composer");
    composerService.setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html.odoo-editor-editable");
    const editor = {
        document,
        editable: document.querySelector(".o-mail-Composer-html.odoo-editor-editable"),
    };
    await htmlInsertText(editor, "-");
    await insertSpace(editor);
    await waitFor(".o-mail-Composer-html ul > li:only-child");
    await press("Backspace");
    await htmlInsertText(editor, "not a list");
    await waitFor(".o-mail-Composer-html > .o-paragraph:only-child:text('- not a list')");
});

test.tags("html composer");
test("Backspace right after a list shorthand on a later line keeps the typed text", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    const composerService = getService("mail.composer");
    composerService.setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html.odoo-editor-editable");
    const editor = {
        document,
        editable: document.querySelector(".o-mail-Composer-html.odoo-editor-editable"),
    };
    await htmlInsertText(editor, "Groceries:");
    await pressShiftEnter(editor.editable);
    await htmlInsertText(editor, "-");
    await insertSpace(editor);
    await waitFor(".o-mail-Composer-html *:text('Groceries:') + ul > li:only-child");
    await press("Backspace");
    await htmlInsertText(editor, "pepper");
    await waitFor(".o-mail-Composer-html > .o-paragraph:only-child:contains('- pepper')");
});

test.tags("html composer");
test("Backspace in an empty list item leaves the list", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    const composerService = getService("mail.composer");
    composerService.setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html.odoo-editor-editable");
    const editor = {
        document,
        editable: document.querySelector(".o-mail-Composer-html.odoo-editor-editable"),
    };
    await htmlInsertText(editor, "-");
    await insertSpace(editor);
    await htmlInsertText(editor, "Apple");
    await pressShiftEnter(editor.editable);
    await waitFor(".o-mail-Composer-html ul > li:first-child:text('Apple') + li:last-child");
    await press("Backspace");
    await htmlInsertText(editor, "Total");
    await waitFor(".o-mail-Composer-html ul > li:only-child:text('Apple')");
    await waitFor(".o-mail-Composer-html ul + *:text('Total')");
});

test.tags("html composer");
test("a list can be started again after posting a message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    const composerService = getService("mail.composer");
    composerService.setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html.odoo-editor-editable");
    const editor = {
        document,
        editable: document.querySelector(".o-mail-Composer-html.odoo-editor-editable"),
    };
    await htmlInsertText(editor, "-");
    await insertSpace(editor);
    await htmlInsertText(editor, "Apple");
    await press("Enter");
    await waitFor(".o-mail-Message-body ul > li:only-child:text('Apple')");
    await htmlInsertText(editor, "-");
    await insertSpace(editor);
    await htmlInsertText(editor, "Banana");
    await waitFor(".o-mail-Composer-html ul > li:only-child:text('Banana')");
});

test.tags("html composer");
test("Backspace after turning a shorthand list into a numbered one leaves the list", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    const composerService = getService("mail.composer");
    composerService.setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html.odoo-editor-editable");
    const editor = {
        document,
        editable: document.querySelector(".o-mail-Composer-html.odoo-editor-editable"),
    };
    await htmlInsertText(editor, "-");
    await insertSpace(editor);
    await waitFor(".o-mail-Composer-html ul > li:only-child");
    await press("control+shift+7");
    await waitFor(".o-mail-Composer-html ol > li:only-child");
    await press("Backspace");
    await htmlInsertText(editor, "Apple");
    await waitFor(".o-mail-Composer-html > .o-paragraph:only-child:text('Apple')");
});

test("Can handle leave notification from unknown member", async () => {
    const pyEnv = await startServer();
    const userId = pyEnv["res.users"].create({ name: "Dobby" });
    const partnerId = pyEnv["res.partner"].create({ name: "Dobby", user_ids: [userId] });
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await withUser(userId, () =>
        getService("orm").call("discuss.channel", "action_unfollow", [channelId])
    );
    await waitFor(".o-discuss-ChannelMember:text('Mitchell Admin'):count(1)");
    await waitForNone(".o-discuss-ChannelMember:text('Dobby')");
});

test("Can post suggestions", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "@Mi");
    await waitFor(".o-mail-Composer-suggestion strong:count(1)");
    triggerHotkey("Enter");
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@Mitchell Admin\uFEFF\u00A0");
    triggerHotkey("Enter");
    await waitFor(".o-mail-Message .o_mail_redirect:count(1)");
});

test("[text composer] composer text input placeholder should contain correspondent name when thread has exactly one correspondent", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Marc Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        ".o-mail-Composer-html.odoo-editor-editable .o-we-hint[o-we-hint-text='Message Marc Demo…']:count(1)"
    );
});

test.tags("html composer");
test("composer text input placeholder should contain correspondent name when thread has exactly one correspondent", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Marc Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await waitFor(
        ".o-mail-Composer-html.odoo-editor-editable .o-we-hint[o-we-hint-text='Message Marc Demo…']:count(1)"
    );
});

test.tags("focus required");
test("[text composer] quick edit last self-message from UP arrow", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    pyEnv["mail.message"].create([
        {
            author_id: serverState.partnerId,
            body: "Test-1",
            attachment_ids: [],
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: serverState.partnerId,
            body: "Test-2",
            attachment_ids: [],
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message-content:text('Test-1'):count(1)");
    await waitFor(".o-mail-Message-content:text('Test-2'):count(1)");
    await waitForNone(".o-mail-Message .o-mail-Composer");
    triggerHotkey("ArrowUp");
    await waitFor(
        ".o-mail-Message .o-mail-Composer-html.odoo-editor-editable:text('Test-2'):count(1)"
    );
    triggerHotkey("Escape");
    await waitForNone(".o-mail-Message .o-mail-Composer");
    await waitFor(".o-mail-Composer-html.odoo-editor-editable:focus:count(1)");
    // non-empty composer should not trigger quick edit
    let editor = getEditorFromComposerEl(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "Shrek");
    await containsTextInComposer(".o-mail-Composer", "Shrek");
    triggerHotkey("ArrowUp");
    // Navigable List relies on useEffect, which behaves with 2 animation frames
    // Wait 2 animation frames to make sure it doesn't show quick edit
    await tick();
    await tick();
    await waitForNone(".o-mail-Message .o-mail-Composer");
    // ArrowUp for quick edit last stays on last edit message, does not jump to older messages.
    await focus(editor.editable);
    await press(["ctrl", "a"]);
    deleteBackward(editor);
    await containsTextInComposer(".o-mail-Composer", "");
    triggerHotkey("ArrowUp");
    await waitFor(".o-mail-Message:eq(1) .o-mail-Composer-html:count(1)");
    editor = getEditorFromComposerEl(".o-mail-Message:eq(1) .o-mail-Composer-html");
    await press(["ctrl", "a"]); // CTRL+A selects all — then type replacement text
    deleteBackward(editor);
    triggerHotkey("ArrowUp");
    await containsTextInComposer(".o-mail-Message .o-mail-Composer", "");
    await press(["ctrl", "a"]); // CTRL+A selects all — then type replacement text
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", "edited message");
    triggerHotkey("Enter");
    await waitFor(".o-mail-Message-content:text('edited message (edited)'):count(1)");
});

test.tags("focus required", "html composer");
test("quick edit last self-message from UP arrow", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Test",
        attachment_ids: [],
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message-content:text('Test'):count(1)");
    await waitForNone(".o-mail-Message .o-mail-Composer");
    triggerHotkey("ArrowUp");
    await waitFor(".o-mail-Message .o-mail-Composer:count(1)");
    triggerHotkey("Escape");
    await waitForNone(".o-mail-Message .o-mail-Composer");
    await waitFor(".o-mail-Composer-html:focus:count(1)");
    await insertTextInComposer(".o-mail-Composer", "Shrek");
    triggerHotkey("ArrowUp");
    // Navigable List relies on useEffect, which behaves with 2 animation frames
    // Wait 2 animation frames to make sure it doesn't show quick edit
    await tick();
    await tick();
    await waitForNone(".o-mail-Message .o-mail-Composer");
});

test("Select composer suggestion via Enter does not send the message", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        email: "shrek@odoo.com",
        name: "Shrek",
    });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "@Shrek");
    await waitFor(".o-mail-Composer-suggestion:count(1)");
    triggerHotkey("Enter");
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@Shrek\uFEFF\u00A0");
    // weak test, no guarantee that we waited long enough for the potential message to be posted
    await waitForNone(".o-mail-Message");
});

test("composer: drop attachments", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const text = new File(["hello, world"], "text.txt", { type: "text/plain" });
    const text2 = new File(["hello, worlduh"], "text2.txt", { type: "text/plain" });
    const text3 = new File(["hello, world"], "text3.txt", { type: "text/plain" });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer:count(1)");
    await waitFor(".o-mail-Composer-html:count(1)");
    await waitForNone(".o-Dropzone");
    await waitForNone(".o-mail-AttachmentContainer");
    const files = [text, text2];
    await dragenterFiles(".o-mail-Composer-html", files);
    await waitFor(".o-Dropzone:count(1)");
    await waitForNone(".o-mail-AttachmentContainer");
    await dropFiles(".o-Dropzone", files);
    await waitForNone(".o-Dropzone");
    await waitFor(".o-mail-AttachmentContainer:not(.o-isUploading):count(2)");
    const extraFiles = [text3];
    await dragenterFiles(".o-mail-Composer-html", extraFiles);
    await dropFiles(".o-Dropzone", extraFiles);
    await waitFor(".o-mail-AttachmentContainer:not(.o-isUploading):count(3)");
});

test("composer: add an attachment", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const text = new File(["hello, world"], "text.txt", { type: "text/plain" });
    await start();
    await openDiscuss(channelId);
    await inputFiles(".o-mail-Composer .o_input_file", [text]);
    await waitFor(".o-mail-AttachmentContainer:not(.o-isUploading):contains(text.txt):count(1)");
    await waitFor(".o-mail-Composer-footer .o-mail-AttachmentList:count(1)");
    await waitFor(
        ".o-mail-Composer-footer .o-mail-AttachmentList .o-mail-AttachmentContainer:not(.o-isUploading):contains(text.txt):count(1)"
    );
});

test("composer: send button is disabled if attachment upload is not finished", async () => {
    const pyEnv = await startServer();
    const { promise, resolve } = Promise.withResolvers();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const text = new File(["hello, world"], "text.txt", { type: "text/plain" });
    onRpcBefore("/mail/attachment/upload", async () => await promise);
    await start();
    await openDiscuss(channelId);
    await inputFiles(".o-mail-Composer .o_input_file", [text]);
    await waitFor(".o-mail-AttachmentContainer.o-isUploading:contains(text.txt):count(1)");
    await press("Enter");
    // simulates attachment finishes uploading
    resolve();
    await waitFor(".o-mail-AttachmentContainer:not(.o-isUploading):contains(text.txt):count(1)");
    await waitForNone(".o-mail-AttachmentContainer.o-isUploading");
    await press("Enter");
});

test("remove an attachment from composer does not need any confirmation", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const text = new File(["hello, world"], "text.txt", { type: "text/plain" });
    await start();
    await openDiscuss(channelId);
    await inputFiles(".o-mail-Composer .o_input_file", [text]);
    await waitFor(".o-mail-AttachmentContainer:not(.o-isUploading):contains(text.txt):count(1)");
    await waitFor(".o-mail-Composer-footer .o-mail-AttachmentList:count(1)");
    await click(".o-mail-Attachment-unlink");
    await waitForNone(".o-mail-AttachmentList .o-mail-AttachmentContainer");
});

test("[text composer] composer: paste attachments", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    const text = new File(["hello, world"], "text.txt", { type: "text/plain" });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer-html.odoo-editor-editable:count(1)");
    await waitForNone(".o-mail-AttachmentList .o-mail-AttachmentContainer");
    await pasteFiles(".o-mail-Composer-html.odoo-editor-editable", [text]);
    await waitFor(
        ".o-mail-AttachmentList .o-mail-AttachmentContainer:not(.o-isUploading):contains(text.txt):count(1)"
    );
});

test.tags("html composer");
test("composer: paste attachments", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    const text = new File(["hello, world"], "text.txt", { type: "text/plain" });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer-html.odoo-editor-editable:count(1)");
    await waitForNone(".o-mail-AttachmentList .o-mail-AttachmentContainer");
    await pasteFiles(".o-mail-Composer-html.odoo-editor-editable", [text]);
    await waitFor(
        ".o-mail-AttachmentList .o-mail-AttachmentContainer:not(.o-isUploading):contains(text.txt):count(1)"
    );
});

test.tags("focus required");
test("Replying on a channel should focus composer initially", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "general",
    });
    pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    await start();
    await openDiscuss(channelId);
    await hover(".o-mail-Message");
    await click("[title='Expand']");
    await click(".o-dropdown-item:contains('Reply')");
    await waitFor(".o-mail-Composer-html:focus:count(1)");
});

test("removing attachment from composer should not delete it from template", async () => {
    patch(MailComposerFormController.prototype, {
        setup() {
            if (!this.env.dialogData) {
                useSubEnv({ dialogData: {} });
            }
            super.setup();
        },
    });
    const pyEnv = await startServer();
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "TemplateAttachment",
        res_model: "mail.template", // Attachment of mail.template
    });
    const templateId = pyEnv["mail.template"].create({
        name: "TestTemplate",
        attachment_ids: [attachmentId],
    });
    registerArchs({
        "mail.compose.message,false,form": `
            <form string="Compose Email" js_class="mail_composer_form">
                <field name="attachment_ids" widget="mail_composer_attachment_list"/>
            </form>`,
    });
    await start();
    const composer = pyEnv["mail.compose.message"].create({
        model: "res.partner",
        attachment_ids: [attachmentId],
    });
    await openFormView("mail.compose.message", composer);
    await mailContains(".o_field_mail_composer_attachment_list", { text: "TemplateAttachment" });
    await contains(".o_field_mail_composer_attachment_list button:count(1)").click();
    await waitForNone(".o_field_mail_composer_attachment_list li");
    const [updatedTemplate] = pyEnv["mail.template"].read([templateId]);
    expect(updatedTemplate.attachment_ids).toEqual([attachmentId], {
        message: "The attachment must remain on the template after being removed from the composer",
    });
});

test("a file dropped in a composer for several records is uploaded once", async () => {
    const pyEnv = await startServer();
    assignDialogTestEnv();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "Alice" },
        { name: "Bob" },
    ]);
    registerArchs({
        "mail.compose.message,false,form": `
            <form string="Compose Email" js_class="mail_composer_form">
                <field name="model" invisible="1"/>
                <field name="res_ids" invisible="1"/>
                <field name="attachment_ids" widget="mail_composer_attachment_list"/>
            </form>`,
    });
    onRpc("/mail/attachment/upload", async (request) => {
        const body = await request.clone().formData();
        expect.step(`upload on ${body.get("thread_id")}, pending: ${body.get("is_pending")}`);
    });
    await start();
    const composerId = pyEnv["mail.compose.message"].create({
        model: "res.partner",
        res_ids: JSON.stringify([partnerId_1, partnerId_2]),
    });
    await openFormView("mail.compose.message", composerId);
    const file = new File(["hello, world"], "text.txt", { type: "text/plain" });
    await dragenterFiles(".o_form_renderer", [file]);
    await dropFiles(".o-Dropzone", [file]);
    await waitFor(".o_field_mail_composer_attachment_list:contains(text.txt)");
    await expect.waitForSteps([`upload on ${partnerId_1}, pending: true`]);
});

test("remove an uploading attachment", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    const text = new File(["hello, world"], "text.txt", { type: "text/plain" });
    onRpc("/mail/attachment/upload", () => new Promise(() => {})); // simulates uploading indefinitely
    await start();
    await openDiscuss(channelId);
    await inputFiles(".o-mail-Composer .o_input_file", [text]);
    await waitFor(".o-mail-AttachmentContainer.o-isUploading:contains(text.txt):count(1)");
    await click(".o-mail-Attachment-unlink");
    await waitForNone(".o-mail-Composer .o-mail-AttachmentContainer");
});

test("Uploading multiple files in the composer create multiple temporary attachments", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    const text1 = new File(["hello, world"], "text1.txt", { type: "text/plain" });
    const text2 = new File(["hello, world"], "text2.txt", { type: "text/plain" });
    onRpc("/mail/attachment/upload", () => new Promise(() => {}));
    await start();
    await openDiscuss(channelId);
    await inputFiles(".o-mail-Composer .o_input_file", [text1, text2]);
    await waitFor(".o-mail-AttachmentContainer.o-isUploading:contains(text1.txt):count(1)");
    await waitFor(".o-mail-AttachmentContainer.o-isUploading:contains(text2.txt):count(1)");
    await waitFor(".o-mail-AttachmentContainer div[title='Uploading']:count(2)");
});

test("[technical] does not crash when an attachment is removed before its upload starts", async () => {
    // Uploading multiple files uploads attachments one at a time, this test
    // ensures that there is no crash when an attachment is destroyed before its
    // upload started.
    const pyEnv = await startServer();
    // Promise to block attachment uploading
    const { promise, resolve } = Promise.withResolvers();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    const text1 = new File(["hello, world"], "text1.txt", { type: "text/plain" });
    const text2 = new File(["hello, world"], "text2.txt", { type: "text/plain" });
    onRpcBefore("/mail/attachment/upload", async () => await promise);
    await start();
    await openDiscuss(channelId);
    await inputFiles(".o-mail-Composer .o_input_file", [text1, text2]);
    await waitFor(".o-mail-AttachmentContainer.o-isUploading:contains(text1.txt):count(1)");
    await click(
        ".o-mail-AttachmentContainer.o-isUploading:contains(text2.txt) .o-mail-Attachment-unlink"
    );
    await waitForNone(".o-mail-AttachmentContainer:contains('text2.txt')");
    // Simulates the completion of the upload of the first attachment
    resolve();
    await waitFor(".o-mail-AttachmentContainer:not(.o-isUploading):contains(text1.txt):count(1)");
});

test("Message is sent only once when pressing enter twice in a row", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "Hello World!");
    triggerHotkey("Enter");
    triggerHotkey("Enter");
    // weak test, no guarantee that we waited long enough for the potential second message to be posted
    await waitFor(".o-mail-Message-content:text('Hello World!'):count(1)");
});

test('[text composer] display canned response suggestions on typing "::"', async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
    });
    pyEnv["mail.canned.response"].create({
        source: "hello",
        substitution: "Hello! How are you?",
    });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "::");
    await waitFor(".o-mail-Composer-suggestionList .o-open:count(1)");
    await waitFor(".o-mail-NavigableList-item:text('hello Hello! How are you?'):count(1)");
});

test.tags("html composer");
test('display canned response suggestions on typing "::"', async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
    });
    pyEnv["mail.canned.response"].create({
        source: "hello",
        substitution: "Hello! How are you?",
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "::");
    await waitFor(".o-mail-Composer-suggestionList .o-open:count(1)");
    await waitFor(".o-mail-NavigableList-item:text('hello Hello! How are you?'):count(1)");
});

test("[text composer] select a canned response suggestion", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
    });
    pyEnv["mail.canned.response"].create({
        source: "hello",
        substitution: "Hello! How are you?",
    });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "::");
    await contains(".o-mail-Composer-suggestion:count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "Hello! How are you?\u00A0");
});

test.tags("html composer");
test("select a canned response suggestion", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
    });
    pyEnv["mail.canned.response"].create({
        source: "hello",
        substitution: "Hello! How are you?",
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "::");
    await contains(".o-mail-Composer-suggestion:count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "Hello! How are you?\u00A0");
});

test("[text composer] select a canned response suggestion with some text", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "Mario",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
    });
    pyEnv["mail.canned.response"].create({
        source: "hello",
        substitution: "Hello! How are you?",
    });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "bluhbluh ");
    await containsTextInComposer(".o-mail-Composer", "bluhbluh ");
    await insertTextInComposer(".o-mail-Composer", "::");
    await contains(".o-mail-Composer-suggestion:count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "bluhbluh\u00A0Hello! How are you?\u00A0");
});

test.tags("html composer");
test("select a canned response suggestion with some text", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "Mario",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
    });
    pyEnv["mail.canned.response"].create({
        source: "hello",
        substitution: "Hello! How are you?",
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "bluhbluh ");
    await containsTextInComposer(".o-mail-Composer", "bluhbluh ");
    await insertTextInComposer(".o-mail-Composer", "::");
    await contains(".o-mail-Composer-suggestion:count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "bluhbluh\u00A0Hello! How are you?\u00A0");
});

test("add an emoji after a canned response", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "Mario",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
    });
    pyEnv["mail.canned.response"].create({
        source: "hello",
        substitution: "Hello! How are you?",
    });
    await start();
    await openDiscuss(channelId);
    await containsTextInComposer(".o-mail-Composer", "");
    await insertTextInComposer(".o-mail-Composer", "::");
    await contains(".o-mail-Composer-suggestion:count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "Hello! How are you?\u00A0");
    await contains("button[title='Add Emojis']:count(1)").click();
    await contains(".o-Emoji:text('😊'):count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "Hello! How are you?\u00A0😊");
});

test("Canned response can be inserted from the bus", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "::");
    await waitForNone(".o-mail-NavigableList-item");
    const editor = getEditorFromComposerEl(".o-mail-Composer");
    await tripleClick(editor.editable.querySelector("div.o-paragraph"));
    deleteBackward(editor);
    pyEnv["mail.canned.response"].create({
        source: "hello",
        substitution: "Hello! How are you?",
    });
    await waitNotifications(["mail.record/insert", (payload) => payload["mail.canned.response"]]);
    await waitForNone(".o-mail-NavigableList-item");
    await insertTextInComposer(".o-mail-Composer", "::");
    await waitFor(".o-mail-NavigableList-item:text('hello Hello! How are you?'):count(1)");
});

test("Canned response can be updated from the bus", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
    });
    const cannedResponseId = pyEnv["mail.canned.response"].create({
        source: "hello",
        substitution: "Hello! How are you?",
    });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "::");
    await waitFor(".o-mail-NavigableList-item:count(1)");
    const editor = getEditorFromComposerEl(".o-mail-Composer");
    await tripleClick(editor.editable.querySelector("div.o-paragraph"));
    deleteBackward(editor);
    pyEnv["mail.canned.response"].write([cannedResponseId], {
        substitution: "Howdy! How are you?",
    });
    await waitNotifications(["mail.record/insert", (payload) => payload["mail.canned.response"]]);
    await waitForNone(".o-mail-NavigableList-item");
    await insertTextInComposer(".o-mail-Composer", "::");
    await waitFor(".o-mail-NavigableList-item:text('hello Howdy! How are you?'):count(1)");
});

test("Canned response can be deleted from the bus", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
    });
    const [cannedResponseId] = pyEnv["mail.canned.response"].create([
        {
            source: "hello",
            substitution: "Hello! How are you?",
        },
        {
            source: "test",
            substitution: "test",
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "::");
    await waitFor(".o-mail-NavigableList-item:count(2)");
    await waitFor(".o-mail-NavigableList-item:has(:text('hello')):count(1)");
    await waitFor(".o-mail-NavigableList-item:has(:text('test')):count(1)");
    const editor = getEditorFromComposerEl(".o-mail-Composer");
    await tripleClick(editor.editable.querySelector("div.o-paragraph"));
    deleteBackward(editor);
    await waitForNone(".o-mail-NavigableList-item");
    pyEnv["mail.canned.response"].unlink([cannedResponseId]);
    await waitNotifications(["mail.record/insert", (payload) => payload["mail.canned.response"]]);
    await insertTextInComposer(".o-mail-Composer", "::");
    await waitFor(".o-mail-NavigableList-item:count(1)");
    await waitFor(".o-mail-NavigableList-item:has(:text('test')):count(1)");
});

test("Canned response last used changes on posting", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "Expelliarmus" });
    const cannedResponseId = pyEnv["mail.canned.response"].create({
        source: "test",
        substitution: "Test a canned response?",
    });
    let cannedResponse = pyEnv["mail.canned.response"].search_read([
        ["id", "=", cannedResponseId],
    ])[0];
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "::");
    await contains(
        ".o-mail-NavigableList-item:text('test Test a canned response?'):count(1)"
    ).click();
    await containsTextInComposer(".o-mail-Composer", "Test a canned response?\u00A0");
    expect(cannedResponse.last_used).toBeEmpty();
    await press("Enter");
    await waitFor(".o-mail-Message:count(1)");
    cannedResponse = pyEnv["mail.canned.response"].search_read([["id", "=", cannedResponseId]])[0];
    expect(cannedResponse.last_used).not.toBeEmpty();
});

test("Tab to select of canned response suggestion works in chat window", async () => {
    // This might conflict with focusing next chat window
    const pyEnv = await startServer();
    const channelIds = pyEnv["discuss.channel"].create([{ name: "General" }, { name: "Extra" }]);
    pyEnv["mail.canned.response"].create([
        { source: "Hello", substitution: "Hello! How are you?" },
        { source: "Goodbye", substitution: "Goodbye! See you soon!" },
    ]);
    setupChatHub({ opened: channelIds });
    await start();
    await waitFor(".o-mail-ChatWindow:count(2)");
    await waitFor(".o-mail-ChatWindow:eq(1) .o-mail-Composer-html:focus:count(1)"); // wait auto-focus
    await insertTextInComposer(".o-mail-ChatWindow:eq(0) .o-mail-Composer", "::");
    // Assuming the suggestions are displayed in alphabetical order
    await mailContains(".o-mail-NavigableList-item:text('Goodbye Goodbye! See you soon!')", {
        before: [".o-mail-NavigableList-item:text('Hello Hello! How are you?')"],
    });
    await waitFor(".o-mail-NavigableList-active:text('Goodbye Goodbye! See you soon!'):count(1)");
    await triggerHotkey("Tab");
    await waitFor(".o-mail-NavigableList-active:text('Hello Hello! How are you?'):count(1)");
    await animationFrame();
    await triggerHotkey("Enter");
    await containsTextInComposer(
        ".o-mail-ChatWindow:eq(0) .o-mail-Composer",
        "Hello! How are you?\u00A0"
    );
});

test('[text composer] can quickly add emoji with ":" keyword', async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", ":sweat");
    await waitFor(".o-we-SuggestionList:count(1)");
    await click(".o-navigable:text('😅 :sweat_smile:')");
    await containsTextInComposer(".o-mail-Composer", "😅");
    await waitForNone(".o-we-SuggestionList");
    // check at least 2 chars to trigger it, so that emoji substitution like :p are still easy to use
    await insertTextInComposer(".o-mail-Composer", " :sw");
    await waitFor(".o-we-SuggestionList:count(1)");
    await waitFor(".o-navigable:text('😅 :sweat_smile:'):count(1)");
    await insertTextInComposer(".o-mail-Composer", ":s", { replace: true });
    await waitForNone(".o-we-SuggestionList");
});

test.tags("html composer");
test("can quickly add emoji with ':' keyword", async () => {
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "test",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", ":sweat");
    await waitFor(".o-we-SuggestionList:count(1)");
    await contains(".o-navigable:text('😅 :sweat_smile:'):count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "😅");
    await waitForNone(".o-we-SuggestionList");
    await insertTextInComposer(".o-mail-Composer", " :sw");
    await waitFor(".o-we-SuggestionList:count(1)");
    await waitFor(".o-navigable:text('😅 :sweat_smile:'):count(1)");
    await insertTextInComposer(".o-mail-Composer", ":s", { replace: true });
    await waitForNone(".o-we-SuggestionList");
});

test("Can dismiss mail composer with 500+ active_ids", async () => {
    // When there are more than 500 active_ids, _compute_res_ids
    // short-circuits and leaves res_ids empty for performance reasons.
    // In that case, the code must rely on active_ids and dismissing
    // the dialog must not crash.
    const pyEnv = await startServer();
    assignDialogTestEnv();
    const partnerId = pyEnv["res.partner"].create({ name: "Partner" });
    registerArchs({
        "mail.compose.message,false,form": `
            <form string="Compose Email" js_class="mail_composer_form">
                <field name="model"/>
                <field name="partner_ids"/>
                <field name="partner_cc_ids"/>
            </form>`,
    });
    await start();
    const env = getMockEnv();
    const composerId = pyEnv["mail.compose.message"].create({
        model: "res.partner",
        res_ids: "", // simulate >500 active_ids case
        partner_ids: [],
    });
    await openFormView("mail.compose.message", composerId, {
        context: { active_ids: [partnerId] },
    });
    expect(env.dialogData).not.toBeEmpty();
    // Dialog is closed without errors
    await env.dialogData.dismiss();
});

test("composer reply-to message is restored on thread change", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Marc Demo" });
    const [channelId] = pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "channel",
            name: "General",
        },
        { channel_type: "channel", name: "Other" },
    ]);
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Test",
        attachment_ids: [],
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Reply')");
    await waitFor(".o-mail-Composer:contains('Replying to'):count(1)");
    await insertTextInComposer(".o-mail-Composer", "Hello World!");
    await click(".o-mail-NotificationItem:has(:text('Other'))");
    await waitForNone(".o-mail-Message");
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await waitFor(".o-mail-Message:count(1)");
    await waitFor(".o-mail-Composer:contains('Replying to'):count(1)");
    const store = getService("mail.store");
    expect(
        JSON.stringify(
            await getIndexedDB("composer", store["discuss.channel"].get(channelId).composer.localId)
        )
    ).toBe(
        '{"emailAddSignature":true,"replyToMessageId":1,"composerHtml":["markup","<div>Hello World!</div>"],"fromFullComposer":false}'
    );
    // check IndexedDB emptied on message post
    await click(".o-mail-Composer button:enabled[aria-label='Send']");
    await click(".o-mail-Message[data-persistent]:contains(Hello World!)");
    expect(
        await getIndexedDB("composer", store["discuss.channel"].get(channelId).composer.localId)
    ).toBe(undefined);
    // check IndexedDB empty, change thread to force save in local storage if needed (debounced otherwise)
    await click(".o-mail-NotificationItem:has(:text('Other'))");
    await waitForNone(".o-mail-Message");
    await click(".o-mail-NotificationItem:has(:text('General'))");
    expect(
        await getIndexedDB("composer", store["discuss.channel"].get(channelId).composer.localId)
    ).toBe(undefined);
});

test("composer reply-to message is restored page reload", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Marc Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
        name: "General",
    });
    const [messageId_1] = pyEnv["mail.message"].create([
        {
            author_id: serverState.partnerId,
            body: "Test-1",
            attachment_ids: [],
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: serverState.partnerId,
            body: "Test-2",
            attachment_ids: [],
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    // simulate composer was replying to 1st message before page reload
    // not taking last message as to not fetch last message data prematurely
    await setIndexedDB(
        "composer",
        `Composer,(mail.thread,discuss.channel AND ${channelId}) OR (undefined)`,
        { replyToMessageId: messageId_1, text: "some text" }
    );
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer:contains('Replying to'):count(1)");
});

test("composer mention of unknown partner is restored with its token on page reload", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Zara" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        name: "General",
    });
    // draft saved before a page reload
    await setIndexedDB(
        "composer",
        `Composer,(mail.thread,discuss.channel AND ${channelId}) OR (undefined)`,
        {
            composerHtml: [
                "markup",
                `Hello <a class="o_mail_redirect" data-oe-id="${partnerId}" data-oe-model="res.partner">@Zara</a>`,
            ],
            mentionedPartners: [{ id: partnerId, mention_token: "zara-token", name: "Zara" }],
        }
    );
    onRpcBefore("/mail/message/post", (args) => {
        expect.step("message_post");
        expect(args.post_data.partner_ids).toEqual([partnerId]);
        expect(args.post_data.partner_ids_mention_token).toEqual({ [partnerId]: "zara-token" });
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer-html a.o_mail_redirect:text('@Zara'):count(1)");
    await press("Enter");
    await waitFor(".o-mail-Message a.o_mail_redirect:text('@Zara'):count(1)");
    await expect.waitForSteps(["message_post"]);
});

test("typing after a restored `hello @` draft keeps the text and suggests partners", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        name: "General",
    });
    await setIndexedDB(
        "composer",
        `Composer,(mail.thread,discuss.channel AND ${channelId}) OR (undefined)`,
        { composerHtml: ["markup", "<div>hello @</div>"] }
    );
    await start();
    await openDiscuss(channelId);
    await containsTextInComposer(".o-mail-Composer", "hello @");
    await insertTextInComposer(".o-mail-Composer", "Mitch");
    await containsTextInComposer(".o-mail-Composer", "hello @Mitch");
    await waitFor(".o-mail-Composer-suggestion:has(:text('Mitchell Admin')):count(1)");
});

test("pasted mention of unknown partner is notified when posted right away", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Zara" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        name: "General",
    });
    onRpcBefore("/mail/message/post", (args) => {
        expect.step("message_post");
        expect(args.post_data.partner_ids).toEqual([partnerId]);
    });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    pasteHtml(
        getEditorFromComposerEl(".o-mail-Composer"),
        `<a class="o_mail_redirect" data-oe-id="${partnerId}" data-oe-model="res.partner">@Zara</a>`
    );
    // posted before the partner is fetched
    await press("Enter");
    await waitFor(".o-mail-Message a.o_mail_redirect:text('@Zara'):count(1)");
    await expect.waitForSteps(["message_post"]);
});

test("partner mention is shown with its avatar but posted as text", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Zara" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        name: "General",
    });
    onRpcBefore("/mail/message/post", (args) => {
        expect.step("message_post");
        expect(args.post_data.body).toMatch(/<a [^>]*class="o_mail_redirect"[^>]*>@Zara<\/a>/);
    });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    pasteHtml(
        getEditorFromComposerEl(".o-mail-Composer"),
        `<a class="o_mail_redirect" data-oe-id="${partnerId}" data-oe-model="res.partner">@Zara</a>`
    );
    await waitFor(
        ".o-mail-Composer-html a.o_mail_redirect:has(img.o-mail-partnerMention-avatar):text('@Zara'):count(1)"
    );
    await press("Enter");
    await expect.waitForSteps(["message_post"]);
    await waitFor(
        ".o-mail-Message a.o_mail_redirect:has(img.o-mail-partnerMention-avatar):text('@Zara'):count(1)"
    );
});

test("partner mention copied from the composer is copied as text", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Zara" });
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    const editor = getEditorFromComposerEl(".o-mail-Composer");
    pasteHtml(
        editor,
        `<a class="o_mail_redirect" data-oe-id="${partnerId}" data-oe-model="res.partner">@Zara</a>`
    );
    await waitFor(
        ".o-mail-Composer-html a.o_mail_redirect:has(img.o-mail-partnerMention-avatar):text('@Zara'):count(1)"
    );
    await tripleClick(editor.editable.querySelector("div.o-paragraph"));
    await animationFrame(); // wait synced with model selection
    const clipboardData = new DataTransfer();
    await press(["ctrl", "c"], { dataTransfer: clipboardData });
    const copiedMentionEl = new DOMParser()
        .parseFromString(clipboardData.getData("text/html"), "text/html")
        .querySelector("a.o_mail_redirect");
    expect(copiedMentionEl).toHaveAttribute("class", "o_mail_redirect");
    expect(copiedMentionEl.innerHTML).toBe("@Zara");
});

test("pasted mention is checked again after a failed fetch", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Zara" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        name: "General",
    });
    pyEnv["mail.message"].create({
        body: "Welcome",
        model: "discuss.channel",
        res_id: channelId,
    });
    let isFirstPartnerFetch = true;
    onRpc("/mail/store", async (request) => {
        const { params } = await request.json();
        if (isFirstPartnerFetch && params.fetch_params.some(([name]) => name === "res.partner")) {
            isFirstPartnerFetch = false;
            expect.step("partner fetch failed");
            throw new Error("partner fetch failed");
        }
    });
    onRpcBefore("/mail/message/post", (args) => {
        expect.step("message_post");
        expect(args.post_data.partner_ids).toEqual([partnerId]);
    });
    await start();
    await openDiscuss(channelId);
    // loaded, so that the failing request only holds the partner fetch
    await waitFor(".o-mail-Message:contains('Welcome'):count(1)");
    await focus(".o-mail-Composer-html");
    pasteHtml(
        getEditorFromComposerEl(".o-mail-Composer"),
        `<a class="o_mail_redirect" data-oe-id="${partnerId}" data-oe-model="res.partner">@Zara</a>`
    );
    await expect.waitForSteps(["partner fetch failed"]);
    await insertTextInComposer(".o-mail-Composer", " hi");
    await press("Enter");
    await waitFor(".o-mail-Message a.o_mail_redirect:text('@Zara'):count(1)");
    await expect.waitForSteps(["message_post"]);
});

test("mentioned partners are saved with the composer content", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        name: "General",
    });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "@Mitchell");
    await click(".o-mail-Composer-suggestion strong:text('Mitchell Admin')");
    await waitFor(".o-mail-Composer-html a.o_mail_redirect:text('@Mitchell Admin'):count(1)");
    await advanceTime(5000);
    const composer = getService("mail.store")["discuss.channel"].get(channelId).composer;
    const { mentionedPartners } = await getIndexedDB("composer", composer.localId);
    expect(mentionedPartners.map(({ id, name }) => ({ id, name }))).toEqual([
        { id: serverState.partnerId, name: serverState.partnerName },
    ]);
});

test("restored inline content with a mention is wrapped in one paragraph", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        name: "General",
    });
    await setIndexedDB(
        "composer",
        `Composer,(mail.thread,discuss.channel AND ${channelId}) OR (undefined)`,
        {
            composerHtml: [
                "markup",
                `Hello <a class="o_mail_redirect" data-oe-id="${serverState.partnerId}" data-oe-model="res.partner">@Mitchell Admin</a> !`,
            ],
        }
    );
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer-html > .o-paragraph:count(1)");
    await waitFor(
        ".o-mail-Composer-html > .o-paragraph:contains('Hello'):has(a.o_mail_redirect[contenteditable='false']:text('@Mitchell Admin')):count(1)"
    );
    // undo does not come back to the unwrapped content
    const editor = getEditorFromComposerEl(".o-mail-Composer");
    const restoredContent = editor.editable.innerHTML;
    await insertTextInComposer(".o-mail-Composer", " again");
    await waitFor(".o-mail-Composer-html > .o-paragraph:contains('again'):count(1)");
    await press(["control", "z"]);
    await waitUntil(() => editor.editable.innerHTML === restoredContent);
});

test("pasted mention of a known partner that would not notify is turned into text in the same step", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        name: "General",
    });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    pasteHtml(
        getEditorFromComposerEl(".o-mail-Composer"),
        `<a class="o_mail_redirect" data-oe-id="${serverState.partnerId}" data-oe-model="res.partner">@Nobody</a>`
    );
    // a mention would be surrounded by FEFF markers
    await containsTextInComposer(".o-mail-Composer", "@Nobody");
    // a single undo removes the paste
    await press(["control", "z"]);
    await containsTextInComposer(".o-mail-Composer", "");
});

test("mention turned into text once fetched is kept as a mention after undo", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        name: "General",
    });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    pasteHtml(
        getEditorFromComposerEl(".o-mail-Composer"),
        `<a class="o_mail_redirect" data-oe-id="999999" data-oe-model="res.partner">@Ghost</a>`
    );
    // turned into text once fetched (a mention has FEFF markers)
    await containsTextInComposer(".o-mail-Composer", "@Ghost");
    await press(["control", "z"]);
    await waitFor(".o-mail-Composer-html a.o_mail_redirect:text('@Ghost'):count(1)");
    // not turned into text again on the next update
    await insertTextInComposer(".o-mail-Composer", " hi");
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@Ghost\uFEFF hi");
    await waitFor(".o-mail-Composer-html a.o_mail_redirect:text('@Ghost'):count(1)");
});

test("pasted message url in a link is not a message link", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        body: "Hello",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    const editor = getEditorFromComposerEl(".o-mail-Composer");
    pasteHtml(editor, `<a href="https://www.odoo.com">odoo</a>`);
    await waitFor(".o-mail-Composer-html a:contains('odoo'):count(1)");
    const textNode = [...queryFirst(".o-mail-Composer-html a").childNodes].find((node) =>
        node.textContent.includes("odoo")
    );
    editor.shared.selection.setSelection({
        anchorNode: textNode,
        anchorOffset: textNode.textContent.indexOf("odoo") + 2,
    });
    const url = `${getOrigin()}/mail/message/${messageId}`;
    pasteText(editor, url);
    await waitFor(`.o-mail-Composer-html a:contains('${url}'):count(1)`);
    await waitFor(".o-mail-Composer-html a:count(1)");
});

test("pasted mention of an external partner in a note is readonly", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        name: "External Partner",
        email: "external@test.com",
        partner_share: true,
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await click("button:text('Log note')");
    await focus(".o-mail-Composer-html");
    pasteHtml(
        getEditorFromComposerEl(".o-mail-Composer"),
        `<a class="o_mail_redirect" data-oe-id="${partnerId}" data-oe-model="res.partner">@External Partner</a>`
    );
    await waitFor(
        ".o-mail-Composer-html span.o-discuss-readonly-mention:text('@External Partner'):count(1)"
    );
});

test("pasted link to a message of another database is not a message link", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    pasteHtml(
        getEditorFromComposerEl(".o-mail-Composer"),
        `<a class="o_message_redirect" href="https://other.example.com/mail/message/1" data-oe-id="1" data-oe-model="mail.message">https://other.example.com/mail/message/1</a>`
    );
    const linkSelector = ".o-mail-Composer-html a[href='https://other.example.com/mail/message/1']";
    await waitFor(`${linkSelector}:contains('https://other.example.com/mail/message/1'):count(1)`);
    expect(queryFirst(linkSelector).getAttributeNames()).toEqual(["href"]);
});

test("pasted mention of a role with many users asks a confirmation when posted right away", async () => {
    const pyEnv = await startServer();
    const roleId = pyEnv["res.role"].create({ name: "VIPs" });
    pyEnv["res.users"].create(
        range(MENTION_AMOUNT_WARNING + 1).map(() => ({ role_ids: [roleId] }))
    );
    pyEnv["res.role"]._applyComputesAndValidate();
    const channelId = pyEnv["discuss.channel"].create({ name: "General", channel_type: "channel" });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    pasteHtml(
        getEditorFromComposerEl(".o-mail-Composer"),
        `<a class="o-discuss-mention" data-oe-id="${roleId}" data-oe-model="res.role">@VIPs</a>`
    );
    // posted before the role is fetched
    await press("Enter");
    await waitFor(
        '.modal-body:text("You\'re about to notify 51 people with @VIPs. Do you want to continue?"):count(1)'
    );
});

test("pasted message link with its own label keeps it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        body: "Hello",
        model: "discuss.channel",
        res_id: channelId,
    });
    const url = `${getOrigin()}/mail/message/${messageId}`;
    onRpcBefore("/mail/message/post", (args) => {
        expect.step("message_post");
        expect(args.post_data.body).toInclude(`>this discussion</a>`);
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    pasteHtml(
        getEditorFromComposerEl(".o-mail-Composer"),
        `see <a href="${url}">this discussion</a>`
    );
    await waitFor(`.o-mail-Composer-html a[href='${url}']:contains('this discussion'):count(1)`);
    await press("Enter");
    await expect.waitForSteps(["message_post"]);
});

test("pasted role and special mentions are kept only when they notify", async () => {
    const pyEnv = await startServer();
    const roleId = pyEnv["res.role"].create({ name: "rd-Discuss" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        channel_type: "channel",
        name: "General",
    });
    onRpcBefore("/mail/message/post", (args) => {
        expect.step("message_post");
        expect(args.post_data.role_ids).toEqual([roleId]);
        expect(args.post_data.special_mentions).toEqual(["everyone"]);
    });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    // valid role mention, role that does not exist, valid special mention
    pasteHtml(
        getEditorFromComposerEl(".o-mail-Composer"),
        `<a class="o-discuss-mention" data-oe-id="${roleId}" data-oe-model="res.role">@rd-Discuss</a> <a class="o-discuss-mention" data-oe-id="999999" data-oe-model="res.role">@rd-Ghost</a> <a class="o-discuss-mention">@everyone</a>`
    );
    await waitFor(".o-mail-Composer-html a.o-discuss-mention:count(2)");
    await waitFor(".o-mail-Composer-html a.o-discuss-mention:text('@rd-Discuss'):count(1)");
    await waitFor(".o-mail-Composer-html a.o-discuss-mention:text('@everyone'):count(1)");
    await press("Enter");
    await waitFor(".o-mail-Message a.o-discuss-mention:count(2)");
    await expect.waitForSteps(["message_post"]);
});

test("pasted mention that would not notify is turned into text", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Zara" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        name: "General",
    });
    onRpcBefore("/mail/message/post", (args) => {
        expect.step("message_post");
        expect(args.post_data.partner_ids).toEqual([partnerId]);
    });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    // valid mention, unknown partner, text that is not the partner name
    pasteHtml(
        getEditorFromComposerEl(".o-mail-Composer"),
        `<a class="o_mail_redirect" data-oe-id="${partnerId}" data-oe-model="res.partner">@Zara</a> <a class="o_mail_redirect" data-oe-id="999999" data-oe-model="res.partner">@Ghost</a> <a class="o_mail_redirect" data-oe-id="${partnerId}" data-oe-model="res.partner">@Nobody</a>`
    );
    await waitFor(".o-mail-Composer-html a.o_mail_redirect:count(1)");
    await waitFor(".o-mail-Composer-html a.o_mail_redirect:text('@Zara'):count(1)");
    await press("Enter");
    await waitFor(".o-mail-Message a.o_mail_redirect:count(1)");
    await waitFor(".o-mail-Message a.o_mail_redirect:text('@Zara'):count(1)");
    await expect.waitForSteps(["message_post"]);
});

test.tags("html composer");
test("html composer: send a message in a chatter", async () => {
    await startServer();
    await start();
    getService("mail.composer").setHtmlComposer();
    await openFormView("res.partner", serverState.partnerId);
    await click("button:text('Send message')");
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "Hello");
    await click(".o-mail-Composer-send:enabled");
    await click(".o-mail-Message[data-persistent]:contains(Hello)");
});

test.tags("html composer");
test("html composer: send a message with styling", async () => {
    await startServer();
    await start();
    getService("mail.composer").setHtmlComposer();
    await openFormView("res.partner", serverState.partnerId);
    await click("button:text('Send message')");
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "Hello");
    await tripleClick(queryFirst(".o-mail-Composer-html .o-paragraph"));
    await press("Control+b");
    await click(".o-mail-Composer-send:enabled");
    await waitFor(".o-mail-Message[data-persistent]:has(strong:text('Hello')):count(1)");
});

test.tags("html composer");
test("switching between text and html composer keeps the content", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "Hello");
    // The plugins of the editor are set at its creation: it is re-created on a switch.
    let editor = getEditorFromComposerEl(".o-mail-Composer");
    getService("mail.composer").setHtmlComposer();
    await waitUntil(() => editor.isDestroyed);
    await containsTextInComposer(".o-mail-Composer", "Hello");
    await insertTextInComposer(".o-mail-Composer", " `World`");
    await waitFor(".o-mail-Composer-html code.o_inline_code:text('World'):count(1)");
    editor = getEditorFromComposerEl(".o-mail-Composer");
    getService("mail.composer").setTextComposer();
    await waitUntil(() => editor.isDestroyed);
    await waitFor(
        ".o-mail-Composer-html:contains('Hello') code.o_inline_code:text('World'):count(1)"
    );
    await insertTextInComposer(".o-mail-Composer", " `Test`");
    await waitFor(".o-mail-Composer-html:contains('`Test`'):count(1)");
    expect(".o-mail-Composer-html code").toHaveCount(1);
});

test("[text composer] send a message end with a space clears the composer", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "General",
    });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "Hello ");
    await containsTextInComposer(".o-mail-Composer", "Hello ");
    await press("Enter");
    await containsTextInComposer(".o-mail-Composer", "");
});

test.tags("html composer");
test("send a message end with a space clears the composer", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "General",
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "Hello ");
    await containsTextInComposer(".o-mail-Composer", "Hello ");
    await press("Enter");
    await containsTextInComposer(".o-mail-Composer", "");
});

test.tags("html composer");
test("parse link correctly in html composer", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "General",
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "www.google.com");
    await containsTextInComposer(".o-mail-Composer", "www.google.com");
    await waitForNone(`.o-mail-Composer-html a:text('www.google.com')`);
    await insertTextInComposer(".o-mail-Composer", " ");
    await waitFor(`.o-mail-Composer-html a[target='_blank']:text('www.google.com'):count(1)`);
    await press("Enter");
    await waitForNone(`.o-mail-Composer-html:text('www.google.com')`);
    await pasteText(getEditorFromComposerEl(".o-mail-Composer"), "www.baidu.com");
    await waitFor(`.o-mail-Composer-html a[target='_blank']:text('www.baidu.com'):count(1)`);
});

test.tags("html composer");
test("pasted code keeps its line breaks and indentation, pasted text its formatting", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html.odoo-editor-editable");
    const editor = {
        document,
        editable: document.querySelector(".o-mail-Composer-html.odoo-editor-editable"),
    };
    pasteHtml(editor, "<pre>if (a) {\n    b();<br>\tc();<br>}</pre><p>Hello <b>world</b></p>");
    await waitFor(".o-mail-Composer-html b:text('world')");
    expect(".o-mail-Composer-html").toHaveInnerHTML(
        `<div class="o-paragraph">if (a) {<br>&nbsp; &nbsp; b();<br>&nbsp; &nbsp; c();<br>}</div><p>Hello <b>world</b></p>`
    );
});

test.tags("html composer");
test("pasted code copied with its white-space keeps its line breaks", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html.odoo-editor-editable");
    const editor = {
        document,
        editable: document.querySelector(".o-mail-Composer-html.odoo-editor-editable"),
    };
    pasteHtml(
        editor,
        `<span style="white-space: pre-wrap;">const a = 1;</span><span style="white-space: pre-wrap;">\n</span><span style="white-space: pre-wrap;">const b = 2;</span>`
    );
    await waitFor(".o-mail-Composer-html :contains('const b = 2;')");
    expect(".o-mail-Composer-html").toHaveInnerHTML(
        `<div class="o-paragraph"><span>const a = 1;<br>const b = 2;</span></div>`
    );
});

test.tags("html composer");
test("mention insertion adds FEFF markers for safe cursor placement", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "General",
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "@admin");
    await contains(".o-mail-NavigableList-item:text('Mitchell Admin'):count(1)").click();
    await containsTextInComposer(".o-mail-Composer", `\uFEFF@Mitchell Admin\uFEFF\u00A0`);
});

test.tags("html composer");
test("mentions can be correctly selected with ctrl+A and deleted", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "General",
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    // partner beginning of the message
    await insertTextInComposer(".o-mail-Composer", "@admin");
    await contains(".o-mail-NavigableList-item:text('Mitchell Admin'):count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@Mitchell Admin\uFEFF\u00A0");
    await insertTextInComposer(".o-mail-Composer", "Hello");
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@Mitchell Admin\uFEFF\u00A0Hello");
    await focus(".o-mail-Composer-html");
    await tripleClick(queryFirst(".o-mail-Composer-html .o-paragraph")); // FIXME: cannot properly simulate ctrl+A + press Backpace, using tripleclick + custom backward action
    deleteBackward(getEditorFromComposerEl(".o-mail-Composer"));
    await containsTextInComposer(".o-mail-Composer", "");

    //partner in the middle of the message
    await insertTextInComposer(".o-mail-Composer", "Hello @admin");
    await contains(".o-mail-NavigableList-item:text('Mitchell Admin'):count(1)").click();
    await containsTextInComposer(
        ".o-mail-Composer",
        "Hello\u00A0\uFEFF@Mitchell Admin\uFEFF\u00A0"
    );
    await insertTextInComposer(".o-mail-Composer", "nice to meet you!");
    await containsTextInComposer(
        ".o-mail-Composer",
        "Hello\u00A0\uFEFF@Mitchell Admin\uFEFF\u00A0nice to meet you!"
    );
    await focus(".o-mail-Composer-html");
    await tripleClick(queryFirst(".o-mail-Composer-html .o-paragraph")); // FIXME: cannot properly simulate ctrl+A + press Backpace, using tripleclick + custom backward action
    deleteBackward(getEditorFromComposerEl(".o-mail-Composer"));
    await containsTextInComposer(".o-mail-Composer", "");

    //partner at the end of the message
    await insertTextInComposer(".o-mail-Composer", "Hello @admin");
    await contains(".o-mail-NavigableList-item:text('Mitchell Admin'):count(1)").click();
    await containsTextInComposer(
        ".o-mail-Composer",
        "Hello\u00A0\uFEFF@Mitchell Admin\uFEFF\u00A0"
    );
    await focus(".o-mail-Composer-html");
    await tripleClick(queryFirst(".o-mail-Composer-html .o-paragraph")); // FIXME: cannot properly simulate ctrl+A + press Backpace, using tripleclick + custom backward action
    deleteBackward(getEditorFromComposerEl(".o-mail-Composer"));
    await containsTextInComposer(".o-mail-Composer", "");
});

test.tags("html composer");
test("mentions can be correctly cut with ctrl+A and ctrl+X", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "General",
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "@admin");
    await contains(".o-mail-NavigableList-item:text('Mitchell Admin'):count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@Mitchell Admin\uFEFF\u00A0");
    await insertTextInComposer(".o-mail-Composer", "Hello");
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@Mitchell Admin\uFEFF\u00A0Hello");
    await focus(".o-mail-Composer-html");
    await tripleClick(queryFirst(".o-mail-Composer-html .o-paragraph")); // FIXME: cannot properly simulate ctrl+A, using tripleclick
    cut(getEditorFromComposerEl(".o-mail-Composer"));
    await containsTextInComposer(".o-mail-Composer", "");

    // partner in the middle of the message
    await insertTextInComposer(".o-mail-Composer", "Hello @admin");
    await contains(".o-mail-NavigableList-item:text('Mitchell Admin'):count(1)").click();
    await containsTextInComposer(
        ".o-mail-Composer",
        "Hello\u00A0\uFEFF@Mitchell Admin\uFEFF\u00A0"
    );
    await insertTextInComposer(".o-mail-Composer", "nice to meet you!");
    await containsTextInComposer(
        ".o-mail-Composer",
        "Hello\u00A0\uFEFF@Mitchell Admin\uFEFF\u00A0nice to meet you!"
    );
    await focus(".o-mail-Composer-html");
    await tripleClick(queryFirst(".o-mail-Composer-html .o-paragraph")); // FIXME: cannot properly simulate ctrl+A, using tripleclick
    cut(getEditorFromComposerEl(".o-mail-Composer"));
    await containsTextInComposer(".o-mail-Composer", "");

    // partner at the end of the message
    await insertTextInComposer(".o-mail-Composer", "Hello @admin");
    await contains(".o-mail-NavigableList-item:text('Mitchell Admin'):count(1)").click();
    await containsTextInComposer(
        ".o-mail-Composer",
        "Hello\u00A0\uFEFF@Mitchell Admin\uFEFF\u00A0"
    );
    await focus(".o-mail-Composer-html");
    await tripleClick(queryFirst(".o-mail-Composer-html .o-paragraph")); // FIXME: cannot properly simulate ctrl+A, using tripleclick
    cut(getEditorFromComposerEl(".o-mail-Composer"));
    await containsTextInComposer(".o-mail-Composer", "");
});

test("composer should not restore sent content when unmounted during pending post", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Partner" });
    await start();
    const store = getService("mail.store");
    const thread = await store["mail.thread"].getOrFetch({ model: "res.partner", id: partnerId });
    await mountWithCleanup(Composer, { props: { composer: thread.composer, type: "message" } });
    await insertTextInComposer(".o-mail-Composer", "One");
    await advanceTime(5000);
    expect(JSON.stringify(await getIndexedDB("composer", thread.composer.localId))).toBe(
        '{"emailAddSignature":true,"composerHtml":["markup","<div>One</div>"],"fromFullComposer":false}'
    );
    await insertTextInComposer(".o-mail-Composer", "Two");
    const { promise: postPromise, resolve: resolvePost } = Promise.withResolvers();
    onRpcBefore("/mail/message/post", () => postPromise);
    await contains("button[aria-label='Send']:count(1)").click();
    destroyApp();
    expect(await getIndexedDB("composer", thread.composer.localId)).toBe(undefined);
    resolvePost();
});

test("composer destroyed before being mounted keeps the saved content", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Partner" });
    await start();
    const store = getService("mail.store");
    const thread = await store["mail.thread"].getOrFetch({ model: "res.partner", id: partnerId });
    await setIndexedDB("composer", thread.composer.localId, { composerHtml: "Draft" });
    patch(Composer.prototype, {
        setup() {
            super.setup(...arguments);
            expect.step("composer setup");
            onMounted(() => expect.step("composer mounted"));
        },
    });
    const willStart = Promise.withResolvers();
    class Pending extends Component {
        static template = xml`<t/>`;
        setup() {
            onWillStart(() => willStart.promise);
        }
    }
    class Parent extends Component {
        static components = { Composer, Pending };
        static template = xml`
            <t t-if="this.state.show">
                <Composer composer="this.composer" type="'message'"/>
                <Pending/>
            </t>
        `;
        setup() {
            this.composer = thread.composer;
            this.state = proxy({ show: false });
        }
    }
    const parent = await mountWithCleanup(Parent);
    parent.state.show = true;
    await expect.waitForSteps(["composer setup"]);
    parent.state.show = false;
    await animationFrame();
    willStart.resolve();
    parent.state.show = true;
    await containsTextInComposer(".o-mail-Composer", "Draft");
    expect.verifySteps(["composer setup", "composer mounted"]);
});

test("Post message trims outer whitespaces and newlines", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "General",
    });
    onRpcBefore("/mail/message/post", (args) => {
        expect.step(args.post_data.body);
    });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(
        ".o-mail-Composer",
        "   \n\n   \n     I am  the    night\n\n\n\nI am  Batman     \n   \n\n    "
    );
    await click(".o-mail-Composer button:enabled[aria-label='Send']");
    await expect.waitForSteps([
        "<div>I am\u00a0 the\u00a0 \u00a0 night<br><br><br><br>I am\u00a0 Batman</div>",
    ]);
    await waitFor(".o-mail-Message[data-persistent]:count(1)");
    expect(".o-mail-Message-richBody").toHaveInnerHTML(
        "<div>I am&nbsp; the&nbsp; &nbsp; night<br><br><br><br>I am&nbsp; Batman</div>"
    );
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(".o-mail-Message .o-mail-Composer-html:count(1)");
    expect(".o-mail-Message .o-mail-Composer-html").toHaveInnerHTML(
        '<div class="o-paragraph">I am&nbsp; the&nbsp; &nbsp; night<br><br><br><br>I am&nbsp; Batman</div>'
    );
});

test("discard stale mention when replacing it with a longer partner mention", async () => {
    const pyEnv = await startServer();
    const johnId = pyEnv["res.partner"].create({
        email: "john@odoo.com",
        name: "John",
    });
    const johnDoeId = pyEnv["res.partner"].create({
        email: "john.doe@odoo.com",
        name: "John Doe",
    });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: johnId }),
            Command.create({ partner_id: johnDoeId }),
        ],
    });

    await start();
    await openDiscuss(channelId);

    await insertTextInComposer(".o-mail-Composer", "@John");
    await click(".o-mail-Composer-suggestion strong", { text: "John" });
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@John\uFEFF\u00A0");
    // Remove the initially selected mention and pick a longer one instead.
    await insertTextInComposer(".o-mail-Composer", "@John Doe", { replace: true });
    await click(".o-mail-Composer-suggestion strong", { text: "John Doe" });
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@John Doe\uFEFF\u00A0");

    await press("Enter");

    await mailContains(".o-mail-Message a", { text: "@John Doe" });
});

test("mention partner whose name ends with a space at the end of the message", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        email: "zara@odoo.com",
        name: "Zara Space ",
    });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "@Zara");
    await click(".o-mail-Composer-suggestion strong", { text: "Zara Space" });
    await press("Enter");
    await waitFor(".o-mail-Message a.o_mail_redirect:text('@Zara Space')");
});

for (const htmlEnabled of [false, true]) {
    test(`message link is rendered in the composer like in the message body (html: ${htmlEnabled})`, async () => {
        const pyEnv = await startServer();
        const [generalId, salesId] = pyEnv["discuss.channel"].create([
            { name: "General" },
            { name: "Sales" },
        ]);
        const messageId = pyEnv["mail.message"].create({
            body: "Hello",
            model: "discuss.channel",
            res_id: salesId,
        });
        const url = `${getOrigin()}/mail/message/${messageId}`;
        onRpcBefore("/mail/message/post", (args) => {
            expect.step("message_post");
            // the body keeps the URL
            expect(args.post_data.body).toInclude(`>${url}</a>`);
        });
        await start();
        if (htmlEnabled) {
            getService("mail.composer").setHtmlComposer();
        }
        await openDiscuss(generalId);
        await focus(".o-mail-Composer-html");
        const editor = getEditorFromComposerEl(".o-mail-Composer");
        await pasteText(editor, url);
        await waitFor(
            ".o-mail-Composer-html a.o_message_redirect_transformed[contenteditable='false']:text('Sales'):count(1)"
        );
        await press("Enter");
        await waitFor(".o-mail-Message a.o_message_redirect_transformed:text('Sales'):count(1)");
        await expect.waitForSteps(["message_post"]);
    });

    test(`pasted record link to a message is rendered as a message link (html: ${htmlEnabled})`, async () => {
        const pyEnv = await startServer();
        const [generalId, salesId] = pyEnv["discuss.channel"].create([
            { name: "General" },
            { name: "Sales" },
        ]);
        const messageId = pyEnv["mail.message"].create({
            body: "Hello",
            model: "discuss.channel",
            res_id: salesId,
        });
        const url = `${getOrigin()}/odoo/mail.message/${messageId}`;
        onRpcBefore("/mail/message/post", (args) => {
            expect.step("message_post");
            expect(args.post_data.body).toInclude(`class="o_message_redirect"`);
            expect(args.post_data.body).toInclude(`>${url}</a>`);
        });
        await start();
        if (htmlEnabled) {
            getService("mail.composer").setHtmlComposer();
        }
        await openDiscuss(generalId);
        await focus(".o-mail-Composer-html");
        const editor = getEditorFromComposerEl(".o-mail-Composer");
        await pasteText(editor, url);
        await waitFor(
            ".o-mail-Composer-html a.o_message_redirect_transformed[contenteditable='false']:text('Sales'):count(1)"
        );
        await press("Enter");
        await waitFor(".o-mail-Message a.o_message_redirect_transformed:text('Sales'):count(1)");
        await expect.waitForSteps(["message_post"]);
    });

    test(`pasted link to an unknown message is posted as a message link (html: ${htmlEnabled})`, async () => {
        const pyEnv = await startServer();
        const channelId = pyEnv["discuss.channel"].create({ name: "General" });
        const url = `${getOrigin()}/mail/message/999999`;
        onRpcBefore("/mail/message/post", (args) => {
            expect.step("message_post");
            expect(args.post_data.body).toInclude(`class="o_message_redirect"`);
            expect(args.post_data.body).toInclude(`data-oe-id="999999"`);
            expect(args.post_data.body).toInclude(`>${url}</a>`);
        });
        await start();
        if (htmlEnabled) {
            getService("mail.composer").setHtmlComposer();
        }
        await openDiscuss(channelId);
        await focus(".o-mail-Composer-html");
        await pasteText(getEditorFromComposerEl(".o-mail-Composer"), url);
        await press("Enter");
        await expect.waitForSteps(["message_post"]);
    });

    test(`copied message and record links are rendered again when pasted (html: ${htmlEnabled})`, async () => {
        const pyEnv = await startServer();
        const partnerId = pyEnv["res.partner"].create({ name: "Lena" });
        const [generalId, salesId] = pyEnv["discuss.channel"].create([
            { name: "General" },
            { name: "Sales" },
        ]);
        const messageId = pyEnv["mail.message"].create({
            body: "Hello",
            model: "discuss.channel",
            res_id: salesId,
        });
        const messageUrl = `${getOrigin()}/mail/message/${messageId}`;
        const recordUrl = `${getOrigin()}/odoo/res.partner/${partnerId}`;
        onRpcBefore("/mail/message/post", (args) => {
            expect.step("message_post");
            expect(args.post_data.body).toInclude(`data-oe-model="mail.message"`);
            expect(args.post_data.body).toInclude(`>${messageUrl}</a>`);
            expect(args.post_data.body).toInclude(`data-oe-model="res.partner"`);
            expect(args.post_data.body).toInclude(`>${recordUrl}</a>`);
        });
        await start();
        if (htmlEnabled) {
            getService("mail.composer").setHtmlComposer();
        }
        await openDiscuss(generalId);
        await focus(".o-mail-Composer-html");
        pasteHtml(
            getEditorFromComposerEl(".o-mail-Composer"),
            `<a class="o_message_redirect o_message_redirect_transformed" href="${messageUrl}" data-oe-model="mail.message" data-oe-id="${messageId}"><span>Old channel</span></a> <a class="o_record_redirect o_record_redirect_transformed" href="${recordUrl}" data-oe-model="res.partner" data-oe-id="${partnerId}"><span>Old partner</span></a>`
        );
        await waitFor(
            `.o-mail-Composer-html a.o_message_redirect_transformed[href='${messageUrl}']:text('Sales'):count(1)`
        );
        await waitFor(
            `.o-mail-Composer-html a.o_record_redirect_transformed[href='${recordUrl}']:text('Lena'):count(1)`
        );
        await press("Enter");
        await expect.waitForSteps(["message_post"]);
        await waitFor(
            `.o-mail-Message a.o_message_redirect_transformed[href='${messageUrl}']:text('Sales'):count(1)`
        );
        await waitFor(
            `.o-mail-Message a.o_record_redirect_transformed[href='${recordUrl}']:text('Lena'):count(1)`
        );
    });
}

for (const htmlEnabled of [false, true]) {
    test(`pasted record link is rendered in the composer and once posted (html: ${htmlEnabled})`, async () => {
        defineActions([
            { id: 1, path: "contacts", res_model: "res.partner", views: [[false, "form"]] },
        ]);
        const pyEnv = await startServer();
        const partnerId = pyEnv["res.partner"].create({ name: "Lena" });
        const channelId = pyEnv["discuss.channel"].create({ name: "General" });
        const url = `${getOrigin()}/odoo/contacts/${partnerId}`;
        onRpcBefore("/mail/message/post", (args) => {
            expect.step("message_post");
            expect(args.post_data.body).toInclude(`data-oe-model="res.partner"`);
            expect(args.post_data.body).toInclude(`data-oe-id="${partnerId}"`);
            expect(args.post_data.body).toInclude(`>${url}</a>`);
        });
        await start();
        if (htmlEnabled) {
            getService("mail.composer").setHtmlComposer();
        }
        await openDiscuss(channelId);
        await focus(".o-mail-Composer-html");
        await pasteText(getEditorFromComposerEl(".o-mail-Composer"), url);
        await waitFor(
            `.o-mail-Composer-html a.o_record_redirect_transformed[href='${url}']:text('Lena'):count(1)`
        );
        await press("Enter");
        await waitFor(
            `.o-mail-Message a.o_record_redirect_transformed[href='${url}']:text('Lena'):count(1)`
        );
        await expect.waitForSteps(["message_post"]);
    });

    for (const kind of ["message", "record"]) {
        test(`undo turns a rendered ${kind} link back into its url, posted as is (html: ${htmlEnabled})`, async () => {
            const pyEnv = await startServer();
            const partnerId = pyEnv["res.partner"].create({ name: "Lena" });
            const [generalId, salesId] = pyEnv["discuss.channel"].create([
                { name: "General" },
                { name: "Sales" },
            ]);
            const messageId = pyEnv["mail.message"].create({
                body: "Hello",
                model: "discuss.channel",
                res_id: salesId,
            });
            const { linkClass, name, url } = {
                message: {
                    linkClass: "o_message_redirect",
                    name: "Sales",
                    url: `${getOrigin()}/mail/message/${messageId}`,
                },
                record: {
                    linkClass: "o_record_redirect",
                    name: "Lena",
                    url: `${getOrigin()}/odoo/res.partner/${partnerId}`,
                },
            }[kind];
            onRpcBefore("/mail/message/post", (args) => {
                expect.step("message_post");
                expect(args.post_data.body).toInclude(`<a href="${url}"`);
            });
            await start();
            if (htmlEnabled) {
                getService("mail.composer").setHtmlComposer();
            }
            await openDiscuss(generalId);
            await focus(".o-mail-Composer-html");
            await pasteText(getEditorFromComposerEl(".o-mail-Composer"), url);
            await waitFor(
                `.o-mail-Composer-html a.${linkClass}_transformed[href='${url}']:text('${name}'):count(1)`
            );
            await press(["control", "z"]);
            await waitFor(
                `.o-mail-Composer-html a.${linkClass}[href='${url}']:text('${url}'):count(1)`
            );
            await press(["control", "y"]);
            await waitFor(
                `.o-mail-Composer-html a.${linkClass}_transformed[href='${url}']:text('${name}'):count(1)`
            );
            await press(["control", "z"]);
            await waitFor(
                `.o-mail-Composer-html a.${linkClass}[href='${url}']:text('${url}'):count(1)`
            );
            await press("Enter");
            await expect.waitForSteps(["message_post"]);
            await waitFor(`.o-mail-Message a[href='${url}']:text('${url}'):count(1)`);
        });
    }

    for (const kind of ["message", "record"]) {
        test(`edited message renders its ${kind} links in the composer (html: ${htmlEnabled})`, async () => {
            const pyEnv = await startServer();
            const partnerId = pyEnv["res.partner"].create({ name: "Lena" });
            const [generalId, salesId] = pyEnv["discuss.channel"].create([
                { name: "General" },
                { name: "Sales" },
            ]);
            const linkedMessageId = pyEnv["mail.message"].create({
                body: "Hello",
                model: "discuss.channel",
                res_id: salesId,
            });
            const { id, linkClass, model, name, url } = {
                message: {
                    id: linkedMessageId,
                    linkClass: "o_message_redirect",
                    model: "mail.message",
                    name: "Sales",
                    url: `${getOrigin()}/mail/message/${linkedMessageId}`,
                },
                record: {
                    id: partnerId,
                    linkClass: "o_record_redirect",
                    model: "res.partner",
                    name: "Lena",
                    url: `${getOrigin()}/odoo/res.partner/${partnerId}`,
                },
            }[kind];
            pyEnv["mail.message"].create({
                author_id: serverState.partnerId,
                body: `<p><a class="${linkClass}" href="${url}" data-oe-model="${model}" data-oe-id="${id}">${url}</a></p>`,
                message_type: "comment",
                model: "discuss.channel",
                res_id: generalId,
            });
            await start();
            if (htmlEnabled) {
                getService("mail.composer").setHtmlComposer();
            }
            await openDiscuss(generalId);
            await hover(".o-mail-Message");
            await click(".o-mail-Message [title='Expand']");
            await click(".o-dropdown-item:text('Edit')");
            await waitFor(
                `.o-mail-Message .o-mail-Composer-html a.${linkClass}_transformed[href='${url}']:text('${name}'):count(1)`
            );
        });
    }
}

test("posted links to records are resolved as the web client opens them", async () => {
    defineActions([
        {
            id: 1,
            path: "contacts",
            res_model: "res.partner",
            views: [[false, "form"]],
            xml_id: "base.action_partner_form",
        },
        { id: 2, path: "discuss-app", tag: "mail.action_discuss", type: "ir.actions.client" },
    ]);
    const pyEnv = await startServer();
    const [bobId, lenaId, yanId, zaraId] = pyEnv["res.partner"].create([
        { name: "Bob" },
        { name: "Lena" },
        { name: "Yan" },
        { name: "Zara" },
    ]);
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const pathUrl = `${getOrigin()}/odoo/contacts/${bobId}`;
    const modelUrl = `${getOrigin()}/odoo/res.partner/${lenaId}`;
    const xmlIdUrl = `${getOrigin()}/odoo/action-base.action_partner_form/${yanId}`;
    const actionIdUrl = `${getOrigin()}/odoo/action-1/${zaraId}`;
    const clientActionUrl = `${getOrigin()}/odoo/discuss-app/${zaraId}`;
    const malformedUrl = `${getOrigin()}/odoo/contacts/${bobId}?q=100%`;
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await pasteText(
        getEditorFromComposerEl(".o-mail-Composer"),
        [pathUrl, modelUrl, xmlIdUrl, actionIdUrl, clientActionUrl, malformedUrl].join(" ")
    );
    await press("Enter");
    await waitFor(`.o-mail-Message a.o_record_redirect_transformed[href='${pathUrl}']:text(Bob)`);
    await waitFor(`.o-mail-Message a.o_record_redirect_transformed[href='${modelUrl}']:text(Lena)`);
    await waitFor(`.o-mail-Message a.o_record_redirect_transformed[href='${xmlIdUrl}']:text(Yan)`);
    await waitFor(
        `.o-mail-Message a.o_record_redirect_transformed[href='${actionIdUrl}']:text(Zara)`
    );
    await waitFor(`.o-mail-Message a[href='${clientActionUrl}']:text('${clientActionUrl}')`);
    await waitFor(`.o-mail-Message a[href='${malformedUrl}']:text('${malformedUrl}')`);
});

test("posted message link beside a record link keeps its id", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Lena" });
    const [generalId, salesId] = pyEnv["discuss.channel"].create([
        { name: "General" },
        { name: "Sales" },
    ]);
    const messageId = pyEnv["mail.message"].create({
        body: "Hello",
        model: "discuss.channel",
        res_id: salesId,
    });
    const messageUrl = `${getOrigin()}/mail/message/${messageId}`;
    const recordUrl = `${getOrigin()}/odoo/res.partner/${partnerId}`;
    await start();
    await openDiscuss(generalId);
    await focus(".o-mail-Composer-html");
    await pasteText(getEditorFromComposerEl(".o-mail-Composer"), `${messageUrl} ${recordUrl}`);
    await press("Enter");
    await waitFor(
        `.o-mail-Message a.o_message_redirect_transformed[data-oe-id='${messageId}']:text('Sales'):count(1)`
    );
    await waitFor(`.o-mail-Message a.o_record_redirect_transformed:text('Lena'):count(1)`);
});

test("sent record link with its own label is unmarked", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Lena" });
    const url = `${getOrigin()}/odoo/res.partner/${partnerId}`;
    await start();
    const body = await getService(RecordLinkPlugin).markRecordLinks(
        markup`<a class="o_record_redirect" href="${url}" data-oe-model="res.partner" data-oe-id="${partnerId}">see here</a>`
    );
    expect(body.toString()).toBe(`<a href="${url}">see here</a>`);
});

test("message link to a message known by its id only is rendered once fetched", async () => {
    const pyEnv = await startServer();
    const [generalId, salesId] = pyEnv["discuss.channel"].create([
        { name: "General" },
        { name: "Sales" },
    ]);
    const messageId = pyEnv["mail.message"].create({
        body: "Hello",
        model: "discuss.channel",
        res_id: salesId,
    });
    await start();
    getService("mail.store")["mail.message"].insert({ id: messageId });
    await openDiscuss(generalId);
    await focus(".o-mail-Composer-html");
    pasteText(
        getEditorFromComposerEl(".o-mail-Composer"),
        `${getOrigin()}/mail/message/${messageId}`
    );
    await waitFor(".o-mail-Composer-html a.o_message_redirect_transformed:text('Sales'):count(1)");
});

test("editing a message keeps the mention of a renamed partner", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Zara Smith" });
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: `Hello <a class="o_mail_redirect" data-oe-id="${partnerId}" data-oe-model="res.partner">@Zara</a>`,
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(".o-mail-Message .o-mail-Composer-html a.o_mail_redirect:text('@Zara'):count(1)");
    // the mention is checked once its partner is fetched
    await waitUntil(
        () => getService("mail.store")["res.partner"].get(partnerId)?.name === "Zara Smith"
    );
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", " again");
    await waitFor(".o-mail-Message .o-mail-Composer-html:contains('again'):count(1)");
    await waitFor(".o-mail-Message .o-mail-Composer-html a.o_mail_redirect:text('@Zara'):count(1)");
});
