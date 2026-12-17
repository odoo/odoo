import { expect, test } from "@odoo/hoot";
import {
    animationFrame,
    queryAll,
    queryAllAttributes,
    queryAllTexts,
    queryOne,
    waitForNone,
    waitUntil,
} from "@odoo/hoot-dom";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";
import { contains, defineModels, models, onRpc } from "@web/../tests/web_test_helpers";
import { parseHTML } from "@html_editor/utils/html";

defineWebsiteModels();

test("theme colors preview modal", async () => {
    await setupWebsiteBuilder("");

    await contains(".o_hb_snippets_tabs button[data-name=theme]").click();
    await contains(".o_hb_tab_content .o_hb_theme_color_slider_btn").click();
    await contains(".o_theme_tab button[title='Colors preview']").click();
    await animationFrame();
    expect(".o_theme_colors_preview_dialog iframe").toHaveCount(1);
    expect(".o_theme_tab button[title='Colors preview']").toHaveAttribute(
        "data-icon",
        "visibility_off"
    );

    await contains(".o_theme_colors_preview_dialog .modal-header .btn-close").click();
    await waitForNone(".o_theme_colors_preview_dialog");
    expect(".o_theme_tab button[title='Colors preview']").toHaveAttribute(
        "data-icon",
        "visibility"
    );

    await contains(".o_theme_tab button[title='Colors preview']").click();
    await animationFrame();
    expect(".o_theme_colors_preview_dialog iframe").toHaveCount(1);

    await contains(".o_theme_tab button[title='Colors preview']").click();
    await waitForNone(".o_theme_colors_preview_dialog");
    expect(".o_theme_tab button[title='Colors preview']").toHaveAttribute(
        "data-icon",
        "visibility"
    );

    await contains(".o_theme_tab button[title='Colors preview']").click();
    await animationFrame();
    expect(".o_theme_colors_preview_dialog iframe").toHaveCount(1);

    await contains(".o_hb_sliding_panel_label button[aria-label='close']").click();
    await waitForNone(".o_theme_colors_preview_dialog");

    await contains(".o_hb_tab_content .o_hb_theme_color_slider_btn").click();
    await contains(".o_theme_tab button[title='Colors preview']").click();
    await animationFrame();
    expect(".o_theme_colors_preview_dialog iframe").toHaveCount(1);

    await contains(".o_hb_snippets_tabs button[data-name=blocks]").click();
    await waitForNone(".o_theme_colors_preview_dialog");
});

test("theme colors preview marks low contrast again once bundles are reloaded", async () => {
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    const builder = await setupWebsiteBuilder("");
    await contains(".o_hb_snippets_tabs button[data-name=theme]").click();
    await contains(".o_hb_tab_content .o_hb_theme_color_slider_btn").click();
    await contains(".o_theme_tab button[title='Colors preview']").click();
    // Set once the preview iframe is loaded.
    const previewDocument = await waitUntil(() => builder.getEditor().config.extraPreviewDocument);
    previewDocument.body.append(
        parseHTML(
            previewDocument,
            `<div class="o_test_faint" style="background-color: #ffffff;"><span class="o_website_theme_colors_preview_label">Test</span><p style="color: #eeeeee;">Faint</p></div>`
        )
    );
    // Only look at the added text: the preview page may have its own warnings.
    const queryWarnings = () =>
        queryAll(".o_test_faint .o_website_theme_colors_preview_contrast_warning", {
            root: previewDocument,
        });
    expect(queryWarnings()).toHaveLength(0);
    await builder.getEditor().shared.customizeWebsite.reloadBundles();
    expect(queryWarnings()).toHaveLength(1);
});

