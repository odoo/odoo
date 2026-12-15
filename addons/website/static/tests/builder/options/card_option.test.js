import { expect, test } from "@odoo/hoot";
import { tick } from "@odoo/hoot-mock";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
    setupWebsiteBuilderWithSnippet,
} from "@website/../tests/builder/website_helpers";
import { contains } from "@web/../tests/web_test_helpers";
import { animationFrame, click, press, queryOne, setInputRange, waitFor } from "@odoo/hoot-dom";
import { patchDragImage } from "@website/../tests/builder/image_test_helpers";
import { dummyBase64Img } from "@html_builder/../tests/helpers";
import { getContent } from "@html_editor/../tests/_helpers/selection";
import {
    insertText,
    simulateArrowKeyPress,
    splitBlock,
} from "@html_editor/../tests/_helpers/user_actions";

defineWebsiteModels();

test("set card width", async () => {
    await setupWebsiteBuilderWithSnippet("s_card");
    await contains(":iframe .s_card").click();
    await waitFor("[data-action-id='setCardWidth']");
    expect("[data-action-id='setCardWidth']").toHaveCount(2);
    expect(queryOne(":iframe .s_card").style.maxWidth).toBeEmpty();
    // Default value for range input is 100%
    expect("[data-action-id='setCardWidth'] input").toHaveValue(100);

    await setInputRange("[data-action-id='setCardWidth'] input", 50);
    await animationFrame();
    expect(":iframe .s_card").toHaveStyle({ maxWidth: "50%" });
});

test("set width and alignment of a card handled by its column", async () => {
    await setupWebsiteBuilderWithSnippet("s_cards_soft");
    await contains(":iframe .s_cards_soft .s_card").click();
    await waitFor("[data-action-id='setCardWidth'] input");
    expect("[data-action-id='setCardWidth'] input").toHaveValue(100);

    await setInputRange("[data-action-id='setCardWidth'] input", 50);
    await animationFrame();
    expect(":iframe .s_cards_soft .s_card:first").toHaveStyle({ maxWidth: "50%" });

    await contains(
        "[data-label='Card Width'] + [data-label='Alignment'] button[title='Center']"
    ).click();
    expect(":iframe .s_cards_soft .s_card:first").toHaveClass("mx-auto");
});

test("card width option is not available on the cards of a carousel", async () => {
    await setupWebsiteBuilderWithSnippet("s_carousel_cards");
    await contains(":iframe .s_carousel_cards_item.active .s_carousel_cards_card").click();
    await waitFor(
        ".o_hb_options_container[data-container-title^='Slide'] > .o_hb_bg_options_container"
    );
    await animationFrame();
    expect("[data-action-id='setCardWidth']").toHaveCount(0);
});

test("card width option is not available on the cards of a card slider", async () => {
    await setupWebsiteBuilderWithSnippet("s_card_slider");
    await contains(":iframe .s_card_slider_card").click();
    // The other card options are still available.
    await waitFor(".o_hb_options_container[data-container-title^='Card'] [data-label='Border']");
    await animationFrame();
    expect("[data-action-id='setCardWidth']").toHaveCount(0);
});

test("set card alignment", async () => {
    await setupWebsiteBuilderWithSnippet("s_card");
    await contains(":iframe .s_card").click();
    await waitFor("[data-action-id='setCardWidth'] input");
    expect("[data-action-id='setCardWidth'] input").toHaveValue(100);
    // Alignment option not available when card width is 100%
    expect("[data-label='Card Width'] + [data-label='Alignment']").toHaveCount(0);

    await setInputRange("[data-action-id='setCardWidth'] input", 50);
    await waitFor("[data-label='Card Width'] + [data-label='Alignment']");
    expect("[data-label='Card Width'] + [data-label='Alignment']").toHaveCount(1);

    expect(":iframe .s_card").not.toHaveClass(["me-auto", "mx-auto", "ms-auto"]);
    // Left alignment button is active by default
    expect("[data-label='Card Width'] + [data-label='Alignment'] button[title='Left']").toHaveClass(
        "active"
    );

    await click("[data-label='Card Width'] + [data-label='Alignment'] button[title='Center']");
    await animationFrame();
    expect(":iframe .s_card").toHaveClass("mx-auto");

    await click("[data-label='Card Width'] + [data-label='Alignment'] button[title='Right']");
    await animationFrame();
    expect(":iframe .s_card").toHaveClass("ms-auto");

    await click("[data-label='Card Width'] + [data-label='Alignment'] button[title='Left']");
    await animationFrame();
    expect(":iframe .s_card").toHaveClass("me-auto");
});

