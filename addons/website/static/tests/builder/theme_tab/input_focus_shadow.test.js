import { expect, test, waitFor } from "@odoo/hoot";
import { contains, defineModels, models, onRpc } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

test("Bottom shadow checkbox toggles the input-focus-shadow variable", async () => {
    class WebsiteAssets extends models.Model {
        _name = "website.assets";
        make_scss_customization(location, changes) {
            expect.step(`${location} ${JSON.stringify(changes)}`);
            const root = document.querySelector("iframe").contentDocument.documentElement;
            for (const [k, v] of Object.entries(changes)) {
                root.style.setProperty(`--${k}`, v);
            }
        }
    }
    defineModels([WebsiteAssets]);
    onRpc("/website/theme_customize_bundle_reload", async () => {
        expect.step("asset reload");
        return "";
    });
    await setupWebsiteBuilder("");

    await contains("#theme-tab").click();
    const checkbox = "[data-label='Bottom Shadow'] input";
    await waitFor(checkbox);
    expect(checkbox).not.toBeChecked();

    await contains(checkbox).click();
    await expect.waitForSteps([
        '/website/static/src/scss/options/user_values.scss {"input-focus-shadow":"bottom"}',
        "asset reload",
    ]);
    await waitFor(`${checkbox}:checked`);

    await contains(checkbox).click();
    await expect.waitForSteps([
        '/website/static/src/scss/options/user_values.scss {"input-focus-shadow":"null"}',
        "asset reload",
    ]);
    await waitFor(`${checkbox}:not(:checked)`);
});
