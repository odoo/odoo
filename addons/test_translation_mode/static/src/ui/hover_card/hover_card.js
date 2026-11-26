import { useRef, useState } from "@web/owl2/utils";
import { Component, onMounted, onPatched } from "@odoo/owl";
import { localization } from "@web/core/l10n/localization";
import { useService } from "@web/core/utils/hooks";
import {
    displayText,
    formatDetails,
    getMostUrgentState,
    getTermState,
    isListedTerm,
} from "../display_text";

export const HOVER_CARD_SELECTOR = ".o_test_translation_mode_hover_card";
/** In px, kept in sync with $o-translate-mode-hover-card-width. */
const CARD_WIDTH = 352;
/** The space kept between the card and the edges of the window, in px. */
const MARGIN = 8;
/** Beside a dropdown, the card starts no lower than this part of the window. */
const MAX_TOP_BESIDE = 0.5;
/** Texts above this part of the window get their card below them, the others above. */
const CARD_BELOW_LIMIT = 0.6;
/** The space between the text and the card, beyond the outline around the text, in px. */
const CARD_GAP = 8;

/**
 * Card shown when hovering a translatable text, with a link to each of its terms on Weblate.
 * It is positioned next to the element, without modifying it.
 */
export class TranslateModeHoverCard extends Component {
    static props = {};
    static template = "test_translation_mode.TranslateModeHoverCard";

    displayText = displayText;

    setup() {
        this.service = useService("translate_mode");
        this.serviceState = useState(this.service.state);
        // Raise the layers above dropdowns, popovers and dialogs, whatever their z-index.
        // Only do it when the card is shown for another text, not at each render
        // (e.g. while the page scrolls).
        const layerRef = useRef("layer");
        let raisedFor = null;
        const raise = () => {
            const layer = layerRef.el;
            const { el, idsKey } = this.serviceState.hoverCard || {};
            if (!layer) {
                raisedFor = null;
            } else if (
                raisedFor?.layer !== layer ||
                raisedFor.el !== el ||
                raisedFor.idsKey !== idsKey
            ) {
                raisedFor = { layer, el, idsKey };
                this.service.raiseLayers();
            }
        };
        onMounted(raise);
        onPatched(raise);
    }

    getItems() {
        const { ids } = this.serviceState.hoverCard;
        return ids
            .map((id) => {
                const term = this.serviceState.terms[id];
                return { id, term, state: getTermState(term), details: this.getDetails(id) };
            })
            .filter(({ term }) => isListedTerm(term));
    }

    /**
     * The state of the outline. It is the state needing attention first.
     *
     * @param {{ state: string }[]} items
     */
    getOutlineState(items) {
        return getMostUrgentState(items.map(({ state }) => state)) || "pending";
    }

    getOutlineStyle() {
        const { left, top, width, height } = this.serviceState.hoverCard.rect;
        return `left: ${left}px; top: ${top}px; width: ${width}px; height: ${height}px;`;
    }

    getCardStyle() {
        const { anchor, beside } = this.serviceState.hoverCard;
        const isRtl = localization.direction === "rtl";
        if (beside) {
            // After the floating container (dropdown...) holding the text,
            // or before it when there is no room, at the text's height.
            const right = beside.left + beside.width + CARD_GAP;
            const left = beside.left - CARD_GAP - CARD_WIDTH;
            const fitsRight = right + CARD_WIDTH + MARGIN <= window.innerWidth;
            const fitsLeft = left >= MARGIN;
            const onLeft = isRtl ? fitsLeft || !fitsRight : !fitsRight;
            const x = onLeft ? Math.max(MARGIN, left) : right;
            const y = Math.max(MARGIN, Math.min(anchor.top, window.innerHeight * MAX_TOP_BESIDE));
            return `left: ${x}px; top: ${y}px;`;
        }
        const { left, top, width, height } = anchor;
        // Aligned with the start of the element (its right edge in a right-to-left language),
        // within the screen.
        const start = isRtl ? left + width - CARD_WIDTH : left;
        const x = Math.max(MARGIN, Math.min(start, window.innerWidth - CARD_WIDTH - MARGIN));
        // Below the element when it is in the upper part of the screen, above otherwise.
        if (top + height / 2 < window.innerHeight * CARD_BELOW_LIMIT) {
            return `left: ${x}px; top: ${top + height + CARD_GAP}px;`;
        }
        return `left: ${x}px; bottom: ${window.innerHeight - top + CARD_GAP}px;`;
    }

    /**
     * @param {string} id
     * @returns {ReturnType<typeof formatDetails>}
     */
    getDetails(id) {
        return formatDetails(
            this.serviceState.hoverCard.places[id] || [],
            this.serviceState.terms[id]
        );
    }
}
