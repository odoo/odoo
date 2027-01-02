import { expect, test } from "@odoo/hoot";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";
import { contains, defineModels, models, onRpc } from "@web/../tests/web_test_helpers";

defineWebsiteModels();

test("theme tab: set a gradient on the headings of a color preset", async () => {
    class WebsiteAssets extends models.Model {
        _name = "website.assets";
        make_scss_customization(location, changes) {
            expect.step(changes);
        }
    }
    defineModels([WebsiteAssets]);
    onRpc("/website/theme_customize_bundle_reload", () => "");

    await setupWebsiteBuilder("");
    await contains(".o_hb_snippets_tabs button[data-name=theme]").click();
    await contains(".o_hb_tab_content .o_hb_theme_color_slider_btn").click();
    await contains(".o_cc_preview_wrapper:has(.o_cc1)").click();

    // The average color of the gradient is saved as the solid color.
    await contains(".o_hb_row[data-label='Headings'] .o_we_color_preview").click();
    await contains("button.gradient-tab").click();
    await contains("button.o_gradient_color_button").click();
    await expect.waitForSteps([
        { "o-cc1-headings": "#F18099" },
        {
            "o-cc1-headings-gradient":
                "linear-gradient(135deg, rgb(255, 204, 51) 0%, rgb(226, 51, 255) 100%)",
        },
    ]);

    // Each level of heading can have its own color.
    await contains(".o_hb_row[data-label='Headings'] .o_hb_collapse_toggler").click();
    await contains(".o_hb_row[data-label='Headings 2'] .o_we_color_preview").click();
    await contains("button.solid-tab").click();
    await contains("button[data-color='#FF0000']").click();
    await expect.waitForSteps([{ "o-cc1-h2": "#FF0000" }, { "o-cc1-h2-gradient": "null" }]);
});