async function openPreviewWithTexts(builder, html, themeColors = { "--o-cc1-text": "#999999" }) {
    await contains(".o_hb_snippets_tabs button[data-name=theme]").click();
    await contains(".o_hb_tab_content .o_hb_theme_color_slider_btn").click();
    await contains(".o_theme_tab button[title='Colors preview']").click();
    const previewDocument = await waitUntil(() => builder.getEditor().config.extraPreviewDocument);
    for (const [name, value] of Object.entries(themeColors)) {
        previewDocument.documentElement.style.setProperty(name, value);
    }
    previewDocument.body.append(parseHTML(previewDocument, html));
    await builder.getEditor().shared.customizeWebsite.reloadBundles();
    return previewDocument;
}

test("theme colors preview applies the suggested color of a low contrast text", async () => {
    class WebsiteAssets extends models.Model {
        _name = "website.assets";
        make_scss_customization(location, changes) {
            expect.step(`${location} ${JSON.stringify(changes)}`);
        }
    }
    defineModels([WebsiteAssets]);
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    const builder = await setupWebsiteBuilder("");
    const previewDocument = await openPreviewWithTexts(
        builder,
        `<div class="o_test_faint" style="background-color: #ffffff;"><span class="o_website_theme_colors_preview_label">Test</span><p style="color: #999999;" data-contrast-color="o-cc1-text">Faint</p></div>`
    );

    await contains(
        queryOne(".o_test_faint .o_website_theme_colors_preview_contrast_warning", {
            root: previewDocument,
        })
    ).click();
    expect(".o_popover .o_website_contrast_fix_popover > span:first").toHaveText(
        "Contrast: 2.84:1 (minimum 4.5:1)"
    );
    expect(".o_popover .o_website_contrast_fix_swatch:last").toHaveAttribute("title", "#757575");
    await contains(".o_popover .o_website_contrast_fix_popover button").click();
    expect.verifySteps([
        '/website/static/src/scss/options/colors/user_color_palette.scss {"o-cc1-text":"#757575"}',
    ]);
    await waitForNone(".o_popover .o_website_contrast_fix_popover");
});

