import { expect, test } from "@odoo/hoot";
import { tick } from "@odoo/hoot-mock";
import { dblclick, press } from "@odoo/hoot-dom";
import { patchWithCleanup } from "@web/../tests/web_test_helpers";
import { setupEditor, testEditor } from "../_helpers/editor";
import { getContent } from "../_helpers/selection";
import {
    insertText,
    strikeThrough,
    tripleClick,
    simulateArrowKeyPress,
    undo,
} from "../_helpers/user_actions";
import { unformat } from "../_helpers/format";
import { QWebPlugin } from "@html_editor/others/qweb_plugin";

test.tags("desktop");
test("should make a few characters strikeThrough", async () => {
    await testEditor({
        contentBefore: `<p>ab[cde]fg</p>`,
        stepFunction: strikeThrough,
        contentAfter: `<p>ab<s>[cde]</s>fg</p>`,
    });
});

test.tags("desktop");
test("should make a few characters not strikeThrough", async () => {
    await testEditor({
        contentBefore: `<p><s>ab[cde]fg</s></p>`,
        stepFunction: strikeThrough,
        contentAfter: `<p><s>ab</s>[cde]<s>fg</s></p>`,
    });
});

test.tags("desktop");
test("should make a few characters strikeThrough then remove style inside", async () => {
    await testEditor({
        contentBefore: `<p>ab[c d]ef</p>`,
        stepFunction: async (editor, { setTestSelection }) => {
            strikeThrough(editor);
            const styleSpan = editor.editable.querySelector("s").childNodes[0];
            const selection = {
                anchorNode: styleSpan,
                anchorOffset: 1,
                focusNode: styleSpan,
                focusOffset: 2,
            };
            setTestSelection(selection);
            strikeThrough(editor);
        },
        contentAfter: `<p>ab<s>c</s>[ ]<s>d</s>ef</p>`,
    });
});

test.tags("desktop");
test("should make strikeThrough then more then remove (1)", async () => {
    await testEditor({
        contentBefore: `<p>abc[ ]def</p>`,
        stepFunction: async (editor, { setTestSelection }) => {
            strikeThrough(editor);
            const pElem = editor.editable.querySelector("p").childNodes;
            const selection = {
                anchorNode: pElem[0],
                anchorOffset: 2,
                focusNode: pElem[2],
                focusOffset: 1,
            };
            setTestSelection(selection);
            strikeThrough(editor);
        },
        contentAfter: `<p>ab<s>[c d]</s>ef</p>`,
    });
});

test.tags("desktop");
test("should make strikeThrough then more then remove (2)", async () => {
    await testEditor({
        contentBefore: `<p>abc[ ]def</p>`,
        stepFunction: async (editor, { setTestSelection }) => {
            strikeThrough(editor);
            const pElem = editor.editable.querySelector("p").childNodes;
            const selection = {
                anchorNode: pElem[0],
                anchorOffset: 2,
                focusNode: pElem[2],
                focusOffset: 1,
            };
            setTestSelection(selection);
            strikeThrough(editor);
            strikeThrough(editor);
        },
        contentAfter: `<p>ab[c d]ef</p>`,
    });
});

test.tags("desktop");
test("should make two paragraphs strikeThrough", async () => {
    await testEditor({
        contentBefore: "<p>[abc</p><p>def]</p>",
        stepFunction: strikeThrough,
        contentAfter: `<p><s>[abc</s></p><p><s>def]</s></p>`,
    });
});

test.tags("desktop");
test("should make two paragraphs not strikeThrough", async () => {
    await testEditor({
        contentBefore: `<p><s>[abc</s></p><p><s>def]</s></p>`,
        stepFunction: strikeThrough,
        contentAfter: "<p>[abc</p><p>def]</p>",
    });
});

test.tags("desktop");
test("should make qweb tag strikeThrough", async () => {
    await testEditor({
        contentBefore: `<div><p t-out="'Test'" contenteditable="false">Test</p></div>`,
        stepFunction: async (editor) => {
            await dblclick("p[t-out]");
            strikeThrough(editor);
        },
        contentAfter: `<div>[<p t-out="'Test'" style="text-decoration-line: line-through;">Test</p>]</div>`,
        config: { includePlugins: [QWebPlugin] },
    });
});

test.tags("desktop");
test("should make a whole heading strikeThrough after a triple click", async () => {
    await testEditor({
        contentBefore: `<h1>ab</h1><p>cd</p>`,
        stepFunction: async (editor) => {
            await tripleClick(editor.editable.querySelector("h1"));
            strikeThrough(editor);
        },
        contentAfter: `<h1><s>[ab]</s></h1><p>cd</p>`,
    });
});

test.tags("desktop");
test("should make a whole heading not strikeThrough after a triple click", async () => {
    const { el, editor } = await setupEditor(`<h1><s>ab</s></h1><p>cd</p>`);
    await tripleClick(el.querySelector("h1"));
    strikeThrough(editor);
    expect(getContent(el)).toBe(`<h1>[ab]</h1><p>cd</p>`);
});

