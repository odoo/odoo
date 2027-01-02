import { expect, test } from "@odoo/hoot";
import { queryOne, waitFor } from "@odoo/hoot-dom";
import { contains, defineModels, models, onRpc } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

test("Focus shadow checkbox toggles the input-focus-shadow variable", async () => {
    class WebsiteAssets extends models.Model {
        _name = "website.assets";
        make_scss_customization(location, { "input-focus-shadow": value }) {
            queryOne(":iframe").documentElement.style.setProperty("--input-focus-shadow", value);
            expect.step(value);
        }
    }
    defineModels([WebsiteAssets]);
    onRpc("/website/theme_customize_bundle_reload", () => ({}));
    await setupWebsiteBuilder("", {
        styleContent: ":root { --input-focus-shadow: true; }",
    });
    await contains("#theme-tab").click();

    const checkbox = "[data-label='Focus Shadow'] input";
    await waitFor(`${checkbox}:checked`);

    await contains(checkbox).click();
    await expect.waitForSteps(["false"]);
    await waitFor(`${checkbox}:not(:checked)`);

    await contains(checkbox).click();
    await expect.waitForSteps(["true"]);
    await waitFor(`${checkbox}:checked`);
});
