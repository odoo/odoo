import {
    click,
    contains as mailContains,
    defineMailModels,
    hover,
    insertText,
    MENU_ACTIVE_IDS,
    onRpcBefore,
    openDiscuss,
    openFormView,
    openMessagingMenu,
    start,
    startServer,
    triggerHotkey,
} from "@mail/../tests/mail_test_helpers";
import { CONVERSATION_SEARCH_DELAY } from "@mail/discuss/core/public_web/discuss_command_palette";

import { ReadonlySyntaxHighlightingComponent } from "@html_editor/others/embedded_components/core/syntax_highlighting/readonly_syntax_highlighting";
import { advanceTime, describe, expect, test } from "@odoo/hoot";
import { animationFrame, click as hootClick, waitFor, waitForNone } from "@odoo/hoot-dom";
import { onWillDestroy } from "@odoo/owl";
import {
    contains,
    defineActions,
    mockService,
    preloadBundle,
    serverState,
} from "@web/../tests/web_test_helpers";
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
    await waitFor(".o_last_breadcrumb_item:has(:text('Jeanne')):count(1)");
    await contains("a:text('Admin'):count(1)").click();
    await waitFor(".o_last_breadcrumb_item:has(:text('Mitchell Admin')):count(1)");
    // Assert 0 chat windows not sufficient because not enough time for potential chat window opening.
    // Let's open another chat window to give some time and assert only manually open chat window opens.
    await waitForNone(".o-mail-ChatWindow");
    await openMessagingMenu();
    await triggerHotkey("control+k");
    await insertText(".o_command_palette_search input[placeholder='Search for a command...'", "@");
    await insertText(".o_command_palette_search input[placeholder='Search conversations'", "abc");
    await advanceTime(CONVERSATION_SEARCH_DELAY);
    await contains("a:has(:text('Create Channel')):count(1)").click();
    await contains("button:text(Create Channel):count(1)").click();
    await waitFor(".o-mail-ChatWindow-header:text('abc'):count(1)");
    await waitFor(".o-mail-ChatWindow:count(1)");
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
    await contains("a.o_message_redirect:count(1)").click();
    await waitFor(".o_notification:contains(This conversation isn’t available.):count(1)");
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
    await contains("a.o_message_redirect:contains(Alice):count(1)").click();
    await waitFor(".o-mail-Message.o-highlighted:contains(Hello):count(1)");
    await animationFrame(); // give enough time for the potential breadcrumb item to render
    await waitForNone(".breadcrumb-item");
    await contains("a.o_message_redirect:contains(Lena):count(1)").click();
    await waitFor(".o-mail-Message.o-highlighted:contains(Hey):count(1)");
    await waitFor(".breadcrumb-item:contains(Alice):count(1)");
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
    await mailContains(
        "pre[data-embedded='readonlySyntaxHighlighting']:not([data-embedded-mounted]):text(print('hello'))",
        { parent: [".o-mail-Message-shadowBody", { shadowRoot: true }] }
    );
});

test("code block of a message has no copy button", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Jeanne" });
    pyEnv["mail.message"].create({
        body: `<pre data-embedded="readonlySyntaxHighlighting" data-language-id="plaintext">print('hello')</pre>`,
        message_type: "comment",
        model: "res.partner",
        res_id: partnerId,
    });
    await start();
    await openFormView("res.partner", partnerId);
    await waitFor("pre[data-embedded-mounted] .o_readonly_code:text(print('hello'))");
    await waitForNone(".o_readonly_code_copy");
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
    await mailContains(".o-mail-ellipsis i[data-icon='more_horiz']", {
        parent: shadowBody,
        visible: true,
    });
    await mailContains("blockquote:text(Previous message)", { parent: shadowBody, visible: false });
    await click(".o-mail-ellipsis", { parent: shadowBody });
    await mailContains("blockquote:text(Previous message)", { parent: shadowBody, visible: true });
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
    await waitFor("pre[data-embedded-mounted]:count(1)");
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await waitFor(".o-mail-Message .o-mail-Composer-html:count(1)");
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
    await mailContains(".o-mail-ellipsis", {
        parent: [".o-mail-Message-body > div", { shadowRoot: true }],
    });
    expect(".o-mail-Message-body > div:shadow .o-mail-ellipsis").toHaveStyle({
        backgroundColor: "rgb(239, 239, 239)",
    });
});

