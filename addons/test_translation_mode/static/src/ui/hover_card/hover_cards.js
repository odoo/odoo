/**
 * The hover cards. This file decides which card is shown, when, with which terms, and where.
 *
 * Hovering an element shows the terms of the closest element showing some,
 * plus the texts shown *for* it by an ancestor (tooltips, aria-labels).
 * The pointer may also be over a text drawn on a canvas, which gets no pointer events.
 */
import { canvasTextAt, containsElement } from "../../scan/canvas_texts";
import {
    getFloatingContainer,
    getTopLevelRect,
    IGNORE_SELECTOR,
    isPageSized,
    isElementVisible,
} from "../../core/page";
import { describePlace, TermIndex } from "../../scan/scan";
import { HOVER_CARD_SELECTOR } from "./hover_card";

/**
 * @typedef {import("../../scan/scan").TermElement} TermElement
 * @typedef {{ el: Element, ids: string[], idsKey: string }} HoveredTerms the terms
 *  to show, and the element to outline (the outermost one holding them)
 */

/** Toggles of dropdowns, when their dropdown is open. */
const OPEN_TOGGLE_SELECTOR =
    '[aria-expanded="true"]:is(.dropdown-toggle, .o-dropdown, [aria-haspopup]:not([aria-haspopup="false"]))';
/** Open dropdowns, rendered apart from their toggle (in the overlay container). */
const OPEN_DROPDOWN_SELECTOR = ".o-dropdown--menu, .dropdown-menu.show";
/** Delay before showing a hover card, so that moving across the page doesn't flash cards. */
export const SHOW_DELAY = 150;
/** Delay before hiding or switching a hover card, to let the pointer reach it. */
export const LEAVE_DELAY = 300;
/**
 * Small interactive elements whose texts are usually in child elements.
 * When hovering their padding, the card shows the terms of their descendants.
 */
const HOVER_CONTAINER_SELECTOR =
    "a, button, label, th, .dropdown-item, [role=button], [role=menuitem], [role=tab]";
/** @param {string} place */
const isShownOnHover = (place) => describePlace(place).onHover;
/**
 * Texts shown for the hovered element without being part of it, held by an ancestor.
 * Each entry is [selector of the closest holder, attributes holding the texts].
 */
const ANCESTOR_TEXTS = [
    ["[title]", new Set(["title"])], // Native tooltip.
    ["[data-tooltip], [data-tooltip-info]", new Set(["data-tooltip", "data-tooltip-info"])], // Odoo tooltip.
    [HOVER_CONTAINER_SELECTOR, new Set(["aria-label"])],
];

/**
 * Which hover card is shown, and where. A card is shown when the pointer rests on a text.
 * Leaving the text (or switching to another one) is delayed, so the pointer can travel to the card
 * and click its links.
 *
 * How a card is shown:
 * 1. pointerMove finds the terms under the pointer.
 *    When they differ from those of the shown card, it starts a timer (SHOW_DELAY,
 *    or LEAVE_DELAY when a card is shown).
 * 2. When the timer ends, _show keeps the element hovered as the target.
 * 3. update finds the terms of the target again, with the last scan,
 *    and writes the card in state.hoverCard.
 *    The service also calls it after each scan and scroll, so the card follows the page.
 *
 * Writes `state.hoverCard`. It holds what the shown card is about (see getHoverCard),
 * or null when no card is shown.
 */
export class HoverCards {
    _finder = new HoverFinder(new TermIndex());
    /** @type {Element | null} element the card is shown for (under the pointer) */
    _target = null;
    _timeout = null;
    /** @type {{ x: number, y: number } | null} pointer position in the top-level viewport */
    _pointer = null;
    /**
     * The element clicked while its card was shown.
     * Its card stays hidden until the pointer goes to another text,
     * so that it doesn't cover the menu the click opened.
     *
     * @type {Element | null}
     */
    _dismissedEl = null;
    /**
     * Whether the pointer is over the shown card.
     * Raising the layers then would stop its scrolling (see raiseLayers).
     */
    pointerInCard = false;

    /**
     * @param {{ hoverCard: object | null }} state
     */
    constructor(state) {
        this.state = state;
    }