test("remove/add cover image", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilderWithSnippet("s_card", {
        loadIframeBuilderTemplates: true,
    });
    await contains(":iframe .s_card").click();
    await waitFor("[data-action-id='removeCoverImage']");
    // Button to remove cover image is available
    expect("[data-action-id='removeCoverImage']").toHaveCount(1);
    // Button to add cover image is not available
    expect("[data-action-id='addCoverImage']").toHaveCount(0);
    // Remove cover image
    await click("[data-action-id='removeCoverImage']");
    await waitSidebarUpdated();
    expect(":iframe .s_card .o_card_img_wrapper").toHaveCount(0);
    expect(":iframe .s_card").not.toHaveClass("o_card_img_top");
    await waitFor("[data-action-id='addCoverImage']");
    // Button to remove cover image is no longer available
    expect("[data-action-id='removeCoverImage']").toHaveCount(0);
    // Button to add cover image is now available
    expect("[data-action-id='addCoverImage']").toHaveCount(1);
    // Add cover image back again
    await click("[data-action-id='addCoverImage']");
    await waitSidebarUpdated();
    expect(":iframe .s_card .o_card_img_wrapper").toHaveCount(1);
});

const nestedCardsWithOneCover = `
    <div class="s_card card outer_card o_draggable" data-snippet="s_card" data-name="Card">
        <div class="card-body">
            <div class="s_card o_card_img_top card inner_card" data-snippet="s_card" data-name="Card">
                <figure class="o_card_img_wrapper mb-0 ratio ratio-16x9">
                    <img class="o_card_img card-img-top" src="/web/image/website.s_card_default_image_1" alt="" loading="lazy" data-mimetype="image/jpeg">
                </figure>
                <div class="card-body"/>
            </div>
        </div>
    </div>
`;

test("cover image options only appear on the right card when two of them are nested", async () => {
    await setupWebsiteBuilder(nestedCardsWithOneCover, { loadIframeBuilderTemplates: true });
    await contains(":iframe .outer_card").click();
    // No cover image options are displayed for the outer card
    expect("[data-action-id='setCoverImagePosition']").toHaveCount(0);
    expect("[data-action-id='removeCoverImage']").toHaveCount(0);

    await contains(":iframe .inner_card").click();
    await waitFor("[data-action-id='removeCoverImage']");
    // Cover image options are displayed for the inner card
    expect("[data-action-id='setCoverImagePosition']").toHaveCount(4);
    expect("[data-action-id='removeCoverImage']").toHaveCount(1);
});

test("set cover image position", async () => {
    await setupWebsiteBuilderWithSnippet("s_card");
    await contains(":iframe .s_card").click();
    await waitFor("[data-action-id='setCoverImagePosition']");
    // As per html content: image is on top
    expect(":iframe .s_card").toHaveClass("o_card_img_top");
    expect(":iframe .s_card .o_card_img").toHaveClass("card-img-top");
    // Top position is active
    expect("[data-action-id='setCoverImagePosition'][title='Top']").toHaveClass("active");

    // Set image position to left
    await click("[data-action-id='setCoverImagePosition'][title='Left']");
    await waitFor("[data-action-id='setCoverImagePosition'][title='Left'].active");
    expect(":iframe .s_card").toHaveClass(["o_card_img_horizontal", "flex-lg-row"]);
    expect(":iframe .s_card .o_card_img").toHaveClass("rounded-start");

    // Set image position to right
    await click("[data-action-id='setCoverImagePosition'][title='Right']");
    await waitFor("[data-action-id='setCoverImagePosition'][title='Right'].active");
    expect(":iframe .s_card").toHaveClass(["o_card_img_horizontal", "flex-lg-row-reverse"]);
    expect(":iframe .s_card .o_card_img").toHaveClass("rounded-end");

    // Set image position to bottom
    await click("[data-action-id='setCoverImagePosition'][title='Bottom']");
    await waitFor("[data-action-id='setCoverImagePosition'][title='Bottom'].active");
    expect(":iframe .s_card").toHaveClass(["o_card_img_bottom", "flex-column-reverse"]);
    expect(":iframe .s_card").not.toHaveClass([
        "o_card_img_horizontal",
        "flex-lg-row",
        "flex-lg-row-reverse",
    ]);
    expect(":iframe .s_card .o_card_img").toHaveClass("card-img-bottom");

    // Remove cover image
    await click("[data-action-id='removeCoverImage']");
    await waitFor("[data-action-id='addCoverImage']");
    expect(":iframe .s_card").not.toHaveClass([
        "o_card_img_top",
        "o_card_img_bottom",
        "o_card_img_horizontal",
        "flex-lg-row",
        "flex-lg-row-reverse",
        "flex-column-reverse",
    ]);
    // Position buttons are no longer available
    expect("[data-action-id='setCoverImagePosition']").toHaveCount(0);
});

