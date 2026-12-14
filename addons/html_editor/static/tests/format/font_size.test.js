import { test, expect, hover, describe, queryOne } from "@odoo/hoot";
import { setupEditor, testEditor } from "../_helpers/editor";
import { unformat } from "../_helpers/format";
import {
    deleteBackward,
    insertText,
    setFontSize,
    setFontSizeClassName,
    tripleClick,
} from "../_helpers/user_actions";
import { Plugin } from "@html_editor/plugin";
import { animationFrame, dblclick, press, waitFor } from "@odoo/hoot-dom";
import { getContent } from "../_helpers/selection";
import { QWebPlugin } from "@html_editor/others/qweb_plugin";
import { expectElementCount } from "../_helpers/ui_expectations";
import { getIframeInput } from "../_helpers/iframe_input";
import { contains } from "@web/../tests/web_test_helpers";
import { execCommand } from "../_helpers/userCommands";

async function openFontSizeDropdown() {
    await waitFor(".o-we-toolbar", 1);
    const inputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    await contains(inputEl).click();
    expect(".o_font_size_selector_menu").toHaveCount(1);
    expect(inputEl).toBeFocused();
    await waitFor(".o_font_size_selector_menu div");

    return inputEl;
}

function getFontSizeItem(size) {
    return queryOne(`.o_font_size_selector_menu .dropdown-item:contains('${size}')`);
}

test.tags("desktop");
test("should change the font size of a few characters", async () => {
    await testEditor({
        contentBefore: "<p>ab[cde]fg</p>",
        stepFunction: setFontSize("10px"),
        contentAfter: '<p>ab<span style="font-size: 10px;">[cde]</span>fg</p>',
    });
});

test.tags("desktop");
test("should change the font size the qweb tag", async () => {
    await testEditor({
        contentBefore: `<div><p t-out="'Test'" contenteditable="false">Test</p></div>`,
        stepFunction: async (editor) => {
            await dblclick("p[t-out]");
            setFontSize("36px")(editor);
        },
        contentAfter: `<div>[<p t-out="'Test'" style="font-size: 36px;">Test</p>]</div>`,
        config: { includePlugins: [QWebPlugin] },
    });
});

test.tags("desktop");
test("should change the font size of a whole heading after a triple click", async () => {
    await testEditor({
        contentBefore: "<h1>ab</h1><p>cd</p>",
        stepFunction: async (editor) => {
            await tripleClick(editor.editable.querySelector("h1"));
            setFontSize("36px")(editor);
        },
        contentAfter: '<h1><span style="font-size: 36px;">[ab]</span></h1><p>cd</p>',
    });
});

test.tags("desktop");
test("Should show the default font display name", async () => {
    await setupEditor(`
        <ul>
            <li class="display-2-fs">
                <div class="o-paragraph">abc</div>
                <ul class="o_default_font_size">
                    <li>[def]</li>
                </ul>
            </li>
        </ul>
    `);
    await expectElementCount(".o-we-toolbar", 1);
    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    expect(fontSizeInputEl.value).toBe("14");
});

test.tags("desktop");
test("should change the font-size for a character in an inline that has a font-size", async () => {
    await testEditor({
        contentBefore: `<p>a<span style="font-size: 10px;">b[c]d</span>e</p>`,
        stepFunction: setFontSize("20px"),
        contentAfter: unformat(`<p>
                            a
                            <span style="font-size: 10px;">b</span>
                            <span style="font-size: 20px;">[c]</span>
                            <span style="font-size: 10px;">d</span>
                            e
                        </p>`),
    });
});

test.tags("desktop");
test("should change the font-size of a character with multiples inline ancestors having a font-size", async () => {
    await testEditor({
        contentBefore: unformat(`<p>
                            a
                            <span style="font-size: 10px;">
                                b
                                <span style="font-size: 20px;">c[d]e</span>
                                f
                            </span>
                            g
                        </p>`),
        stepFunction: setFontSize("30px"),
        contentAfter: unformat(`<p>
                            a
                            <span style="font-size: 10px;">
                                b
                                <span style="font-size: 20px;">c</span>
                            </span>
                            <span style="font-size: 30px;">[d]</span>
                            <span style="font-size: 10px;">
                                <span style="font-size: 20px;">e</span>
                                f
                            </span>
                            g
                        </p>`),
    });
});

