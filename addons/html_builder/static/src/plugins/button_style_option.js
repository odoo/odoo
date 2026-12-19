import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { useDomState } from "@html_builder/core/utils";
import { BuilderColorPicker } from "@html_builder/core/building_blocks/builder_colorpicker";
import { BuilderSelect } from "@html_builder/core/building_blocks/builder_select";
import { BuilderSelectItem } from "@html_builder/core/building_blocks/builder_select_item";
import { BuilderNumberInput } from "@html_builder/core/building_blocks/builder_number_input";
import { BuilderAction } from "@html_builder/core/builder_action";
import { StyleAction, withoutTransition } from "@html_builder/core/core_builder_action_plugin";
import { HighlightThemeRowPlugin } from "@html_builder/sidebar/highlight_theme_row_plugin";
import { Plugin } from "@html_editor/plugin";
import { getColorOrClass } from "@html_editor/utils/color";
import { getCSSVariableValue } from "@html_editor/utils/formatting";
import { usePlugin } from "@odoo/owl";
import { registry } from "@web/core/registry";
import {
    convertCSSColorToRgba,
    convertRgbaToCSSColor,
    getContrastingColor,
    mixCssColors,
    normalizeCSSColor,
} from "@web/core/utils/colors";
import { BorderConfigurator } from "@html_builder/plugins/border_configurator_option";
import {
    BUTTON_SHAPES,
    BUTTON_SIZES,
    BUTTON_TYPES,
    computeButtonClasses,
    getButtonShape,
    getButtonSize,
    getButtonType,
} from "@html_editor/utils/button_style";

const CUSTOM_BG_MIX_AMOUNT = 0.15;

function updateCustomHoverColors(el) {
    el.style.removeProperty("--o-btn-custom-hover-bg");
    el.style.removeProperty("--o-btn-outline-custom-hover-color");
    // Theme fills are classes: their hover colors come from the stylesheet.
    const bgColor = el.style.backgroundColor;
    const rgba = convertCSSColorToRgba(bgColor);
    if (!rgba?.opacity) {
        return;
    }
    const contrastingColor = getContrastingColor(bgColor);
    if (getButtonShape(el).startsWith("outline")) {
        el.style.setProperty("--o-btn-outline-custom-hover-color", contrastingColor);
        return;
    }
    const shadeOrTintColor = contrastingColor === "#FFFFFF" ? "#000000" : "#FFFFFF";
    const { red, green, blue } = convertCSSColorToRgba(
        mixCssColors(shadeOrTintColor, bgColor, CUSTOM_BG_MIX_AMOUNT)
    );
    el.style.setProperty(
        "--o-btn-custom-hover-bg",
        convertRgbaToCSSColor(red, green, blue, rgba.opacity)
    );
}

/**
 * The computed colors of outline and hovered buttons are not their colors.
 */
function getButtonColor(el, mode) {
    const color = getColorOrClass(el, mode);
    if (color?.type === "class") {
        return getCSSVariableValue(
            color.value.replace(/^(text|bg)-/, ""),
            el.ownerDocument.defaultView.getComputedStyle(el)
        );
    }
    return color && normalizeCSSColor(color.value);
}

export class ButtonStyleOptionPlugin extends Plugin {
    static id = "buttonStyleOption";
    resources = {
        builder_actions: { ButtonStyleAction, ButtonFillColorAction, ButtonColorAction },
    };
}

export class ButtonStyleOption extends BaseOptionComponent {
    static id = "button_style_option";
    static template = "html_builder.ButtonStyleOption";
    static components = {
        BuilderColorPicker,
        BuilderSelect,
        BuilderSelectItem,
        BuilderNumberInput,
        BorderConfigurator,
    };
    static dependencies = ["domObserver"];

    buttonSizesData = BUTTON_SIZES;
    buttonShapesData = BUTTON_SHAPES;
    buttonTypesData = BUTTON_TYPES;

