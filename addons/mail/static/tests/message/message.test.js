import { setSelection } from "@html_editor/../tests/_helpers/selection";
import { tripleClick } from "@html_editor/../tests/_helpers/user_actions";

import { mailChatterMessageActionsInvisibleWhenNotHovered } from "@mail/../tests/mail_shared_tests";
import {
    click,
    contains,
    defineMailModels,
    dragenterFiles,
    dropFiles,
    focus,
    hover,
    inputFiles,
    insertText,
    listenStoreFetch,
    mailModels,
    onRpcBefore,
    openDiscuss,
    openFormView,
    openMessagingMenu,
    patchUiSize,
    SIZES,
    start,
    startServer,
    triggerHotkey,
    waitStoreFetch,
    MENU_ACTIVE_IDS,
} from "@mail/../tests/mail_test_helpers";
import { htmlInsertText } from "@mail/../tests/mail_test_helpers_html";
import { mail_store } from "@mail/../tests/mock_server/mail_mock_server";
import { MailMessage } from "@mail/../tests/mock_server/mock_models/mail_message";
import { Gif } from "@mail/core/common/gif";
import { Message } from "@mail/core/common/message";
import { LONG_PRESS_DELAY } from "@mail/utils/common/hooks";
import { after, describe, expect, test } from "@odoo/hoot";
import {
    animationFrame,
    leave,
    pointerDown,
    press,
    queryFirst,
    rightClick,
    waitFor,
} from "@odoo/hoot-dom";
import { advanceTime, mockDate, mockTouch, mockUserAgent, tick } from "@odoo/hoot-mock";
import {
    contains as webContains,
    Command,
    MockServer,
    mockService,
    mountWithCleanup,
    patchWithCleanup,
    serverState,
    withUser,
    getService,
} from "@web/../tests/web_test_helpers";
import { browser } from "@web/core/browser/browser";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { user } from "@web/core/user";
import { getOrigin, url } from "@web/core/utils/urls";

const { DateTime } = luxon;

describe.current.tags("desktop");
defineMailModels();

test(
    "Chatter message actions should be invisible when not mouse-hovered",
    mailChatterMessageActionsInvisibleWhenNotHovered
);

test("Start edition on click edit", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Message .o-mail-Composer-input", { value: "Hello world" });
    await click("button:text('cancel')");
    await contains(".o-mail-Message .o-mail-Composer-input", { count: 0 });
});

test.tags("html composer");
test("edit a message with styling keeps the styling", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "<strong>Hello world</strong>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    const composerService = getService("mail.composer");
    composerService.setHtmlComposer();
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Composer-html.odoo-editor-editable strong:contains('Hello world')");
});

test.tags("html composer");
test("edit a message styling", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "<strong>Hello world</strong>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    const composerService = getService("mail.composer");
    composerService.setHtmlComposer();
    await contains(".o-mail-Message[data-persistent] strong:contains(Hello world)", { count: 1 });
    await contains(".o-mail-Message[data-persistent] em:contains(Hello world)", {
        count: 0,
    });
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await focus(".o-mail-Message .o-mail-Composer-html.odoo-editor-editable");
    const editor = {
        document,
        editable: document.querySelector(
            ".o-mail-Message .o-mail-Composer-html.odoo-editor-editable"
        ),
    };
    await tripleClick(editor.editable);
    await press("Control+b");
    await press("Control+i");
    await click(".o-mail-Message button:text('save')");
    await contains(".o-mail-Message[data-persistent] strong:contains(Hello world)", { count: 0 });
    await contains(".o-mail-Message[data-persistent] em:contains(Hello world)", {
        count: 1,
    });
    await contains(".o-mail-Message-content:text('Hello world (edited)')");
});

test("Can only edit one message at a time", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    pyEnv["mail.message"].create([
        {
            author_id: serverState.partnerId,
            body: "Hello!",
            model: "discuss.channel",
            res_id: channelId,
            message_type: "comment",
        },
        {
            author_id: serverState.partnerId,
            body: "Goodbye!",
            model: "discuss.channel",
            res_id: channelId,
            message_type: "comment",
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']", {
        parent: [".o-mail-Message:has(:text('Goodbye!'))"],
    });
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Composer-input", { value: "Goodbye!" });
    await click(".o-mail-Message [title='Expand']", {
        parent: [".o-mail-Message:has(:text('Hello!'))"],
    });
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Message .o-mail-Composer-input", { count: 1 });
    await contains(".o-mail-Composer-input", { value: "Hello!" });
    await focus(".o-mail-Composer-input", { value: "" });
    await press("ArrowUp");
    await contains(".o-mail-Message .o-mail-Composer-input", { count: 1 });
    await contains(".o-mail-Composer-input", { value: "Goodbye!" });
});

test("Edit message (mobile)", async () => {
    patchUiSize({ size: SIZES.SM });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Edit')");
    await contains(".o-mail-Message.o-editing .o-mail-Composer-input", { value: "Hello world" });
    await click("button:text('Discard editing')");
    await contains(".o-mail-Message.o-editing .o-mail-Composer", { count: 0 });
    await contains(".o-mail-Message-content:text('Hello world')");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Edit')");
    await insertText(".o-mail-Message .o-mail-Composer-input", "edited message", { replace: true });
    await click(".o-mail-Message [data-icon='send']");
    await contains(".o-mail-Message-content:text('edited message (edited)')");
});

test("Can add reaction to a message on an ipad", async () => {
    mockTouch(true);
    mockUserAgent("android");

    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message");
    await pointerDown(".o-mail-Message");
    await advanceTime(LONG_PRESS_DELAY);
    await click("button:contains('Add a Reaction')");
    await click(".o-EmojiPicker-content .o-Emoji:contains('😀')");
    await contains(".o-mail-MessageReaction:contains('😀 1')");
});

test("Can join an existing reaction of a pinned message (mobile)", async () => {
    patchUiSize({ size: SIZES.SM });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    const messageId = pyEnv["mail.message"].create({
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
        pinned_at: "2025-01-01 00:00:00",
    });
    pyEnv["mail.message.reaction"].create({
        content: "👍",
        message_id: messageId,
        partner_id: pyEnv["res.partner"].create({ name: "Demo" }),
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-ChatWindow-moreActions");
    await click(".o-dropdown-item:text('Pinned Messages')");
    await contains(".o-discuss-PinnedMessagesPanel .o-mail-MessageReaction:contains('👍 1')");
    await click(
        ".o-discuss-PinnedMessagesPanel .o-mail-MessageReactions button[title='Add a Reaction']"
    );
    await click(".o-EmojiPicker-content .o-Emoji:contains('👍')");
    await contains(".o-discuss-PinnedMessagesPanel .o-mail-MessageReaction:contains('👍 2')");
});

test("Editing message keeps the mentioned roles", async () => {
    const pyEnv = await startServer();
    pyEnv["res.role"].create([{ name: "admin" }]);
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    await openDiscuss(channelId);
    await insertText(".o-mail-Composer-input", "@");
    await click(".o-mail-Composer-suggestion strong", { text: "admin" });
    await press("Enter");
    await contains(".o-mail-Message .o-discuss-mention", { text: "@admin" });
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Message .o-mail-Composer-input", { value: "@admin" });
    await insertText(".o-mail-Message .o-mail-Composer-input", "@admin edit", { replace: true });
    await click(".o-mail-Message button", { text: "save" });
    await contains(".o-mail-Message-content", { text: "@admin edit (edited)" });
    await contains(".o-mail-Message .o-discuss-mention", { text: "@admin" });
});

async function canEditMessageCommentInChatter({ isMacOS = false } = {}) {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "TestPartner" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "original message",
        message_type: "comment",
        model: "res.partner",
        res_id: partnerId,
    });
    if (isMacOS) {
        mockUserAgent("mac");
    }
    await start();
    await openFormView("res.partner", partnerId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Message .o-mail-Composer.o-focused");
    await webContains(".o-mail-Message .o-mail-Composer-input").edit("edited message");
    await click(".o-mail-Message button:text('save')");
    await contains(".o-mail-Message-content:text('edited message (edited)')");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(
        `.o-mail-Message:contains('Press ESC to cancel, ${isMacOS ? "CMD" : "CTRL"}-Enter to save')`
    );
    await contains(".o-mail-Message .o-mail-Composer.o-focused");
    await webContains(".o-mail-Message .o-mail-Composer-input").edit("edited again");
    await webContains(".o-mail-Message .o-mail-Composer-input").press("Enter");
    await animationFrame();
    await contains(".o-mail-Message .o-mail-Composer-input"); // still editing message
    await contains(".o-mail-Message .o-mail-Composer-input:value('edited again')"); // FIXME: even though value has trailing '\n', HOOT selector doesn't see it on the node
    await webContains(".o-mail-Message .o-mail-Composer-input").press([
        isMacOS ? "Command" : "Control",
        "Enter",
    ]);
    await contains(".o-mail-Message-content:text('edited again (edited)')");
    // save without change should keep (edited)
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Message .o-mail-Composer.o-focused");
    await contains(".o-mail-Message .o-mail-Composer-input:value('edited again')");
    await contains(
        `.o-mail-Message:contains('Press ESC to cancel, ${isMacOS ? "CMD" : "CTRL"}-Enter to save')`
    );
    await webContains(".o-mail-Message .o-mail-Composer-input").press([
        isMacOS ? "Command" : "Control",
        "Enter",
    ]);
    await contains(".o-mail-Message-content:text('edited again (edited)')");
}

test("Can edit message comment in chatter", async () => {
    await canEditMessageCommentInChatter();
});

test("Can edit message comment in chatter (MacOS)", async () => {
    await canEditMessageCommentInChatter({ isMacOS: true });
});

test("Can edit message using full composer", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "TestPartner" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "original message",
        message_type: "comment",
        model: "res.partner",
        res_id: partnerId,
    });
    mockService("action", {
        doAction(action) {
            if (action.res_model === "mail.compose.message") {
                expect(action.context.default_res_ids).toEqual([partnerId]);
                action.context.default_res_ids = JSON.stringify(action.context.default_res_ids);
            }
            return super.doAction(...arguments);
        },
    });
    await start();
    await openFormView("res.partner", partnerId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Composer");
    await click(".o-mail-Composer button[title='More Actions']");
    await click(".dropdown-item:contains('Edit in Full Composer')");

    const paragraph = await waitFor(".modal .odoo-editor-editable .o-paragraph");
    setSelection({
        anchorNode: paragraph.firstChild,
        anchorOffset: paragraph.textContent.length,
    });
    await contains(".modal .o_form_view");
    const editor = { document, editable: document.querySelector(".modal .odoo-editor-editable") };
    await htmlInsertText(editor, " updated");
    await click(".modal button:contains('Save')");
    await contains(".o-mail-Message-content:text('original message updated')");
});

