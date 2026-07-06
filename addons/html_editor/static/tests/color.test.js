import { after, before, describe, expect, test } from "@odoo/hoot";
import { defineStyle } from "@web/../tests/web_test_helpers";
import { setupEditor, testEditor } from "./_helpers/editor";
import { unformat } from "./_helpers/format";
import {
    bold,
    deleteBackward,
    insertText,
    setColor,
    simulateArrowKeyPress,
} from "./_helpers/user_actions";
import { execCommand } from "./_helpers/userCommands";
import { getContent } from "./_helpers/selection";
import { animationFrame, dblclick, press, tick } from "@odoo/hoot-dom";
import { QWebPlugin } from "@html_editor/others/qweb_plugin";
import { closestElement } from "@html_editor/utils/dom_traversal";

const redToBlueGradient = "linear-gradient(rgb(255, 0, 0), rgb(0, 0, 255))";
const greenToBlueGradient = "linear-gradient(rgb(0, 255, 0), rgb(0, 0, 255))";

test("should apply a color to a slice of text in nested spans", async () => {
    await testEditor({
        contentBefore: '<p>a<span class="a">b<span class="b">c[def]g</span>h</span>i</p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p>a<span class="a">b<span class="b">c<span style="color: rgb(255, 0, 0);">[def]</span>g</span>h</span>i</p>',
    });
});

test("should apply a color to the qweb tag (1)", async () => {
    await testEditor({
        contentBefore: `<div><p t-out="'Test'" contenteditable="false">Test</p></div>`,
        stepFunction: async (editor) => {
            await dblclick("p[t-out]");
            setColor("rgb(255, 0, 0)", "color")(editor);
        },
        contentAfter: `<div>[<p t-out="'Test'" style="color: rgb(255, 0, 0);">Test</p>]</div>`,
        config: { includePlugins: [QWebPlugin] },
    });
});

test("should apply a color to the qweb tag (2)", async () => {
    await testEditor({
        contentBefore: `<div><p t-field="record.display_name" contenteditable="false">Test</p></div>`,
        stepFunction: async (editor) => {
            await dblclick("p[t-field]");
            setColor("rgb(255, 0, 0)", "color")(editor);
        },
        contentAfter: `<div>[<p t-field="record.display_name" style="color: rgb(255, 0, 0);">Test</p>]</div>`,
        config: { includePlugins: [QWebPlugin] },
    });
});

test("should apply a background color to a slice of text in nested spans", async () => {
    await testEditor({
        contentBefore: '<p>a<span class="a">b<span class="b">c[def]g</span>h</span>i</p>',
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter:
            '<p>a<span class="a">b<span class="b">c<span style="background-color: rgb(255, 0, 0);">[def]</span>g</span>h</span>i</p>',
    });
});

test("should get ready to type with a different color", async () => {
    const { el, editor } = await setupEditor("<p>ab[]cd</p>");
    await setColor("rgb(255, 0, 0)", "color")(editor);
    expect(getContent(el)).toBe("<p>ab[]cd</p>");
    await insertText(editor, "x");
    expect(getContent(el)).toBe('<p>ab<span style="color: rgb(255, 0, 0);">x[]</span>cd</p>');
});

test("should get ready to type with a different background color", async () => {
    const { el, editor } = await setupEditor("<p>ab[]cd</p>");
    await setColor("rgb(255, 0, 0)", "backgroundColor")(editor);
    expect(getContent(el)).toBe("<p>ab[]cd</p>");
    await insertText(editor, "x");
    expect(getContent(el)).toBe(
        '<p>ab<span style="background-color: rgb(255, 0, 0);">x[]</span>cd</p>'
    );
});

