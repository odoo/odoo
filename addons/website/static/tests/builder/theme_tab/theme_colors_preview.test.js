import { expect, test } from "@odoo/hoot";
import { animationFrame, queryAll, queryAllTexts, waitForNone, waitUntil } from "@odoo/hoot-dom";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import { parseHTML } from "@html_editor/utils/html";

defineWebsiteModels();

/**
 * @param {Object} builder the result of `setupWebsiteBuilder`
 * @returns {Promise<Document>} the document of the preview, once loaded
 */
async function openThemeColorsPreview(builder) {
    await contains(".o_hb_snippets_tabs button[data-name=theme]").click();
    await contains(".o_hb_tab_content .o_hb_theme_color_slider_btn").click();
    await contains(".o_theme_tab button[title='Colors preview']").click();
    // Set once the preview iframe is loaded.
    return waitUntil(() => builder.getEditor().config.extraPreviewDocument);
}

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
    const previewDocument = await openThemeColorsPreview(builder);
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

test("theme colors preview tells which colors lack contrast", async () => {
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    const builder = await setupWebsiteBuilder("");
    const previewDocument = await openThemeColorsPreview(builder);
    previewDocument.body.append(
        parseHTML(
            previewDocument,
            `<div class="o_test_faint" style="background-color: #ffffff;"><span class="o_website_theme_colors_preview_label">Test</span>
                <p style="color: #eeeeee;">Faint</p>
                <h4 style="color: #eeeeee;">Heading</h4>
                <p><a style="color: #eeeeee;">Link</a></p>
                <a class="btn" style="background-color: #eeeeee; color: #ffffff;">Button</a>
                <a class="btn btn-outline-primary" style="color: #eeeeee;">Outline</a>
                <span class="badge" style="background-color: #eeeeee; color: #ffffff;">Badge</span>
            </div>`
        )
    );
    await builder.getEditor().shared.customizeWebsite.reloadBundles();
    const warningEls = queryAll(".o_test_faint .o_website_theme_colors_preview_contrast_warning", {
        root: previewDocument,
    });
    expect(warningEls).toHaveLength(6);

    await contains(warningEls[0]).click();
    expect(queryAllTexts(".o_popover .o_website_contrast_issue > *")).toEqual([
        "Text blends into its background.",
        "Contrast: 1.16:1 (minimum 4.5:1)",
        "Change the text, background or theme color.",
    ]);

    const descriptions = [];
    for (const warningEl of warningEls.slice(1)) {
        await contains(warningEl).click();
        descriptions.push(queryAllTexts(".o_popover .o_website_contrast_issue > .fw-bold")[0]);
    }
    expect(descriptions).toEqual([
        "Heading blends into its background.",
        "Link blends into its background.",
        "Button text blends into the button.",
        "Button blends into its background.",
        "Badge text blends into the badge.",
    ]);
});

test("theme colors preview checks the links against the text around them", async () => {
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    const builder = await setupWebsiteBuilder("");
    const previewDocument = await openThemeColorsPreview(builder);
    expect(".o_theme_colors_preview_dialog .alert:contains('never underlined')").toHaveCount(0);

    previewDocument.documentElement.style.setProperty("--link-underline", "'never'");
    previewDocument.body.append(
        parseHTML(
            previewDocument,
            `<div class="o_test_links" style="background-color: #ffffff;"><span class="o_website_theme_colors_preview_label">Test</span>
                <p style="color: #000000;">Text and <a style="color: #333333; text-decoration: none;">link</a></p>
            </div>`
        )
    );
    await builder.getEditor().shared.customizeWebsite.reloadBundles();
    await animationFrame();
    expect(".o_theme_colors_preview_dialog .alert:contains('never underlined')").toHaveCount(1);

    const [warningEl] = queryAll(".o_test_links .o_website_theme_colors_preview_contrast_warning", {
        root: previewDocument,
    });
    await contains(warningEl).click();
    expect(queryAllTexts(".o_popover .o_website_contrast_issue > *")).toEqual([
        "Link blends into the nearby text.",
        "Contrast: 1.66:1 (minimum 3:1)",
        "Change the link or text color, or underline links.",
    ]);
});