test("Full composer opens with the message's live edited content", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "TestPartner" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "original message",
        message_type: "comment",
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Composer");
    await insertText(".o-mail-Message .o-mail-Composer-input", "new text", { replace: true });
    await click(".o-mail-Composer button[title='More Actions']");
    await click(".dropdown-item:contains('Edit in Full Composer')");
    await contains(".modal .odoo-editor-editable .o-paragraph:text('new text')");
    await contains(".modal .odoo-editor-editable:not(:text('original message'))");
});

test("Full composer opens with the attachments of the inline edit composer once uploaded", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "TestPartner" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "original message",
        message_type: "comment",
        model: "res.partner",
        res_id: partnerId,
    });
    const { promise: uploadAllowed, resolve: allowUpload } = Promise.withResolvers();
    onRpcBefore("/mail/attachment/upload", () => uploadAllowed);
    const defaultAttachmentNames = [];
    mockService("action", {
        doAction(action) {
            if (action.res_model === "mail.compose.message") {
                for (const id of action.context.default_attachment_ids) {
                    defaultAttachmentNames.push(pyEnv["ir.attachment"].browse(id)[0].name);
                }
            }
            return super.doAction(...arguments);
        },
    });
    await start();
    await openFormView("res.partner", partnerId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await inputFiles(".o-mail-Message .o-mail-Composer .o_input_file", [
        new File(["hello, world"], "text.txt", { type: "text/plain" }),
    ]);
    await contains(".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer.o-isUploading");
    await click(".o-mail-Message .o-mail-Composer button[title='More Actions']");
    await click(".dropdown-item:contains('Edit in Full Composer')");
    await contains(".o_notification:text('Please wait while the file is uploading.')");
    await contains(".modal", { count: 0 });
    allowUpload();
    await contains(
        ".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:not(.o-isUploading)"
    );
    await click(".o-mail-Message .o-mail-Composer button[title='More Actions']");
    await click(".dropdown-item:contains('Edit in Full Composer')");
    await contains(".modal .o_form_view");
    expect(defaultAttachmentNames).toEqual(["text.txt"]);
});

test("Files added in the full composer of an edited message stay out of the chatter composer", async () => {
    const originalViews = mailModels.MailComposeMessage._views;
    mailModels.MailComposeMessage._views = {
        "form,false": `
            <form js_class="mail_composer_form">
                <field name="model" invisible="1"/>
                <field name="res_ids" invisible="1"/>
                <field name="body" widget="html_composer_message"/>
                <field name="attachment_ids" widget="mail_composer_attachment_list"/>
                <footer>
                    <button name="action_update_message" type="object" string="Save"/>
                    <field name="attachment_ids" widget="mail_composer_attachment_selector"/>
                </footer>
            </form>
        `,
    };
    after(() => (mailModels.MailComposeMessage._views = originalViews));
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "TestPartner" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "original message",
        message_type: "comment",
        model: "res.partner",
        res_id: partnerId,
    });
    mockService("action", {
        doAction(action) {
            if (action.res_model === "mail.compose.message") {
                action.context.default_res_ids = JSON.stringify(action.context.default_res_ids);
            }
            return super.doAction(...arguments);
        },
    });
    await start();
    await openFormView("res.partner", partnerId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message .o-mail-Composer button[title='More Actions']");
    await click(".dropdown-item:contains('Edit in Full Composer')");
    await inputFiles(".modal .o_field_mail_composer_attachment_selector .o_input_file", [
        new File(["hello, world"], "text.txt", { type: "text/plain" }),
    ]);
    await contains(".modal [name='attachment_ids'] a:text('text.txt')");
    // same with a file dropped on the full composer
    const droppedFile = new File(["dropped"], "dropped.txt", { type: "text/plain" });
    await dragenterFiles(".modal .o_form_view", [droppedFile]);
    await dropFiles(".o-Dropzone", [droppedFile]);
    await contains(".modal [name='attachment_ids'] a:text('dropped.txt')");
    await click(".modal button:contains('Save')");
    await contains(".modal", { count: 0 });
    await click(".o-mail-Chatter-sendMessage");
    await contains(".o-mail-Chatter .o-mail-Composer");
    await contains(".o-mail-Chatter .o-mail-Composer .o-mail-AttachmentContainer", { count: 0 });
});

test("Editing a message written with the full composer offers to reopen it", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "TestPartner" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: '<span data-o-mail-full-composer="1"></span><p>rich <strong>content</strong></p>',
        message_type: "comment",
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Message .o-mail-Composer-input:disabled");
    await contains(".o_popover:has(:text('Continue with Full Composer?'))");
    await click(".o_popover button:contains('No')");
    await contains(".o_popover", { count: 0 });
    await contains(".o-mail-Message .o-mail-Composer-input:not(:disabled)");
});

test("Basic list of edit message actions in chatter", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "TestPartner" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "original message",
        message_type: "comment",
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Message .o-mail-Composer.o-focused");
    await click(".o-mail-Message .o-mail-Composer button[title='More Actions']");
    await contains(".dropdown-menu .dropdown-item", { count: 2 });
    await contains(".dropdown-menu .dropdown-item:has(:text('Attach Files'))");
    await contains(".dropdown-menu .dropdown-item:has(:text('Edit in Full Composer'))");
});

test("Cursor is at end of composer input on edit", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "",
    });
    pyEnv["mail.message"].create({
        body: "sattva",
        res_id: channelId,
        model: "discuss.channel",
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    const textarea = queryFirst(".o-mail-Composer-input");
    const contentLength = textarea.value.length;
    expect(textarea.selectionStart).toBe(contentLength);
    expect(textarea.selectionEnd).toBe(contentLength);
});

test("Stop edition on click cancel", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message button:text('cancel')");
    await contains(".o-mail-Message.o-editing .o-mail-Composer", { count: 0 });
});

test("Stop edition on press escape", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    triggerHotkey("Escape", false);
    await contains(".o-mail-Message.o-editing .o-mail-Composer", { count: 0 });
});

test("Stop edition on click save", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message button:text('save')");
    await contains(".o-mail-Message.o-editing .o-mail-Composer", { count: 0 });
});

test("Stop edition on press enter", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    triggerHotkey("Enter", false);
    await contains(".o-mail-Message.o-editing .o-mail-Composer", { count: 0 });
});

test("Do not stop edition on click away when clicking on emoji", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Composer button[title='Add Emojis']");
    await click(".o-EmojiPicker-content :nth-child(1 of .o-Emoji)");
    await contains(".o-mail-Message.o-editing .o-mail-Composer");
});

test("Edit and click save", async () => {
    mockDate("2025-01-01 12:00:00", +1);
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertText(".o-mail-Message .o-mail-Composer-input", "Goodbye World", { replace: true });
    await click(".o-mail-Message button:text('save')");
    await contains(".o-mail-Message-body:text('Goodbye World (edited)')");
    await contains("span[title='Last edited Jan 1, 2025, 1:00 PM']:contains('(edited)')");
});

test("Do not call server on save if no changes", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    onRpcBefore("/mail/message/update_content", () => expect.step("update_content"));
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message button:text('save')");
    await expect.waitForSteps([]);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertText(".o-mail-Message .o-mail-Composer-input", " - updated");
    await click(".o-mail-Message button:text('save')");
    await expect.waitForSteps(["update_content"]);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message button:text('save')");
    await expect.waitForSteps([]);
});

test("Update the link previews when a message is edited", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    onRpcBefore("/mail/link_preview", (args) => expect.step("link_preview"));
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertText(".o-mail-Message .o-mail-Composer-input", "http://odoo.com", {
        replace: true,
    });
    await click(".o-mail-Message button:text('save')");
    await contains(".o-mail-Message-body:has(:text('http://odoo.com'))");
    await expect.waitForSteps(["link_preview"]);
});

test("Scroll bar to the top when edit starts", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello world!".repeat(1000),
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Message .o-mail-Composer-input");
    const textarea = document.querySelector(".o-mail-Message .o-mail-Composer-input");
    expect(textarea.scrollHeight).toBeGreaterThan(textarea.clientHeight);
    await contains(".o-mail-Message .o-mail-Composer-input", { scroll: 0 });
});

test("[text composer] mentions and special mentions are kept when editing message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: '<div>Hello <a class="o_mail_redirect" target="_blank">@Mitchell Admin</a> and <a href="#" class="o-discuss-mention">@everyone</a></div>',
        model: "discuss.channel",
        partner_ids: [serverState.partnerId],
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message:has(:text('Hello @Mitchell Admin and @everyone'))", {
        contains: [
            ["a.o_mail_redirect:text('@Mitchell Admin')"],
            ["a.o-discuss-mention:text('@everyone')"],
        ],
    });
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertText(".o-mail-Message .o-mail-Composer-input", " abc");
    await click(".o-mail-Message button:text('save')");
    await contains(
        ".o-mail-Message:has(:text('Hello @Mitchell Admin and @everyone abc (edited)'))",
        {
            contains: [
                ["a.o_mail_redirect:text('@Mitchell Admin')"],
                ["a.o-discuss-mention:text('@everyone')"],
            ],
        }
    );
});

