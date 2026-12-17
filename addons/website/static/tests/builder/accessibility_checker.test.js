import { expect, test } from "@odoo/hoot";
import { queryAllAttributes, queryAllTexts, queryOne } from "@odoo/hoot-dom";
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
    expect(
        ".o_popover .o_website_contrast_fix_popover > div:first .o_website_contrast_fix_swatch:last"
    ).toHaveAttribute("title", "#757575");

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

test("page check suggests changing the background of the color preset", async () => {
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
    expect(
        queryAllTexts(".o_popover .o_website_contrast_fix_popover > div > span:first-child")
    ).toEqual(["Suggested color:", "Or change the background color:"]);
    // The text color is kept: only the background changes.
    expect(queryAllAttributes(".o_popover .o_website_contrast_fix_swatch", "title")).toEqual([
        "#999999",
        "#757575",
        "#FFFFFF",
        "#323232",
    ]);
    expect(".o_popover .o_website_contrast_fix_popover .text-muted").toHaveText(
        "It changes the background of all the blocks with color preset 1."
    );
    await contains(".o_popover .o_website_contrast_fix_popover button:last").click();
    expect.verifySteps([
        '/website/static/src/scss/options/colors/user_color_palette.scss {"o-cc1-bg":"#323232"}',
    ]);
});

test("page check suggests a link color distinct from the surrounding text", async () => {
    await setupWebsiteBuilder(
        `<section class="o_cc o_cc1"><p>Text and <a href="#">link</a></p></section>`,
        {
            styleContent: /*css*/ `
                :root {
                    --o-cc1-bg: #ffffff;
                    --o-cc1-text: #000000;
                    --o-cc1-link: #333333;
                }
                .o_cc1 {
                    background-color: var(--o-cc1-bg);
                    color: var(--o-cc1-text);
                }
                .o_cc1 a {
                    color: var(--o-cc1-link);
                    text-decoration: none;
                }
            `,
        }
    );
    await checkPage();
    await openMarkerPopover();
    expect(queryAllTexts(".o_popover .o_website_contrast_fix_popover > span")).toEqual([
        "Contrast with the surrounding text: 1.66:1 (minimum 3:1)",
    ]);
    // No background makes the link distinct from the text: only the link
    // color is suggested.
    expect(queryAllAttributes(".o_popover .o_website_contrast_fix_swatch", "title")).toEqual([
        "#333333",
        "#5B5B5B",
    ]);
});
