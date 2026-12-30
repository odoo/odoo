import { after, before, describe, expect, test } from "@odoo/hoot";
import { defineStyle } from "@web/../tests/web_test_helpers";
import { setupEditor, testEditor } from "./_helpers/editor";
import { unformat } from "./_helpers/format";
import {
    deleteBackward,
    insertText,
    setColor,
    simulateArrowKeyPress,
} from "./_helpers/user_actions";
import { execCommand } from "./_helpers/userCommands";
import { getContent } from "./_helpers/selection";
import { animationFrame, press, tick } from "@odoo/hoot-dom";
import { QWebPlugin } from "@html_editor/others/qweb_plugin";
import { MAIN_PLUGINS } from "@html_editor/plugin_sets";
import { closestElement } from "@html_editor/utils/dom_traversal";
import { Plugin } from "../src/plugin";

const redToBlueGradient = "linear-gradient(rgb(255, 0, 0), rgb(0, 0, 255))";
const greenToBlueGradient = "linear-gradient(rgb(0, 255, 0), rgb(0, 0, 255))";

test("should apply a color to a slice of text in a span in a font", async () => {
    await testEditor({
        contentBefore: '<p>a<font class="a">b<span class="b">c[def]g</span>h</font>i</p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p>a<font class="a">b<span class="b">c<font style="color: rgb(255, 0, 0);">[def]</font>g</span>h</font>i</p>',
    });
});

test("should apply a color to the qweb tag (1)", async () => {
    await testEditor({
        contentBefore: `<div><p t-out="'Test'" contenteditable="false">[Test]</p></div>`,
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter: `<div>[<p t-out="'Test'" style="color: rgb(255, 0, 0);">Test</p>]</div>`,
        config: { Plugins: [...MAIN_PLUGINS, QWebPlugin] },
    });
});

test("should apply a color to the qweb tag (2)", async () => {
    await testEditor({
        contentBefore: `<div><p t-field="record.display_name" contenteditable="false">[Test]</p></div>`,
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter: `<div>[<p t-field="record.display_name" style="color: rgb(255, 0, 0);">Test</p>]</div>`,
        config: { Plugins: [...MAIN_PLUGINS, QWebPlugin] },
    });
});

test("should wrap a qweb `t` node in a `font` element", async () => {
    await testEditor({
        contentBefore: `<p>[<t t-out="'Test'">Test</t>]</p>`,
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter: `<p><font style="color: rgb(255, 0, 0);">[<t t-out="'Test'">Test</t></font>]</p>`,
        config: { Plugins: [...MAIN_PLUGINS, QWebPlugin] },
    });
});

test("should wrap a qweb `t` node and the text around it in a `font` element", async () => {
    await testEditor({
        contentBefore: `<p>[a<t t-out="'Test'">Test</t>b]</p>`,
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter: `<p><font style="color: rgb(255, 0, 0);">[a<t t-out="'Test'">Test</t>b]</font></p>`,
        config: { Plugins: [...MAIN_PLUGINS, QWebPlugin] },
    });
});

test("should apply a color to an inline qweb field", async () => {
    await testEditor({
        contentBefore: `<p>[<span t-field="record.display_name">Test</span>]</p>`,
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter: `<p>[<span t-field="record.display_name" style="color: rgb(255, 0, 0);">Test</span>]</p>`,
        config: { Plugins: [...MAIN_PLUGINS, QWebPlugin] },
    });
});

test("should apply a background color to an inline qweb field", async () => {
    await testEditor({
        contentBefore: `<p>[<span t-field="record.display_name">Test</span>]</p>`,
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter: `<p>[<span t-field="record.display_name" style="background-color: rgb(255, 0, 0);">Test</span>]</p>`,
        config: { Plugins: [...MAIN_PLUGINS, QWebPlugin] },
    });
});

test("should apply a background color to a slice of text in a span in a font", async () => {
    await testEditor({
        contentBefore: '<p>a<font class="a">b<span class="b">c[def]g</span>h</font>i</p>',
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter:
            '<p>a<font class="a">b<span class="b">c<font style="background-color: rgb(255, 0, 0);">[def]</font>g</span>h</font>i</p>',
    });
});

test("should get ready to type with a different color", async () => {
    const { el, editor } = await setupEditor("<p>ab[]cd</p>");
    await setColor("rgb(255, 0, 0)", "color")(editor);
    expect(getContent(el)).toBe("<p>ab[]cd</p>");
    await insertText(editor, "x");
    expect(getContent(el)).toBe('<p>ab<font style="color: rgb(255, 0, 0);">x[]</font>cd</p>');
});

test("should get ready to type with a different background color", async () => {
    const { el, editor } = await setupEditor("<p>ab[]cd</p>");
    await setColor("rgb(255, 0, 0)", "backgroundColor")(editor);
    expect(getContent(el)).toBe("<p>ab[]cd</p>");
    await insertText(editor, "x");
    expect(getContent(el)).toBe(
        '<p>ab<font style="background-color: rgb(255, 0, 0);">x[]</font>cd</p>'
    );
});

test("should get ready to type without color after removing format on a collapsed selection", async () => {
    const { el, editor } = await setupEditor(
        '<p>ab<font style="color: rgb(255, 0, 0);">cd[]ef</font>gh</p>'
    );
    execCommand(editor, "removeFormat");
    expect(getContent(el)).toBe('<p>ab<font style="color: rgb(255, 0, 0);">cd[]ef</font>gh</p>');
    await insertText(editor, "x");
    expect(getContent(el)).toBe(
        '<p>ab<font style="color: rgb(255, 0, 0);">cd</font>x[]<font style="color: rgb(255, 0, 0);">ef</font>gh</p>'
    );
});

test("should get ready to type without format after removing format on a collapsed selection", async () => {
    const { el, editor } = await setupEditor(
        '<p>ab<strong><font style="color: rgb(255, 0, 0);">cd[]ef</font></strong>gh</p>'
    );
    execCommand(editor, "removeFormat");
    expect(getContent(el)).toBe(
        '<p>ab<strong><font style="color: rgb(255, 0, 0);">cd[]ef</font></strong>gh</p>'
    );
    await insertText(editor, "x");
    expect(getContent(el)).toBe(
        '<p>ab<strong><font style="color: rgb(255, 0, 0);">cd</font></strong>x[]<strong><font style="color: rgb(255, 0, 0);">ef</font></strong>gh</p>'
    );
});

test("should get ready to type without color after removing format when cursor is at the end of block", async () => {
    const { el, editor } = await setupEditor(
        '<p><font style="color: rgb(255, 0, 0);">abc[]</font></p>'
    );
    execCommand(editor, "removeFormat");
    expect(getContent(el)).toBe('<p><font style="color: rgb(255, 0, 0);">abc[]</font></p>');
    await insertText(editor, "x");
    expect(getContent(el)).toBe('<p><font style="color: rgb(255, 0, 0);">abc</font>x[]</p>');
});

test("should get ready to type without color and background color after removing format on a collapsed selection", async () => {
    const { el, editor } = await setupEditor(
        '<p>ab<font style="color: rgb(255, 0, 0); background-color: rgb(0, 255, 0);">cd[]ef</font>gh</p>'
    );
    execCommand(editor, "removeFormat");
    expect(getContent(el)).toBe(
        '<p>ab<font style="color: rgb(255, 0, 0); background-color: rgb(0, 255, 0);">cd[]ef</font>gh</p>'
    );
    await insertText(editor, "x");
    expect(getContent(el)).toBe(
        '<p>ab<font style="color: rgb(255, 0, 0); background-color: rgb(0, 255, 0);">cd</font>x[]<font style="color: rgb(255, 0, 0); background-color: rgb(0, 255, 0);">ef</font>gh</p>'
    );
});