test.tags("html composer");
test("mentions and special mentions are kept when editing message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    await start();
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: '<div>Hello <a class="o_mail_redirect" target="_blank">@Mitchell Admin</a> and <a href="#" class="o-discuss-mention">@everyone</a></div>',
        model: "discuss.channel",
        partner_ids: [serverState.partnerId],
        res_id: channelId,
        message_type: "comment",
    });
    const composerService = getService("mail.composer");
    composerService.setHtmlComposer();
    await openDiscuss(channelId);
    await contains(".o-mail-Message:has(:text('Hello @Mitchell Admin and @everyone'))", {
        contains: [
            ["a.o_mail_redirect:text('@Mitchell Admin')"],
            ["a.o-discuss-mention:text('@everyone')"],
        ],
    });
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Message .o-mail-Composer-html", {
        text: "Hello \uFEFF@Mitchell Admin\uFEFF and \uFEFF@everyone",
        contains: [
            ["a.o_mail_redirect[contenteditable=false]", { text: "@Mitchell Admin" }],
            ["a.o-discuss-mention[contenteditable=false]", { text: "@everyone" }],
        ],
    });
    const editor = {
        document,
        editable: document.querySelector(
            ".o-mail-Message .o-mail-Composer-html.odoo-editor-editable"
        ),
    };
    const paragraph = editor.editable.querySelector("div.o-paragraph");
    setSelection({
        anchorNode: paragraph,
        anchorOffset: paragraph.childNodes.length,
    });
    await htmlInsertText(editor, " abc");
    await click(".o-mail-Message button:text('save')");
    await contains(
        ".o-mail-Message:has(:text('Hello @Mitchell Admin and @everyone abc (edited)'))",
        {
            contains: [
                ["a.o_mail_redirect:text('@Mitchell Admin')"],
                ["a.o-discuss-mention:text('@everyone')"],
            ],
        }
    );
});

test("can add new mentions when editing message", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        email: "testpartner@odoo.com",
        name: "TestPartner",
    });
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello",
        model: "discuss.channel",
        partner_ids: [serverState.partnerId],
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertText(".o-mail-Message .o-mail-Composer-input", " @");
    await click(".o-mail-Composer-suggestion strong:text('TestPartner')");
    await contains(".o-mail-Composer-input", { value: "Hello @TestPartner " });
    await click(".o-mail-Message button:text('save')");
    await contains(".o-mail-Message:has(:text('Hello @TestPartner (edited)'))", {
        contains: ["a.o_mail_redirect:text('@TestPartner')"],
    });
});

test("edit message with multiple mentions keeps the links", async () => {
    const pyEnv = await startServer();
    const partnersId = pyEnv["res.partner"].create([
        {
            // id: 123
            email: "testpartner1@odoo.com",
            name: "Test Partner",
        },
        {
            // id: 1234
            email: "testpartner2@odoo.com",
            name: "Other Partner",
        },
        {
            // id: 125
            email: "testpartner3@odoo.com",
            name: "Test Partner Junior",
        },
    ]);
    // Craft partner id whose value is included in other partner's id, e.g. "123" and "1234".
    // Mentions are presented by partner id and should be detected unambiguously.
    const idOverrides = [{ id: 123 }, { id: 1234 }, { id: 125 }];
    partnersId.forEach((p, i) => {
        pyEnv["res.partner"].write(p, idOverrides[i]);
    });

    pyEnv["mail.message"].create([
        {
            author_id: serverState.partnerId,
            body: "@Other Partner says hi to @Test Partner",
            model: "res.partner",
            message_type: "comment",
            partner_ids: [123, 1234],
            res_id: serverState.partnerId,
        },
        {
            author_id: serverState.partnerId,
            body: "@Test Partner Junior says hi to @Test Partner",
            model: "res.partner",
            message_type: "comment",
            partner_ids: [123, 125],
            res_id: serverState.partnerId,
        },
    ]);
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await click(".o-mail-Message:eq(0) [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertText(".o-mail-Message:eq(0) .o-mail-Composer-input", " with edit");
    await click(".o-mail-Message button", { text: "save" });
    await contains('.o-mail-Message:eq(0) a.o_mail_redirect[data-oe-id="125"]', {
        text: "@Test Partner Junior",
    });
    await contains('.o-mail-Message:eq(0) a.o_mail_redirect[data-oe-id="123"]', {
        text: "@Test Partner",
    });
    await click(".o-mail-Message:eq(1) [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertText(".o-mail-Message:eq(1) .o-mail-Composer-input", " with edit");
    await click(".o-mail-Message button", { text: "save" });
    await contains('.o-mail-Message:eq(1) a.o_mail_redirect[data-oe-id="1234"]', {
        text: "@Other Partner",
    });
    await contains('.o-mail-Message:eq(1) a.o_mail_redirect[data-oe-id="123"]', {
        text: "@Test Partner",
    });
});

test("Other messages are grayed out when replying to another one", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    pyEnv["mail.message"].create([
        { body: "Hello world", res_id: channelId, model: "discuss.channel" },
        { body: "Goodbye world", res_id: channelId, model: "discuss.channel" },
    ]);
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message", { count: 2 });
    await rightClick(".o-mail-Message", {
        parent: [".o-mail-Message:has(:text('Hello world'))"],
    });
    await click(".o-dropdown-item:contains('Reply')");
    await contains(".o-mail-Message.o-selected:has(:text('Hello world'))");
    expect(
        getComputedStyle(queryFirst(".o-mail-Message:has(:text('Goodbye world'))")).opacity
    ).toBe("0.5");
    expect(getComputedStyle(queryFirst(".o-mail-Message:has(:text('Hello world))")).opacity).toBe(
        "1"
    );
});

test("Parent message body is displayed on replies", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        model: "discuss.channel",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message");
    await rightClick(".o-mail-Message");
    await click(".o-dropdown-item:contains('Reply')");
    await insertText(".o-mail-Composer-input", "FooBarFoo");
    await press("Enter");
    await contains(".o-mail-MessageInReply-message:text('Hello world')");
});

test("Updating the parent message of a reply also updates the visual of the reply", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const messageId = pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
        parent_id: messageId,
    });
    await start();
    await openDiscuss(channelId);
    await click(":nth-child(1 of .o-mail-Message) [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertText(".o-mail-Message .o-mail-Composer-input", "Goodbye World", {
        replace: true,
    });
    triggerHotkey("Enter");
    await contains(".o-mail-MessageInReply-message:text('Goodbye World (edited)')");
});

test("Deleting parent message of a reply should adapt reply visual", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Reply')");
    await insertText(".o-mail-Composer-input", "FooBarFoo");
    triggerHotkey("Enter", false);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Delete')");
    await click(".modal button:text('Delete')");
    await contains(".o-mail-MessageInReply:text('Original message was deleted')");
});

test("Can open emoji picker after edit mode", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message button:text('save')");
    await contains(".o-mail-Message:has(:text('Hello world'))");
    await click("[title='Add a Reaction']");
    await click(".o-mail-QuickReactionMenu [title='Toggle Emoji Picker']");
    await contains(".o-EmojiPicker");
});

test("Can add a reaction", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    await start();
    await openDiscuss(channelId);
    await click("[title='Add a Reaction']");
    await click(".o-mail-QuickReactionMenu [title='Toggle Emoji Picker']");
    await click(".o-Emoji:text('😅')");
    await contains(".o-mail-MessageReaction:text('😅 1')");
});

test("Can add a reaction (small but desktop)", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await click("[title='Add a Reaction']");
    await click(".o-Emoji", { text: "😅" });
    await contains(".o-mail-MessageReaction", { text: "😅1" });
});

test("Can remove a reaction", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    await start();
    await openDiscuss(channelId);
    await click("[title='Add a Reaction']");
    await click(".o-mail-QuickReactionMenu button:text('😅')");
    await click(".o-mail-MessageReaction");
    await contains(".o-mail-MessageReaction", { count: 0 });
});

test("Two users reacting with the same emoji", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const messageId = pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    pyEnv["mail.message.reaction"].create([
        {
            message_id: messageId,
            content: "😅",
            partner_id: serverState.partnerId,
        },
        {
            message_id: messageId,
            content: "😅",
            partner_id: partnerId,
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-MessageReaction:text('😅 2')");
    await click(".o-mail-MessageReaction:text('😅 1')");
    await contains(".o-mail-MessageReaction:text('😅 2')");
});

test("Reaction summary", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message:has(:text('Hello world'))");
    const partnerNames = ["Foo", "Bar", "FooBar", "Bob", "Baz"];
    const expectedSummaries = [
        "😅 :sweat_smile: reacted by Foo",
        "😅 :sweat_smile: reacted by Foo and Bar",
        "😅 :sweat_smile: reacted by Foo, Bar, and FooBar",
        "😅 :sweat_smile: reacted by Foo, Bar, FooBar, and 1 other",
        "😅 :sweat_smile: reacted by Foo, Bar, FooBar, and 2 others",
    ];
    for (const [idx, name] of partnerNames.entries()) {
        const partner_id = pyEnv["res.partner"].create({ name });
        const userId = pyEnv["res.users"].create({ partner_id });
        pyEnv["res.partner"].create({ name, user_ids: [Command.link(userId)] });
        await withUser(userId, async () => {
            await click(".o-mail-Message-actions [title='Add a Reaction']");
            await click(".o-mail-QuickReactionMenu button:text('😅')");
            await waitFor(`.o-mail-MessageReaction:text(😅 ${idx + 1})`, {
                exact: true,
                timeout: 3000,
            });
            await hover(".o-mail-MessageReaction");
            await contains(`.o-mail-MessageReactionList-preview:text('${expectedSummaries[idx]}')`);
            await leave(".o-mail-MessageReaction");
        });
    }
});

test("Reaction with long content stays inside the thread", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const messageId = pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    const content = "long".repeat(100);
    pyEnv["mail.message.reaction"].create({
        message_id: messageId,
        content,
        partner_id: serverState.partnerId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-MessageReaction");
    const contentRect = queryFirst(".o-mail-DiscussContent").getBoundingClientRect();
    const reactionRect = queryFirst(".o-mail-MessageReaction").getBoundingClientRect();
    expect(reactionRect.right).not.toBeGreaterThan(contentRect.right);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('View Reactions')");
    await contains(".o-mail-MessageReactionMenu-persona");
    const persona = queryFirst(".o-mail-MessageReactionMenu-persona");
    expect(persona.scrollWidth).not.toBeGreaterThan(persona.clientWidth);
    await contains(`.o-mail-MessageReactionMenu button[title='${content}']`);
});

test("Reaction summary closes when leaving it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const messageId = pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    pyEnv["mail.message.reaction"].create({
        message_id: messageId,
        content: "😅",
        partner_id: serverState.partnerId,
    });
    await start();
    await openDiscuss(channelId);
    await hover(".o-mail-MessageReaction");
    await contains(".o-mail-MessageReactionList-preview");
    await hover(".o-mail-MessageReactionList-preview");
    await hover(".o-mail-Composer-input");
    await contains(".o-mail-MessageReactionList-preview", { count: 0 });
});

