import {
    click,
    contains,
    defineMailModels,
    insertText,
    openFormView,
    openMessagingMenu,
    start,
    startServer,
    triggerHotkey,
} from "@mail/../tests/mail_test_helpers";

import { ReadonlySyntaxHighlightingComponent } from "@html_editor/others/embedded_components/core/syntax_highlighting/readonly_syntax_highlighting";
import { describe, expect, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-dom";
import { onWillDestroy } from "@odoo/owl";
import { preloadBundle, serverState } from "@web/../tests/web_test_helpers";
import { cookie } from "@web/core/browser/cookie";
import { patch } from "@web/core/utils/patch";
import { getOrigin } from "@web/core/utils/urls";

describe.current.tags("desktop");
defineMailModels();
preloadBundle("mail.assets_message_email");

test("following internal link from chatter does not open chat window", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Jeanne" });
    pyEnv["mail.message"].create({
        body: `Created by <a href="#" data-oe-model="res.partner" data-oe-id="${pyEnv.user.partner_id}">Admin</a>`,
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await contains(".o_last_breadcrumb_item:has(:text('Jeanne'))");
    await click("a:text('Admin')");
    await contains(".o_last_breadcrumb_item:has(:text('Mitchell Admin'))");
    // Assert 0 chat windows not sufficient because not enough time for potential chat window opening.
    // Let's open another chat window to give some time and assert only manually open chat window opens.
    await contains(".o-mail-ChatWindow", { count: 0 });
    await openMessagingMenu();
    await triggerHotkey("control+k");
    await insertText(".o_command_palette_search input[placeholder='Search for a command...'", "@");
    await insertText(".o_command_palette_search input[placeholder='Search conversations'", "abc");
    await click("a:has(:text('Create Channel'))");
    await click("button:text(Create Channel)");
    await contains(".o-mail-ChatWindow-header:text('abc')");
    await contains(".o-mail-ChatWindow", { count: 1 });
});

test("message link shows error when the message is not known", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Alice" });
    const url = `${getOrigin()}/mail/message/999999`;
    pyEnv["mail.message"].create({
        body: `Check this out <a class="o_message_redirect" href="${url}" data-oe-model="mail.message" data-oe-id="999999">${url}</a>`,
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await click("a.o_message_redirect");
    await contains(".o_notification:contains(This conversation isn’t available.)");
});

test("same-thread message link does not open the thread again but highlights the message", async () => {
    const pyEnv = await startServer();
    const [aliceId, lenaId] = pyEnv["res.partner"].create([{ name: "Alice" }, { name: "Lena" }]);
    const helloMessageId = pyEnv["mail.message"].create({
        body: "Hello",
        model: "res.partner",
        res_id: aliceId,
    });
    const heyMessageId = pyEnv["mail.message"].create({
        body: "Hey",
        model: "res.partner",
        res_id: lenaId,
    });
    const helloUrl = `${getOrigin()}/mail/message/${helloMessageId}`;
    pyEnv["mail.message"].create({
        body: `Check this out <a class="o_message_redirect" href="${helloUrl}" data-oe-model="mail.message" data-oe-id="${helloMessageId}">${helloUrl}</a>`,
        model: "res.partner",
        res_id: aliceId,
    });
    const heyUrl = `${getOrigin()}/mail/message/${heyMessageId}`;
    pyEnv["mail.message"].create({
        body: `Another thread <a class="o_message_redirect" href="${heyUrl}" data-oe-model="mail.message" data-oe-id="${heyMessageId}">${heyUrl}</a>`,
        model: "res.partner",
        res_id: aliceId,
    });
    await start();
    await openFormView("res.partner", aliceId);
    await click("a.o_message_redirect:contains(Alice)");
    await contains(".o-mail-Message.o-highlighted:contains(Hello)");
    await animationFrame(); // give enough time for the potential breadcrumb item to render
    await contains(".breadcrumb-item", { count: 0 });
    await click("a.o_message_redirect:contains(Lena)");
    await contains(".o-mail-Message.o-highlighted:contains(Hey)");
    await contains(".breadcrumb-item:contains(Alice)");
});

test("code block embedded in an email message's body should be ignored", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Jeanne" });
    pyEnv["mail.message"].create({
        body: `<pre data-embedded="readonlySyntaxHighlighting" data-language-id="python">print('hello')</pre>`,
        message_type: "email",
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await contains(
        "pre[data-embedded='readonlySyntaxHighlighting']:not([data-embedded-mounted]):text(print('hello'))",
        { parent: [".o-mail-Message-shadowBody", { shadowRoot: true }] }
    );
});

test("read more button of an email message shows its icon", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Jeanne" });
    pyEnv["mail.message"].create({
        body: `<p>Thanks</p><blockquote data-o-mail-quote="1">Previous message</blockquote>`,
        message_type: "email",
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    const shadowBody = [".o-mail-Message-shadowBody", { shadowRoot: true }];
    await contains(".o-mail-ellipsis i[data-icon='more_horiz']", {
        parent: shadowBody,
        visible: true,
    });
    await contains("blockquote:text(Previous message)", { parent: shadowBody, visible: false });
    await click(".o-mail-ellipsis", { parent: shadowBody });
    await contains("blockquote:text(Previous message)", { parent: shadowBody, visible: true });
});

test("code block of a message is destroyed when editing the message", async () => {
    patch(ReadonlySyntaxHighlightingComponent.prototype, {
        setup() {
            super.setup(...arguments);
            onWillDestroy(() => expect.step("code block destroyed"));
        },
    });
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Jeanne" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: `<pre data-embedded="readonlySyntaxHighlighting" data-language-id="plaintext">print('hello')</pre>`,
        message_type: "comment",
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await contains("pre[data-embedded-mounted]");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await contains(".o-mail-Message .o-mail-Composer-input");
    expect.verifySteps(["code block destroyed"]);
});

test("read more button of an email message keeps its pill in dark theme", async () => {
    cookie.set("color_scheme", "dark");
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Jeanne" });
    pyEnv["mail.message"].create({
        body: `<p>Thanks</p><blockquote data-o-mail-quote="1">Previous message</blockquote>`,
        message_type: "email",
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await contains(".o-mail-ellipsis", {
        parent: [".o-mail-Message-body > div", { shadowRoot: true }],
    });
    expect(".o-mail-Message-body > div:shadow .o-mail-ellipsis").toHaveStyle({
        backgroundColor: "rgb(239, 239, 239)",
    });
});
