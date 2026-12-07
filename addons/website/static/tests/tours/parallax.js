import {
    changeOptionInPopover,
    clickOnEditAndWaitEditMode,
    clickOnSave,
    clickOnSnippet,
    insertSnippet,
    registerWebsitePreviewTour,
} from "@website/js/tours/tour_utils";

const coverSnippet = { id: "s_cover", name: "Cover", groupName: "Intro" };

registerWebsitePreviewTour(
    "test_parallax",
    {
        edition: true,
    },
    () => [
        ...insertSnippet(coverSnippet),
        ...clickOnSnippet(coverSnippet),
        ...changeOptionInPopover("Cover", "Scroll Effect", "Parallax to Top"),
        {
            content: "Check that the option was correctly applied",
            trigger: ":iframe span.s_parallax_bg[style*=top][style*=bottom][style*=transform]",
        },
        ...clickOnSave(),
        ...clickOnEditAndWaitEditMode(),
        {
            content: "The parallax should not add o_dirty when entering edit mode",
            trigger: ":iframe #wrap:not(.o_dirty)",
        },
    ]
);
