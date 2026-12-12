import { expect, test } from "@odoo/hoot";
import { contains } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilderWithSnippet,
} from "@website/../tests/builder/website_helpers";
import { queryFirst, queryOne, waitFor, waitUntil } from "@odoo/hoot-dom";

defineWebsiteModels();

test("Reordering a carousel item should update the container title", async () => {
    const { getEditor, getEditableContent } = await setupWebsiteBuilderWithSnippet("s_carousel");
    // Add a class on the first slide to identify it.
    const editableEl = getEditableContent();
    const firstItemEl = editableEl.querySelector(".carousel-item");
    firstItemEl.classList.add("first-slide");

    const editor = getEditor();
    const builderOptions = editor.shared.builderOptions;
    const expectOptionContainerToInclude = (elem) => {
        expect(builderOptions.getContainers().map((container) => container.element)).toInclude(
            elem
        );
    };

    await contains(":iframe .first-slide").click();
    await waitFor("[data-action-value='next']");
    expect("[data-container-title='Slide (1/3)']").toHaveCount(1);
    await contains("[data-action-value='next']").click();
    expectOptionContainerToInclude(firstItemEl);
    expect("[data-container-title='Slide (2/3)']").toHaveCount(1);
    await contains("[data-action-value='next']").click();
    expectOptionContainerToInclude(firstItemEl);
    expect("[data-container-title='Slide (3/3)']").toHaveCount(1);
});

test("Remove slide", async () => {
    await setupWebsiteBuilderWithSnippet("s_carousel", {
        loadIframeBundles: true,
        loadAssetsFrontendJS: true,
    });

    expect(":iframe .carousel-item").toHaveCount(3);
    await contains(":iframe .carousel-item").click();

    const removeSlideButton = await waitFor("button[title='Remove Slide']");
    removeSlideButton.click();
    removeSlideButton.click();
    await waitFor("[data-container-title='Slide (2/2)']", {
        message:
            "Clicking on Remove slide twice without waiting should not crash " +
            "and remove only one slide. Then it should focus on the previous slide.",
    });

    expect(":iframe .carousel-item").toHaveCount(2);
    expect(":iframe .carousel-item.active").toHaveCount(1);

    expect(":iframe .carousel-indicators > *").toHaveCount(2);
    expect(":iframe .carousel-indicators > .active").toHaveCount(1);
});

test("Should disable reordering and navigation buttons when carousel has a single slide", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilderWithSnippet("s_carousel", {
        loadIframeBundles: true,
        loadAssetsFrontendJS: true,
    });
    expect(":iframe .carousel-item").toHaveCount(3);
    await contains(":iframe .carousel-item").click();
    expect("[data-action-value='first']").toHaveClass("disabled");

    await contains("button[title='Move Backward']").click();
    await waitSidebarUpdated();
    expect("[data-container-title='Slide (3/3)']").toHaveCount(1);
    expect("[data-action-value='last']").toHaveClass("disabled");

    await contains("button[title='Remove Slide']").click();
    await waitSidebarUpdated();
    expect("[data-container-title='Slide (2/2)']").toHaveCount(1);

    await contains("button[title='Remove Slide']").click();
    await waitSidebarUpdated();
    expect("[data-container-title='Slide (1/1)']").toHaveCount(1);

    const reorderingButtons = ["first", "prev", "next", "last"];
    for (const button of reorderingButtons) {
        expect(`[data-action-value='${button}']`).toHaveClass("disabled");
    }

    expect('[data-label="Re-order"]').toHaveAttribute("data-disabled");
    expect("button[title='Move Backward']").not.toBeEnabled();
    expect("button[title='Move Forward']").not.toBeEnabled();
    expect("button[title='Remove Slide']").not.toBeEnabled();
});

// The Carousel option has an "Add Slide" button too: target the slide header.
const slideHeaderAddButton = "[data-container-title^='Slide'] button[aria-label='Add Slide']";

// Same checks as the snippet_carousel tour's checkSlides (slide count and
// active slide), plus one indicator per slide.
function expectSlides(count, activePosition) {
    expect(":iframe .carousel-item").toHaveCount(count);
    expect(":iframe .carousel-item.active").toHaveCount(1);
    expect(`:iframe .carousel-item:nth-child(${activePosition})`).toHaveClass("active");
    expect(":iframe .carousel-indicators > *").toHaveCount(count);
}

test("Add slide from the Carousel option, then remove it", async () => {
    await setupWebsiteBuilderWithSnippet("s_carousel", {
        loadIframeBundles: true,
        loadAssetsFrontendJS: true,
    });
    await contains(":iframe .carousel-item").click();
    const unfoldCarouselEl = queryFirst(
        ".o_hb_options_container[data-container-title='Carousel'] .o_hb_options_container_label i[data-icon='arrow_right']"
    );
    if (unfoldCarouselEl) {
        await contains(unfoldCarouselEl).click();
    }
    await contains(
        ".o_hb_options_container[data-container-title='Carousel'] [data-action-id='addSlide']"
    ).click();
    await waitFor("[data-container-title='Slide (2/4)']", {
        message: "The slide counter should be updated after adding a slide.",
    });
    expectSlides(4, 2);

    await contains("button[aria-label='Remove Slide']").click();
    await waitFor("[data-container-title='Slide (1/3)']", {
        message: "Removing a slide added by the Carousel option should still work.",
    });
    expectSlides(3, 1);
});

test("Quickly adding and removing slides should not crash", async () => {
    await setupWebsiteBuilderWithSnippet("s_carousel", {
        loadIframeBundles: true,
        loadAssetsFrontendJS: true,
    });
    await contains(":iframe .carousel-item").click();

    // Count the slides added and removed, as the intermediate states (4 then
    // 3 slides) can't be told apart from the final one (4 slides).
    let added = 0;
    let removed = 0;
    const isSlide = (node) => node.classList?.contains("carousel-item");
    const observer = new MutationObserver((records) => {
        for (const record of records) {
            added += [...record.addedNodes].filter(isSlide).length;
            removed += [...record.removedNodes].filter(isSlide).length;
        }
    });
    observer.observe(queryOne(":iframe .carousel-inner"), { childList: true });

    // Click without waiting: each click is queued while the previous
    // operation (and its slide transition) is still running.
    const addSlideButton = await waitFor(slideHeaderAddButton);
    const removeSlideButton = queryOne("button[aria-label='Remove Slide']");
    addSlideButton.click();
    removeSlideButton.click();
    addSlideButton.click();
    await waitUntil(() => added === 2 && removed === 1, {
        message: "All the queued add/remove operations should be applied.",
    });
    observer.disconnect();

    // The last add is inserted before its slide transition ends: wait for the
    // new slide to become active, then for the sidebar to target it.
    await waitFor(":iframe .carousel-item:nth-child(2).active", {
        message: "The slide added last should become the active one.",
    });
    await waitFor("[data-container-title='Slide (2/4)']");
    expectSlides(4, 2);
});
