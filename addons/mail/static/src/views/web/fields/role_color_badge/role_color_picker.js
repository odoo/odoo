import { RoleColorPreview } from "@mail/views/web/fields/role_color_badge/role_color_preview";

import { ColorPicker } from "@html_editor/components/color_picker/color_picker";
import { getCSSVariableValue, getHtmlStyle } from "@html_editor/utils/formatting";

import { Component, computed, signal, types as t, useProps } from "@odoo/owl";

import { isCSSColor, normalizeCSSColor } from "@web/core/utils/colors";

/**
 * Hexadecimal representation of an RGB color.
 * It consists of a '#' followed by 6 hexadecimal digits.
 * @typedef {`#${string}`} HexCode
 */

/**
 * @param {string} color either a CSS color (e.g. "#FF0000"), the name of a
 * CSS variable holding one (e.g. "900" for the grayscale buttons), or "".
 * @returns {HexCode | ""}
 */
function toHexCode(color) {
    if (!color) {
        return "";
    }
    if (!isCSSColor(color)) {
        color = getCSSVariableValue(color, getHtmlStyle(document));
    }
    const hexCode = normalizeCSSColor(color);
    return /^#[A-F0-9]{6}$/i.test(hexCode) ? hexCode : "";
}

/**
 * Color picker for a role, with a preview of what the current user's name would
 * look like in the hovered color.
 */
export class RoleColorPicker extends Component {
    static template = "mail.RoleColorPicker";
    static components = { ColorPicker, RoleColorPreview };

    props = useProps({
        hexCode: t.signal(t.string()),
        /** Called with a hex code, or "" when the color is reset. */
        applyColor: t.function(),
        close: t.function(),
    });

    colorPickerState = { selectedColor: this.props.hexCode(), defaultTab: "solid" };
    /** `null` when no color is hovered, "" when hovering the reset button. */
    hoveredColor = signal(null);
    previewHexCode = computed(() => this.hoveredColor() ?? this.props.hexCode());

    /** @param {string} color "" when the color is reset */
    applyColor(color) {
        const hexCode = toHexCode(color);
        if (color && !hexCode) {
            // not a valid color: ignore it rather than reset the role's color
            return;
        }
        this.props.applyColor(hexCode);
    }

    /** @param {string} color "" when hovering the reset button */
    onColorPreview(color) {
        const hexCode = toHexCode(color);
        // not a valid color: keep the role's color rather than preview a reset
        this.hoveredColor.set(color && !hexCode ? null : hexCode);
    }

    onColorResetPreview() {
        this.hoveredColor.set(null);
    }
}