test.tags("desktop");
test("should remove a redundant font-size", async () => {
    await testEditor({
        contentBefore: '<p style="font-size: 10px">b<span style="font-size: 10px;">[c]</span>d</p>',
        stepFunction: setFontSize("10px"),
        contentAfter: '<p style="font-size: 10px">b[c]d</p>',
    });
});

test.tags("desktop");
test("should not format non-editable text (setFontSize)", async () => {
    await testEditor({
        contentBefore: '<p>a[b</p><p contenteditable="false">c</p><p>d]e</p>',
        stepFunction: setFontSize("10px"),
        contentAfter: unformat(`
            <p>a<span style="font-size: 10px;">[b</span></p>
            <p contenteditable="false">c</p>
            <p><span style="font-size: 10px;">d]</span>e</p>
        `),
    });
});

test.tags("desktop");
test("should add font size in selected table cells", async () => {
    await testEditor({
        contentBefore:
            '<table><tbody><tr><td class="o_selected_td"><p>[<br></p></td><td class="o_selected_td"><p>]<br></p></td></tr><tr><td><p><br></p></td><td><p><br></p></td></tr></tbody></table>',
        stepFunction: setFontSize("48px"),
        contentAfter:
            '<table><tbody><tr><td><p><span style="font-size: 48px;">[<br></span></p></td><td><p><span style="font-size: 48px;">]<br></span></p></td></tr><tr><td><p><br></p></td><td><p><br></p></td></tr></tbody></table>',
    });
});

test.tags("desktop");
test("should add font size in all table cells", async () => {
    await testEditor({
        contentBefore:
            '<table><tbody><tr><td class="o_selected_td"><p>[<br></p></td><td class="o_selected_td"><p><br></p></td></tr><tr><td class="o_selected_td"><p><br></p></td><td class="o_selected_td"><p><br>]</p></td></tr></tbody></table>',
        stepFunction: setFontSize("36px"),
        contentAfter:
            '<table><tbody><tr><td><p><span style="font-size: 36px;">[<br></span></p></td><td><p><span style="font-size: 36px;"><br></span></p></td></tr><tr><td><p><span style="font-size: 36px;"><br></span></p></td><td><p><span style="font-size: 36px;">]<br></span></p></td></tr></tbody></table>',
    });
});

test.tags("desktop");
test("should add font size in selected table cells with h1 as first child", async () => {
    await testEditor({
        contentBefore:
            '<table><tbody><tr><td class="o_selected_td"><h1>[<br></h1></td><td class="o_selected_td"><h1><br>]</h1></td></tr><tr><td><h1><br></h1></td><td><h1><br></h1></td></tr></tbody></table>',
        stepFunction: setFontSize("18px"),
        contentAfter:
            '<table><tbody><tr><td><h1><span style="font-size: 18px;">[<br></span></h1></td><td><h1><span style="font-size: 18px;">]<br></span></h1></td></tr><tr><td><h1><br></h1></td><td><h1><br></h1></td></tr></tbody></table>',
    });
});

test.tags("desktop");
test("should apply font size in unsplittable span with class", async () => {
    await testEditor({
        contentBefore: `<h1><span class="oe_unbreakable">some [text]</span></h1>`,
        stepFunction: setFontSize("18px"),
        contentAfter: `<h1><span class="oe_unbreakable">some <span style="font-size: 18px;">[text]</span></span></h1>`,
    });
});

test.tags("desktop");
test("should apply font size in unsplittable span without class", async () => {
    class AddUnsplittableRulePlugin extends Plugin {
        static id = "addUnsplittableRule";
        resources = {
            properties: { predicate: "[t='unsplittable']", splittable: false },
        };
    }
    await testEditor({
        contentBefore: `<h1><span t="unsplittable">some [text]</span></h1>`,
        stepFunction: setFontSize("18px"),
        contentAfter: `<h1><span t="unsplittable">some <span style="font-size: 18px;">[text]</span></span></h1>`,
        config: { includePlugins: [AddUnsplittableRulePlugin] },
    });
});

