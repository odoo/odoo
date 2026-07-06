import { Plugin, shared } from "@html_editor/plugin";
import {
    BG_CLASSES_REGEX,
    COLOR_COMBINATION_CLASSES_REGEX,
    getColorOrClass,
    hasColor,
    TEXT_CLASSES_REGEX,
} from "@html_editor/utils/color";
import { removeClass, removeStyle } from "@html_editor/utils/dom";
import { closestElement, findUpTo } from "@html_editor/utils/dom_traversal";
import { isColorGradient, normalizeCSSColor } from "@web/core/utils/colors";
import { backgroundImageCssToParts, backgroundImagePartsToCss } from "@html_editor/utils/image";
import { closestBlock } from "@html_editor/utils/blocks";
import { getCSSVariableValue, getHtmlStyle } from "@html_editor/utils/formatting";
import { withSequence } from "@html_editor/utils/resource";

export const COLOR_COMBINATION_CLASSES = [1, 2, 3, 4, 5].map((i) => `o_cc${i}`);
const COLOR_COMBINATION_SELECTOR = COLOR_COMBINATION_CLASSES.map((c) => `.${c}`).join(", ");
// Default value of every background longhand, as the browser writes it.
const DEFAULT_BACKGROUND_STYLE = Object.assign(document.createElement("span").style, {
    background: "none",
});

/**
 * @typedef {((element: HTMLElement, cssProp: string, color: string, params: Object) => boolean)[]} apply_color_style_overrides
 * @typedef {((color: string) => string)[]} background_color_processors
 * @typedef {((element: HTMLElement) => void)[]} before_color_element_processors
 *
 * @typedef {((el: HTMLElement, actionParam: string) => string)[]} color_combination_providers
 */

export class ColorPlugin extends Plugin {
    static id = "color";
    static dependencies = ["dom", "selection", "split", "history", "format", "delete"];
    static shared = shared(["colorElement", "getElementColors", "getColorCombination"]);
    /** @type {import("plugins").EditorResources} */
    resources = {
        user_commands: [
            {
                id: "applyColor",
                run: ({ color, mode }) => {
                    this.dependencies.format.requestFormat(mode, {
                        applyStyle: color !== "",
                        formatProps: color ? { color } : undefined,
                    });
                },
                isAvailable: this.dependencies.dom.supportsHtmlContent,
            },
        ],
        format_specs: ["color", "backgroundColor"].map((mode) => ({
            id: mode,
            isFormatted: (node, formatProps) => {
                const el = closestElement(node);
                if (formatProps) {
                    return getColorOrClass(el, mode)?.value === formatProps.color;
                }
                return !!findUpTo(el, closestBlock(el).parentElement, (n) => hasColor(n, mode));
            },
            removeStyle: (node) => {
                const el = closestElement(node);
                this.colorElement(el, "", mode);
                removeClass(el, "o_default_color");
            },
            hasStyle: (node) => !!getColorOrClass(closestElement(node), mode),
            addStyle: (node, props) => {
                this.colorElement(node, props.color, mode);
            },
            ...(mode === "color" && {
                addNeutralStyle: (node) => node.classList.add("o_default_color"),
            }),
            getFormatProps: (node) => {
                const el = closestElement(node);
                const value = getColorOrClass(el, mode)?.value;
                if (value) {
                    return { color: value };
                }
            },
        })),
        /** Providers */
        color_combination_providers: getColorCombinationFromClass,

        /** Handlers */
        on_format_requested_handlers: this.updateCaretColor.bind(this),
        on_collapsed_formats_removed_handlers: this.updateCaretColor.bind(this),
        on_selectionchange_handlers: this.updateCaretColor.bind(this),
        // After the format plugin turned the emptied inline into a pending intent.
        on_deleted_handlers: withSequence(20, this.updateCaretColor.bind(this)),

        /** Predicates */
        can_remove_format_predicates: (editableTargetedNodes) => {
            if (
                editableTargetedNodes.some((node) => {
                    const el = closestElement(node);
                    return el && (hasColor(el, "color") || hasColor(el, "backgroundColor"));
                })
            ) {
                return true;
            }
        },
        is_format_class_predicates: (className) => {
            if (TEXT_CLASSES_REGEX.test(className) || BG_CLASSES_REGEX.test(className)) {
                return true;
            }
        },
        is_format_splittable_predicates: (ancestor, formatName, formatProps) => {
            // `false` keeps the ancestor whole and nests the format inside it,
            // `undefined` abstains and lets the walk split it.
            const newColor = formatProps?.color;
            const isRemoving = !newColor;

            // A text gradient clips its element's background to the text, so
            // an ancestor painting one hosts it nested instead.
            if (
                formatName === "color" &&
                isColorGradient(newColor) &&
                hasColor(ancestor, "backgroundColor")
            ) {
                return false;
            }

            const gradientMode = isColorGradient(ancestor.style["background-image"])
                ? ancestor.classList.contains("text-gradient")
                    ? "color"
                    : "backgroundColor"
                : undefined;
            if (!gradientMode) {
                return;
            }
            // That gradient is being removed or entirely replaced.
            if (
                gradientMode === formatName &&
                (isRemoving || this.dependencies.selection.areNodeContentsFullySelected(ancestor))
            ) {
                return;
            }
            if (gradientMode === "color" && formatName === "backgroundColor") {
                // Two gradients on one element cannot render.
                if (isColorGradient(newColor)) {
                    return;
                }
                // The cleared background must expose the one painted above.
                if (
                    isRemoving &&
                    findUpTo(ancestor.parentElement, closestBlock(ancestor), (n) =>
                        hasColor(n, "backgroundColor")
                    )
                ) {
                    return;
                }
            }
            return false;
        },

        redundant_format_selectors:
            "span:is([style*='color'], [class*='text-'], [class*='bg-']):not([style*='background-image'])",
    };

