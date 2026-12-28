import {
    deleteBackward,
    insertText,
    pasteHtml,
    pasteOdooEditorHtml,
} from "@html_editor/../tests/_helpers/user_actions";

<<<<<<< 7447b47d6a8976d84037b00c268aa1acc1e9ce26
import { contains, defineMailModels } from "@mail/../tests/mail_test_helpers";
import { getEditorFromComposerEl, openComposer } from "@mail/../tests/mail_test_helpers_composer";
||||||| a06d662efa84484b34337b9811bde64b3faff775
import {
    contains,
    defineMailModels,
    openDiscuss,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { getEditorFromComposerEl } from "@mail/../tests/mail_test_helpers_composer";
=======
import {
    click,
    contains,
    defineMailModels,
    openDiscuss,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { getEditorFromComposerEl } from "@mail/../tests/mail_test_helpers_composer";
>>>>>>> d03196b9d47634a251776bff1470555389c3a244
import { describe, expect, test } from "@odoo/hoot";
import { manuallyDispatchProgrammaticEvent, queryOne } from "@odoo/hoot-dom";
import { patch } from "@web/core/utils/patch";

describe.current.tags("desktop");
defineMailModels();

test("pasted HTML loses its inline formatting", async () => {
    await openComposer();
    pasteHtml(
        getEditorFromComposerEl(".o-mail-Composer"),
        "<b>Hello</b> <i><u>dear</u></i> <s>old</s> <strong><em>World</em></strong>"
    );
    await contains(".o-mail-Composer-html .o-paragraph:contains('World')");
    expect(".o-mail-Composer-html .o-paragraph").toHaveInnerHTML("Hello dear old World");
});

test("clicking a button or a mention puts the cursor after it", async () => {
    await openComposer();
    const editor = getEditorFromComposerEl(".o-mail-Composer");
    pasteOdooEditorHtml(
        editor,
        `<a class="o_mail_redirect" href="#" data-oe-id="3" data-oe-model="res.partner">@Mitchell Admin</a> and <a class="btn btn-primary" href="https://www.odoo.com">Open</a> end`
    );
    await click(".o-mail-Composer-html a.btn");
    await insertText(editor, "1");
    await click(".o-mail-Composer-html a.o_mail_redirect");
    await insertText(editor, "2");
    expect(".o-mail-Composer-html .o-paragraph").toHaveText("@Mitchell Admin 2 and Open 1 end");
});

test("pasted HTML lists become lines", async () => {
    await openComposer();
    pasteHtml(
        getEditorFromComposerEl(".o-mail-Composer"),
        `Fruits:
        <ul>
            <li>Apples</li>
            <li>
                <p>Pears</p>
                <ol><li>Green</li></ol>
            </li>
        </ul>
        Done`
    );
    await contains(".o-mail-Composer-html .o-paragraph:contains('Done')");
    expect(".o-mail-Composer-html :is(ul, ol, li)").toHaveCount(0);
    expect(".o-mail-Composer-html .o-paragraph").toHaveText("Fruits:\nApples\nPears\nGreen\nDone");
});

test("pasted editor HTML loses its inline formatting and its links, but keeps its mentions and buttons", async () => {
    await openComposer();
    const editor = getEditorFromComposerEl(".o-mail-Composer");
    pasteOdooEditorHtml(
        editor,
        `<b>Hello</b> <a href="https://www.odoo.com">Odoo</a> <a class="o_mail_redirect" href="#" data-oe-id="3" data-oe-model="res.partner">@Mitchell Admin</a> <a class="btn btn-primary rounded-pill" style="font-size: 14px;" href="https://www.odoo.com">Open</a>`
    );
    await contains(".o-mail-Composer-html .o-paragraph a.o_mail_redirect:text('@Mitchell Admin')");
    expect(".o-mail-Composer-html a.btn").toHaveOuterHTML(
        `<a class="btn btn-primary rounded-pill" href="https://www.odoo.com" target="_blank" contenteditable="false">Open</a>`
    );
    // the button is deleted as a whole
    deleteBackward(editor);
    // the mention is the only element left
    expect(".o-mail-Composer-html .o-paragraph :is(a, b)").toHaveCount(1);
    expect(".o-mail-Composer-html .o-paragraph").toHaveText("Hello Odoo @Mitchell Admin");
});

test("dropped HTML loses its inline formatting and its links", async () => {
    await openComposer();
    const paragraph = queryOne(".o-mail-Composer-html .o-paragraph");
    patch(document, {
        caretPositionFromPoint: () => ({ offsetNode: paragraph, offset: 0 }),
    });
    const dataTransfer = new DataTransfer();
    dataTransfer.setData("text/html", `<b>Hello</b><a href="https://www.odoo.com">Odoo</a>`);
    await manuallyDispatchProgrammaticEvent(paragraph, "drop", { dataTransfer });
    await contains(".o-mail-Composer-html .o-paragraph:contains('Odoo')");
    expect(".o-mail-Composer-html .o-paragraph").toHaveInnerHTML("HelloOdoo");
});

test("dropped editor HTML loses its links, including channel links, but keeps its mentions", async () => {
    await openComposer();
    const paragraph = queryOne(".o-mail-Composer-html .o-paragraph");
    patch(document, {
        caretPositionFromPoint: () => ({ offsetNode: paragraph, offset: 0 }),
    });
    const dataTransfer = new DataTransfer();
    dataTransfer.setData(
        "application/vnd.odoo.odoo-editor",
        `<a href="https://www.odoo.com">Odoo</a> <a class="o_channel_redirect" href="#" data-oe-id="1" data-oe-model="discuss.channel">#General</a> <a class="o_mail_redirect" href="#" data-oe-id="3" data-oe-model="res.partner">@Mitchell Admin</a>`
    );
    await manuallyDispatchProgrammaticEvent(paragraph, "drop", { dataTransfer });
    await contains(".o-mail-Composer-html .o-paragraph a.o_mail_redirect:text('@Mitchell Admin')");
    // the mention is the only link left
    expect(".o-mail-Composer-html .o-paragraph a").toHaveCount(1);
    expect(".o-mail-Composer-html .o-paragraph").toHaveText("Odoo #General @Mitchell Admin");
});
