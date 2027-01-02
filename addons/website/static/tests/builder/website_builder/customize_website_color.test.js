import { beforeEach, expect, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-dom";
import { xml } from "@odoo/owl";
import { addBuilderOption } from "@html_builder/../tests/helpers";
import { contains, defineModels, models, onRpc } from "@web/../tests/web_test_helpers";
import { getIframeInput } from "@html_editor/../tests/_helpers/iframe_input";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

beforeEach(() => {
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`
            <BuilderColorPicker
                enabledTabs="['theme', 'custom', 'gradient']"
                preview="false"
                defaultColor="''"
                action="'customizeWebsiteColor'"
                actionParam="{
                    mainParam: 'test-custom',
                    gradientColor: 'test-gradient',
                    combinationColor: 'test',
                    nullValue: 'NULL',
                }"
            />
        `,
    });
});

test("BuilderColorPicker with action “customizeWebsiteColor” is correctly displayed", async () => {
    class WebsiteAssets extends models.Model {
        _name = "website.assets";
        make_scss_customization(location, changes) {
            expect.step(`${location} ${JSON.stringify(changes)}`);
        }
    }
    defineModels([WebsiteAssets]);

    let def = Promise.withResolvers();
    onRpc("/website/theme_customize_bundle_reload", async (request) => {
        expect.step("asset reload");
        def.resolve();
        return "";
    });
    await setupWebsiteBuilder(`<div class="test-options-target">b</div>`, {
        loadIframeBundles: true,
    });
    await contains(":iframe .test-options-target").click();
    await animationFrame();
    expect(".o_hb_tab_content > .o_customize_tab").toHaveCount(1);

    expect.step("set preset");
    await contains("button.o_we_color_preview").click();
    await contains("button[data-color='o_cc4'").click();
    // Should wait for 2 ticks (debounced): customizeWebsiteColors, reloadBundles
    await def.promise;
    expect.verifySteps([
        "set preset",
        '/website/static/src/scss/options/colors/user_color_palette.scss {"test-custom":"NULL","test":4}',
        '/website/static/src/scss/options/user_values.scss {"test-gradient":"NULL"}',
        "asset reload",
    ]);

    def = Promise.withResolvers();
    // Setting solid color does not impact preset
    expect.step("set solid color");
    await contains("button.o_we_color_preview").click();
    await contains("button.custom-tab").click();
    await contains("button[data-color='400']").click();
    // Should wait for 2 ticks (debounced): customizeWebsiteColors, reloadBundles
    await def.promise;
    expect.verifySteps([
        "set solid color",
        '/website/static/src/scss/options/colors/user_color_palette.scss {"test-custom":"#CED4DA"}',
        '/website/static/src/scss/options/user_values.scss {"test-gradient":"NULL"}',
        "asset reload",
    ]);

    def = Promise.withResolvers();
    // Setting preset does not impact solid color
    expect.step("set preset on solid color");
    await contains("button.o_we_color_preview").click();
    await contains("button.theme-tab").click();
    await contains("button[data-color='o_cc3'").click();
    // Should wait for 2 ticks (debounced): customizeWebsiteColors, reloadBundles
    await def.promise;
    expect.verifySteps([
        "set preset on solid color",
        '/website/static/src/scss/options/colors/user_color_palette.scss {"test-custom":"NULL","test":3}',
        '/website/static/src/scss/options/user_values.scss {"test-gradient":"NULL"}',
        "asset reload",
    ]);

    def = Promise.withResolvers();
    // Setting gradient does not impact preset
    expect.step("set gradient");
    await contains("button.o_we_color_preview").click();
    await contains("button.gradient-tab").click();
    await contains("button.o_gradient_color_button").click();
    // Should wait for 3 ticks (debounced): customizeWebsiteColors, customizeWebsiteVariables, reloadBundles
    await def.promise;
    expect.verifySteps([
        "set gradient",
        '/website/static/src/scss/options/colors/user_color_palette.scss {"test-custom":"NULL"}',
        '/website/static/src/scss/options/user_values.scss {"test-gradient":"linear-gradient(135deg, rgb(255, 204, 51) 0%, rgb(226, 51, 255) 100%)"}',
        "asset reload",
    ]);

    def = Promise.withResolvers();
    // Setting preset does not impact gradient
    expect.step("set preset on gradient");
    await contains("button.o_we_color_preview").click();
    await contains("button.theme-tab").click();
    await contains("button[data-color='o_cc4'").click();
    // Should wait for 2 ticks (debounced): customizeWebsiteColors, reloadBundles
    await def.promise;
    expect.verifySteps([
        "set preset on gradient",
        '/website/static/src/scss/options/colors/user_color_palette.scss {"test-custom":"NULL","test":4}',
        '/website/static/src/scss/options/user_values.scss {"test-gradient":"NULL"}',
        "asset reload",
    ]);

    def = Promise.withResolvers();
    // Clear clears everything
    expect.step("reset");
    await contains("button.o_we_color_preview").click();
    await contains(".o_font_color_selector [data-icon='delete'].oi-filled").click();
    // Should wait for 3 ticks (debounced): customizeWebsiteColors, customizeWebsiteVariables, reloadBundles
    await def.promise;
    expect.verifySteps([
        "reset",
        '/website/static/src/scss/options/colors/user_color_palette.scss {"test-custom":"NULL","test":"NULL"}',
        '/website/static/src/scss/options/user_values.scss {"test-gradient":"NULL"}',
        "asset reload",
    ]);

    await contains('.o_hb_snippets_tabs button[data-name="theme"]').click();
    await contains(".o_hb_tab_content .o_hb_theme_color_slider_btn").click();
    await contains(
        '.o_hb_sliding_panel_content button[aria-controls^="builder_collapse_content_"]'
    ).click();
    await contains(
        '.o_hb_sliding_panel_content div[data-label="Background"] .o_we_color_preview'
    ).click();
    await contains(".o_hb_colorpicker .custom-tab").click();
    const hexInputEl = await getIframeInput(
        ".o_font_color_selector .o_color_picker_inputs iframe.o_hex_iframe",
        "input[name='hex_input']"
    );
    await contains(hexInputEl).edit("#77FF006E");
    await expect.waitForSteps([
        '/website/static/src/scss/options/colors/user_color_palette.scss {"o-cc1-bg":"#77FF006E"}',
        '/website/static/src/scss/options/user_values.scss {"o-cc1-bg-gradient":"null"}',
        "asset reload",
    ]);
    const colorPresetEl = document.querySelector("div .o_cc_preview_wrapper div");
    const presetElStyles = window.getComputedStyle(colorPresetEl, "::before");
    expect(presetElStyles.backgroundImage).toInclude("transparent.png");
    expect(presetElStyles.backgroundSize).toInclude("32px");
});

