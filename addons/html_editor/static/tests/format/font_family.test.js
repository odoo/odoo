import { test, expect, describe, hover } from "@odoo/hoot";
import { setupEditor, testEditor } from "../_helpers/editor";
import { click, press, queryOne, waitFor } from "@odoo/hoot-dom";
import { getContent } from "../_helpers/selection";
import { setFontFamily, undo, redo, insertText, deleteBackward } from "../_helpers/user_actions";
import { execCommand } from "../_helpers/userCommands";
import { animationFrame } from "@odoo/hoot-mock";
import { expandToolbar } from "../_helpers/toolbar";
import { expectElementCount } from "../_helpers/ui_expectations";

async function openFontFamilyDropdown() {
    await expandToolbar();
    expect(queryOne(".btn[name='font_family']")).toHaveCount(1);

    await click(".btn[name='font_family']");
    await animationFrame();
    expectElementCount(".o_font_family_selector_menu", 1);
}

function getFontFamilyItem(name) {
    return queryOne(`.o_font_family_selector_menu .o-dropdown-item[name='${name}']`);
}

test.tags("desktop");
test("should give a few characters a fontFamily", async () => {
    await testEditor({
        contentBefore: `<p>ab[cde]fg</p>`,
        stepFunction: setFontFamily("testFont"),
        contentAfter: `<p>ab<span style="font-family: testFont;">[cde]</span>fg</p>`,
    });
});

test.tags("desktop");
test("should change the font family inherited from a paragraph", async () => {
    await testEditor({
        contentBefore: `<p style="font-family: Arial, sans-serif;">ab[cde]fg</p>`,
        stepFunction: setFontFamily("Verdana, sans-serif"),
        contentAfter: `<p style="font-family: Arial, sans-serif;">ab<span style="font-family: Verdana, sans-serif;">[cde]</span>fg</p>`,
    });
});

test.tags("desktop");
test("should change the font family inherited from an ancestor block", async () => {
    await testEditor({
        contentBefore: `<div style="font-family: Arial, sans-serif;"><p>ab[cde]fg</p></div>`,
        stepFunction: setFontFamily("Verdana, sans-serif"),
        contentAfter: `<div style="font-family: Arial, sans-serif;"><p>ab<span style="font-family: Verdana, sans-serif;">[cde]</span>fg</p></div>`,
    });
});

test.tags("desktop");
test("should not add a span for the font family already inherited", async () => {
    await testEditor({
        contentBefore: `<p style="font-family: Arial, sans-serif;">ab[cde]fg</p>`,
        stepFunction: setFontFamily("Arial, sans-serif"),
        contentAfter: `<p style="font-family: Arial, sans-serif;">ab[cde]fg</p>`,
    });
});

test.tags("desktop");
test("should remove the fontFamily from a few characters (set default)", async () => {
    await testEditor({
        contentBefore: `<p><span style="font-family: testFont;">ab[cde]fg</span></p>`,
        stepFunction: setFontFamily(false),
        contentAfter: `<p><span style="font-family: testFont;">ab</span>[cde]<span style="font-family: testFont;">fg</span></p>`,
    });
});

test.tags("desktop");
test("should remove the fontFamily from a few characters (remove format)", async () => {
    await testEditor({
        contentBefore: `<p><span style="font-family: testFont;">ab[cde]fg</span></p>`,
        stepFunction: (editor) => execCommand(editor, "removeFormat"),
        contentAfter: `<p><span style="font-family: testFont;">ab</span>[cde]<span style="font-family: testFont;">fg</span></p>`,
    });
});

test.tags("desktop");
test("should give two paragraphs a fontFamily", async () => {
    await testEditor({
        contentBefore: "<p>[abc</p><p>def]</p>",
        stepFunction: setFontFamily("testFont"),
        contentAfter: `<p><span style="font-family: testFont;">[abc</span></p><p><span style="font-family: testFont;">def]</span></p>`,
    });
});

test.tags("desktop");
test("should remove the fontFamily from two paragraphs", async () => {
    await testEditor({
        contentBefore: `<p><span style="font-family: testFont;">[abc</span></p><p><span style="font-family: testFont;">def]</span></p>`,
        stepFunction: setFontFamily(false),
        contentAfter: `<p>[abc</p><p>def]</p>`,
    });
});

test.tags("desktop");
test("should overide fontFamily on the selected characters", async () => {
    await testEditor({
        contentBefore: `<p><span style="font-family: a;">ab[cde]fg</span></p>`,
        stepFunction: setFontFamily("b"),
        contentAfter: `<p><span style="font-family: a;">ab</span><span style="font-family: b;">[cde]</span><span style="font-family: a;">fg</span></p>`,
    });
});