test("should get ready to type without color after removing format on empty colored paragraph", async () => {
    const { el, editor } = await setupEditor(
        '<p><font style="color: rgb(255, 0, 0);">a[]</font></p>'
    );
    deleteBackward(editor);
    expect(getContent(el)).toBe(
        `<p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>`
    );
    execCommand(editor, "removeFormat");
    await insertText(editor, "x");
    expect(getContent(el)).toBe("<p>x[]</p>");
});

test("should get ready to type without color after removing format on empty background colored paragraph", async () => {
    const { el, editor } = await setupEditor(
        '<p><font style="background-color: rgb(255, 0, 0);">a[]</font></p>'
    );
    deleteBackward(editor);
    expect(getContent(el)).toBe(
        `<p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>`
    );
    execCommand(editor, "removeFormat");
    await insertText(editor, "x");
    expect(getContent(el)).toBe("<p>x[]</p>");
});

test("should get ready to type without color after removing format on empty colored and background colored paragraph", async () => {
    const { el, editor } = await setupEditor(
        '<p><font style="color: rgb(255, 0, 0); background-color: rgb(229, 255, 0);">a[]</font></p>'
    );
    deleteBackward(editor);
    expect(getContent(el)).toBe(
        `<p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>`
    );
    execCommand(editor, "removeFormat");
    await insertText(editor, "x");
    expect(getContent(el)).toBe("<p>x[]</p>");
});

test("removeFormat should not remove color when typing after a cursor movement (2)", async () => {
    const { el, editor } = await setupEditor(
        '<p><font style="color: rgb(255, 0, 0);">a[]b</font></p>'
    );
    setColor("rgb(0, 0, 255)", "color")(editor);
    execCommand(editor, "removeFormat");
    await simulateArrowKeyPress(editor, "ArrowRight");
    await tick();
    await insertText(editor, "x");
    expect(getContent(el)).toBe('<p><font style="color: rgb(255, 0, 0);">abx[]</font></p>');
});

test("removeFormat should not remove color when typing after a cursor movement", async () => {
    const { el, editor } = await setupEditor(
        '<p><font style="color: rgb(255, 0, 0);">a[]b</font></p>'
    );
    execCommand(editor, "removeFormat");
    await simulateArrowKeyPress(editor, "ArrowRight");
    await tick();
    await insertText(editor, "x");
    expect(getContent(el)).toBe('<p><font style="color: rgb(255, 0, 0);">abx[]</font></p>');
});

test("reset caret color to default when format is removed with a collapsed cursor", async () => {
    defineStyle(`
        :root {
            --body-color: rgb(0, 0, 0);
        }
    `);
    const { editor } = await setupEditor('<p><font style="color: rgb(255, 0, 0);">a[]b</font></p>');
    execCommand(editor, "removeFormat");
    let selection = editor.shared.selection.getEditableSelection();
    expect(closestElement(selection.anchorNode)).toHaveStyle("caret-color: rgb(0, 0, 0)");
    await simulateArrowKeyPress(editor, "ArrowRight");
    await tick(); // Selection change

    selection = editor.shared.selection.getEditableSelection();
    expect(closestElement(selection.anchorNode)).toHaveStyle("caret-color: rgb(255, 0, 0)");
});

test("caret color should be preserved when deleting a colored text", async () => {
    const { editor, el } = await setupEditor(
        '<p><font style="color: rgb(255, 0, 0);">ab[]</font></p>'
    );
    deleteBackward(editor);
    deleteBackward(editor);
    expect(getContent(el)).toBe(
        `<p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>`
    );
    let selection = editor.shared.selection.getEditableSelection();
    expect(closestElement(selection.anchorNode)).toHaveStyle("caret-color: rgb(255, 0, 0)");
    await insertText(editor, "x");

    selection = editor.shared.selection.getEditableSelection();
    expect(getContent(el)).toBe('<p><font style="color: rgb(255, 0, 0);">x[]</font></p>');
    expect(closestElement(selection.anchorNode)).toHaveStyle("caret-color: rgb(255, 0, 0)");
});

test("caret color should be preserved when deleting a colored text (2)", async () => {
    const { editor, el } = await setupEditor(
        '<p><font style="color: rgb(255, 0, 0);">ab</font><font style="color: rgb(255, 255, 0);">cd[]</font></p>'
    );
    deleteBackward(editor);
    deleteBackward(editor);
    expect(getContent(el)).toBe('<p><font style="color: rgb(255, 0, 0);">ab</font>[]</p>');
    let selection = editor.shared.selection.getEditableSelection();
    expect(closestElement(selection.anchorNode)).toHaveStyle("caret-color: rgb(255, 255, 0)");
    await insertText(editor, "x");

    selection = editor.shared.selection.getEditableSelection();
    expect(getContent(el)).toBe(
        '<p><font style="color: rgb(255, 0, 0);">ab</font><font style="color: rgb(255, 255, 0);">x[]</font></p>'
    );
    expect(closestElement(selection.anchorNode)).toHaveStyle("caret-color: rgb(255, 255, 0)");
});

test("caret color should be set to normal when remove format", async () => {
    defineStyle(`
        :root {
            --body-color: rgb(0, 0, 0);
        }
    `);
    const { editor, el } = await setupEditor(
        '<p><font style="color: rgb(255, 0, 0);">ab[]</font></p>'
    );
    deleteBackward(editor);
    deleteBackward(editor);
    expect(getContent(el)).toBe(
        `<p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>`
    );
    let selection = editor.shared.selection.getEditableSelection();
    expect(closestElement(selection.anchorNode)).toHaveStyle("caret-color: rgb(255, 0, 0)");
    execCommand(editor, "removeFormat");

    selection = editor.shared.selection.getEditableSelection();
    expect(closestElement(selection.anchorNode)).toHaveStyle("caret-color: rgb(0, 0, 0)");
});

test("caret color should be preserved when deleting a text colored with a class", async () => {
    defineStyle(`
        :root {
            --o-color-1: rgb(113, 75, 103);
        }
    `);
    const { editor, el } = await setupEditor('<p><font class="text-o-color-1">ab[]</font></p>');
    deleteBackward(editor);
    deleteBackward(editor);
    let selection = editor.shared.selection.getEditableSelection();
    expect(closestElement(selection.anchorNode)).toHaveStyle(`caret-color: rgb(113, 75, 103)`);
    await insertText(editor, "x");

    selection = editor.shared.selection.getEditableSelection();
    expect(getContent(el)).toBe('<p><font class="text-o-color-1">x[]</font></p>');
    expect(closestElement(selection.anchorNode)).toHaveStyle(`caret-color: rgb(113, 75, 103)`);
});

test("collapsed remove-format defers color removal when the color is on an ancestor", async () => {
    const { el, editor } = await setupEditor(
        '<p><font style="color: rgb(255, 0, 0);"><strong>ab[]cd</strong></font></p>'
    );
    execCommand(editor, "removeFormat");
    await insertText(editor, "x");
    expect(getContent(el)).toBe(
        `<p><font style="color: rgb(255, 0, 0);"><strong>ab</strong></font>x[]<font style="color: rgb(255, 0, 0);"><strong>cd</strong></font></p>`
    );
});

