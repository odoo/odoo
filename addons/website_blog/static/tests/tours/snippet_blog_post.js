import {
    changeOptionInPopover,
    clickOnSnippet,
    insertSnippet,
    registerWebsitePreviewTour,
} from "@website/js/tours/tour_utils";

registerWebsitePreviewTour(
    "snippet_blog_bost",
    {
        url: "/",
        edition: true,
    },
    () => [
        // Check that the cover image option is only available when one blog post is displayed
        ...insertSnippet({
            id: "s_blog_posts_single_aside",
            name: "Blog Post",
            groupName: "Blogs",
        }),
        ...clickOnSnippet(".s_dynamic_snippet_blog_posts"),
        ...changeOptionInPopover("Blog Post", "Fetched Elements", "[data-action-param='3']"),
        {
            content: "Check if the cover image option is not visible",
            trigger: "[data-container-title='Blog Post']:not(:has([data-label='Cover Image']))",
        },
        ...changeOptionInPopover("Blog Post", "Fetched Elements", "[data-action-param='1']"),
        {
            content: "Check if the cover image option is visible",
            trigger: "[data-container-title='Blog Post'] [data-label='Cover Image']",
        },
        {
            content: "Check that the cover image container is displayed",
            trigger: ":iframe .s_dynamic_snippet_blog_posts .o_record_cover_container",
        },
        {
            content: "Disable the cover image",
            trigger: "[data-container-title='Blog Post'] [data-label='Cover Image'] .o-hb-checkbox",
            run: "click",
        },
        {
            content: "Check that the cover image container has been removed",
            trigger:
                ":iframe .s_dynamic_snippet_blog_posts:not(:has(.o_record_cover_container))",
        },
        {
            content: "Re-enable the cover image",
            trigger: "[data-container-title='Blog Post'] [data-label='Cover Image'] .o-hb-checkbox",
            run: "click",
        },
        {
            content: "Check that the cover image container is displayed again",
            trigger: ":iframe .s_dynamic_snippet_blog_posts .o_record_cover_container",
        },
    ]
);
