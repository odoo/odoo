import { expect, test } from "@odoo/hoot";
import { queryAll, queryOne, setInputRange, waitFor } from "@odoo/hoot-dom";
import { contains } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
    setupWebsiteBuilderWithSnippet,
} from "@website/../tests/builder/website_helpers";
import { getStructureSnippet } from "@website/../tests/snippet_helpers";

defineWebsiteModels();

const backgroundBlurSelector = "[data-label='Background blur'] input[type='range']";
const getBlurVariable = () =>
    queryOne(":iframe #wrapwrap").style.getPropertyValue("--age-verification-popup-blur");

test("Age verification popup options works correctly", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilderWithSnippet(
        "s_age_verification_popup",
        {
            loadIframeBundles: true,
            loadAssetsFrontendJS: true,
            loadIframeBuilderTemplates: true,
            interactions: ["website.age_verification_popup_blur"],
        }
    );
    const modalSelector = ":iframe .s_age_verification_popup .modal";
    await contains(modalSelector).click();
    expect("[data-label='Display']").toHaveCount(0);
    expect("[data-label='Delay']").toHaveCount(0);
    expect("[data-label='Backdrop'] + [data-label='Background blur']").toHaveCount(1);
    expect("[data-label='Confirmation'] .dropdown-toggle").toHaveText("Yes or No");
    expect(
        ":iframe #age_confirmation_block .o_age_verification_yes_btn.oe_unremovable"
    ).toHaveCount(1);
    expect(":iframe #age_confirmation_block .o_age_verification_no_btn.oe_unremovable").toHaveCount(
        1
    );
    expect("[data-label='Minimum Age']").toHaveCount(0);

    await contains("[data-label='Confirmation'] .dropdown-toggle").click();
    await contains(".o-dropdown-item:contains('Birth Year')").click();
    expect(":iframe input[name='age_verification_birth_year']").toHaveCount(1);
    expect(":iframe .o_age_verification_year_btn.oe_unremovable").toHaveCount(1);
    expect("[data-label='Minimum Age'] input").toHaveValue(18);

    await contains("[data-label='Confirmation'] .dropdown-toggle").click();
    await contains(".o-dropdown-item:contains('Birth Date')").click();
    expect(":iframe input[name='age_verification_birth_date']").toHaveCount(1);
    expect(":iframe .o_age_verification_date_btn.oe_unremovable").toHaveCount(1);
    expect("[data-label='Minimum Age'] input").toHaveCount(1);

    expect(":iframe #verification_error").not.toBeVisible();
    await contains("[data-class-action='d-none'] [data-icon='visibility_off']").click();
    expect(":iframe #verification_error").toBeVisible();

    expect(modalSelector).toHaveAttribute("data-blur-background", "50");
    expect(backgroundBlurSelector).toHaveValue(50);
    expect(getBlurVariable()).toBe("50");
    await setInputRange(backgroundBlurSelector, 75);
    await waitSidebarUpdated();
    expect(modalSelector).toHaveAttribute("data-blur-background", "75");
    expect(getBlurVariable()).toBe("75");
    expect(getComputedStyle(queryOne(":iframe #wrapwrap"), "::before").backdropFilter).toBe(
        "blur(24px)"
    );

    await contains(".o_website_builder_sidebar [data-icon='undo']").click();
    expect(modalSelector).toHaveAttribute("data-blur-background", "50");
    expect(backgroundBlurSelector).toHaveValue(50);
    expect(getBlurVariable()).toBe("50");
    await contains(".o_website_builder_sidebar [data-icon='redo']").click();
    expect(modalSelector).toHaveAttribute("data-blur-background", "75");
    expect(backgroundBlurSelector).toHaveValue(75);
    expect(getBlurVariable()).toBe("75");

    await setInputRange(backgroundBlurSelector, 0);
    await waitSidebarUpdated();
    expect(modalSelector).not.toHaveAttribute("data-blur-background");
    expect(getBlurVariable()).toBe("");
});

test("Age verification popup background blur of popups saved with a checkbox", async () => {
    const popupEl = await getStructureSnippet("s_age_verification_popup");
    popupEl.querySelector(".modal").dataset.blurBackground = "true";
    await setupWebsiteBuilder(popupEl.outerHTML, {
        loadIframeBundles: true,
        loadAssetsFrontendJS: true,
        loadIframeBuilderTemplates: true,
        interactions: ["website.age_verification_popup_blur"],
    });
    const modalSelector = ":iframe .s_age_verification_popup .modal";
    await contains(modalSelector).click();

    // The default blur of the stylesheet applies.
    expect(backgroundBlurSelector).toHaveValue(50);
    expect(getBlurVariable()).toBe("");
    await contains("[data-label='Background blur'] input:not([type='range'])").edit("25");
    expect(modalSelector).toHaveAttribute("data-blur-background", "25");
    expect(getBlurVariable()).toBe("25");

    await contains(".o_website_builder_sidebar [data-icon='undo']").click();
    expect(modalSelector).toHaveAttribute("data-blur-background", "true");
    expect(backgroundBlurSelector).toHaveValue(50);
    expect(getBlurVariable()).toBe("");
});

test("Age verification popup background blur after removing a duplicated popup", async () => {
    await setupWebsiteBuilderWithSnippet("s_age_verification_popup", {
        loadIframeBundles: true,
        loadAssetsFrontendJS: true,
        loadIframeBuilderTemplates: true,
        interactions: ["website.age_verification_popup_blur"],
    });
    await contains(":iframe .s_age_verification_popup .modal").click();
    await setInputRange(backgroundBlurSelector, 75);
    await contains("[data-container-title='Age Verification Popup'] .oe_snippet_clone").click();
    await waitFor(":iframe .s_age_verification_popup:nth-child(2)");
    const [originalPopupEl, clonedPopupEl] = queryAll(":iframe .s_age_verification_popup");

    await contains(originalPopupEl.querySelector(".modal")).click();
    await contains("[data-container-title='Age Verification Popup'] .oe_snippet_remove").click();
    expect(":iframe .s_age_verification_popup").toHaveCount(1);
    // The remaining popup is shown, with its blur.
    expect(clonedPopupEl.querySelector(".modal")).toHaveClass("show");
    expect(getBlurVariable()).toBe("75");
});
