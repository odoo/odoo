import { setSelection } from "@html_editor/../tests/_helpers/selection";
import { tripleClick } from "@html_editor/../tests/_helpers/user_actions";

import { mailChatterMessageActionsInvisibleWhenNotHovered } from "@mail/../tests/mail_shared_tests";
import {
    actionPanel,
    click,
    contains as mailContains,
    defineMailModels,
    dragenterFiles,
    dropFiles,
    focus,
    hover,
<<<<<<< 31f77844c205873fce4f253f016481af49d74e79
||||||| 9b4c03e6e596ba05a1268865dcb68968fa1d170a
    insertText,
=======
    inputFiles,
    insertText,
>>>>>>> 2b7354d661b5bb56ca73ec2a96b2127d14e02c1a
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
import {
    containsSelectionInComposer,
    containsTextInComposer,
    insertTextInComposer,
} from "@mail/../tests/mail_test_helpers_composer";
import { mail_store } from "@mail/../tests/mock_server/mail_mock_server";
import { MailMessage } from "@mail/../tests/mock_server/mock_models/mail_message";
import { Gif } from "@mail/core/common/gif";
import { Message } from "@mail/core/common/message";
import { LONG_PRESS_DELAY } from "@mail/utils/common/hooks";
<<<<<<< 31f77844c205873fce4f253f016481af49d74e79
import { describe, expect, queryAll, test } from "@odoo/hoot";
||||||| 9b4c03e6e596ba05a1268865dcb68968fa1d170a
import { describe, expect, test } from "@odoo/hoot";
=======
import { after, describe, expect, test } from "@odoo/hoot";
>>>>>>> 2b7354d661b5bb56ca73ec2a96b2127d14e02c1a
import {
    animationFrame,
    leave,
    pointerDown,
    press,
    queryFirst,
    rightClick,
    waitFor,
    waitForNone,
} from "@odoo/hoot-dom";
import { advanceTime, mockDate, mockTouch, mockUserAgent, tick } from "@odoo/hoot-mock";
import {
    contains,
    Command,
    MockServer,
    mockService,
    mountWithCleanup,
    serverState,
    withUser,
    getService,
} from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await mailContains(".o-mail-Message .o-mail-Composer-html", { textContent: "Hello world" });
    await click("button:text('cancel')");
    await waitForNone(".o-mail-Message .o-mail-Composer-html");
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
    getService("mail.composer").setHtmlComposer();
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(
        ".o-mail-Composer-html.odoo-editor-editable strong:contains('Hello world'):count(1)"
    );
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
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message[data-persistent] strong:contains(Hello world):count(1)");
    await waitForNone(".o-mail-Message[data-persistent] em:contains(Hello world)");
    await hover(".o-mail-Message");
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
    await waitForNone(".o-mail-Message[data-persistent] strong:contains(Hello world)");
    await waitFor(".o-mail-Message[data-persistent] em:contains(Hello world):count(1)");
    await waitFor(".o-mail-Message-content:text('Hello world (edited)'):count(1)");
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
    await hover(".o-mail-Message:has(:text('Goodbye!'))");
    await click(".o-mail-Message [title='Expand']", {
        parent: [".o-mail-Message:has(:text('Goodbye!'))"],
    });
    await contains(".o-dropdown-item:text('Edit'):count(1)").click();
    await mailContains(".o-mail-Composer-html", { textContent: "Goodbye!" });
    await hover(".o-mail-Message:has(:text('Hello!'))");
    await click(".o-mail-Message [title='Expand']", {
        parent: [".o-mail-Message:has(:text('Hello!'))"],
    });
    await contains(".o-dropdown-item:text('Edit'):count(1)").click();
    await waitFor(".o-mail-Message .o-mail-Composer-html:count(1)");
    await mailContains(".o-mail-Composer-html", { textContent: "Hello!" });
    await focus(".o-mail-Composer-html", { textContent: "" });
    await press("ArrowUp");
    await waitFor(".o-mail-Message .o-mail-Composer-html:count(1)");
    await mailContains(".o-mail-Composer-html", { textContent: "Goodbye!" });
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Edit')");
    await containsTextInComposer(".o-mail-Message.o-editing .o-mail-Composer", "Hello world");
    await click("button:text('Discard editing')");
    await waitForNone(".o-mail-Message.o-editing .o-mail-Composer");
    await waitFor(".o-mail-Message-content:text('Hello world'):count(1)");
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Edit')");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", "edited message", {
        replace: true,
    });
    await click(".o-mail-Message [data-icon='send']");
    await waitFor(".o-mail-Message-content:text('edited message (edited)'):count(1)");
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
    await waitFor(".o-mail-Message:count(1)");
    await pointerDown(".o-mail-Message");
    await advanceTime(LONG_PRESS_DELAY);
    await click("button:contains('Add a Reaction')");
    await click(".o-EmojiPicker-content .o-Emoji:contains('😀')");
    await waitFor(".o-mail-MessageReaction:contains('😀 1'):count(1)");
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
    await contains(".o-mail-ChatWindow-moreActions:count(1)").click();
    await click(".o-dropdown-item:text('Pinned Messages')");
    await waitFor(
        `${actionPanel("Pinned Messages")} .o-mail-MessageReaction:contains('👍 1'):count(1)`
    );
    await click(
        `${actionPanel("Pinned Messages")} .o-mail-MessageReactions button[title='Add a Reaction']`
    );
    await click(".o-EmojiPicker-content .o-Emoji:contains('👍')");
    await waitFor(
        `${actionPanel("Pinned Messages")} .o-mail-MessageReaction:contains('👍 2'):count(1)`
    );
});

