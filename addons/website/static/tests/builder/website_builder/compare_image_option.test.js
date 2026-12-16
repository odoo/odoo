import { dummyBase64Img } from "@html_builder/../tests/helpers";
import { setSelection } from "@html_editor/../tests/_helpers/selection";
import { setFontSize } from "@html_editor/../tests/_helpers/user_actions";
import { expect, test } from "@odoo/hoot";
import { queryAll, queryAllTexts, queryOne, waitFor } from "@odoo/hoot-dom";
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

test("the badges alignment follows the orientation, and the badges and the caption can be hidden", async () => {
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
    expect("[data-label='Caption'] .o-checkbox input").toBeChecked();

    await contains("[data-label='Caption'] .o-checkbox").click();
    expect(":iframe .s_compare_image .figure-caption").toHaveClass("d-none");
});

test("a font size set on the whole badge text resizes the badge itself", async () => {
    const { getEditor } = await setupCompareImage();
    const selectBadgeText = (badgeEl, start, end) => {
        const textNode = badgeEl.querySelector("strong").firstChild;
        setSelection({
            anchorNode: textNode,
            anchorOffset: start,
            focusNode: textNode,
            focusOffset: end ?? textNode.length,
        });
    };
    const beforeBadgeEl = queryOne(":iframe .s_compare_image_badge:first");
    const afterBadgeEl = queryOne(":iframe .s_compare_image_badge:last");

    selectBadgeText(beforeBadgeEl, 0);
    setFontSize("10px")(getEditor());
    expect(beforeBadgeEl.style.fontSize).toBe("10px");

    selectBadgeText(afterBadgeEl, 1, 3);
    setFontSize("10px")(getEditor());
    expect(afterBadgeEl.style.fontSize).toBe("");
    expect(queryOne("[style*='font-size']", { root: afterBadgeEl })).toHaveText("ft");
});
