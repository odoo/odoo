import { LONG_PRESS_DELAY } from "@mail/utils/common/hooks";
import {
    click,
    contains as mailContains,
    defineMailModels,
    hover,
    onRpcBefore,
    openFormView,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { animationFrame, pointerDown, waitFor, waitForNone } from "@odoo/hoot-dom";
import { advanceTime, mockTouch, mockUserAgent } from "@odoo/hoot-mock";
import { contains, serverState } from "@web/../tests/web_test_helpers";

defineMailModels();

test.tags("desktop");
test("Toggle display of original/translated version of chatter message", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    pyEnv["mail.message"].create({
        model: "res.partner",
        body: "Al mal tiempo, buena cara.",
        author_id: serverState.odoobotId,
        res_id: partnerId,
    });
    onRpcBefore("/mail/message/translate", ({ message_ids: [messageId] }) => {
        expect.step("Request");
        return {
            [messageId]: { body: "To bad weather, good face.", lang_name: "Spanish", error: null },
        };
    });
    await start();
    await openFormView("res.partner", partnerId);
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await waitFor(".o-dropdown-item:contains('Translate'):count(1)");
    await waitForNone(".o-dropdown-item:contains('Initial Language')");
    // Click acts as a toogle affecting its appearence and the actual message content displayed.
    await click(".o-dropdown-item:contains('Translate')");
    await waitFor(
        ".o-mail-Message-body:text('To bad weather, good face. (Translated from: Spanish)'):count(1)"
    );
    await click(".o-mail-Message [title='Expand']");
    await waitForNone(".o-dropdown-item:contains('Translate')");
    await waitFor(".o-dropdown-item:contains('Initial Language'):count(1)");
    await click(".o-dropdown-item:contains('Initial Language')");
    await waitFor(".o-mail-Message:has(:text('Al mal tiempo, buena cara.')):count(1)");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Translate')");
    // The translation button should not trigger more than one external request for a single message.
    await expect.waitForSteps(["Request"]);
});

test.tags("desktop");
test("translation of email message", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    pyEnv["mail.message"].create({
        model: "res.partner",
        body: "Al mal tiempo, buena cara.",
        message_type: "email",
        author_id: partnerId,
        res_id: partnerId,
    });
    onRpcBefore("/mail/message/translate", ({ message_ids: [messageId] }) => ({
        [messageId]: { body: "To bad weather, good face.", lang_name: "Spanish", error: null },
    }));
    await start();
    await openFormView("res.partner", partnerId);
    await mailContains("span:text('Al mal tiempo, buena cara.')", {
        parent: [".o-mail-Message-body > div", { shadowRoot: true }],
    });
    await hover(".o-mail-Message");
    await click("button[title='Expand']");
    await click(".o-dropdown-item:contains('Translate')");
    await mailContains("span:text('To bad weather, good face.')", {
        parent: [".o-mail-Message-body > div", { shadowRoot: true }],
    });
    await mailContains(".o-mail-Message-body:text('(Translated from: Spanish)')", {});
    await click("button[title='Expand']");
    await click(".o-dropdown-item:contains('Initial Language')");
    await mailContains("span:text('Al mal tiempo, buena cara.')", {
        parent: [".o-mail-Message-body > div", { shadowRoot: true }],
    });
});

test.tags("desktop");
test("long translation is collapsed with read more", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    const sentences = (word) =>
        Array.from({ length: 20 }, (_, i) => `${word} ${i + 1}`).join("<br>");
    pyEnv["mail.message"].create({
        body: sentences("Sentence"),
        message_type: "comment",
        model: "res.partner",
        res_id: partnerId,
        subtype_id: pyEnv["mail.message.subtype"].search([
            ["subtype_xmlid", "=", "mail.mt_note"],
        ])[0],
    });
    const translation = sentences("વાક્ય");
    onRpcBefore("/mail/message/translate", ({ message_ids: [messageId] }) => ({
        [messageId]: { body: translation, lang_name: "English", error: null },
    }));
    await start();
    await openFormView("res.partner", partnerId);
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:contains('Translate')");
    await waitFor(".o-mail-Message-translation.o_line_clamp:count(1)");
    await animationFrame();
    await click(".o-mail-Message-readMore:text('Read More')");
    await waitFor(".o-mail-Message-readMore:text('Read Less'):count(1)");
});

test.tags("desktop");
test("Do not show translate action if message body is empty", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    const subtypeId = pyEnv["mail.message.subtype"].create({ description: "Task created" });
    const attachmentId = pyEnv["ir.attachment"].create({
        mimetype: "text/plain",
        name: "Blah.txt",
    });
    pyEnv["mail.message"].create([
        {
            model: "res.partner",
            body: '<div summary="o_mail_notification"><p>Not Empty</p></div>',
            message_type: "notification",
            res_id: partnerId,
            subtype_id: subtypeId,
        },
        {
            attachment_ids: [attachmentId],
            model: "res.partner",
            res_id: partnerId,
        },
        {
            model: "res.partner",
            body: "Not Empty",
            res_id: partnerId,
        },
    ]);
    await start();
    await openFormView("res.partner", partnerId);
    await waitFor(".o-mail-Message:count(3)");
    await hover(".o-mail-Message:eq(0)");
    await click(".o-mail-Message:eq(0) button[title='Expand']");
    await waitFor(".o-dropdown-item:text('Pin')");
    await waitFor(".o-dropdown-item:contains('Translate'):count(1)");
    await click(".o-mail-Message:eq(0) button[title='Expand']");
    // The attachment-only message has an empty body, so its menu must not offer translation.
    await hover(".o-mail-Message:eq(1)");
    await click(".o-mail-Message:eq(1) button[title='Expand']");
    await waitFor(".dropdown-menu");
    await waitForNone(".o-dropdown-item:contains('Translate')");
    await hover(".o-mail-Message:eq(2)");
    await click(".o-mail-Message:eq(2) button[title='Expand']");
    await waitFor(".o-dropdown-item:text('Pin')");
});

test.tags("mobile");
test("Toggle message translation on mobile", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    pyEnv["mail.message"].create({
        model: "res.partner",
        body: "Al mal tiempo, buena cara.",
        author_id: serverState.odoobotId,
        res_id: partnerId,
    });
    onRpcBefore("/mail/message/translate", ({ message_ids: [messageId] }) => ({
        [messageId]: { body: "To bad weather, good face.", lang_name: "Spanish", error: null },
    }));
    mockTouch(true);
    mockUserAgent("android");
    await start();
    await openFormView("res.partner", partnerId);
    await waitFor(".o-mail-Message:count(1)");
    await pointerDown(".o-mail-Message");
    await advanceTime(LONG_PRESS_DELAY);
    await contains("button:contains('Translate'):count(1)").click();
    await waitFor(
        ".o-mail-Message-body:text('To bad weather, good face. (Translated from: Spanish)'):count(1)"
    );
});
