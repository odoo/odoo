/**
 * Where things are on the page. This file handles rectangles in the top-level viewport
 * (the occurrences may be in iframes), visibility, dialogs and floating containers (dropdowns,
 * popovers...), and scrolling to a text.
 */

/** Elements (and their subtree) of translate mode itself. They are never scanned or hovered. */
export const IGNORE_SELECTOR = "[data-translate-mode-ignore]";

/**
 * Floating containers of the page (dropdowns, popovers, autocompletes).
 * The card of a text inside them is shown beside them.
 * The outlines of the texts below them are cut where they cover them.
 */
export const FLOATING_SELECTOR = [
    ".dropdown-menu",
    ".o-dropdown--menu",
    ".o_popover",
    ".popover",
    ".o-autocomplete--dropdown-menu",
    "[role=menu]",
    "[role=listbox]",
].join(", ");

/**
 * The dialogs in front: the active Odoo dialogs (the others are behind them),
 * and the Bootstrap modals shown.
 */
const ACTIVE_DIALOG_SELECTOR = ".o_dialog:not(.o_inactive_modal) > .modal, .modal.show";
/** What is shown in front of the dialogs. */
const IN_FRONT_OF_DIALOG_SELECTOR = ".o_notification_manager";
/** The space kept between a text scrolled to and the edges of the screen, in px. */
const SCROLL_MARGIN = 96;

/**
 * @typedef {{ left: number, top: number, width: number, height: number }} Rect
 */

/**
 * The bounding rectangle of an element in the top-level viewport,
 * including the offsets of the iframes containing it.
 *
 * @param {Element | import("../scan/canvas_texts").CanvasText} el
 * @returns {Rect}
 */
export function getTopLevelRect(el) {
    const rect = el.getBoundingClientRect();
    let { left, top } = rect;
    let frame = el.ownerDocument.defaultView?.frameElement;
    while (frame) {
        const frameRect = frame.getBoundingClientRect();
        left += frameRect.left + frame.clientLeft;
        top += frameRect.top + frame.clientTop;
        frame = frame.ownerDocument.defaultView?.frameElement;
    }
    return { left, top, width: rect.width, height: rect.height };
}

/**
 * Whether a text can be seen and used. It must be shown, not empty,
 * and not behind the dialog in front.
 *
 * @param {Element | import("../scan/canvas_texts").CanvasText} el
 */
export function isElementVisible(el) {
    if (
        !el.isConnected ||
        (el.checkVisibility && !el.checkVisibility({ visibilityProperty: true }))
    ) {
        return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0 && !isBehindDialog(el);
}

/**
 * @param {Element | import("../scan/canvas_texts").CanvasText} el
 * @returns {boolean} whether el is behind the dialog in front, so not usable
 */
function isBehindDialog(el) {
    // In an iframe, the iframe itself may be behind a dialog of its page.
    // A text drawn on a canvas is where its canvas is.
    for (let node = el.canvas || el; node; node = node.ownerDocument.defaultView?.frameElement) {
        const dialogs = node.ownerDocument.querySelectorAll(ACTIVE_DIALOG_SELECTOR);
        const dialog = dialogs[dialogs.length - 1];
        if (
            dialog &&
            !dialog.contains(node) &&
            !node.closest(IN_FRONT_OF_DIALOG_SELECTOR) &&
            !getFloatingContainer(node) // E.g. a dropdown opened in the dialog.
        ) {
            return true;
        }
    }
    return false;
}

/**
 * Whether a rectangle covers most of the screen. Outlining it would make the whole page glow.
 *
 * @param {{ width: number, height: number }} rect
 */
export function isPageSized({ width, height }) {
    return width * height >= 0.5 * window.innerWidth * window.innerHeight;
}

/**
 * Scroll to a text, unless it is already well in view.
 * It is then centered on the screen, rather than stuck to one of its edges.
 *
 * @param {Element | import("../scan/canvas_texts").CanvasText} el
 */
export function scrollToElement(el) {
    const { top, height } = getTopLevelRect(el);
    const margin = Math.min(SCROLL_MARGIN, window.innerHeight / 4);
    if (top >= margin && top + height <= window.innerHeight - margin) {
        return;
    }
    // Texts taller than the screen: show their beginning.
    const block = height > window.innerHeight - 2 * margin ? "start" : "center";
    el.scrollIntoView({ block, inline: "nearest" });
}

/**
 * The floating container (open dropdown, popover...) holding an element, if any.
 * Containers with the same roles that are part of the layout (e.g. the menu bar of the navbar,
 * role=menu) don't float over the page. They are not taken into account.
 *
 * @param {Element | import("../scan/canvas_texts").CanvasText} el
 */
export function getFloatingContainer(el) {
    for (
        let container = el.closest(FLOATING_SELECTOR);
        container;
        container = container.parentElement?.closest(FLOATING_SELECTOR)
    ) {
        if (container !== el && isFloating(container)) {
            return container;
        }
    }
    return null;
}

/**
 * @param {Element} container matching FLOATING_SELECTOR
 */
export function isFloating(container) {
    const { position } = container.ownerDocument.defaultView.getComputedStyle(container);
    return (
        position === "absolute" ||
        position === "fixed" ||
        Boolean(container.closest(".o-overlay-container"))
    );
}

/**
 * The iframes of a document and of its iframes, at any depth.
 *
 * @param {Document} doc
 * @returns {{ iframe: HTMLIFrameElement, doc: Document | null }[]} with their
 *  documents, null for those of other origins
 */
export function getFrames(doc) {
    return [...doc.querySelectorAll("iframe")].flatMap((iframe) => {
        const frameDoc = iframe.contentDocument;
        return [{ iframe, doc: frameDoc }, ...(frameDoc ? getFrames(frameDoc) : [])];
    });
}