async function openRatioDropdownMenu() {
    click("[data-label='Ratio'] .dropdown");
    await waitFor(".popover.dropdown-menu");
}

test("set cover image ratio", async () => {
    await setupWebsiteBuilderWithSnippet("s_card");
    await contains(":iframe .s_card").click();

    // As per html content: image has a 16x9 ratio
    expect(":iframe .s_card .o_card_img_wrapper").toHaveClass(["ratio", "ratio-16x9"]);
    await waitFor("[data-label='Ratio'] ");
    expect("[data-label='Ratio'] .dropdown").toHaveText("Wide - 16/9");

    // Set image ratio to image default
    await openRatioDropdownMenu();
    await click(".dropdown-menu [data-class-action=''");
    await animationFrame();
    expect(":iframe .s_card .o_card_img_wrapper").not.toHaveClass("ratio");

    // Test square, landscape, wide and ultrawide ratios
    for (const ratioClass of ["ratio-1x1", "ratio-4x3", "ratio-16x9", "ratio-21x9"]) {
        await openRatioDropdownMenu();
        await click(`.dropdown-menu [data-class-action='ratio ${ratioClass}']`);
        await animationFrame();
        expect(":iframe .s_card .o_card_img_wrapper").toHaveClass(["ratio", ratioClass]);
    }

    // Set custom ratio
    await openRatioDropdownMenu();
    await click(".dropdown-menu [data-class-action='ratio o_card_img_ratio_custom']");
    await waitFor("[data-label='Custom Ratio'] input[type='range']");
    await setInputRange("[data-label='Custom Ratio'] input[type='range']", 60);
    await animationFrame();
    expect(":iframe .s_card .o_card_img_wrapper").toHaveClass("o_card_img_ratio_custom");
    expect(":iframe .s_card").toHaveStyle({ "--card-img-aspect-ratio": "60%" });
});

test("ratios supported for vertical images", async () => {
    const verticalRatioClasses = [
        "ratio-1x1",
        "ratio-4x3",
        "ratio-16x9",
        "ratio-21x9",
        "o_card_img_ratio_custom",
    ];
    await setupWebsiteBuilderWithSnippet("s_card");
    await contains(":iframe .s_card").click();
    await waitFor("[data-label='Ratio'] ");
    await openRatioDropdownMenu();
    // When cover image is on top, all ratios are available
    expect(":iframe .s_card").toHaveClass("o_card_img_top");
    expect(`.dropdown-menu [data-class-action='']`).toHaveCount(1); // Default image ratio
    for (const ratioClass of verticalRatioClasses) {
        expect(`.dropdown-menu [data-class-action='ratio ${ratioClass}']`).toHaveCount(1);
    }
    // Set image position to bottom
    await click("[data-action-id='setCoverImagePosition'][title='Bottom']");
    await waitFor("[data-action-id='setCoverImagePosition'][title='Bottom'].active");
    await openRatioDropdownMenu();
    expect(":iframe .s_card").toHaveClass("o_card_img_bottom");
    expect(`.dropdown-menu [data-class-action='']`).toHaveCount(1); // Default image ratio
    for (const ratioClass of verticalRatioClasses) {
        expect(`.dropdown-menu [data-class-action='ratio ${ratioClass}']`).toHaveCount(1);
    }
    // Set image position to left
    await click("[data-action-id='setCoverImagePosition'][title='Left']");
    await waitFor("[data-action-id='setCoverImagePosition'][title='Left'].active");
    expect(":iframe .s_card").toHaveClass(["o_card_img_horizontal", "flex-lg-row"]);
    await openRatioDropdownMenu();
    // When cover image is left or right, only default and square ratios are available
    expect(`.dropdown-menu [data-class-action='']`).toHaveCount(1); // Default image ratio
    expect(`.dropdown-menu [data-class-action='ratio ratio-1x1']`).toHaveCount(1); // Square
    for (const ratioClass of ["ratio-4x3", "ratio-16x9", "ratio-21x9", "o_card_img_ratio_custom"]) {
        expect(`.dropdown-menu [data-class-action='ratio ${ratioClass}']`).toHaveCount(0);
    }
});

