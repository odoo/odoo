import { extractTermIds, MARKER_START, stripMarkers } from "../core/markers";

/**
 * Texts drawn on canvases (spreadsheets, charts...) are not in the DOM,
 * so the scan can't find them. In translate mode, the text drawing methods of the canvases are
 * wrapped to record where marked texts are drawn, and to draw them without their markers.
 *
 * A canvas is assumed to be redrawn entirely within a single task
 * (as o-spreadsheet and Chart.js do). The texts drawn during a task replace the previous ones.
 * They are committed in a microtask (see commitDrawnTexts).
 */

/** @type {Map<HTMLCanvasElement, CanvasText[]>} texts currently drawn, by canvas */
export const canvasTexts = new Map();
/** @type {Set<() => void>} called when the texts drawn on a canvas change */
export const canvasTextListeners = new Set();

/**
 * The texts drawn during the current task, by canvas.
 *
 * @type {Map<HTMLCanvasElement, { ids: string[], box: Box }[]>}
 */
const pending = new Map();

/** @typedef {{ x: number, y: number, width: number, height: number }} Box in canvas pixels */

/**
 * A text drawn on a canvas, standing for the element of an occurrence.
 * It has the subset of the Element API used by translate mode.
 */
export class CanvasText {
    /** False once the canvas was redrawn without this text. */
    drawn = true;

    /**
     * @param {HTMLCanvasElement} canvas
     * @param {string[]} ids
     * @param {Box} box
     */
    constructor(canvas, ids, box) {
        this.canvas = canvas;
        this.ids = ids;
        this.box = box;
    }

    get ownerDocument() {
        return this.canvas.ownerDocument;
    }

    get parentElement() {
        return this.canvas;
    }

    get isConnected() {
        return this.drawn && this.canvas.isConnected;
    }

    getBoundingClientRect() {
        const rect = this.canvas.getBoundingClientRect();
        const scaleX = rect.width / (this.canvas.width || 1);
        const scaleY = rect.height / (this.canvas.height || 1);
        return new DOMRect(
            rect.left + this.box.x * scaleX,
            rect.top + this.box.y * scaleY,
            this.box.width * scaleX,
            this.box.height * scaleY
        );
    }

    /**
     * @param {CheckVisibilityOptions} [options]
     */
    checkVisibility(options) {
        if (this.canvas.checkVisibility && !this.canvas.checkVisibility(options)) {
            return false;
        }
        // The text may be scrolled out of the canvas.
        const { x, y, width, height } = this.box;
        return x + width > 0 && y + height > 0 && x < this.canvas.width && y < this.canvas.height;
    }

    /**
     * @param {string} selector
     */
    closest(selector) {
        return this.canvas.closest(selector);
    }

    matches() {
        return false;
    }

    /**
     * @param {unknown} other
     */
    contains(other) {
        return other === this;
    }

    /**
     * @param {ScrollIntoViewOptions} [options]
     */
    scrollIntoView(options) {
        this.canvas.scrollIntoView(options);
    }
}

/**
 * Element.contains, also accepting texts drawn on canvases.
 *
 * @param {Element | CanvasText} container
 * @param {Element | CanvasText} el
 */
export function containsElement(container, el) {
    if (container instanceof CanvasText || !(el instanceof CanvasText)) {
        return container.contains(el);
    }
    return container.contains(el.canvas);
}

/**
 * @param {Element} target element under the pointer
 * @param {number} clientX in the viewport of the document of target
 * @param {number} clientY
 * @returns {CanvasText | null} the smallest marked text drawn at that point
 */
export function canvasTextAt(target, clientX, clientY) {
    let best = null;
    for (const [canvas, texts] of canvasTexts) {
        // The pointer is on the canvas or on an element drawn over it by the same component
        // (e.g. the overlay of spreadsheet grids), not on a dialog or a dropdown covering it.
        if (!canvas.isConnected || !(target === canvas || canvas.parentElement?.contains(target))) {
            continue;
        }
        const rect = canvas.getBoundingClientRect();
        if (
            clientX < rect.left ||
            clientX > rect.right ||
            clientY < rect.top ||
            clientY > rect.bottom
        ) {
            continue;
        }
        const x = ((clientX - rect.left) * canvas.width) / rect.width;
        const y = ((clientY - rect.top) * canvas.height) / rect.height;
        for (const text of texts) {
            const { box } = text;
            const inside =
                x >= box.x && x <= box.x + box.width && y >= box.y && y <= box.y + box.height;
            if (inside && (!best || box.width * box.height < best.box.width * best.box.height)) {
                best = text;
            }
        }
    }
    return best;
}

/**
 * @param {CanvasRenderingContext2D} ctx
 * @param {string} text without markers
 * @param {number} x
 * @param {number} y
 * @param {number} [maxWidth]
 * @returns {Box} the box of the text in canvas pixels
 */
