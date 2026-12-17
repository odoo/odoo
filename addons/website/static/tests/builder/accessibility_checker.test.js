import { expect, test } from "@odoo/hoot";
import { queryAllTexts, queryOne, queryRect } from "@odoo/hoot-dom";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import { defineWebsiteModels, setupWebsiteBuilder } from "./website_helpers";

defineWebsiteModels();

const styleContent = /*css*/ `
    :root {
        --o-cc1-bg: #ffffff;
        --o-cc1-text: #999999;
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
    /* Buttons and input fields large enough to click */
    .btn,
    .form-control {
        display: inline-block;
        padding: 8px;
        border: 1px solid;
        font-size: 16px;
        line-height: 1.5;
    }
    .btn-sm {
        padding: 2px 8px;
        font-size: 10px;
        line-height: 1;
    }
`;

async function checkPage() {
    await contains("button[aria-label='Check accessibility']").click();
}

/**
 * @param {number} index of the marker
 * @returns {Promise<string[]>} the issues in its popover
 */
async function openMarkerPopover(index) {
    await contains(queryOne(`:iframe .o_website_accessibility_marker_button:eq(${index})`)).click();
    return queryAllTexts(".o_popover .o_website_contrast_fix_popover > span");
}

test("page check flags the texts lacking contrast, out of the page content", async () => {
    const builder = await setupWebsiteBuilder(
        `<section class="o_cc o_cc1"><p>Faint</p><p style="color: #000000;">Readable</p></section>`,
        { styleContent }
    );
    await checkPage();
    expect(".o_website_accessibility_checker_dialog .alert-warning").toHaveText(
        /Elements with an accessibility issue: 1\./
    );
    expect(".o_website_accessibility_checker_dialog").toHaveText(
        /Texts over an image, a video or a gradient are not checked/
    );
    expect(":iframe .o_website_accessibility_marker").toHaveCount(1);
    expect(":iframe #wrapwrap .o_website_accessibility_marker").toHaveCount(0);
    expect(builder.getEditor().shared.history.canUndo()).toBe(false);
    // The text is framed, not its whole block.
    expect(queryRect(":iframe .o_website_accessibility_marker").width).toBeLessThan(
        queryRect(":iframe section p:first").width / 2
    );

    // The quick fixes are for the colors preview only.
    await contains(".modal-footer button").click();
    expect(await openMarkerPopover(0)).toEqual(["Contrast: 2.84:1 (minimum 4.5:1)"]);
    expect(".o_popover .o_website_contrast_fix_popover button").toHaveCount(0);

    await checkPage();
    expect(":iframe .o_website_accessibility_marker").toHaveCount(0);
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

test("page check flags the links of a text not distinct from it", async () => {
    await setupWebsiteBuilder(
        `<section class="o_cc o_cc1">
            <p>Text and <a href="#">link</a></p>
            <ul><li><a href="#">Menu</a></li><li><a href="#">\u200B</a></li></ul>
        </section>`,
        {
            styleContent: /*css*/ `${styleContent}
                :root {
                    --o-cc1-text: #000000;
                }
            `,
        }
    );
    await checkPage();
    // Neither the links out of a text nor the empty ones (e.g. of icons).
    expect(":iframe .o_website_accessibility_marker").toHaveCount(1);
    await contains(".modal-footer button").click();
    expect(await openMarkerPopover(0)).toEqual([
        "Contrast with the surrounding text: 1.66:1 (minimum 3:1)",
    ]);
});

test("page check flags the buttons and input fields smaller than 24 x 24 px", async () => {
    await setupWebsiteBuilder(
        `<section class="o_cc o_cc1">
            <a href="#" class="btn btn-sm" style="color: #000000;">Small</a>
            <a href="#" class="btn" style="color: #000000;">Normal</a>
            <a href="#" class="btn btn-sm" style="color: #999999;">Faint</a>
            <input class="form-control" style="height: 20px;"/>
        </section>`,
        { styleContent }
    );
    await checkPage();
    expect(".o_website_accessibility_checker_dialog .alert-warning").toHaveText(
        /Elements with an accessibility issue: 3\./
    );
    expect(":iframe .o_website_accessibility_marker").toHaveCount(3);
    await contains(".modal-footer button").click();

    const sizeIssue = /^Size: [\d.]+ × 16 px \(minimum 24 × 24 px\)$/;
    // The issues of a button are gathered on it.
    const faintIssues = await openMarkerPopover(0);
    expect(faintIssues).toHaveLength(2);
    expect(faintIssues[0]).toBe("Contrast: 2.84:1 (minimum 4.5:1)");
    expect(faintIssues[1]).toMatch(sizeIssue);
    const smallIssues = await openMarkerPopover(1);
    expect(smallIssues).toHaveLength(1);
    expect(smallIssues[0]).toMatch(sizeIssue);
    const inputIssues = await openMarkerPopover(2);
    expect(inputIssues).toHaveLength(1);
    expect(inputIssues[0]).toMatch(/^Size: [\d.]+ × 20 px \(minimum 24 × 24 px\)$/);
});