test("set cover image width", async () => {
    await setupWebsiteBuilderWithSnippet("s_card");
    await contains(":iframe .s_card").click();

    await waitFor("[data-action-id='setCoverImagePosition']");
    // Width option not available when image is on top
    expect("[data-label='Width']").toHaveCount(0);
    // Width option still not available when image is on bottom
    await click("[data-action-id='setCoverImagePosition'][title='Bottom']");
    await waitFor("[data-action-id='setCoverImagePosition'][title='Bottom'].active");
    expect("[data-label='Width']").toHaveCount(0);
    // Set image position to left
    await click("[data-action-id='setCoverImagePosition'][title='Left']");
    await waitFor("[data-label='Width']");
    // Width option is now available
    expect("[data-label='Width']").toHaveCount(1);
    await setInputRange("[data-label='Width'] input", 25);
    await animationFrame();
    const cardImageWidthValue =
        queryOne(":iframe .s_card").style.getPropertyValue("--card-img-size-h");
    expect(parseFloat(cardImageWidthValue)).toBeWithin(24.9, 25.1);
});

test("cover image set to wide aspect ratio can be vertically aligned", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilderWithSnippet("s_card", {
        loadIframeBundles: true,
    });
    queryOne(":iframe .s_card figure img").src = dummyBase64Img;
    await contains(":iframe .s_card").click();
    await waitSidebarUpdated();
    await contains("[data-label='Position'] [data-action-id='coverImagePositionOverlay']").click();
    await waitFor(".o-overlay-container .o_we_overlay_dragger", { timeout: 2000 });

    const movement = 200;
    const positionStartDrag = { x: 100, y: 100 };
    const { startDrag, endDrag } = patchDragImage(
        ".o-overlay-container .o_we_overlay_dragger",
        positionStartDrag,
        { x: positionStartDrag.x + movement, y: positionStartDrag.y + movement }
    );

    await endDrag(await startDrag());

    await animationFrame();
    const cardImage = queryOne(":iframe .s_card .o_card_img");
    // Delta Y obtained by applying the formula in getDelta of CardImageOptionPlugin
    const deltaY = cardImage.clientHeight - cardImage.clientWidth;
    expect(parseInt(cardImage.style.objectPosition.split(" ")[1])).toBeCloseTo(
        // Formula derived from the one in onDragMove of ImagePositionOverlay
        // 50% being the starting position
        50 + (movement / deltaY) * 100,
        {
            message: "Image should only be dragged vertically and the right amount",
        }
    );
});

test("cover image position overlay blocks the builder sidebar", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilderWithSnippet("s_card", {
        loadIframeBundles: true,
    });
    queryOne(":iframe .s_card figure img").src = dummyBase64Img;
    await contains(":iframe .s_card").click();
    await waitSidebarUpdated();
    await contains("[data-label='Position'] [data-action-id='coverImagePositionOverlay']").click();
    await waitFor(".o-overlay-container .o_we_image_position_overlay");

    const overlayRect = queryOne(
        ".o-overlay-container .o_we_image_position_overlay"
    ).getBoundingClientRect();
    expect(overlayRect.left).toBe(0);
    expect(overlayRect.top).toBe(0);
    expect(overlayRect.width).toBe(window.innerWidth);
    expect(overlayRect.height).toBe(window.innerHeight);
});

const nestedCardsWithTwoCovers = `
    <div class="s_card o_card_img_top card outer_card o_draggable" data-snippet="s_card" data-name="Card">
        <figure class="o_card_img_wrapper mb-0 ratio ratio-16x9">
            <img class="o_card_img card-img-top" src="/web/image/website.s_card_default_image_1" alt="" loading="lazy" data-mimetype="image/jpeg">
        </figure>
        <div class="card-body">
            <div class="s_card o_card_img_top card inner_card" data-snippet="s_card" data-name="Card">
                <figure class="o_card_img_wrapper mb-0 ratio ratio-16x9">
                    <img class="o_card_img card-img-top" src="/web/image/website.s_card_default_image_1" alt="" loading="lazy" data-mimetype="image/jpeg">
                </figure>
                <div class="card-body"/>
            </div>
        </div>
    </div>
`;

