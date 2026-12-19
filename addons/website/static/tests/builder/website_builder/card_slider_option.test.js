import { animationFrame, expect, test } from "@odoo/hoot";
import { contains } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilderWithSnippet,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

test("Check the Card Slider snippet base behaviors", async () => {
    const { getEditor } = await setupWebsiteBuilderWithSnippet("s_card_slider");
    const history = getEditor().shared.history;
    expect(":iframe .s_card_slider_item").toHaveCount(6);

    // Add a card with the "Add Card" option (clone the last card).
    await contains(":iframe .s_card_slider").click();
    await contains(".o_hb_options_container button[data-action-id='addCardSliderItem']").click();
    await animationFrame();
    expect(".o_hb_options_container_label:contains('Card (7/7)')").toHaveCount(1);
    expect(":iframe .s_card_slider_item").toHaveCount(7);

    // Add a card with the container "+" button (and undo/redo).
    await contains(".o_hb_options_container_header button[title='Add Card']").click();
    await animationFrame();
    expect(".o_hb_options_container_label:contains('Card (8/8)')").toHaveCount(1);
    expect(":iframe .s_card_slider_item").toHaveCount(8);

    history.undo();
    await animationFrame();
    expect(".o_hb_options_container_label:contains('Card (7/7)')").toHaveCount(1);
    expect(":iframe .s_card_slider_item").toHaveCount(7);

    history.redo();
    await animationFrame();
    expect(".o_hb_options_container_label:contains('Card (8/8)')").toHaveCount(1);
    expect(":iframe .s_card_slider_item").toHaveCount(8);

    // Slide to the previous card.
    await contains(".o_hb_options_container_header button[title='Move Backward']").click();
    await animationFrame();
    expect(".o_hb_options_container_label:contains('Card (7/8)')").toHaveCount(1);

    // Remove a card (and undo/redo).
    await contains(".o_hb_options_container_header button[title='Remove Card']").click();
    await animationFrame();
    expect(".o_hb_options_container_label:contains('Card (6/7)')").toHaveCount(1);
    expect(":iframe .s_card_slider_item").toHaveCount(7);

    history.undo();
    await animationFrame();
    expect(".o_hb_options_container_label:contains('Card (7/8)')").toHaveCount(1);
    expect(":iframe .s_card_slider_item").toHaveCount(8);

    history.redo();
    await animationFrame();
    expect(".o_hb_options_container_label:contains('Card (6/7)')").toHaveCount(1);
    expect(":iframe .s_card_slider_item").toHaveCount(7);

    // Slide to the next card.
    await contains(".o_hb_options_container_header button[title='Move Forward']").click();
    await animationFrame();
    expect(".o_hb_options_container_label:contains('Card (7/7)')").toHaveCount(1);
});

test("Card slider arrows are hidden according to the number of cards and displayed cards", async () => {
    const arrowsWrapperSelector = ":iframe .s_card_slider_arrows_wrapper";
    const setDisplayedCards = async (n) => {
        await contains(
            ".o_hb_options_container [data-label='Displayed Cards'] .dropdown-toggle"
        ).click();
        await contains(
            `.o_hb_select_dropdown_item[data-action-param='o_displayed_items_${n}']`
        ).click();
        await animationFrame();
        expect(":iframe .s_card_slider").toHaveClass(`o_displayed_items_${n}`);
    };

    const removeCard = async () => {
        await contains(".o_hb_options_container_header button[title='Remove Card']").click();
        await animationFrame();
    };

    await setupWebsiteBuilderWithSnippet("s_card_slider");
    await contains(":iframe .s_card_slider_item").click();
    await contains(".o_hb_options_container_label").click(); // Unfold the section container.

    // 6 cards, 4 displayed: arrows are never hidden.
    expect(":iframe .s_card_slider_item").toHaveCount(6);
    expect(":iframe .s_card_slider").toHaveClass("o_displayed_items_4");
    expect(arrowsWrapperSelector).not.toHaveClass("d-none");
    expect(arrowsWrapperSelector).not.toHaveClass("d-md-none");
    expect(arrowsWrapperSelector).not.toHaveClass("d-xl-none");

    // 5 cards, 5 displayed: arrows only visible below xl.
    await removeCard();
    await setDisplayedCards(5);
    expect(":iframe .s_card_slider_item").toHaveCount(5);
    expect(arrowsWrapperSelector).toHaveClass("d-xl-none");

    // 2 cards: arrows only visible below md.
    await removeCard();
    await removeCard();
    await removeCard();
    expect(":iframe .s_card_slider_item").toHaveCount(2);
    expect(arrowsWrapperSelector).toHaveClass("d-md-none");

    // 1 card: arrows are always hidden.
    await removeCard();
    expect(":iframe .s_card_slider_item").toHaveCount(1);
    expect(arrowsWrapperSelector).toHaveClass("d-none");

    // Adding a card shows the arrows again below md.
    await contains(".o_hb_options_container button[data-action-id='addCardSliderItem']").click();
    await animationFrame();
    expect(":iframe .s_card_slider_item").toHaveCount(2);
    expect(arrowsWrapperSelector).toHaveClass("d-md-none");
});
