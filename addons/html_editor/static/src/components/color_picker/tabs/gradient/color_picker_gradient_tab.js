import { getCSSVariableValue, getHtmlStyle } from "@html_editor/utils/formatting";
import { Component, onPatched, signal, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import {
    applyOpacityToGradient,
    extractGradientData,
    isColorGradient,
    normalizeCSSColor,
    standardizeGradient,
} from "@web/core/utils/colors";
import { memoize } from "@web/core/utils/functions";
import { GradientPicker } from "../../gradient_picker/gradient_picker";

export const DEFAULT_GRADIENT_COLORS = [
    "linear-gradient(135deg, rgb(255, 204, 51) 0%, rgb(226, 51, 255) 100%)",
    "linear-gradient(135deg, rgb(102, 153, 255) 0%, rgb(255, 51, 102) 100%)",
    "linear-gradient(135deg, rgb(47, 128, 237) 0%, rgb(178, 255, 218) 100%)",
    "linear-gradient(135deg, rgb(203, 94, 238) 0%, rgb(75, 225, 236) 100%)",
    "linear-gradient(135deg, rgb(214, 255, 127) 0%, rgb(0, 179, 204) 100%)",
    "linear-gradient(135deg, rgb(255, 222, 69) 0%, rgb(69, 33, 0) 100%)",
    "linear-gradient(135deg, rgb(222, 222, 222) 0%, rgb(69, 69, 69) 100%)",
    "linear-gradient(135deg, rgb(255, 222, 202) 0%, rgb(202, 115, 69) 100%)",
];

const MAX_USED_GRADIENTS_TO_SHOW = 4;

export class ColorPickerGradientTab extends Component {
    static template = "html_editor.ColorPickerGradientTab";
    static components = { GradientPicker };
    props = useProps({
        applyColor: t.function(),
        onColorClick: t.function(),
        onColorPreview: t.function(),
        onColorPointerOver: t.function(),
        onColorPointerOut: t.function(),
        onFocusin: t.function(),
        onFocusout: t.function(),
        setOnCloseCallback: t.function().optional(),
        setOperationCallbacks: t.function().optional(),
        defaultOpacity: t.number().optional(),
        noTransparency: t.boolean().optional(),
        selectedColor: t.string().optional(),
        currentColorPreview: t.string().optional(),
        currentCustomColor: t.string().optional(),
        getUsedCustomColors: t.function().optional(),
        cssVarColorPrefix: t.string().optional(),
    });

    customGradientButton = signal.ref();
    showGradientPicker = signal(false);

    setup() {
        this.isColorGradient = isColorGradient;
        this.DEFAULT_GRADIENTS_WITH_OPACITY = DEFAULT_GRADIENT_COLORS.map((gradient) =>
            applyOpacityToGradient(gradient, this.props.defaultOpacity)
        );
        let wasOpen = false;
        onPatched(() => {
            const isOpen = this.showGradientPicker();
            if (isOpen && !wasOpen) {
                this.customGradientButton()?.focus();
            }
            wasOpen = isOpen;
        });
        this.allUsedCustomGradients = Array.from(this.props.getUsedCustomColors()).filter(
            (gradient) =>
                isColorGradient(gradient) && !this.DEFAULT_GRADIENTS_WITH_OPACITY.includes(gradient)
        );
    }

    get usedGradients() {
        const { currentCustomColor, currentColorPreview } = this.props;
        const currentSelectedGradient =
            isColorGradient(currentCustomColor) && standardizeGradient(currentCustomColor);
        const previewGradient =
            isColorGradient(currentColorPreview) && standardizeGradient(currentColorPreview);

        const gradients = this.allUsedCustomGradients.filter(
            (gradient) => gradient !== currentSelectedGradient && gradient !== previewGradient
        );
        const additionalGradients = [];
        if (
            currentSelectedGradient &&
            !this.DEFAULT_GRADIENTS_WITH_OPACITY.includes(currentSelectedGradient)
        ) {
            additionalGradients.push(currentSelectedGradient);
        }
        if (previewGradient && previewGradient !== additionalGradients[0]) {
            additionalGradients.push(previewGradient);
        }
        // Keep one slot free for the gradient to be previewed.
        const freeSlot = previewGradient ? 0 : 1;
        const availableSlots = MAX_USED_GRADIENTS_TO_SHOW - additionalGradients.length - freeSlot;
        return [...gradients.slice(0, Math.max(0, availableSlots)), ...additionalGradients];
    }

    getCurrentGradientColor() {
        if (isColorGradient(this.props.currentColorPreview)) {
            return this.props.currentColorPreview;
        }
        if (isColorGradient(this.props.selectedColor)) {
            return this.props.selectedColor;
        }
    }

    getGradientTooltip = memoize((gradient) => {
        // Resolve CSS variables (e.g. theme colors) since extractGradientData only parses literal colors.
        const resolvedGradient = gradient.replace(/var\(--([\w-]+)\)/g, (_, cssVarName) =>
            getCSSVariableValue(this.props.cssVarColorPrefix + cssVarName, getHtmlStyle(document))
        );
        const gradientData = extractGradientData(resolvedGradient);
        if (!gradientData.colors.length) {
            return;
        }
        const { type, angle } = gradientData;
        const colors = gradientData.colors.map((color) => normalizeCSSColor(color.hex)).join(", ");
        if (type === "linear") {
            return _t("Linear gradient %(angle)s°: %(colors)s", { angle, colors });
        }
        if (type === "conic") {
            return _t("Conic gradient %(angle)s°: %(colors)s", { angle, colors });
        }
        return _t("Radial gradient: %(colors)s", { colors });
    });

    toggleGradientPicker() {
        this.showGradientPicker.set(!this.showGradientPicker());
        if (
            !this.showGradientPicker() &&
            this.props.currentColorPreview &&
            this.props.currentColorPreview !== this.props.selectedColor
        ) {
            this.props.applyColor(this.props.currentColorPreview);
        }
    }
}

registry.category("color_picker_tabs").add(
    "html_editor.gradient",
    {
        id: "gradient",
        name: _t("Gradient"),
        component: ColorPickerGradientTab,
    },
    { sequence: 60 }
);