    setup() {
        super.setup();
        this.highlightThemeRow = usePlugin(HighlightThemeRowPlugin);
        this.state = useDomState(async (el) => {
            const currentButtonType = getButtonType(el);
            const buttonStyles = await this.getButtonStyles(el);
            const hasAlpha = this.getHasAlpha(buttonStyles);
            const state = {
                buttonStyles,
                buttonCombinationClass: this.findColorCombination(el),
                currentButtonType,
                currentButtonTypeData: this.buttonTypesData.find(
                    (btn) => btn.type == currentButtonType
                ),
                hasAlpha,
            };
            return state;
        });
    }

    getEditAction(buttonType) {
        if (!this.highlightThemeRow.openThemeTab) {
            return;
        }
        return {
            onClick: () =>
                this.highlightThemeRow.openThemeOption({
                    presetId: parseInt(this.state.buttonCombinationClass.replace("o_cc", "")),
                    targetRowId: `btn-${buttonType}`,
                }),
        };
    }

    async getButtonStyles(el) {
        // Button variant styles depend on user-customized theme settings
        // and on where the builder is running (website or mass mailing). The
        // cleanest approach to generate a preview is to add a temporary button
        // to the DOM and copy its computed styles. See commit message for more.
        const buttonVariants = {
            primary: "btn-primary",
            secondary: "btn-secondary",
        };
        const propertiesToCopy = [
            "background-color",
            "background-image",
            "border",
            "color",
            "font-family",
            "font-weight",
            "text-transform",
        ];
        const styles = {
            primary: "",
            secondary: "",
            custom: "",
        };

        function copyStyle(styleFrom, styleTo) {
            const hasBorder = parseFloat(styleFrom.getPropertyValue("border-width")) > 0;
            for (const style of propertiesToCopy) {
                if (style === "border" && !hasBorder) {
                    // We do not copy the "border" property if border-width is 0
                    // However, we change the border width to ensure visual consistency in preview
                    styles[styleTo] += "border-width: 0px !important;";
                    continue;
                }
                const value = styleFrom.getPropertyValue(style);
                if (value) {
                    styles[styleTo] += `${style}: ${value};`;
                }
            }
        }

        const iframeDocument = el.ownerDocument;
        for (const [variantName, variantClass] of Object.entries(buttonVariants)) {
            const tempButtonEl = iframeDocument.createElement("a");
            tempButtonEl.className = `btn ${variantClass}`;
            this.dependencies.domObserver.ignore(() =>
                el.insertAdjacentElement("afterend", tempButtonEl)
            );
            const computedStyle = getComputedStyle(tempButtonEl);
            copyStyle(computedStyle, variantName);
            this.dependencies.domObserver.ignore(() => tempButtonEl.remove());
        }

        // The style for btn-custom is always a copy of the current button style.
        // This way, if a custom button is currently in use, the customization is
        // correctly represented in the button preview. Otherwise, the custom
        // button style represents the style that the button would adopt once
        // the customization begins. The button is cloned to prevent copying its
        // hovered style.
        const tempButtonEl = el.cloneNode(true);
        this.dependencies.domObserver.ignore(() =>
            el.insertAdjacentElement("afterend", tempButtonEl)
        );
        const computedStyle = getComputedStyle(tempButtonEl);
        copyStyle(computedStyle, "custom");
        this.dependencies.domObserver.ignore(() => tempButtonEl.remove());

        return styles;
    }