test.tags("desktop");
test("should add style to a span parent of an inline", async () => {
    await testEditor({
        contentBefore: `<p>a<span style="background-color: black;"><strong>[bc]</strong></span>d</p>`,
        stepFunction: setFontSize("10px"),
        contentAfter: `<p>a<span style="background-color: black; font-size: 10px;"><strong>[bc]</strong></span>d</p>`,
    });
});

test.tags("desktop");
test("should apply font size on top of `u` and `s` tags", async () => {
    await testEditor({
        contentBefore: `<p>a<u>[b]</u>c</p>`,
        stepFunction: setFontSize("18px"),
        contentAfter: `<p>a<span style="font-size: 18px;"><u>[b]</u></span>c</p>`,
    });
});

test.tags("desktop");
test("should apply font size on topmost `u` or `s` tags if multiple applied", async () => {
    await testEditor({
        contentBefore: `<p>a<s><u>[b]</u></s>c</p>`,
        stepFunction: setFontSize("18px"),
        contentAfter: `<p>a<span style="font-size: 18px;"><s><u>[b]</u></s></span>c</p>`,
    });
});

test.tags("desktop");
test("should add style to br except line-break br", async () => {
    const { editor, el } = await setupEditor("<p>[]abc<br><br></p>");
    await press(["ctrl", "a"]);
    setFontSize("36px")(editor);
    expect(getContent(el)).toBe(`<p><span style="font-size: 36px;">[abc</span><br>]<br></p>`);
});

test.tags("desktop");
test("should update the font size currectly if already has one", async () => {
    await testEditor({
        contentBefore: '<h2 style="font-size: 14px;">[abcdefg]</h2>',
        stepFunction: setFontSize("18px"),
        contentAfter:
            '<h2 style="font-size: 14px;"><span style="font-size: 18px;">[abcdefg]</span></h2>',
    });
});

test.tags("desktop");
test("should add style to br except line-break br (2)", async () => {
    const { editor, el } = await setupEditor("<p>[]abc<br><br><br></p>");
    await press(["ctrl", "a"]);
    setFontSize("36px")(editor);
    expect(getContent(el)).toBe(
        `<p><span style="font-size: 36px;">[abc</span><br><span style="font-size: 36px;"><br></span>]<br></p>`
    );
});

test.tags("desktop");
test("should update the font class if the parent already has one", async () => {
    await testEditor({
        contentBefore: '<h2 class="h4-fs">[abcdefg]</h2>',
        stepFunction: setFontSizeClassName("h3-fs"),
        contentAfter: '<h2 class="h4-fs"><span class="h3-fs">[abcdefg]</span></h2>',
    });
});

test.tags("desktop");
test("should preserve a heading typography span in its matching heading", async () => {
    await testEditor({
        contentBefore: '<h4><span class="h4">a[b]c</span></h4>',
        stepFunction: setFontSizeClassName("display-1-fs"),
        contentAfter: '<h4><span class="h4">a<span class="display-1-fs">[b]</span>c</span></h4>',
    });
});

test.tags("desktop");
test("should replace a default heading typography class with another default class", async () => {
    await testEditor({
        contentBefore: '<p><span class="h4">a[b]c</span></p>',
        stepFunction: setFontSizeClassName("h1"),
        contentAfter:
            '<p><span class="h4">a</span><span class="h1">[b]</span><span class="h4">c</span></p>',
    });
});

test.tags("desktop");
test("should split an inline default font size class", async () => {
    await testEditor({
        contentBefore: '<p><span class="o_default_font_size">a[b]c</span></p>',
        stepFunction: setFontSizeClassName("display-1-fs"),
        contentAfter:
            '<p><span class="o_default_font_size">a</span><span class="display-1-fs">[b]</span><span class="o_default_font_size">c</span></p>',
    });
});

test.tags("desktop");
test("should apply font size on space", async () => {
    await testEditor({
        contentBefore: `<div><p>a[ ]b</p></div>`,
        stepFunction: setFontSize("36px"),
        contentAfter: `<div><p>a<span style="font-size: 36px;">[ ]</span>b</p></div>`,
    });
});

test.tags("desktop");
test("should apply font size on non breaking space", async () => {
    await testEditor({
        contentBefore: `<div><p>a[&nbsp;]b</p></div>`,
        stepFunction: setFontSize("36px"),
        contentAfter: `<div><p>a<span style="font-size: 36px;">[&nbsp;]</span>b</p></div>`,
    });
});