test("Reaction summary opens again after clicking it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const messageId = pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    pyEnv["mail.message.reaction"].create({
        message_id: messageId,
        content: "😅",
        partner_id: serverState.partnerId,
    });
    await start();
    await openDiscuss(channelId);
    await hover(".o-mail-MessageReaction");
    await contains(".o-mail-MessageReactionList-preview");
    await hover(".o-mail-MessageReactionList-preview");
    await click(".o-mail-MessageReactionList-preview");
    await contains(".o-mail-MessageReactionMenu");
    await press("Escape");
    await contains(".o-mail-MessageReactionMenu", { count: 0 });
    await contains(".o-mail-MessageReactionList-preview", { count: 0 });
    await hover(".o-mail-MessageReaction");
    await contains(".o-mail-MessageReactionList-preview");
    await hover(".o-mail-Message-body");
    await hover(".o-mail-MessageReactionList-preview");
    await click(".o-mail-MessageReactionList-preview");
    await contains(".o-mail-MessageReactionMenu");
    await press("Escape");
    await contains(".o-mail-MessageReactionMenu", { count: 0 });
    await contains(".o-mail-MessageReactionList-preview", { count: 0 });
    await hover(".o-mail-MessageReaction");
    await contains(".o-mail-MessageReactionList-preview");
    await hover(".o-mail-Message-body");
    await hover(".o-mail-MessageReaction");
    await hover(".o-mail-MessageReactionList-preview");
    await click(".o-mail-MessageReactionList-preview");
    await contains(".o-mail-MessageReactionMenu");
    await press("Escape");
    await contains(".o-mail-MessageReactionMenu", { count: 0 });
    await contains(".o-mail-MessageReactionList-preview", { count: 0 });
    await hover(".o-mail-MessageReaction");
    await contains(".o-mail-MessageReactionList-preview");
});

test("Select already reacted emoji from quick reaction removes the reaction on message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message-actions [title='Add a Reaction']");
    await click(".o-mail-QuickReactionMenu button:text('😅')");
    await contains(".o-mail-MessageReaction:text('😅 1')");
    await click(".o-mail-Message-actions [title='Add a Reaction']");
    await click(".o-mail-QuickReactionMenu button:text('😅')");
    await contains(".o-mail-MessageReaction", { count: 0 });
});

test("basic rendering of message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["res.users"].create({
        partner_id: partnerId,
        name: "Demo",
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "<p>body</p>",
        date: "2019-04-20 10:00:00",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message");
    await contains(".o-mail-Message .o-mail-Message-content:text('body')");
    const partner = pyEnv["res.partner"].search_read([["id", "=", partnerId]])[0];
    await contains(
        `.o-mail-Message .o-mail-Message-sidebar .o-mail-Message-avatarContainer img.cursor-pointer[data-src='${getOrigin()}/web/image/res.partner/${partnerId}/avatar_128?unique=${
            deserializeDateTime(partner.write_date).ts
        }']`
    );
    await contains(
        ".o-mail-Message .o-mail-Message-header .o-mail-Message-author.cursor-pointer:text('Demo')"
    );
    await contains(
        `.o-mail-Message .o-mail-Message-header .o-mail-Message-date[title='${deserializeDateTime(
            "2019-04-20 10:00:00"
        ).toLocaleString({ ...DateTime.DATETIME_MED }, { locale: user.lang })}']`
    );
});

test("should not be able to reply to temporary/transient messages", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    await openDiscuss(channelId);
    // these user interactions is to forge a transient message response from channel command "/who"
    await insertText(".o-mail-Composer-input", "/who");
    await click(".o-mail-Composer button[title='Send']:enabled");
    await contains(".o-mail-Message [title='Reply']", { count: 0 });
});

test.skip("squashed transient message should not have date in the sidebar", async () => {
    // FIXME: mock timezone not working
    mockDate("2024-03-26 10:00:00", 0);
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "Channel 1" });
    pyEnv["mail.message"].create([
        {
            body: "Hello world 1",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            body: "Hello world 2",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message.o-squashed");
    await contains(".o-mail-Message.o-squashed .o-mail-Message-sidebar:text('11:00')"); // FIXME: should be 10:00
    await insertText(".o-mail-Composer-input", "/who");
    await click(".o-mail-Composer button[title='Send']:enabled");
    await contains(".o-mail-Message:has(:text('You are alone in this channel.'))");
    await insertText(".o-mail-Composer-input", "/who");
    await click(".o-mail-Composer button[title='Send']:enabled");
    await click(":nth-child(2 of .o-mail-Message.o-squashed");
    await tick();
    await contains(".o-mail-Message.o-squashed:eq(1) .o-mail-Message-sidebar:text('11:00')"); // FIXME: should be 10:00
});

test("message comment of same author within 5min. should be squashed", async () => {
    mockDate("2024-03-26 10:00:00", 0);
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["mail.message"].create([
        {
            author_id: partnerId,
            body: "<p>body1</p>",
            date: "2019-04-20 10:00:00",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: partnerId,
            body: "<p>body2</p>",
            date: "2019-04-20 10:02:30",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: partnerId,
            body: "<p>body3</p>",
            date: "2019-04-20 10:04:00",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message", { count: 3 });
    await contains(".o-mail-Message", {
        contains: [
            [".o-mail-Message-content:text('body1')"],
            [".o-mail-Message-header"],
            [".o-mail-Message-sidebar", { contains: [".o-mail-Message-date", { count: 0 }] }],
        ],
    });
    await contains(".o-mail-Message", {
        contains: [
            [".o-mail-Message-content:text('body2')"],
            [".o-mail-Message-header", { count: 0 }],
            [".o-mail-Message-sidebar", { contains: [".o-mail-Message-date", { count: 0 }] }],
        ],
    });
    await click(".o-mail-Message:has(:text('body2'))");
    await contains(".o-mail-Message", {
        contains: [
            [".o-mail-Message-content:text('body2')"],
            [".o-mail-Message-sidebar .o-mail-Message-date:text('10:02 AM')"],
        ],
    });
    // body3 has a different message_type than body2, so it is not squashed.
    await contains(".o-mail-Message:has(:text('body3')) .o-mail-Message-header");
});

test("pending message is squashed while it is being sent", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "<p>first</p>",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    const { promise: loadPromise, resolve: loadResolve } = Promise.withResolvers();
    // Simulate the answer reaching the client after the post.
    listenStoreFetch("/discuss/channel/messages", {
        async onRpc(request) {
            const res = await mail_store.bind(MockServer.current)(request);
            await loadPromise;
            return res;
        },
    });
    onRpcBefore("/mail/message/post", () => new Promise(() => {}));
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Thread-empty");
    await insertText(".o-mail-Composer-input", "second");
    await click("button[title='Send']:enabled");
    await contains(".o-mail-Thread-empty", { count: 0 }); // wait for the pending message
    loadResolve();
    await waitStoreFetch("/discuss/channel/messages");
    await contains(".o-mail-Message.o-squashed:has(:text('second'))");
});

test("open author avatar card", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        name: "Demo",
        email: "demo@example.com",
        phone: "+5646548",
    });
    pyEnv["res.users"].create({
        partner_id: partnerId,
        name: "Demo",
    });
    const [channelId_1] = pyEnv["discuss.channel"].create([
        { name: "General" },
        {
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId }),
                Command.create({ partner_id: partnerId }),
            ],
            channel_type: "chat",
        },
    ]);
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "not empty",
        model: "discuss.channel",
        res_id: channelId_1,
    });
    await start();
    await openDiscuss(channelId_1);
    await contains(".o-mail-NotificationItem.o-active:has(:text('General'))");
    await contains(".o-mail-DiscussContent .o-mail-Message-avatarContainer img");
    await click(".o-mail-DiscussContent .o-mail-Message-avatarContainer img");
    await contains(".o_avatar_card");
    await contains(".o-mail-avatar-card-name:text('Demo')");
    await contains(".o_card_user_infos > a:text('demo@example.com')");
    await contains(".o_card_user_infos > a:text('+5646548')");
});

test("add message to bookmark", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const messageId = pyEnv["mail.message"].create({
        body: "not empty",
        model: "discuss.channel",
        res_id: channelId,
    });
    listenStoreFetch("add_bookmark", { logParams: ["add_bookmark"] });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message");
    await rightClick(".o-mail-Message");
    await contains(".o-dropdown-item:text('Bookmark')");
    await contains(".o-dropdown-item:text('Bookmark') i[data-icon='bookmark']");
    await contains("button:has(:text('Bookmarks'))", { count: 0 });
    await click(".o-dropdown-item:text('Bookmark')");
    await contains("button:has(:text('Bookmarks'))", { contains: [".badge:text('1')"] });
    await waitStoreFetch([["add_bookmark", { message_id: messageId }]]);
    await contains(".o-mail-Message [title='Bookmarked']");
});

test("remove message from bookmarks", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const messageId = pyEnv["mail.message"].create({
        body: "not empty",
        bookmarked_partner_ids: [serverState.partnerId],
        model: "discuss.channel",
        res_id: channelId,
    });
    listenStoreFetch("remove_bookmark", { logParams: ["remove_bookmark"] });
    await start();
    await openDiscuss(channelId);
    await contains("button:has(:text('Bookmarks'))", { contains: [".badge:text('1')"] });
    await contains(".o-mail-Message [title='Bookmarked']");
    await rightClick(".o-mail-Message");
    await contains(".o-mail-Message[data-right-clicking]");
    await contains(".o-dropdown-item:text('Remove from Bookmarks') i[data-icon='bookmark']");
    await click(".o-dropdown-item:text('Remove from Bookmarks')");
    await contains("button:has(:text('Bookmarks'))", { count: 0 });
    await waitStoreFetch([["remove_bookmark", { message_id: messageId }]]);
    await contains(".o-mail-Message:not(:has([title='Bookmarked']))");
    await contains(".o-mail-Message:not([data-right-clicking])");
    await rightClick(".o-mail-Message");
    await contains(".o-mail-Message[data-right-clicking]");
    await contains(".o-dropdown-item:text('Bookmark') i[data-icon='bookmark']");
});

