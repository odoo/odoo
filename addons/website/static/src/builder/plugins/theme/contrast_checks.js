import { getCSSVariableValue } from "@html_editor/utils/formatting";
import { _t } from "@web/core/l10n/translation";
import {
    convertCSSColorToRgba,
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
    getOwnTextNodes,
    increaseContrast,
} from "./contrast";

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
export function isSameColor(color, otherColor) {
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
 * @typedef {Object} AccessibilityIssue what to tell the user, one line each
 * @property {string} description what the issue is
 * @property {string} value the measured value, and the minimum it needs
 * @property {string} fix what to do to fix it
 */

/**
 * @param {AccessibilityIssue[]} issues
 * @returns {string} the issues in one text, for assistive technologies
 */
export function formatIssues(issues) {
    return issues.map(({ description, value, fix }) => `${description} ${value}. ${fix}`).join(" ");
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
 * @property {(ratio: number) => AccessibilityIssue} [describe] for the
 *   checks that can fail with the current colors
 * @property {string} [unmetHint] what to do when no color passes this check
 */

/**
 * @typedef {Object} ContrastTarget how an element uses the theme colors
 * @property {string} [variable] the theme color of its text
 * @property {string} [fallbackVariable] the theme color that `variable`
 *   follows unless it is customized (e.g. the headings for a heading level)
 * @property {string} [colorType] how `variable` is saved (see the
 *   customizeWebsiteColor action)
 * @property {"link"|"button"|"outline"|"badge"} [role] how `variable` makes
 *   the color of the text: the text color of buttons is computed from their
 *   background color, badges show their color over a tint of it, and outline
 *   buttons and links are adjusted to differ from the background
 * @property {string} [backgroundVariable] the theme color of its background
 * @property {string} [textVariable] for a link, the theme color of the text
 *   around it, to suggest a link color distinct from it
 */

/**
 * @typedef {Object} ContrastFix
 * @property {string} label
 * @property {string} currentColor
 * @property {string} suggestedColor
 * @property {string} [note]
 * @property {() => Promise} onApply
 */

/**
 * @typedef {Object} ContrastWarning
 * @property {HTMLElement} el
 * @property {AccessibilityIssue[]} issues the failing checks of `el`, to
 *   display
 * @property {ContrastFix[]} fixes
 * @property {string[]} hints
 * @property {HTMLElement[]} sharingEls the other elements whose contrast
 *   depends on the color to fix
 */

/**
 * Check the contrast of the measured texts against the WCAG minimums, and
 * find the theme colors that fix the failing ones.
 *
 * The color presets refer to the theme colors (e.g. the links use the first
 * one by default) or are computed from their other colors (e.g. the text from
 * the background), but this is resolved in SCSS: a preset color is assumed to
 * be derived the first way that gives its current value, to know how it
 * changes with the colors it uses.
 *
 * @param {Document} doc
 * @param {ReturnType<typeof import("./contrast").measureTextContrasts>} measures
 * @param {(el: HTMLElement, getColor: (variable: string) => number[] | null) => ContrastTarget}
 *   getTarget
 * @param {(variable: string, value: string, colorType?: string) => Promise} [applyColor]
 *   without it, only the issues are returned, with no fix
 * @returns {ContrastWarning[]} for the elements that fail a check, in the
 *   order of `measures`
 */
export function checkContrasts(doc, measures, getTarget, applyColor) {
    const rootStyle = doc.defaultView.getComputedStyle(doc.documentElement);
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
    const themeColorNames = [1, 2, 3, 4, 5].map((number) => `o-color-${number}`);
    /**
     * @type {Map<string, {
     *   sources: string[],
     *   compute: (colorOf: (variable: string) => number[]) => number[],
     * }>}
     */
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
    // Only the fixes need to know how the preset colors change.
    for (const index of applyColor ? [1, 2, 3, 4, 5] : []) {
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
    /**
     * @type {Map<HTMLElement, {
     *   subject: string,
     *   variable: string|false,
     *   colorType?: string,
     *   backgroundVariable: string|false,
     *   checks: ContrastCheck[],
     * }>}
     */
    const checksByEl = new Map();
    for (const { el, ratio, threshold, background } of measures) {
        const target = getTarget(el, getColor);
        let variable = target.variable;
        // A heading level has the color of all the headings unless it is
        // customized: that color is the one to fix then.
        if (
            variable &&
            target.fallbackVariable &&
            isSameColor(getColor(variable), getColor(target.fallbackVariable))
        ) {
            variable = target.fallbackVariable;
        }
        const hasColor = Boolean(variable && getColor(variable));
        // The background of the presets is a theme color too, unless it is a
        // gradient or an image.
        const hasBackgroundColor =
            Boolean(target.backgroundVariable) &&
            isSameColor(getColor(target.backgroundVariable), background);
        const backgroundOf = (colorOf) =>
            hasBackgroundColor ? colorOf(target.backgroundVariable) : background;
        const backgroundVariables = hasBackgroundColor ? [target.backgroundVariable] : [];
        // The outline buttons are made lighter or darker to differ enough
        // from the background, unless the palette sets the color of the
        // buttons, as customizing it does: their measured contrast tells
        // which.
        const isOutlineAdjusted =
            hasColor &&
            target.role === "outline" &&
            Math.abs(
                getContrastRatio(increaseContrast(getColor(variable), background), background) -
                    ratio
            ) < Math.abs(getContrastRatio(getColor(variable), background) - ratio);
        // What the issues and the fixes are about, for the user to know which
        // colors lack contrast.
        const subject = target.role || (el.closest("h1, h2, h3, h4, h5, h6") ? "heading" : "text");
        const checks = [
            {
                el,
                ratio,
                threshold,
                variables: !hasColor
                    ? []
                    : ["button", "badge"].includes(target.role)
                    ? [variable]
                    : [variable, ...backgroundVariables],
                getRatio: (colorOf) => {
                    // Without a theme color, no color change affects it.
                    if (!hasColor) {
                        return ratio;
                    }
                    const color = colorOf(variable);
                    switch (target.role) {
                        case "button":
                            return getContrastRatio(color, getAutoTextColor(color, autoTextColors));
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
                describe: (ratio) => {
                    const value = _t(
                        "Contrast: %(actualRatio)s (minimum %(thresholdRatio)s)",
                        formatRatios(ratio, threshold)
                    );
                    switch (subject) {
                        case "button":
                            return {
                                description: _t("Button text blends into the button."),
                                value,
                                fix: _t("Change the button color."),
                            };
                        case "outline":
                            return {
                                description: _t("Button blends into the background."),
                                value,
                                fix: _t("Change its color or the background."),
                            };
                        case "badge":
                            return {
                                description: _t("Badge text blends into the badge."),
                                value,
                                fix: _t("Change the badge color."),
                            };
                        case "link":
                            return {
                                description: _t("Link blends into its background."),
                                value,
                                fix: _t("Change its color or the background."),
                            };
                        case "heading":
                            return {
                                description: _t("Heading blends into its background."),
                                value,
                                fix: _t("Change its color or the background."),
                            };
                        default:
                            return {
                                description: _t("Text blends into its background."),
                                value,
                                fix: _t("Change its color or the background."),
                            };
                    }
                },
            },
        ];
        // A link that is not underlined is told apart from the text around it
        // by its color only (WCAG 1.4.1). Not a link out of a text, as in a
        // menu.
        const view = doc.defaultView;
        const linkColor = convertCSSColorToRgba(view.getComputedStyle(el).color);
        const textEl = el.closest("a")?.parentElement;
        const textColor = textEl && convertCSSColorToRgba(view.getComputedStyle(textEl).color);
        const textVariable = target.textVariable;
        if (
            target.role === "link" &&
            linkColor?.opacity === 100 &&
            textColor?.opacity === 100 &&
            getOwnTextNodes(textEl).length &&
            !view.getComputedStyle(el).textDecorationLine.includes("underline")
        ) {
            const ratio = getContrastRatio(
                [linkColor.red, linkColor.green, linkColor.blue],
                [textColor.red, textColor.green, textColor.blue]
            );
            const hasTextColor = hasColor && textVariable && getColor(textVariable);
            checks.push({
                el,
                ratio,
                threshold: 3,
                variables: hasTextColor ? [variable, textVariable] : [],
                getRatio: (colorOf) =>
                    hasTextColor
                        ? getContrastRatio(colorOf(variable), colorOf(textVariable))
                        : ratio,
                describe: (ratio) => ({
                    description: _t("Link blends into the nearby text."),
                    value: _t(
                        "Contrast: %(actualRatio)s (minimum %(thresholdRatio)s)",
                        formatRatios(ratio, 3)
                    ),
                    fix: _t("Change its color or underline links."),
                }),
                unmetHint: _t("No link color fits: set Link Style to Always Underline."),
            });
        }
        // The hover color of links (15% darker) is not displayed, and the
        // color presets can adjust it: it is not flagged, but the suggestions
        // keep it readable, as a darker link can lack contrast on a dark
        // background.
        if (hasColor && target.role === "link") {
            checks.push({
                el,
                ratio: Infinity,
                threshold,
                variables: [variable, ...backgroundVariables],
                getRatio: (colorOf) => {
                    const { hue, saturation, lightness } = convertRgbToHsl(...colorOf(variable));
                    const { red, green, blue } = convertHslToRgb(
                        hue,
                        saturation,
                        Math.max(0, lightness - 15)
                    );
                    return getContrastRatio([red, green, blue], backgroundOf(colorOf));
                },
                unmetHint: _t("This link color blends in on hover."),
            });
        }
        checksByEl.set(el, {
            subject,
            variable: hasColor && variable,
            colorType: target.colorType,
            backgroundVariable: hasBackgroundColor && target.backgroundVariable,
            checks,
        });
    }
    const describeIssues = (checks) =>
        checks
            .filter((check) => check.ratio < check.threshold)
            .map((check) => check.describe(check.ratio));
    if (!applyColor) {
        return [...checksByEl]
            .map(([el, { checks }]) => ({
                el,
                issues: describeIssues(checks),
                fixes: [],
                hints: [],
                sharingEls: [],
            }))
            .filter(({ issues }) => issues.length);
    }
    const allChecks = [...checksByEl.values()].flatMap(({ checks }) => checks);
    const requiredChecks = allChecks.filter((check) => isRequiredCheck(check, getColor));

    // Several flagged colors can be derived from the same theme color:
    // changing it can fix them all at once. Keep readable the elements that
    // are, and fix as many flagged ones as possible.
    /**
     * @type {{
     *   name: string,
     *   color: number[],
     *   fixedEls: HTMLElement[],
     *   isBackground: boolean,
     * }[]}
     */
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
            relatedChecks.filter((check) => check.ratio < check.threshold).map((check) => check.el)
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
        // The colors adjusted by increase-contrast() barely change with the
        // theme color, but by steps of 1%: a fix must hold 1% around the
        // suggested lightness, not only thanks to such a step.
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

    const toCSSColor = (rgb) => convertRgbaToCSSColor(...rgb);
    const warnings = [];
    for (const [el, { subject, variable, colorType, backgroundVariable, checks }] of checksByEl) {
        const failingChecks = checks.filter((check) => check.ratio < check.threshold);
        if (!failingChecks.length) {
            continue;
        }
        const issues = describeIssues(failingChecks);
        const currentColor = variable && getColor(variable);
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
                    label: {
                        button: _t("Change the button color:"),
                        outline: _t("Change the button color:"),
                        badge: _t("Change the badge color:"),
                        link: _t("Change the link color:"),
                        heading: _t("Change the heading color:"),
                        text: _t("Change the text color:"),
                    }[subject],
                    currentColor: toCSSColor(currentColor),
                    suggestedColor: toCSSColor(suggestedColor),
                    onApply: () => applyColor(variable, toCSSColor(suggestedColor), colorType),
                });
            }
            sharingEls = [...new Set(relatedChecks.map((check) => check.el))].filter(
                (other) => other !== el
            );
        }
        // The background of the color preset can be changed instead, if it
        // keeps readable all the elements on it: the elements using the
        // preset elsewhere change too, unlike with a text color.
        if (backgroundVariable) {
            const currentBackground = getColor(backgroundVariable);
            const colorOf = (color) => getColorsWith(new Map([[backgroundVariable, color]]));
            const followers = getFollowers(backgroundVariable);
            const checks = new Set([
                ...failingChecks,
                ...allChecks.filter(
                    (check) =>
                        check.variables.some((checkVariable) => followers.has(checkVariable)) &&
                        isRequiredCheck(check, getColor)
                ),
            ]);
            const suggestedBackground = findReadableColor(currentBackground, (color) =>
                [...checks].every((check) => check.getRatio(colorOf(color)) >= check.threshold)
            );
            if (suggestedBackground && !isSameColor(suggestedBackground, currentBackground)) {
                fixes.push({
                    label: fixes.length
                        ? _t("Or the background color:")
                        : _t("Change the background color:"),
                    currentColor: toCSSColor(currentBackground),
                    suggestedColor: toCSSColor(suggestedBackground),
                    note: _t("It applies to all blocks with preset %(preset)s.", {
                        preset: backgroundVariable.match(/^o-cc(\d)-bg$/)?.[1],
                    }),
                    onApply: () => applyColor(backgroundVariable, toCSSColor(suggestedBackground)),
                });
            }
        }
        for (const { name, color, fixedEls, isBackground } of themeFixes) {
            if (!fixedEls.includes(el)) {
                continue;
            }
            const count = fixedEls.length;
            fixes.push({
                label: fixes.length
                    ? _t("Or the theme color (fixes %(count)s texts):", {
                          count,
                      })
                    : _t("Change the theme color (fixes %(count)s texts):", {
                          count,
                      }),
                currentColor: toCSSColor(getColor(name)),
                suggestedColor: toCSSColor(color),
                ...(isBackground && {
                    note: _t("Some presets use it as background."),
                }),
                onApply: () => applyColor(name, toCSSColor(color)),
            });
        }
        const hints = [
            ...new Set(
                unmetChecks.map(
                    (check) => check.unmetHint || _t("No color fits all highlighted texts.")
                )
            ),
        ];
        if (!hints.length && sharingEls.length) {
            hints.push(_t("Highlighted texts use this color too."));
        }
        warnings.push({ el, issues, fixes, hints, sharingEls });
    }
    return warnings;
}
