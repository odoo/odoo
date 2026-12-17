import { expect, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import { contains, defineModels, models, onRpc } from "@web/../tests/web_test_helpers";
import { defineWebsiteModels, setupWebsiteBuilder } from "./website_helpers";

defineWebsiteModels();

const styleContent = /*css*/ `
    :root {
        --o-cc1-bg: #ffffff;
        --o-cc1-text: #999999;
    }
    .o_cc1 {
        background-color: var(--o-cc1-bg);
        color: var(--o-cc1-text);
    }
`;

async function checkPage() {
    await contains("button[aria-label='Check accessibility']").click();
}

async function openMarkerPopover() {
    await contains(".modal-footer button").click();
    await contains(":iframe .o_website_accessibility_marker_button").click();
}

test("page check flags the texts lacking contrast, out of the page content", async () => {
    const builder = await setupWebsiteBuilder(
        `<section class="o_cc o_cc1"><p>Faint</p><p style="color: #000000;">Readable</p></section>`,
        { styleContent }
    );
    await checkPage();
    expect(".o_website_accessibility_checker_dialog .alert-warning").toHaveText(
        /Texts with low contrast: 1\./
    );
    expect(".o_website_accessibility_checker_dialog").toHaveText(
        /Texts over an image, a video or a gradient are not checked/
    );
    expect(":iframe .o_website_accessibility_marker").toHaveCount(1);
    expect(":iframe #wrapwrap .o_website_accessibility_marker").toHaveCount(0);
    expect(builder.getEditor().shared.history.canUndo()).toBe(false);

    await openMarkerPopover();
    expect(".o_popover .o_website_contrast_fix_popover > span:first").toHaveText(
        "Contrast: 2.84:1 (minimum 4.5:1)"
    );
    expect(".o_popover .o_website_contrast_fix_swatch:last").toHaveAttribute("title", "#757575");

    await checkPage();
    expect(":iframe .o_website_accessibility_marker").toHaveCount(0);
});

test("page check applies the suggested theme color", async () => {
    class WebsiteAssets extends models.Model {
        _name = "website.assets";
        make_scss_customization(location, changes) {
            expect.step(`${location} ${JSON.stringify(changes)}`);
        }
    }
    defineModels([WebsiteAssets]);
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    await setupWebsiteBuilder(`<section class="o_cc o_cc1"><p>Faint</p></section>`, {
        styleContent,
    });
    await checkPage();
    await openMarkerPopover();
    await contains(".o_popover .o_website_contrast_fix_popover button").click();
    expect.verifySteps([
        '/website/static/src/scss/options/colors/user_color_palette.scss {"o-cc1-text":"#757575"}',
    ]);
});

test("page check hides the quick fixes when they are disabled", async () => {
    await setupWebsiteBuilder(`<section class="o_cc o_cc1"><p>Faint</p></section>`, {
        styleContent,
    });
    await checkPage();
    await contains(".o_website_accessibility_checker_dialog input[type=checkbox]").click();
    await openMarkerPopover();
    expect(".o_popover .o_website_contrast_fix_popover > span:first").toHaveText(
        "Contrast: 2.84:1 (minimum 4.5:1)"
    );
    expect(".o_popover .o_website_contrast_fix_swatch").toHaveCount(0);
    expect(".o_popover .o_website_contrast_fix_popover button").toHaveCount(0);
});

test("page check suggests no theme color for a customized text color", async () => {
    await setupWebsiteBuilder(
        `<section class="o_cc o_cc1"><p style="color: #aaaaaa;">Custom</p></section>`,
        { styleContent }
    );
    await checkPage();
    await openMarkerPopover();
    expect(".o_popover .o_website_contrast_fix_popover > span:first").toHaveText(
        "Contrast: 2.32:1 (minimum 4.5:1)"
    );
    expect(".o_popover .o_website_contrast_fix_swatch").toHaveCount(0);
});

test("page check runs again once the theme colors are reloaded", async () => {
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    const builder = await setupWebsiteBuilder(
        `<section class="o_cc o_cc1"><p>Faint</p></section>`,
        { styleContent }
    );
    await checkPage();
    expect(":iframe .o_website_accessibility_marker").toHaveCount(1);

    queryOne(":iframe html").style.setProperty("--o-cc1-text", "#000000");
    await builder.getEditor().shared.customizeWebsite.reloadBundles();
    expect(":iframe .o_website_accessibility_marker").toHaveCount(0);
    expect("button[aria-label='Check accessibility']").toHaveClass("active");
});
