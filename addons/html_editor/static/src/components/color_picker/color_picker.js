import { CustomColorPicker } from "@html_editor/components/color_picker/custom_color_picker/custom_color_picker";
<<<<<<< d5b6419e5453bf3fa6c7430c50ec1b9953a0ab1d
import { Component, useProps, proxy, signal, t, useListener, computed } from "@odoo/owl";
||||||| 53a4ad5cc9e74f7df72b99691311ab510a72210c
import { Component, useProps, proxy, signal, t, useListener } from "@odoo/owl";
=======
import { Component, providePlugins, useProps, proxy, signal, t, useListener } from "@odoo/owl";
>>>>>>> 3652ecb54b59adf92b2ca16e453791ad815f91ef
import { cookie } from "@web/core/browser/cookie";
import { isMobileOS } from "@web/core/browser/feature_detection";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { getActiveHotkey } from "@web/core/hotkeys/hotkey_utils";
import { useTabsKeyboardNavigation } from "@web/core/navigation/navigation";
import { usePopover } from "@web/core/popover/popover_hook";
import { POSITION_BUS } from "@web/core/position/position_hook";
import { registry } from "@web/core/registry";
import { TextTruncateTooltipPlugin } from "@web/core/tooltip/text_truncate_tooltip_plugin";
import { isCSSColor, isColorGradient, normalizeCSSColor } from "@web/core/utils/colors";
import { useLayoutEffect } from "@web/owl2/utils";

// These colors are already normalized as per normalizeCSSColor in @web/legacy/js/widgets/colorpicker
export const DEFAULT_COLORS = [
    ["#000000", "#424242", "#636363", "#9C9C94", "#CEC6CE", "#EFEFEF", "#F7F7F7", "#FFFFFF"],
    ["#FF0000", "#FF9C00", "#FFFF00", "#00FF00", "#00FFFF", "#0000FF", "#9C00FF", "#FF00FF"],
    ["#F7C6CE", "#FFE7CE", "#FFEFC6", "#D6EFD6", "#CEDEE7", "#CEE7F7", "#D6D6E7", "#E7D6DE"],
    ["#E79C9C", "#FFC69C", "#FFE79C", "#B5D6A5", "#A5C6CE", "#9CC6EF", "#B5A5D6", "#D6A5BD"],
    ["#E76363", "#F7AD6B", "#FFD663", "#94BD7B", "#73A5AD", "#6BADDE", "#8C7BC6", "#C67BA5"],
    ["#CE0000", "#E79439", "#EFC631", "#6BA54A", "#4A7B8C", "#3984C6", "#634AA5", "#A54A7B"],
    ["#9C0000", "#B56308", "#BD9400", "#397B21", "#104A5A", "#085294", "#311873", "#731842"],
    ["#630000", "#7B3900", "#846300", "#295218", "#083139", "#003163", "#21104A", "#4A1031"],
];

export const DEFAULT_GRAYSCALES = {
    solid: ["black", "900", "800", "600", "400", "200", "100", "white"],
};

// These CSS variables are defined in html_editor.
// Using ColorPicker without html_editor installed is extremely unlikely.
export const DEFAULT_THEME_COLOR_VARS = [
    "o-color-1",
    "o-color-2",
    "o-color-3",
    "o-color-4",
    "o-color-5",
];

