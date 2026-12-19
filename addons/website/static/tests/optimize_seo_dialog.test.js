import { expect, getFixture, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import {
    contains,
    getService,
    mockService,
    mountWithCleanup,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { MainComponentsContainer } from "@web/core/main_components_container";
import { patch } from "@web/core/utils/patch";
import { lcpMeasurement } from "@website/components/dialog/lcp_measurement_utils";
import { OptimizeSEODialog } from "@website/components/dialog/seo";
import { defineWebsiteModels } from "./builder/website_helpers";

defineWebsiteModels();

async function openSeoDialog(path) {
    mockService("website", {
        currentWebsite: {
            id: 1,
            metadata: {
                mainObject: { model: "product.public.category", id: 1 },
                path,
            },
        },
        pageDocument: document,
        goToWebsite: ({ path }) => expect.step(path),
    });
    onRpc("/website/get_seo_data", () => ({
        can_edit_seo: true,
        has_social_default_image: false,
        seo_name: "",
        seo_name_default: "мебели",
    }));
    onRpc("/website/get_media_elements", () => "[]");
    onRpc("/website/get_languages", () => []);
    onRpc("product.public.category", "write", () => true);
    // Skip the LCP measurement on save: it waits for real iframes to load and
    // paint, so the save would not be done when the test checks its result.
    // The measurement is tested in seo_lcp.test.js.
    patch(lcpMeasurement, { measureLcpImages: async () => ({}) });
    // the dialog checks the headings of the page's <main>
    getFixture().append(document.createElement("main"));
    await mountWithCleanup(MainComponentsContainer);
    getService("dialog").add(OptimizeSEODialog);
    await waitFor(".oe_seo_configuration");
}

test("custom url can be edited with a non-ascii slug", async () => {
    await openSeoDialog("http://localhost/shop/category/%D0%BC%D0%B5%D0%B1%D0%B5%D0%BB%D0%B8-1");
    expect(".seo_name_pre").toHaveText("/shop/category/");
    expect(".seo_name_post").toHaveText("-1");
    expect(".o_seo_preview_kv").toHaveText("https://localhost › Shop › Category › мебели");
});

test("custom url keeps the query string as is", async () => {
    await openSeoDialog(
        "http://localhost/shop/category/%D0%BC%D0%B5%D0%B1%D0%B5%D0%BB%D0%B8-1?search=50%25"
    );
    await contains(".input-group:has(.seo_name_pre) input").edit("mebeli");
    await contains(".modal-footer .btn-primary").click();
    expect.verifySteps(["http://localhost/shop/category/mebeli-1?search=50%25"]);
});