test("should get ready to type without color after removing format on a collapsed selection", async () => {
    const { el, editor } = await setupEditor(
        '<p>ab<span style="color: rgb(255, 0, 0);">cd[]ef</span>gh</p>'
    );
    execCommand(editor, "removeFormat");
    expect(getContent(el)).toBe('<p>ab<span style="color: rgb(255, 0, 0);">cd[]ef</span>gh</p>');
    await insertText(editor, "x");
    expect(getContent(el)).toBe(
        '<p>ab<span style="color: rgb(255, 0, 0);">cd</span>x[]<span style="color: rgb(255, 0, 0);">ef</span>gh</p>'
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
    expect(getContent(el)).toBe('<p><span style="color: rgb(255, 0, 0);">x[]</span></p>');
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
        '<p><font style="color: rgb(255, 0, 0);">ab</font><span style="color: rgb(255, 255, 0);">x[]</span></p>'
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
    expect(getContent(el)).toBe('<p><span class="text-o-color-1">x[]</span></p>');
    expect(closestElement(selection.anchorNode)).toHaveStyle(`caret-color: rgb(113, 75, 103)`);
});

test("collapsed remove-format defers color removal when the color is on an ancestor", async () => {
    const { el, editor } = await setupEditor(
        '<p><span style="color: rgb(255, 0, 0);"><strong>ab[]cd</strong></span></p>'
    );
    execCommand(editor, "removeFormat");
    await insertText(editor, "x");
    expect(getContent(el)).toBe(
        `<p><span style="color: rgb(255, 0, 0);"><strong>ab</strong></span>x[]<span style="color: rgb(255, 0, 0);"><strong>cd</strong></span></p>`
    );
});

test("should not wrap br in font tag in non-empty block", async () => {
    await testEditor({
        contentBefore: "<p>[abc<br>def]</p>",
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p><span style="color: rgb(255, 0, 0);">[abc</span><br><span style="color: rgb(255, 0, 0);">def]</span></p>',
    });
});

test("should apply a color on empty selection", async () => {
    await testEditor({
        contentBefore: "<p>[<br></p><p><br></p><p>]<br></p>",
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfterEdit:
            '<p><span style="color: rgb(255, 0, 0);">[<br></span></p>' +
            '<p><span style="color: rgb(255, 0, 0);"><br></span></p>' +
            '<p><span style="color: rgb(255, 0, 0);">]<br></span></p>',
        contentAfter:
            '<p><span style="color: rgb(255, 0, 0);">[<br></span></p>' +
            '<p><span style="color: rgb(255, 0, 0);"><br></span></p>' +
            '<p><span style="color: rgb(255, 0, 0);">]<br></span></p>',
    });
});

test("should apply a background color on empty selection", async () => {
    await testEditor({
        contentBefore: "<p>[<br></p><p><br></p><p>]<br></p>",
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfterEdit:
            '<p><span style="background-color: rgb(255, 0, 0);">[<br></span></p>' +
            '<p><span style="background-color: rgb(255, 0, 0);"><br></span></p>' +
            '<p><span style="background-color: rgb(255, 0, 0);">]<br></span></p>',
        contentAfter:
            '<p><span style="background-color: rgb(255, 0, 0);">[<br></span></p>' +
            '<p><span style="background-color: rgb(255, 0, 0);"><br></span></p>' +
            '<p><span style="background-color: rgb(255, 0, 0);">]<br></span></p>',
    });
});

test("should not merge line on background color change", async () => {
    await testEditor({
        contentBefore: "<p><strong>[abcd</strong><br><strong>efghi]</strong></p>",
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter:
            '<p><span style="background-color: rgb(255, 0, 0);"><strong>[abcd</strong></span><br>' +
            '<span style="background-color: rgb(255, 0, 0);"><strong>efghi]</strong></span></p>',
    });
});

test("should not merge line on color change", async () => {
    await testEditor({
        contentBefore: "<p><strong>[abcd</strong><br><strong>efghi]</strong></p>",
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p><span style="color: rgb(255, 0, 0);"><strong>[abcd</strong></span><br>' +
            '<span style="color: rgb(255, 0, 0);"><strong>efghi]</strong></span></p>',
    });
});

test("should not apply color on an uneditable element", async () => {
    await testEditor({
        contentBefore: '<p>[a</p><p contenteditable="false">b</p><p>c]</p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter: unformat(`
                <p><span style="color: rgb(255, 0, 0);">[a</span></p>
                <p contenteditable="false">b</p>
                <p><span style="color: rgb(255, 0, 0);">c]</span></p>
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

test("should remove the background color of a cell whose only content is an image", async () => {
    await testEditor({
        contentBefore: unformat(`
                <table class="o_selected_table"><tbody>
                    <tr><td class="o_selected_td" style="background-color: rgb(255, 0, 0);">[<img src="#">]</td></tr>
                </tbody></table>
            `),
        stepFunction: setColor("", "backgroundColor"),
        contentAfter: unformat(`
                <table><tbody>
                    <tr><td>[<img src="#">]</td></tr>
                </tbody></table>
            `),
    });
});

test("should not apply span tag to t nodes (protects if else nodes separation)", async () => {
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
                <t t-if="object.partner_id.parent_id">
                    <t t-out="object.partner_id.parent_id.name or ''" style="color: red;">
                        Azure Interior
                    </t>
                </t>
                <t t-else="">
                    <t t-out="object.partner_id.name or ''" style="color: red;">
                        Brandon Freeman
                    </t>
                </t>
            </p>
        ]`),
        config: { includePlugins: [QWebPlugin] },
    });
});

test("should remove span tag after removing text color (1)", async () => {
    await testEditor({
        contentBefore: '<p><span style="color: rgb(255, 0, 0);">[abcabc]</span></p>',
        stepFunction: setColor("", "color"),
        contentAfter: "<p>[abcabc]</p>",
    });
});

test("should remove span tag after removing text color (2)", async () => {
    await testEditor({
        contentBefore: '<p><span class="text-400">[abcabc]</span></p>',
        stepFunction: setColor("", "color"),
        contentAfter: "<p>[abcabc]</p>",
    });
});

test("should remove span tag after removing background color applied as style (1)", async () => {
    await testEditor({
        contentBefore: '<p><span style="background-color: rgb(255, 0, 0);">[abcabc]</span></p>',
        stepFunction: setColor("", "backgroundColor"),
        contentAfter: "<p>[abcabc]</p>",
    });
});

test("should remove span tag after removing background color applied as style (2)", async () => {
    await testEditor({
        contentBefore: '<p><span class="bg-200">[abcabc]</span></p>',
        stepFunction: setColor("", "backgroundColor"),
        contentAfter: "<p>[abcabc]</p>",
    });
});

test("should remove span tag if text color and background color both are removed one by one (1)", async () => {
    await testEditor({
        contentBefore: '<p><span style="color: rgb(255, 0, 0);" class="bg-200">[abcabc]</span></p>',
        stepFunction: (editor) => {
            setColor("", "backgroundColor")(editor);
            setColor("", "color")(editor);
        },
        contentAfter: "<p>[abcabc]</p>",
    });
});

test("should remove span tag if text color and background color both are removed one by one (2)", async () => {
    await testEditor({
        contentBefore:
            '<p><span style="background-color: rgb(255, 0, 0);" class="text-900">[abcabc]</span></p>',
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
            '<p>a<span style="color: rgb(255, 0, 0);">[b</span><span class="a"><span style="color: rgb(255, 0, 0);">c</span></span><span style="color: rgb(255, 0, 0);">d]</span>e</p>',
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
            '<span style="font-size: 36px; background-color: rgb(255, 0, 0);">' +
            "[abc" +
            "</span>" +
            "</li>" +
            "<li>" +
            '<span style="font-size: 36px; background-color: rgb(255, 0, 0);">' +
            "bcd" +
            "</span>" +
            "</li>" +
            "<li>" +
            '<span style="font-size: 36px; background-color: rgb(255, 0, 0);">' +
            "cde]" +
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
            '<span style="background-color: rgb(255, 0, 0);">' +
            "[abc" +
            "</span>" +
            "</a>" +
            "</li>" +
            "<li>" +
            '<a href="#">' +
            '<span style="background-color: rgb(255, 0, 0);">' +
            "bcd" +
            "</span>" +
            "</a>" +
            "</li>" +
            "<li>" +
            '<a href="#">' +
            '<span style="background-color: rgb(255, 0, 0);">' +
            "cde]" +
            "</span>" +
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
            '<p>a<span style="color: rgb(255, 0, 0);">[b</span>' +
            '<a href="#" class="btn"><span style="color: rgb(255, 0, 0);">c</span></a>' +
            '<span style="color: rgb(255, 0, 0);">d]</span>e</p>',
    });
});

test("should apply text color whithout interrupting gradient background color on selected text", async () => {
    await testEditor({
        contentBefore:
            '<p><span style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab[ca]bc</span></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p><span style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab<span style="color: rgb(255, 0, 0);">[ca]</span>bc</span></p>',
    });
});
test("should apply text color whithout interrupting gradient background color on fully selected gradient", async () => {
    await testEditor({
        contentBefore:
            '<p><span style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">[abcde]</span></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p><span style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);"><span style="color: rgb(255, 0, 0);">[abcde]</span></span></p>',
    });
});
test("should apply background color whithout interrupting gradient text color on selected text", async () => {
    await testEditor({
        contentBefore:
            '<p><span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab[ca]bc</span></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter:
            '<p><span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab<span style="background-color: rgb(255, 0, 0);">[ca]</span>bc</span></p>',
    });
});
test("should apply background color whithout interrupting gradient text color on fully selected gradient", async () => {
    await testEditor({
        contentBefore:
            '<p><span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">[abcde]</span></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter:
            '<p><span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);"><span style="background-color: rgb(255, 0, 0);">[abcde]</span></span></p>',
    });
});
test("should apply background color whithout interrupting gradient background color on selected text", async () => {
    await testEditor({
        contentBefore:
            '<p><span style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab[ca]bc</span></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter:
            '<p><span style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab<span style="background-color: rgb(255, 0, 0);">[ca]</span>bc</span></p>',
    });
});
test("should apply text color whithout interrupting gradient text color on selected text", async () => {
    await testEditor({
        contentBefore:
            '<p><span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab[ca]bc</span></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfter:
            '<p><span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab<span style="-webkit-text-fill-color: rgb(255, 0, 0); color: rgb(255, 0, 0);">[ca]</span>bc</span></p>',
    });
});
test("should not interrupt gradient text color when removing bold from selected text", async () => {
    const gradient = "linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%)";
    await testEditor({
        contentBefore: `<p><span class="text-gradient" style="background-image: ${gradient};"><strong>ab[cd]ef</strong></span></p>`,
        stepFunction: bold,
        contentAfter: `<p><span class="text-gradient" style="background-image: ${gradient};"><strong>ab</strong>[cd]<strong>ef</strong></span></p>`,
    });
});
test("should not interrupt gradient text color when removing bold from its ancestor on selected text", async () => {
    const gradient = "linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%)";
    await testEditor({
        contentBefore: `<p><strong><span class="text-gradient" style="background-image: ${gradient};">ab[cd]ef</span></strong></p>`,
        stepFunction: bold,
        contentAfter: `<p><strong><span class="text-gradient" style="background-image: ${gradient};">ab<span style="font-weight: normal;">[cd]</span>ef</span></strong></p>`,
    });
});
test("should break gradient color on selected text", async () => {
    await testEditor({
        contentBefore:
            '<p><span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab[ca]bc</span></p>',
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "backgroundColor"
        ),
        contentAfter:
            '<p><span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">ab</span>' +
            '<span style="background-color: transparent; background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[ca]</span>' +
            '<span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);">bc</span></p>',
    });
});
test("should not break a text gradient when applying another text gradient on selected text", async () => {
    const outer = "linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%)";
    const inner = "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)";
    await testEditor({
        contentBefore: `<p><span class="text-gradient" style="background-image: ${outer};">ab[ca]bc</span></p>`,
        stepFunction: setColor(inner, "color"),
        // Same mode and only partially selected: the new gradient nests, it
        // does not restart the outer one on each fragment.
        contentAfter: `<p><span class="text-gradient" style="background-image: ${outer};">ab<span class="text-gradient" style="background-image: ${inner};">[ca]</span>bc</span></p>`,
    });
});
test("should not break a background gradient when applying another background gradient on selected text", async () => {
    const outer = "linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%)";
    const inner = "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)";
    await testEditor({
        contentBefore: `<p><span style="background-image: ${outer};">ab[ca]bc</span></p>`,
        stepFunction: setColor(inner, "backgroundColor"),
        contentAfter: `<p><span style="background-image: ${outer};">ab<span style="background-color: transparent; background-image: ${inner};">[ca]</span>bc</span></p>`,
    });
});
test("should apply gradient color when a background color is applied on span", async () => {
    await testEditor({
        contentBefore: '<p><span style="background-color: rgb(255, 0, 0)">ab[ca]bc</span></p>',
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "color"
        ),
        contentAfter:
            '<p><span style="background-color: rgb(255, 0, 0)">ab<span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[ca]</span>bc</span></p>',
    });
});
test("should apply gradient color when a background color class is applied on span", async () => {
    await testEditor({
        contentBefore: '<p><span class="bg-200">ab[ca]bc</span></p>',
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "color"
        ),
        contentAfter:
            '<p><span class="bg-200">ab<span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[ca]</span>bc</span></p>',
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
            '<p><span class="a">ab<span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[ca]</span>bc</span></p>',
    });
});
test("should applied background color to slice of text in a span without interrupting gradient background color", async () => {
    await testEditor({
        contentBefore:
            '<p><span style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);"><span class="a">ab[ca]bc</span></span></p>',
        stepFunction: setColor("rgb(255, 0, 0)", "backgroundColor"),
        contentAfter:
            '<p><span style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);"><span class="a">ab<span style="background-color: rgb(255, 0, 0);">[ca]</span>bc</span></span></p>',
    });
});
test("should not break a gradient and apply gradient background color to a slice of text within a span", async () => {
    await testEditor({
        contentBefore:
            '<p><span style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);"><span class="a">ab<span style="background-color: rgb(255, 0, 0);">[ca]</span>bc</span></span></p>',
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "color"
        ),
        contentAfter:
            '<p><span style="background-image: linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%);"><span class="a">ab<span style="background-color: rgb(255, 0, 0);"><span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[ca]</span></span>bc</span></span></p>',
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
            '<div style="background-image:none"><p><span style="background-color: transparent; background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[ab<strong>cd</strong>ef]</span></p></div>',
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
            '<div style="background-image:none"><p><span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[ab<strong>cd</strong>ef]</span></p></div>',
    });
});
test("should remove text gradient and apply new text color if gradient is fully selected (1)", async () => {
    await testEditor({
        contentBefore:
            '<p><span style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);" class="text-gradient">[abcd]</span></p>',
        stepFunction: setColor("#ff0000", "color"),
        contentAfter: '<p><span style="color: rgb(255, 0, 0);">[abcd]</span></p>',
    });
});
test("should remove text gradient and apply new text color if gradient is fully selected (2)", async () => {
    await testEditor({
        contentBefore:
            '<p><span style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);" class="text-gradient">[abcd]</span></p>',
        stepFunction: setColor("text-o-color-1", "color"),
        contentAfter: '<p><span class="text-o-color-1">[abcd]</span></p>',
    });
});
test("should remove background gradient and apply new background color if gradient is fully selected", async () => {
    await testEditor({
        contentBefore:
            '<p><span style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);">[abcd]</span></p>',
        stepFunction: setColor("#ff0000", "backgroundColor"),
        contentAfter: '<p><span style="background-color: rgb(255, 0, 0);">[abcd]</span></p>',
    });
});
test("should merge adjacent spans with the same text color when mutations common root is <span>", async () => {
    // This test should not execute clean for save as the bug will no longer exists
    const { el, editor } = await setupEditor(
        '<p><span style="color: rgb(255, 0, 0);">first </span><span style="color: rgb(0, 255, 0);">[second]</span></p>'
    );
    await setColor("rgb(255, 0, 0)", "color")(editor);
    const expected = '<p><span style="color: rgb(255, 0, 0);">first [second]</span></p>';
    expect(getContent(el)).toBe(expected);
});

test("should keep span element on top of underline/strike (1)", async () => {
    await testEditor({
        contentBefore: "<p><u>[abc]</u></p>",
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "color"
        ),
        contentAfter:
            '<p><span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);"><u>[abc]</u></span></p>',
    });
});

test("should keep span element on top of underline/strike (2)", async () => {
    await testEditor({
        contentBefore: "<p><u><s>[abc]</s></u></p>",
        stepFunction: setColor(
            "linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%)",
            "color"
        ),
        contentAfter:
            '<p><span class="text-gradient" style="background-image: linear-gradient(135deg, rgb(255, 174, 127) 0%, rgb(109, 204, 0) 100%);"><u><s>[abc]</s></u></span></p>',
    });
});

test("should keep span element on top of underline/strike (3)", async () => {
    await testEditor({
        contentBefore: "<p><u><s>[a]bc</s></u></p>",
        stepFunction: setColor("red", "color"),
        contentAfter: '<p><span style="color: red;"><u><s>[a]</s></u></span><u><s>bc</s></u></p>',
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
            <p><span style="color: rgb(255, 0, 0);">[a</span></p>
            <p><span style="color: rgb(255, 0, 0);">c]</span></p>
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
            '<div style="color: rgb(255, 0, 0);"><p><span style="color: rgb(0, 0, 255);">[test]</span></p></div>',
    });
});
test("should not split unsplittable element when applying color (2)", async () => {
    await testEditor({
        contentBefore: '<div style="color: rgb(255, 0, 0);"><p>t[es]t</p></div>',
        stepFunction: setColor("rgb(0, 0, 255)", "color"),
        contentAfter:
            '<div style="color: rgb(255, 0, 0);"><p>t<span style="color: rgb(0, 0, 255);">[es]</span>t</p></div>',
    });
});
test("should not split unsplittable element when applying color (3)", async () => {
    await testEditor({
        contentBefore: '<p><a href="#">[a]bc</a></p>',
        stepFunction: setColor("rgb(0, 0, 255)", "color"),
        contentAfter: '<p><a href="#"><span style="color: rgb(0, 0, 255);">[a]</span>bc</a></p>',
    });
});

test("should be able to apply color on icon along with text", async () => {
    await testEditor({
        contentBefore:
            '<p>a[bc\ufeff<span class="oi" data-icon="local_bar" contenteditable="false">\u200b</span>\ufeffde]f</p>',
        stepFunction: setColor("rgb(255, 0, 0)", "color"),
        contentAfterEdit:
            '<p>a<span style="color: rgb(255, 0, 0);">[bc</span>\ufeff<span class="oi" data-icon="local_bar" contenteditable="false" style="color: rgb(255, 0, 0);">\u200b</span>\ufeff<span style="color: rgb(255, 0, 0);">de]</span>f</p>',
        contentAfter:
            '<p>a<span style="color: rgb(255, 0, 0);">[bc</span><span class="oi" data-icon="local_bar" style="color: rgb(255, 0, 0);"></span><span style="color: rgb(255, 0, 0);">de]</span>f</p>',
    });
});

test("should be able to change color of an icon", async () => {
    await testEditor({
        contentBefore:
            '<p>\ufeff<span class="oi" data-icon="local_bar" contenteditable="false" style="color: rgb(255, 0, 0);">[]\u200b</span>\ufeff</p>',
        stepFunction: setColor("rgb(255, 255, 0)", "color"),
        contentAfterEdit:
            '<p>\ufeff[<span class="oi" data-icon="local_bar" contenteditable="false" style="color: rgb(255, 255, 0);">\u200b</span>]\ufeff</p>',
        contentAfter:
            '<p>[<span class="oi" data-icon="local_bar" style="color: rgb(255, 255, 0);"></span>]</p>',
    });
});

test("should be able to remove color of an icon", async () => {
    await testEditor({
        contentBefore:
            '<p>\ufeff<span class="oi" data-icon="local_bar" contenteditable="false" style="color: rgb(255, 0, 0);">[]\u200b</span>\ufeff</p>',
        stepFunction: setColor("", "color"),
        contentAfterEdit:
            '<p>\ufeff[<span class="oi" data-icon="local_bar" contenteditable="false">\u200b</span>]\ufeff</p>',
        contentAfter: '<p>[<span class="oi" data-icon="local_bar"></span>]</p>',
    });
});

test("doesn't change the color of the whole section when there's an icon next to the selection", async () => {
    await testEditor({
        contentBefore: `
        <section style="color: rgb(255, 0, 0);">
            <p>a[bc]d</p>
            <span class="oi" data-icon="local_bar" contenteditable="false">\u200b</span>
        </section>`,
        stepFunction: setColor("rgb(0, 0, 255)", "color"),
        contentAfterEdit: `
        <p data-selection-placeholder=""><br></p><section style="color: rgb(255, 0, 0);">
            <p>a<span style="color: rgb(0, 0, 255);">[bc]</span>d</p>
            <span class="oi" data-icon="local_bar" contenteditable="false">\u200b</span>
        </section><p data-selection-placeholder=""><br></p>`,
        contentAfter: `
        <section style="color: rgb(255, 0, 0);">
            <p>a<span style="color: rgb(0, 0, 255);">[bc]</span>d</p>
            <span class="oi" data-icon="local_bar"></span>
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
            '<p><a href="#" class="text-muted"><span class="text-o-color-1">[a]</span></a></p>',
    });
});

test("should be able to remove editor-added style on a link with template coded style", async () => {
    await testEditor({
        contentBefore:
            '<p><a href="#" class="text-muted"><span class="text-o-color-1">[a]</span></a></p>',
        stepFunction: setColor("", "color"),
        contentAfter: '<p><a href="#" class="text-muted">[a]</a></p>',
    });
});

test("Should properly apply color when selection on feff", async () => {
    const { el, editor } = await setupEditor(
        unformat(`
            <div class="o-paragraph">
            <span style="color: #6e4a8b;">
                \ufeff
                <a href="#">\ufeffa\ufeff</a>
                \ufeff
                <span style="color: #008f8c;">b</span>
            </span>
            </div>
        `)
    );
    const span = el.querySelector("span");
    const [feff1, , feff2] = span.childNodes;
    editor.shared.selection.setSelection({
        anchorNode: feff2,
        anchorOffset: 1,
        focusNode: feff1,
        focusOffset: 0,
    });
    setColor("#FF0000", "color")(editor);
    expect(getContent(el)).toBe(
        '<div class="o-paragraph"><span style="color: #6e4a8b;">]\ufeff' +
            '<a href="#"><span style="color: rgb(255, 0, 0);">\ufeffa\ufeff</span></a>' +
            '\ufeff[<span style="color: #008f8c;">b</span></span></div>'
    );
    // The color is applied inside the link, on its text.
    const a = el.querySelector("a");
    expect(getComputedStyle(a.querySelector("span")).color).toBe("rgb(255, 0, 0)");
});

test("should change text color for text with color and background gradient", async () => {
    await testEditor({
        contentBefore: `<p><span style="color: rgb(255, 0, 0);">this <span style="background-image: ${redToBlueGradient};">is a [tes]t</span> line</span></p>`,
        stepFunction: setColor("rgb(0, 0, 255)", "color"),
        contentAfter: `<p><span style="color: rgb(255, 0, 0);">this <span style="background-image: ${redToBlueGradient};">is a <span style="color: rgb(0, 0, 255);">[tes]</span>t</span> line</span></p>`,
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
            <div class="o_table_wrapper"><table class="o_selected_table">
                <tbody>
                    <tr>
                        <td class="o_selected_td">1</td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;">]<br></p>
        `)
    );
    setColor("#FF0000", "color")(editor);
    expect(getContent(el)).toBe(
        unformat(`
            <p data-selection-placeholder="">[<br></p>
            <div class="o_table_wrapper"><table class="o_selected_table">
                <tbody>
                    <tr>
                        <td class="o_selected_td"><span style="color: rgb(255, 0, 0);">1</span></td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;">]<br></p>
        `)
    );
});

test("should only target fully selected nodes when applying color", async () => {
    await testEditor({
        contentBefore: "<p><b>a[b</b>c]d</p>",
        stepFunction: setColor("red", "color"),
        contentAfter: '<p><b>a</b><span style="color: red;"><b>[b</b>c]</span>d</p>',
    });
});