test("Undo and redo restore the previous theme color and the color set over it", async () => {
    const iframeRootStyle = () =>
        document.querySelector(".o_iframe_container iframe").contentDocument.documentElement.style;
    const getVariable = (name) => iframeRootStyle().getPropertyValue(`--${name}`);

    class WebsiteAssets extends models.Model {
        _name = "website.assets";
        make_scss_customization(location, changes) {
            for (const [key, value] of Object.entries(changes)) {
                if (value === "NULL") {
                    // A null value unsets the variable in the compiled SCSS.
                    iframeRootStyle().removeProperty(`--${key}`);
                } else {
                    iframeRootStyle().setProperty(`--${key}`, String(value));
                }
            }
        }
    }
    defineModels([WebsiteAssets]);

    onRpc("/website/theme_customize_bundle_reload", async () => {
        expect.step("asset reload");
        return "";
    });
    await setupWebsiteBuilder(`<div class="test-options-target">b</div>`, {
        loadIframeBundles: true,
    });
    await contains(":iframe .test-options-target").click();

    const pickColor = async (tab, color) => {
        await contains("button.o_we_color_preview").click();
        await contains(`button.${tab}-tab`).click();
        await contains(`button${color}`).click();
        await expect.waitForSteps(["asset reload"]);
    };
    const clickHistoryButton = async (button) => {
        await contains(`.o_hb_snippets_top_actions [data-icon="${button}"]`).click();
        await expect.waitForSteps(["asset reload"]);
    };
    const gradientColor = "linear-gradient(135deg, rgb(255, 204, 51) 0%, rgb(226, 51, 255) 100%)";
    const expectColors = (theme, custom, gradient) => {
        expect(getVariable("test")).toBe(theme);
        expect(getVariable("test-custom")).toBe(custom);
        expect(getVariable("test-gradient")).toBe(gradient);
    };
    const expectPickerColor = async (style) => {
        await animationFrame(); // Wait for the picker to update its preview color.
        expect("button.o_we_color_preview").toHaveAttribute("style", style);
    };

    await pickColor("theme", "[data-color='o_cc4']");

    // Theme color over a gradient set over a theme color.
    await pickColor("gradient", ".o_gradient_color_button");
    await pickColor("theme", "[data-color='o_cc2']");
    await clickHistoryButton("undo");
    expectColors("4", "", gradientColor);
    await expectPickerColor(`background-image: ${gradientColor};`);

    // Theme color over a custom color set over a theme color.
    await pickColor("custom", "[data-color='400']");
    await pickColor("theme", "[data-color='o_cc2']");
    await clickHistoryButton("undo");
    expectColors("4", "#CED4DA", "");
    await expectPickerColor("background-color: rgb(206, 212, 218);");
    await clickHistoryButton("redo");
    expectColors("2", "", "");

    // Theme color over a theme color.
    await pickColor("theme", "[data-color='o_cc3']");
    await clickHistoryButton("undo");
    expectColors("2", "", "");
    await expectPickerColor(
        "background-color: var(--hb-cp-o-cc2-bg); background-image: var(--hb-cp-o-cc2-bg-gradient);"
    );
    await clickHistoryButton("redo");
    expectColors("3", "", "");
});

