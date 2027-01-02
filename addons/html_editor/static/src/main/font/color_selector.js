import {
    DEFAULT_COLORS,
    DEFAULT_THEME_COLOR_VARS,
    useColorPicker,
} from "@html_editor/components/color_picker/color_picker";
import { useDropdownAutoVisibility, usePopupAriaLink } from "@html_editor/toolbar_dropdown_hook";
import { getCSSVariableValue, getHtmlStyle } from "@html_editor/utils/formatting";
import { hasTouch } from "@web/core/browser/feature_detection";
import { Component, useProps, proxy, signal, t, useEffect } from "@odoo/owl";
import { isColorGradient } from "@web/core/utils/colors";

export class ColorSelector extends Component {
    static template = "html_editor.ColorSelector";
    props = useProps({
        // from toolbarButtonProps
        title: t.or([t.string(), t.function()]),
        getSelection: t.function(),
        isDisabled: t.boolean(),
        mode: t.string(),
        type: t.string(),
        customIcon: t.string().optional(),
        getSelectedColors: t.function(),
        applyColor: t.function(),
        applyColorPreview: t.function(),
        applyColorResetPreview: t.function(),
        getUsedCustomColors: t.function(),
        getTargetedElements: t.function(),
        colorPrefix: t.string(),
        enabledTabs: t.array().optional(["solid", "gradient", "custom"]),
        cssVarColorPrefix: t.string().optional(""),
        onOpen: t.function().optional(),
        onClose: t.function(),
        useDefaultThemeColors: t.boolean().optional(true),
    });

    colorSelectorBtn = signal.ref();

    setup() {
        this.state = proxy({});
        this.colorSelectorState = proxy({ isOpen: false });
        const htmlStyle = getHtmlStyle(document);
        const defaultThemeColors = DEFAULT_THEME_COLOR_VARS.map((color) =>
            getCSSVariableValue(color, htmlStyle)
        );
        this.solidColors = [
            ...DEFAULT_COLORS.flat(),
            ...defaultThemeColors,
            getCSSVariableValue("body-color", htmlStyle), // Default applied color
            "#00000000", //Default Background color
        ];
        useEffect(() => {
            const selectedColors = this.props.getSelectedColors();
            this.state.selectedColor = selectedColors[this.props.mode];
            this.state.defaultTab = "solid";
            this.state.selectedTab = this.getCorrespondingColorTab(selectedColors[this.props.mode]);
            this.state.getTargetedElements = this.props.getTargetedElements;
        });

        const colorPickerRef = signal.ref();
        this.colorPicker = useColorPicker(
            this.colorSelectorBtn,
            {
                state: this.state,
                applyColor: this.props.applyColor,
                applyColorPreview: this.props.applyColorPreview,
                applyColorResetPreview: this.props.applyColorResetPreview,
                getUsedCustomColors: this.props.getUsedCustomColors,
                colorPrefix: this.props.colorPrefix,
                enabledTabs: this.props.enabledTabs,
                cssVarColorPrefix: this.props.cssVarColorPrefix,
                useDefaultThemeColors: this.props.useDefaultThemeColors,
                onEscape: () => this.colorSelectorBtn()?.focus(),
            },
            {
                onClose: (...args) => {
                    this.props.applyColorResetPreview();
                    this.props.onClose(...args);
                    this.colorSelectorState.isOpen = false;
                },
                onOpen: () => {
                    this.colorSelectorState.isOpen = true;
                    this.props.onOpen?.();
                },
                ref: colorPickerRef,
                role: "dialog",
                useBottomSheet: this.env.services.ui.isSmall && hasTouch(),
                withUnfocus: true,
                fitOnResize: true,
            }
        );
        useDropdownAutoVisibility(this.env.overlayState, colorPickerRef);
        this.colorPickerId = usePopupAriaLink(
            this.colorSelectorBtn,
            colorPickerRef,
            "o-we-color-picker-"
        );
    }

    getCorrespondingColorTab(color) {
        if (!color || this.solidColors.includes(color.toUpperCase())) {
            return "solid";
        } else if (isColorGradient(color)) {
            return "gradient";
        } else {
            return "custom";
        }
    }

    getSelectedColorStyle() {
        if (isColorGradient(this.state.selectedColor)) {
            return `border-bottom: 2px solid transparent; border-image: ${this.state.selectedColor}; border-image-slice: 1`;
        }
        return `border-bottom: 2px solid ${
            this.state.selectedColor || this.props.getDefaultColor?.()
        }`;
    }
}