test("should not wrap br in font tag in non-empty block", async () => {
    await testEditor({
        contentBefore: "<p>[abc<br>def]</p>",
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p><font style="color: rgb(255, 0, 0);">[abc</font><br><font style="color: rgb(255, 0, 0);">def]</font></p>',
    });
});

test("should apply a color on empty selection", async () => {
    await testEditor({
        contentBefore: "<p>[<br></p><p><br></p><p>]<br></p>",
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfterEdit:
            '<p><font style="color: rgb(255, 0, 0);">[<br></font></p>' +
            '<p><font style="color: rgb(255, 0, 0);"><br></font></p>' +
            '<p><font style="color: rgb(255, 0, 0);">]<br></font></p>',
        contentAfter:
            '<p><font style="color: rgb(255, 0, 0);">[<br></font></p>' +
            '<p><font style="color: rgb(255, 0, 0);"><br></font></p>' +
            '<p><font style="color: rgb(255, 0, 0);">]<br></font></p>',
    });
});

test("should apply a background color on empty selection", async () => {
    await testEditor({
        contentBefore: "<p>[<br></p><p><br></p><p>]<br></p>",
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfterEdit:
            '<p><font style="background-color: rgb(255, 0, 0);">[<br></font></p>' +
            '<p><font style="background-color: rgb(255, 0, 0);"><br></font></p>' +
            '<p><font style="background-color: rgb(255, 0, 0);">]<br></font></p>',
        contentAfter:
            '<p><font style="background-color: rgb(255, 0, 0);">[<br></font></p>' +
            '<p><font style="background-color: rgb(255, 0, 0);"><br></font></p>' +
            '<p><font style="background-color: rgb(255, 0, 0);">]<br></font></p>',
    });
});

test("should not merge line on background color change", async () => {
    await testEditor({
        contentBefore: "<p><strong>[abcd</strong><br><strong>efghi]</strong></p>",
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter:
            '<p><font style="background-color: rgb(255, 0, 0);"><strong>[abcd</strong></font><br>' +
            '<font style="background-color: rgb(255, 0, 0);"><strong>efghi]</strong></font></p>',
    });
});