test.tags("desktop");
test("should change the font family of a few characters", async () => {
    const { el } = await setupEditor("<p>ab[cde]fg</p>");
    await expandToolbar();
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Default font");
    await click(".btn[name='font_family']");
    await waitFor(".o_font_family_selector_menu");
    await click(".o_font_family_selector_menu .o-dropdown-item:nth-child(2)");
    await animationFrame();
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Arial");
    expect(getContent(el)).toBe(
        '<p>ab<span style="font-family: Arial, sans-serif;">[cde]</span>fg</p>'
    );
});
test.tags("desktop");
test("should undo and redo the font family changes", async () => {
    const { editor, el } = await setupEditor("<p>ab[cde]fg</p>");
    await expandToolbar();
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Default font");
    await click(".btn[name='font_family']");
    await waitFor(".o_font_family_selector_menu");
    await click(".o_font_family_selector_menu .o-dropdown-item:nth-child(2)");
    await animationFrame();
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Arial");
    await undo(editor);
    expect(getContent(el)).toBe("<p>ab[cde]fg</p>");
    await redo(editor);
    expect(getContent(el)).toBe(
        '<p>ab<span style="font-family: Arial, sans-serif;">[cde]</span>fg</p>'
    );
});

test.tags("desktop");
test("should remove font family on the selected content using remove format", async () => {
    const { el } = await setupEditor(
        '<p>ab<span style="font-family: Arial, sans-serif;">[cde]</span>fg</p>'
    );
    await expandToolbar();
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Arial");
    await click(".btn[title='Remove Format (Ctrl + Space)']");
    await waitFor(".btn[name='font_family']:contains('Default font')");
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Default font");
    expect(getContent(el)).toBe("<p>ab[cde]fg</p>");
});

test.tags("desktop");
test("should remove font family on the selected content using Default font family option", async () => {
    const { el } = await setupEditor(
        '<p>ab<span style="font-family: Arial, sans-serif;">[cde]</span>fg</p>'
    );
    await expandToolbar();
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Arial");
    await click(".btn[name='font_family']");
    await waitFor(".o_font_family_selector_menu");
    await click(".o_font_family_selector_menu .o-dropdown-item:first-child");
    await animationFrame();
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Default font");
    expect(getContent(el)).toBe("<p>ab[cde]fg</p>");
});

test.tags("desktop");
test("should contain the 5 available font + default", async () => {
    await setupEditor("<p>ab[cde]fg</p>");
    await expandToolbar();
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Default font");
    await click(".btn[name='font_family']");
    await animationFrame();
    await waitFor(".o_font_family_selector_menu");
    const items = document.querySelectorAll(".o_font_family_selector_menu .o-dropdown-item");
    expect(items.length).toBe(6);
    for (let i = 0; i < items.length; i++) {
        expect(items[i].textContent).toBe(
            [
                "Default system font",
                "Arial (sans-serif)",
                "Verdana (sans-serif)",
                "Tahoma (sans-serif)",
                "Trebuchet MS (sans-serif)",
                "Courier New (monospace)",
            ][i]
        );
    }
});

test.tags("desktop");
test("font-family dropdown item should have corresponding font-family applied", async () => {
    await setupEditor("<p>ab[cde]fg</p>");
    await expandToolbar();
    await click(".btn[name='font_family']");
    await expectElementCount(".o_font_family_selector_menu", 1);
    const items = document.querySelectorAll(".o_font_family_selector_menu .o-dropdown-item");
    for (let i = 0; i < items.length; i++) {
        expect(items[i].style.fontFamily).toBe(
            [
                "", // Default system font
                "Arial, sans-serif",
                "Verdana, sans-serif",
                "Tahoma, sans-serif",
                '"Trebuchet MS", sans-serif',
                '"Courier New", monospace',
            ][i]
        );
    }
});

test.tags("desktop");
test("font-family should be preserved when replacing HTML element text", async () => {
    const { el, editor } = await setupEditor("<p>[test]</p>");
    await expandToolbar();

    await click(".btn[name='font_family']");
    await expectElementCount(".o_font_family_selector_menu", 1);

    await click(".o_font_family_selector_menu .o-dropdown-item:nth-child(2)");
    await animationFrame();
    expect(el).toBeFocused();
    expect(getContent(el)).toBe(
        `<p><span style="font-family: Arial, sans-serif;">[test]</span></p>`
    );

    await insertText(editor, "a");
    await animationFrame();
    expect(getContent(el)).toBe(`<p><span style="font-family: Arial, sans-serif;">a[]</span></p>`);
});

test.tags("mobile");
test("should update toolbar font family when applying and removing it on a collapsed selection", async () => {
    const { el, editor } = await setupEditor("<p>[]<br></p>");
    await expandToolbar();
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Default font");

    await click(".btn[name='font_family']");
    await expectElementCount(".o_font_family_selector_menu", 1);
    await click(".o_font_family_selector_menu .o-dropdown-item:nth-child(2)");
    await animationFrame();
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Arial");
    expect(getContent(el)).toBe(
        `<p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>`
    );

    execCommand(editor, "removeFormat");
    await animationFrame();
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Default font");

    await click(".btn[name='font_family']");
    await expectElementCount(".o_font_family_selector_menu", 1);
    await click(".o_font_family_selector_menu .o-dropdown-item:nth-child(2)");
    await animationFrame();
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Arial");

    await insertText(editor, "e");
    await animationFrame();
    expect(getContent(el)).toBe('<p><span style="font-family: Arial, sans-serif;">e[]</span></p>');
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Arial");

    deleteBackward(editor);
    await animationFrame();
    expect(getContent(el)).toBe(
        `<p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>`
    );
    expect(queryOne(".btn[name='font_family']").textContent).toBe("Arial");
});

