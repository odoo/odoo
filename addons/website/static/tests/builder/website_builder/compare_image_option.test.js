import { dummyBase64Img } from "@html_builder/../tests/helpers";
import { expect, test } from "@odoo/hoot";
import { queryAll, queryAllTexts, waitFor } from "@odoo/hoot-dom";
import { contains } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilderWithSnippet,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

async function setupCompareImage() {
    const builder = await setupWebsiteBuilderWithSnippet("s_compare_image");
    queryAll(":iframe .s_compare_image img").forEach((imgEl) => (imgEl.src = dummyBase64Img));
    builder.getEditor().shared.history.commit();
    return builder;
}

test("clicking an image opens the snippet options, double-clicking it replaces it by an image", async () => {
    const { waitSidebarUpdated } = await setupCompareImage();
    await contains(":iframe .s_compare_image_after").click();
    await waitSidebarUpdated();
    expect(
        "[data-container-title='Compare Image'] > .o_hb_options_container_header > .o_hb_options_container_label"
    ).toHaveAttribute("aria-expanded", "true");

    await contains(":iframe .s_compare_image_before").dblclick();
    await waitFor(".o_select_media_dialog");
    expect(queryAllTexts(".o_select_media_dialog .nav-tabs .nav-item")).toEqual(["Images"]);
});

test("each image section follows the state of its own image", async () => {
    const { waitSidebarUpdated } = await setupCompareImage();
    await contains(":iframe .s_compare_image").click();
    await contains("[data-action-id='setLink']:first").click();
    await waitSidebarUpdated();
    expect(":iframe a > .s_compare_image_before").toHaveCount(1);
    expect("[data-label='Your URL']").toHaveCount(1);
});

test("the badges alignment follows the orientation, and the badges and the description can be hidden", async () => {
    const { waitSidebarUpdated } = await setupCompareImage();
    await contains(":iframe .s_compare_image").click();
    await waitSidebarUpdated();
    expect("[data-label='Badges'] input").toBeChecked();
    expect(queryAllTexts("[data-label='Alignment'] button")).toEqual(["Top", "Center", "Bottom"]);

    await contains("[data-label='Orientation'] button:contains('Vertical')").click();
    expect(queryAllTexts("[data-label='Alignment'] button")).toEqual(["Left", "Center", "Right"]);

    await contains("[data-label='Badges'] .o-checkbox").click();
    await waitSidebarUpdated();
    expect(":iframe .s_compare_image_badges").toHaveClass("d-none");
    expect("[data-label='Alignment']").toHaveCount(0);
    expect("[data-label='Description'] .o-checkbox input").toBeChecked();

    await contains("[data-label='Description'] .o-checkbox").click();
    expect(":iframe .s_compare_image .figure-caption").toHaveClass("d-none");
});
