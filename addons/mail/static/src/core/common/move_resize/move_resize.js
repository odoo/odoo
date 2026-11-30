import { onWillUnmount } from "@odoo/owl";

/**
 * @typedef {Object} Size
 * @property {number} width
 * @property {number} height
 */

/**
 * Position and size of a box in the viewport, in pixels.
 *
 * @typedef {Object} Rect
 * @property {number} left
 * @property {number} top
 * @property {number} width
 * @property {number} height
 */

/**
 * Position of a box by its distances to the closest edges of the viewport: one of `left` and
 * `right`, one of `top` and `bottom`. A box parked in a corner stays in that corner when the
 * viewport is resized.
 *
 * @typedef {Object} AnchoredPosition
 * @property {number} [left]
 * @property {number} [right]
 * @property {number} [top]
 * @property {number} [bottom]
 */

/**
 * Edges a resize moves, by compass direction: one edge, or the two edges of a corner.
 *
 * @typedef {"n"|"e"|"s"|"w"|"ne"|"nw"|"se"|"sw"} ResizeEdges
 */

/**
 * @typedef {Object} BoxLimits
 * @property {number} minWidth
 * @property {number} maxWidth
 * @property {number} minHeight
 * @property {number} margin distance kept between the box and the edges of the viewport
 */

/**
 * @typedef {Object} MoveResizeGesture
 * @property {ResizeEdges|null} edges edges moved by a resize, `null` for a move
 */

/** @type {Record<ResizeEdges, string>} */
export const RESIZE_CURSORS = {
    n: "ns-resize",
    s: "ns-resize",
    e: "ew-resize",
    w: "ew-resize",
    ne: "nesw-resize",
    sw: "nesw-resize",
    nw: "nwse-resize",
    se: "nwse-resize",
};

function clamp(value, min, max) {
    return Math.min(Math.max(value, min), Math.max(min, max));
}

/** @returns {Size} */
export function getViewportSize() {
    return { width: window.innerWidth, height: window.innerHeight };
}

/**
 * @param {Size} size
 * @param {Size} viewport
 * @param {BoxLimits} limits
 * @returns {Size} the size within the limits, fitting in the viewport
 */
export function clampSize({ width, height }, viewport, limits) {
    const maxWidth = Math.min(limits.maxWidth, viewport.width - 2 * limits.margin);
    return {
        width: Math.round(clamp(width, limits.minWidth, maxWidth)),
        height: Math.round(clamp(height, limits.minHeight, viewport.height - 2 * limits.margin)),
    };
}

/**
 * @param {Rect} rect
 * @param {Size} viewport
 * @param {BoxLimits} limits
 * @returns {Rect} the rect with its size within the limits, entirely in the viewport
 */
export function clampRect(rect, viewport, limits) {
    const { width, height } = clampSize(rect, viewport, limits);
    const { margin } = limits;
    return {
        left: Math.round(clamp(rect.left, margin, viewport.width - width - margin)),
        top: Math.round(clamp(rect.top, margin, viewport.height - height - margin)),
        width,
        height,
    };
}

/**
 * @param {Rect} start
 * @param {ResizeEdges} edges
 * @param {number} dx
 * @param {number} dy
 * @param {Size} viewport
 * @param {BoxLimits} limits
 * @returns {Rect} the start rect with the given edges moved, the opposite edges in place
 */
export function resizeRect(start, edges, dx, dy, viewport, limits) {
    const { margin } = limits;
    let left = start.left;
    let top = start.top;
    let right = start.left + start.width;
    let bottom = start.top + start.height;
    if (edges.includes("w")) {
        left = Math.max(margin, left + dx);
    }
    if (edges.includes("e")) {
        right = Math.min(viewport.width - margin, right + dx);
    }
    if (edges.includes("n")) {
        top = Math.max(margin, top + dy);
    }
    if (edges.includes("s")) {
        bottom = Math.min(viewport.height - margin, bottom + dy);
    }
    const { width, height } = clampSize(
        { width: right - left, height: bottom - top },
        viewport,
        limits
    );
    return clampRect(
        {
            left: edges.includes("w") ? right - width : left,
            top: edges.includes("n") ? bottom - height : top,
            width,
            height,
        },
        viewport,
        limits
    );
}

/**
 * @param {Rect} rect
 * @param {Size} viewport
 * @returns {AnchoredPosition} the position of the rect from the viewport edges closest to it
 */
export function anchorRect({ left, top, width, height }, viewport) {
    /** @type {AnchoredPosition} */
    const position = {};
    if (left + width / 2 > viewport.width / 2) {
        position.right = viewport.width - left - width;
    } else {
        position.left = left;
    }
    if (top + height / 2 > viewport.height / 2) {
        position.bottom = viewport.height - top - height;
    } else {
        position.top = top;
    }
    return position;
}

/**
 * @param {AnchoredPosition} position
 * @param {Size} size
 * @param {Size} viewport
 * @param {BoxLimits} limits
 * @returns {Rect} where a box of that size and position is, entirely in the viewport
 */