    setup() {
        this.htmlStyle = getHtmlStyle(document);
    }

    getElementColors(el) {
        const elStyle = getComputedStyle(el);
        const backgroundImage = elStyle.backgroundImage;
        const gradient = backgroundImageCssToParts(backgroundImage).gradient;
        const hasGradient = isColorGradient(gradient);
        const hasTextGradientClass = el.classList.contains("text-gradient");

        const backgroundColor = this.processThrough(
            "background_color_processors",
            elStyle.backgroundColor
        );

        return {
            color:
                hasGradient && hasTextGradientClass ? gradient : normalizeCSSColor(elStyle.color),
            backgroundColor:
                hasGradient && !hasTextGradientClass
                    ? gradient
                    : normalizeCSSColor(backgroundColor),
        };
    }

    /**
     * Shows, through the caret, the color the next typed character will get
     * from the pending color intent of the format plugin.
     */
    updateCaretColor() {
        const intent = this.dependencies.format.getPendingIntents().color;
        let caretColor;
        if (intent?.applyStyle) {
            const color = intent.formatProps?.color;
            caretColor = TEXT_CLASSES_REGEX.test(color)
                ? getCSSVariableValue(color.replace(/^text-/, ""), this.htmlStyle)
                : color;
        } else if (intent) {
            // The color is removed: show the color the next typed character
            // will inherit.
            const { anchorNode } = this.dependencies.selection.getEditableSelection();
            const colorNode = findUpTo(closestElement(anchorNode), closestBlock(anchorNode), (n) =>
                getColorOrClass(n, "color")
            );
            caretColor = colorNode && getComputedStyle(colorNode.parentElement).color;
        }
        if (caretColor) {
            this.editable.style.setProperty("--oe-caret-color", caretColor);
        } else {
            this.editable.style.removeProperty("--oe-caret-color");
        }
    }

