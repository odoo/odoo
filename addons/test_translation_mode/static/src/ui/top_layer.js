/**
 * The outlines and the hover card are shown in the top layer of the browser,
 * above everything in the page whatever its z-index or stacking context (dropdowns,
 * popovers and dialogs open in containers of their own).
 * Their elements have the `popover="manual"` attribute and the `o_test_translation_mode_layer` class.
 */
import { HOVER_CARD_SELECTOR } from "./hover_card/hover_card";

const LAYER_SELECTOR = ".o_test_translation_mode_layer";

/**
 * Show the layers in the top layer again, the hover card last (on top).
 * In the top layer, the last element shown is on top.
 * So they are shown again in case something else was shown in the meantime,
 * e.g. the picker of a customizable select.
 * That picker can't be detected, as it is a pseudo-element.
 */
export function showLayersOnTop() {
    const hasCard = (el) => Boolean(el.querySelector(HOVER_CARD_SELECTOR));
    // The layer of the hover card is raised last, so that it ends up on top.
    const layers = [...document.querySelectorAll(LAYER_SELECTOR)].sort(
        (a, b) => hasCard(a) - hasCard(b)
    );
    for (const el of layers) {
        // Hiding resets the scroll of the elements inside (e.g. a long card).
        const card = el.querySelector(HOVER_CARD_SELECTOR);
        const scrollTop = card?.scrollTop;
        if (el.matches(":popover-open")) {
            el.hidePopover();
        }
        el.showPopover();
        if (card) {
            card.scrollTop = scrollTop;
        }
    }
}