    /**
     * @param {PointerEvent} ev from the page or one of its iframes
     */
    pointerMove(ev) {
        if (ev.pointerType === "touch" || ev.target?.nodeType !== Node.ELEMENT_NODE) {
            return;
        }
        const target = ev.target;
        // The pointer position in the top-level viewport. Events may come from iframes.
        const frame = target.ownerDocument.defaultView?.frameElement;
        const frameRect = frame ? getTopLevelRect(frame) : { left: 0, top: 0 };
        this._pointer = { x: ev.clientX + frameRect.left, y: ev.clientY + frameRect.top };
        this.pointerInCard = Boolean(target.closest(HOVER_CARD_SELECTOR));
        if (this.pointerInCard) {
            // The pointer is on its way to the card, or in it. Keep the card.
            clearTimeout(this._timeout);
            return;
        }
        // Texts drawn on a canvas get no pointer events.
        // They may be below other elements, e.g. the overlay of spreadsheet grids.
        const hovered = canvasTextAt(ev.target, ev.clientX, ev.clientY) || ev.target;
        let hoveredTerms = this._finder.findShownTerms(hovered);
        if (hoveredTerms && hoveredTerms.el === this._dismissedEl) {
            hoveredTerms = null;
        } else {
            this._dismissedEl = null;
        }
        clearTimeout(this._timeout);
        const { hoverCard } = this.state;
        if (hoveredTerms?.el === hoverCard?.el && hoveredTerms?.idsKey === hoverCard?.idsKey) {
            this._target = hoveredTerms ? hovered : null;
            return;
        }
        const delay = hoverCard ? LEAVE_DELAY : SHOW_DELAY;
        this._timeout = setTimeout(() => this._show(hoveredTerms ? hovered : null), delay);
    }

    /**
     * Clicking a text hides its card until the pointer goes to another text.
     * For example, the card would cover the menu opened by a button.
     *
     * @param {PointerEvent} ev
     */
    pointerDown(ev) {
        if (ev.target?.closest?.(HOVER_CARD_SELECTOR)) {
            // A press in the card (e.g. dragging its scrollbar) is not a click outside of the
            // dropdown or popover holding the text. They would close, and the card with them.
            // This listener runs before theirs.
            ev.stopImmediatePropagation();
            return;
        }
        if (this.state.hoverCard) {
            this._dismissedEl = this.state.hoverCard.el;
        }
        this.hide();
    }

    hide() {
        this._show(null);
    }

    /**
     * Update the card for the page as it is now. Its texts and their position may have changed.
     *
     * @param {import("../../scan/scan").TermIndex} index the terms of the last scan
     */
    update(index) {
        if (index !== this._finder.index) {
            this._finder = new HoverFinder(index);
        }
        const target = this._target;
        const hoveredTerms = target?.isConnected && this._finder.findShownTerms(target);
        const card = hoveredTerms && getHoverCard(hoveredTerms, this._pointer);
        this.state.hoverCard = card
            ? { ...card, places: this._finder.getPlaces(hoveredTerms) }
            : null;
        if (!this.state.hoverCard) {
            this._target = null;
            this.pointerInCard = false;
        }
    }

    /**
     * @param {Element | null} target element under the pointer
     */
    _show(target) {
        clearTimeout(this._timeout);
        this._target = target;
        this.update(this._finder.index);
    }
}

/**
 * Finds the terms to show when hovering an element, with the terms of a scan.
 */
class HoverFinder {
    /**
     * @param {import("../../scan/scan").TermIndex} index
     */
    constructor(index) {
        this.index = index;
        /** @type {Map<Element, string[]>} element -> ids shown when hovering it */
        this.cache = new Map();
    }

    /**
     * Find the terms to show when hovering `target`.
     * These are the terms of the closest element showing terms,
     * and the texts shown for it by its ancestors.
     *
     * @param {Element} target
     * @returns {HoveredTerms | null}
     */
    findShownTerms(target) {
        if (target.closest(IGNORE_SELECTOR)) {
            return null;
        }
        const doc = target.ownerDocument;
        const isPageRoot = (el) => el === doc.documentElement || el === doc.body;
        const ids = new Set();
        let outlinedEl = null;
        const include = (el, elIds) => {
            elIds.forEach((id) => ids.add(id));
            if (!outlinedEl || containsElement(el, outlinedEl)) {
                outlinedEl = el;
            }
        };
        for (let node = target; node && !isPageRoot(node); node = node.parentElement) {
            const nodeIds = this._getShownIds(node);
            if (nodeIds.length) {
                include(node, nodeIds);
                break;
            }
        }
        for (const [selector, attributes] of ANCESTOR_TEXTS) {
            const holder = target.closest(selector);
            const holderIds =
                holder && !isPageRoot(holder)
                    ? this.index.getIdsInPlaces(holder, (place) => attributes.has(place))
                    : [];
            if (holderIds.length) {
                include(holder, holderIds);
            }
        }
        if (!outlinedEl) {
            return null;
        }
        const list = [...ids];
        return { el: outlinedEl, ids: list, idsKey: list.join() };
    }