test("Editing message keeps the mentioned roles", async () => {
    const pyEnv = await startServer();
    pyEnv["res.role"].create([{ name: "admin" }]);
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "@");
    await click(".o-mail-Composer-suggestion strong", { text: "admin" });
    await press("Enter");
    await mailContains(".o-mail-Message .o-discuss-mention", { text: "@admin" });
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await containsTextInComposer(".o-mail-Message .o-mail-Composer", "\uFEFF@admin\uFEFF");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", " edit");
    await click(".o-mail-Message button", { text: "save" });
    await mailContains(".o-mail-Message-content", { text: "@admin edit (edited)" });
    await mailContains(".o-mail-Message .o-discuss-mention", { text: "@admin" });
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(".o-mail-Message .o-mail-Composer.o-focused:count(1)");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", "edited message", {
        replace: true,
    });
    await click(".o-mail-Message button:text('save')");
    await waitFor(".o-mail-Message-content:text('edited message (edited)'):count(1)");
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(
        `.o-mail-Message:contains('Press ESC to cancel, ${
            isMacOS ? "CMD" : "CTRL"
        }-Enter to save'):count(1)`
    );
    await waitFor(".o-mail-Message .o-mail-Composer.o-focused:count(1)");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", "edited again", {
        replace: true,
    });
    await press("Enter");
    await animationFrame();
    await waitFor(".o-mail-Message .o-mail-Composer:count(1)"); // still editing message
    await containsTextInComposer(".o-mail-Message .o-mail-Composer", "edited again");
    await press([isMacOS ? "Command" : "Control", "Enter"]);
    await waitFor(".o-mail-Message-content:text('edited again (edited)'):count(1)");
    // save without change should keep (edited)
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(".o-mail-Message .o-mail-Composer.o-focused:count(1)");
    await containsTextInComposer(".o-mail-Message .o-mail-Composer", "edited again");
    await waitFor(
        `.o-mail-Message:contains('Press ESC to cancel, ${
            isMacOS ? "CMD" : "CTRL"
        }-Enter to save'):count(1)`
    );
    await press([isMacOS ? "Command" : "Control", "Enter"]);
    await waitFor(".o-mail-Message-content:text('edited again (edited)'):count(1)");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(".o-mail-Composer:count(1)");
    await click(".o-mail-Composer button[title='More Actions']");
    await click(".dropdown-item:contains('Edit in Full Composer')");

    const paragraph = await waitFor(".modal .odoo-editor-editable .o-paragraph");
    setSelection({
        anchorNode: paragraph.firstChild,
        anchorOffset: paragraph.textContent.length,
    });
    await waitFor(".modal .o_form_view:count(1)");
    const editor = { document, editable: document.querySelector(".modal .odoo-editor-editable") };
    await htmlInsertText(editor, " updated");
    await click(".modal button:contains('Save')");
    await waitFor(".o-mail-Message-content:text('original message updated'):count(1)");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(".o-mail-Composer:count(1)");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", "new text", { replace: true });
    await click(".o-mail-Composer button[title='More Actions']");
    await click(".dropdown-item:contains('Edit in Full Composer')");
    await waitFor(".modal .odoo-editor-editable .o-paragraph:text('new text'):count(1)");
    await waitFor(".modal .odoo-editor-editable:not(:text('original message')):count(1)");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(".o-mail-Message .o-mail-Composer-html[contenteditable='false']:count(1)");
    await waitFor(".o_popover:has(:text('Continue with Full Composer?')):count(1)");
    await click(".o_popover button:contains('No')");
    await waitForNone(".o_popover");
    await waitFor(".o-mail-Message .o-mail-Composer-html[contenteditable='true']:count(1)");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(".o-mail-Message .o-mail-Composer.o-focused:count(1)");
    await click(".o-mail-Message .o-mail-Composer button[title='More Actions']");
    await waitFor(".dropdown-menu .dropdown-item:count(2)");
    await waitFor(".dropdown-menu .dropdown-item:has(:text('Attach Files')):count(1)");
    await waitFor(".dropdown-menu .dropdown-item:has(:text('Edit in Full Composer')):count(1)");
});

