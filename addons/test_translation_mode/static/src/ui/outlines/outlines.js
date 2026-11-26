/**
 * The outlines drawn around texts. They show the term selected in the panel (with a pulse) and,
 * with "Outline all", every text needing attention.
 *
 * They are drawn in the top layer of the browser (see top_layer.js),
 * above the dropdowns and popovers of the page.
 * Because of that, the parts of an outline covered by one of them are cut out,
 * so that they don't show through.
 */
import {
    FLOATING_SELECTOR,
    getFloatingContainer,
    getTopLevelRect,
    IGNORE_SELECTOR,
    isFloating,
    isPageSized,
    isElementVisible,
} from "../../core/page";
import { getMostUrgentState, getTermState } from "../display_text";

/** In ms, kept in sync with the pulse animation in the scss (4 x 700ms). */
const PULSE_DURATION = 2800;
/** The states outlined by "Outline all". These are the texts needing attention. */
const OUTLINE_ALL_STATES = new Set(["untranslated", "unknown"]);

/**
 * Draw the outlines in `container`, replacing those drawn before.
 *
 * @param {HTMLElement} container
 * @param {object} params
 * @param {import("../../scan/scan").TermIndex} params.index
 * @param {Record<string, { state: string }>} params.terms the resolved terms, by id
 * @param {boolean} params.outlineAll whether to outline every text needing attention
 * @param {string | null} params.selectedTermId the term selected in the panel
 * @param {number | null} params.pulseStart when it was selected
 */
export function drawOutlines(container, { index, terms, outlineAll, selectedTermId, pulseStart }) {
    container.replaceChildren();
    const getCovers = coveringRectsGetter();
    const addOutline = (el, className) => {
        const rect = getTopLevelRect(el);
        if (isPageSized(rect)) {
            return null;
        }
        const box = document.createElement("div");
        box.className = className;
        Object.assign(box.style, {
            left: `${rect.left}px`,
            top: `${rect.top}px`,
            width: `${rect.width}px`,
            height: `${rect.height}px`,
        });
        container.append(box);
        if (!clipCovered(box, getCovers(el))) {
            box.remove();
            return null;
        }
        return box;
    };
    if (outlineAll) {
        for (const [el, ids] of index.elementIds) {
            const state = getMostUrgentState(ids.map((id) => terms[id]?.state));
            if (OUTLINE_ALL_STATES.has(state) && isElementVisible(el)) {
                addOutline(
                    el,
                    `o_test_translation_mode_attention_outline o_test_translation_mode_${state}`
                );
            }
        }
    }
    const seen = new Set();
    const elapsed = pulseStart ? performance.now() - pulseStart : Infinity;
    const selectedState = getTermState(terms[selectedTermId]);
    for (const { element: el } of selectedTermId
        ? index.getVisibleOccurrences(selectedTermId)
        : []) {
        if (seen.has(el)) {
            continue;
        }
        seen.add(el);
        const box = addOutline(
            el,
            `o_test_translation_mode_selected_outline o_test_translation_mode_${selectedState}`
        );
        if (box && elapsed < PULSE_DURATION) {
            // The boxes are drawn again on scroll.
            // Continue the animation where it was rather than starting it over.
            box.classList.add("o_test_translation_mode_pulse");
            box.style.animationDelay = `-${elapsed}ms`;
        }
    }
}

/**
 * @returns {(el: Element) => import("../../core/page").Rect[]} the rectangles of the
 *  open floating containers covering an element, the containers of each
 *  document being looked up once
 */
function coveringRectsGetter() {
    const openByDoc = new Map();
    const getOpen = (doc) => {
        if (!openByDoc.has(doc)) {
            openByDoc.set(doc, getOpenFloatingContainers(doc));
        }
        return openByDoc.get(doc);
    };
    return (el) => getCoveringRects(el, getOpen);
}

/**
 * The open floating containers (dropdowns, popovers...) of a document.
 *
 * @param {Document} doc
 * @returns {{ container: Element, rect: import("../../core/page").Rect }[]} with their
 *  rectangles in the top-level viewport
 */
function getOpenFloatingContainers(doc) {
    return [...doc.querySelectorAll(FLOATING_SELECTOR)]
        .filter(
            (container) =>
                !container.closest(IGNORE_SELECTOR) &&
                isFloating(container) &&
                isElementVisible(container)
        )
        .map((container) => ({ container, rect: getTopLevelRect(container) }));
}

/**
 * The open floating containers drawn over an element.
 * For an element inside a floating container, these are only those opened after its own
 * (e.g. a submenu).
 *
 * @param {Element} el
 * @param {(doc: Document) => ReturnType<typeof getOpenFloatingContainers>} getOpen
 * @returns {import("../../core/page").Rect[]}
 */
function getCoveringRects(el, getOpen) {
    const own = getFloatingContainer(el);
    const rects = [];
    for (const doc of new Set([el.ownerDocument, document])) {
        for (const { container, rect } of getOpen(doc)) {
            if (container.contains(el)) {
                continue;
            }
            if (
                own &&
                (container.contains(own) ||
                    own.compareDocumentPosition(container) & Node.DOCUMENT_POSITION_PRECEDING)
            ) {
                // Below the container of el.
                continue;
            }
            rects.push(rect);
        }
    }
    return rects;
}

/**
 * Cut the rectangles covering an outline out of it.
 *
 * @param {HTMLElement} box the outline, in the page
 * @param {import("../../core/page").Rect[]} covers
 * @returns {boolean} whether something of the outline is left
 */
function clipCovered(box, covers) {
    // The box is larger than the text, by its padding and border (see the scss),
    // so it is measured once in the page.
    const outlineRect = box.getBoundingClientRect();
    const overlapping = covers.filter(
        (cover) =>
            cover.left < outlineRect.right &&
            cover.left + cover.width > outlineRect.left &&
            cover.top < outlineRect.bottom &&
            cover.top + cover.height > outlineRect.top
    );
    if (!overlapping.length) {
        return true;
    }
    if (
        overlapping.some(
            (cover) =>
                cover.left <= outlineRect.left &&
                cover.top <= outlineRect.top &&
                cover.left + cover.width >= outlineRect.right &&
                cover.top + cover.height >= outlineRect.bottom
        )
    ) {
        return false;
    }
    const rect = (x, y, w, h) => `M${x} ${y}h${w}v${h}h${-w}Z`;
    const holes = overlapping.map((cover) =>
        rect(cover.left - outlineRect.left, cover.top - outlineRect.top, cover.width, cover.height)
    );
    box.style.clipPath = `path(evenodd, "${rect(
        0,
        0,
        outlineRect.width,
        outlineRect.height
    )} ${holes.join(" ")}")`;
    return true;
}