describe("Font family preview with mouse hover", () => {
    test.tags("desktop");
    test("should preview different font families on hover, revert on mouse leave, and commit on click", async () => {
        const { el } = await setupEditor("<p>a[bc]d</p>");
        await openFontFamilyDropdown();

        await hover(getFontFamilyItem("Arial"));
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Arial, sans-serif;">[bc]</span>d</p>`
        );

        await hover(getFontFamilyItem("Verdana"));
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Verdana, sans-serif;">[bc]</span>d</p>`
        );

        await hover(getFontFamilyItem("Tahoma"));
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Tahoma, sans-serif;">[bc]</span>d</p>`
        );

        await hover(el);
        expect(queryOne(".btn[name='font_family']").textContent).toBe("Default font");
        expect(getContent(el)).toBe(`<p>a[bc]d</p>`);

        await hover(getFontFamilyItem("Arial"));
        await animationFrame();
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Arial, sans-serif;">[bc]</span>d</p>`
        );

        await click(getFontFamilyItem("Arial"));
        await animationFrame();
        expect(".o_font_family_selector_menu").toHaveCount(0);
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Arial, sans-serif;">[bc]</span>d</p>`
        );
    });

    test.tags("desktop");
    test("should revert preview when mouse leaves without applying font family (existing font family)", async () => {
        const { el } = await setupEditor(
            '<p>a<span style="font-family: Tahoma, sans-serif;">[bc]</span>d</p>'
        );
        await openFontFamilyDropdown();

        await hover(getFontFamilyItem("Arial"));
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Arial, sans-serif;">[bc]</span>d</p>`
        );

        await hover(el);

        expect(queryOne(".btn[name='font_family']").textContent).toBe("Tahoma");
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Tahoma, sans-serif;">[bc]</span>d</p>`
        );
    });
});

describe("Font family preview with keyboard", () => {
    test.tags("desktop");
    test("should preview different font families while navigating with keyboard and revert on Escape", async () => {
        const { el } = await setupEditor("<p>a[bc]d</p>");
        await openFontFamilyDropdown();

        await press("ArrowDown"); // Default font
        expect(getContent(el)).toBe(`<p>a[bc]d</p>`);

        await press("ArrowDown"); // Arial
        expect(getFontFamilyItem("Arial")).toBeFocused();
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Arial, sans-serif;">[bc]</span>d</p>`
        );

        await press("ArrowDown"); // Verdana
        expect(getFontFamilyItem("Verdana")).toBeFocused();
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Verdana, sans-serif;">[bc]</span>d</p>`
        );

        await press("Escape");
        await animationFrame();
        expect(queryOne(".btn[name='font_family']").textContent).toBe("Default font");
        expect(getContent(el)).toBe(`<p>a[bc]d</p>`);
    });

    test.tags("desktop");
    test("should revert preview when Escape closes the dropdown (existing font family)", async () => {
        const { el } = await setupEditor(
            '<p>a<span style="font-family: Tahoma, sans-serif;">[bc]</span>d</p>'
        );
        await openFontFamilyDropdown();

        await press("ArrowDown"); // Default font
        expect(getContent(el)).toBe(`<p>a[bc]d</p>`);

        await press("ArrowDown"); // Arial
        expect(getFontFamilyItem("Arial")).toBeFocused();
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Arial, sans-serif;">[bc]</span>d</p>`
        );

        await press("Escape");
        await animationFrame();

        expect(queryOne(".btn[name='font_family']").textContent).toBe("Tahoma");
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Tahoma, sans-serif;">[bc]</span>d</p>`
        );
    });
});

describe("Font family preview with mixed interactions", () => {
    test.tags("desktop");
    test("should update preview when switching from hover to keyboard navigation, and revert on Escape", async () => {
        const { el } = await setupEditor(
            '<p>a<span style="font-family: Tahoma, sans-serif;">[bc]</span>d</p>'
        );
        await openFontFamilyDropdown();

        await hover(getFontFamilyItem("Arial"));
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Arial, sans-serif;">[bc]</span>d</p>`
        );

        getFontFamilyItem("Verdana").focus();
        expect(getFontFamilyItem("Verdana")).toBeFocused();
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Verdana, sans-serif;">[bc]</span>d</p>`
        );

        await press("Escape");
        await animationFrame();

        expect(queryOne(".btn[name='font_family']").textContent).toBe("Tahoma");
        expect(getContent(el)).toBe(
            `<p>a<span style="font-family: Tahoma, sans-serif;">[bc]</span>d</p>`
        );
    });
});
