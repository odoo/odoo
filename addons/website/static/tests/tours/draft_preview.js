import {
    clickOnSave,
    openLinkPopup,
    registerWebsitePreviewTour,
} from "@website/js/tours/tour_utils";

const PARAGRAPH = ":iframe #wrap p:first-child";

registerWebsitePreviewTour(
    "website_draft_preview",
    {
        url: "/draft-test",
        edition: true,
    },
    () => [
        {
            content: "Change the text of the page",
            trigger: PARAGRAPH,
            run: "editor Draft content",
        },
        ...clickOnSave(),
        {
            content: "The preview shows the draft, marked as having changes",
            trigger: "[data-action='show_draft'].active:has(.o_website_draft_dot)",
        },
        {
            trigger: `${PARAGRAPH}:contains(Draft content)`,
        },
        {
            content: "Show the live website",
            trigger: "[data-action='show_live']",
            run: "click",
        },
        {
            content: "The live website does not have the change",
            trigger: `${PARAGRAPH}:contains(Live content)`,
        },
        {
            content: "Show the draft again",
            trigger: "[data-action='show_draft']",
            run: "click",
        },
        {
            trigger: `${PARAGRAPH}:contains(Draft content)`,
        },
        {
            content: "Publish the whole draft",
            trigger: "[data-action='go_live_website']",
            run: "click",
        },
        {
            content: "The preview is back on the live website, without draft",
            trigger:
                ".o_website_draft_preview:not(:has(.o_website_draft_dot)) [data-action='show_live'].active",
        },
        {
            content: "The live website has the change",
            trigger: `${PARAGRAPH}:contains(Draft content)`,
        },
    ]
);

registerWebsitePreviewTour(
    "website_draft_edit_another_page",
    {
        url: "/draft-test",
        edition: true,
    },
    () => [
        {
            content: "Change the text of the page",
            trigger: PARAGRAPH,
            run: "editor Draft content",
        },
        ...openLinkPopup({
            trigger: ":iframe #wrap a[href='/contactus']",
            url: "/contactus",
        }),
        {
            content: "Open the page of the link",
            trigger: ".o-we-linkpopover .o_we_url_link",
            run: "click",
        },
        {
            content: "The page of the link is shown, in the draft",
            trigger: ":iframe html[data-view-xmlid='website.contactus'][data-draft-preview='1']",
        },
        {
            content: "The editor is open on it",
            trigger: ".o_builder_sidebar_open",
        },
        {
            trigger: ":iframe html[data-view-xmlid='website.contactus'] .odoo-editor-editable",
        },
    ]
);