    /**
     * @param {HoveredTerms} hoveredTerms
     * @returns {Record<string, string[]>} by term id, where the outlined
     *  element shows it (see TermOccurrence). That is in the element itself or
     *  in a descendant (e.g. the label of a button).
     */
    getPlaces({ el, ids }) {
        return Object.fromEntries(ids.map((id) => [id, this.index.getPlaces(id, el)]));
    }

    /**
     * @param {Element} el
     * @returns {string[]} the ids of the terms el shows or, for small
     *  interactive elements, that their descendants show
     */
    _getShownIds(el) {
        if (el.tagName === "SELECT" && !this.index.elementIds.has(el)) {
            // A customizable select shows the content of its selected option,
            // which changes without mutation. So it is never cached.
            return this._getShownIdsInside((termEl) =>
                [...el.selectedOptions].some((option) => containsElement(option, termEl))
            );
        }
        // Called for each ancestor on each pointer move, so cached until the next scan.
        if (!this.cache.has(el)) {
            const ids = this.index.getIdsInPlaces(el, isShownOnHover);
            this.cache.set(
                el,
                ids.length || !el.matches(HOVER_CONTAINER_SELECTOR)
                    ? ids
                    : this._getShownIdsInside((termEl) => containsElement(el, termEl))
            );
        }
        return this.cache.get(el);
    }

    /**
     * @param {(termEl: TermElement) => boolean} isInside
     * @returns {string[]} the ids of the terms shown by the elements inside
     */
    _getShownIdsInside(isInside) {
        const ids = new Set();
        for (const termEl of this.index.elementIds.keys()) {
            if (isInside(termEl)) {
                this.index.getIdsInPlaces(termEl, isShownOnHover).forEach((id) => ids.add(id));
            }
        }
        return [...ids];
    }
}

/**
 * Where to show the card of terms found by hovering.
 *
 * @param {HoveredTerms} hoveredTerms
 * @param {{ x: number, y: number } | null} pointer in the top-level viewport
 * @returns {object | null} the value of state.hoverCard (see HoverCards), or null when
 *  the element is not visible
 */
function getHoverCard(hoveredTerms, pointer) {
    if (!isElementVisible(hoveredTerms.el)) {
        return null;
    }
    const rect = getTopLevelRect(hoveredTerms.el);
    // No outline around elements covering most of the screen. It would make the whole page glow.
    // The card is then shown at the pointer instead.
    const outline = !isPageSized(rect);
    const { x, y } = pointer || { x: rect.left, y: rect.top };
    // Beside the dropdown, popover... holding the text, rather than over it.
    // For the toggle of an open dropdown (e.g. opened by hovering it,
    // as in the menu bar of the navbar), beside its dropdown.
    const openToggle = hoveredTerms.el.closest(OPEN_TOGGLE_SELECTOR);
    const floating =
        getFloatingContainer(hoveredTerms.el) || (openToggle && getOpenDropdown(openToggle));
    return {
        ...hoveredTerms,
        rect,
        outline,
        // Without outline, a box about one line high around the pointer.
        anchor: outline ? rect : { left: x, top: y - 8, width: 0, height: 24 },
        beside: floating ? getTopLevelRect(floating) : null,
    };
}

/**
 * The open dropdown of a toggle. It is the visible one closest to it.
 *
 * @param {Element} toggle
 * @returns {Element | null}
 */
function getOpenDropdown(toggle) {
    const toggleRect = toggle.getBoundingClientRect();
    let best = null;
    let bestDistance = Infinity;
    for (const menu of toggle.ownerDocument.querySelectorAll(OPEN_DROPDOWN_SELECTOR)) {
        if (!isElementVisible(menu)) {
            continue;
        }
        const rect = menu.getBoundingClientRect();
        const dx = Math.max(rect.left - toggleRect.right, toggleRect.left - rect.right, 0);
        const dy = Math.max(rect.top - toggleRect.bottom, toggleRect.top - rect.bottom, 0);
        const distance = Math.hypot(dx, dy);
        if (distance < bestDistance) {
            best = menu;
            bestDistance = distance;
        }
    }
    return best;
}