test("can bookmark a persistent message without thread", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const messageId = pyEnv["mail.message"].create({
        body: "Test",
        message_type: "user_notification",
        needaction: true,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.NOTIFICATION);
    await click(".o-mail-MessageInCard:has(:text('Test')) [title='Message Actions']");
    await click(".o-dropdown-item:text('Bookmark')");
    await click(".o-mail-MessagingMenu-tab:has(:text('Bookmarks'))");
    await contains(".o-mail-MessagingMenuItem:has(:text('You: Test'))");
});

test("Name of message author is only displayed in chat window for partners others than the current user", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ channel_type: "channel" });
    const partnerId = pyEnv["res.partner"].create({ name: "Not the current user" });
    pyEnv["mail.message"].create([
        {
            body: "not empty",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: partnerId,
            body: "not empty",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem");
    await contains(".o-mail-Message-author:text('Not the current user')");
});

test("Name of message author is not displayed in chat window for channel of type chat", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ channel_type: "chat" });
    const partnerId = pyEnv["res.partner"].create({ name: "A" });
    pyEnv["mail.message"].create([
        {
            body: "not empty",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: partnerId,
            body: "not empty",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    await start();
    await openMessagingMenu();
    await click(".o-mail-NotificationItem");
    await contains(".o-mail-Message-author", { count: 0 });
});

test("click on message edit button should open edit composer", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        body: "not empty",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Message .o-mail-Composer");
});

test("Notification Sent", async () => {
    const pyEnv = await startServer();
    const [threadId, partnerId, partnerCcId] = pyEnv["res.partner"].create([
        {},
        { name: "Someone", partner_share: true },
        { name: "SomeoneInCc", partner_share: true },
    ]);
    const messageId = pyEnv["mail.message"].create({
        body: "not empty",
        message_type: "email",
        model: "res.partner",
        res_id: threadId,
        partner_ids: [partnerId],
        partner_cc_ids: [partnerCcId],
    });
    const baseNotification = {
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "email",
    };
    pyEnv["mail.notification"].create([
        { ...baseNotification, res_partner_id: partnerId },
        { ...baseNotification, res_partner_id: partnerCcId },
    ]);
    await start();
    await openFormView("res.partner", threadId);
    await contains(".o-mail-Message");
    await contains(".o-mail-Message-notification");
    await contains(".o-mail-Message-notification i");
    expect(".o-mail-Message-notification i:first").toHaveAttribute("data-icon", "mail");
    await click(".o-mail-Message-notification");
    await contains(".o-mail-MessageNotificationPopover");
    await contains(".o-mail-MessageNotificationPopover i", { count: 2 });
    expect(".o-mail-MessageNotificationPopover i:first[data-icon='check']").toHaveAttribute(
        "data-icon",
        "check"
    );
    expect(".o-mail-MessageNotificationPopover i:last[data-icon='check']").toHaveAttribute(
        "data-icon",
        "check"
    );
    await contains(".o-mail-MessageNotificationPopover:text('ToSomeone CcSomeoneInCc')");
});

test("Check notification popover for incoming messages", async () => {
    const pyEnv = await startServer();
    const [threadId, partnerId] = pyEnv["res.partner"].create([
        {},
        { name: "Someone", partner_share: true },
    ]);
    const baseMessage = {
        body: "not empty",
        message_type: "email",
        model: "res.partner",
        res_id: threadId,
        partner_ids: [partnerId],
    };
    const emailTo = "incomingTo@ex.com",
        emailCc = "incomingCc@ex.com";
    const [messageToId, messageCcId] = pyEnv["mail.message"].create([
        { ...baseMessage, incoming_email_to: emailTo },
        { ...baseMessage, incoming_email_cc: emailCc },
    ]);
    const baseNotification = {
        notification_status: "sent",
        notification_type: "email",
        res_partner_id: partnerId,
    };
    pyEnv["mail.notification"].create([
        { ...baseNotification, mail_message_id: messageToId },
        { ...baseNotification, mail_message_id: messageCcId },
    ]);
    // We patch the store mock as it doesn't support incoming_email_to and incoming_email_cc.
    const originalStoreMessageFields = MailMessage.prototype._store_message_fields;
    patchWithCleanup(MailMessage.prototype, {
        _store_message_fields(res) {
            originalStoreMessageFields.apply(this, arguments);
            res.attr("incoming_email_to", [["incomingTo", emailTo]], {
                predicate: (m) => m.id === messageToId,
            });
            res.attr("incoming_email_cc", [["incomingCc", emailCc]], {
                predicate: (m) => m.id === messageCcId,
            });
        },
    });
    await start();
    await openFormView("res.partner", threadId);
    await contains(".o-mail-Message", { count: 2 });
    await click(".o-mail-Message-notification:first");
    await contains(".o-mail-MessageNotificationPopover");
    await contains(".o-mail-MessageNotificationPopover i", { count: 2 });
    expect(".o-mail-MessageNotificationPopover div:first i[data-icon='check']").toHaveAttribute(
        "data-icon",
        "check"
    );
    expect(".o-mail-MessageNotificationPopover div:last i[data-icon='send']").toHaveAttribute(
        "data-icon",
        "send"
    );
    await contains(
        ".o-mail-MessageNotificationPopover:text('ToSomeone CcincomingCc(incomingCc@ex.com)')"
    );
    await click(".o-mail-Message-notification:last");
    await contains(".o-mail-MessageNotificationPopover");
    await contains(".o-mail-MessageNotificationPopover i", { count: 2 });
    expect(".o-mail-MessageNotificationPopover div:first i[data-icon='check']").toHaveAttribute(
        "data-icon",
        "check"
    );
    expect(".o-mail-MessageNotificationPopover div:last i[data-icon='send']").toHaveAttribute(
        "data-icon",
        "send"
    );
    await contains(
        ".o-mail-MessageNotificationPopover:text('ToSomeone ToincomingTo(incomingTo@ex.com)')"
    );
});

test("Notification Error", async () => {
    const pyEnv = await startServer();
    const [threadId, partnerId] = pyEnv["res.partner"].create([
        {},
        { name: "Someone", partner_share: true },
    ]);
    const messageId = pyEnv["mail.message"].create({
        body: "not empty",
        message_type: "email",
        model: "res.partner",
        res_id: threadId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "exception",
        notification_type: "email",
        res_partner_id: partnerId,
    });
    await start();
    await openFormView("res.partner", threadId);
    await contains(".o-mail-Message");
    await contains(".o-mail-Message-notification");
    await contains(".o-mail-Message-notification i");
    expect(".o-mail-Message-notification i:first").toHaveAttribute("data-icon", "cancel");
    await click(".o-mail-Message-notification").then(() => {});
    await contains(".o-mail-MessageNotificationPopover");
    expect(".o-mail-MessageNotificationPopover i[data-icon='cancel'].text-danger").toHaveCount(1);
});

test("click on notification icon opens recipients list when no recipient", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Someone", partner_share: true });
    const messageId = pyEnv["mail.message"].create({
        body: "not empty",
        message_type: "email",
        model: "res.partner",
        res_id: partnerId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "exception",
        notification_type: "email",
    });
    await start();
    await openFormView("res.partner", partnerId);
    await click(".o-mail-Message-notification");
    await contains(".o-mail-MessageNotificationPopover:text('(Exception)')");
});

test('Quick edit (edit from Composer with ArrowUp) ignores empty ("deleted") messages.', async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "not empty",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "", // empty body
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message", { count: 2 }); // shows "This message has been removed" too
    triggerHotkey("ArrowUp");
    await contains(".o-mail-Message.o-editing");
    await contains(".o-mail-Message .o-mail-Composer-input", { value: "not empty" });
});

test("Can delete a message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "not empty",
        model: "discuss.channel",
        subject: "Hello, wanderer",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertText(".o-mail-Message .o-mail-Composer-input", "", { replace: true });
    triggerHotkey("Enter");
    await contains(".o-mail-Message:has(:text('not empty'))");
    await contains(
        ".modal-body p:text('Are you sure you want to permanently delete this message?')"
    );
    await click("button:text('Delete')");
    await contains(".o-mail-Message:has(:text('This message has been removed'))");
});

test("Message in message delete dialog should be read-only", async () => {
    // The message is meant for preview, not to trigger action such as 'Add a reaction'
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "not empty",
        model: "discuss.channel",
        subject: "Hello, wanderer",
        res_id: channelId,
        message_type: "comment",
        reaction_ids: [
            pyEnv["mail.message.reaction"].create({
                content: "😅",
                partner_id: serverState.partnerId,
            }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-MessageReaction");
    await contains(".o-mail-MessageReaction:text(😅 1)");
    const messageActionsSelector = ".o-mail-Message-actions";
    await contains(`${messageActionsSelector} [title='Add a Reaction']`);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Delete')");
    await contains(
        ".modal-body p:text('Are you sure you want to permanently delete this message?')"
    );
    await contains(".modal .pe-none .o-mail-Message"); // pe-none around message prevents any button click
    await contains(".modal .o-mail-MessageReaction");
    await contains(".modal .o-mail-MessageReaction:text(😅 1)");
    await contains(".modal .o-mail-Message [title='Add a Reaction']", { count: 0 });
    await contains(`.modal ${messageActionsSelector}`, { count: 0 });
});

test("Clear message body should not open message delete dialog if it has attachments", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "not empty",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
        attachment_ids: [
            pyEnv["ir.attachment"].create({ name: "test.txt", mimetype: "text/plain" }),
        ],
    });
    onRpcBefore("/mail/message/update_content", () => expect.step("update_content"));
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertText(".o-mail-Message .o-mail-Composer-input", "", { replace: true });
    triggerHotkey("Enter");
    await expect.waitForSteps(["update_content"]);
});

