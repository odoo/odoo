import { expect, test } from "@odoo/hoot";
import { queryAllTexts } from "@odoo/hoot-dom";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";
import { contains } from "@web/../tests/web_test_helpers";

defineWebsiteModels();

test("theme colors flag the headings lacking contrast with their preset", async () => {
    await setupWebsiteBuilder("", {
        styleContent: `
            :root {
                --o-cc1-bg: #ffffff;
                --o-cc1-headings: #000000;
                --o-cc1-h2: #000000;
                --o-cc1-h3: #cccccc;
                --o-cc1-h4: #949494;
                --o-cc1-h5: #949494;
                --o-cc1-h6: #000000;
                --h1-font-size: 2.5rem;
                --h2-font-size: 2rem;
                --h3-font-size: 1rem;
                --h4-font-size: 1.25rem;
                --h5-font-size: 1.25rem;
                --h6-font-size: 1rem;
            }
            h4 {
                font-weight: 700;
            }
            h5 {
                font-weight: 400;
            }
        `,
    });
    await contains(".o_hb_snippets_tabs button[data-name=theme]").click();
    await contains(".o_hb_tab_content .o_hb_theme_color_slider_btn").click();
    await contains(".o_theme_tab .o_cc_preview_wrapper:first").click();
    expect("[data-label='Headings'] .o_hb_accessibility_warning").toHaveCount(1);

    await contains("[data-label='Headings'] .o_hb_collapse_toggler").click();
    // #cccccc on white is 1.6:1. #949494 is 3:1: enough for bold text from
    // 18.66px only.
    expect("[data-label^=Headings] .o_hb_accessibility_warning").toHaveCount(3);
    expect("[data-label='Headings 4'] .o_hb_accessibility_warning").toHaveCount(0);
    expect("[data-label='Headings 5'] .o_hb_accessibility_warning").toHaveCount(1);
    await contains("[data-label='Headings 3'] .o_hb_accessibility_warning").click();
    expect(queryAllTexts(".o_popover .o_website_accessibility_issue > *")).toEqual([
        "H3 blends into the preset background.",
        "Contrast: 1.6:1 (minimum 4.5:1)",
        "Change the H3 color or the background.",
    ]);
});