test.tags("desktop");
test("change font size on a collapsed cursor inside an existing size", async () => {
    const { editor, el } = await setupEditor(`<p><span style="font-size: 14px;">ab[]cd</span></p>`);
    setFontSize("36px")(editor);
    await insertText(editor, "x");
    expect(getContent(el)).toBe(
        `<p><span style="font-size: 14px;">ab</span><span style="font-size: 36px;">x[]</span><span style="font-size: 14px;">cd</span></p>`
    );
});

test.tags("desktop");
test("changing font size twice on a collapsed cursor before typing keeps the last size", async () => {
    const { editor, el } = await setupEditor(`<p>ab[]cd</p>`);
    // Pick 36px, then change to 24px without typing in between.
    setFontSize("36px")(editor);
    setFontSize("24px")(editor);
    await insertText(editor, "x");
    expect(getContent(el)).toBe(`<p>ab<span style="font-size: 24px;">x[]</span>cd</p>`);
});

test.tags("desktop");
test("should format inside of content editable boundary (setFontSize)", async () => {
    await testEditor({
        contentBefore:
            '<div contenteditable="false"><p>a<span contenteditable="true">[b]</span>c</p></div>',
        stepFunction: setFontSize("36px"),
        contentAfter:
            '<div contenteditable="false"><p>a<span contenteditable="true"><span style="font-size: 36px;">[b]</span></span>c</p></div>',
    });
});

test.tags("desktop");
test("should apply the font size inside a fully selected unsplittable element", async () => {
    await testEditor({
        contentBefore: '<p>a<span class="oe_unbreakable">[bc]</span>d</p>',
        stepFunction: setFontSize("36px"),
        contentAfter:
            '<p>a<span class="oe_unbreakable"><span style="font-size: 36px;">[bc]</span></span>d</p>',
    });
});

test.tags("desktop");
test("should set exact font size along with responsive one", async () => {
    const { el } = await setupEditor("<p>[abc]</p>");
    await waitFor('[name="font_size"]');
    const input = el.ownerDocument
        .querySelector('[name="font_size"] iframe')
        .contentDocument.querySelector("input");
    input.value = "10";
    input.dispatchEvent(new Event("input"));
    await waitFor("span.o_rfs");
    expect(el.querySelector("span").getAttribute("style")).toInclude(
        `font-size: 10px; font-size: clamp(`
    );
});

test.tags("mobile");
test("should update toolbar font size when applying and removing it on a collapsed selection on mobile", async () => {
    const { el, editor } = await setupEditor("<p>[]<br></p>");

    await expectElementCount(".o-we-toolbar", 1);
    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    expect(fontSizeInputEl).toHaveValue(14);

    await contains(fontSizeInputEl).click();
    await expectElementCount(".o_font_size_selector_menu .dropdown-item:contains('21')", 1);
    await contains(".o_font_size_selector_menu .dropdown-item:contains('21')").click();
    await animationFrame();
    expect(fontSizeInputEl).toHaveValue(21);
    expect(getContent(el)).toBe(
        `<p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>`
    );

    execCommand(editor, "removeFormat");
    await animationFrame();
    expect(fontSizeInputEl).toHaveValue(14);

    await contains(fontSizeInputEl).click();
    await expectElementCount(".o_font_size_selector_menu .dropdown-item:contains('21')", 1);
    await contains(".o_font_size_selector_menu .dropdown-item:contains('21')").click();
    await animationFrame();
    expect(fontSizeInputEl).toHaveValue(21);

    await insertText(editor, "a");
    await animationFrame();
    expect(getContent(el)).toBe(`<p><span class="h2-fs">a[]</span></p>`);
    expect(fontSizeInputEl).toHaveValue(21);

    deleteBackward(editor);
    await animationFrame();
    expect(getContent(el)).toBe(
        `<p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>`
    );
    expect(fontSizeInputEl).toHaveValue(21);
});