test("cover image ratio option only act on the right card when two of them are nested", async () => {
    await setupWebsiteBuilder(nestedCardsWithTwoCovers);
    expect(":iframe figure.o_card_img_ratio_custom").toHaveCount(0);

    // Set custom ratio on the outer card cover, and check that only that cover
    // receives the o_card_img_ratio_custom class.
    await contains(":iframe .outer_card").click();
    await waitFor("[data-label='Ratio'] ");
    await openRatioDropdownMenu();
    await click(".dropdown-menu [data-class-action='ratio o_card_img_ratio_custom']");
    await waitFor("[data-label='Custom Ratio'] input[type='range']");
    expect(":iframe figure.o_card_img_ratio_custom").toHaveCount(1);
});

test.tags("desktop");
// Because up/down arrows are tested within a full page width layout.
test("navigate between cards with keyboard", async () => {
    const { getEditor } = await setupWebsiteBuilderWithSnippet("s_cards_grid");
    const editor = getEditor();
    const h2El = await waitFor(":iframe h2");
    const rowEl = await waitFor(":iframe div.row");
    await contains(":iframe .s_cards_grid :contains()").click(); // click on text
    await simulateArrowKeyPress(editor, "ArrowDown");
    await tick(); // await selectionchange
    await simulateArrowKeyPress(editor, "ArrowLeft");
    await tick(); // await selectionchange
    expect(getContent(h2El)).toMatch(/^.+\[\]$/);
    splitBlock(editor);
    expect(":iframe p[data-selection-placeholder]").toHaveCount(0);
    await insertText(editor, "/table");
    await press("Enter");
    await waitFor(".o-we-tablepicker");
    await press("Enter");
    const tableEl = await waitFor(":iframe table");
    expect(":iframe p[data-selection-placeholder]").toHaveCount(0);

    await insertText(editor, "1");
    await animationFrame(); // await selectionchange
    expect(getContent(tableEl)).toMatch(/>1\[\]<\/p>/);
    await simulateArrowKeyPress(editor, "ArrowDown");
    await animationFrame(); // await selectionchange
    expect(getContent(tableEl)).toMatch(/>1<\/p>/);
    await insertText(editor, "2");
    await animationFrame(); // await selectionchange
    expect(getContent(tableEl)).toMatch(/>2\[\]<\/p>/);
    await simulateArrowKeyPress(editor, "ArrowDown");
    await animationFrame(); // await selectionchange
    expect(getContent(tableEl)).toMatch(/>2<\/p>/);
    await insertText(editor, "3");
    await animationFrame(); // await selectionchange
    expect(getContent(tableEl)).toMatch(/>3\[\]<\/p>/);
    await simulateArrowKeyPress(editor, "ArrowDown");
    await animationFrame(); // await selectionchange
    expect(getContent(tableEl)).toMatch(/>3<\/p>/);
    expect(":iframe p[data-selection-placeholder]").toHaveCount(0);
    await simulateArrowKeyPress(editor, "ArrowDown"); // exit table
    await animationFrame(); // await selectionchange
    expect(":iframe p[data-selection-placeholder]").toHaveCount(0);
    expect(getContent(rowEl)).toMatch(/>Qu\[\]ality/);

    await simulateArrowKeyPress(editor, "ArrowDown");
    await animationFrame(); // await selectionchange
    expect(getContent(rowEl)).toMatch(/>We\[\] provide/);

    await simulateArrowKeyPress(editor, "ArrowDown");
    await animationFrame(); // await selectionchange
    expect(getContent(rowEl)).toMatch(/>Ex\[\]pertise/);

    await simulateArrowKeyPress(editor, "ArrowUp");
    await animationFrame(); // await selectionchange
    expect(getContent(rowEl)).toMatch(/>We\[\] provide/);

    await simulateArrowKeyPress(editor, "ArrowDown");
    await animationFrame(); // await selectionchange
    await simulateArrowKeyPress(editor, "ArrowLeft");
    await animationFrame(); // await selectionchange
    await simulateArrowKeyPress(editor, "ArrowLeft");
    await animationFrame(); // await selectionchange
    expect(getContent(rowEl)).toMatch(/>\[\]Expertise/);

    await simulateArrowKeyPress(editor, "ArrowLeft");
    await animationFrame(); // await selectionchange
    expect(getContent(rowEl)).toMatch(/finish.\[\]<\/p>/);

    await simulateArrowKeyPress(editor, "ArrowRight");
    await animationFrame(); // await selectionchange
    expect(getContent(rowEl)).toMatch(/>\[\]Expertise/);
});
