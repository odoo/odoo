import { getCSSVariableValue } from "@html_editor/utils/formatting";
import { Component, signal, t, usePlugin, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { HotkeyPlugin } from "@web/core/hotkeys/hotkey_plugin";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import {
    convertHslToRgb,
    convertRgbaToCSSColor,
    convertRgbToHsl,
    getContrastRatio,
} from "@web/core/utils/colors";
import {
    findReadableColor,
    formatRatios,
    getCSSColor,
    getLightnessVariants,
    increaseContrast,
    measureTextContrasts,
} from "./contrast";
import { ContrastFixPopover } from "./contrast_fix_popover";

const WARNING_CLASS = "o_website_theme_colors_preview_contrast_warning";
const LOW_CONTRAST_CLASS = "o_website_theme_colors_preview_low_contrast";
const SHARED_COLOR_CLASS = "o_website_theme_colors_preview_shared_color";
const LABEL_CLASS = "o_website_theme_colors_preview_label";

// $o-frontend-min-contrast-ratio, used by the color-contrast() SCSS function.
const AUTO_TEXT_MIN_CONTRAST = 4.5;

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

/**
 * @param {number[] | null} color [r, g, b]
 * @param {number[] | null} otherColor [r, g, b]
 * @returns {boolean}
 */
function isSameColor(color, otherColor) {
    return Boolean(color && otherColor?.every((channel, i) => channel === color[i]));
}

/**
 * The checks whose measured ratio passes although their computed one fails
 * are left out of the suggestions, as they could prevent any of them.
 *
 * @param {ContrastCheck} check
 * @param {(variable: string) => number[]} getColor
 * @returns {boolean}
 */
function isRequiredCheck(check, getColor) {
    return (
        check.ratio < check.threshold ||
        check.ratio === Infinity ||
        check.getRatio(getColor) >= check.threshold
    );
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
                themeColors.set(
                    variable,
                    getCSSVariableValue(variable, rootStyle)
                        ? getCSSColor(doc, `var(--${variable})`)
                        : null
                );
            }
            return themeColors.get(variable);
        };
        const autoTextColors = [
            getColor("white") || [255, 255, 255],
            getColor("900") || [33, 37, 41],
            [255, 255, 255],
            [0, 0, 0],
        ];
        // The color presets refer to the theme colors (e.g. the links use the
        // first one by default) or are computed from their other colors (e.g.
        // the text from the background), but this is resolved in SCSS: a
        // preset color is assumed to be derived the first way that gives its
        // current value, to know how it changes with the colors it uses.
        const themeColorNames = [1, 2, 3, 4, 5].map((number) => `o-color-${number}`);
        /** @type {Map<string, { sources: string[], compute: (colorOf: (variable: string) => number[]) => number[] }>} */
        const derivations = new Map();
        const derive = (variable, sources, compute) => {
            const color = getColor(variable);
            if (
                !derivations.has(variable) &&
                color &&
                sources.every(getColor) &&
                // Allow rounding differences with the SCSS computation.
                compute(getColor).every((channel, i) => Math.abs(channel - color[i]) <= 1)
            ) {
                derivations.set(variable, { sources, compute });
            }
        };
        for (let index = 1; index <= 5; index++) {
            const presetVariable = (key) => `o-cc${index}-${key}`;
            const backgroundVariable = presetVariable("bg");
            for (const name of themeColorNames) {
                derive(backgroundVariable, [name], (colorOf) => colorOf(name));
            }
            derive(presetVariable("text"), [backgroundVariable], (colorOf) =>
                getAutoTextColor(colorOf(backgroundVariable), autoTextColors)
            );
            derive(presetVariable("headings"), [presetVariable("text")], (colorOf) =>
                colorOf(presetVariable("text"))
            );
            for (let level = 2; level <= 6; level++) {
                derive(presetVariable(`h${level}`), [presetVariable("headings")], (colorOf) =>
                    colorOf(presetVariable("headings"))
                );
            }
            // The links are made lighter or darker to differ enough from the
            // background.
            for (const name of themeColorNames) {
                derive(presetVariable("link"), [name, backgroundVariable], (colorOf) =>
                    increaseContrast(colorOf(name), colorOf(backgroundVariable))
                );
            }
            for (const key of [
                "text",
                "headings",
                "h2",
                "h3",
                "h4",
                "h5",
                "h6",
                "btn-primary",
                "btn-secondary",
            ]) {
                for (const name of themeColorNames) {
                    derive(presetVariable(key), [name], (colorOf) => colorOf(name));
                }
            }
        }
        /**
         * @param {Map<string, number[]>} changes the new colors
         * @returns {(variable: string) => number[]} the colors with these
         *   changes, and the ones derived from them
         */
        const getColorsWith = (changes) => {
            const colors = new Map(changes);
            const colorOf = (variable) => {
                if (!colors.has(variable)) {
                    colors.set(
                        variable,
                        derivations.get(variable)?.compute(colorOf) || getColor(variable)
                    );
                }
                return colors.get(variable);
            };
            return Object.assign(colorOf, { changes });
        };
        /**
         * @param {string} variable
         * @returns {Set<string>} the variable and the ones derived from it
         */
        const getFollowers = (variable) => {
            const followers = new Set([variable]);
            for (let size = 0; size !== followers.size; ) {
                size = followers.size;
                for (const [name, { sources }] of derivations) {
                    if (sources.some((source) => followers.has(source))) {
                        followers.add(name);
                    }
                }
            }
            return followers;
        };
        /** @type {Map<HTMLElement, { group: string, variable: string, checks: ContrastCheck[] }>} */
        const checksByEl = new Map();
        for (const labelEl of rootEl.querySelectorAll(`.${LABEL_CLASS}`)) {
            const group = labelEl.textContent.trim();
            for (const { el, ratio, threshold, background } of measureTextContrasts(
                labelEl.parentElement
            )) {
                // The preview elements tell which theme color they use, and
                // how, to find the value that fixes them.
                let variable = el.dataset.contrastColor;
                // A heading level has the color of all the headings unless it
                // is customized: that color is the one to fix then.
                const fallbackVariable = el.dataset.contrastColorFallback;
                if (
                    variable &&
                    fallbackVariable &&
                    isSameColor(getColor(variable), getColor(fallbackVariable))
                ) {
                    variable = fallbackVariable;
                }
                const hasColor = Boolean(variable && getColor(variable));
                // The background of the presets is a theme color too, unless
                // it is a gradient or an image.
                const backgroundVariable = el.closest("[data-contrast-background]")?.dataset
                    .contrastBackground;
                const hasBackgroundColor =
                    Boolean(backgroundVariable) &&
                    isSameColor(getColor(backgroundVariable), background);
                const backgroundOf = (colorOf) =>
                    hasBackgroundColor ? colorOf(backgroundVariable) : background;
                const backgroundVariables = hasBackgroundColor ? [backgroundVariable] : [];
                // The outline buttons are made lighter or darker to differ
                // enough from the background, unless the palette sets the
                // color of the buttons, as customizing it does: their measured
                // contrast tells which.
                const isOutlineAdjusted =
                    hasColor &&
                    el.dataset.contrastRole === "outline" &&
                    Math.abs(
                        getContrastRatio(
                            increaseContrast(getColor(variable), background),
                            background
                        ) - ratio
                    ) < Math.abs(getContrastRatio(getColor(variable), background) - ratio);
                const checks = [
                    {
                        el,
                        ratio,
                        threshold,
                        variables: !hasColor
                            ? []
                            : ["button", "badge"].includes(el.dataset.contrastRole)
                            ? [variable]
                            : [variable, ...backgroundVariables],
                        getRatio: (colorOf) => {
                            // Without a theme color, no color change affects it.
                            if (!hasColor) {
                                return ratio;
                            }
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
                                case "outline": {
                                    const outlineBackground = backgroundOf(colorOf);
                                    return getContrastRatio(
                                        isOutlineAdjusted && !colorOf.changes?.has(variable)
                                            ? increaseContrast(color, outlineBackground)
                                            : color,
                                        outlineBackground
                                    );
                                }
                                default:
                                    return getContrastRatio(color, backgroundOf(colorOf));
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
                        variables: [variable, ...backgroundVariables],
                        getRatio: (colorOf) => {
                            const { hue, saturation, lightness } = convertRgbToHsl(
                                ...colorOf(variable)
                            );
                            const { red, green, blue } = convertHslToRgb(
                                hue,
                                saturation,
                                Math.max(0, lightness - 15)
                            );
                            return getContrastRatio([red, green, blue], backgroundOf(colorOf));
                        },
                        unmetHint: _t("The suggested link color lacks contrast on hover."),
                    });
                }
                checksByEl.set(el, { group, variable: hasColor && variable, checks });
            }
        }
        const allChecks = [...checksByEl.values()].flatMap(({ checks }) => checks);
        const requiredChecks = allChecks.filter((check) => isRequiredCheck(check, getColor));

        // Several flagged colors can be derived from the same theme color:
        // changing it can fix them all at once. Keep readable the elements
        // that are, and fix as many flagged ones as possible.
        /** @type {{ name: string, color: number[], fixedEls: HTMLElement[], isBackground: boolean }[]} */
        const themeFixes = [];
        for (const name of themeColorNames) {
            const themeColor = getColor(name);
            if (!themeColor) {
                continue;
            }
            const followers = getFollowers(name);
            const relatedChecks = requiredChecks.filter((check) =>
                check.variables.some((variable) => followers.has(variable))
            );
            const keptChecks = relatedChecks.filter(
                (check) => check.getRatio(getColor) >= check.threshold
            );
            const flaggedEls = new Set(
                relatedChecks
                    .filter((check) => check.ratio < check.threshold)
                    .map((check) => check.el)
            );
            // The flagged elements each lightness fixes, or null if it makes
            // another element unreadable.
            const variants = getLightnessVariants(themeColor);
            const fixedElsByOffset = new Map();
            for (const { color, offset } of variants) {
                const colorOf = getColorsWith(new Map([[name, color]]));
                fixedElsByOffset.set(
                    offset,
                    keptChecks.every((check) => check.getRatio(colorOf) >= check.threshold)
                        ? [...flaggedEls].filter((flaggedEl) =>
                              requiredChecks.every(
                                  (check) =>
                                      check.el !== flaggedEl ||
                                      check.getRatio(colorOf) >= check.threshold
                              )
                          )
                        : null
                );
            }
            // The colors adjusted by increase-contrast() barely change with
            // the theme color, but by steps of 1%: a fix must hold 1% around
            // the suggested lightness, not only thanks to such a step.
            let themeFix = null;
            for (const { color, offset } of variants) {
                let fixedEls = fixedElsByOffset.get(offset);
                for (const delta of [-1, -0.5, 0.5, 1]) {
                    const otherFixedEls = fixedElsByOffset.get(offset + delta);
                    if (otherFixedEls !== undefined) {
                        fixedEls =
                            otherFixedEls &&
                            fixedEls?.filter((fixedEl) => otherFixedEls.includes(fixedEl));
                    }
                }
                // The closest color first.
                if (fixedEls?.length > (themeFix?.fixedEls.length || 0)) {
                    themeFix = { name, color, fixedEls };
                }
            }
            if (themeFix?.fixedEls.length > 1) {
                themeFixes.push({
                    ...themeFix,
                    isBackground: [...followers].some((variable) => /^o-cc\d-bg$/.test(variable)),
                });
            }
        }

        for (const [el, { group, variable, checks }] of checksByEl) {
            const failingChecks = checks.filter((check) => check.ratio < check.threshold);
            if (failingChecks.length) {
                this.addWarning(el, group, variable, {
                    failingChecks,
                    allChecks,
                    getColor,
                    getColorsWith,
                    getFollowers,
                    themeFixes: themeFixes.filter((themeFix) => themeFix.fixedEls.includes(el)),
                });
            }
        }
        this.hasLowContrast.set(Boolean(rootEl.querySelector(`.${WARNING_CLASS}`)));
    }

    /**
     * @param {HTMLElement} el
     * @param {string} group
     * @param {string|false} variable the theme color to fix
     * @param {Object} params
     * @param {ContrastCheck[]} params.failingChecks the checks of `el` that fail
     * @param {ContrastCheck[]} params.allChecks
     * @param {(variable: string) => number[]} params.getColor
     * @param {(changes: Map<string, number[]>) => (variable: string) => number[]} params.getColorsWith
     *   the colors with the given changes, and the ones derived from them
     * @param {(variable: string) => Set<string>} params.getFollowers the
     *   variable and the ones derived from it
     * @param {Object[]} params.themeFixes the theme color changes that fix `el`
     */
    addWarning(
        el,
        group,
        variable,
        { failingChecks, allChecks, getColor, getColorsWith, getFollowers, themeFixes }
    ) {
        const doc = el.ownerDocument;
        const issues = failingChecks.map((check) => check.describe(check.ratio));
        const currentColor = variable && getColor(variable);
        const toCSSColor = (rgb) => convertRgbaToCSSColor(...rgb);
        const fixes = [];
        let unmetChecks = [];
        let sharingEls = [];
        if (currentColor) {
            const colorOf = (color) => getColorsWith(new Map([[variable, color]]));
            const isReadable = (checks) => (color) =>
                checks.every((check) => check.getRatio(colorOf(color)) >= check.threshold);
            // Prefer a color that keeps readable all the elements using it,
            // so that a fix does not raise another warning.
            const followers = getFollowers(variable);
            const relatedChecks = allChecks.filter((check) =>
                check.variables.some((checkVariable) => followers.has(checkVariable))
            );
            const requiredChecks = relatedChecks.filter((check) =>
                isRequiredCheck(check, getColor)
            );
            const ownChecks = requiredChecks.filter((check) => check.el === el);
            let suggestedColor = findReadableColor(currentColor, isReadable(requiredChecks));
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
            if (suggestedColor && !isSameColor(suggestedColor, currentColor)) {
                fixes.push({
                    label: _t("Suggested color:"),
                    currentColor: toCSSColor(currentColor),
                    suggestedColor: toCSSColor(suggestedColor),
                    onApply: () =>
                        this.props.applyColor(
                            variable,
                            toCSSColor(suggestedColor),
                            el.dataset.contrastColorType
                        ),
                });
            }
            sharingEls = [...new Set(relatedChecks.map((check) => check.el))].filter(
                (other) => other !== el
            );
        }
        for (const { name, color, fixedEls, isBackground } of themeFixes) {
            const count = fixedEls.length;
            fixes.push({
                label: fixes.length
                    ? _t("Or change the theme color, which fixes %(count)s flagged elements:", {
                          count,
                      })
                    : _t("Change the theme color, which fixes %(count)s flagged elements:", {
                          count,
                      }),
                currentColor: toCSSColor(getColor(name)),
                suggestedColor: toCSSColor(color),
                ...(isBackground && {
                    note: _t("It is also the background of some color presets."),
                }),
                onApply: () => this.props.applyColor(name, toCSSColor(color)),
            });
        }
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
            this.fixPopover.open(warningEl, { issues, fixes, hints });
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
