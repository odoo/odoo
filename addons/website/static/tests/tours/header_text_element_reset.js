import { stepUtils } from "@web_tour/tour_utils";
import { registerWebsitePreviewTour } from "@website/js/tours/tour_utils";

registerWebsitePreviewTour(
    "header_text_element_reset",
    {
        url: "/",
        edition: true,
    },
    () => [
        {
            content: "Edit the header text element",
            trigger: ":iframe #wrapwrap > header .s_text_block span.o_force_ltr small",
            run: "editor EDITED",
        },
        {
            content: "Check that the header text element is marked dirty",
            trigger: ":iframe #wrapwrap > header .o_dirty:contains(EDITED)",
        },
        {
            content: "Select the header to show its options",
            trigger: ":iframe #wrapwrap > header .s_text_block",
            run: "click",
        },
        {
            content: "Hide the header text element",
            trigger:
                ".hb-row[data-label='Visuals'] button[title='Text Elements (e.g. phone number)'].active",
            run: "click",
        },
        stepUtils.waitIframeIsReady(),
        {
            content: "Check that the editor reloaded without the header text element",
            trigger: ":iframe #wrapwrap > header:not(:has(.s_text_block span.o_force_ltr))",
        },
        {
            content: "Check that the builder is not disabled",
            trigger: ".o-website-builder_sidebar:not(:has(.o_builder_disabled))",
        },
    ]
);