describe("Font size preview with mouse hover", () => {
    test.tags("desktop");
    test("should preview different font sizes on hover, revert on mouse leave, and commit on click", async () => {
        const { el } = await setupEditor("<p>a[bc]d</p>");
        const inputEl = await openFontSizeDropdown();

        await hover(getFontSizeItem(21));
        expect(getContent(el)).toBe(`<p>a<span class="h2-fs">[bc]</span>d</p>`);

        await hover(getFontSizeItem(64));
        expect(getContent(el)).toBe(`<p>a<span class="display-3-fs">[bc]</span>d</p>`);

        await hover(getFontSizeItem(17));
        expect(getContent(el)).toBe(`<p>a<span class="h4-fs">[bc]</span>d</p>`);

        await hover(el);
        expect(inputEl.value).toBe("14");
        expect(getContent(el)).toBe(`<p>a[bc]d</p>`);

        await hover(getFontSizeItem(21));
        expect(getContent(el)).toBe(`<p>a<span class="h2-fs">[bc]</span>d</p>`);

        await contains(getFontSizeItem(21)).click();
        await animationFrame();
        expect(".o_font_size_selector_menu").toHaveCount(0);
        expect(inputEl).toHaveValue(21);
        expect(getContent(el)).toBe(`<p>a<span class="h2-fs">[bc]</span>d</p>`);
    });

    test.tags("desktop");
    test("should revert preview when mouse leaves without applying font size (existing font size)", async () => {
        const { el } = await setupEditor('<p>a<span class="h4-fs">[bc]</span>d</p>');
        const inputEl = await openFontSizeDropdown();

        await hover(getFontSizeItem(21));
        expect(getContent(el)).toBe(`<p>a<span class="h2-fs">[bc]</span>d</p>`);

        await hover(el);

        expect(inputEl.value).toBe("17");
        expect(getContent(el)).toBe(`<p>a<span class="h4-fs">[bc]</span>d</p>`);
    });
});

describe("Font size preview with keyboard", () => {
    test.tags("desktop");
    test("should preview different font sizes while navigating with keyboard and revert on Escape", async () => {
        const { el } = await setupEditor("<p>a[bc]d</p>");
        const inputEl = await openFontSizeDropdown();

        await press("ArrowDown");
        await animationFrame();
        expect(".o_font_size_selector_menu").toHaveCount(1);
        expect(getFontSizeItem(13)).toBeFocused();
        expect(getContent(el)).toBe(`<p>a<span class="o_small-fs">[bc]</span>d</p>`);

        await press("ArrowDown");
        expect(getFontSizeItem(14)).toBeFocused();
        expect(getContent(el)).toBe(`<p>a<span class="h6-fs">[bc]</span>d</p>`);

        await press("Escape");
        await animationFrame();
        expect(inputEl.value).toBe("14");
        expect(getContent(el)).toBe(`<p>a[bc]d</p>`);
    });

    test.tags("desktop");
    test("should revert preview when Escape closes the dropdown (existing font size)", async () => {
        const { el } = await setupEditor('<p>a<span class="h4-fs">[bc]</span>d</p>');
        const inputEl = await openFontSizeDropdown();

        await press("ArrowDown");
        await animationFrame();
        expect(".o_font_size_selector_menu").toHaveCount(1);
        expect(getFontSizeItem(13)).toBeFocused();
        expect(getContent(el)).toBe(`<p>a<span class="o_small-fs">[bc]</span>d</p>`);

        await press("Escape");
        await animationFrame();
        expect(inputEl.value).toBe("17");
        expect(getContent(el)).toBe(`<p>a<span class="h4-fs">[bc]</span>d</p>`);
    });
});

describe("Font size preview with mixed interactions", () => {
    test.tags("desktop");
    test("should update preview when switching from hover to keyboard navigation, and revert on Escape", async () => {
        const { el } = await setupEditor('<p>a<span class="h4-fs">[bc]</span>d</p>');
        const inputEl = await openFontSizeDropdown();

        const hoveredItem = getFontSizeItem(21);
        await hover(hoveredItem);
        expect(getContent(el)).toBe(`<p>a<span class="h2-fs">[bc]</span>d</p>`);

        const nextItem = hoveredItem.nextElementSibling;
        await press("ArrowDown");
        await animationFrame();
        expect(nextItem).toBeFocused();
        expect(getContent(el)).toBe(`<p>a<span class="h1-fs">[bc]</span>d</p>`);

        await press("Escape");
        await animationFrame();
        expect(inputEl.value).toBe("17");
        expect(getContent(el)).toBe(`<p>a<span class="h4-fs">[bc]</span>d</p>`);
    });
});