test.tags("desktop");
test("should make a selection starting with strikeThrough text fully strikeThrough", async () => {
    await testEditor({
        contentBefore: `<p><s>[ab</s></p><p>c]d</p>`,
        stepFunction: strikeThrough,
        contentAfter: `<p><s>[ab</s></p><p><s>c]</s>d</p>`,
    });
});

test.tags("desktop");
test("should make a selection with strikeThrough text in the middle fully strikeThrough", async () => {
    await testEditor({
        contentBefore: `<p>[a<s>b</s></p><p><s>c</s>d]e</p>`,
        stepFunction: strikeThrough,
        contentAfter: `<p><s>[ab</s></p><p><s>cd]</s>e</p>`,
    });
});

test.tags("desktop");
test("should make a selection ending with strikeThrough text fully strikeThrough", async () => {
    await testEditor({
        // @phoenix content adapted to make it valid html
        contentBefore: `<p>[ab</p><p><s>c]d</s></p>`,
        stepFunction: strikeThrough,
        contentAfter: `<p><s>[ab</s></p><p><s>c]d</s></p>`,
    });
});

test.tags("desktop");
test("should do nothing when a block already has a line-through decoration", async () => {
    await testEditor({
        contentBefore: `<p style="text-decoration: line-through;">a[b]c</p>`,
        stepFunction: strikeThrough,
        contentAfter: `<p style="text-decoration: line-through;">a[b]c</p>`,
    });
});

test.tags("desktop");
test("should insert before strikethrough (1)", async () => {
    await testEditor({
        contentBefore: `<p>d[a<s>bc]<br><br></s></p>`,
        stepFunction: async (editor) => {
            await insertText(editor, "A");
        },
        contentAfter: `<p>dA[]<s><br><br></s></p>`,
    });
});
test.tags("desktop");
test("should insert before strikethrough (2)", async () => {
    await testEditor({
        contentBefore: `<p>[a<s>bc]<br><br></s></p>`,
        stepFunction: async (editor) => {
            await insertText(editor, "A");
        },
        contentAfter: `<p><s>A[]<br><br></s></p>`,
    });
});

test.tags("desktop");
test("should not format non-editable text (strikeThrough)", async () => {
    await testEditor({
        contentBefore: '<p>[a</p><p contenteditable="false">b</p><p>c]</p>',
        stepFunction: strikeThrough,
        contentAfter: `<p><s>[a</s></p><p contenteditable="false">b</p><p><s>c]</s></p>`,
    });
});

test.tags("desktop");
test("should make a few characters strikeThrough inside table (strikeThrough)", async () => {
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
        stepFunction: strikeThrough,
        contentAfterEdit: unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr>
                        <td class="o_selected_td"><p><s>[abc</s></p></td>
                        <td><p><br></p></td>
                        <td><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="o_selected_td"><p><s>def</s></p></td>
                        <td><p><br></p></td>
                        <td><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="o_selected_td"><p><s>]<br></s></p></td>
                        <td><p><br></p></td>
                        <td><p><br></p></td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`),
    });
});

test("should change strikethrough active state when changing selection", async () => {
    const { editor, el } = await setupEditor("<p>ab[]cd</p>");

    strikeThrough(editor);
    await tick();
    expect(getContent(el)).toBe(`<p>ab[]cd</p>`);

    await simulateArrowKeyPress(editor, "ArrowLeft");
    await tick(); // await selectionchange
    expect(getContent(el)).toBe(`<p>a[]bcd</p>`);
    await insertText(editor, "x");
    expect(getContent(el)).toBe(`<p>ax[]bcd</p>`);
});

test("should not add history commit for strikethrough on collapsed selection", async () => {
    const { editor, el } = await setupEditor("<p>abcd[]</p>");

    patchWithCleanup(console, { warn: () => {} });

    // Collapsed formatting shortcuts (e.g. Ctrl+5) shouldn’t create a history
    // commit. The empty inline tag is temporary: auto-cleaned if unused. We want
    // to avoid having a phantom commit in the history.
    await press(["ctrl", "5"]);
    expect(getContent(el)).toBe(`<p>abcd[]</p>`);

    await insertText(editor, "A");
    expect(getContent(el)).toBe(`<p>abcd<s>A[]</s></p>`);

    undo(editor);
    expect(getContent(el)).toBe(`<p>abcd[]</p>`);
});

test.tags("desktop");
test("should not apply the style on the link itself because it can't be neutralized locally", async () => {
    const { el, editor } = await setupEditor(`<p><a href="test">[abc]</a></p>`);
    strikeThrough(editor);
    expect(getContent(el)).toBe(
        `<p>\ufeff<a href="test" class="o_link_in_selection"><s>\ufeff[abc]\ufeff</s></a>\ufeff</p>`
    );
    strikeThrough(editor);
    expect(getContent(el)).toBe(
        `<p>\ufeff<a href="test" class="o_link_in_selection">\ufeff[abc]\ufeff</a>\ufeff</p>`
    );
});