test("should not merge line on color change", async () => {
    await testEditor({
        contentBefore: "<p><strong>[abcd</strong><br><strong>efghi]</strong></p>",
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p><font style="color: rgb(255, 0, 0);"><strong>[abcd</strong></font><br>' +
            '<font style="color: rgb(255, 0, 0);"><strong>efghi]</strong></font></p>',
    });
});

test("should not apply color on an uneditable element", async () => {
    await testEditor({
        contentBefore: '<p>[a</p><p contenteditable="false">b</p><p>c]</p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter: unformat(`
                <p><font style="color: rgb(255, 0, 0);">[a</font></p>
                <p contenteditable="false">b</p>
                <p><font style="color: rgb(255, 0, 0);">c]</font></p>
            `),
    });
});

test("should apply color with default text color on block when applying background color", async () => {
    const defaultTextColor = "color: rgb(1, 10, 100);";
    const styleContent = `* {${defaultTextColor}}`;
    await testEditor({
        contentBefore: unformat(`
                <table><tbody>
                    <tr><td class="o_selected_td">[ab</td></tr>
                    <tr><td class="o_selected_td">cd]</td></tr>
                </tbody></table>
            `),
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter: unformat(`
                <table><tbody>
                    <tr><td style="background-color: rgb(255, 0, 0); ${defaultTextColor}">[ab</td></tr>
                    <tr><td style="background-color: rgb(255, 0, 0); ${defaultTextColor}">cd]</td></tr>
                </tbody></table>
            `),
        styleContent,
    });
});

test("should remove color from block when removing background color", async () => {
    const defaultTextColor = "color: rgb(1, 10, 100);";
    const styleContent = `* {${defaultTextColor}}`;
    await testEditor({
        contentBefore: unformat(`
            <table><tbody>
                <tr><td style="background-color: rgb(255, 0, 0); ${defaultTextColor}">[ab</td></tr>
                <tr><td style="background-color: rgb(255, 0, 0); ${defaultTextColor}">cd]</td></tr>
            </tbody></table>
        `),
        stepFunction: setColor("", "backgroundColor"),
        contentAfter: unformat(`
            <table><tbody>
                <tr><td>[ab</td></tr>
                <tr><td>cd]</td></tr>
            </tbody></table>
        `),
        styleContent,
    });
});

test("should not apply background color on an uneditable selected cell in a table", async () => {
    const defaultTextColor = "color: rgb(1, 10, 100);";
    const styleContent = `* {${defaultTextColor};}`;
    await testEditor({
        contentBefore: unformat(`
                <table><tbody>
                    <tr><td class="o_selected_td">[ab</td></tr>
                    <tr><td contenteditable="false" class="o_selected_td">cd</td></tr>
                    <tr><td class="o_selected_td">ef]</td></tr>
                </tbody></table>
            `),
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter: unformat(`
                <table><tbody>
                    <tr><td style="background-color: rgb(255, 0, 0); ${defaultTextColor}">[ab</td></tr>
                    <tr><td contenteditable="false">cd</td></tr>
                    <tr><td style="background-color: rgb(255, 0, 0); ${defaultTextColor}">ef]</td></tr>
                </tbody></table>
            `),
        styleContent,
    });
});

test("should not apply font tag to t nodes (protects if else nodes separation)", async () => {
    await testEditor({
        contentBefore: unformat(`[
            <p>
                <t t-if="object.partner_id.parent_id">
                   <t t-out="object.partner_id.parent_id.name or ''">Azure Interior</t>
                </t>
                <t t-else="">
                    <t t-out="object.partner_id.name or ''">Brandon Freeman</t>
                </t>
            </p>
        ]`),
        stepFunction: setColor("red", "color"),
        contentAfter: unformat(`[
            <p>
                <font style="color: red;">
                    <t t-if="object.partner_id.parent_id">
                        <t t-out="object.partner_id.parent_id.name or ''">
                            Azure Interior
                        </t>
                    </t>
                    <t t-else="">
                        <t t-out="object.partner_id.name or ''">
                            Brandon Freeman
                        </t>
                    </t>
                </font>
            </p>
        ]`),
        config: { includePlugins: [QWebPlugin] },
    });
});

test("should remove font tag after removing font color (1)", async () => {
    await testEditor({
        contentBefore: '<p><font style="color: rgb(255, 0, 0);">[abcabc]</font></p>',
        stepFunction: setColor("", "color"),
        contentAfter: "<p>[abcabc]</p>",
    });
});

test("should remove font tag after removing font color (2)", async () => {
    await testEditor({
        contentBefore: '<p><font class="text-400">[abcabc]</font></p>',
        stepFunction: setColor("", "color"),
        contentAfter: "<p>[abcabc]</p>",
    });
});

test("should remove font tag after removing background color applied as style (1)", async () => {
    await testEditor({
        contentBefore: '<p><font style="background-color: rgb(255, 0, 0);">[abcabc]</font></p>',
        stepFunction: setColor("", "backgroundColor"),
        contentAfter: "<p>[abcabc]</p>",
    });
});

test("should remove font tag after removing background color applied as style (2)", async () => {
    await testEditor({
        contentBefore: '<p><font class="bg-200">[abcabc]</font></p>',
        stepFunction: setColor("", "backgroundColor"),
        contentAfter: "<p>[abcabc]</p>",
    });
});

test("should remove font tag if font-color and background-color both are removed one by one (1)", async () => {
    await testEditor({
        contentBefore: '<p><font style="color: rgb(255, 0, 0);" class="bg-200">[abcabc]</font></p>',
        stepFunction: (editor) => {
            setColor("", "backgroundColor")(editor);
            setColor("", "color")(editor);
        },
        contentAfter: "<p>[abcabc]</p>",
    });
});

test("should remove font tag if font-color and background-color both are removed one by one (2)", async () => {
    await testEditor({
        contentBefore:
            '<p><font style="background-color: rgb(255, 0, 0);" class="text-900">[abcabc]</font></p>',
        stepFunction: (editor) => {
            setColor("", "color")(editor);
            setColor("", "backgroundColor")(editor);
        },
        contentAfter: "<p>[abcabc]</p>",
    });
});

test("should preserve color tag when removing font color if it has other styles", async () => {
    await testEditor({
        contentBefore:
            '<p><span style="font-size: 36px; color: rgb(255, 0, 0);">[abcabc]</span></p>',
        stepFunction: setColor("", "color"),
        contentAfter: '<p><span style="font-size: 36px;">[abcabc]</span></p>',
    });
});

test("should apply a color to a slice of text containing a span", async () => {
    await testEditor({
        contentBefore: '<p>a[b<span class="a">c</span>d]e</p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p>a<font style="color: rgb(255, 0, 0);">[b<span class="a">c</span>d]</font>e</p>',
    });
});

test("should apply background color to a list of 3 items with font size", async () => {
    await testEditor({
        contentBefore:
            "<ul>" +
            "<li>" +
            '<span style="font-size: 36px;">' +
            "[abc" +
            "</span>" +
            "</li>" +
            "<li>" +
            '<span style="font-size: 36px;">' +
            "bcd" +
            "</span>" +
            "</li>" +
            "<li>" +
            '<span style="font-size: 36px;">' +
            "cde]" +
            "</span>" +
            "</li>" +
            "</ul>",
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),

        contentAfter:
            "<ul>" +
            "<li>" +
            '<span style="font-size: 36px;">' +
            '<font style="background-color: rgb(255, 0, 0);">' +
            "[abc" +
            "</font>" +
            "</span>" +
            "</li>" +
            "<li>" +
            '<span style="font-size: 36px;">' +
            '<font style="background-color: rgb(255, 0, 0);">' +
            "bcd" +
            "</font>" +
            "</span>" +
            "</li>" +
            "<li>" +
            '<span style="font-size: 36px;">' +
            '<font style="background-color: rgb(255, 0, 0);">' +
            "cde]" +
            "</font>" +
            "</span>" +
            "</li>" +
            "</ul>",
    });
});

test("should apply background color to a list of 3 links", async () => {
    await testEditor({
        contentBefore:
            "<ul>" +
            "<li>" +
            '<a href="#">' +
            "[abc" +
            "</a>" +
            "</li>" +
            "<li>" +
            '<a href="#">' +
            "bcd" +
            "</a>" +
            "</li>" +
            "<li>" +
            '<a href="#">' +
            "cde]" +
            "</a>" +
            "</li>" +
            "</ul>",
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter:
            "<ul>" +
            "<li>" +
            '<a href="#">' +
            '<font style="background-color: rgb(255, 0, 0);">' +
            "[abc" +
            "</font>" +
            "</a>" +
            "</li>" +
            "<li>" +
            '<a href="#">' +
            '<font style="background-color: rgb(255, 0, 0);">' +
            "bcd" +
            "</font>" +
            "</a>" +
            "</li>" +
            "<li>" +
            '<a href="#">' +
            '<font style="background-color: rgb(255, 0, 0);">' +
            "cde]" +
            "</font>" +
            "</a>" +
            "</li>" +
            "</ul>",
    });
});

test("should distribute color to texts and to button separately", async () => {
    await testEditor({
        contentBefore: '<p>a[b<a href="#" class="btn">c</a>d]e</p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p>a<font style="color: rgb(255, 0, 0);">[b</font>' +
            '<a href="#" class="btn"><font style="color: rgb(255, 0, 0);">c</font></a>' +
            '<font style="color: rgb(255, 0, 0);">d]</font>e</p>',
    });
});

test("should apply text color whithout interrupting gradient background color on selected text", async () => {
    await testEditor({
        contentBefore:
            '<p><font style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab[ca]bc</font></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p><font style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab<font style="color: rgb(255, 0, 0);">[ca]</font>bc</font></p>',
    });
});
test("should apply text color whithout interrupting gradient background color on fully selected gradient", async () => {
    await testEditor({
        contentBefore:
            '<p><font style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">[abcde]</font></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p><font style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);"><font style="color: rgb(255, 0, 0);">[abcde]</font></font></p>',
    });
});
test("should apply background color whithout interrupting gradient text color on selected text", async () => {
    await testEditor({
        contentBefore:
            '<p><font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab[ca]bc</font></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter:
            '<p><font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab<font style="background-color: rgb(255, 0, 0);">[ca]</font>bc</font></p>',
    });
});
test("should apply background color whithout interrupting gradient text color on fully selected gradient", async () => {
    await testEditor({
        contentBefore:
            '<p><font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">[abcde]</font></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter:
            '<p><font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);"><font style="background-color: rgb(255, 0, 0);">[abcde]</font></font></p>',
    });
});
test("should apply background color whithout interrupting gradient background color on selected text", async () => {
    await testEditor({
        contentBefore:
            '<p><font style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab[ca]bc</font></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter:
            '<p><font style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab<font style="background-color: rgb(255, 0, 0);">[ca]</font>bc</font></p>',
    });
});
test("should apply text color whithout interrupting gradient text color on selected text", async () => {
    await testEditor({
        contentBefore:
            '<p><font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab[ca]bc</font></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p><font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab<font style="-webkit-text-fill-color: rgb(255, 0, 0); color: rgb(255, 0, 0);">[ca]</font>bc</font></p>',
    });
});
test("should break gradient color on selected text", async () => {
    await testEditor({
        contentBefore:
            '<p><font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab[ca]bc</font></p>',
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "backgroundColor"
        ),
        contentAfter:
            '<p><font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab</font>' +
            '<font style="background-color: transparent; background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[ca]</font>' +
            '<font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">bc</font></p>',
    });
});
test("should apply gradient color when a when background color is applied on span", async () => {
    await testEditor({
        contentBefore: '<p><span style="background-color: rgb(255, 0, 0)">ab[ca]bc</span></p>',
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "color"
        ),
        contentAfter:
            '<p><span style="background-color: rgb(255, 0, 0)">ab<font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[ca]</font>bc</span></p>',
    });
});
test("should apply a gradient color to a slice of text in a span", async () => {
    await testEditor({
        contentBefore: '<p><span class="a">ab[ca]bc</span></p>',
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "color"
        ),
        contentAfter:
            '<p><span class="a">ab<font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[ca]</font>bc</span></p>',
    });
});
test("should applied background color to slice of text in a span without interrupting gradient background color", async () => {
    await testEditor({
        contentBefore:
            '<p><font style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);"><span class="a">ab[ca]bc</span></font></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter:
            '<p><font style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);"><span class="a">ab<font style="background-color: rgb(255, 0, 0);">[ca]</font>bc</span></font></p>',
    });
});
test("should not break a gradient and apply gradient background color to a slice of text within a span", async () => {
    await testEditor({
        contentBefore:
            '<p><font style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);"><span class="a">ab<font style="background-color: rgb(255, 0, 0);">[ca]</font>bc</span></font></p>',
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "color"
        ),
        contentAfter:
            '<p><font style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);"><span class="a">ab<font style="background-color: rgb(255, 0, 0);"><font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[ca]</font></font>bc</span></font></p>',
    });
});
test("should apply gradient color on selected text", async () => {
    await testEditor({
        contentBefore: '<div style="background-image:none"><p>[ab<strong>cd</strong>ef]</p></div>',
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "backgroundColor"
        ),
        contentAfter:
            '<div style="background-image:none"><p><font style="background-color: transparent; background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[ab<strong>cd</strong>ef]</font></p></div>',
    });
});
test("should apply gradient text color on selected text", async () => {
    await testEditor({
        contentBefore: '<div style="background-image:none"><p>[ab<strong>cd</strong>ef]</p></div>',
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "color"
        ),
        contentAfter:
            '<div style="background-image:none"><p><font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[ab<strong>cd</strong>ef]</font></p></div>',
    });
});
test("should remove text gradient and apply new text color if gradient is fully selected (1)", async () => {
    await testEditor({
        contentBefore:
            '<p><font style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);" class="text-gradient">[abcd]</font></p>',
        stepFunction: setColor("#ff0000", "color"),
        contentAfter: '<p><font style="color: rgb(255, 0, 0);">[abcd]</font></p>',
    });
});
test("should remove text gradient and apply new text color if gradient is fully selected (2)", async () => {
    await testEditor({
        contentBefore:
            '<p><font style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);" class="text-gradient">[abcd]</font></p>',
        stepFunction: setColor("text-o-color-1", "color"),
        contentAfter: '<p><font class="text-o-color-1">[abcd]</font></p>',
    });
});
test("should remove background gradient and apply new background color if gradient is fully selected", async () => {
    await testEditor({
        contentBefore:
            '<p><font style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[abcd]</font></p>',
        stepFunction: setColor("#ff0000", "backgroundColor"),
        contentAfter: '<p><font style="background-color: rgb(255, 0, 0);">[abcd]</font></p>',
    });
});
test("should merge adjacent font with the same text color when mutations common root is <font>", async () => {
    // This test should not execute clean for save as the bug will no longer exists
    const { el, editor } = await setupEditor(
        '<p><font style="color: rgb(255, 0, 0);">first </font><font style="color: rgb(0, 255, 0);">[second]</font></p>'
    );
    await setColor("rgb(255, 0, 0)", "color")(editor);
    const expected = '<p><font style="color: rgb(255, 0, 0);">first [second]</font></p>';
    expect(getContent(el)).toBe(expected);
});

test("should keep font element on top of underline/strike (1)", async () => {
    await testEditor({
        contentBefore: "<p><u>[abc]</u></p>",
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "color"
        ),
        contentAfter:
            '<p><font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);"><u>[abc]</u></font></p>',
    });
});

test("should keep font element on top of underline/strike (2)", async () => {
    await testEditor({
        contentBefore: "<p><u><s>[abc]</s></u></p>",
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "color"
        ),
        contentAfter:
            '<p><font class="text-gradient" style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);"><u><s>[abc]</s></u></font></p>',
    });
});

test("should keep font element on top of underline/strike (3)", async () => {
    await testEditor({
        contentBefore: "<p><u><s>[a]bc</s></u></p>",
        stepFunction: setColor("red", "color"),
        contentAfter: '<p><font style="color: red;"><u><s>[a]</s></u></font><u><s>bc</s></u></p>',
    });
});

test("should keep font element on top of underline/strike (4)", async () => {
    await testEditor({
        contentBefore: "<p><u><s><a>[a]</a>bc</s></u></p>",
        stepFunction: setColor("red", "color"),
        contentAfter:
            '<p><font style="color: red;"><u><s><a>[a]</a></s></u></font><u><s>bc</s></u></p>',
    });
});

test("should keep font element on top of underline/strike (5)", async () => {
    await testEditor({
        contentBefore: "<p><u><a><s>[a]bc</s></a></u></p>",
        stepFunction: setColor("red", "color"),
        contentAfter:
            '<p><a><font style="color: red;"><u><s>[a]</s></u></font><u><s>bc</s></u></a></p>',
    });
});

test("should keep font element on top of underline/strike (6)", async () => {
    await testEditor({
        contentBefore: "<p><s><u><a>a[b</a></u></s>c]</p>",
        stepFunction: setColor("red", "color"),
        contentAfter:
            '<p><a><s><u>a</u></s><font style="color: red;"><s><u>[b</u></s></font></a><font style="color: red;">c]</font></p>',
    });
});

test("should keep font element on top of underline/strike (7)", async () => {
    await testEditor({
        contentBefore: "<p><s><u><a>[ab</a></u>c]d</s></p>",
        stepFunction: setColor("red", "color"),
        contentAfter:
            '<p><a><font style="color: red;"><s><u>[ab</u></s></font></a><font style="color: red;"><s>c]</s></font><s>d</s></p>',
    });
});

test("should keep font element on top of underline/strike (8)", async () => {
    await testEditor({
        contentBefore: unformat(`
                <p>
                    <s>a
                        <span class="oe_unbreakable">b
                            <u>c
                                <span class="oe_unbreakable">[d]</span>
                            </u>e
                        </span>
                    </s>
                </p>
        `),
        stepFunction: setColor("red", "color"),
        contentAfter: unformat(`
            <p>
                <s>a</s>
                <span class="oe_unbreakable">
                    <s>b<u>c</u></s>
                    <font style="color: red;"><s><u><span class="oe_unbreakable">[d]</span></u></s></font>
                    <s>e</s>
                </span>
            </p>
        `),
    });
});

test("should keep font element on top of underline/strike (9)", async () => {
    await testEditor({
        contentBefore: unformat(`
                <p>
                    <s>a
                        <span class="oe_unbreakable">b
                            <u>[c]
                                <span class="oe_unbreakable">d</span>
                            </u>e
                        </span>
                    </s>
                </p>
        `),
        stepFunction: setColor("red", "color"),
        contentAfter: unformat(`
            <p>
                <s>a</s>
                <span class="oe_unbreakable">
                    <s>b</s>
                    <font style="color: red;"><s><u>[c]</u></s></font>
                    <s>
                        <u>
                            <span class="oe_unbreakable">d</span>
                        </u>
                    e</s>
                </span>
            </p>
        `),
    });
});

test("should keep font element on top of underline/strike (10)", async () => {
    await testEditor({
        contentBefore: unformat(`
                <p>
                    <s>a
                        <span class="oe_unbreakable">b
                            <u>[c
                                <span class="oe_unbreakable">d</span>
                            </u>e]
                        </span>
                    </s>
                </p>
        `),
        stepFunction: setColor("red", "color"),
        contentAfter: unformat(`
            <p>
                <s>a</s>
                <span class="oe_unbreakable">
                    <s>b</s>
                    <font style="color: red;">
                        <s>
                            <u>[c
                                <span class="oe_unbreakable">d</span>
                            </u>e]
                        </s>
                    </font>
                </span>
            </p>
        `),
    });
});

test("should keep font element on top of underline/strike (11)", async () => {
    await testEditor({
        contentBefore: unformat(`
                <p>
                    <u>a
                        <span class="oe_unbreakable">[b]</span>
                    c</u>
                </p>
        `),
        stepFunction: setColor("red", "color"),
        contentAfter: unformat(`
            <p>
                <u>a</u>
                <font style="color: red;">
                    <u>
                        <span class="oe_unbreakable">[b]</span>
                    </u>
                </font>
                <u>c</u>
            </p>
        `),
    });
});

test("should keep font element on top of underline/strike (12)", async () => {
    await testEditor({
        contentBefore: unformat(`
                <p>
                    <s>
                        <span class="oe_unbreakable">a</span>
                        [b]
                    </s>
                </p>
        `),
        stepFunction: setColor("red", "color"),
        contentAfter: unformat(`
            <p>
                <s><span class="oe_unbreakable">a</span></s>
                <font style="color: red;"><s>[b]</s></font>
            </p>
        `),
    });
});

test("should keep font element on top of underline/strike (13)", async () => {
    await testEditor({
        contentBefore: unformat(`
                <p>
                    <s>a
                        <span>
                            <span class="oe_unbreakable">[b]</span>
                        </span>
                    c</s>
                </p>
        `),
        stepFunction: setColor("red", "color"),
        contentAfter: unformat(`
            <p>
                <s>a</s>
                <font style="color: red;">
                    <s>
                        <span>
                            <span class="oe_unbreakable">[b]</span>
                        </span>
                    </s>
                </font>
                <s>c</s>
            </p>
        `),
    });
});

test("should keep font element on top of underline/strike (14)", async () => {
    await testEditor({
        contentBefore: unformat(`
                <p>
                    <s>[a
                        <span class="oe_unbreakable">b</span>
                    c]</s>
                </p>
        `),
        stepFunction: setColor("red", "color"),
        contentAfter: unformat(`
            <p>
                <font style="color: red;">
                    <s>[a
                        <span class="oe_unbreakable">b</span>
                    c]</s>
                </font>
            </p>
        `),
    });
});

test("should keep font element on top of underline/strike (15)", async () => {
    await testEditor({
        contentBefore: unformat(`
                <p>
                    <s>a
                        <span class="oe_unbreakable">[b]</span>
                    c</s>
                </p>
        `),
        stepFunction: setColor("red", "backgroundColor"),
        contentAfter: unformat(`
            <p>
                <s>a</s>
                <font style="background-color: red;"><s><span class="oe_unbreakable">[b]</span></s></font>
                <s>c</s>
            </p>
        `),
    });
});

test("should not apply color on an invisible text node", async () => {
    await testEditor({
        contentBefore: `
            <p>[a</p>
            <p>c]</p>
        `,
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter: `
            <p><font style="color: rgb(255, 0, 0);">[a</font></p>
            <p><font style="color: rgb(255, 0, 0);">c]</font></p>
        `,
    });
});

describe("colorElement", () => {
    test("should apply o_cc1 class to the element when a color wasn't defined", async () => {
        await testEditor({
            contentBefore: "<div>a</div>",
            stepFunction: (editor) => {
                editor.shared.color.colorElement(
                    editor.editable.firstChild,
                    "o_cc1",
                    "backgroundColor"
                );
            },
            contentAfter: '<div class="o_cc o_cc1">a</div>',
        });
    });
    describe("when a color was defined", () => {
        test("should apply o_cc1 class to the element and remove the background color when a color #ff0000 was defined", async () => {
            await testEditor({
                contentBefore: `<div style="background-color: #ff0000;">a</div>`,
                stepFunction: (editor) => {
                    editor.shared.color.colorElement(
                        editor.editable.firstChild,
                        "o_cc1",
                        "backgroundColor"
                    );
                },
                contentAfter: '<div class="o_cc o_cc1">a</div>',
            });
        });
        test("should apply o_cc1 class to the element when a color bg-900 was defined", async () => {
            await testEditor({
                contentBefore: `<div class="bg-900">a</div>`,
                stepFunction: (editor) => {
                    editor.shared.color.colorElement(
                        editor.editable.firstChild,
                        "o_cc1",
                        "backgroundColor"
                    );
                },
                contentAfter: '<div class="o_cc o_cc1">a</div>',
            });
        });
        test("should apply o_cc1 class to the element and remove gradient when a color gradient was defined", async () => {
            await testEditor({
                contentBefore: `<div style="background-image: ${greenToBlueGradient};">a</div>`,
                stepFunction: (editor) => {
                    editor.shared.color.colorElement(
                        editor.editable.firstChild,
                        "o_cc1",
                        "backgroundColor"
                    );
                },
                contentAfter: `<div class="o_cc o_cc1">a</div>`,
            });
        });
    });

    test("should keep o_cc1 when adding a color", async () => {
        await testEditor({
            contentBefore: `<div class="o_cc o_cc1">a</div>`,
            stepFunction: (editor) => {
                editor.shared.color.colorElement(
                    editor.editable.firstChild,
                    "rgb(255, 0, 0)",
                    "backgroundColor"
                );
            },
            contentAfter:
                '<div class="o_cc o_cc1" style="background-color: rgb(255, 0, 0);">a</div>',
        });
    });

    test("should keep the background image when applying a gradient", async () => {
        await testEditor({
            contentBefore: `<div style='background-image: url("https://example.com/image.png");'>a</div>`,
            stepFunction: (editor) => {
                editor.shared.color.colorElement(
                    editor.editable.firstChild,
                    greenToBlueGradient,
                    "backgroundColor"
                );
            },
            contentAfter: `<div style='background-image: url("https://example.com/image.png"), ${greenToBlueGradient}; background-color: transparent;'>a</div>`,
        });
    });
    test("should keep the background image when switching o_cc class", async () => {
        await testEditor({
            contentBefore: `<div style='background-image: url("https://example.com/image.png");'>a</div>`,
            stepFunction: (editor) => {
                editor.shared.color.colorElement(
                    editor.editable.firstChild,
                    "o_cc2",
                    "backgroundColor"
                );
                editor.shared.color.colorElement(
                    editor.editable.firstChild,
                    "o_cc1",
                    "backgroundColor"
                );
            },
            contentAfter: `<div class="o_cc o_cc1" style='background-image: url("https://example.com/image.png");'>a</div>`,
        });
    });
    test("should not keep custom gradient when switching o_cc class", async () => {
        await testEditor({
            contentBefore: `<div class="">a</div>`,
            stepFunction: (editor) => {
                editor.shared.color.colorElement(
                    editor.editable.firstChild,
                    "o_cc1",
                    "backgroundColor"
                );
                editor.shared.color.colorElement(
                    editor.editable.firstChild,
                    greenToBlueGradient,
                    "backgroundColor"
                );
                editor.shared.color.colorElement(
                    editor.editable.firstChild,
                    "o_cc2",
                    "backgroundColor"
                );
            },
            contentAfter: `<div class="o_cc o_cc2">a</div>`,
        });
    });

    describe("with o_cc1 gradient defined", () => {
        before(() => {
            const styleElement = document.createElement("style");
            styleElement.id = "temp-test-style";
            styleElement.textContent = `.o_cc1 {
    background-image: ${redToBlueGradient};
}`;
            document.head.appendChild(styleElement);
            after(() => {
                styleElement.remove();
            });
        });
        test("should remove o_cc1 when setting an empty color", async () => {
            await testEditor({
                contentBefore: `<div class="o_cc o_cc1" style="background-image: ${redToBlueGradient};">a</div>`,
                stepFunction: (editor) => {
                    editor.shared.color.colorElement(
                        editor.editable.firstChild,
                        "",
                        "backgroundColor"
                    );
                },
                contentAfter: `<div>a</div>`,
            });
        });
        test("should write background-image gradient when o_cc1 has a gradient", async () => {
            await testEditor({
                contentBefore: `<div>a</div>`,
                stepFunction: (editor) => {
                    editor.shared.color.colorElement(
                        editor.editable.firstChild,
                        "o_cc1",
                        "backgroundColor"
                    );
                },
                contentAfter: `<div class="o_cc o_cc1" style="background-image: ${redToBlueGradient};">a</div>`,
            });
        });
        test("should keep the background image when applying o_cc1 gradient", async () => {
            await testEditor({
                contentBefore: `<div style='background-image: url("https://example.com/image.png");'>a</div>`,
                stepFunction: (editor) => {
                    editor.shared.color.colorElement(
                        editor.editable.firstChild,
                        "o_cc1",
                        "backgroundColor"
                    );
                },
                contentAfter: `<div class="o_cc o_cc1" style='background-image: url("https://example.com/image.png"), ${redToBlueGradient};'>a</div>`,
            });
        });
        test("change o_cc1 (with gradient) with o_cc2 (without gradient)", async () => {
            await testEditor({
                contentBefore: `<div class="o_cc1" style="background-image: ${redToBlueGradient};">a</div>`,
                stepFunction: (editor) => {
                    editor.shared.color.colorElement(
                        editor.editable.firstChild,
                        "o_cc2",
                        "backgroundColor"
                    );
                },
                contentAfter: `<div class="o_cc o_cc2">a</div>`,
            });
        });

        describe("set o_cc1 when a color is already defined", () => {
            test("should write o_cc1 gradient when rgb(255, 0, 0) is already present", async () => {
                await testEditor({
                    contentBefore: `<div style="background-color: rgb(255, 0, 0);">a</div>`,
                    stepFunction: (editor) => {
                        editor.shared.color.colorElement(
                            editor.editable.firstChild,
                            "o_cc1",
                            "backgroundColor"
                        );
                    },
                    contentAfter: `<div class="o_cc o_cc1" style="background-image: ${redToBlueGradient};">a</div>`,
                });
            });
            test("should write o_cc1 gradient when bg-900 is already present", async () => {
                await testEditor({
                    contentBefore: `<div class="bg-900">a</div>`,
                    stepFunction: (editor) => {
                        editor.shared.color.colorElement(
                            editor.editable.firstChild,
                            "o_cc1",
                            "backgroundColor"
                        );
                    },
                    contentAfter: `<div class="o_cc o_cc1" style="background-image: ${redToBlueGradient};">a</div>`,
                });
            });
            test("should write o_cc1 gradient when a gradient is already present", async () => {
                await testEditor({
                    contentBefore: `<div style="background-image: ${greenToBlueGradient};">a</div>`,
                    stepFunction: (editor) => {
                        editor.shared.color.colorElement(
                            editor.editable.firstChild,
                            "o_cc1",
                            "backgroundColor"
                        );
                    },
                    contentAfter: `<div class="o_cc o_cc1" style="background-image: ${redToBlueGradient};">a</div>`,
                });
            });
        });
        describe("set a color when a o_cc1 is already defined", () => {
            test("should not have an o_cc1 gradient when applying the color rgb(255, 0, 0)", async () => {
                await testEditor({
                    contentBefore: `<div class="o_cc o_cc1">a</div>`,
                    stepFunction: (editor) => {
                        editor.shared.color.colorElement(
                            editor.editable.firstChild,
                            "rgb(255, 0, 0)",
                            "backgroundColor"
                        );
                    },
                    contentAfter:
                        '<div class="o_cc o_cc1" style="background-color: rgb(255, 0, 0);">a</div>',
                });
            });
            test("should not have an o_cc1 gradient when applying the color bg-900", async () => {
                await testEditor({
                    contentBefore: `<div class="o_cc o_cc1">a</div>`,
                    stepFunction: (editor) => {
                        editor.shared.color.colorElement(
                            editor.editable.firstChild,
                            "bg-900",
                            "backgroundColor"
                        );
                    },
                    contentAfter: '<div class="o_cc o_cc1 bg-900">a</div>',
                });
            });
            test("should not have an o_cc1 gradient when applying a gradient color", async () => {
                await testEditor({
                    contentBefore: `<div class="o_cc o_cc1">a</div>`,
                    stepFunction: (editor) => {
                        editor.shared.color.colorElement(
                            editor.editable.firstChild,
                            greenToBlueGradient,
                            "backgroundColor"
                        );
                    },
                    contentAfter: `<div class="o_cc o_cc1" style="background-color: transparent; background-image: ${greenToBlueGradient};">a</div>`,
                });
            });
        });
    });
});

test("should not split unsplittable element when applying color (1)", async () => {
    await testEditor({
        contentBefore: '<div style="color: rgb(255, 0, 0);"><p>[test]</p></div>',
        stepFunction: setColor("rgb(0, 0, 255)", "color"),
        contentAfter:
            '<div style="color: rgb(255, 0, 0);"><p><font style="color: rgb(0, 0, 255);">[test]</font></p></div>',
    });
});
test("should not split unsplittable element when applying color (2)", async () => {
    await testEditor({
        contentBefore: '<div style="color: rgb(255, 0, 0);"><p>t[es]t</p></div>',
        stepFunction: setColor("rgb(0, 0, 255)", "color"),
        contentAfter:
            '<div style="color: rgb(255, 0, 0);"><p>t<font style="color: rgb(0, 0, 255);">[es]</font>t</p></div>',
    });
});
test("should not split unsplittable element when applying color (3)", async () => {
    await testEditor({
        contentBefore: '<p><a href="#">[a]bc</a></p>',
        stepFunction: setColor("rgb(0, 0, 255)", "color"),
        contentAfter: '<p><a href="#"><font style="color: rgb(0, 0, 255);">[a]</font>bc</a></p>',
    });
});

test("should be able to apply color on icon along with text", async () => {
    await testEditor({
        contentBefore:
            '<p>a[bc\ufeff<span class="fa fa-glass" contenteditable="false">\u200b</span>\ufeffde]f</p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfterEdit:
            '<p>a<font style="color: rgb(255, 0, 0);">[bc</font>\ufeff<span class="fa fa-glass" contenteditable="false" style="color: rgb(255, 0, 0);">\u200b</span>\ufeff<font style="color: rgb(255, 0, 0);">de]</font>f</p>',
        contentAfter:
            '<p>a<font style="color: rgb(255, 0, 0);">[bc</font><span class="fa fa-glass" style="color: rgb(255, 0, 0);"></span><font style="color: rgb(255, 0, 0);">de]</font>f</p>',
    });
});

test("should be able to change color of an icon", async () => {
    await testEditor({
        contentBefore:
            '<p>\ufeff<span style="color: rgb(255, 0, 0);" class="fa fa-glass" contenteditable="false">[]\u200b</span>\ufeff</p>',
        stepFunction: setColor("rgb(255, 255, 0)", "color"),
        contentAfterEdit:
            '<p>\ufeff[<span style="color: rgb(255, 255, 0);" class="fa fa-glass" contenteditable="false">\u200b</span>]\ufeff</p>',
        contentAfter: '<p>[<span style="color: rgb(255, 255, 0);" class="fa fa-glass"></span>]</p>',
    });
});

test("should be able to remove color of an icon", async () => {
    await testEditor({
        contentBefore:
            '<p>\ufeff<span style="color: rgb(255, 0, 0);" class="fa fa-glass" contenteditable="false">[]\u200b</span>\ufeff</p>',
        stepFunction: setColor("", "color"),
        contentAfterEdit:
            '<p>\ufeff[<span class="fa fa-glass" contenteditable="false">\u200b</span>]\ufeff</p>',
        contentAfter: '<p>[<span class="fa fa-glass"></span>]</p>',
    });
});

test("doesn't change the color of the whole section when there's an icon next to the selection", async () => {
    await testEditor({
        contentBefore: `
        <section style="color: rgb(255, 0, 0);">
            <p>a[bc]d</p>
            <span class="fa fa-glass" contenteditable="false">\u200b</span>
        </section>`,
        stepFunction: setColor("rgb(0, 0, 255)", "color"),
        contentAfterEdit: `
        <p data-selection-placeholder=""><br></p><section style="color: rgb(255, 0, 0);">
            <p>a<font style="color: rgb(0, 0, 255);">[bc]</font>d</p>
            <span class="fa fa-glass" contenteditable="false">\u200b</span>
        </section><p data-selection-placeholder=""><br></p>`,
        contentAfter: `
        <section style="color: rgb(255, 0, 0);">
            <p>a<font style="color: rgb(0, 0, 255);">[bc]</font>d</p>
            <span class="fa fa-glass"></span>
        </section>`,
    });
});

test("should remove remove color from `td`", async () => {
    await testEditor({
        contentBefore: unformat(`
                <table style="color: red;" class="o_selected_table"><tbody>
                    <tr><td class="o_selected_td">[ab]</td></tr>
                    <tr><td>ab</td></tr>
                </tbody></table>
            `),
        stepFunction: setColor("", "color"),
        contentAfter: unformat(`
            <table>
                <tbody>
                    <tr><td>[ab]</td></tr>
                    <tr><td style="color: red;">ab</td></tr>
                </tbody>
            </table>
        `),
    });
});

test("should not remove template coded style on a link", async () => {
    await testEditor({
        contentBefore: '<p><a href="#" class="text-muted">[a]</a></p>',
        stepFunction: setColor("", "color"),
        contentAfter: '<p><a href="#" class="text-muted">[a]</a></p>',
    });
});

test("should be able to add style on a link with template coded style", async () => {
    await testEditor({
        contentBefore: '<p><a href="#" class="text-muted">[a]</a></p>',
        stepFunction: setColor("text-o-color-1", "color"),
        contentAfter:
            '<p><a href="#" class="text-muted"><font class="text-o-color-1">[a]</font></a></p>',
    });
});

test("should be able to remove editor-added style on a link with template coded style", async () => {
    await testEditor({
        contentBefore:
            '<p><a href="#" class="text-muted"><font class="text-o-color-1">[a]</font></a></p>',
        stepFunction: setColor("", "color"),
        contentAfter: '<p><a href="#" class="text-muted">[a]</a></p>',
    });
});

test("Should properly apply color when selection on feff", async () => {
    const { el, editor } = await setupEditor(
        unformat(`
            <font style="color: #6e4a8b;">
                \ufeff
                <a href="#">\ufeffa\ufeff</a>
                \ufeff
                <font style="color: #008f8c;">b</font>
            </font>
        `)
    );
    const font = el.querySelector("font");
    const [feff1, , feff2] = font.childNodes;
    editor.shared.selection.setSelection({
        anchorNode: feff2,
        anchorOffset: 1,
        focusNode: feff1,
        focusOffset: 0,
    });
    setColor("#FF0000", "color")(editor);
    expect(el).toHaveInnerHTML(
        unformat(`
            <div class="o-paragraph">
                <font style="color: rgb(255, 0, 0);">
                    <a href="#">
                        a
                    </a>
                </font>
                <font style="color: #6e4a8b;">
                    <font style="color: #008f8c;">
                        b
                    </font>
                </font>
            </div>
        `)
    );
    // Ensure the link inherited the font color.
    const a = el.querySelector("a");
    expect(getComputedStyle(a).color).toBe("rgb(255, 0, 0)");
});

test("should change text color for text with color and background gradient", async () => {
    await testEditor({
        contentBefore: `<p><font style="color: rgb(255, 0, 0);">this <font style="background-image: ${redToBlueGradient};">is a [tes]t</font> line</font></p>`,
        stepFunction: setColor("rgb(0, 0, 255)", "color"),
        contentAfter: `<p><font style="color: rgb(255, 0, 0);">this <font style="background-image: ${redToBlueGradient};">is a <font style="color: rgb(0, 0, 255);">[tes]</font>t</font> line</font></p>`,
    });
});

test("should not apply color to selection placeholder nodes", async () => {
    const { el, editor } = await setupEditor(
        unformat(`
            <table>
                <tbody>
                    <tr>
                        <td>1[]</td>
                    </tr>
                </tbody>
            </table>
        `)
    );
    await press(["ctrl", "a"]);
    await animationFrame();
    expect(getContent(el)).toBe(
        unformat(`
            <p data-selection-placeholder="">[<br></p>
            <table class="o_selected_table">
                <tbody>
                    <tr>
                        <td class="o_selected_td">1</td>
                    </tr>
                </tbody>
            </table>
            <p data-selection-placeholder="">]<br></p>
        `)
    );
    setColor("#FF0000", "color")(editor);
    expect(getContent(el)).toBe(
        unformat(`
            <p data-selection-placeholder="">[<br></p>
            <table class="o_selected_table">
                <tbody>
                    <tr>
                        <td class="o_selected_td"><font style="color: rgb(255, 0, 0);">1</font></td>
                    </tr>
                </tbody>
            </table>
            <p data-selection-placeholder="">]<br></p>
        `)
    );
});

test("should only target fully selected nodes when applying color", async () => {
    await testEditor({
        contentBefore: "<p><b>a[b</b>c]d</p>",
        stepFunction: setColor("red", "color"),
        contentAfter:
            '<p><b>a<font style="color: red;">[b</font></b><font style="color: red;">c]</font>d</p>',
    });
});

describe("Format non editable", () => {
    class TestPlugin extends Plugin {
        static id = "test";
        resources = {
            is_formattable_node_predicates: (node) => {
                if (node.matches?.(".target")) {
                    return true;
                }
            },
            is_node_editable_predicates: (node) => {
                if (node?.matches?.(".target")) {
                    return false;
                }
            },
        };
    }
    test("should wrap non editable in `font` element (1)", async () => {
        await testEditor({
            contentBefore: `<p>[<span contenteditable="false" class="target">b</span>]</p>`,
            stepFunction: setColor("red", "color"),
            contentAfter: `<p><font style="color: red;">[<span contenteditable="false" class="target">b</span></font>]</p>`,
            config: { Plugins: [...MAIN_PLUGINS, TestPlugin] },
        });
    });
    test("should wrap non editable in `font` element (2)", async () => {
        await testEditor({
            contentBefore: `<p>[a<span contenteditable="false" class="target">b</span>c]</p>`,
            stepFunction: setColor("red", "color"),
            contentAfter: `<p><font style="color: red;">[a<span contenteditable="false" class="target">b</span>c]</font></p>`,
            config: { Plugins: [...MAIN_PLUGINS, TestPlugin] },
        });
    });
});
