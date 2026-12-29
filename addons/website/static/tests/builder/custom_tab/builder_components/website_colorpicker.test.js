import { expect, test } from "@odoo/hoot";
import { animationFrame, click } from "@odoo/hoot-dom";
import { xml } from "@odoo/owl";
import { addBuilderOption, waitForEndOfOperation } from "@html_builder/../tests/helpers";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import { getIframeInput } from "@html_editor/../tests/_helpers/iframe_input";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
    waitForThemeReveal,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

test("should apply o_cc color", async () => {
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<BuilderColorPicker styleAction="'background-color'"/>`,
    });
    await setupWebsiteBuilder(`<div class="test-options-target">b</div>`);
    await contains(":iframe .test-options-target").click();
    expect(".o_hb_options_container").toBeDisplayed();
    await contains(".o_hb_bg_options_container .o_we_color_preview").click();
    await click(".o-overlay-item [data-color='o_cc3']");
    await animationFrame();
    expect(":iframe .test-options-target").toHaveClass("test-options-target o_cc o_cc3");
});

test("should remove o_cc color on reset", async () => {
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<BuilderColorPicker styleAction="'background-color'"/>`,
    });
    await setupWebsiteBuilder(`<div class="test-options-target o_cc o_cc3">b</div>`);
    await contains(":iframe .test-options-target").click();
    expect(".o_hb_options_container").toBeDisplayed();
    await contains(".o_hb_bg_options_container .o_we_color_preview").click();
    await click(".o-overlay-item [data-icon='delete'].oi-filled");
    await animationFrame();
    expect(":iframe .test-options-target").toHaveClass("test-options-target");
    expect(":iframe .test-options-target").not.toHaveClass("o_cc o_cc3");
});

test("should have the theme tab", async () => {
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<BuilderColorPicker enabledTabs="['custom', 'theme']" styleAction="'background-color'"/>`,
    });
    await setupWebsiteBuilder(`<div class="test-options-target">b</div>`);
    await contains(":iframe .test-options-target").click();
    expect(".o_hb_options_container").toBeDisplayed();
    await contains(".o_hb_bg_options_container .o_we_color_preview").click();
    expect("button.theme-tab").toHaveCount(1);
    await contains("button.theme-tab").click();
    await contains(".o_hb_color_combination_button[data-color='o_cc1']").click();
    await contains(".o_hb_bg_options_container .o_we_color_preview").click();
    await contains("button.theme-tab").click();
    expect(".o_hb_color_combination_button[data-color='o_cc1']").toHaveClass("selected");
});

test("should work with color transition", async () => {
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<BuilderColorPicker styleAction="'color'" enabledTabs="['custom']" />`,
    });
    await setupWebsiteBuilder(`<div class="test-options-target">b</div>`, {
        // The CSS for the class "o_we_force_no_transition" is needed
        loadIframeBundles: true,
        styleContent:
            ".test-options-target { color: #FF0000; transition: color 0.15s ease-in-out; }",
        enableIframeTransitions: true,
    });

    await contains(":iframe .test-options-target").click();
    await contains(".o_hb_bg_options_container .o_we_color_preview").click();
    const hexInputEl = await getIframeInput(
        ".o_font_color_selector .o_color_picker_inputs iframe.o_hex_iframe",
        "input[name='hex_input']"
    );
    await contains(hexInputEl).edit("#0000FF");
    await waitForEndOfOperation();
    expect(":iframe .test-options-target").toHaveStyle("color: rgb(0, 0, 255)");
    await contains(".o_hb_bg_options_container .o_we_color_preview").click();
    await waitForEndOfOperation();
    expect(":iframe .test-options-target").toHaveStyle("color: rgb(0, 0, 255)");
});

test("should not allow editing color combinations as restricted editor", async () => {
    onRpc("has_group", ({ args }) => args[1] !== "website.group_website_designer");
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<BuilderColorPicker enabledTabs="['custom', 'theme']" styleAction="'background-color'"/>`,
    });
    await setupWebsiteBuilder(`<div class="test-options-target">b</div>`);
    await contains(":iframe .test-options-target").click();
    await contains(".o_hb_bg_options_container .o_we_color_preview").click();
    await contains("button.theme-tab").click();
    expect("[data-color='o_cc1']").toHaveCount(1);
    expect(".o_hb_theme_tab_link").toHaveCount(0);
});

test("should support colors defined using the color function", async () => {
    addBuilderOption({
        selector: ".test-color",
        template: xml`<BuilderColorPicker enabledTabs="['custom']" styleAction="'background-color'" />`,
    });
    await setupWebsiteBuilder(
        `<div class="test-color" style="background-color: color(srgb 0.4 0.2 0.8 / 0.4);">Test Color</div>`
    );
    await contains(":iframe .test-color").click();
    expect(".o_hb_options_container button.o_we_color_preview").toHaveStyle({
        backgroundColor: "rgba(102, 50, 205, 0.4)",
    });
    await contains(".o_hb_options_container button.o_we_color_preview").click();
    expect(".o_colorpicker_section button.o_color_button[data-color='#6632CD66']").toHaveCount(1);
});

test("highlights the color preset that was edited", async () => {
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<BuilderColorPicker enabledTabs="['custom', 'theme']" styleAction="'background-color'"/>`,
    });
    await setupWebsiteBuilder(`<div class="test-options-target">b</div>`);

    await contains(":iframe .test-options-target").click();
    await contains(".o_hb_bg_options_container .o_we_color_preview").click();
    await contains("[data-color='o_cc3'] + .o_hb_theme_tab_link").click();

    await waitForThemeReveal();
    expect(".o_hb_row:has(.o_cc3)").toHaveClass("o_hb_row_highlight");
    expect(".o_hb_row:has(.o_cc3) + .o_hb_collapse_content").toHaveCount(1);
});
