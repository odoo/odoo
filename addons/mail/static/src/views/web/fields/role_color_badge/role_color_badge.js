import { RoleColorPicker } from "@mail/views/web/fields/role_color_badge/role_color_picker";

import { Component, computed, signal, types as t, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/** @typedef {import("@mail/views/web/fields/role_color_badge/role_color_picker").HexCode} HexCode */

/**
 * Widget for the `res.role` color field.
 *
 * Displays a badge that previews the role's assigned color.
 * Clicking the badge opens a color picker, allowing the user to update the color.
 */
export class RoleColorBadge extends Component {
    static template = "mail.RoleColorBadge";

    props = useProps({ ...standardFieldProps, canBeWrittenTo: t.boolean() });

    colorPickerTrigger = signal.ref();
    /** @type {() => HexCode | ""} */
    hexCode = computed(() => {
        const hexDigits = this.props.record.data[this.props.name];
        return hexDigits ? `#${hexDigits}` : "";
    });
    /** @type {() => string} */
    style = computed(() => {
        if (!/^#[A-F0-9]{6}$/i.test(this.hexCode())) {
            return "";
        }
        return `background-color: ${this.hexCode()};`;
    });

    setup() {
        this.colorPicker = usePopover(RoleColorPicker, { withScope: true });
    }

    onClick() {
        if (this.colorPicker.isOpen()) {
            this.colorPicker.close();
            return;
        }
        this.colorPicker.open(this.colorPickerTrigger(), {
            hexCode: this.hexCode,
            applyColor: this.applyColor.bind(this),
        });
    }

    /** @param {HexCode | ""} hexCode "" when the color is reset */
    applyColor(hexCode) {
        const hexDigits = hexCode.slice(1); // remove the # prefix
        this.props.record.update({ [this.props.name]: hexDigits || false });
    }
}

registry.category("fields").add("mail_role_color_badge", {
    component: RoleColorBadge,
    displayName: _t("Role Color Badge"),
    supportedTypes: ["char"],
    /**
     * In `extractProps`, `readonly` simply indicates whether the user can write
     * to the field (based on access rights and read-only status). We store this
     * info in `canBeWrittenTo` because the final `readonly` value also accounts
     * for whether the view is currently in edit mode. This ensures that
     * clicking the badge opens the color picker if the user has sufficient
     * rights, regardless of the view's current mode.
     */
    extractProps: (_fieldInfo, { readonly }) => ({ canBeWrittenTo: !readonly }),
});
