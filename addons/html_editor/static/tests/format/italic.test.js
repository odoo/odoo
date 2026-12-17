import { expect, test } from "@odoo/hoot";
import { dblclick, press } from "@odoo/hoot-dom";
import { patchWithCleanup } from "@web/../tests/web_test_helpers";
import { setupEditor, testEditor } from "../_helpers/editor";
import { getContent } from "../_helpers/selection";
import {
    italic,
    tripleClick,
    simulateArrowKeyPress,
    insertText,
    undo,
} from "../_helpers/user_actions";
import { unformat } from "../_helpers/format";
import { tick } from "@odoo/hoot-mock";
import { QWebPlugin } from "@html_editor/others/qweb_plugin";

test.tags("desktop");
test("should make a few characters italic", async () => {
    await testEditor({
        contentBefore: `<p>ab[cde]fg</p>`,
        stepFunction: italic,
        contentAfter: `<p>ab<em>[cde]</em>fg</p>`,
    });
});

test.tags("desktop");
test("should make a few characters not italic", async () => {
    await testEditor({
        contentBefore: `<p><em>ab[cde]fg</em></p>`,
        stepFunction: italic,
        contentAfter: `<p><em>ab</em>[cde]<em>fg</em></p>`,
    });
});

test.tags("desktop");
test("should make two paragraphs italic", async () => {
    await testEditor({
        contentBefore: "<p>[abc</p><p>def]</p>",
        stepFunction: italic,
        contentAfter: `<p><em>[abc</em></p><p><em>def]</em></p>`,
    });
});

test.tags("desktop");
test("should make two paragraphs not italic", async () => {
    await testEditor({
        contentBefore: `<p><em>[abc</em></p><p><em>def]</em></p>`,
        stepFunction: italic,
        contentAfter: `<p>[abc</p><p>def]</p>`,
    });
});

test.tags("desktop");
test("should make qweb tag italic", async () => {
    await testEditor({
        contentBefore: `<div><p t-out="'Test'" contenteditable="false">Test</p></div>`,
        stepFunction: async (editor) => {
            await dblclick("p[t-out]");
            italic(editor);
        },
        contentAfter: `<div>[<p t-out="'Test'" style="font-style: italic;">Test</p>]</div>`,
        config: { includePlugins: [QWebPlugin] },
    });
});

test.tags("desktop");
test("should make a whole heading italic after a triple click", async () => {
    await testEditor({
        contentBefore: `<h1>ab</h1><p>cd</p>`,
        stepFunction: async (editor) => {
            await tripleClick(editor.editable.querySelector("h1"));
            italic(editor);
        },
        contentAfter: `<h1><em>[ab]</em></h1><p>cd</p>`,
    });
});

test.tags("desktop");
test("should make a whole heading not italic after a triple click", async () => {
    await testEditor({
        contentBefore: `<h1><em>ab</em></h1><p>cd</p>`,
        stepFunction: async (editor) => {
            await tripleClick(editor.editable.querySelector("h1"));
            italic(editor);
        },
        contentAfter: `<h1>[ab]</h1><p>cd</p>`,
    });
});

test.tags("desktop");
test("should make a selection starting with italic text fully italic", async () => {
    await testEditor({
        contentBefore: `<p><em>[ab</em></p><p>c]d</p>`,
        stepFunction: italic,
        contentAfter: `<p><em>[ab</em></p><p><em>c]</em>d</p>`,
    });
});

test.tags("desktop");
test("should make a selection with italic text in the middle fully italic", async () => {
    await testEditor({
        contentBefore: `<p>[a<em>b</em></p><p><em>c</em>d]e</p>`,
        stepFunction: italic,
        contentAfter: `<p><em>[ab</em></p><p><em>cd]</em>e</p>`,
    });
});

test.tags("desktop");
test("should make a selection ending with italic text fully italic", async () => {
    await testEditor({
        contentBefore: `<p>[ab</p><p><em>c]d</em></p>`,
        stepFunction: italic,
        contentAfter: `<p><em>[ab</em></p><p><em>c]d</em></p>`,
    });
});

test.tags("desktop");
test("should make two paragraphs (separated with whitespace) italic", async () => {
    await testEditor({
        contentBefore: `
            <p>[abc</p>
            <p>def]</p>
        `,
        stepFunction: italic,
        contentAfter: `
            <p><em>[abc</em></p>
            <p><em>def]</em></p>
        `,
    });
});