export class ColorPicker extends Component {
    static template = "html_editor.ColorPicker";
    static components = { CustomColorPicker, Dropdown, DropdownItem };
    props = useProps({
        state: t.object({
            selectedColor: t.string(),
            selectedColorCombination: t.string().optional(),
            getTargetedElements: t.function().optional(),
            defaultTab: t.string(),
            selectedTab: t.string().optional(),
        }),
        getUsedCustomColors: t.function().optional(() => () => []),
        applyColor: t.function(),
        applyColorPreview: t.function().optional(() => () => {}),
        applyColorResetPreview: t.function().optional(() => () => {}),
        setOnCloseCallback: t.function().optional(() => () => {}),
        setOperationCallbacks: t.function().optional(),
        enabledTabs: t.array().optional(["solid", "custom"]),
        colorPrefix: t.string().optional(""),
        cssVarColorPrefix: t.string().optional(""),
        defaultOpacity: t.number().optional(100),
        grayscales: t.object().optional(),
        noTransparency: t.boolean().optional(),
        close: t.function().optional(() => () => {}),
        className: t.string().optional(),
        useDefaultThemeColors: t.boolean().optional(true),
        onEscape: t.function().optional(() => () => {}),
    });
    rootRef = signal.ref();
    tabListRef = signal.ref();
    defaultColorSet = computed(() => this.getDefaultColorSet());

    setup() {
        providePlugins([TextTruncateTooltipPlugin], { rootRef: this.rootRef });
        this.tabs = registry
            .category("color_picker_tabs")
            .getAll()
            .filter((tab) => this.props.enabledTabs.includes(tab.id));

        this.DEFAULT_COLORS = DEFAULT_COLORS;
        this.grayscales = Object.assign({}, DEFAULT_GRAYSCALES, this.props.grayscales);
        this.DEFAULT_THEME_COLOR_VARS = this.props.useDefaultThemeColors
            ? DEFAULT_THEME_COLOR_VARS
            : [];
        useTabsKeyboardNavigation({
            ref: this.tabListRef,
            isTabActive: (el) => el.classList.contains(`${this.state.activeTab}-tab`),
        });
        this.defaultColor = this.props.state.selectedColor;
        this.focusedBtn = null;
        this.onApplyCallback = () => {};
        this.onPreviewRevertCallback = () => {};
        this.getPreviewColor = () => {};
        this.isMobileOS = isMobileOS();

        this.state = proxy({
            activeTab: this.props.state.selectedTab || this.getDefaultTab(),
            currentCustomColor: this.props.state.selectedColor,
            currentColorPreview: undefined,
            isHoverPreviewActive: false,
        });
        this.usedCustomColors = this.props.getUsedCustomColors();
        useLayoutEffect(
            () => {
                // Recompute the positioning of the popover if any.
                this.env[POSITION_BUS]?.trigger("update");
            },
            () => [this.state.activeTab]
        );
        const documents = [
            window.top,
            ...Array.from(window.top.frames).filter((frame) => {
                try {
                    const document = frame.document;
                    return !!document;
                } catch {
                    // We cannot access the document (cross origin).
                    return false;
                }
            }),
        ].map((w) => w.document);
        for (const doc of documents) {
            useListener(doc, "keydown", this.onKeyDown.bind(this), {
                capture: true,
            });
        }
    }

    getDefaultTab() {
        if (this.props.enabledTabs.includes(this.props.state.defaultTab)) {
            return this.props.state.defaultTab;
        }
        return this.props.enabledTabs[0];
    }

    get selectedColor() {
        return this.props.state.selectedColor;
    }

    get isDarkTheme() {
        return cookie.get("color_scheme") === "dark";
    }

    setTab(tab) {
        this.state.activeTab = tab;
        // Reset the preview revert callback, as it is tab-specific.
        this.setOperationCallbacks({ onPreviewRevertCallback: () => {} });
        this.applyColorResetPreview();
    }

    processColorFromEvent(ev) {
        const target = this.getTarget(ev);
        let color = target.dataset.color || "";
        if (color && isColorCombination(color)) {
            return color;
        }
        if (color && !isCSSColor(color) && !isColorGradient(color)) {
            color = this.props.colorPrefix + color;
        }
        return color;
    }
    /**
     * @param {Object} cbs - callbacks
     * @param {Function} cbs.onApplyCallback
     * @param {Function} cbs.onPreviewRevertCallback
     */
    setOperationCallbacks(cbs) {
        if (cbs.onApplyCallback) {
            this.onApplyCallback = cbs.onApplyCallback;
        }
        if (cbs.onPreviewRevertCallback) {
            this.onPreviewRevertCallback = cbs.onPreviewRevertCallback;
        }
        if (cbs.getPreviewColor) {
            this.getPreviewColor = cbs.getPreviewColor;
        }
    }

