import { setupHTMLBuilder } from "@html_builder/../tests/helpers";
import { expect, test, describe } from "@odoo/hoot";
import { contains } from "@web/../tests/web_test_helpers";
import { nodeSize } from "@html_editor/utils/position";
import { manuallyDispatchProgrammaticEvent, queryOne } from "@odoo/hoot-dom";

describe.current.tags("desktop");

test("selection should be were clicked, even when clicking away from popover", async () => {
    const { getEditor } = await setupHTMLBuilder(
        `<section><div class="container">
            Apply color <i id="here">here</i>, then select <i id="there">there<i>.
        </div></section>`
    );
    const editor = getEditor();
    const hereEl = queryOne(":iframe #here");
    const thereEl = queryOne(":iframe #there");
    editor.shared.selection.setSelection({
        anchorNode: hereEl,
        anchorOffset: 0,
        focusNode: hereEl,
        focusOffset: 1,
    });
    await contains(".o-select-color-foreground").click();
    await contains(".custom-tab").click();
    expect(".o_color_pick_area").toBeVisible();
    await contains(".o_color_pick_area").click();

    thereEl.addEventListener(
        "pointerdown",
        () => {
            // Simulate change of selection when clicking inside iframe
            editor.shared.selection.setSelection({
                anchorNode: thereEl,
                anchorOffset: 0,
                focusNode: thereEl,
                focusOffset: 1,
            });
        },
        { capture: true }
    );
    await contains(thereEl).click();
    const selection = thereEl.ownerDocument.getSelection();
    expect(selection.anchorNode.parentElement).toBe(thereEl);
    expect(selection.focusNode.parentElement).toBe(thereEl);
});

test("ctrl+a should select the whole column when it starts with a protected node", async () => {
    const { getEditor } = await setupHTMLBuilder(
        `<section><div class="container"><div class="col">
            <h2><span data-oe-protected="true" contenteditable="false">Dear</span>, hello</h2>
            <p id="first">first</p>
            <p id="last">last</p>
        </div></div></section>`
    );
    const editor = getEditor();
    const firstEl = queryOne(":iframe #first");
    const lastEl = queryOne(":iframe #last");
    editor.shared.selection.setSelection({
        anchorNode: firstEl.firstChild,
        anchorOffset: nodeSize(firstEl.firstChild),
    });
    await manuallyDispatchProgrammaticEvent(editor.editable, "keydown", {
        key: "a",
        ctrlKey: true,
    });
    const { startContainer, startOffset, endContainer, endOffset } =
        editor.shared.selection.getEditableSelection();
    expect(startContainer).toBe(queryOne(":iframe h2"));
    expect(startOffset).toBe(0);
    expect(endContainer).toBe(lastEl.firstChild);
    expect(endOffset).toBe(nodeSize(lastEl.firstChild));
});

test("ctrl+a should not put the selection inside a crossed uncrossable element", async () => {
    const { getEditor } = await setupHTMLBuilder(
        `<section><div class="container"><div class="col">
            <div class="o_not_editable">
                <i class="oi oi-filled" data-icon="star"></i>
            </div>
            <p>text</p>
        </div></div></section>`
    );
    const editor = getEditor();
    const textNode = queryOne(":iframe p").firstChild;
    editor.shared.selection.setSelection({ anchorNode: textNode, anchorOffset: 4 });
    await manuallyDispatchProgrammaticEvent(editor.editable, "keydown", {
        key: "a",
        ctrlKey: true,
    });
    const selection = editor.shared.selection.getEditableSelection();
    expect(selection.startContainer).toBe(textNode);
    expect(selection.startOffset).toBe(0);
    expect(selection.endContainer).toBe(textNode);
    expect(selection.endOffset).toBe(4);
});

test("ctrl+a should select the text of a non-editable element without editable ancestor", async () => {
    // Outside of the editable `#wrap`
    const { getEditor } = await setupHTMLBuilder("", {
        headerContent: `<div><span id="a">hello</span></div>`,
    });
    const editor = getEditor();
    const textNode = queryOne(":iframe #a").firstChild;
    editor.shared.selection.setSelection({ anchorNode: textNode, anchorOffset: 2 });
    await manuallyDispatchProgrammaticEvent(editor.editable, "keydown", {
        key: "a",
        ctrlKey: true,
    });
    expect(textNode.ownerDocument.getSelection().toString()).toBe("hello");
});
