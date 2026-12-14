import { expect, test } from "@odoo/hoot";
import {
    advanceTime,
    animationFrame,
    press,
    queryAll,
    queryFirst,
    waitFor,
    waitForNone,
} from "@odoo/hoot-dom";
import { redo, undo } from "@html_editor/../tests/_helpers/user_actions";
import { contains, getService, onRpc } from "@web/../tests/web_test_helpers";
import { AddPageDialog } from "@website/components/dialog/add_page_dialog";
import {
    defineWebsiteModels,
    mockThemeRpcs,
    saveWebsite,
    setupWebsiteBuilder,
    setupWebsiteBuilderWithDummySnippet,
    USER_VALUES_URL as USER_VALUES,
    waitForSnippetDialog,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

// The preview of a base font size of 8px (see `mockThemeRpcs`).
const FONT_SIZE_PREVIEW = 'preview user_values.scss {"font-size-base":"0.5rem"}';

// The preview CSS answers, in order (each a CSS or its promise).
function mockPreviewCSS(...responses) {
    onRpc("/website/theme_preview_css", async () => ({
        css: await responses.shift(),
        font_urls: [],
    }));
}

// The number box of an option.
function numberInput(variable) {
    return `[data-action-param='${variable}'] input.o_hb_input_number`;
}

// As the preview CSS prints it (see `mockThemeRpcs`).
function getPreviewedValue(variable, iframeSelector = "") {
    const htmlEl = queryFirst(`${iframeSelector} :iframe html`.trim());
    return getComputedStyle(htmlEl).getPropertyValue(`--${variable}`).trim();
}

test("theme tab: a value is previewed, undone, redone and written on save", async () => {
    mockThemeRpcs();
    await setupWebsiteBuilder("");
    await contains("#theme-tab").click();

    await contains(numberInput("font-size-base")).edit("8");
    await expect.waitForSteps([FONT_SIZE_PREVIEW]);
    expect(getPreviewedValue("font-size-base")).toBe("0.5rem");

    // Nothing pending anymore: the saved CSS is back, nothing to compile.
    await contains(".o_hb_snippets_top_actions button[data-icon='undo']").click();
    expect(getPreviewedValue("font-size-base")).toBe("");
    expect(":iframe style.o_theme_preview_css").toHaveCount(0);

    await contains(".o_hb_snippets_top_actions button[data-icon='redo']").click();
    await expect.waitForSteps([FONT_SIZE_PREVIEW]);
    expect(getPreviewedValue("font-size-base")).toBe("0.5rem");

    await saveWebsite();
    expect.verifySteps([`${USER_VALUES} {"font-size-base":"0.5rem"}`]);
});

test("theme tab: the preview CSS replaces the frontend bundle's", async () => {
    mockThemeRpcs();
    await setupWebsiteBuilder("", { loadIframeBundles: true });
    await contains("#theme-tab").click();
    const linkSelector = ":iframe link[href*='web.assets_frontend']";
    expect(linkSelector).toHaveCount(1);

    await contains(numberInput("font-size-base")).edit("8");
    await expect.waitForSteps([FONT_SIZE_PREVIEW]);
    expect(queryFirst(linkSelector).sheet.disabled).toBe(true);
    // In the bundle's place, before the stylesheets that come after it.
    expect(queryFirst(linkSelector).nextElementSibling).toHaveClass("o_theme_preview_css");

    await contains(".o_hb_snippets_top_actions button[data-icon='undo']").click();
    expect(queryFirst(linkSelector).sheet.disabled).toBe(false);
    expect(":iframe style.o_theme_preview_css").toHaveCount(0);
});

test("theme tab: the latest preview CSS wins", async () => {
    const firstCSS = Promise.withResolvers();
    mockPreviewCSS(firstCSS.promise, ":root { --font-size-base: 0.75rem; }");
    const { getEditor } = await setupWebsiteBuilder("");
    const { customizeWebsiteVariables } = getEditor().shared.customizeWebsite;

    const firstChange = customizeWebsiteVariables({ "font-size-base": "0.5rem" });
    await customizeWebsiteVariables({ "font-size-base": "0.75rem" });
    expect(getPreviewedValue("font-size-base")).toBe("0.75rem");
    // The first CSS comes back last: dropped.
    firstCSS.resolve(":root { --font-size-base: 0.5rem; }");
    await firstChange;
    expect(getPreviewedValue("font-size-base")).toBe("0.75rem");
});

test("theme tab: undo blocks the UI while the preview compiles", async () => {
    const undoCSS = Promise.withResolvers();
    mockPreviewCSS(":root {}", ":root {}", undoCSS.promise);
    await setupWebsiteBuilder("", { loadIframeBundles: true });
    await contains("#theme-tab").click();
    await contains(numberInput("font-size-base")).edit("8");
    await contains(numberInput("font-size-base")).edit("12");

    await contains(".o_hb_snippets_top_actions button[data-icon='undo']").click();
    await advanceTime(500); // the loading effect's delay
    expect(":iframe .o_loading_screen.o_we_ui_loading").toHaveCount(1);
    expect(".o_blockUI").toHaveCount(1);
    undoCSS.resolve(":root {}");
    await animationFrame();
    expect(":iframe .o_loading_screen").toHaveCount(0);
    expect(".o_blockUI").toHaveCount(0);
});

test("theme tab: the snippets' previews show the pending values", async () => {
    mockThemeRpcs();
    await setupWebsiteBuilderWithDummySnippet();
    await contains("#theme-tab").click();
    await contains(numberInput("font-size-base")).edit("8");
    await expect.waitForSteps([FONT_SIZE_PREVIEW]);

    await contains("#blocks-tab").click();
    await contains("[data-snippet-group='a'] .o_snippet_thumbnail_area").click();
    await waitForSnippetDialog();
    expect(getPreviewedValue("font-size-base", ".o_add_snippet_dialog")).toBe("0.5rem");
});

test("theme tab: the colors preview shows the pending values", async () => {
    mockThemeRpcs();
    await setupWebsiteBuilder("");
    await contains("#theme-tab").click();
    await contains(numberInput("font-size-base")).edit("8");
    await expect.waitForSteps([FONT_SIZE_PREVIEW]);

    await contains(".o_hb_theme_color_slider_btn").click();
    await contains(".o_theme_tab button[title='Colors preview']").click();
    await waitFor(".o_theme_colors_preview_dialog :iframe style.o_theme_preview_css");
    expect(getPreviewedValue("font-size-base", ".o_theme_colors_preview_dialog")).toBe("0.5rem");
});

test("theme tab: the Add a page previews show the pending values", async () => {
    mockThemeRpcs();
    onRpc("/website/get_new_page_templates", () => [
        { id: "basic", title: "Basic", templates: [{ key: "a", template: '<div id="wrap"/>' }] },
    ]);
    await setupWebsiteBuilder("");
    await contains("#theme-tab").click();
    await contains(numberInput("font-size-base")).edit("8");
    await expect.waitForSteps([FONT_SIZE_PREVIEW]);

    // As from the Edit Menu dialog, for a menu item without a page.
    getService("dialog").add(AddPageDialog, { websiteId: 1 });
    await waitFor(".o_page_template :iframe style.o_theme_preview_css");
    expect(getPreviewedValue("font-size-base", ".o_page_template")).toBe("0.5rem");
});

test("theme tab: the pending values stay on top of a bundle reload", async () => {
    mockThemeRpcs();
    const { getEditor } = await setupWebsiteBuilder("", { loadIframeBundles: true });
    const linkSelector = ":iframe link[href*='web.assets_frontend']";
    const bundleURL = queryFirst(linkSelector).getAttribute("href");
    onRpc("/website/theme_customize_bundle_reload", () => ({
        "web.assets_frontend": [bundleURL],
        font_urls: [],
    }));
    await contains("#theme-tab").click();
    await contains(numberInput("font-size-base")).edit("8");
    await expect.waitForSteps([FONT_SIZE_PREVIEW]);

    // As after a write outside the editor (e.g. by the AI website builder).
    await getEditor().shared.customizeWebsite.reloadBundles();
    expect.verifySteps([FONT_SIZE_PREVIEW]);
    expect(queryAll(linkSelector).map((el) => el.sheet.disabled)).toEqual([true]);
    expect(getPreviewedValue("font-size-base")).toBe("0.5rem");
});

test("theme tab: the weights of a font only pending are available", async () => {
    // The import makes the stylesheet wait for a request, as a real font's does.
    const stylesheet =
        `@import url("${location.origin}/web/static/src/css/hover_text_color.css");` +
        "@font-face { font-family: Raleway; font-weight: 700; src: local(Raleway); }";
    onRpc("/website/theme_preview_css", () => ({
        css: ":root { --headings-font: 'Raleway'; }",
        font_urls: [`data:text/css,${encodeURIComponent(stylesheet)}`],
    }));
    const { getEditor } = await setupWebsiteBuilder("");
    await contains("#theme-tab").click();

    await getEditor().shared.customizeWebsite.customizeWebsiteVariables({
        "headings-font": "'Raleway'",
    });
    await animationFrame();
    await contains(
        "[data-container-title='Headings'] [data-label='Font Weight'] .dropdown-toggle"
    ).click();
    expect(".o_popover [data-action-value='700']").toHaveCount(1);
});

test("theme tab: discard writes nothing", async () => {
    mockThemeRpcs();
    await setupWebsiteBuilder("");
    await contains("#theme-tab").click();

    await contains(numberInput("font-size-base")).edit("8");
    await expect.waitForSteps([FONT_SIZE_PREVIEW]);
    await contains(".o_hb_snippets_top_actions [data-action='cancel']").click();
    await contains(".modal-content button.btn-primary").click();
    await waitForNone(".o_hb_snippets_top_actions");
    expect.verifySteps([]);
});

test("theme tab: a view switch saves the pending values", async () => {
    mockThemeRpcs();
    onRpc("/website/theme_customize_data", () => {
        expect.step("views written");
    });
    await setupWebsiteBuilder("");
    await contains("#theme-tab").click();

    await contains(numberInput("font-size-base")).edit("8");
    await expect.waitForSteps([FONT_SIZE_PREVIEW]);
    // Saved and reloaded, without compiling a preview first.
    await contains("[data-label='Show Header'] input[type='checkbox']").click();
    await expect.waitForSteps(["views written", `${USER_VALUES} {"font-size-base":"0.5rem"}`]);
});

// A live value: set inline on the page's root, without a compile.
const LINE_HEIGHT = numberInput("body-line-height");

function getInlineValue(variable, iframeSelector = "") {
    const htmlEl = queryFirst(`${iframeSelector} :iframe html`.trim());
    return htmlEl.style.getPropertyValue(`--${variable}`);
}

test("theme tab: a live value is set inline, undone, redone and written on save", async () => {
    mockThemeRpcs();
    await setupWebsiteBuilder("");
    await contains("#theme-tab").click();

    await contains(LINE_HEIGHT).edit("2");
    expect(getInlineValue("body-line-height")).toBe("2");
    await contains(".o_hb_snippets_top_actions button[data-icon='undo']").click();
    expect(getInlineValue("body-line-height")).toBe("");
    await contains(".o_hb_snippets_top_actions button[data-icon='redo']").click();
    expect(getInlineValue("body-line-height")).toBe("2");
    expect.verifySteps([]);

    await saveWebsite();
    expect.verifySteps([`${USER_VALUES} {"body-line-height":"2"}`]);
});

test("theme tab: a live value is previewed while typing", async () => {
    mockThemeRpcs();
    await setupWebsiteBuilder("");
    await contains("#theme-tab").click();

    await contains(LINE_HEIGHT).fill("2", { confirm: false });
    expect(getInlineValue("body-line-height")).toBe("2");
    expect.verifySteps([]);
});

test("theme tab: a live value is previewed on hover", async () => {
    mockThemeRpcs();
    await setupWebsiteBuilder("");
    await contains("#theme-tab").click();
    await contains("div.o_hb_row_label:contains('Normal')").click();
    await contains("div[data-label='Color'] button.o_we_color_preview").click();

    await contains(".o_popover button.o_color_button[data-color='#FF0000']").hover();
    expect(getInlineValue("box-shadow-color")).toBe("#FF0000");
    await press("Escape");
    await animationFrame();
    expect(getInlineValue("box-shadow-color")).toBe("");
    expect.verifySteps([]);
});

test("theme tab: a value others derive from is set inline and compiled", async () => {
    mockThemeRpcs();
    await setupWebsiteBuilder("");
    await contains("#theme-tab").click();

    await contains(numberInput("font-size-base")).edit("8");
    expect(getInlineValue("font-size-base")).toBe("0.5rem");
    expect(getInlineValue("o-bs-font-size-base")).toBe("0.5rem");
    await expect.waitForSteps([FONT_SIZE_PREVIEW]);
});

test("theme tab: a value others derive from is only set inline while typing", async () => {
    mockThemeRpcs();
    await setupWebsiteBuilder("");
    await contains("#theme-tab").click();

    await contains(numberInput("font-size-base")).fill("8", { confirm: false });
    expect(getInlineValue("font-size-base")).toBe("0.5rem");
    await animationFrame();
    expect.verifySteps([]);
});

test("theme tab: a step with live and compiled values compiles only the others", async () => {
    mockThemeRpcs();
    const { getEditor } = await setupWebsiteBuilder("");
    const editor = getEditor();

    await editor.shared.customizeWebsite.customizeWebsiteVariables({
        "body-line-height": "2",
        "font-size-base": "0.5rem",
    });
    editor.shared.history.commit();
    expect.verifySteps([FONT_SIZE_PREVIEW]);
    expect(getInlineValue("body-line-height")).toBe("2");

    // Nothing compiled is pending anymore: no compile.
    undo(editor);
    await animationFrame();
    expect(getInlineValue("body-line-height")).toBe("");
    redo(editor);
    await expect.waitForSteps([FONT_SIZE_PREVIEW]);
    expect(getInlineValue("body-line-height")).toBe("2");
});

test("theme tab: a live value's reset goes through the compile", async () => {
    mockThemeRpcs();
    await setupWebsiteBuilder("");
    await contains("#theme-tab").click();
    await contains(LINE_HEIGHT).edit("2");

    await contains(LINE_HEIGHT).clear();
    await expect.waitForSteps(['preview user_values.scss {"body-line-height":"null"}']);
    expect(getInlineValue("body-line-height")).toBe("");

    // Live again: left out of the compile.
    await contains(".o_hb_snippets_top_actions button[data-icon='undo']").click();
    expect(getInlineValue("body-line-height")).toBe("2");
    expect(":iframe style.o_theme_preview_css").toHaveCount(0);
});

test("theme tab: the snippets' previews show the live values", async () => {
    mockThemeRpcs();
    await setupWebsiteBuilderWithDummySnippet();
    await contains("#theme-tab").click();
    await contains(LINE_HEIGHT).edit("2");

    await contains("#blocks-tab").click();
    await contains("[data-snippet-group='a'] .o_snippet_thumbnail_area").click();
    await waitForSnippetDialog();
    expect(getInlineValue("body-line-height", ".o_add_snippet_dialog")).toBe("2");
    expect.verifySteps([]);
});

// prettier-ignore
const PREVIEWED_VALUES = [
    { option: "box-shadow-offset-x", value: "20", element: ".shadow", property: "box-shadow", expected: "rgba(0, 0, 0, 0.12) 20px 4px 16px 0px" },
    { option: "box-shadow-color", value: "#FF0000", picker: "Normal", element: ".shadow", property: "box-shadow", expected: "rgb(255, 0, 0) 0px 4px 16px 0px" },
    { option: "body-line-height", value: "2", element: "p", property: "line-height", expected: "32px" },
    { option: "paragraph-margin-top", value: "20", element: "p", property: "margin-top", expected: "20px" },
    { option: "paragraph-margin-bottom", value: "30", element: "p", property: "margin-bottom", expected: "30px" },
    { option: "headings-margin-top", value: "20", element: "h2", property: "margin-top", expected: "20px" },
    { option: "headings-margin-bottom", value: "30", element: "h1", property: "margin-bottom", expected: "30px" },
    { option: "btn-padding-x", value: "20", element: ".btn", property: "padding-left", expected: "20px" },
    { option: "btn-border-radius", value: "10", element: ".btn", property: "border-top-left-radius", expected: "10px" },
];

for (const { option, value, picker, element, property, expected } of PREVIEWED_VALUES) {
    test(`theme tab: ${option} is previewed live on the page`, async () => {
        mockThemeRpcs();
        await setupWebsiteBuilder(
            `<h1>Title</h1><h2>Subtitle</h2><p>Text</p><a class="btn btn-primary">Button</a><div class="shadow">Shadow</div>`,
            { loadIframeBundles: true }
        );
        await contains("#theme-tab").click();
        expect(`:iframe ${element}`).not.toHaveStyle({ [property]: expected });

        if (picker) {
            await contains(`div.o_hb_row_label:contains('${picker}')`).click();
            await contains("div[data-label='Color'] button.o_we_color_preview").click();
            await contains(`.o_popover button.o_color_button[data-color='${value}']`).click();
        } else {
            await contains(numberInput(option)).edit(value);
        }
        expect(`:iframe ${element}`).toHaveStyle({ [property]: expected });
        expect.verifySteps([]);
    });
}