    getHasAlpha(styles) {
        // Check for rgba or hsla with alpha < 1
        const hasAlpha = {};
        for (const [variant, styleStr] of Object.entries(styles)) {
            const rgbaMatch = styleStr.match(/background-color: rgba\([^)]+,\s*([0-9.]+)\)/);
            const hslaMatch = styleStr.match(/background-color: hsla\([^)]+,\s*([0-9.]+)\)/);
            const alpha = rgbaMatch
                ? parseFloat(rgbaMatch[1])
                : hslaMatch
                ? parseFloat(hslaMatch[1])
                : 1;
            hasAlpha[variant] = alpha < 1;
        }
        return hasAlpha;
    }

    findColorCombination(el) {
        // Crawl the DOM upwards until a cc class is found, otherwise return cc1
        const ccClasses = ["o_cc1", "o_cc2", "o_cc3", "o_cc4", "o_cc5"];
        const ccSelector = ccClasses.map((cls) => `.${cls}`).join(",");
        const ccElement = el.closest(ccSelector);
        if (!ccElement) {
            return ccClasses[0];
        }
        const matchedClass = ccClasses.find((cls) => ccElement.classList?.contains(cls));
        return matchedClass;
    }
}

export class ButtonStyleAction extends BuilderAction {
    static id = "buttonStyleAction";

    apply({ editingElement, params, value }) {
        const mode = params.mainParam;
        if (mode === "type" && value !== getButtonType(editingElement)) {
            this.applyDefaultInlineStyle(editingElement, value);
        }

        const wasOutline = getButtonShape(editingElement).startsWith("outline");
        editingElement.className = computeButtonClasses(editingElement, {
            type: mode === "type" ? value : getButtonType(editingElement),
            size: mode === "size" ? value : getButtonSize(editingElement),
            shape: mode === "shape" ? value : getButtonShape(editingElement),
        });
        if (mode === "shape" && getButtonType(editingElement) === "custom") {
            const { style } = editingElement;
            if (
                wasOutline &&
                !value.startsWith("outline") &&
                style.backgroundColor &&
                style.color === style.backgroundColor
            ) {
                style.color = getContrastingColor(style.backgroundColor);
            }
            updateCustomHoverColors(editingElement);
        }
    }

    applyDefaultInlineStyle(el, currentType) {
        const styleProps = ["color", "backgroundColor", "backgroundImage", "border"];
        if (currentType === "custom") {
            withoutTransition(el, () => {
                const computedStyle = el.ownerDocument.defaultView.getComputedStyle(el);
                const isOutline = getButtonShape(el).startsWith("outline");
                for (const prop of styleProps) {
                    if (computedStyle[prop] !== "none") {
                        el.style[prop] = computedStyle[prop];
                    }
                }
                if (computedStyle.borderStyle === "none") {
                    el.style.borderStyle = "solid";
                }
                if (isOutline) {
                    el.style.backgroundColor = el.style.color;
                }
                updateCustomHoverColors(el);
            });
        } else {
            for (const prop of styleProps) {
                el.style[prop] = "";
            }
            el.style.removeProperty("--o-btn-custom-hover-bg");
            el.style.removeProperty("--o-btn-outline-custom-hover-color");
        }
    }

    getValue({ editingElement, params }) {
        const mode = params.mainParam;
        switch (mode) {
            case "type":
                return getButtonType(editingElement);
            case "size":
                return getButtonSize(editingElement);
            case "shape":
                return getButtonShape(editingElement);
        }
    }

    isApplied({ editingElement, params, value }) {
        return this.getValue({ editingElement, params }) === value;
    }
}

export class ButtonFillColorAction extends StyleAction {
    static id = "buttonFillColorAction";
    static dependencies = ["color"];
    apply({ editingElement: el }) {
        super.apply(...arguments);
        updateCustomHoverColors(el);
    }

    getValue(context) {
        return getButtonColor(context.editingElement, "backgroundColor") || super.getValue(context);
    }
}

export class ButtonColorAction extends StyleAction {
    static id = "buttonColorAction";
    getValue(context) {
        return getButtonColor(context.editingElement, "color") || super.getValue(context);
    }
}

registry.category("builder-plugins").add(ButtonStyleOptionPlugin.id, ButtonStyleOptionPlugin);
registry.category("builder-options").add(ButtonStyleOption.id, ButtonStyleOption);