    applyColor(color) {
        this.state.currentCustomColor = color;
        this.props.applyColor(color);
        this.onApplyCallback();
    }

    onColorApply(ev) {
        if (!this.isColorButton(this.getTarget(ev))) {
            return;
        }
        const color = this.processColorFromEvent(ev);
        this.applyColor(color);
        this.props.close();
    }

    applyColorResetPreview() {
        this.state.isHoverPreviewActive = false;
        this.props.applyColorResetPreview();
        this.state.currentColorPreview = undefined;
        this.onPreviewRevertCallback();
    }

    onColorPreview(ev) {
        const color = ev.hex || ev.gradient || this.processColorFromEvent(ev);
        this.props.applyColorPreview(color);
        this.state.currentColorPreview = this.getPreviewColor();
    }

    onColorHover(ev) {
        const target = this.getTarget(ev);
        if (!this.isColorButton(target) || target.contains(ev.relatedTarget)) {
            return;
        }
        this.state.isHoverPreviewActive = true;
        this.onColorPreview(ev);
    }

    onColorHoverOut(ev) {
        const target = this.getTarget(ev);
        if (!this.isColorButton(target) || target.contains(ev.relatedTarget)) {
            return;
        }
        this.applyColorResetPreview();
    }
    getTarget(ev) {
        const target = ev.target.closest(`[data-color]`);
        return this.rootRef()?.contains(target) ? target : ev.target;
    }

    onColorFocusin(ev) {
        // In the editor color picker, the preview and reset reapply the
        // selection, which can remove the focus from the current button (if the
        // node is recreated). We need to force the focus and break the infinite
        // loop that it could trigger.
        if (this.focusedBtn === ev.target) {
            this.focusedBtn = null;
            return;
        }
        this.focusedBtn = ev.target;
        this.onColorHover(ev);
        if (document.activeElement !== ev.target) {
            // The focus was lost during revert. Reset it where it should be.
            ev.target.focus();
        }
    }

    onColorFocusout(ev) {
        if (!ev.relatedTarget || !this.isColorButton(ev.relatedTarget)) {
            // Do not trigger a revert if we are in the focus loop (i.e. focus
            // a button > selection is reset > focusout). Otherwise, the
            // relatedTarget should always be one of the colorpicker's buttons.
            return;
        }
        const activeEl = document.activeElement;
        this.applyColorResetPreview();
        if (document.activeElement !== activeEl) {
            // The focus was lost during revert. Reset it where it should be.
            ev.relatedTarget.focus();
        }
    }

    getDefaultColorSet() {
        const colorToMatch =
            this.state.currentColorPreview || this.state.isHoverPreviewActive
                ? this.state.currentCustomColor
                : this.props.state.selectedColor;
        if (!colorToMatch) {
            return;
        }
        let defaultColors = this.props.enabledTabs.includes("solid")
            ? this.DEFAULT_THEME_COLOR_VARS
            : [];
        for (const grayscale of Object.values(this.grayscales)) {
            defaultColors = defaultColors.concat(grayscale);
        }

        const targetedElement =
            this.props.state.getTargetedElements?.()[0] || document.documentElement;
        const selectedColor = colorToMatch.toUpperCase();
        const htmlStyle =
            targetedElement.ownerDocument.defaultView.getComputedStyle(targetedElement);

        for (const color of defaultColors) {
            const cssVar = normalizeCSSColor(htmlStyle.getPropertyValue(`--${color}`).trim());
            if (cssVar?.toUpperCase() === selectedColor) {
                return color;
            }
        }

        return false;
    }