export function placeAnchoredBox(position, size, viewport, limits) {
    const { width, height } = clampSize(size, viewport, limits);
    const left = "right" in position ? viewport.width - position.right - width : position.left;
    const top = "bottom" in position ? viewport.height - position.bottom - height : position.top;
    return clampRect({ left, top, width, height }, viewport, limits);
}

/**
 * @param {Rect} a
 * @param {Rect} b
 * @param {number} distance
 * @returns {boolean} whether both rects start within the given distance, on each axis
 */
export function isCloseTo(a, b, distance) {
    return Math.abs(a.left - b.left) <= distance && Math.abs(a.top - b.top) <= distance;
}

function suppressNextClick() {
    const stop = (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
    };
    window.addEventListener("click", stop, { capture: true, once: true });
    setTimeout(() => window.removeEventListener("click", stop, { capture: true }));
}

/**
 * Moves and resizes a box with the pointer, within the limits and the viewport. The box itself
 * is left untouched: `onChange` and `onEnd` apply the rect they receive.
 *
 * @param {Object} params
 * @param {import("@odoo/owl").Signal<HTMLElement|null>} params.ref the box
 * @param {() => BoxLimits} params.getLimits read when a move or a resize starts
 * @param {(rect: Rect, gesture: MoveResizeGesture) => void} params.onChange called as the
 *  pointer moves
 * @param {(rect: Rect, gesture: MoveResizeGesture) => void} params.onEnd called when the
 *  pointer is released
 * @param {number} [params.moveThreshold=4] distance the pointer travels before a move starts,
 *  so that a click on the box stays a click
 */
export function useMoveResize({ ref, getLimits, onChange, onEnd, moveThreshold = 4 }) {
    /** @type {(() => void)|undefined} */
    let stopTracking;
    onWillUnmount(() => stopTracking?.());

    /**
     * @param {PointerEvent} ev
     * @param {Object} params
     * @param {ResizeEdges|null} params.edges
     * @param {number} params.threshold
     * @param {string} params.cursor
     */
    function track(ev, { edges, threshold, cursor }) {
        const box = ref();
        const clientRect = box.getBoundingClientRect();
        const style = getComputedStyle(box);
        // A transformed ancestor places a fixed box in its own box rather than in the viewport.
        /** @type {Rect} */
        const start = {
            left: parseFloat(style.left) + parseFloat(style.marginLeft),
            top: parseFloat(style.top) + parseFloat(style.marginTop),
            width: clientRect.width,
            height: clientRect.height,
        };
        const viewport = getViewportSize();
        const limits = getLimits();
        const root = box.getRootNode();
        /** @type {HTMLElement|undefined} */
        let overlay;
        /** @type {Rect} */
        let rect;
        const onPointermove = (moveEv) => {
            const dx = moveEv.clientX - ev.clientX;
            const dy = moveEv.clientY - ev.clientY;
            if (!overlay) {
                if (Math.hypot(dx, dy) < threshold) {
                    return;
                }
                // Iframes and elements under the pointer would take its events and set
                // their own cursor.
                overlay = document.createElement("div");
                Object.assign(overlay.style, {
                    position: "fixed",
                    inset: "0",
                    zIndex: "2147483647",
                    cursor,
                    userSelect: "none",
                });
                (root.body ?? root).append(overlay);
                window.getSelection()?.removeAllRanges();
            }
            moveEv.preventDefault();
            rect = edges
                ? resizeRect(start, edges, dx, dy, viewport, limits)
                : clampRect(
                      {
                          left: start.left + dx,
                          top: start.top + dy,
                          width: start.width,
                          height: start.height,
                      },
                      viewport,
                      limits
                  );
            onChange(rect, { edges });
        };
        const onPointerup = () => {
            const started = Boolean(overlay);
            stopTracking();
            if (started) {
                // The click that follows would act on the element under the pointer.
                suppressNextClick();
                onEnd(rect, { edges });
            }
        };
        stopTracking = () => {
            window.removeEventListener("pointermove", onPointermove);
            window.removeEventListener("pointerup", onPointerup);
            window.removeEventListener("pointercancel", onPointerup);
            overlay?.remove();
            stopTracking = undefined;
        };
        window.addEventListener("pointermove", onPointermove);
        window.addEventListener("pointerup", onPointerup);
        window.addEventListener("pointercancel", onPointerup);
    }

    return {
        /** @param {PointerEvent} ev */
        move(ev) {
            if (ev.button === 0) {
                track(ev, { edges: null, threshold: moveThreshold, cursor: "grabbing" });
            }
        },
        /**
         * @param {PointerEvent} ev
         * @param {ResizeEdges} edges
         */
        resize(ev, edges) {
            if (ev.button !== 0) {
                return;
            }
            ev.preventDefault();
            track(ev, { edges, threshold: 0, cursor: RESIZE_CURSORS[edges] });
        },
    };
}