test("Clear message body and remove attachments should open message delete dialog", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    pyEnv["mail.message"].create({
        attachment_ids: [
            pyEnv["ir.attachment"].create({ name: "test.txt", mimetype: "text/plain" }),
        ],
        body: "not empty",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertText(".o-mail-Message .o-mail-Composer-input", "", { replace: true });
    await click(
        ".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:has(:text('test.txt')) .o-mail-Attachment-unlink"
    );
    triggerHotkey("Enter");
    await contains(
        ".modal-body p:text('Are you sure you want to permanently delete this message?')"
    );
});

test("Can remove saved attachments while editing a message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const [rickId, mortyId] = pyEnv["ir.attachment"].create([
        {
            name: "rick.txt",
            mimetype: "text/plain",
        },
        {
            name: "morty.txt",
            mimetype: "text/plain",
        },
    ]);
    pyEnv["mail.message"].create({
        attachment_ids: [rickId, mortyId],
        body: "<p>Hello</p>",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    onRpcBefore("/mail/message/update_content", () => expect.step("update_content"));
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(
        ".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:has(:text('rick.txt'))"
    );
    await contains(
        ".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:has(:text('morty.txt'))"
    );
    await click(
        ".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:has(:text('rick.txt')) .o-mail-Attachment-unlink"
    );
    await contains(
        ".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:has(:text('rick.txt'))",
        { count: 0 }
    );
    await contains(
        ".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:has(:text('morty.txt'))"
    );
    await click(".o-mail-Message button:text('save')");
    await expect.waitForSteps(["update_content"]);
    await contains(".o-mail-Message .o-mail-Composer", { count: 0 });
    await contains(".o-mail-Message .o-mail-AttachmentContainer", { count: 1 });
    await contains(".o-mail-Message .o-mail-AttachmentContainer:has(:text('morty.txt'))");
});

test("highlight the message mentioning the current user inside the channel", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ display_name: "Test Partner" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "General",
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "hello @Admin",
        model: "discuss.channel",
        partner_ids: [serverState.partnerId],
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message-bubble.o-orange");
});

test("not highlighting the message if not mentioning the current user inside the channel", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        display_name: "testPartner",
        email: "testPartner@odoo.com",
    });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "General",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "hello @testPartner",
        model: "discuss.channel",
        partner_ids: [partnerId],
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message-bubble:not(.o-orange)");
});

test("highlight the message mentioning the current user in the chatter", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Test Partner" });
    pyEnv["mail.message"].create([
        {
            author_id: partnerId,
            body: "message to @Admin",
            message_type: "comment",
            model: "res.partner",
            partner_ids: [serverState.partnerId],
            res_id: partnerId,
            subtype_id: pyEnv["mail.message.subtype"].search([
                ["subtype_xmlid", "=", "mail.mt_comment"],
            ])[0],
        },
        {
            author_id: partnerId,
            body: "note to @Admin",
            message_type: "comment",
            model: "res.partner",
            partner_ids: [serverState.partnerId],
            res_id: partnerId,
            subtype_id: pyEnv["mail.message.subtype"].search([
                ["subtype_xmlid", "=", "mail.mt_note"],
            ])[0],
        },
        {
            author_id: serverState.partnerId,
            body: "reply from Admin",
            message_type: "comment",
            model: "res.partner",
            partner_ids: [partnerId, serverState.partnerId],
            res_id: partnerId,
            subtype_id: pyEnv["mail.message.subtype"].search([
                ["subtype_xmlid", "=", "mail.mt_comment"],
            ])[0],
        },
    ]);
    await start();
    await openFormView("res.partner", partnerId);
    await contains(
        ".o-mail-Message:has(:text('message to @Admin')) .o-mail-Message-bubble.o-orange"
    );
    await contains(".o-mail-Message:has(:text('reply from Admin')) .o-mail-Message-bubble.o-green");
    await contains(".o-mail-Message:has(:text('note to @Admin'))");
    await contains(".o-mail-Message:has(:text('note to @Admin')) .o-mail-Message-bubble", {
        count: 0,
    });
});

test("allow attachment delete on authored message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    pyEnv["mail.message"].create({
        attachment_ids: [
            Command.create({
                mimetype: "image/jpeg",
                name: "BLAH",
                res_id: channelId,
                res_model: "discuss.channel",
            }),
        ],
        author_id: serverState.partnerId,
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-AttachmentImage");
    await click("button[title='Remove']");
    await contains(
        ".modal-dialog .modal-body p:text('Ready to say goodbye to \"BLAH\"? It will be gone forever!')"
    );
    await click(".modal-footer .btn-danger");
    await contains(".o-mail-AttachmentImage", { count: 0 });
});

test("prevent attachment delete on non-authored message in channels", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    pyEnv["mail.message"].create({
        attachment_ids: [
            Command.create({
                mimetype: "image/jpeg",
                name: "BLAH",
                res_id: channelId,
                res_model: "discuss.channel",
            }),
        ],
        author_id: partnerId,
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-AttachmentImage");
    await contains(".o-mail-AttachmentImage div[title='Remove']", { count: 0 });
});

test("Toggle bookmark should update bookmark counter on all tabs", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello world",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    const env1 = await start({ asTab: true });
    const env2 = await start({ asTab: true, waitUntilSubscribe: false });
    await openDiscuss(channelId, { target: env1 });
    await openDiscuss(undefined, { target: env2 });
    await contains(`${env1.selector} .o-mail-Message`);
    await rightClick(`${env1.selector} .o-mail-Message`);
    await click(`.o-dropdown-item:contains('Bookmark')`);
    await contains(`${env2.selector} button:has(:text('Bookmarks'))`, {
        contains: [".badge:text('1')"],
    });
});

test("allow attachment image download on message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "Blah.jpg",
        mimetype: "image/jpeg",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-AttachmentImage");
    await contains("button[title='Download']");
});

test("Can download all files of a message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    const [attachmentId_1, attachmentId_2, attachmentId_3] = pyEnv["ir.attachment"].create([
        { name: "test.png", mimetype: "image/png" },
        { name: "Blah.png", mimetype: "image/png" },
        { name: "shut.png", mimetype: "image/png" },
    ]);
    pyEnv["mail.message"].create([
        {
            attachment_ids: [attachmentId_1, attachmentId_2],
            body: "<p>Test</p>",
            model: "discuss.channel",
            res_id: channelId,
            message_type: "comment",
        },
        {
            attachment_ids: [attachmentId_3],
            model: "discuss.channel",
            res_id: channelId,
            message_type: "comment",
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await click(":nth-child(1 of .o-mail-Message) [title='Expand']");
    await contains(".o-dropdown-item:contains('Download Files')");
    await click(":nth-child(2 of .o-mail-Message) [title='Expand']");
    await contains(".o-dropdown-item:contains('Download Files')", { count: 0 });
});

test("Can remove files of message individually", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    const [attachmentId_1, attachmentId_2, attachmentId_3, attachmentId_4] = pyEnv[
        "ir.attachment"
    ].create([
        { name: "attachment1.txt", mimetype: "text/plain" },
        { name: "attachment2.txt", mimetype: "text/plain" },
        { name: "attachment3.txt", mimetype: "text/plain" },
        { name: "attachment4.txt", mimetype: "text/plain" },
    ]);
    pyEnv["mail.message"].create([
        {
            attachment_ids: [attachmentId_1, attachmentId_2],
            model: "discuss.channel",
            res_id: channelId,
            message_type: "comment",
        },
        {
            attachment_ids: [attachmentId_3],
            model: "discuss.channel",
            res_id: channelId,
            message_type: "comment",
        },
        {
            attachment_ids: [attachmentId_4],
            body: "<p>Test</p>",
            model: "discuss.channel",
            res_id: channelId,
            message_type: "comment",
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await contains(
        ":nth-child(1 of .o-mail-Message) :nth-child(1 of .o-mail-AttachmentContainer) [title='Remove']"
    );
    await contains(
        ":nth-child(1 of .o-mail-Message) :nth-child(2 of .o-mail-AttachmentContainer) [title='Remove']"
    );
    await contains(
        ":nth-child(2 of .o-mail-Message) .o-mail-AttachmentContainer [title='Remove']",
        { count: 0 }
    );
    await contains(":nth-child(3 of .o-mail-Message) .o-mail-AttachmentContainer [title='Remove']");
});

test("avatar card from author should be opened after clicking on their avatar", async () => {
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "Partner_1" },
        { name: "Partner_2", email: "partner2@mail.com", phone: "+15968415" },
    ]);
    pyEnv["res.users"].create({
        partner_id: partnerId_2,
        name: "Partner_2",
    });
    pyEnv["mail.message"].create({
        author_id: partnerId_2,
        body: "not empty",
        model: "res.partner",
        res_id: partnerId_1,
    });
    await start();
    await openFormView("res.partner", partnerId_1);
    await contains(".o-mail-Message-avatar");
    expect(".o-mail-Message-avatarContainer:first").toHaveClass("cursor-pointer");
    await click(".o-mail-Message-avatar");
    await contains(".o_avatar_card");
    await contains(".o-mail-avatar-card-name:text('Partner_2')");
    await contains(".o_card_user_infos > a:text('partner2@mail.com')");
    await contains(".o_card_user_infos > a:text('+15968415')");
});

test("avatar card from author should be opened after clicking on their name", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        name: "Demo",
        email: "demo@example.com",
        phone: "+5646548",
    });
    pyEnv["res.users"].create({
        partner_id: partnerId,
        name: "Demo",
    });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "not empty",
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await click(".o-mail-Message-author:text('Demo')");
    await contains(".o_avatar_card");
    await contains(".o-mail-avatar-card-name:text('Demo')");
    await contains(".o_card_user_infos > a:text('demo@example.com')");
    await contains(".o_card_user_infos > a:text('+5646548')");
});

test("subtype description should be displayed if it is different than body", async () => {
    const pyEnv = await startServer();
    const threadId = pyEnv["res.partner"].create({});
    const subtypeId = pyEnv["mail.message.subtype"].create({ description: "Bonjour" });
    pyEnv["mail.message"].create({
        body: "<p>Hello</p>",
        model: "res.partner",
        res_id: threadId,
        subtype_id: subtypeId,
    });
    await start();
    await openFormView("res.partner", threadId);
    await contains(".o-mail-Message-body:text('Hello Bonjour')");
});

test("subtype description should not be displayed if it is similar to body", async () => {
    const pyEnv = await startServer();
    const threadId = pyEnv["res.partner"].create({});
    const subtypeId = pyEnv["mail.message.subtype"].create({ description: "hello" });
    pyEnv["mail.message"].create({
        body: "<p>Hello</p>",
        model: "res.partner",
        res_id: threadId,
        subtype_id: subtypeId,
    });
    await start();
    await openFormView("res.partner", threadId);
    await contains(".o-mail-Message-body:text('Hello')");
});

