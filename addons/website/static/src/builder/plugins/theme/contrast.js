import {
    convertCSSColorToRgba,
    convertHslToRgb,
    convertRgbToHsl,
    getContrastRatio,
} from "@web/core/utils/colors";

const WHITE = [255, 255, 255];

// Parallax images, background videos and filters shouldn't be taken into account.
const BACKGROUND_LAYER_SELECTOR =
    ":scope > .s_parallax_bg_wrap, :scope > .o_bg_video_container, :scope > .o_we_bg_filter";

function parseColor(value) {
    const rgba = convertCSSColorToRgba(value);
    return rgba && [rgba.red, rgba.green, rgba.blue, rgba.opacity / 100];
}

function composite([r, g, b, a], bottom) {
    return [r, g, b].map((channel, i) => channel * a + bottom[i] * (1 - a));
}

/**
 * Resolve the opaque color painted behind `el`, or null when an image or a
 * gradient (or an unparsable color) lies in between and makes it unknowable.
 *
 * @param {HTMLElement} el
 * @returns {number[] | null} [r, g, b]
 */
function getEffectiveBackground(el) {
    if (!el) {
        return WHITE;
    }
    const style = el.ownerDocument.defaultView.getComputedStyle(el);
    const color = parseColor(style.backgroundColor);
    if (!color || style.backgroundImage !== "none" || el.querySelector(BACKGROUND_LAYER_SELECTOR)) {
        return null;
    }
    if (color[3] >= 1) {
        return color.slice(0, 3);
    }
    const below = getEffectiveBackground(el.parentElement);
    return below && composite(color, below);
}

function hasOwnText(el) {
    return [...el.childNodes].some(
        (node) => node.nodeType === Node.TEXT_NODE && node.textContent.trim()
    );
}

/**
 * @param {{ fontSize: string, fontWeight: string }} style
 * @returns {boolean} whether the text is large (WCAG), which needs less
 *   contrast
 */
export function isLargeText(style) {
    const size = parseFloat(style.fontSize);
    return size >= 24 || (size >= 18.66 && parseInt(style.fontWeight) >= 700);
}

/**
 * Measure the contrast of the own text of the visible elements of `rootEl`
 * against its background, with the WCAG 2.x AA minimum it has to reach. Text
 * over background images or gradients is skipped, as its contrast cannot be
 * computed.
 *
 * @param {HTMLElement} rootEl
 * @returns {{
 *   el: HTMLElement,
 *   ratio: number,
 *   threshold: number,
 *   background: number[],
 * }[]} in document order, with the opaque [r, g, b] color of the background
 */
export function measureTextContrasts(rootEl) {
    const doc = rootEl.ownerDocument;
    const view = doc.defaultView;
    // Read the final colors, not those of running transitions (e.g. right
    // after a theme change reloaded the stylesheets).
    const noTransitionEl = doc.createElement("style");
    noTransitionEl.textContent = "* { transition: none !important; }";
    doc.head.append(noTransitionEl);
    const results = [];
    try {
        for (const el of rootEl.querySelectorAll("*")) {
            if (!hasOwnText(el) || !el.getClientRects().length) {
                continue;
            }
            const style = view.getComputedStyle(el);
            const color = parseColor(style.color);
            const background = getEffectiveBackground(el);
            if (!color || !background) {
                continue;
            }
            results.push({
                el,
                ratio: getContrastRatio(composite(color, background), background),
                threshold: isLargeText(style) ? 3 : 4.5,
                background,
            });
        }
    } finally {
        noTransitionEl.remove();
    }
    return results;
}

/**
 * Find the color closest to `color` that `isReadable` accepts. Only the
 * lightness changes, so that the color keeps the hue and the saturation
 * chosen by the user.
 *
 * @param {number[]} color [r, g, b]
 * @param {(color: number[]) => boolean} isReadable
 * @returns {number[] | null} [r, g, b], or null when no lightness is accepted
 */
export function findReadableColor(color, isReadable) {
    const { hue, saturation, lightness } = convertRgbToHsl(...color);
    for (let shift = 0; shift <= 100; shift += 0.5) {
        for (const candidateLightness of [lightness - shift, lightness + shift]) {
            if (candidateLightness < 0 || candidateLightness > 100) {
                continue;
            }
            const { red, green, blue } = convertHslToRgb(hue, saturation, candidateLightness);
            if (isReadable([red, green, blue])) {
                return [red, green, blue];
            }
        }
    }
    return null;
}

/**
 * Resolve the CSS color `value` through the browser, as it can be a color
 * keyword (e.g. "black") or a CSS variable of `doc`.
 *
 * @param {Document} doc
 * @param {string} value
 * @returns {number[] | null} [r, g, b], or null if `value` is not a color
 */
export function getCSSColor(doc, value) {
    const probeEl = doc.createElement("span");
    probeEl.style.color = value;
    if (!probeEl.style.color) {
        return null;
    }
    doc.body.append(probeEl);
    const color = parseColor(doc.defaultView.getComputedStyle(probeEl).color);
    probeEl.remove();
    return color && color.slice(0, 3);
}

/**
 * @param {number} ratio
 * @param {number} threshold
 * @returns {{ actualRatio: string, thresholdRatio: string }} to display
 */
export function formatRatios(ratio, threshold) {
    return {
        // Rounding up could display a failing ratio as the minimum.
        actualRatio: `${Math.floor(ratio * 100) / 100}:1`,
        thresholdRatio: `${threshold}:1`,
    };
}