test("record link in a user notification's body opens the record", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].write(serverState.userId, { notification_type: "inbox" });
    const messageId = pyEnv["mail.message"].create({
        body: '<p>Signed by <a href="#" data-oe-id="250" data-oe-model="some.model">some.model_250</a></p>',
        message_type: "user_notification",
        needaction: true,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_status: "sent",
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    mockService("action", {
        doAction(action) {
            expect.step(`do-action:${action.res_model}_${action.res_id}`);
        },
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.NOTIFICATION);
    await contains(
        ".o-mail-NotificationItem-text:text('You: Signed by some.model_250'):count(1)"
    ).click();
    await mailContains("a:text('some.model_250')", {
        parent: [".o_dialog .o-mail-Message-shadowBody", { shadowRoot: true }],
    });
    // hoot click: the event must be composed to reach the message outside the shadow root
    await hootClick(".o_dialog .o-mail-Message-shadowBody:shadow a:text('some.model_250')");
    await expect.waitForSteps(["do-action:some.model_250"]);
});

test("marked links to records show their name or restricted, other links keep their text", async () => {
    defineActions([
        { id: 1, path: "contacts", res_model: "res.partner", views: [[false, "form"]] },
        { id: 2, type: "ir.actions.server" },
    ]);
    const pyEnv = await startServer();
    const [aliceId, lenaId, zaraId] = pyEnv["res.partner"].create([
        { name: "Alice" },
        { name: "Lena" },
        { name: "Zara" },
    ]);
    const lenaUrl = `${getOrigin()}/odoo/contacts/${lenaId}`;
    const labelUrl = `${getOrigin()}/odoo/contacts/${lenaId}?label=1`;
    const malformedUrl = `${getOrigin()}/odoo/contacts/${lenaId}?q=100%`;
    const otherIdUrl = `${getOrigin()}/odoo/contacts/${zaraId}`;
    const otherModelUrl = `${getOrigin()}/odoo/res.users/${lenaId}`;
    const serverActionUrl = `${getOrigin()}/odoo/action-2/${lenaId}`;
    const dotSegmentUrl = `${getOrigin()}/odoo/../web/content/1?model=res.partner&resId=${lenaId}`;
    const unknownUrl = `${getOrigin()}/odoo/contacts/999999`;
    const unmarkedUrl = `${getOrigin()}/odoo/res.partner/${zaraId}`;
    const recordLink = (url, id, label = url) =>
        `<a class="o_record_redirect" href="${url}" data-oe-model="res.partner" data-oe-id="${id}">${label}</a>`;
    pyEnv["mail.message"].create({
        body: `<p>${[
            recordLink(lenaUrl, lenaId),
            recordLink(labelUrl, lenaId, "see here"),
            recordLink(malformedUrl, lenaId),
            recordLink(otherIdUrl, lenaId),
            recordLink(otherModelUrl, lenaId),
            recordLink(serverActionUrl, lenaId),
            recordLink(dotSegmentUrl, lenaId),
            recordLink(unknownUrl, 999999),
            `<a href="${unmarkedUrl}">${unmarkedUrl}</a>`,
        ].join(" ")}</p>`,
        model: "res.partner",
        res_id: aliceId,
    });
    await start();
    await openFormView("res.partner", aliceId);
    await waitFor(
        `.o-mail-Message-body a.o_record_redirect_transformed[href='${lenaUrl}']:text(Lena)`
    );
    await waitFor(`.o-mail-Message-body a[href='${labelUrl}']:text(see here)`);
    await waitFor(`.o-mail-Message-body a[href='${malformedUrl}']:text('${malformedUrl}')`);
    await waitFor(`.o-mail-Message-body a[href='${otherIdUrl}']:text('${otherIdUrl}')`);
    await waitFor(`.o-mail-Message-body a[href='${otherModelUrl}']:text('${otherModelUrl}')`);
    await waitFor(`.o-mail-Message-body a[href='${serverActionUrl}']:text('${serverActionUrl}')`);
    await waitFor(`.o-mail-Message-body a[href='${dotSegmentUrl}']:text('${dotSegmentUrl}')`);
    await waitFor(
        `.o-mail-Message-body a.o_record_redirect_transformed[href='${unknownUrl}']:text(Restricted)`
    );
    await waitFor(`.o-mail-Message-body a[href='${unmarkedUrl}']:text('${unmarkedUrl}')`);
});

test("marked link to a record is rendered once its failed name fetch is retried", async () => {
    const pyEnv = await startServer();
    const [aliceId, lenaId] = pyEnv["res.partner"].create([{ name: "Alice" }, { name: "Lena" }]);
    const url = `${getOrigin()}/odoo/res.partner/${lenaId}`;
    pyEnv["mail.message"].create({
        body: `<p><a class="o_record_redirect" href="${url}" data-oe-model="res.partner" data-oe-id="${lenaId}">${url}</a></p>`,
        model: "res.partner",
        res_id: aliceId,
    });
    let hasFailed = false;
    onRpcBefore("/mail/store", ({ fetch_params }) => {
        if (!hasFailed && fetch_params.some((param) => param[0] === "record_link")) {
            hasFailed = true;
            expect.step("record_link failed");
            throw new Error("Network error");
        }
    });
    await start();
    await openFormView("res.partner", aliceId);
    await expect.waitForSteps(["record_link failed"]);
    await waitFor(`.o-mail-Message-body a[href='${url}']:text('${url}'):count(1)`);
    await animationFrame(); // let the failed fetch schedule its retry
    await advanceTime(1000);
    await waitFor(
        `.o-mail-Message-body a.o_record_redirect_transformed[href='${url}']:text(Lena):count(1)`
    );
});

test("marked link to a record is restricted for a portal user", async () => {
    const pyEnv = await startServer();
    const lenaId = pyEnv["res.partner"].create({ name: "Lena" });
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["res.users"].write([serverState.userId], { share: true });
    const url = `${getOrigin()}/odoo/res.partner/${lenaId}`;
    pyEnv["mail.message"].create({
        body: `<p><a class="o_record_redirect" href="${url}" data-oe-model="res.partner" data-oe-id="${lenaId}">${url}</a></p>`,
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        `.o-mail-Message-body a.o_record_redirect_transformed[href='${url}']:text(Restricted):count(1)`
    );
});
