import { addBuilderOption } from "@html_builder/../tests/helpers";
import { advanceTime, animationFrame, expect, test } from "@odoo/hoot";
import { xml } from "@odoo/owl";
import { contains, defineModels, models, onRpc } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
    waitForThemeReveal,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();
test("bootstrap shadow controls in the theme tab of website builder", async () => {
    class WebsiteAssets extends models.Model {
        _name = "website.assets";
        make_scss_customization(location, changes) {
            expect.step(`${location} ${JSON.stringify(changes)}`);
        }
    }
    defineModels([WebsiteAssets]);
    onRpc("/website/theme_customize_bundle_reload", async (request) => {
        expect.step("asset reload");
        return "";
    });
    await setupWebsiteBuilder("");

    await contains("#theme-tab").click();
    await contains("[data-action-param='box-shadow-offset-x'] input").fill("100");
    expect.waitForSteps([
        '/website/static/src/scss/options/user_values.scss {"box-shadow-offset-x":"6.25rem"}',
        "asset reload",
    ]);

    await contains("div.o_hb_row_label:contains('Normal')").click();
    await contains("div[data-label='Color'] button.o_we_color_preview").click();
    await contains("div.o_popover button.o_color_button[data-color='#FF0000']").click();
    expect.waitForSteps([
        '/website/static/src/scss/options/user_values.scss {"box-shadow-color":"#FF0000"}',
        "asset reload",
    ]);
});

test("expands and highlights the shadow size that was edited", async () => {
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<ShadowOption/>`,
    });
    await setupWebsiteBuilder(`<div class="test-options-target">b</div>`);

    await contains(":iframe .test-options-target").click();
    await contains("[data-label='Shadow'] .o_hb_select_toggle").click();
    await contains(
        ".o_popover .o_hb_select_dropdown_item:contains('Small') a.o_hb_theme_tab_link"
    ).click();

    await waitForThemeReveal();
    expect(".o_hb_row[data-label='Small']").toHaveClass("o_hb_row_highlight");
    expect(".o_hb_row[data-label='Small'] + .o_hb_collapse_content").toHaveCount(1);
});

test("cancels the targeted row reveal when leaving the theme tab early", async () => {
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<ShadowOption/>`,
    });
    await setupWebsiteBuilder(`<div class="test-options-target">b</div>`);

    await contains(":iframe .test-options-target").click();
    await contains("[data-label='Shadow'] .o_hb_select_toggle").click();
    await contains(
        ".o_popover .o_hb_select_dropdown_item:contains('Small') a.o_hb_theme_tab_link"
    ).click();
    // Switching to another tab takes 400 ms.
    await advanceTime(400);
    await animationFrame();

    // Leave before the 150 ms expand delay of the targeted row elapses.
    await contains("button[data-name='blocks']").click();
    await advanceTime(150);
    expect("button[data-name='blocks']").toHaveClass("active");
});

test("hides the shadow pencils as restricted editor", async () => {
    onRpc("has_group", ({ args }) => args[1] !== "website.group_website_designer");
    addBuilderOption({
        selector: ".test-options-target",
        template: xml`<ShadowOption/>`,
    });
    await setupWebsiteBuilder(`<div class="test-options-target">b</div>`);
    await contains(":iframe .test-options-target").click();
    await contains("[data-label='Shadow'] .o_hb_select_toggle").click();
    expect(".o_popover .o_hb_select_dropdown_item:contains('Small')").toHaveCount(1);
    expect(".o_popover .o_hb_theme_tab_link").toHaveCount(0);
});