test("Setting a gradient also saves its average color with `saveGradientAverage`", async () => {
    addBuilderOption({
        selector: ".test-average-target",
        template: xml`
            <BuilderColorPicker
                enabledTabs="['solid', 'gradient']"
                preview="false"
                action="'customizeWebsiteColor'"
                actionParam="{
                    mainParam: 'test-custom',
                    gradientColor: 'test-gradient',
                    saveGradientAverage: true,
                }"
            />
        `,
    });
    class WebsiteAssets extends models.Model {
        _name = "website.assets";
        make_scss_customization(location, changes) {
            expect.step(changes);
        }
    }
    defineModels([WebsiteAssets]);
    onRpc("/website/theme_customize_bundle_reload", () => {
        expect.step("asset reload");
        return "";
    });
    await setupWebsiteBuilder(`<div class="test-average-target">b</div>`);
    await contains(":iframe .test-average-target").click();

    await contains("button.o_we_color_preview").click();
    await contains("button.gradient-tab").click();
    await contains("button.o_gradient_color_button").click();
    await expect.waitForSteps([
        // Average of rgb(255, 204, 51) and rgb(226, 51, 255)
        { "test-custom": "#F18099" },
        {
            "test-gradient":
                "linear-gradient(135deg, rgb(255, 204, 51) 0%, rgb(226, 51, 255) 100%)",
        },
        "asset reload",
    ]);

    // The average color must not remain once a solid color is chosen.
    await contains("button.o_we_color_preview").click();
    await contains("button.solid-tab").click();
    await contains("button[data-color='#FF0000']").click();
    await expect.waitForSteps([
        { "test-custom": "#FF0000" },
        { "test-gradient": "null" },
        "asset reload",
    ]);
});

test("The average color of a gradient supports theme colors and color names", async () => {
    addBuilderOption({
        selector: ".test-average-target",
        template: xml`
            <BuilderColorPicker
                enabledTabs="['solid', 'gradient']"
                preview="false"
                action="'customizeWebsiteColor'"
                actionParam="{
                    mainParam: 'test-custom',
                    gradientColor: 'test-gradient',
                    saveGradientAverage: true,
                }"
            />
        `,
    });
    class WebsiteAssets extends models.Model {
        _name = "website.assets";
        make_scss_customization(location, changes) {
            expect.step(changes);
        }
    }
    defineModels([WebsiteAssets]);
    onRpc("/website/theme_customize_bundle_reload", () => "");
    // The gradients which are used in the page are the first ones of the tab.
    const gradient = "linear-gradient(90deg, var(--test-color), blue)";
    await setupWebsiteBuilder(
        `<div class="test-average-target">b</div>
        <p><font class="text-gradient" style="background-image: ${gradient};">c</font></p>`,
        { styleContent: ":root { --test-color: #ff0000; }" }
    );
    await contains(":iframe .test-average-target").click();

    await contains("button.o_we_color_preview").click();
    await contains("button.gradient-tab").click();
    await contains("button.o_gradient_color_button:first").click();
    await expect.waitForSteps([{ "test-custom": "#800080" }, { "test-gradient": gradient }]);
});
