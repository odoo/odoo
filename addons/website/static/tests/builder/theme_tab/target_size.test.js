import { expect, test, waitFor } from "@odoo/hoot";
import { queryAllTexts } from "@odoo/hoot-dom";
import { contains } from "@web/../tests/web_test_helpers";
import { defineWebsiteModels, setupWebsiteBuilder } from "../website_helpers";

defineWebsiteModels();

test("theme tab warns about the buttons too small to click", async () => {
    await setupWebsiteBuilder("", {
        styleContent: /*css*/ `
            .btn,
            .form-control {
                display: inline-block;
                padding: 8px;
                border: 1px solid;
                font-size: 16px;
                line-height: 1.5;
            }
            /* 12px * 1.5 + 2px of border = 20px */
            .btn-sm {
                padding: 0 8px;
                font-size: 12px;
            }
        `,
    });
    await contains(".o_hb_snippets_tabs button[data-name=theme]").click();
    await waitFor(".o_theme_tab");
    // Only the small buttons are too small: the warning shows on the padding
    // of the buttons (and of the small ones once expanded).
    expect(".o_hb_accessibility_warning").toHaveCount(1);
    await contains(".o_hb_accessibility_warning").click();
    expect(queryAllTexts(".o_popover .o_website_accessibility_issue > *")).toEqual([
        "Small buttons are hard to click.",
        "Height: 20 px (minimum 24 px)",
        "Use a vertical padding of 2 px or more.",
    ]);
});
