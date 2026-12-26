import { registry } from "@web/core/registry";
import {
    registerWebsitePreviewTour,
    clickOnEditAndWaitEditMode,
    clickOnSave,
    switchToLang,
} from "@website/js/tours/tour_utils";

const openSeoModal = () => [
    {
        content: "click on the site menu",
        trigger: "button[data-menu-xmlid='website.menu_site']",
        run: "click",
    },
    {
        content: "click on the 'Optimize SEO' menu item",
        trigger: "a[data-menu-xmlid='website.menu_optimize_seo']",
        run: "click",
    },
    {
        content: "check if the Optimize SEO modal is successfully triggered",
        trigger: ".oe_seo_configuration",
    },
];

const saveSeoModal = () => [
    {
        content: "Save SEO configuration",
        trigger: ".oe_seo_configuration .modal-footer .btn-primary",
        run: "click",
    },
    {
        content: "Wait for SEO modal to close",
        trigger: "body:not(:has(.modal))",
    },
];

registerWebsitePreviewTour("website.test_website_seo_content_checks", {}, () => [
    ...openSeoModal(),
    {
        content: "The skipped heading level is reported in the overview",
        trigger: ".oe_seo_configuration .o_seo_overview .alert-warning:contains('Headings')",
    },
    {
        content: "The skipped heading level is reported in the content checks",
        trigger:
            ".oe_seo_configuration .o_seo_headings_issues:contains('Heading elements should appear in a sequentially-descending order')",
    },
    {
        content: "There is only one H1, which is not reported",
        trigger: ".oe_seo_configuration .o_seo_headings_issues:not(:contains('H1'))",
    },
    {
        content: "check that the image from s_banner has been loaded in the modal",
        trigger:
            ".oe_seo_configuration .o_seo_images_check img[src='/web/image/website.s_banner_default_image']",
    },
    {
        content: "Add an alt to one of the images",
        trigger: ".oe_seo_configuration .o_seo_images_check input.form-control.is-invalid",
        run: "edit A very good description",
    },
    ...saveSeoModal(),
    {
        content: "Check that the image's alt was properly edited",
        trigger: ":iframe #wrapwrap #zone_left img[alt='A very good description']",
    },
    ...openSeoModal(),
    {
        content: "Check the modifications are still present in the modal",
        trigger: ".oe_seo_configuration .o_seo_images_check input.form-control.is-valid",
        run() {
            if (this.anchor.value !== "A very good description") {
                throw new Error("The input should have the image's alt as a value");
            }
        },
    },
]);

const seoTestPageRow = ".o_data_row:has(.o_data_cell[name=name]:contains('SEO Test Page'))";

registry.category("web_tour.tours").add("website.test_website_seo_page_url", {
    steps: () => [
        {
            content: "The SEO of the page was not checked yet",
            trigger: `${seoTestPageRow} .o_field_website_seo_check button.text-muted`,
        },
        {
            content: "Select the page",
            trigger: `${seoTestPageRow} .o_list_record_selector input[type=checkbox]`,
            run: "click",
        },
        {
            content: "Open the actions",
            trigger: ".o_cp_action_menus button:text(actions)",
            run: "click",
        },
        {
            content: "Check the SEO of the page",
            trigger: ".o-dropdown--menu span:contains('Check SEO')",
            run: "click",
        },
        {
            content: "Open the SEO optimizer of the page, whose description is too short",
            trigger: `${seoTestPageRow} .o_field_website_seo_check button.text-warning`,
            run: "click",
        },
        {
            content: "The optimizer opens on top of the page",
            trigger: ".oe_seo_configuration",
            // The website preview has to be loaded first
            timeout: 20000,
        },
        {
            content: "The redirection is only proposed once the URL changes",
            trigger: ".oe_seo_configuration:not(:has(#website_redirect_old_url))",
        },
        {
            content: "Change the URL of the page",
            trigger: ".oe_seo_configuration #website_custom_url",
            run: "edit optimize-seo-test-page-new",
        },
        {
            content: "Redirect the old URL",
            trigger: ".oe_seo_configuration #website_redirect_old_url",
            run: "click",
        },
        {
            content: "The redirection is permanent by default",
            trigger: ".oe_seo_configuration select:value(301)",
        },
        ...saveSeoModal(),
        {
            content: "Wait for the page to be reloaded at its new URL",
            trigger: ":iframe head:hidden link[rel=canonical][href$='/optimize-seo-test-page-new']",
        },
        ...switchToLang("fr"),
        ...openSeoModal(),
        {
            content: "Translate the URL of the page",
            trigger: ".oe_seo_configuration #website_custom_url",
            run: "edit /optimize-seo-test-page-fr",
        },
        {
            content: "Translated URLs cannot be redirected",
            trigger: ".oe_seo_configuration .o_seo_redirect:not(:has(#website_redirect_old_url))",
        },
        ...saveSeoModal(),
    ],
});

registerWebsitePreviewTour(
    "seo_multilang_alt_check",
    // The image and its default language alt text are set up server side.
    {},
    () => [
        ...openSeoModal(),
        {
            content: "The content checks are editable while the translation is up to date",
            trigger: ".o_seo_images_check:not(:has(.o_seo_checks_overlay))",
        },
        {
            content: "Alt text is prefilled from default language",
            trigger: ".o_seo_images_check input.is-valid",
            run() {
                if (this.anchor.value !== "alt text in English") {
                    throw new Error("Alt text should be inherited from the default language");
                }
            },
        },
        {
            content: "Translate alt text to French",
            trigger: ".o_seo_images_check input.is-valid",
            run: "edit alt text in French",
        },
        ...saveSeoModal(),
        {
            content: "Image alt attribute is updated in French",
            trigger: ":iframe .s_text_image img[alt='alt text in French']",
        },
        ...switchToLang("en"),
        {
            content: "Default language alt text is preserved",
            trigger: ":iframe .s_text_image img[alt='alt text in English']",
        },
        ...clickOnEditAndWaitEditMode(),
        {
            content: "Select the image",
            trigger: ":iframe .s_text_image img",
            run: "click",
        },
        {
            content: "Describe it again in the default language, which delays its translation",
            trigger: ".o_hb_row[data-label='Description'] input",
            run: "edit a photograph of the sea && click body",
        },
        ...clickOnSave(),
        ...switchToLang("fr"),
        ...openSeoModal(),
        {
            content: "The content checks are overlaid while the translation is out of date",
            trigger:
                ".o_seo_images_check .o_seo_checks_overlay:contains('Translation may differ from original content')",
        },
        {
            content: "The alt text cannot be edited either",
            trigger: ".o_seo_images_check input:disabled",
        },
        ...saveSeoModal(),
        {
            content: "Saving the dialog left the delayed translation to the user",
            trigger: ":iframe .s_text_image img[alt='alt text in French']",
        },
    ]
);

registerWebsitePreviewTour("seo_video_description_check", {}, () => [
    ...openSeoModal(),
    {
        content: "The video is reported as missing a description",
        trigger: ".o_seo_images_check input.is-invalid",
        run: "edit This is a description of the video",
    },
    {
        content: "The warning is gone",
        trigger: ".o_seo_images_check input.is-valid",
    },
    ...saveSeoModal(),
    {
        content: "The description is applied as the iframe title",
        trigger: ":iframe .media_iframe_video iframe[title='This is a description of the video']",
    },
]);