test("data-oe-id & data-oe-model link redirection on click", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    pyEnv["mail.message"].create({
        body: '<p><a href="#" data-oe-id="250" data-oe-model="some.model">some.model_250</a></p>',
        model: "res.partner",
        res_id: partnerId,
    });
    mockService("action", {
        doAction(action) {
            if (action?.res_model === "res.partner") {
                return super.doAction(...arguments);
            }
            expect(action.type).toBe("ir.actions.act_window");
            expect(action.res_model).toBe("some.model");
            expect(action.res_id).toBe(250);
            expect.step("do-action:openFormView_some.model_250");
        },
    });
    await start();
    await openFormView("res.partner", partnerId);
    await click(".o-mail-Message-body a");
    await expect.waitForSteps(["do-action:openFormView_some.model_250"]);
});

test("Partner's avatar card should be opened after clicking on their mention", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        name: "Test Partner",
        email: "testpartner@odoo.com",
    });
    pyEnv["res.users"].create({ partner_id: partnerId });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await click("button:text('Send message')");
    await insertText(".o-mail-Composer-input", "@Te");
    await click(".o-mail-Composer-suggestion strong:text('Test Partner')");
    await contains(".o-mail-Composer-input", { value: "@Test Partner " });
    await click(".o-mail-Composer-send:enabled");
    await click(".o_mail_redirect");
    await contains(".o_avatar_card:contains('Test Partner')");
    // Ensure clicking the button closes the popover
    await click(".o_avatar_card_buttons button:text('View Profile')");
    await contains(".o_last_breadcrumb_item:text('Test Partner')");
    await contains(".o_avatar_card", { count: 0 });
});

test("delete all attachments of message without content should mark message as deleted", async () => {
    const pyEnv = await startServer();
    const attachmentId = pyEnv["ir.attachment"].create({
        mimetype: "text/plain",
        name: "Blah.txt",
    });
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Delete')");
    await click(".modal button:text('Delete')");
    await contains(".o-mail-Message:has(:text('This message has been removed'))");
});

test("delete all attachments of a message with some text content should still keep it displayed", async () => {
    const pyEnv = await startServer();
    const attachmentId = pyEnv["ir.attachment"].create({
        mimetype: "text/plain",
        name: "Blah.txt",
    });
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "Some content",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message");
    await click(".o-mail-AttachmentContainer button[title='Remove']");
    await click(".modal button:text('Delete')");
    await contains(".o-mail-Message");
});

test("message with subtype should be displayed (and not considered as empty)", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const subtypeId = pyEnv["mail.message.subtype"].create({ description: "Task created" });
    pyEnv["mail.message"].create({
        model: "discuss.channel",
        res_id: channelId,
        subtype_id: subtypeId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message-content:text('Task created')");
});

test("message considered deleted", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create([
        {
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            body: "",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            body: "<p></p>",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            body: "<p><br/></p>",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            body: "<p><br></p>",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            body: "<p>\n</p>",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            body: "<p>\r\n\r\n</p>",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            body: "<p>   </p>  ",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            body: '<span class="o-mail-Message-edited"></span>',
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message", { count: 9 });
    await contains(".o-mail-Message:has(:text('This message has been removed'))", { count: 9 });
});

test("message with html not to be considered empty", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        body: "<img src=''>",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message");
});

test("message with body 'test' should not be considered empty", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        body: "test",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message");
});

test("Mark as unread", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        name: "General",
    });
    const messageId = pyEnv["mail.message"].create({
        model: "discuss.channel",
        res_id: channelId,
        body: "Hello World!",
    });
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], {
        seen_message_id: messageId,
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Mark as Unread')");
    await contains(".o-mail-Thread-newMessage");
    await contains(".o-mail-MessagingMenuItem .o-discuss-badge:text('1')");
});