test("theme colors preview suggests changing the background of the color preset", async () => {
    class WebsiteAssets extends models.Model {
        _name = "website.assets";
        make_scss_customization(location, changes) {
            expect.step(`${location} ${JSON.stringify(changes)}`);
        }
    }
    defineModels([WebsiteAssets]);
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    const builder = await setupWebsiteBuilder("");
    const previewDocument = await openPreviewWithTexts(
        builder,
        `<div class="o_test_background" style="background-color: #ffffff;" data-contrast-background="o-cc1-bg"><span class="o_website_theme_colors_preview_label">Test</span><p style="color: #999999;" data-contrast-color="o-cc1-text">Faint</p></div>`,
        { "--o-cc1-text": "#999999", "--o-cc1-bg": "#ffffff" }
    );
    await contains(
        queryOne(".o_test_background .o_website_theme_colors_preview_contrast_warning", {
            root: previewDocument,
        })
    ).click();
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

test("theme colors preview highlights the texts sharing the color to fix", async () => {
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    const builder = await setupWebsiteBuilder("");
    // No gray is readable on both white and #333333.
    const previewDocument = await openPreviewWithTexts(
        builder,
        `<div class="o_test_shared"><span class="o_website_theme_colors_preview_label">Test</span>
            <p style="background-color: #ffffff; color: #999999;" data-contrast-color="o-cc1-text">On white</p>
            <p style="background-color: #333333; color: #999999;" data-contrast-color="o-cc1-text">On dark</p>
        </div>`
    );
    const queryTexts = () => queryAll(".o_test_shared p", { root: previewDocument });

    await contains(
        queryOne(".o_test_shared p:first .o_website_theme_colors_preview_contrast_warning", {
            root: previewDocument,
        })
    ).click();
    expect(".o_popover .o_website_contrast_fix_popover .text-muted").toHaveText(
        "No color keeps all the highlighted elements readable."
    );
    expect(queryTexts()[1]).toHaveClass("o_website_theme_colors_preview_shared_color");
    expect(queryTexts()[0]).not.toHaveClass("o_website_theme_colors_preview_shared_color");

    await contains(
        queryOne(".o_test_shared .o_website_theme_colors_preview_label", { root: previewDocument })
    ).click();
    await waitForNone(".o_popover");
    expect(queryTexts()[1]).not.toHaveClass("o_website_theme_colors_preview_shared_color");
});

test("theme colors preview checks the links against the surrounding text", async () => {
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    const builder = await setupWebsiteBuilder("");
    const previewDocument = await openPreviewWithTexts(
        builder,
        `<div class="o_test_links" style="background-color: #ffffff;"><span class="o_website_theme_colors_preview_label">Test</span>
            <p style="color: #000000;" data-contrast-color="o-cc1-text">Text and <a style="color: #333333; text-decoration: none;" data-contrast-color="o-cc1-link" data-contrast-role="link">link</a></p>
            <p style="color: #555555;" data-contrast-color="o-cc2-text">Text and <a style="color: #333333; text-decoration: none;" data-contrast-color="o-cc2-link" data-contrast-role="link">link</a></p>
        </div>`,
        {
            "--o-cc1-text": "#000000",
            "--o-cc1-link": "#333333",
            "--o-cc2-text": "#555555",
            "--o-cc2-link": "#333333",
        }
    );
    const openLinkPopover = async (index) => {
        await contains(
            queryAll(".o_test_links a .o_website_theme_colors_preview_contrast_warning", {
                root: previewDocument,
            })[index]
        ).click();
    };

    // A lighter gray is both readable on white and distinct from black.
    await openLinkPopover(0);
    expect(".o_popover .o_website_contrast_fix_popover > span:first").toHaveText(
        "Contrast with the surrounding text: 1.66:1 (minimum 3:1)"
    );
    expect(".o_popover .o_website_contrast_fix_swatch:last").toHaveAttribute("title", "#5B5B5B");

    // No gray is readable on white and distinct from #555555.
    await openLinkPopover(1);
    expect(".o_popover .o_website_contrast_fix_swatch").toHaveCount(0);
    expect(".o_popover .o_website_contrast_fix_popover .text-muted").toHaveText(
        "No link color is readable on the background and distinct from the text: set the Link Style of the theme to Always Underline."
    );
});

test("theme colors preview keeps the hover color of the links readable", async () => {
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    const builder = await setupWebsiteBuilder("");
    const previewDocument = await openPreviewWithTexts(
        builder,
        `<div class="o_test_hover" style="background-color: #000000;"><span class="o_website_theme_colors_preview_label">Test</span>
            <p style="color: #ffffff;" data-contrast-color="o-cc1-text">Text and <a style="color: #3a3a3a; text-decoration: underline;" data-contrast-color="o-cc1-link" data-contrast-role="link">link</a></p>
        </div>`,
        { "--o-cc1-text": "#ffffff", "--o-cc1-link": "#3a3a3a" }
    );

    await contains(
        queryOne(".o_test_hover a .o_website_theme_colors_preview_contrast_warning", {
            root: previewDocument,
        })
    ).click();
    // #757575 is readable on black, but not once 15% darker on hover.
    expect(".o_popover .o_website_contrast_fix_swatch:last").toHaveAttribute("title", "#9B9B9B");
});

test("theme colors preview keeps the hover color of the links readable rather than distinct from the text", async () => {
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    const builder = await setupWebsiteBuilder("");
    const previewDocument = await openPreviewWithTexts(
        builder,
        `<div class="o_test_hover" style="background-color: #333333;"><span class="o_website_theme_colors_preview_label">Test</span>
            <p style="color: #ffffff;" data-contrast-color="o-cc1-text">Text and <a style="color: #000000; text-decoration: none;" data-contrast-color="o-cc1-link" data-contrast-role="link">link</a></p>
        </div>`,
        { "--o-cc1-text": "#ffffff", "--o-cc1-link": "#000000" }
    );

    await contains(
        queryOne(".o_test_hover a .o_website_theme_colors_preview_contrast_warning", {
            root: previewDocument,
        })
    ).click();
    // No gray is readable on #333333 and distinct from white, but a light
    // gray is readable on #333333, even once 15% darker on hover.
    expect(".o_popover .o_website_contrast_fix_swatch:last").toHaveAttribute("title", "#C1C1C1");
    expect(".o_popover .o_website_contrast_fix_popover .text-muted").toHaveText(
        "No link color is readable on the background and distinct from the text: set the Link Style of the theme to Always Underline."
    );
});

test("theme colors preview suggests changing the theme color that several flagged texts follow", async () => {
    class WebsiteAssets extends models.Model {
        _name = "website.assets";
        make_scss_customization(location, changes) {
            expect.step(`${location} ${JSON.stringify(changes)}`);
        }
    }
    defineModels([WebsiteAssets]);
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    const builder = await setupWebsiteBuilder("");
    const previewDocument = await openPreviewWithTexts(
        builder,
        `<div class="o_test_theme" style="background-color: #ffffff;"><span class="o_website_theme_colors_preview_label">Test</span>
            <p style="color: #999999;" data-contrast-color="o-cc1-text">First</p>
            <p style="color: #999999;" data-contrast-color="o-cc2-text">Second</p>
        </div>`,
        { "--o-cc1-text": "#999999", "--o-cc2-text": "#999999", "--o-color-5": "#999999" }
    );

    await contains(
        queryOne(".o_test_theme p:first .o_website_theme_colors_preview_contrast_warning", {
            root: previewDocument,
        })
    ).click();
    expect(".o_popover .o_website_contrast_fix_popover > div").toHaveCount(2);
    // 1% darker than needed: a theme color fix must hold 1% around it.
    expect(".o_popover .o_website_contrast_fix_popover > div:last > span:first").toHaveText(
        "Or change the theme color, which fixes 2 flagged elements:"
    );
    expect(".o_popover .o_website_contrast_fix_swatch:last").toHaveAttribute("title", "#737373");

    // The other text fixed by the theme color offers the same change.
    await contains(
        queryOne(".o_test_theme p:last .o_website_theme_colors_preview_contrast_warning", {
            root: previewDocument,
        })
    ).click();
    expect(".o_popover .o_website_contrast_fix_popover > div:last > span:first").toHaveText(
        "Or change the theme color, which fixes 2 flagged elements:"
    );
    expect(".o_popover .o_website_contrast_fix_swatch:last").toHaveAttribute("title", "#737373");
    await contains(".o_popover .o_website_contrast_fix_popover button:last").click();
    expect.verifySteps([
        '/website/static/src/scss/options/colors/user_color_palette.scss {"o-color-5":"#737373"}',
    ]);
});

test("theme colors preview hides the quick fixes when they are disabled", async () => {
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    const builder = await setupWebsiteBuilder("");
    const previewDocument = await openPreviewWithTexts(
        builder,
        `<div class="o_test_shared"><span class="o_website_theme_colors_preview_label">Test</span>
            <p style="background-color: #ffffff; color: #999999;" data-contrast-color="o-cc1-text">On white</p>
            <p style="background-color: #333333; color: #999999;" data-contrast-color="o-cc1-text">On dark</p>
        </div>`
    );
    await contains(".o_theme_colors_preview_dialog input[type=checkbox]").click();
    expect(".o_theme_colors_preview_dialog .alert-warning").toHaveText(
        /Click a flagged text to see its contrast ratio\.\s+Learn more$/
    );
    await contains(
        queryOne(".o_test_shared p:first .o_website_theme_colors_preview_contrast_warning", {
            root: previewDocument,
        })
    ).click();
    expect(".o_popover .o_website_contrast_fix_popover > span").toHaveText(
        "Contrast: 2.84:1 (minimum 4.5:1)"
    );
    expect(".o_popover .o_website_contrast_fix_swatch").toHaveCount(0);
    expect(".o_popover .o_website_contrast_fix_popover .text-muted").toHaveCount(0);
    expect(
        queryAll(".o_website_theme_colors_preview_shared_color", { root: previewDocument })
    ).toHaveLength(0);
});
