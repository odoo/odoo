import {
    changeBackgroundColor,
    changeOption,
    clickOnEditAndWaitEditMode,
    clickOnSave,
    registerWebsitePreviewTour,
} from "@website/js/tours/tour_utils";

const PRICELIST_SELECTOR_DROPDOWN_TOGGLE = ":iframe header div[name=pricelist_selector] .dropdown-toggle";

registerWebsitePreviewTour(
    "website_sale.shop_editor",
    {
        edition: true,
    },
    () => [
        {
            content: "Click on pricelist dropdown",
            trigger: PRICELIST_SELECTOR_DROPDOWN_TOGGLE,
            run: "click",
        },
        {
            trigger: `${PRICELIST_SELECTOR_DROPDOWN_TOGGLE}[aria-expanded=true]`,
        },
        {
            content: "Click somewhere else in the shop.",
            trigger: ":iframe input[name=search]",
            run: "click",
        },
        {
            trigger: `${PRICELIST_SELECTOR_DROPDOWN_TOGGLE}[aria-expanded=false]`,
        },
        {
            content: "Click on the pricelist again.",
            trigger: PRICELIST_SELECTOR_DROPDOWN_TOGGLE,
            run: "click",
        },
        {
            content: "Check pricelist dropdown opened",
            trigger: `${PRICELIST_SELECTOR_DROPDOWN_TOGGLE}[aria-expanded=true]`,
        },
    ]
);

registerWebsitePreviewTour(
    "website_sale.shop_editor_set_product_ribbon",
    {
        edition: true,
    },
    () => [
        {
            content: "Click on first product",
            trigger: ":iframe .oe_product:first",
            run: "click",
        },
        {
            content: "Open the ribbon selector",
            trigger: ".o_wsale_ribbon_select + button:contains('None')",
            run: "click",
        },
        {
            content: "Select a ribbon",
            trigger: ".o_popover div.o-dropdown-item:contains('Sale')",
            run: "click",
        },
        ...clickOnSave(),
        {
            content: "Check that the ribbon was properly saved",
            trigger: ':iframe .oe_product:first .o_ribbons:contains("Sale")',
        },
    ]
);

registerWebsitePreviewTour(
    "website_sale.shop_editor_create_and_set_product_ribbon",
    {
        edition: true,
    },
    () => [
        {
            content: "Click on first product",
            trigger: ":iframe .oe_product:first",
            run: "click",
        },
        changeOption("Product", "createRibbon"),
        {
            trigger: "[data-action-id='modifyRibbon'] input",
            run: "edit New Ribbon",
        },
        changeBackgroundColor(),
        {
            content: "Select the color #FF9C00",
            trigger: ".popover button[data-color='#FF9C00']",
            run: "click",
        },
        {
            content: "Check the ribbon name appears in the dropdown title",
            trigger: "[data-container-title='Product'] .o_hb_select_toggle:contains(New Ribbon)",
        },
        {
            content: "Check the background color preview displays correctly in the dropdown",
            trigger:
                "[data-action-id='setRibbon'] div:contains(New Ribbon) .o_wsale_color_preview[style*='rgb(255, 156, 0)']",
        },
        {
            content: "Check the font color preview displays correctly in the dropdown",
            trigger:
                "[data-action-id='setRibbon'] div:contains(New Ribbon) .o_wsale_color_preview[style='background-color: purple !important;']",
        },
        ...clickOnSave(),
        {
            content: "Check that the ribbon was properly saved",
            trigger:
                ":iframe .oe_product:first .o_ribbons:contains('New Ribbon')[style*='#FF9C00'][style*='purple']",
        },
    ]
);

registerWebsitePreviewTour(
    "shop_editor_no_alternative_products_visibility_tour",
    {
        edition: false,
    },
    () => [
        {
            content: "Select the product with alternative products",
            trigger: ':iframe .oe_product_cart[aria-label="product_with_alternative"] a',
            run: "click",
        },
        {
            content: "Ensure product page is loaded before clicking on Edit",
            trigger: ":iframe #product_details",
        },
        ...clickOnEditAndWaitEditMode(),
        {
            trigger: ":iframe .s_dynamic_snippet_title h4",
            run: "click",
        },
        {
            content: "Edit the alternative products section header",
            trigger: `:iframe .container[contenteditable="true"] h4`,
            run: function () {
                this.anchor.textContent = "Edited Alternative";
                this.anchor.dispatchEvent(new Event("input", { bubbles: true }));
            },
        },
        ...clickOnSave(),
        {
            content: "Navigate back to shop page",
            trigger: ":iframe .breadcrumb-item a",
            run: "click",
        },
        {
            content: "Select the product without alternative products",
            trigger: ':iframe .oe_product_cart[aria-label="product_without_alternative"] a',
            run: "click",
        },
        {
            content: "Ensure alternative products section is hidden",
            trigger: ":iframe .s_dynamic_snippet_products:not(:visible)",
        },
    ]
);

registerWebsitePreviewTour(
    "website_sale.product_page_image_background",
    {
        edition: true,
    },
    () => [
        {
            content: "Wait for the product page",
            trigger: ":iframe #product_detail",
        },
        {
            content: "Open the Style tab",
            trigger: "button[data-name='customize']",
            run: "click",
        },
        {
            content: "Open the color picker of the product images background",
            trigger: ".o_hb_row[data-label='Background'] .o_we_color_preview",
            run: "click",
        },
        {
            content: "Pick a theme color",
            trigger: ".o_colorpicker_section button[data-color='o-color-1']",
            run: "click",
        },
        {
            content: "Check that the product images use the color",
            trigger: ":iframe #product_detail[style*='--wsale-product-thumb-bg']",
        },
        ...clickOnSave(),
    ]
);
