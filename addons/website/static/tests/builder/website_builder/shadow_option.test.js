import { addBuilderOption } from "@html_builder/../tests/helpers";
import { advanceTime, animationFrame, expect, queryFirst, test } from "@odoo/hoot";
import { xml } from "@odoo/owl";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    mockThemeRpcs,
    setupWebsiteBuilder,
    waitForThemeReveal,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();
test("bootstrap shadow controls in the theme tab of website builder", async () => {
    mockThemeRpcs();
    await setupWebsiteBuilder("");
    const rootStyle = queryFirst(":iframe html").style;

    await contains("#theme-tab").click();
    await contains("[data-action-param='box-shadow-offset-x'] input").edit("100");
    expect(rootStyle.getPropertyValue("--box-shadow-offset-x")).toBe("6.25rem");

    await contains("div.o_hb_row_label:contains('Normal')").click();
    await contains("div[data-label='Color'] button.o_we_color_preview").click();
    await contains("div.o_popover button.o_color_button[data-color='#FF0000']").click();
    expect(rootStyle.getPropertyValue("--box-shadow-color")).toBe("#FF0000");
    // Previewed live, without a compile.
    expect.verifySteps([]);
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