    /**
     * Applies a css or class color (fore- or background-) to an element.
     * Replace the color that was already there if any.
     *
     * @param {Element} element
     * @param {string} color hexadecimal or bg-name/text-name class
     * @param {'color'|'backgroundColor'} mode 'color' or 'backgroundColor'
     * @param {Object} params additional parameters
     */
    colorElement(element, color, mode, params = {}) {
        this.processThrough("before_color_element_processors", element);
        const styleMode = mode === "color" ? "color" : "background-color";
        let parts = backgroundImageCssToParts(element.style["background-image"]);

        if (element.matches(COLOR_COMBINATION_SELECTOR)) {
            removePresetGradient(element);
        }

        if (mode === "backgroundColor") {
            if (!color) {
                removeClass(element, "o_cc", ...COLOR_COMBINATION_CLASSES);
            }
            const hasGradient = getComputedStyle(element).backgroundImage.includes("-gradient");
            delete parts.gradient;
            let newBackgroundImage = backgroundImagePartsToCss(parts);
            // we override the bg image if the new bg image is empty, but the previous one is a gradient.
            if (hasGradient && !newBackgroundImage) {
                newBackgroundImage = "";
            }
            if (newBackgroundImage) {
                element.style.backgroundImage = newBackgroundImage;
            } else {
                removeStyle(element, "background-image");
            }
            removeStyle(element, styleMode);
            if (!color && !element.style.backgroundImage) {
                // A `background` shorthand sets every background longhand, so
                // once the color and the image are cleared the rest lingers
                // with the browser's default values.
                const leftovers = [...element.style].filter(
                    (prop) =>
                        prop.startsWith("background-") &&
                        element.style.getPropertyValue(prop) ===
                            DEFAULT_BACKGROUND_STYLE.getPropertyValue(prop)
                );
                removeStyle(element, ...leftovers);
            }
        }

        const isTextGradient = closestElement(element, ".text-gradient");
        const classNamesToRemove = [...element.classList].filter((className) =>
            (mode === "color" ? TEXT_CLASSES_REGEX : BG_CLASSES_REGEX).test(className)
        );
        classNamesToRemove.push("text-gradient");
        removeClass(element, ...classNamesToRemove);
        // If the element or an ancestor has a text gradient, its
        // visible color comes from -webkit-text-fill-color,
        // we need to set it too when applying a color.
        if (
            closestElement(element, ".text-gradient") &&
            mode === "color" &&
            !isColorGradient(color)
        ) {
            element.style.webkitTextFillColor = color;
        } else if (isColorGradient(color) || color === "") {
            removeStyle(element, "-webkit-text-fill-color");
        }
        if (isColorGradient(color)) {
            removeStyle(element, styleMode);
            parts.gradient = color;
            if (mode === "color") {
                removeStyle(element, "background-color");
                element.classList.add("text-gradient");
            } else {
                // When a gradient is applied as background-image, explicitly set
                // background-color: transparent. This overrides o_cc(x) background,
                // allowing gradient with transparency to show the content
                // underneath.
                element.style["background-color"] = "transparent";
            }
            this.applyColorStyle(
                element,
                "background-image",
                backgroundImagePartsToCss(parts),
                params
            );
        } else {
            delete parts.gradient;
            if (isTextGradient && !backgroundImagePartsToCss(parts)) {
                removeStyle(element, "background-image");
            }
            if (color.startsWith("text") || color.startsWith("bg-")) {
                removeStyle(element, styleMode);
                element.classList.add(color);
            } else if (color) {
                this.applyColorStyle(element, styleMode, color, params);
            } else {
                removeStyle(element, styleMode);
            }
        }

        // It was decided that applying a color combination removes any "color"
        // value (custom color, color classes, gradients, ...). Changing any
        // "color", including color combinations, should still not remove the
        // other background layers though (image, video, shape, ...).
        if (color.startsWith("o_cc")) {
            parts = backgroundImageCssToParts(element.style["background-image"]);
            removeClass(element, ...COLOR_COMBINATION_CLASSES);
            element.classList.add("o_cc", color);

            const hasBackgroundColor = !!getComputedStyle(element).backgroundColor;
            const hasGradient = getComputedStyle(element).backgroundImage.includes("-gradient");
            const backgroundImage = element.style["background-image"];
            // Override gradient background image if coming from css rather than inline style.
            if (hasBackgroundColor && hasGradient && !backgroundImage) {
                element.style.backgroundImage = "none";
            }
        }

        this.fixColorCombination(element, color);
    }
    /**
     * There is a limitation with css. The defining a background image and a
     * background gradient is done only by setting one style (background-image).
     * If there is a class (in this case o_cc[1-5]) that defines a gradient, it
     * will be overridden by the background-image property.
     *
     * This function will set the gradient of the o_cc in the background-image
     * so that setting an image in the background-image property will not
     * override the gradient.
     */
    fixColorCombination(element, color) {
        const parts = backgroundImageCssToParts(element.style["background-image"]);
        const hasBackgroundColor =
            element.style["background-color"] ||
            !!element.className.match(/\bbg-/) ||
            parts.gradient;

        if (!hasBackgroundColor && (isColorGradient(color) || color.startsWith("o_cc"))) {
            removeStyle(element, "background-image");
            parts.gradient = backgroundImageCssToParts(
                // Compute the style from o_cc class.
                getComputedStyle(element).backgroundImage
            ).gradient;
            element.style["background-image"] = backgroundImagePartsToCss(parts);
        }
    }

    getColorCombination(el, actionParam) {
        for (const handler of this.getResource("color_combination_providers")) {
            const value = handler(el, actionParam);
            if (value) {
                return value;
            }
        }
    }

    /**
     * @param {Element} element
     * @param {string} mode
     * @param {string} color
     * @param {Object} params additional parameters
     */
    applyColorStyle(element, mode, color, params = {}) {
        if (this.delegateTo("apply_color_style_overrides", element, mode, color, params)) {
            return;
        }
        if (color) {
            element.style[mode] = color;
        } else {
            removeStyle(element, mode);
        }
    }
}

function getColorCombinationFromClass(el) {
    return el.className.match?.(COLOR_COMBINATION_CLASSES_REGEX)?.[0];
}

/**
 * Remove the gradient of the element only if it is the inheritance from the o_cc selector.
 */
function removePresetGradient(element) {
    const oldBackgroundImage = element.style["background-image"];
    const parts = backgroundImageCssToParts(oldBackgroundImage);
    const currentGradient = parts.gradient;
    removeStyle(element, "background-image");
    const styleWithoutGradient = getComputedStyle(element);
    const presetGradient = backgroundImageCssToParts(styleWithoutGradient.backgroundImage).gradient;
    if (presetGradient !== currentGradient) {
        const withGradient = backgroundImagePartsToCss(parts);
        if (withGradient && withGradient !== "none") {
            element.style["background-image"] = withGradient;
        } else {
            removeStyle(element, "background-image");
        }
    } else {
        delete parts.gradient;
        const withoutGradient = backgroundImagePartsToCss(parts);
        if (withoutGradient && withoutGradient !== "none") {
            element.style["background-image"] = withoutGradient;
        } else {
            removeStyle(element, "background-image");
        }
    }
}