    colorPickerNavigation(ev) {
        const { target, key } = ev;
        if (!target.classList.contains("o_color_button")) {
            return;
        }
        if (!["ArrowRight", "ArrowLeft", "ArrowUp", "ArrowDown"].includes(key)) {
            return;
        }

        let targetBtn;
        if (key === "ArrowRight") {
            targetBtn = target.nextElementSibling;
        } else if (key === "ArrowLeft") {
            targetBtn = target.previousElementSibling;
        } else if (key === "ArrowUp" || key === "ArrowDown") {
            const buttonIndex = [...target.parentElement.children].indexOf(target);
            const nbColumns = getComputedStyle(target).getPropertyValue(
                "--o-color-picker-grid-columns"
            );
            targetBtn =
                target.parentElement.children[
                    buttonIndex + (key === "ArrowUp" ? -1 : 1) * nbColumns
                ];
            if (!targetBtn) {
                const row =
                    key === "ArrowUp"
                        ? target.parentElement.previousElementSibling
                        : target.parentElement.nextElementSibling;
                if (row?.matches(".o_color_section, .o_colorpicker_section")) {
                    targetBtn = row.children[buttonIndex];
                }
            }
        }
        if (targetBtn && targetBtn.classList.contains("o_color_button")) {
            targetBtn.focus();
        }
    }

    onMouseEnter(ev) {
        const previousTarget = ev.relatedTarget;
        const parentIframe = previousTarget?.ownerDocument?.defaultView?.frameElement;
        const mouseEnteredFromWithinPicker =
            this.rootRef()?.contains(previousTarget) || this.rootRef()?.contains(parentIframe);
        // Re-apply the current preview only when the mouse genuinely
        // re-enters the picker from outside. Moving between internal
        // boundaries (like iframe inputs) should not reset previews.
        if (this.state.currentColorPreview && !mouseEnteredFromWithinPicker) {
            // Sometimes the previews can be reverted outside of the color
            // picker, for example, if a user hovers any of the previewable
            // options in html builder. So here we reset the preview and apply
            // it again, in order to have the correct preview
            this.applyColorResetPreview();
            this.props.applyColorPreview(this.state.currentColorPreview);
        }
    }

    isColorButton(targetEl) {
        return targetEl.tagName === "BUTTON" && !targetEl.matches(".o_colorpicker_ignore");
    }

    /**
     * Removes the close callback on Escape, so that a preview is cancelled with
     * escape instead of being applied.
     *
     * @param {KeydownEvent} ev
     */
    onKeyDown(ev) {
        const hotkey = getActiveHotkey(ev);
        if (hotkey === "escape") {
            this.props.setOnCloseCallback?.(() => {
                this.props.onEscape();
                return hotkey;
            });
        }
    }
}

/**
 * @param {() => HTMLElement | null} ref Owl 3 signal ref to the toggler element
 */
export function useColorPicker(ref, props, options = {}) {
    // Callback to be overridden by child components (e.g. custom color picker).
    let onCloseCallback = () => {};
    const setOnCloseCallback = (cb) => {
        onCloseCallback = cb;
    };
    props.setOnCloseCallback = setOnCloseCallback;
    if (options.onClose) {
        const onClose = options.onClose;
        options.onClose = () => {
            const res = onCloseCallback();
            onCloseCallback = () => {};
            onClose(res);
        };
    }

    options.withScope = true;
    const colorPicker = usePopover(ColorPicker, options);

    function onClick() {
        if (colorPicker.isOpen) {
            colorPicker.close();
        } else {
            colorPicker.open(ref(), props);
            options.onOpen?.();
        }
    }

    useListener(ref, "click", onClick);

    return colorPicker;
}

/**
 * Checks if a given string is a color combination.
 *
 * @param {string} color
 * @returns {boolean}
 */
function isColorCombination(color) {
    return color.startsWith("o_cc");
}