test("Avatar of unknown author for email message", async () => {
    const pyEnv = await startServer();
    pyEnv["mail.message"].create({
        body: "<p>Want to know features and benefits of using the new software.</p>",
        email_from: "md@oilcompany.fr",
        message_type: "email",
        subject: "Need Details",
        model: "res.partner",
        res_id: serverState.partnerId,
        author_id: null,
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await contains(".o-mail-Message-avatar[data-src*='mail/static/src/img/email_icon.png']");
});

test("Show email_from of message without author for email message", async () => {
    const pyEnv = await startServer();
    pyEnv["mail.message"].create({
        author_id: null,
        body: "<p>Want to know features and benefits of using the new software.</p>",
        email_from: "md@oilcompany.fr",
        message_type: "email",
        subject: "Need Details",
        model: "res.partner",
        res_id: serverState.partnerId,
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await contains(".o-mail-Message-author:text('md@oilcompany.fr')");
});

test("Avatar of unknown author for not email message", async () => {
    const pyEnv = await startServer();
    pyEnv["mail.message"].create({
        body: "<p>Want to know features and benefits of using the new software.</p>",
        email_from: "md@oilcompany.fr",
        message_type: "comment",
        subject: "Need Details",
        model: "res.partner",
        res_id: serverState.partnerId,
        author_id: null,
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await contains(".o-mail-Message-avatar[data-src*='/mail/static/src/img/smiley/avatar.jpg']");
});

test("Show email_from of message without author for not email message", async () => {
    const pyEnv = await startServer();
    pyEnv["mail.message"].create({
        author_id: null,
        body: "<p>Want to know features and benefits of using the new software.</p>",
        email_from: "md@oilcompany.fr",
        message_type: "comment",
        subject: "Need Details",
        model: "res.partner",
        res_id: serverState.partnerId,
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await contains(".o-mail-Message-author:text('md@oilcompany.fr')");
});

test("Message actions for 'email_outgoing' messages", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "TestPartner" });
    pyEnv["mail.message"].create({
        body: "Mass-sent email message",
        message_type: "email_outgoing",
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await contains(".o-mail-Message-actions button", { count: 2 });
    await contains(".o-mail-Message-actions button[title='Add a Reaction']");
    await contains(".o-mail-Message-actions button[title='Expand']");
    await click(".o-mail-Message [title='Expand']");
    await contains(".o-dropdown-item", { count: 8 });
    await contains(".o-dropdown-item:has(:text('Forward'))");
    await contains(".o-dropdown-item:has(:text('Reply All'))");
    await contains(".o-dropdown-item:has(:text('Pin'))");
    await contains(".o-dropdown-item:has(:text('Bookmark'))");
    await contains(".o-dropdown-item:has(:text('Copy Text'))");
    await contains(".o-dropdown-item:has(:text('Copy Message Link'))");
    await contains(".o-dropdown-item:has(:text('Translate'))");
    await contains(".o-dropdown-item:has(:text('Send Again'))");
});

test("Message should display attachments in order", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "not empty",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
        attachment_ids: [
            pyEnv["ir.attachment"].create({ name: "A.txt", mimetype: "text/plain" }),
            pyEnv["ir.attachment"].create({ name: "B.txt", mimetype: "text/plain" }),
            pyEnv["ir.attachment"].create({ name: "C.txt", mimetype: "text/plain" }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-AttachmentContainer:eq(0):has(:text('A.txt'))");
    await contains(".o-mail-AttachmentContainer:eq(1):has(:text('B.txt'))");
    await contains(".o-mail-AttachmentContainer:eq(2):has(:text('C.txt'))");
});

test("Can edit a message only containing an attachment", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "Blah.jpg",
        mimetype: "image/jpeg",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        author_id: serverState.partnerId,
        body: "",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Message.o-editing .o-mail-Composer-input");
});

test("Click on view reactions shows the reactions on the message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
    });
    await start();
    await openDiscuss(channelId);
    await click("[title='Add a Reaction']");
    await click(".o-mail-QuickReactionMenu button:text('😅')");
    await contains(".o-mail-MessageReaction:text('😅 1')");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('View Reactions')");
    await contains(".o-mail-MessageReactionMenu:has(:text('😅 1'))");
    await click(".o-mail-MessageReactionMenu-persona button[title=Remove]");
    await contains(".o-mail-MessageReactionMenu", { count: 0 });
});

test("Click on view reactions from right-click on message shows the reactions", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
        reaction_ids: [
            pyEnv["mail.message.reaction"].create({
                content: "😅",
                partner_id: serverState.partnerId,
            }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message");
    await rightClick(".o-mail-Message");
    await click(".o-dropdown-item:contains('View Reactions')");
    await contains(".o-mail-MessageReactionMenu:has(:text('😅 1'))");
});

test("Reactions are ordered by id", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    pyEnv["mail.message"].create({
        body: "Hello world",
        res_id: channelId,
        message_type: "comment",
        model: "discuss.channel",
        reaction_ids: [
            pyEnv["mail.message.reaction"].create({
                content: "🔰",
                partner_id: serverState.partnerId,
            }),
            pyEnv["mail.message.reaction"].create({
                content: "🔢",
                partner_id: serverState.partnerId,
            }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-MessageReaction:eq(0):text('🔰 1')");
    await contains(".o-mail-MessageReaction:eq(1):text('🔢 1')");
});

test("discuss - bigger font size when there is only emoji", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    await start();
    await openDiscuss(channelId);
    await insertText(".o-mail-Composer-input", "🥳");
    await press("Enter");
    await contains(".o-mail-Message-body:text('🥳')");
    await insertText(".o-mail-Composer-input", "not only emoji!! 😅");
    await press("Enter");
    await contains(".o-mail-Message-body:text('not only emoji!! 😅')");
    const [emojiMessage, textMessage] = document.querySelectorAll(".o-mail-Message-body");
    expect(
        parseFloat(getComputedStyle(emojiMessage).getPropertyValue("font-size"))
    ).toBeGreaterThan(parseFloat(getComputedStyle(textMessage).getPropertyValue("font-size")));
});

test("chatter - font size unchanged when there is only emoji", async () => {
    await startServer();
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await click(".o-mail-Chatter-sendMessage");
    await insertText(".o-mail-Composer-input", "🥳");
    await click(".o-mail-Composer-send:enabled");
    await contains(".o-mail-Message-body:text('🥳')");
    await click(".o-mail-Chatter-sendMessage");
    await insertText(".o-mail-Composer-input", "not only emoji!! 😅");
    await click(".o-mail-Composer-send:enabled");
    await contains(".o-mail-Message-body:text('not only emoji!! 😅')");
    const [emojiMessage, textMessage] = document.querySelectorAll(".o-mail-Message-body");
    expect(parseFloat(getComputedStyle(emojiMessage).getPropertyValue("font-size"))).toBe(
        parseFloat(getComputedStyle(textMessage).getPropertyValue("font-size"))
    );
});

test("Copy Message Link", async () => {
    patchWithCleanup(browser.navigator.clipboard, {
        writeText(text) {
            expect.step(text);
            super.writeText(text);
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "channel1" });
    const [, messageId_2] = pyEnv["mail.message"].create([
        {
            body: "Message without type",
            res_id: channelId,
            model: "discuss.channel",
        },
        {
            body: "Hello world",
            res_id: channelId,
            message_type: "comment",
            model: "discuss.channel",
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message", { count: 2 });
    await click(".o-mail-Message:eq(0) [title='Expand']");
    await contains(".o-dropdown-item:contains('Copy Message Link')", { count: 0 });
    await click(".o-mail-Message:eq(1) [title='Expand']");
    await click(".o-dropdown-item:contains('Copy Message Link')");
    const link = url(`/mail/message/${messageId_2}`);
    await expect.waitForSteps([link]);
    await insertText(".o-mail-Composer-input", link);
    await click("button[title='Send']:enabled");
    await contains(`.o-mail-Message a[href='${link}']:text('channel1')`);
});

test("deleted message should not have translate feature", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "not empty",
        message_type: "comment",
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await contains(".o-mail-Message:contains('not empty')");
    await click(".o-mail-Message [title='Expand']");
    await contains(".dropdown-menu");
    await contains(".dropdown-item:contains('Translate')");
    await click(".dropdown-item:contains('Delete')");
    await click(".modal button:contains('Delete')");
    await contains(".o-mail-Message:contains('This message has been removed')");
    await contains(".o-mail-Message [title='Add a Reaction']");
    await contains(".o-mail-Message [title*='Translate']", { count: 0 });
    await animationFrame(); // in case some extra rendering for expand
    if (queryFirst(".o-mail-Message [title='Expand']")) {
        // Translate could hide itself in 'Expand' menu
        await click(".o-mail-Message [title='Expand']");
        await contains(".dropdown-menu");
        await animationFrame(); // in case some rendering
        await contains(".dropdown-item:contains('Pin')");
        await contains(".dropdown-item:contains('Copy Message Link')");
        await contains(".dropdown-item:contains('Translate')", { count: 0 });
    }
});

test("display the notification message's posting date and time", async () => {
    mockDate("2025-01-01 12:00:00", +1);
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "Hogwarts" });
    const partnerId = pyEnv["res.partner"].create({ name: "Tom Riddle" });
    const userId = pyEnv["res.users"].create({
        name: "Harry Potter",
        partner_id: partnerId,
    });
    await start();
    await openDiscuss(channelId);
    await withUser(userId, () =>
        getService("mail.store").fetchStoreData("/discuss/channel/add_members", {
            channel_id: channelId,
            user_ids: [userId],
        })
    );
    const [{ date }] = pyEnv["mail.message"].search_read([["res_id", "=", channelId]]);
    const time = deserializeDateTime(date).toLocaleString(DateTime.TIME_SIMPLE, {
        locale: user.lang,
    });
    await contains(`.o-mail-NotificationMessage:text('Tom Riddle joined the channel${time}')`);
});

test("Pause GIF attachment when thread is not focused", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const attachmentId = pyEnv["ir.attachment"].create({
        mimetype: "image/gif",
        name: "foo.gif",
        type: "binary",
        res_id: channelId,
        res_model: "discuss.channel",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message");
    await focus(".o-mail-Thread");
    await contains(".o-mail-AttachmentImage:not([data-paused])");
    queryFirst(".o-mail-Thread").blur();
    await contains(".o-mail-AttachmentImage[data-paused]");
    await focus(".o-mail-Thread");
    await contains(".o-mail-AttachmentImage:not([data-paused])");
});

test("GIF snapshot loads same-origin URLs in CORS mode", async () => {
    patchWithCleanup(CanvasRenderingContext2D.prototype, {
        drawImage(image) {
            expect.step(`crossOrigin: ${image.crossOrigin}`);
            return super.drawImage(...arguments);
        },
    });
    await mountWithCleanup(Gif, {
        props: { src: `${window.location.origin}/web/static/img/sep-a.gif`, paused: true },
    });
    await expect.waitForSteps(["crossOrigin: anonymous"]);
});

test("Prettify message links", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "channel1" });
    const partnerId = pyEnv["res.partner"].create({
        email: "testpartner@odoo.com",
        name: "TestPartner",
    });
    const messageId_1 = pyEnv["mail.message"].create({
        body: "Message on partner",
        res_id: partnerId,
        model: "res.partner",
    });
    await start();
    await openDiscuss(channelId);
    await insertText(
        ".o-mail-Composer-input",
        `${url(`/mail/message/${messageId_1}`)} ${url(`/mail/message/100`)}`
    );
    await press("Enter");
    await contains(".o-mail-Message:has(:text('TestPartner'))");
    await contains(".o-mail-Message [data-icon='chat_bubble']");
    await contains(".o-mail-Message:has(:text('" + url(`/mail/message/100`) + "'))");
});

test("Clicking message link does not open a new tab", async () => {
    patchWithCleanup(window, {
        open() {
            throw new Error("Clicking message link should not open a new tab");
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "Channel" });
    const otherChannelId = pyEnv["discuss.channel"].create({ name: "Other Channel" });
    const messageId = pyEnv["mail.message"].create({
        body: "Message on other channel",
        res_id: otherChannelId,
        model: "discuss.channel",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-DiscussContent-threadName[title='Channel']");
    await insertText(".o-mail-Composer-input", `${url(`/mail/message/${messageId}`)}`);
    await press("Enter");
    await click(".o-mail-Message .o_message_redirect");
    await contains(".o-mail-DiscussContent-threadName[title='Other Channel']");
    await contains(".o-mail-Message:has(:text('Message on other channel'))");
});

test("should delete link preview along with message", async () => {
    const pyEnv = await startServer();
    const linkPreviewId = pyEnv["mail.link.preview"].create({
        og_title: "Test Link",
        og_description: "Should be removed with the message.",
        og_type: "article",
        source_url: "https://www.odoo.com",
    });
    const channelId = pyEnv["discuss.channel"].create({ name: "PreviewTest" });
    pyEnv["mail.message"].create({
        body: "<a href='https://www.odoo.com'>https://www.odoo.com</a>",
        message_link_preview_ids: [Command.create({ link_preview_id: linkPreviewId })],
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-LinkPreviewCard");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Delete')");
    await click(".modal button:text('Delete')");
    await contains(".o-mail-LinkPreviewCard", { count: 0 });
});

test("context menu should not open on right-click when editing a message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "Barbie" });
    pyEnv["mail.message"].create({
        body: "Batman",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    patchWithCleanup(Message.prototype, {
        onContextMenu() {
            expect.step("Message.onContextMenu");
            super.onContextMenu(...arguments);
        },
        onOpenRightClickMenu() {
            expect.step("Message.onOpenRightClickMenu");
            super.onOpenRightClickMenu(...arguments);
        },
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message");
    await rightClick(".o-mail-Message");
    await expect.waitForSteps(["Message.onContextMenu", "Message.onOpenRightClickMenu"]);
    await click(".o-dropdown-item:contains('Edit')");
    await contains(".o-mail-Message.o-editing .o-mail-Composer-input", { value: "Batman" });
    await rightClick(".o-mail-Message");
    await expect.waitForSteps(["Message.onContextMenu"]);
    await animationFrame();
    expect.verifySteps([]);
});

test.tags("html composer");
test("(edited) label is not included in editor when editing an already-edited message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    const composerService = getService("mail.composer");
    composerService.setHtmlComposer();
    await openDiscuss(channelId);
    // First edit to produce an "(edited)" label in the body
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await focus(".o-mail-Message  .o-mail-Composer-html.odoo-editor-editable");
    let editor = {
        document,
        editable: document.querySelector(
            ".o-mail-Message .o-mail-Composer-html.odoo-editor-editable"
        ),
    };
    await htmlInsertText(editor, " world");
    await click(".o-mail-Message button:text('save')");
    await contains(".o-mail-Message-content:text('Hello world (edited)')");
    // Open editor again — assert (edited) is NOT inside the editable
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await focus(".o-mail-Message .o-mail-Composer-html.odoo-editor-editable");
    editor = {
        document,
        editable: document.querySelector(
            ".o-mail-Message .o-mail-Composer-html.odoo-editor-editable"
        ),
    };
    expect(editor.editable.querySelectorAll(".o-mail-Message-edited").length).toBe(0);
    // CTRL+A selects all — then type replacement text
    await press(["ctrl", "a"]);
    await htmlInsertText(editor, "a");
    await click(".o-mail-Message button:text('save')");
    // New text should be the only content; "(edited)" must be at the very end
    await contains(".o-mail-Message-content:text('a (edited)')");
});

test("Do not call server on save if body only differs by HTML comments", async () => {
    const pyEnv = await startServer();
    // Body has MSO conditional comments, stripped by the editor on parse.
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: '<div>Hello world<img src="/web/image/1" alt="img"><!--<![endif]--></div>',
        model: "res.partner",
        res_id: serverState.partnerId,
        message_type: "comment",
    });
    onRpcBefore("/mail/message/update_content", (args) => {
        expect.step(`update_content:${args.update_data.body}`);
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message button:text('save')");
    // Real edit next, so the final step also proves the earlier save was a no-op.
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertText(".o-mail-Message .o-mail-Composer-input", " edited");
    await click(".o-mail-Message button:text('save')");
    await expect.waitForSteps([`update_content:Hello world edited`]);
});

test("show actions of 'tracking' in message header", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["mail.message"].create({
        body: "Stage changed",
        message_type: "tracking",
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await contains(".o-mail-Message-header .o-mail-Message-actions");
});

test("self-user sees self-guest messages as self-authored", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_type: "channel",
    });
    const guestId = pyEnv["mail.guest"].create({ name: "Batman" });
    pyEnv["mail.message"].create([
        {
            author_guest_id: guestId,
            body: "Guest",
            model: "discuss.channel",
            res_id: channelId,
            message_type: "comment",
        },
        {
            author_id: serverState.partnerId,
            body: "Partner",
            model: "discuss.channel",
            res_id: channelId,
            message_type: "comment",
        },
    ]);
    pyEnv.cookie.set("dgid", guestId);
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message.o-selfAuthored:eq(0) .o-mail-Message-body:text(Guest)");
    await contains(".o-mail-Message.o-selfAuthored:eq(1) .o-mail-Message-body:text(Partner)");
});