test.tags("desktop");
test("should make two paragraphs (separated with whitespace) not italic", async () => {
    await testEditor({
        contentBefore: `
            <p><em>[abc</em></p>
            <p><em>def]</em></p>
        `,
        stepFunction: italic,
        contentAfter: `
            <p>[abc</p>
            <p>def]</p>
        `,
    });
});

test.tags("desktop");
test("should make two paragraphs (separated with whitespace) italic, then not italic", async () => {
    await testEditor({
        contentBefore: `
            <p>[abc</p>
            <p>def]</p>
        `,
        stepFunction: async (editor, { assertContentEquals }) => {
            italic(editor);
            assertContentEquals(`
            <p><em>[abc</em></p>
            <p><em>def]</em></p>
        `);
            italic(editor);
        },
        contentAfter: `
            <p>[abc</p>
            <p>def]</p>
        `,
    });
});

test.tags("desktop");
test("should not format non-editable text (italic)", async () => {
    await testEditor({
        contentBefore: '<p>[a</p><p contenteditable="false">b</p><p>c]</p>',
        stepFunction: italic,
        contentAfter: `<p><em>[a</em></p><p contenteditable="false">b</p><p><em>c]</em></p>`,
    });
});

test("should change italic active state when changing selection", async () => {
    const { editor, el } = await setupEditor("<p>ab[]cd</p>");

    italic(editor);
    await tick();
    expect(getContent(el)).toBe(`<p>ab[]cd</p>`);

    await simulateArrowKeyPress(editor, "ArrowLeft");
    await tick(); // await selectionchange
    expect(getContent(el)).toBe(`<p>a[]bcd</p>`);
    await insertText(editor, "x");
    expect(getContent(el)).toBe(`<p>ax[]bcd</p>`);
});

test.tags("desktop");
test("should make a few characters italic inside table (italic)", async () => {
    await testEditor({
        contentBefore: unformat(`
            <table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr>
                        <td class="o_selected_td"><p>[abc</p></td>
                        <td><p><br></p></td>
                        <td><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="o_selected_td"><p>def</p></td>
                        <td><p><br></p></td>
                        <td><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="o_selected_td"><p>]<br></p></td>
                        <td><p><br></p></td>
                        <td><p><br></p></td>
                    </tr>
                </tbody>
            </table>`),
        stepFunction: italic,
        contentAfterEdit: unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr>
                        <td class="o_selected_td"><p><em>[abc</em></p></td>
                        <td><p><br></p></td>
                        <td><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="o_selected_td"><p><em>def</em></p></td>
                        <td><p><br></p></td>
                        <td><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="o_selected_td"><p><em>]<br></em></p></td>
                        <td><p><br></p></td>
                        <td><p><br></p></td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`),
    });
});

test("should not add history commit for italic on collapsed selection", async () => {
    const { editor, el } = await setupEditor("<p>abcd[]</p>");

    patchWithCleanup(console, { warn: () => {} });

    // Collapsed formatting shortcuts (e.g. Ctrl+I) shouldn’t create a history
    // commit. The empty inline tag is temporary: auto-cleaned if unused. We want
    // to avoid having a phantom commit in the history.
    await press(["ctrl", "i"]);
    expect(getContent(el)).toBe(`<p>abcd[]</p>`);

    await insertText(editor, "A");
    expect(getContent(el)).toBe(`<p>abcd<em>A[]</em></p>`);

    undo(editor);
    expect(getContent(el)).toBe(`<p>abcd[]</p>`);
});

test.tags("desktop");
test("italic on list item should not make its nested list items italic", async () => {
    await testEditor({
        contentBefore: "<ul><li><p>[A]</p><ul><li>B</li></ul></li></ul>",
        stepFunction: italic,
        contentAfter:
            '<ul><li style="font-style: italic;"><p>[A]</p><ul style="font-style: normal;"><li>B</li></ul></li></ul>',
    });
});

test.tags("desktop");
test("removing italic on list item should remove neutral style from its nested list", async () => {
    await testEditor({
        contentBefore:
            '<ul><li style="font-style: italic;"><p>[A]</p><ul style="font-style: normal;"><li>B</li></ul></li></ul>',
        stepFunction: italic,
        contentAfter: "<ul><li><p>[A]</p><ul><li>B</li></ul></li></ul>",
    });
});

test.tags("desktop");
test("should apply italic inside a link", async () => {
    const { el, editor } = await setupEditor(`<p><a href="test">[abc]</a></p>`);
    italic(editor);
    expect(getContent(el)).toBe(
        `<p>\ufeff<a href="test" class="o_link_in_selection"><em>\ufeff[abc]\ufeff</em></a>\ufeff</p>`
    );
});
