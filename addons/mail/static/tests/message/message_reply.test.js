import { pasteHtml } from "@html_editor/../tests/_helpers/user_actions";
import {
    click,
    contains as mailContains,
    defineMailModels,
    hover,
    openDiscuss,
    openFormView,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, expect, test } from "@odoo/hoot";
import { queryFirst, waitFor, waitForNone } from "@odoo/hoot-dom";
import { disableAnimations, mockTouch, mockUserAgent } from "@odoo/hoot-mock";
import { contains, getService, serverState, swipeRight } from "@web/../tests/web_test_helpers";
import { deserializeDateTime } from "@web/core/l10n/dates";

import { range } from "@web/core/utils/numbers";
import { getOrigin } from "@web/core/utils/urls";
import {
    containsTextInComposer,
    insertTextInComposer,
    waitForComposerEditor,
} from "../mail_test_helpers_composer";

describe.current.tags("desktop");
defineMailModels();

test("swipe a message to reply to it on mobile", async () => {
    mockTouch(true);
    mockUserAgent("android");
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    pyEnv["mail.message"].create({
        body: `Hey lol<div class="o-scroll" style="overflow-x: auto"><div class="o-wide" style="width: 2000px">wide</div></div>`,
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(1)");
    queryFirst(".o-mail-Message .o-scroll").scrollLeft = 100;
    await swipeRight(".o-mail-Message .o-wide");
    await waitForNone(".o-mail-Composer:contains('Replying to')");
    queryFirst(".o-mail-Message .o-scroll").scrollLeft = 0;
    await swipeRight(".o-mail-Message-core", undefined, { position: { x: 30 } });
    await waitForNone(".o-mail-Composer:contains('Replying to')");
    await swipeRight(".o-mail-Message-core");
    await waitFor(".o-mail-Composer:contains('Replying to'):count(1)");
    await swipeRight(".o-mail-Message-core");
    await waitFor(".o-mail-Composer:contains('Replying to'):count(1)");
});

test("click on message in reply to highlight the parent message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const messageId = pyEnv["mail.message"].create({
        body: "Hey lol",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    pyEnv["mail.message"].create({
        body: "Reply to Hey",
        message_type: "comment",
        model: "discuss.channel",
        parent_id: messageId,
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-MessageInReply-message", {
        parent: [".o-mail-Message:has(:text('Reply to Hey'))"],
    });
    await waitFor(
        ".o-mail-Message.o-highlighted .o-mail-Message-content:has(:text('Hey lol')):count(1)"
    );
});

test("click on message in reply to scroll to the parent message", async () => {
    disableAnimations();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const [oldestMessageId] = pyEnv["mail.message"].create(
        range(20).map(() => ({
            body: "Non Empty Body ".repeat(25),
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        }))
    );
    pyEnv["mail.message"].create({
        body: "Response to first message",
        message_type: "comment",
        model: "discuss.channel",
        parent_id: oldestMessageId,
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-MessageInReply-message", {
        parent: [".o-mail-Message:has(:text('Response to first message'))"],
    });
    await mailContains(":nth-child(1 of .o-mail-Message)", { visible: true });
});

test("reply shows correct author avatar", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const messageId = pyEnv["mail.message"].create({
        body: "Hey there",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    const partnerId = pyEnv["res.partner"].create({ name: "John Doe" });
    const partner = pyEnv["res.partner"].search_read([["id", "=", serverState.partnerId]])[0];
    pyEnv["mail.message"].create({
        body: "Howdy",
        message_type: "comment",
        model: "discuss.channel",
        author_id: partnerId,
        parent_id: messageId,
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        `.o-mail-MessageInReply-avatar[data-src='${`${getOrigin()}/web/image/res.partner/${
            serverState.partnerId
        }/avatar_128?unique=${deserializeDateTime(partner.write_date).ts}`}']:count(1)`
    );
});

test("reply to an email without author shows the email icon", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const messageId = pyEnv["mail.message"].create({
        author_id: false,
        body: "Hey there",
        email_from: "bob@example.com",
        message_type: "email",
        model: "discuss.channel",
        res_id: channelId,
    });
    pyEnv["mail.message"].create({
        body: "Howdy",
        message_type: "comment",
        model: "discuss.channel",
        parent_id: messageId,
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        ".o-mail-MessageInReply-avatar[data-src*='mail/static/src/img/email_icon.png']:count(1)"
    );
});

test("click on message in reply highlights original message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const messageId = pyEnv["mail.message"].create({
        body: "",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    pyEnv["mail.message"].create({
        body: "Response to deleted message",
        message_type: "comment",
        model: "discuss.channel",
        parent_id: messageId,
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(
        ".o-mail-Message:contains('Response to deleted message') .o-mail-MessageInReply:contains('Original message was deleted') .cursor-pointer:count(1)"
    ).click();
    await waitFor(
        ".o-mail-Message.o-highlighted:contains('This message has been removed'):count(1)"
    );
});

test("can reply to logged note in chatter", async () => {
    const pyEnv = await startServer();
    const partnerBId = pyEnv["res.partner"].create({ name: "Partner B" });
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    pyEnv["mail.message"].create([
        {
            author_id: partnerBId,
            body: "Test message from B",
            model: "res.partner",
            res_id: serverState.partnerId,
            subtype_id: pyEnv["mail.message.subtype"].search([
                ["subtype_xmlid", "=", "mail.mt_note"],
            ])[0],
        },
        {
            author_id: serverState.partnerId,
            body: "Another msg",
            model: "discuss.channel",
            message_type: "comment",
            res_id: channelId,
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await waitFor(".o-dropdown-item:contains('Reply'):count(1)");
    await openFormView("res.partner", serverState.partnerId);
    await hover(".o-mail-Message:contains('Test message from B')");
    await click(".o-mail-Message:contains('Test message from B') [title='Expand']");
    await click(".o-dropdown-item:text('Reply')");
    await waitFor("button.active:text('Log note'):count(1)");
    await waitFor(".o-mail-Composer.o-focused .o-mail-Composer-html:count(1)");
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@Partner B\uFEFF\u00a0");
    await click(".o-mail-Composer-send:enabled");
    await waitFor(".o-mail-Message a.o_mail_redirect:text('@Partner B'):count(1)");
    await hover(".o-mail-Message:contains('@Partner B')");
    await click(".o-mail-Message:contains('@Partner B') [title='Expand']");
    await waitFor(".o-dropdown-item:text('Edit'):count(1)");
    await waitFor(".o-dropdown-item:contains('Delete'):count(1)");
    await waitForNone(".o-dropdown-item:contains('Reply')");
});

test("reply to logged note in chatter keeps prefilled mention", async () => {
    const pyEnv = await startServer();
    const partnerBId = pyEnv["res.partner"].create({ name: "Partner B" });
    pyEnv["mail.message"].create({
        author_id: partnerBId,
        body: "Test message from B",
        model: "res.partner",
        res_id: serverState.partnerId,
        subtype_id: pyEnv["mail.message.subtype"].search([
            ["subtype_xmlid", "=", "mail.mt_note"],
        ])[0],
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await hover(".o-mail-Message:contains('Test message from B')");
    await click(".o-mail-Message:contains('Test message from B') [title='Expand']");
    await click(".o-dropdown-item:text('Reply')");
    await waitFor("button.active:text('Log note'):count(1)");
    await waitFor(".o-mail-Composer.o-focused .o-mail-Composer-html:count(1)");
    await waitFor(".o-mail-Composer-html a.o_mail_redirect:text('@Partner B'):count(1)");
    await insertTextInComposer(".o-mail-Composer", "Hello");
    await waitFor(".o-mail-Composer-send:enabled:count(1)");
    await click(".o-mail-Composer-send:enabled");
    await waitFor(
        ".o-mail-Message:contains('Hello') a.o_mail_redirect:text('@Partner B'):count(1)"
    );
});

test.tags("advanced composer");
test("advanced composer: reply to logged note in chatter keeps prefilled mention", async () => {
    const pyEnv = await startServer();
    const partnerBId = pyEnv["res.partner"].create({ name: "Partner B" });
    pyEnv["mail.message"].create({
        author_id: partnerBId,
        body: "Test message from B",
        model: "res.partner",
        res_id: serverState.partnerId,
        subtype_id: pyEnv["mail.message.subtype"].search([
            ["subtype_xmlid", "=", "mail.mt_note"],
        ])[0],
    });
    await start();
    getService("mail.store").settings.useAdvancedComposer = true;
    await openFormView("res.partner", serverState.partnerId);
    await hover(".o-mail-Message:contains('Test message from B')");
    await click(".o-mail-Message:contains('Test message from B') [title='Expand']");
    await click(".o-dropdown-item:text('Reply')");
    await waitFor("button.active:text('Log note'):count(1)");
    await waitFor(".o-mail-Composer.o-focused .o-mail-Composer-html:count(1)");
    await waitFor(".o-mail-Composer-html a.o_mail_redirect:text('@Partner B'):count(1)");
    await insertTextInComposer(".o-mail-Composer", "Hello");
    await waitFor(".o-mail-Composer-send:enabled:count(1)");
    await click(".o-mail-Composer-send:enabled");
    await waitFor(
        ".o-mail-Message:contains('Hello') a.o_mail_redirect:text('@Partner B'):count(1)"
    );
});

test("Replying to a message containing line breaks should be correctly inlined", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const messageId = pyEnv["mail.message"].create({
        body: "<p>Message first line.<br>Message second line.<br>Message third line.</p>",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    const partnerId = pyEnv["res.partner"].create({ name: "John Doe" });
    pyEnv["mail.message"].create({
        body: "Howdy",
        message_type: "comment",
        model: "discuss.channel",
        author_id: partnerId,
        parent_id: messageId,
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        ".o-mail-MessageInReply-message:text('Message first line. Message second line. Message third line.'):count(1)"
    );
});

test("Replying to a message containing attachments should display an attachment icon", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const messageId = pyEnv["mail.message"].create({
        body: "<p>Message first line.</p>",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
        attachment_ids: [
            pyEnv["ir.attachment"].create({ name: "test.txt", mimetype: "text/plain" }),
        ],
    });
    const partnerId = pyEnv["res.partner"].create({ name: "John Doe" });
    pyEnv["mail.message"].create({
        body: "Howdy",
        message_type: "comment",
        model: "discuss.channel",
        author_id: partnerId,
        parent_id: messageId,
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-MessageInReply [data-icon='description']:count(1)");
});

test("reply with only attachment shows parent message context", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const originalMessageId = pyEnv["mail.message"].create({
        body: "Original message content",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test_image.png",
        mimetype: "image/png",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "",
        message_type: "comment",
        model: "discuss.channel",
        parent_id: originalMessageId,
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-MessageInReply-message:text('Original message content'):count(1)");
});

test("replying to a note restores focus on an already open composer", async () => {
    const pyEnv = await startServer();
    const partnerBId = pyEnv["res.partner"].create({ name: "Partner B" });
    pyEnv["mail.message"].create({
        author_id: partnerBId,
        body: "Test message from B",
        model: "res.partner",
        res_id: serverState.partnerId,
        subtype_id: pyEnv["mail.message.subtype"].search([
            ["subtype_xmlid", "=", "mail.mt_note"],
        ])[0],
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await click("button:not(.active):text('Log note')");
    await waitFor(".o-mail-Composer.o-focused:count(1)");
    await contains(".o_navbar").click(); // click away
    await waitForNone(".o-mail-Composer.o-focused");
    await hover(".o-mail-Message");
    await click(".o-mail-Message-actions [title='Expand']");
    await click(".o-dropdown-item:text('Reply')");
    await waitFor(".o-mail-Composer.o-focused:count(1)");
});

test.tags("focus required");
test("Click reply to note again preserves composer content", async () => {
    const pyEnv = await startServer();
    pyEnv["mail.message"].create([
        {
            author_id: pyEnv["res.partner"].create({ name: "Batman" }),
            body: "I am Justice",
            model: "res.partner",
            res_id: serverState.partnerId,
            subtype_id: pyEnv["mail.message.subtype"].search([
                ["subtype_xmlid", "=", "mail.mt_note"],
            ])[0],
        },
    ]);
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await hover(".o-mail-Message:contains(I am Justice)");
    await click(".o-mail-Message:contains(I am Justice) [title='Expand']");
    await click(".o-dropdown-item:text('Reply')");
    await waitFor(".o-mail-Composer.o-focused:count(1)");
    const editor = await waitForComposerEditor(".o-mail-Composer");
    pasteHtml(editor, "Some Text");
    await waitFor(
        ".o-mail-Composer-html.odoo-editor-editable:text('@Batman Some Text'):has(a.o_mail_redirect:text('@Batman')):count(1)"
    );
    // check the exact textContent because :text() validates the rendered text, not the NBSP separator.
    expect(editor.editable.textContent).toBe("\uFEFF@Batman\uFEFF\u00A0Some Text");
    await click("button.active:text('Log note')");
    await waitForNone(".o-mail-Composer");
    await hover(".o-mail-Message:contains(I am Justice)");
    await click(".o-mail-Message:contains(I am Justice) [title='Expand']");
    await click(".o-dropdown-item:text('Reply')");
    await waitFor(".o-mail-Composer.o-focused:count(1)");
    await waitFor(
        ".o-mail-Composer-html.odoo-editor-editable:text('@Batman Some Text'):has(a.o_mail_redirect:text('@Batman')):count(1)"
    );
    const reopenedEditor = await waitForComposerEditor(".o-mail-Composer");
    expect(reopenedEditor.editable.textContent).toBe("\uFEFF@Batman\uFEFF\u00A0Some Text");
});

test.tags("focus required", "advanced composer");
test("advanced composer: Click reply to note again preserves composer content and formatting", async () => {
    const pyEnv = await startServer();
    pyEnv["mail.message"].create([
        {
            author_id: pyEnv["res.partner"].create({ name: "Batman" }),
            body: "I am Justice",
            model: "res.partner",
            res_id: serverState.partnerId,
            subtype_id: pyEnv["mail.message.subtype"].search([
                ["subtype_xmlid", "=", "mail.mt_note"],
            ])[0],
        },
    ]);
    await start();
    getService("mail.store").settings.useAdvancedComposer = true;
    await openFormView("res.partner", serverState.partnerId);
    await hover(".o-mail-Message:contains(I am Justice)");
    await click(".o-mail-Message:contains(I am Justice) [title='Expand']");
    await click(".o-dropdown-item:text('Reply')");
    await waitFor(".o-mail-Composer.o-focused:count(1)");
    const editor = await waitForComposerEditor(".o-mail-Composer");
    pasteHtml(editor, "<strong>Strong Text</strong>");
    await waitFor(
        ".o-mail-Composer-html.odoo-editor-editable:text('@Batman Strong Text'):has(a.o_mail_redirect:text('@Batman')):has(strong:text('Strong Text')):count(1)"
    );
    // check the exact textContent because :text() validates the rendered text, not the NBSP separator.
    expect(editor.editable.textContent).toBe("\uFEFF@Batman\uFEFF\u00A0Strong Text");
    await click("button.active:text('Log note')");
    await waitForNone(".o-mail-Composer");
    await hover(".o-mail-Message:contains(I am Justice)");
    await click(".o-mail-Message:contains(I am Justice) [title='Expand']");
    await click(".o-dropdown-item:text('Reply')");
    await waitFor(".o-mail-Composer.o-focused:count(1)");
    await waitFor(
        ".o-mail-Composer-html.odoo-editor-editable:text('@Batman Strong Text'):has(a.o_mail_redirect:text('@Batman')):has(strong:text('Strong Text')):count(1)"
    );
    const reopenedEditor = await waitForComposerEditor(".o-mail-Composer");
    expect(reopenedEditor.editable.textContent).toBe("\uFEFF@Batman\uFEFF\u00A0Strong Text");
});

test("preserve the link formatting for message in reply", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const messageId = pyEnv["mail.message"].create({
        body: `<p>Test Message <a href="https://odoo.com/">https://odoo.com/</a></p>`,
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    pyEnv["mail.message"].create({
        body: "Message in Reply",
        message_type: "comment",
        model: "discuss.channel",
        author_id: serverState.partnerId,
        parent_id: messageId,
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(2)");
    await waitFor(`.o-mail-Message-richBody a[href="https://odoo.com/"]:count(1)`);
    await waitFor(`.o-mail-MessageInReply-message a[href="https://odoo.com/"]:count(1)`);
});