test("Basic list of edit message actions in channel", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "original message",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await mailContains(".o-mail-Message .o-mail-Composer.o-focused");
    await click(".o-mail-Message .o-mail-Composer button[title='More Actions']");
    await mailContains(".dropdown-menu .dropdown-item", { count: 2 });
    await mailContains(".dropdown-menu .dropdown-item:has(:text('Attach Files'))");
    await mailContains(".dropdown-menu .dropdown-item:has(:text('Voice Message'))");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await containsSelectionInComposer(".o-mail-Message .o-mail-Composer", {
        start: "sattva".length,
        end: "sattva".length,
    });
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message button:text('cancel')");
    await waitForNone(".o-mail-Message.o-editing .o-mail-Composer");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    triggerHotkey("Escape", false);
    await waitForNone(".o-mail-Message.o-editing .o-mail-Composer");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message button:text('save')");
    await waitForNone(".o-mail-Message.o-editing .o-mail-Composer");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    triggerHotkey("Enter", false);
    await waitForNone(".o-mail-Message.o-editing .o-mail-Composer");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Composer button[title='Add Emojis']");
    await click(".o-EmojiPicker-content :nth-child(1 of .o-Emoji)");
    await waitFor(".o-mail-Message.o-editing .o-mail-Composer:count(1)");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", "Goodbye World", {
        replace: true,
    });
    await click(".o-mail-Message button:text('save')");
    await waitFor(".o-mail-Message-body:text('Goodbye World (edited)'):count(1)");
    await waitFor("span[title='Last edited Jan 1, 2025, 1:00 PM']:contains('(edited)'):count(1)");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message button:text('save')");
    await expect.waitForSteps([]);
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", " - updated");
    await click(".o-mail-Message button:text('save')");
    await expect.waitForSteps(["update_content"]);
    await hover(".o-mail-Message");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", "http://odoo.com", {
        replace: true,
    });
    await click(".o-mail-Message button:text('save')");
    await waitFor(".o-mail-Message-body:has(:text('http://odoo.com')):count(1)");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(".o-mail-Message .o-mail-Composer-html:count(1)");
    const editable = document.querySelector(".o-mail-Message .o-mail-Composer-html");
    expect(editable.scrollHeight).toBeGreaterThan(editable.clientHeight);
    await mailContains(".o-mail-Message .o-mail-Composer-html", { scroll: 0 });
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
    await mailContains(".o-mail-Message:has(:text('Hello @Mitchell Admin and @everyone'))", {
        contains: [
            ["a.o_mail_redirect:text('@Mitchell Admin')"],
            ["a.o-discuss-mention:text('@everyone')"],
        ],
    });
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await containsTextInComposer(
        ".o-mail-Message .o-mail-Composer",
        "Hello \uFEFF@Mitchell Admin\uFEFF and \uFEFF@everyone\uFEFF"
    );
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", " abc");
    await click(".o-mail-Message button:text('save')");
    await mailContains(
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
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: '<div>Hello <a class="o_mail_redirect" target="_blank">@Mitchell Admin</a> and <a href="#" class="o-discuss-mention">@everyone</a></div>',
        model: "discuss.channel",
        partner_ids: [serverState.partnerId],
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await mailContains(".o-mail-Message:has(:text('Hello @Mitchell Admin and @everyone'))", {
        contains: [
            ["a.o_mail_redirect:text('@Mitchell Admin')"],
            ["a.o-discuss-mention:text('@everyone')"],
        ],
    });
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await containsTextInComposer(
        ".o-mail-Message .o-mail-Composer",
        "Hello \uFEFF@Mitchell Admin\uFEFF and \uFEFF@everyone\uFEFF"
    );
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", " abc");
    await click(".o-mail-Message button:text('save')");
    await mailContains(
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
    await waitFor(".o-mail-Composer-html:focus:count(1)");
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", " @");
    await click(".o-mail-Composer-suggestion strong:text('TestPartner')");
    await containsTextInComposer(
        ".o-mail-Message .o-mail-Composer",
        "Hello\u00a0\uFEFF@TestPartner\uFEFF\u00a0"
    );
    await click(".o-mail-Message button:text('save')");
    await mailContains(".o-mail-Message:has(:text('Hello @TestPartner (edited)'))", {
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

    const mention = (id, name) =>
        `<a href="/odoo/res.partner/${id}" class="o_mail_redirect" data-oe-id="${id}" data-oe-model="res.partner">@${name}</a>`;
    pyEnv["mail.message"].create([
        {
            author_id: serverState.partnerId,
            body: `<p>${mention(1234, "Other Partner")} says hi to ${mention(
                123,
                "Test Partner"
            )}</p>`,
            model: "res.partner",
            message_type: "comment",
            partner_ids: [123, 1234],
            res_id: serverState.partnerId,
        },
        {
            author_id: serverState.partnerId,
            body: `<p>${mention(125, "Test Partner Junior")} says hi to ${mention(
                123,
                "Test Partner"
            )}</p>`,
            model: "res.partner",
            message_type: "comment",
            partner_ids: [123, 125],
            res_id: serverState.partnerId,
        },
    ]);
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await hover(".o-mail-Message:eq(0)");
    await click(".o-mail-Message:eq(0) [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertTextInComposer(".o-mail-Message:eq(0) .o-mail-Composer", " with edit");
    await click(".o-mail-Message button", { text: "save" });
    await waitFor(".o-mail-Message:eq(0) .o-mail-Message-body:contains('with edit'):count(1)");
    await mailContains('.o-mail-Message:eq(0) a.o_mail_redirect[data-oe-id="125"]', {
        text: "@Test Partner Junior",
    });
    await mailContains('.o-mail-Message:eq(0) a.o_mail_redirect[data-oe-id="123"]', {
        text: "@Test Partner",
    });
    await hover(".o-mail-Message:eq(1)");
    await click(".o-mail-Message:eq(1) [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertTextInComposer(".o-mail-Message:eq(1) .o-mail-Composer", " with edit");
    await click(".o-mail-Message button", { text: "save" });
    await waitFor(".o-mail-Message:eq(1) .o-mail-Message-body:contains('with edit'):count(1)");
    await mailContains('.o-mail-Message:eq(1) a.o_mail_redirect[data-oe-id="1234"]', {
        text: "@Other Partner",
    });
    await mailContains('.o-mail-Message:eq(1) a.o_mail_redirect[data-oe-id="123"]', {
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
    await waitFor(".o-mail-Message:count(2)");
    await rightClick(".o-mail-Message", {
        parent: [".o-mail-Message:has(:text('Hello world'))"],
    });
    await click(".o-dropdown-item:contains('Reply')");
    await waitFor(".o-mail-Message.o-selected:has(:text('Hello world')):count(1)");
    expect(
        getComputedStyle(queryFirst(".o-mail-Message:has(:text('Goodbye world'))")).opacity
    ).toBe("0.5");
    expect(getComputedStyle(queryFirst(".o-mail-Message:has(:text('Hello world'))")).opacity).toBe(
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
    await waitFor(".o-mail-Message:count(1)");
    await rightClick(".o-mail-Message");
    await contains(".o-dropdown-item:contains('Reply'):count(1)").click();
    await insertTextInComposer(".o-mail-Composer", "FooBarFoo");
    await press("Enter");
    await waitFor(".o-mail-MessageInReply-message:text('Hello world'):count(1)");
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
    await hover(":nth-child(1 of .o-mail-Message)");
    await click(":nth-child(1 of .o-mail-Message) [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", "Goodbye World", {
        replace: true,
    });
    triggerHotkey("Enter");
    await waitFor(".o-mail-MessageInReply-message:text('Goodbye World (edited)'):count(1)");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Reply')");
    await insertTextInComposer(".o-mail-Composer", "FooBarFoo");
    triggerHotkey("Enter", false);
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Delete')");
    await click(".modal button:text('Delete')");
    await waitFor(".o-mail-MessageInReply:text('Original message was deleted'):count(1)");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message button:text('save')");
    await waitFor(".o-mail-Message:has(:text('Hello world')):count(1)");
    await hover(".o-mail-Message");
    await click("[title='Add a Reaction']");
    await click(".o-mail-QuickReactionMenu [title='Toggle Emoji Picker']");
    await waitFor(".o-EmojiPicker:count(1)");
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
    await hover(".o-mail-Message");
    await click("[title='Add a Reaction']");
    await click(".o-mail-QuickReactionMenu [title='Toggle Emoji Picker']");
    await click(".o-Emoji:text('😅')");
    await waitFor(".o-mail-MessageReaction:text('😅 1'):count(1)");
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
    await hover(".o-mail-Message");
    await click("[title='Add a Reaction']");
    await click(".o-Emoji", { text: "😅" });
    await mailContains(".o-mail-MessageReaction", { text: "😅1" });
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
    await hover(".o-mail-Message");
    await click("[title='Add a Reaction']");
    await click(".o-mail-QuickReactionMenu button:text('😅')");
    await click(".o-mail-MessageReaction");
    await waitForNone(".o-mail-MessageReaction");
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
    await contains(".o-mail-MessageReaction:text('😅 2'):count(1)").click();
    await contains(".o-mail-MessageReaction:text('😅 1'):count(1)").click();
    await waitFor(".o-mail-MessageReaction:text('😅 2'):count(1)");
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
    await waitFor(".o-mail-Message:has(:text('Hello world')):count(1)");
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
            await hover(".o-mail-Message");
            await click(".o-mail-Message-actions [title='Add a Reaction']");
            await click(".o-mail-QuickReactionMenu button:text('😅')");
            await waitFor(`.o-mail-MessageReaction:text(😅 ${idx + 1})`, {
                exact: true,
                timeout: 3000,
            });
            await hover(".o-mail-MessageReaction");
            await waitFor(
                `.o-mail-MessageReactionList-preview:text('${expectedSummaries[idx]}'):count(1)`
            );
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
    await waitFor(".o-mail-MessageReaction:count(1)");
    const contentRect = queryFirst(".o-mail-DiscussContent").getBoundingClientRect();
    const reactionRect = queryFirst(".o-mail-MessageReaction").getBoundingClientRect();
    expect(reactionRect.right).not.toBeGreaterThan(contentRect.right);
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('View Reactions')");
    await waitFor(".o-mail-MessageReactionMenu-persona:count(1)");
    const persona = queryFirst(".o-mail-MessageReactionMenu-persona");
    expect(persona.scrollWidth).not.toBeGreaterThan(persona.clientWidth);
    await waitFor(`.o-mail-MessageReactionMenu button[title='${content}']:count(1)`);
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
    await waitFor(".o-mail-MessageReactionList-preview:count(1)");
    await hover(".o-mail-MessageReactionList-preview");
    await hover(".o-mail-Composer-html");
    await waitForNone(".o-mail-MessageReactionList-preview");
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
    await waitFor(".o-mail-MessageReactionList-preview:count(1)");
    await hover(".o-mail-MessageReactionList-preview");
    await click(".o-mail-MessageReactionList-preview");
    await waitFor(".o-mail-MessageReactionMenu:count(1)");
    await press("Escape");
    await waitForNone(".o-mail-MessageReactionMenu");
    await waitForNone(".o-mail-MessageReactionList-preview");
    await hover(".o-mail-MessageReaction");
    await waitFor(".o-mail-MessageReactionList-preview:count(1)");
    await hover(".o-mail-Message-body");
    await hover(".o-mail-MessageReactionList-preview");
    await click(".o-mail-MessageReactionList-preview");
    await waitFor(".o-mail-MessageReactionMenu:count(1)");
    await press("Escape");
    await waitForNone(".o-mail-MessageReactionMenu");
    await waitForNone(".o-mail-MessageReactionList-preview");
    await hover(".o-mail-MessageReaction");
    await waitFor(".o-mail-MessageReactionList-preview:count(1)");
    await hover(".o-mail-Message-body");
    await hover(".o-mail-MessageReaction");
    await hover(".o-mail-MessageReactionList-preview");
    await click(".o-mail-MessageReactionList-preview");
    await waitFor(".o-mail-MessageReactionMenu:count(1)");
    await press("Escape");
    await waitForNone(".o-mail-MessageReactionMenu");
    await waitForNone(".o-mail-MessageReactionList-preview");
    await hover(".o-mail-MessageReaction");
    await waitFor(".o-mail-MessageReactionList-preview:count(1)");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message-actions [title='Add a Reaction']");
    await click(".o-mail-QuickReactionMenu button:text('😅')");
    await waitFor(".o-mail-MessageReaction:text('😅 1'):count(1)");
    await hover(".o-mail-Message");
    await click(".o-mail-Message-actions [title='Add a Reaction']");
    await click(".o-mail-QuickReactionMenu button:text('😅')");
    await waitForNone(".o-mail-MessageReaction");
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
    await waitFor(".o-mail-Message:count(1)");
    await waitFor(".o-mail-Message .o-mail-Message-content:text('body'):count(1)");
    const partner = pyEnv["res.partner"].search_read([["id", "=", partnerId]])[0];
    await waitFor(
        `.o-mail-Message .o-mail-Message-sidebar .o-mail-Message-avatarContainer img.cursor-pointer[data-src='${getOrigin()}/web/image/res.partner/${partnerId}/avatar_128?unique=${
            deserializeDateTime(partner.write_date).ts
        }']:count(1)`
    );
    await waitFor(
        ".o-mail-Message .o-mail-Message-header .o-mail-Message-author.cursor-pointer:text('Demo'):count(1)"
    );
    await waitFor(
        `.o-mail-Message .o-mail-Message-header .o-mail-Message-date[title='${deserializeDateTime(
            "2019-04-20 10:00:00"
        ).toLocaleString({ ...DateTime.DATETIME_MED }, { locale: user.lang })}']:count(1)`
    );
});

test("should not be able to reply to temporary/transient messages", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    await start();
    await openDiscuss(channelId);
    // these user interactions is to forge a transient message response from channel command "/who"
    await insertTextInComposer(".o-mail-Composer", "/who");
    await contains(".o-mail-Composer button[title='Send']:enabled:count(1)").click();
    await waitForNone(".o-mail-Message [title='Reply']");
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
    await contains(".o-mail-Message.o-squashed:count(1)").click();
    await waitFor(".o-mail-Message.o-squashed .o-mail-Message-sidebar:text('11:00'):count(1)"); // FIXME: should be 10:00
    await insertTextInComposer(".o-mail-Composer", "/who");
    await contains(".o-mail-Composer button[title='Send']:enabled:count(1)").click();
    await waitFor(".o-mail-Message:has(:text('You are alone in this channel.')):count(1)");
    await insertTextInComposer(".o-mail-Composer", "/who");
    await contains(".o-mail-Composer button[title='Send']:enabled:count(1)").click();
    await contains(":nth-child(2 of .o-mail-Message.o-squashed)").click();
    await tick();
    await waitFor(
        ".o-mail-Message.o-squashed:eq(1) .o-mail-Message-sidebar:text('11:00'):count(1)"
    ); // FIXME: should be 10:00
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
    await waitFor(".o-mail-Message:count(3)");
    await mailContains(".o-mail-Message", {
        contains: [
            [".o-mail-Message-content:text('body1')"],
            [".o-mail-Message-header"],
            [".o-mail-Message-sidebar", { contains: [".o-mail-Message-date", { count: 0 }] }],
        ],
    });
    await mailContains(".o-mail-Message", {
        contains: [
            [".o-mail-Message-content:text('body2')"],
            [".o-mail-Message-header", { count: 0 }],
            [".o-mail-Message-sidebar", { contains: [".o-mail-Message-date", { count: 0 }] }],
        ],
    });
    await contains(".o-mail-Message:has(:text('body2')):count(1)").click();
    await mailContains(".o-mail-Message", {
        contains: [
            [".o-mail-Message-content:text('body2')"],
            [".o-mail-Message-sidebar .o-mail-Message-date:text('10:02 AM')"],
        ],
    });
    // body3 has a different message_type than body2, so it is not squashed.
    await waitFor(".o-mail-Message:has(:text('body3')) .o-mail-Message-header:count(1)");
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
    await waitFor(".o-mail-Thread-empty:count(1)");
    await insertTextInComposer(".o-mail-Composer", "second");
    await contains("button[title='Send']:enabled:count(1)").click();
    await waitForNone(".o-mail-Thread-empty"); // wait for the pending message
    loadResolve();
    await waitStoreFetch("/discuss/channel/messages");
    await waitFor(".o-mail-Message.o-squashed:has(:text('second')):count(1)");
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
    await waitFor(".o-mail-NotificationItem.o-active:has(:text('General')):count(1)");
    await waitFor(".o-mail-DiscussContent .o-mail-Message-avatarContainer img:count(1)");
    await contains(".o-mail-DiscussContent .o-mail-Message-avatarContainer img:count(1)").click();
    await waitFor(".o_avatar_card:count(1)");
    await waitFor(".o-mail-avatar-card-name:text('Demo'):count(1)");
    await waitFor(".o_card_user_infos > a:text('demo@example.com'):count(1)");
    await waitFor(".o_card_user_infos > a:text('+5646548'):count(1)");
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
    await waitFor(".o-mail-Message:count(1)");
    await rightClick(".o-mail-Message");
    await waitFor(".o-dropdown-item:text('Bookmark'):count(1)");
    await waitFor(".o-dropdown-item:text('Bookmark') i[data-icon='bookmark']:count(1)");
    await waitForNone("button:has(:text('Bookmarks'))");
    await contains(".o-dropdown-item:text('Bookmark'):count(1)").click();
    await mailContains("button:has(:text('Bookmarks'))", { contains: [".badge:text('1')"] });
    await waitStoreFetch([["add_bookmark", { message_id: messageId }]]);
    await waitFor(".o-mail-Message [title='Bookmarked']:count(1)");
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
    await mailContains("button:has(:text('Bookmarks'))", { contains: [".badge:text('1')"] });
    await waitFor(".o-mail-Message [title='Bookmarked']:count(1)");
    await rightClick(".o-mail-Message");
    await waitFor(".o-mail-Message[data-right-clicking]:count(1)");
    await waitFor(
        ".o-dropdown-item:text('Remove from Bookmarks') i[data-icon='bookmark']:count(1)"
    );
    await contains(".o-dropdown-item:text('Remove from Bookmarks'):count(1)").click();
    await waitForNone("button:has(:text('Bookmarks'))");
    await waitStoreFetch([["remove_bookmark", { message_id: messageId }]]);
    await waitFor(".o-mail-Message:not(:has([title='Bookmarked'])):count(1)");
    await waitFor(".o-mail-Message:not([data-right-clicking]):count(1)");
    await rightClick(".o-mail-Message");
    await waitFor(".o-mail-Message[data-right-clicking]:count(1)");
    await waitFor(".o-dropdown-item:text('Bookmark') i[data-icon='bookmark']:count(1)");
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
    await click(".o-mail-MessageInCard [title='Message Actions']");
    await click(".o-dropdown-item:text('Bookmark')");
    await click(".o-mail-MessagingMenu-tab:has(:text('Bookmarks'))");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('You: Test')):count(1)");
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
    await contains(".o-mail-NotificationItem:count(1)").click();
    await waitFor(".o-mail-Message-author:text('Not the current user'):count(1)");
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
    await contains(".o-mail-NotificationItem:count(1)").click();
    await waitForNone(".o-mail-Message-author");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(".o-mail-Message .o-mail-Composer:count(1)");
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
    await waitFor(".o-mail-Message:count(1)");
    await waitFor(".o-mail-Message-notification:count(1)");
    await waitFor(".o-mail-Message-notification i:count(1)");
    expect(".o-mail-Message-notification i:first").toHaveAttribute("data-icon", "mail");
    await contains(".o-mail-Message-notification:count(1)").click();
    await waitFor(".o-mail-MessageNotificationPopover:count(1)");
    await waitFor(".o-mail-MessageNotificationPopover i:count(2)");
    expect(".o-mail-MessageNotificationPopover i:first[data-icon='check']").toHaveAttribute(
        "data-icon",
        "check"
    );
    expect(".o-mail-MessageNotificationPopover i:last[data-icon='check']").toHaveAttribute(
        "data-icon",
        "check"
    );
    await waitFor(".o-mail-MessageNotificationPopover:text('ToSomeone CcSomeoneInCc'):count(1)");
});

test("notification popover shows the normalized email of a partner whose email holds a name", async () => {
    const pyEnv = await startServer();
    const [threadId, partnerId] = pyEnv["res.partner"].create([
        {},
        { email: '"Pierre" <pierre@odoo.test>', name: "Pierre" },
    ]);
    const messageId = pyEnv["mail.message"].create({
        body: "not empty",
        message_type: "email",
        model: "res.partner",
        partner_ids: [partnerId],
        res_id: threadId,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "email",
        res_partner_id: partnerId,
    });
    await start();
    await openFormView("res.partner", threadId);
    await contains(".o-mail-Message-notification:count(1)").click();
    await waitFor(".o-mail-MessageNotificationPopover:text('ToPierre(pierre@odoo.test)'):count(1)");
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
    patch(MailMessage.prototype, {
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
    await waitFor(".o-mail-Message:count(2)");
    await click(".o-mail-Message-notification:first");
    await waitFor(".o-mail-MessageNotificationPopover:count(1)");
    await waitFor(".o-mail-MessageNotificationPopover i:count(2)");
    expect(".o-mail-MessageNotificationPopover div:first i[data-icon='check']").toHaveAttribute(
        "data-icon",
        "check"
    );
    expect(".o-mail-MessageNotificationPopover div:last i[data-icon='send']").toHaveAttribute(
        "data-icon",
        "send"
    );
    await waitFor(
        ".o-mail-MessageNotificationPopover:text('ToSomeone CcincomingCc(incomingCc@ex.com)'):count(1)"
    );
    await click(".o-mail-Message-notification:last");
    await waitFor(".o-mail-MessageNotificationPopover:count(1)");
    await waitFor(".o-mail-MessageNotificationPopover i:count(2)");
    expect(".o-mail-MessageNotificationPopover div:first i[data-icon='check']").toHaveAttribute(
        "data-icon",
        "check"
    );
    expect(".o-mail-MessageNotificationPopover div:last i[data-icon='send']").toHaveAttribute(
        "data-icon",
        "send"
    );
    await waitFor(
        ".o-mail-MessageNotificationPopover:text('ToSomeone ToincomingTo(incomingTo@ex.com)'):count(1)"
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
    await waitFor(".o-mail-Message:count(1)");
    await waitFor(".o-mail-Message-notification:count(1)");
    await waitFor(".o-mail-Message-notification i:count(1)");
    expect(".o-mail-Message-notification i:first").toHaveAttribute("data-icon", "cancel");
    await contains(".o-mail-Message-notification:count(1)")
        .click()
        .then(() => {});
    await waitFor(".o-mail-MessageNotificationPopover:count(1)");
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
    await contains(".o-mail-Message-notification:count(1)").click();
    await waitFor(".o-mail-MessageNotificationPopover:text('(Exception)'):count(1)");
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
    await waitFor(".o-mail-Message:count(2)"); // shows "This message has been removed" too
    triggerHotkey("ArrowUp");
    await waitFor(".o-mail-Message.o-editing:count(1)");
    await containsTextInComposer(".o-mail-Message .o-mail-Composer", "not empty");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", "", { replace: true });
    triggerHotkey("Enter");
    await waitFor(".o-mail-Message:has(:text('not empty')):count(1)");
    await waitFor(
        ".modal-body p:text('Are you sure you want to permanently delete this message?'):count(1)"
    );
    await click("button:text('Delete')");
    await waitFor(".o-mail-Message:has(:text('This message has been removed')):count(1)");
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
    await waitFor(".o-mail-MessageReaction:count(1)");
    await waitFor(".o-mail-MessageReaction:text(😅 1):count(1)");
    const messageActionsSelector = ".o-mail-Message-actions";
    await hover(".o-mail-Message");
    await waitFor(`${messageActionsSelector} [title='Add a Reaction']:count(1)`);
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Delete')");
    await waitFor(
        ".modal-body p:text('Are you sure you want to permanently delete this message?'):count(1)"
    );
    await waitFor(".modal .pe-none .o-mail-Message:count(1)"); // pe-none around message prevents any button click
    await waitFor(".modal .o-mail-MessageReaction:count(1)");
    await waitFor(".modal .o-mail-MessageReaction:text(😅 1):count(1)");
    await waitForNone(".modal .o-mail-Message [title='Add a Reaction']");
    await waitForNone(`.modal ${messageActionsSelector}`);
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", "", { replace: true });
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", "", { replace: true });
    await click(
        ".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:has(:text('test.txt')) .o-mail-Attachment-unlink"
    );
    triggerHotkey("Enter");
    await waitFor(
        ".modal-body p:text('Are you sure you want to permanently delete this message?'):count(1)"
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(
        ".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:has(:text('rick.txt')):count(1)"
    );
    await waitFor(
        ".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:has(:text('morty.txt')):count(1)"
    );
    await click(
        ".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:has(:text('rick.txt')) .o-mail-Attachment-unlink"
    );
    await waitForNone(
        ".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:has(:text('rick.txt'))"
    );
    await waitFor(
        ".o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:has(:text('morty.txt')):count(1)"
    );
    await click(".o-mail-Message button:text('save')");
    await expect.waitForSteps(["update_content"]);
    await waitForNone(".o-mail-Message .o-mail-Composer");
    await waitFor(".o-mail-Message .o-mail-AttachmentContainer:count(1)");
    await waitFor(".o-mail-Message .o-mail-AttachmentContainer:has(:text('morty.txt')):count(1)");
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
    await waitFor(".o-mail-Message-bubble.o-orange:count(1)");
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
    await waitFor(".o-mail-Message-bubble:not(.o-orange):count(1)");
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
    await waitFor(".o-mail-AttachmentImage:count(1)");
    await click("button[title='Remove']");
    await waitFor(
        ".modal-dialog .modal-body p:text('Ready to say goodbye to \"BLAH\"? It will be gone forever!'):count(1)"
    );
    await click(".modal-footer .btn-danger");
    await waitForNone(".o-mail-AttachmentImage");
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
    await waitFor(".o-mail-AttachmentImage:count(1)");
    await waitForNone(".o-mail-AttachmentImage div[title='Remove']");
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
    await waitFor(`${env1.selector} .o-mail-Message:count(1)`);
    await rightClick(`${env1.selector} .o-mail-Message`);
    await click(`.o-dropdown-item:contains('Bookmark')`);
    await mailContains(`${env2.selector} button:has(:text('Bookmarks'))`, {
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
    await waitFor(".o-mail-AttachmentImage:count(1)");
    await waitFor("button[title='Download']:count(1)");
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
    await hover(":nth-child(1 of .o-mail-Message)");
    await click(":nth-child(1 of .o-mail-Message) [title='Expand']");
    await waitFor(".o-dropdown-item:contains('Download Files'):count(1)");
    await hover(":nth-child(2 of .o-mail-Message)");
    await click(":nth-child(2 of .o-mail-Message) [title='Expand']");
    await waitForNone(".o-dropdown-item:contains('Download Files')");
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
    await waitFor(
        ":nth-child(1 of .o-mail-Message) :nth-child(1 of .o-mail-AttachmentContainer) [title='Remove']"
    );
    await waitFor(
        ":nth-child(1 of .o-mail-Message) :nth-child(2 of .o-mail-AttachmentContainer) [title='Remove']"
    );
    await waitForNone(
        ":nth-child(2 of .o-mail-Message) .o-mail-AttachmentContainer [title='Remove']"
    );
    await waitFor(":nth-child(3 of .o-mail-Message) .o-mail-AttachmentContainer [title='Remove']");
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
    await waitFor(".o-mail-Message-avatar:count(1)");
    expect(".o-mail-Message-avatarContainer:first").toHaveClass("cursor-pointer");
    await contains(".o-mail-Message-avatar:count(1)").click();
    await waitFor(".o_avatar_card:count(1)");
    await waitFor(".o-mail-avatar-card-name:text('Partner_2'):count(1)");
    await waitFor(".o_card_user_infos > a:text('partner2@mail.com'):count(1)");
    await waitFor(".o_card_user_infos > a:text('+15968415'):count(1)");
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
    await contains(".o-mail-Message-author:text('Demo'):count(1)").click();
    await waitFor(".o_avatar_card:count(1)");
    await waitFor(".o-mail-avatar-card-name:text('Demo'):count(1)");
    await waitFor(".o_card_user_infos > a:text('demo@example.com'):count(1)");
    await waitFor(".o_card_user_infos > a:text('+5646548'):count(1)");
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
    await waitFor(".o-mail-Message-body:text('Hello Bonjour'):count(1)");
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
    await waitFor(".o-mail-Message-body:text('Hello'):count(1)");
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
    await contains(".o-mail-Message-body a:count(1)").click();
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
    await insertTextInComposer(".o-mail-Composer", "@Te");
    await click(".o-mail-Composer-suggestion strong:text('Test Partner')");
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@Test Partner\uFEFF\u00a0");
    await click(".o-mail-Composer-send:enabled");
    await click(".o-mail-Message .o_mail_redirect");
    await waitFor(".o_avatar_card:contains('Test Partner'):count(1)");
    // Ensure clicking the button closes the popover
    await click(".o_avatar_card_buttons button:text('View Profile')");
    await waitFor(".o_last_breadcrumb_item:text('Test Partner'):count(1)");
    await waitForNone(".o_avatar_card");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Delete')");
    await click(".modal button:text('Delete')");
    await waitFor(".o-mail-Message:has(:text('This message has been removed')):count(1)");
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
    await waitFor(".o-mail-Message:count(1)");
    await click(".o-mail-AttachmentContainer button[title='Remove']");
    await click(".modal button:text('Delete')");
    await waitFor(".o-mail-Message:count(1)");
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
    await waitFor(".o-mail-Message-content:text('Task created'):count(1)");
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
    await waitFor(".o-mail-Message:count(9)");
    await waitFor(".o-mail-Message:has(:text('This message has been removed')):count(9)");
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
    await waitFor(".o-mail-Message:count(1)");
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
    await waitFor(".o-mail-Message:count(1)");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Mark as Unread')");
    await waitFor(".o-mail-Thread-newMessage:count(1)");
    await waitFor(".o-mail-MessagingMenuItem .o-discuss-badge:text('1'):count(1)");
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
    await waitFor(
        ".o-mail-Message-avatar[data-src*='mail/static/src/img/email_icon.png']:count(1)"
    );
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
    await waitFor(".o-mail-Message-author:text('md@oilcompany.fr'):count(1)");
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
    await waitFor(
        ".o-mail-Message-avatar[data-src*='/mail/static/src/img/smiley/avatar.jpg']:count(1)"
    );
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
    await waitFor(".o-mail-Message-author:text('md@oilcompany.fr'):count(1)");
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
    await hover(".o-mail-Message");
    await waitFor(".o-mail-Message-actions button:count(2)");
    await waitFor(".o-mail-Message-actions button[title='Add a Reaction']:count(1)");
    await waitFor(".o-mail-Message-actions button[title='Expand']:count(1)");
    await click(".o-mail-Message [title='Expand']");
    await waitFor(".o-dropdown-item:count(8)");
    await waitFor(".o-dropdown-item:has(:text('Forward')):count(1)");
    await waitFor(".o-dropdown-item:has(:text('Reply All')):count(1)");
    await waitFor(".o-dropdown-item:has(:text('Pin')):count(1)");
    await waitFor(".o-dropdown-item:has(:text('Bookmark')):count(1)");
    await waitFor(".o-dropdown-item:has(:text('Copy Text')):count(1)");
    await waitFor(".o-dropdown-item:has(:text('Copy Message Link')):count(1)");
    await waitFor(".o-dropdown-item:has(:text('Translate')):count(1)");
    await waitFor(".o-dropdown-item:has(:text('Send Again')):count(1)");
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
    await waitFor(".o-mail-AttachmentContainer:eq(0):has(:text('A.txt')):count(1)");
    await waitFor(".o-mail-AttachmentContainer:eq(1):has(:text('B.txt')):count(1)");
    await waitFor(".o-mail-AttachmentContainer:eq(2):has(:text('C.txt')):count(1)");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(".o-mail-Message.o-editing .o-mail-Composer:count(1)");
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
    await hover(".o-mail-Message");
    await click("[title='Add a Reaction']");
    await click(".o-mail-QuickReactionMenu button:text('😅')");
    await hover(".o-mail-Message");
    await waitFor(".o-mail-MessageReaction:text('😅 1'):count(1)");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('View Reactions')");
    await waitFor(".o-mail-MessageReactionMenu:has(:text('😅 1')):count(1)");
    await click(".o-mail-MessageReactionMenu-persona button[title=Remove]");
    await waitForNone(".o-mail-MessageReactionMenu");
});

test("View reactions dialog has a title and closes on click outside", async () => {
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('View Reactions')");
    await waitFor(".o-mail-MessageReactionMenu .modal-title:text('Message Reactions')");
    await click(".o-mail-MessageReactionMenu .modal-title");
    await animationFrame();
    expect(".o-mail-MessageReactionMenu:has(:text('😅 1'))").toHaveCount(1);
    await click(".modal");
    await waitForNone(".o-mail-MessageReactionMenu");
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
    await waitFor(".o-mail-Message:count(1)");
    await rightClick(".o-mail-Message");
    await contains(".o-dropdown-item:contains('View Reactions'):count(1)").click();
    await waitFor(".o-mail-MessageReactionMenu:has(:text('😅 1')):count(1)");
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
    await waitFor(".o-mail-MessageReaction:eq(0):text('🔰 1'):count(1)");
    await waitFor(".o-mail-MessageReaction:eq(1):text('🔢 1'):count(1)");
});

test("discuss - bigger font size when there is only emoji", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "🥳");
    await press("Enter");
    await waitFor(".o-mail-Message-body:text('🥳'):count(1)");
    await insertTextInComposer(".o-mail-Composer", "not only emoji!! 😅");
    await press("Enter");
    await waitFor(".o-mail-Message-body:text('not only emoji!! 😅'):count(1)");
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
    await insertTextInComposer(".o-mail-Composer", "🥳");
    await click(".o-mail-Composer-send:enabled");
    await waitFor(".o-mail-Message-body:text('🥳'):count(1)");
    await click(".o-mail-Chatter-sendMessage");
    await insertTextInComposer(".o-mail-Composer", "not only emoji!! 😅");
    await click(".o-mail-Composer-send:enabled");
    await waitFor(".o-mail-Message-body:text('not only emoji!! 😅'):count(1)");
    const [emojiMessage, textMessage] = document.querySelectorAll(".o-mail-Message-body");
    expect(parseFloat(getComputedStyle(emojiMessage).getPropertyValue("font-size"))).toBe(
        parseFloat(getComputedStyle(textMessage).getPropertyValue("font-size"))
    );
});

test("Copy Message Link and Copy Text", async () => {
    patch(window.navigator.clipboard, {
        async write([item]) {
            for (const type of ["text/html", "text/plain"]) {
                expect.step(await (await item.getType(type)).text());
            }
        },
        writeText(text) {
            expect.step(text);
            super.writeText(text);
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "channel1" });
    const buttonHtml = `<a class="btn btn-primary" href="https://www.odoo.com">Open</a>`;
    const [, messageId_2] = pyEnv["mail.message"].create([
        {
            body: "Message without type",
            res_id: channelId,
            model: "discuss.channel",
        },
        {
            body: `<p>${buttonHtml} <a class="o-discuss-mention">@everyone</a></p>`,
            res_id: channelId,
            message_type: "comment",
            model: "discuss.channel",
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(2)");
    await hover(".o-mail-Message:eq(0)");
    await click(".o-mail-Message:eq(0) [title='Expand']");
    await waitForNone(".o-dropdown-item:contains('Copy Message Link')");
    await hover(".o-mail-Message:eq(1)");
    await click(".o-mail-Message:eq(1) [title='Expand']");
    await click(".o-dropdown-item:contains('Copy Message Link')");
    const link = url(`/mail/message/${messageId_2}`);
    await expect.waitForSteps([link]);
    await click(".o-mail-Message:eq(1) [title='Expand']");
    await click(".o-dropdown-item:contains('Copy Text')");
    await expect.waitForSteps([
        `<p>${buttonHtml} <a class="o-discuss-mention" contenteditable="false">@everyone</a></p>`,
        "Open @everyone",
    ]);
    // also copied from a selection
    expect(".o-mail-Message-body a.btn").toHaveStyle({ userSelect: "auto" });
    expect(".o-mail-Message-body a.o-discuss-mention").toHaveStyle({ userSelect: "auto" });
    await insertTextInComposer(".o-mail-Composer", link);
    await click("button[title='Send']:enabled");
    await waitFor(`.o-mail-Message a[href='${link}']:text('channel1'):count(1)`);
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
    await waitFor(".o-mail-Message:contains('not empty'):count(1)");
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await waitFor(".dropdown-menu:count(1)");
    await waitFor(".dropdown-item:contains('Translate'):count(1)");
    await click(".dropdown-item:contains('Delete')");
    await click(".modal button:contains('Delete')");
    await waitFor(".o-mail-Message:contains('This message has been removed'):count(1)");
    await waitFor(".o-mail-Message [title='Add a Reaction']:count(1)");
    await waitForNone(".o-mail-Message [title*='Translate']");
    await animationFrame(); // in case some extra rendering for expand
    if (queryFirst(".o-mail-Message [title='Expand']")) {
        // Translate could hide itself in 'Expand' menu
        await hover(".o-mail-Message");
        await click(".o-mail-Message [title='Expand']");
        await waitFor(".dropdown-menu:count(1)");
        await animationFrame(); // in case some rendering
        await waitFor(".dropdown-item:contains('Pin'):count(1)");
        await waitFor(".dropdown-item:contains('Copy Message Link'):count(1)");
        await waitForNone(".dropdown-item:contains('Translate')");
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
    await waitFor(
        `.o-mail-NotificationMessage:text('Tom Riddle joined the channel${time}'):count(1)`
    );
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
    await waitFor(".o-mail-Message:count(1)");
    await focus(".o-mail-Thread");
    await waitFor(".o-mail-AttachmentImage:not([data-paused]):count(1)");
    queryFirst(".o-mail-Thread").blur();
    await waitFor(".o-mail-AttachmentImage[data-paused]:count(1)");
    await focus(".o-mail-Thread");
    await waitFor(".o-mail-AttachmentImage:not([data-paused]):count(1)");
});

test("GIF snapshot loads same-origin URLs in CORS mode", async () => {
    patch(CanvasRenderingContext2D.prototype, {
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
    await insertTextInComposer(
        ".o-mail-Composer",
        `${url(`/mail/message/${messageId_1}`)} ${url(`/mail/message/100`)}`
    );
    await press("Enter");
    await waitFor(".o-mail-Message:has(:text('TestPartner')):count(1)");
    await waitFor(".o-mail-Message [data-icon='chat_bubble']:count(1)");
    await mailContains(".o-mail-Message:has(:text('" + url(`/mail/message/100`) + "'))");
});

test("Clicking message link does not open a new tab", async () => {
    patch(window, {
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
    await waitFor(".o-mail-DiscussContent-threadName[title='Channel']:count(1)");
    await insertTextInComposer(".o-mail-Composer", `${url(`/mail/message/${messageId}`)}`);
    await press("Enter");
    await contains(".o-mail-Message .o_message_redirect:count(1)").click();
    await waitFor(".o-mail-DiscussContent-threadName[title='Other Channel']:count(1)");
    await waitFor(".o-mail-Message:has(:text('Message on other channel')):count(1)");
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
    await waitFor(".o-mail-LinkPreviewCard:count(1)");
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Delete')");
    await click(".modal button:text('Delete')");
    await waitForNone(".o-mail-LinkPreviewCard");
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
    patch(Message.prototype, {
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
    await waitFor(".o-mail-Message:count(1)");
    await rightClick(".o-mail-Message");
    await expect.waitForSteps(["Message.onContextMenu", "Message.onOpenRightClickMenu"]);
    await contains(".o-dropdown-item:contains('Edit'):count(1)").click();
    await containsTextInComposer(".o-mail-Message.o-editing .o-mail-Composer", "Batman");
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
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    // First edit to produce an "(edited)" label in the body
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await focus(".o-mail-Message  .o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", " world");
    await click(".o-mail-Message button:text('save')");
    await waitFor(".o-mail-Message-content:text('Hello world (edited)'):count(1)");
    // Open editor again — assert (edited) is NOT inside the editable
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await focus(".o-mail-Message .o-mail-Composer-html");
    expect(queryAll(".o-mail-Message .o-mail-Composer .o-mail-Message-edited").length).toBe(0);
    // CTRL+A selects all — then type replacement text
    await press(["ctrl", "a"]);
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", "a");
    await click(".o-mail-Message button:text('save')");
    // New text should be the only content; "(edited)" must be at the very end
    await waitFor(".o-mail-Message-content:text('a (edited)'):count(1)");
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
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message button:text('save')");
    // Real edit next, so the final step also proves the earlier save was a no-op.
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await insertTextInComposer(".o-mail-Message .o-mail-Composer", " edited");
    await click(".o-mail-Message button:text('save')");
    await expect.waitForSteps([
        `update_content:<div>Hello world<img src="/web/image/1" alt="img"> edited</div>`,
    ]);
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
    await waitFor(".o-mail-Message-header .o-mail-Message-actions:count(1)");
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
    await waitFor(".o-mail-Message.o-selfAuthored:eq(0) .o-mail-Message-body:text(Guest):count(1)");
    await waitFor(
        ".o-mail-Message.o-selfAuthored:eq(1) .o-mail-Message-body:text(Partner):count(1)"
    );
});
