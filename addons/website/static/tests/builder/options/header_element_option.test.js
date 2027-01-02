import { expect, test } from "@odoo/hoot";
import { contains, defineModels, models, onRpc } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

test("set the colors of a header element", async () => {
    class WebsiteAssets extends models.Model {
        _name = "website.assets";
        make_scss_customization(location, changes) {
            expect.step(JSON.stringify(changes));
        }
    }
    defineModels([WebsiteAssets]);
    onRpc("/website/theme_customize_bundle_reload", () => "");
    await setupWebsiteBuilder("", {
        headerContent: `
            <header id="top" data-anchor="true" data-name="Header">
                <ul>
                    <li class="o_header_user_dropdown">
                        <a href="#">User</a>
                    </li>
                </ul>
            </header>`,
    });
    await contains(":iframe .o_header_user_dropdown a").click();
    const options = "[data-container-title='User Menu']";
    expect(`${options} [data-label='Text Color']`).toHaveCount(1);
    await contains(`${options} [data-label='Fill Color'] .o_we_color_preview`).click();
    await contains(".o_font_color_selector [data-color='#FF0000']").click();
    await expect.waitForSteps(['{"header-user-dropdown-bg-color":"#FF0000"}']);
});