function getTextBox(ctx, text, x, y, maxWidth) {
    const metrics = measureText.call(ctx, text);
    let left = x - metrics.actualBoundingBoxLeft;
    let right = x + metrics.actualBoundingBoxRight;
    if (maxWidth !== undefined && right - left > maxWidth) {
        right = left + maxWidth;
    }
    const ascent = metrics.fontBoundingBoxAscent ?? metrics.actualBoundingBoxAscent;
    const descent = metrics.fontBoundingBoxDescent ?? metrics.actualBoundingBoxDescent;
    const transform = ctx.getTransform();
    const corners = [
        [left, y - ascent],
        [right, y - ascent],
        [left, y + descent],
        [right, y + descent],
    ].map(([px, py]) => transform.transformPoint(new DOMPoint(px, py)));
    const xs = corners.map((point) => point.x);
    const ys = corners.map((point) => point.y);
    left = Math.min(...xs);
    const top = Math.min(...ys);
    return { x: left, y: top, width: Math.max(...xs) - left, height: Math.max(...ys) - top };
}

/**
 * The texts drawn on the canvas during the current task.
 * Once the task ends, they replace the texts of the canvas (see commitDrawnTexts).
 *
 * @param {HTMLCanvasElement} canvas
 * @returns {{ ids: string[], box: Box }[]}
 */
function getDrawnTexts(canvas) {
    if (!pending.has(canvas)) {
        pending.set(canvas, []);
        queueMicrotask(() => commitDrawnTexts(canvas));
    }
    return pending.get(canvas);
}

/**
 * Replace the texts of the canvas by those drawn during the task.
 *
 * @param {HTMLCanvasElement} canvas
 */
function commitDrawnTexts(canvas) {
    const drawn = pending.get(canvas);
    pending.delete(canvas);
    // A text drawn again at the same place, with the same width, is the same text.
    const keyOf = ({ ids, box }) =>
        `${ids.join()}|${Math.round(box.x)}|${Math.round(box.y)}|${Math.round(box.width)}`;
    const previous = new Map((canvasTexts.get(canvas) || []).map((text) => [keyOf(text), text]));
    // Keep the same objects for the texts drawn at the same place,
    // so that the hover card of a text survives the redraws of its canvas.
    const texts = drawn.map(
        (entry) => previous.get(keyOf(entry)) || new CanvasText(canvas, entry.ids, entry.box)
    );
    const changed =
        texts.length !== previous.size || texts.some((text) => !previous.has(keyOf(text)));
    const kept = new Set(texts);
    for (const text of canvasTexts.get(canvas) || []) {
        text.drawn = kept.has(text);
    }
    if (texts.length) {
        canvasTexts.set(canvas, texts);
    } else {
        canvasTexts.delete(canvas);
    }
    for (const [other] of canvasTexts) {
        if (!other.isConnected) {
            canvasTexts.delete(other);
        }
    }
    if (changed) {
        canvasTextListeners.forEach((listener) => listener());
    }
}

const { fillText, strokeText, measureText, clearRect } = CanvasRenderingContext2D.prototype;

/**
 * @param {typeof fillText} draw
 */
function wrapDraw(draw) {
    return function (text, x, y, maxWidth) {
        const canvas = this.canvas;
        if (
            typeof text !== "string" ||
            !text.includes(MARKER_START) ||
            !(canvas instanceof HTMLCanvasElement)
        ) {
            return draw.apply(this, arguments);
        }
        const stripped = stripMarkers(text);
        getDrawnTexts(canvas).push({
            ids: extractTermIds(text),
            box: getTextBox(this, stripped, x, y, maxWidth),
        });
        // A maxWidth passed as undefined would draw nothing (it becomes NaN).
        return maxWidth === undefined
            ? draw.call(this, stripped, x, y)
            : draw.call(this, stripped, x, y, maxWidth);
    };
}

/**
 * Start recording the marked texts drawn on canvases. This is only called in translate mode.
 * Otherwise, canvases are left untouched.
 */
export function installCanvasCapture() {
    const proto = CanvasRenderingContext2D.prototype;
    proto.fillText = wrapDraw(fillText);
    proto.strokeText = wrapDraw(strokeText);
    proto.measureText = function (text) {
        // Layouts (ellipsis, alignment...) are computed without the markers.
        return measureText.call(this, typeof text === "string" ? stripMarkers(text) : text);
    };
    proto.clearRect = function (x, y, width, height) {
        // A canvas cleared entirely may be redrawn without any marked text.
        const canvas = this.canvas;
        if (canvas instanceof HTMLCanvasElement) {
            const transform = this.getTransform();
            const start = transform.transformPoint(new DOMPoint(x, y));
            const end = transform.transformPoint(new DOMPoint(x + width, y + height));
            if (start.x <= 0 && start.y <= 0 && end.x >= canvas.width && end.y >= canvas.height) {
                getDrawnTexts(canvas);
            }
        }
        return clearRect.call(this, x, y, width, height);
    };
}

/**
 * Put back the drawing methods of the canvases, and forget the texts drawn. Used by the tests.
 */
export function uninstallCanvasCapture() {
    Object.assign(CanvasRenderingContext2D.prototype, {
        fillText,
        strokeText,
        measureText,
        clearRect,
    });
    canvasTexts.clear();
    pending.clear();
}
