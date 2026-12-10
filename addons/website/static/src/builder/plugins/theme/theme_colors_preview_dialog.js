import { getCSSVariableValue } from "@html_editor/utils/formatting";
import { Component, signal, t, usePlugin, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { HotkeyPlugin } from "@web/core/hotkeys/hotkey_plugin";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import {
    convertCSSColorToRgba,
    convertHslToRgb,
    convertRgbaToCSSColor,
    convertRgbToHsl,
    getContrastRatio,
} from "@web/core/utils/colors";
import { findReadableColor, measureTextContrasts } from "./contrast";
import { ContrastFixPopover } from "./contrast_fix_popover";

const WARNING_CLASS = "o_website_theme_colors_preview_contrast_warning";
const LOW_CONTRAST_CLASS = "o_website_theme_colors_preview_low_contrast";
const SHARED_COLOR_CLASS = "o_website_theme_colors_preview_shared_color";
const LABEL_CLASS = "o_website_theme_colors_preview_label";

// $o-frontend-min-contrast-ratio, used by the color-contrast() SCSS function.
const AUTO_TEXT_MIN_CONTRAST = 4.5;

/**
 * Resolve the theme color `name` of `doc` through the browser, as its value
 * can be a color keyword (e.g. "black").
 *
 * @param {Document} doc
 * @param {string} name
 * @returns {number[] | null} [r, g, b], or null if the color is not defined
 */
function getThemeColor(doc, name) {
    const style = doc.defaultView.getComputedStyle(doc.documentElement);
    if (!getCSSVariableValue(name, style)) {
        return null;
    }
    const probeEl = doc.createElement("span");
    probeEl.style.color = `var(--${name})`;
    doc.body.append(probeEl);
    const rgba = convertCSSColorToRgba(doc.defaultView.getComputedStyle(probeEl).color);
    probeEl.remove();
    return rgba && [rgba.red, rgba.green, rgba.blue];
}

/**
 * Mimic the color-contrast() SCSS function, which computes the text color of
 * buttons from their background color: the first color with enough contrast,
 * or the most contrasted one.
 *
 * @param {number[]} background [r, g, b]
 * @param {number[][]} foregrounds [r, g, b] colors, by order of preference
 * @returns {number[]} [r, g, b]
 */
function getAutoTextColor(background, foregrounds) {
    const ratios = foregrounds.map((color) => getContrastRatio(color, background));
    const index = ratios.findIndex((ratio) => ratio > AUTO_TEXT_MIN_CONTRAST);
    return foregrounds[index >= 0 ? index : ratios.indexOf(Math.max(...ratios))];
}

function formatRatios(ratio, threshold) {
    return {
        // Rounding up could display a failing ratio as the minimum.
        actualRatio: `${Math.floor(ratio * 100) / 100}:1`,
        thresholdRatio: `${threshold}:1`,
    };
}

/**
 * @typedef {Object} ContrastCheck
 * @property {HTMLElement} el
 * @property {number} ratio the current contrast ratio, Infinity for the
 *   constraints that are not displayed, hence not measured
 * @property {number} threshold the minimum contrast ratio
 * @property {string[]} variables the theme colors the contrast depends on
 * @property {(colorOf: (variable: string) => number[]) => number} getRatio
 *   the contrast ratio the element would have with the given theme colors
 * @property {(ratio: number) => string} [describe] for the checks that can
 *   fail with the current colors
 * @property {string} [unmetHint] what to do when no color passes this check
 */

export class ThemeColorsPreviewDialog extends Component {
    static template = "website.ThemeColorsPreviewDialog";
    static components = { Dialog };
    props = useProps({
        applyColor: t.function(),
        close: t.function(),
        onIframeLoad: t.function(),
    });
    hasLowContrast = signal(false);
    areLinksNeverUnderlined = signal(false);

    setup() {
        this.hotkey = usePlugin(HotkeyPlugin);
        this.fixPopover = usePopover(ContrastFixPopover, {
            onClose: () =>
                this.previewDocument
                    ?.querySelectorAll(`.${SHARED_COLOR_CLASS}`)
                    .forEach((el) => el.classList.remove(SHARED_COLOR_CLASS)),
        });
    }

    onIframeLoad(ev) {
        this.hotkey.registerIframe(ev.target);
        this.previewDocument = ev.target.contentDocument;
        this.props.onIframeLoad(this.previewDocument);
        this.markLowContrastElements(this.previewDocument.body);
        // Theme color changes reload the stylesheets of the preview.
        this.previewDocument.addEventListener("bundles_reloaded", () => {
            this.fixPopover.close();
            this.markLowContrastElements(this.previewDocument.body);
        });
    }

    /**
     * Mark the text of `rootEl` that is not contrasted enough with a warning icon.
     *
     * @param {HTMLElement} rootEl
     */
    markLowContrastElements(rootEl) {
        rootEl.querySelectorAll(`.${WARNING_CLASS}`).forEach((el) => el.remove());
        rootEl
            .querySelectorAll(`.${LOW_CONTRAST_CLASS}`)
            .forEach((el) => el.classList.remove(LOW_CONTRAST_CLASS));
        const doc = rootEl.ownerDocument;
        const rootStyle = doc.defaultView.getComputedStyle(doc.documentElement);
        this.areLinksNeverUnderlined.set(
            getCSSVariableValue("link-underline", rootStyle).replace(/['"]/g, "") === "never"
        );
        const themeColors = new Map();
        const getColor = (variable) => {
            if (!themeColors.has(variable)) {
                themeColors.set(variable, getThemeColor(doc, variable));
            }
            return themeColors.get(variable);
        };
        const autoTextColors = [
            getColor("white") || [255, 255, 255],
            getColor("900") || [33, 37, 41],
            [255, 255, 255],
            [0, 0, 0],
        ];
        /** @type {Map<HTMLElement, { group: string, checks: ContrastCheck[] }>} */
        const checksByEl = new Map();
        for (const labelEl of rootEl.querySelectorAll(`.${LABEL_CLASS}`)) {
            const group = labelEl.textContent.trim();
            for (const { el, ratio, threshold, background } of measureTextContrasts(
                labelEl.parentElement
            )) {
                // The preview elements tell which theme color they use, and
                // how, to find the value that fixes them.
                const variable = el.dataset.contrastColor;
                const hasColor = Boolean(variable && getColor(variable));
                const checks = [
                    {
                        el,
                        ratio,
                        threshold,
                        variables: hasColor ? [variable] : [],
                        getRatio: (colorOf) => {
                            const color = colorOf(variable);
                            switch (el.dataset.contrastRole) {
                                // The text color of buttons is computed from
                                // their background color.
                                case "button":
                                    return getContrastRatio(
                                        color,
                                        getAutoTextColor(color, autoTextColors)
                                    );
                                // Badges show their color over a 90% tint of it.
                                case "badge":
                                    return getContrastRatio(
                                        color,
                                        color.map((channel) => 255 * 0.9 + channel * 0.1)
                                    );
                                default:
                                    return getContrastRatio(color, background);
                            }
                        },
                        describe: (ratio) =>
                            _t(
                                "Contrast: %(actualRatio)s (minimum %(thresholdRatio)s)",
                                formatRatios(ratio, threshold)
                            ),
                    },
                ];
                // A link that is not underlined is told apart from the text
                // around it by its color only (WCAG 1.4.1).
                const textVariable =
                    el.parentElement.closest("[data-contrast-color]")?.dataset.contrastColor;
                if (
                    el.dataset.contrastRole === "link" &&
                    hasColor &&
                    textVariable &&
                    getColor(textVariable) &&
                    !doc.defaultView.getComputedStyle(el).textDecorationLine.includes("underline")
                ) {
                    const getRatio = (colorOf) =>
                        getContrastRatio(colorOf(variable), colorOf(textVariable));
                    checks.push({
                        el,
                        ratio: getRatio(getColor),
                        threshold: 3,
                        variables: [variable, textVariable],
                        getRatio,
                        describe: (ratio) =>
                            _t(
                                "Contrast with the surrounding text: %(actualRatio)s (minimum %(thresholdRatio)s)",
                                formatRatios(ratio, 3)
                            ),
                        unmetHint: _t(
                            "No link color is readable on the background and distinct from the text: set the Link Style of the theme to Always Underline."
                        ),
                    });
                }
                // The hover color of links (15% darker) is not displayed, and
                // the color presets can adjust it: it is not flagged, but the
                // suggestions keep it readable, as a darker link can lack
                // contrast on a dark background.
                if (hasColor && el.dataset.contrastRole === "link") {
                    checks.push({
                        el,
                        ratio: Infinity,
                        threshold,
                        variables: [variable],
                        getRatio: (colorOf) => {
                            const { hue, saturation, lightness } = convertRgbToHsl(
                                ...colorOf(variable)
                            );
                            const { red, green, blue } = convertHslToRgb(
                                hue,
                                saturation,
                                Math.max(0, lightness - 15)
                            );
                            return getContrastRatio([red, green, blue], background);
                        },
                        unmetHint: _t("The suggested link color lacks contrast on hover."),
                    });
                }
                checksByEl.set(el, { group, checks });
            }
        }
        const allChecks = [...checksByEl.values()].flatMap(({ checks }) => checks);
        for (const [el, { group, checks }] of checksByEl) {
            const failingChecks = checks.filter((check) => check.ratio < check.threshold);
            if (failingChecks.length) {
                this.addWarning(el, group, failingChecks, allChecks, getColor);
            }
        }
        this.hasLowContrast.set(Boolean(rootEl.querySelector(`.${WARNING_CLASS}`)));
    }

    /**
     * @param {HTMLElement} el
     * @param {string} group
     * @param {ContrastCheck[]} failingChecks the checks of `el` that fail
     * @param {ContrastCheck[]} allChecks
     * @param {(variable: string) => number[]} getColor
     */
    addWarning(el, group, failingChecks, allChecks, getColor) {
        const doc = el.ownerDocument;
        const issues = failingChecks.map((check) => check.describe(check.ratio));
        const variable = el.dataset.contrastColor;
        const currentColor = variable && getColor(variable);
        let suggestedColor = null;
        let unmetChecks = [];
        let sharingEls = [];
        if (currentColor) {
            const colorOf = (color) => (name) => name === variable ? color : getColor(name);
            const isReadable = (checks) => (color) =>
                checks.every((check) => check.getRatio(colorOf(color)) >= check.threshold);
            const relatedChecks = allChecks.filter((check) => check.variables.includes(variable));
            // Prefer a color that keeps readable all the elements using it,
            // so that a fix does not raise another warning. The checks whose
            // measured ratio passes although their computed one fails are
            // left out, as they could prevent any suggestion.
            const requiredChecks = relatedChecks.filter(
                (check) =>
                    check.ratio < check.threshold ||
                    check.ratio === Infinity ||
                    check.getRatio(getColor) >= check.threshold
            );
            const ownChecks = requiredChecks.filter((check) => check.el === el);
            suggestedColor = findReadableColor(currentColor, isReadable(requiredChecks));
            // Otherwise, only the element is kept readable, giving up its
            // checks that have a hint one at a time, in the order they were
            // added: a link color distinct from the text before a readable
            // hover color.
            const hintedChecks = ownChecks.filter((check) => check.unmetHint);
            for (let i = 0; !suggestedColor && i <= hintedChecks.length; i++) {
                const givenUpChecks = hintedChecks.slice(0, i);
                suggestedColor = findReadableColor(
                    currentColor,
                    isReadable(ownChecks.filter((check) => !givenUpChecks.includes(check)))
                );
            }
            unmetChecks = suggestedColor
                ? requiredChecks.filter(
                      (check) => check.getRatio(colorOf(suggestedColor)) < check.threshold
                  )
                : [];
            // The current color can be the closest one when only checks with
            // a hint fail: there is no color to suggest then.
            if (suggestedColor?.every((channel, i) => channel === currentColor[i])) {
                suggestedColor = null;
            }
            sharingEls = [...new Set(relatedChecks.map((check) => check.el))].filter(
                (other) => other !== el
            );
        }
        const toCSSColor = (rgb) => convertRgbaToCSSColor(...rgb);
        const hints = [
            ...new Set(
                unmetChecks.map(
                    (check) =>
                        check.unmetHint ||
                        _t("No color keeps all the highlighted elements readable.")
                )
            ),
        ];
        if (!hints.length && sharingEls.length) {
            hints.push(_t("The highlighted elements use this color too."));
        }
        const warningEl = doc.createElement("button");
        warningEl.type = "button";
        warningEl.className = WARNING_CLASS;
        warningEl.setAttribute(
            "aria-label",
            _t("%(group)s, %(text)s, Low contrast", { group, text: el.textContent.trim() })
        );
        warningEl.setAttribute("aria-description", issues.join(". "));
        warningEl.setAttribute("aria-haspopup", "dialog");
        warningEl.addEventListener("click", () => {
            this.fixPopover.open(warningEl, {
                issues,
                hints,
                ...(suggestedColor && {
                    currentColor: toCSSColor(currentColor),
                    suggestedColor: toCSSColor(suggestedColor),
                    onApply: () =>
                        this.props.applyColor(
                            variable,
                            toCSSColor(suggestedColor),
                            el.dataset.contrastColorType
                        ),
                }),
            });
            // After opening, as opening closes the previous popover, which
            // removes the highlight.
            sharingEls.forEach((sharingEl) => sharingEl.classList.add(SHARED_COLOR_CLASS));
        });
        const iconEl = doc.createElement("span");
        iconEl.className = "oi";
        iconEl.dataset.icon = "priority_high";
        iconEl.ariaHidden = "true";
        warningEl.append(iconEl);
        el.classList.add(LOW_CONTRAST_CLASS);
        el.append(warningEl);
    }
}
