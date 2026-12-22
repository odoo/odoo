import { dummyBase64Img, setupHTMLBuilder } from "@html_builder/../tests/helpers";
import { setSelection } from "@html_editor/../tests/_helpers/selection";
import { expandToolbar } from "@html_editor/../tests/_helpers/toolbar";
import { expectElementCount } from "@html_editor/../tests/_helpers/ui_expectations";
import { insertText, pasteHtml } from "@html_editor/../tests/_helpers/user_actions";
import { FontSizePlugin } from "@html_editor/main/font/font_size_plugin";
import { isTextNode } from "@html_editor/utils/dom_info";
import { parseHTML } from "@html_editor/utils/html";
import { expect, test, describe } from "@odoo/hoot";
import {
    click,
    manuallyDispatchProgrammaticEvent,
    waitFor,
    queryOne,
    waitForNone,
    advanceTime,
} from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { contains, onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");

test("should add an icon from the media modal dialog", async () => {
    const { getEditor } = await setupHTMLBuilder(`<p>x</p>`);
    const editor = getEditor();
    const p = editor.document.querySelector("p");
    editor.shared.selection.focusEditable();
    editor.shared.selection.setSelection({
        anchorNode: p,
        anchorOffset: 1,
        focusNode: p,
        focusOffset: 1,
    });
    await insertText(editor, "/image");
    await animationFrame();
    await contains(".o-we-command").click();
    await contains(".modal .modal-body .nav-item:nth-child(3) button").click();
    await contains(".modal .modal-body [data-icon='favorite']").click();
    expect(p).toHaveInnerHTML(
        `x<span class="oi" data-icon="favorite" contenteditable="false">\u200b</span>`
    );
});

test("should delete text forward", async () => {
    const keyPress = async (editor, key) => {
        await manuallyDispatchProgrammaticEvent(editor.editable, "keydown", { key });
        await manuallyDispatchProgrammaticEvent(editor.editable, "keyup", { key });
    };
    const { getEditor } = await setupHTMLBuilder(`<p>abc</p><p>def</p>`);
    const editor = getEditor();
    const p = editor.editable.querySelector("p");
    editor.shared.selection.setSelection({ anchorNode: p, anchorOffset: 1 });
    await keyPress(editor, "delete");
    // paragraphs get merged
    expect(p).toHaveInnerHTML("abcdef");
    await keyPress(editor, "delete");
    // following character gets deleted
    expect(p).toHaveInnerHTML("abcef");
});

test("unsplittable node predicates should not crash when called with text node argument", async () => {
    const { getEditor } = await setupHTMLBuilder(`<p>abc</p>`);
    const editor = getEditor();
    const textNode = editor.editable.querySelector("p").firstChild;
    expect(isTextNode(textNode)).toBe(true);
    expect(() =>
        editor.resources.is_node_splittable_predicates.forEach((p) => p(textNode))
    ).not.toThrow();
});

test("should set contenteditable to false on .o_not_editable elements", async () => {
    const { getEditor } = await setupHTMLBuilder(`
        <div class="o_not_editable">
            <p>abc</p>
        </div>
    `);
    const editor = getEditor();
    const div = editor.editable.querySelector("div.o_not_editable");
    expect(div).toHaveAttribute("contenteditable", "false");

    // Add a snippet-like element
    const snippetHtml = `
        <section class="o_not_editable">
            <p>abc</p>
        </section>
    `;
    const snippet = parseHTML(editor.document, snippetHtml).firstChild;
    div.after(snippet);
    editor.shared.history.commit();
    // Normalization should set contenteditable to false
    expect(snippet).toHaveAttribute("contenteditable", "false");
});

test("should preserve iframe in the toolbar's font size input", async () => {
    const { getEditor } = await setupHTMLBuilder(`
        <section class="s_text_block pt40 pb40 o_colored_level" data-snippet="s_text_block" data-name="Text">
            <div class="container s_allow_columns">
                <p>Some text.</p>
                <p>Some more text.</p>
            </div>
        </section>
    `);
    const editor = getEditor();
    const p = editor.editable.querySelector("p");
    const p2 = p.nextElementSibling;
    // Activate the text block snippet.
    click(p);

    // Select the word "more".
    editor.shared.selection.setSelection({
        anchorNode: p2.firstChild,
        anchorOffset: 5,
        focusNode: p2.firstChild,
        focusOffset: 9,
    });
    await waitFor(".o-we-toolbar [name='font_size'] iframe");
    // Get the font size selector input.
    let iframeEl = queryOne(".o-we-toolbar [name='font_size'] iframe");
    let inputEl = iframeEl.contentWindow.document?.querySelector("input");
    // Change the font style from paragraph to paragraph.
    await contains(".o-we-toolbar .btn[name='font_type'].dropdown-toggle").click();
    await waitFor(".btn[name='font_type'].dropdown-toggle.show");
    await contains(".dropdown-menu [name='p']").click();
    iframeEl = queryOne(".o-we-toolbar [name='font_size'] iframe");
    let newInputEl = iframeEl.contentWindow.document?.querySelector("input");
    expect(newInputEl).toBe(inputEl); // The input shouldn't have been changed.

    // Select the first word "text".
    editor.shared.selection.setSelection({
        anchorNode: p.firstChild,
        anchorOffset: 5,
        focusNode: p.firstChild,
        focusOffset: 9,
    });
    await waitFor(".o-we-toolbar");
    // Get the font size selector input.
    iframeEl = queryOne(".o-we-toolbar [name='font_size'] iframe");
    inputEl = iframeEl.contentWindow.document?.querySelector("input");
    // Change the font style from paragraph to header 1.
    await contains(".o-we-toolbar .btn[name='font_type'].dropdown-toggle").click();
    await waitFor(".btn[name='font_type'].dropdown-toggle.show");
    await contains(".dropdown-menu [name='h2']").click();
    iframeEl = queryOne(".o-we-toolbar [name='font_size'] iframe");
    newInputEl = iframeEl.contentWindow.document?.querySelector("input");
    expect(newInputEl).toBe(inputEl); // The input shouldn't have been changed.
});

test("should apply default table classes on paste", async () => {
    const { getEditor } = await setupHTMLBuilder(`<p><br></p>`);
    const editor = getEditor();
    const p = editor.document.querySelector("p");
    editor.shared.selection.focusEditable();
    editor.shared.selection.setSelection({
        anchorNode: p,
        anchorOffset: 0,
    });
    pasteHtml(editor, `<table><tr><td>1234</td></tr></table>`);
    expect(editor.document.querySelector("table")).toHaveClass("table table-bordered o_table");
});

test("Reset transform button should appear after transforming image", async () => {
    onRpc("/html_editor/get_image_info", async () => ({}));

    const { getEditor } = await setupHTMLBuilder(`
        <section>
            <div class="o_not_editable">
                <img style="width: 20%;" class="o_editable_media" src="${dummyBase64Img}"/>
            </div>
        </section>
    `);
    const editor = getEditor();
    const img = editor.editable.querySelector("img");
    await click(img);
    await expectElementCount("[data-action-id=transformImage]", 1);
    await animationFrame();
    await click("[data-action-id=transformImage]");
    await expectElementCount(".transfo-container", 1);
    const rotateBtn = queryOne(".transfo-controls [data-icon='rotate_right']");
    const btnRect = rotateBtn.getBoundingClientRect(rotateBtn);
    await manuallyDispatchProgrammaticEvent(rotateBtn, "pointerdown", {
        clientX: btnRect.left + 5,
        clientY: btnRect.top + 5,
    });
    await manuallyDispatchProgrammaticEvent(rotateBtn, "pointermove", {
        clientX: btnRect.left + 50,
        clientY: btnRect.top + 50,
    });
    await manuallyDispatchProgrammaticEvent(rotateBtn, "pointerup", {
        clientX: btnRect.left + 50,
        clientY: btnRect.top + 50,
    });
    expect(img.style.transform).not.toEqual("");
    await expectElementCount("[data-action-id=resetTransformImage]", 1);
    await animationFrame();
    await click("button[data-icon='undo']");
    expect(img.style.transform).toEqual("");
});

describe("toolbar dropdowns", () => {
    const setup = async () => {
        const { getEditor } = await setupHTMLBuilder(`<p>abc</p>`);
        const editor = getEditor();
        const p = editor.editable.querySelector("p");
        setSelection({ anchorNode: p, anchorOffset: 0, focusOffset: 1 });
        await waitFor(".o-we-toolbar");
        await expandToolbar();
        return { editor, p };
    };

    const focusAndClick = async (selector) => {
        const target = await waitFor(selector);
        manuallyDispatchProgrammaticEvent(target, "mousedown");
        manuallyDispatchProgrammaticEvent(target, "focus");
        await animationFrame();
        // Dropdown menu needs another animation frame to be closed after the
        // toolbar is closed.
        await animationFrame();
        expect(target).toBeVisible();
        manuallyDispatchProgrammaticEvent(target, "mouseup");
        manuallyDispatchProgrammaticEvent(target, "click");
    };

    test("list dropdown should close on click", async () => {
        const { editor } = await setup();
        click(".o-we-toolbar .btn[name='list_selector']");
        const bulletedListButtonSelector = ".dropdown-menu button[name='bulleted_list']";
        await focusAndClick(bulletedListButtonSelector);
        await animationFrame();
        expectElementCount(bulletedListButtonSelector, 0);
        expect(!!editor.editable.querySelector("ul li")).toBe(true);
    });

    test("text alignment dropdown should close on click", async () => {
        const { p } = await setup();
        click(".o-we-toolbar .btn[name='text_align']");
        const alignCenterButtonSelector = ".dropdown-menu button[data-icon='format_align_center']";
        await focusAndClick(alignCenterButtonSelector);
        await animationFrame();
        expectElementCount(alignCenterButtonSelector, 0);
        expect(p).toHaveStyle("text-align: center");
    });

    test("font style dropdown should close only after click", async () => {
        const { editor } = await setup();
        click(".o-we-toolbar .btn[name='font_type']");
        await focusAndClick(".dropdown-menu .dropdown-item[name='h2']");
        await animationFrame();
        expect(!!editor.editable.querySelector("h2")).toBe(true);
    });

    test("font size dropdown should close only after click", async () => {
        patchWithCleanup(FontSizePlugin.prototype, {
            get fontSizeItems() {
                return [{ name: "test", className: "test-font-size" }];
            },
        });
        const { p } = await setup();
        click(".o-we-toolbar .btn[name='font_size']");
        await focusAndClick(".dropdown-menu .dropdown-item");
        await animationFrame();
        expect(p.firstChild).toHaveClass("test-font-size");
    });

    test("font selector dropdown should not have normal as an option", async () => {
        await setup();
        click(".o-we-toolbar .btn[name='font_type']");
        await animationFrame();
        expect(".o_font_type_selector_menu .o-dropdown-item[name='div']").toHaveCount(0);
    });
});

describe("font types", () => {
    test("Header 1 Display 1 to 4 are available", async () => {
        const { getEditor } = await setupHTMLBuilder(`<p>abc</p>`);
        const editor = getEditor();
        const p = editor.editable.querySelector("p");
        setSelection({ anchorNode: p, anchorOffset: 0, focusOffset: 1 });
        await waitFor(".o-we-toolbar");
        click(".o-we-toolbar .btn[name='font_type']");
        await waitFor(".o_font_type_selector_menu");
        const expectedButtons = [
            "Header 1 Display 1",
            "Header 1 Display 2",
            "Header 1 Display 3",
            "Header 1 Display 4",
        ];
        expectedButtons.forEach((button) => {
            expect(`.o_font_type_selector_menu .o-dropdown-item:contains('${button}')`).toHaveCount(
                1
            );
        });
    });
    test("'Light' is available", async () => {
        const { getEditor } = await setupHTMLBuilder(`<p>abc</p>`);
        const editor = getEditor();
        const p = editor.editable.querySelector("p");
        setSelection({ anchorNode: p, anchorOffset: 0, focusOffset: 1 });
        await waitFor(".o-we-toolbar");
        click(".o-we-toolbar .btn[name='font_type']");
        await waitFor(".o_font_type_selector_menu");
        expect(`.o_font_type_selector_menu .o-dropdown-item:contains('Light')`).toHaveCount(1);
        click(".o_font_type_selector_menu .o-dropdown-item:contains('Light')");
        await waitForNone(".o_font_type_selector_menu");
        expect(".o-we-toolbar .btn[name='font_type']").toHaveText("Light");
        expect(editor.editable.querySelector("p")).toHaveClass("lead");
    });
    test("'Light' can be applied to a list item", async () => {
        const { getEditor } = await setupHTMLBuilder(`<ul><li>abc</li></ul>`);
        const editor = getEditor();
        const li = editor.editable.querySelector("li");
        setSelection({ anchorNode: li, anchorOffset: 0, focusOffset: 1 });
        await waitFor(".o-we-toolbar");
        click(".o-we-toolbar .btn[name='font_type']");
        await waitFor(".o_font_type_selector_menu");
        click(".o_font_type_selector_menu .o-dropdown-item:contains('Light')");
        await waitForNone(".o_font_type_selector_menu");
        expect(".o-we-toolbar .btn[name='font_type']").toHaveText("Light");
        expect(editor.editable.querySelector("li > p")).toHaveClass("lead");
    });
    test("'Small' is available", async () => {
        const { getEditor } = await setupHTMLBuilder(`<p>abc</p>`);
        const editor = getEditor();
        const p = editor.editable.querySelector("p");
        setSelection({ anchorNode: p, anchorOffset: 0, focusOffset: 1 });
        await waitFor(".o-we-toolbar");
        click(".o-we-toolbar .btn[name='font_type']");
        await waitFor(".o_font_type_selector_menu");
        expect(`.o_font_type_selector_menu .o-dropdown-item:contains('Small')`).toHaveCount(1);
        click(".o_font_type_selector_menu .o-dropdown-item:contains('Small')");
        await waitForNone(".o_font_type_selector_menu");
        expect(".o-we-toolbar .btn[name='font_type']").toHaveText("Small");
        expect(editor.editable.querySelector("p")).toHaveClass("small");
    });

    test("Should not be able to change tag of `o_savable` element", async () => {
        const { getEditor } = await setupHTMLBuilder(`<h1 class="o_savable">abcd</h1>`);
        const editor = getEditor();
        const h1 = editor.editable.querySelector("h1");
        setSelection({ anchorNode: h1, anchorOffset: 0, focusOffset: 1 });
        await waitFor(".o-we-toolbar");
        await expandToolbar();
        expect(".o-we-toolbar .btn[name='font']").toHaveCount(0);
    });

    test("should cleanup whitespace after last element removal", async () => {
        const { getEditor } = await setupHTMLBuilder(`
            <section class="test_snippet" data-snippet="s_test" data-name="Test">
                <p>Content to remove</p>
            </section>
        `);
        const editor = getEditor();
        const emptyStructureEl = editor.editable.querySelector(".oe_empty");
        // The snippet is surrounded by new line text nodes.
        expect(emptyStructureEl.childNodes.length).toBe(3);
        await contains(":iframe .test_snippet").click();
        await contains(".overlay .oe_snippet_remove").click();
        expect(emptyStructureEl.childNodes.length).toBe(0);
    });
});

test("should not insert block element at root editable span", async () => {
    const { getEditor } = await setupHTMLBuilder("", {
        headerContent: `<span style="display: block" contenteditable="true" class="test-target">Hello</span>`,
    });
    setSelection({ anchorNode: queryOne(":iframe .test-target"), anchorOffset: 1 });
    pasteHtml(getEditor(), `!`);
    expect(":iframe .test-target").toHaveInnerHTML("Hello!");
});

describe("font size", () => {
    test("should allow font size up to 400px in website", async () => {
        const { getEditor } = await setupHTMLBuilder(`<p>abc</p>`);
        const editor = getEditor();
        const p = editor.editable.querySelector("p");
        setSelection({ anchorNode: p, anchorOffset: 0, focusOffset: 1 });
        await waitFor(".o-we-toolbar button[name='font_size'] iframe");

        const iframeEl = queryOne(".o-we-toolbar button[name='font_size'] iframe");
        const inputEl = iframeEl.contentWindow.document?.querySelector("input");
        await contains(inputEl).click();
        await animationFrame();

        // Simulate entering a font size greater than 400px (frontent limit)
        inputEl.value = 450;
        await manuallyDispatchProgrammaticEvent(inputEl, "input", {
            inputType: "insertText",
        });
        await advanceTime(200);
        // Displays correct input value entered by user
        expect(inputEl).toHaveValue(450);

        inputEl.blur();
        await animationFrame();
        // Value that clamped to the frontend limit after blur
        expect(inputEl).toHaveValue(400);
    });
});
