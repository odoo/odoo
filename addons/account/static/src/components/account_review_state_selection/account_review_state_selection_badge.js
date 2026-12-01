import { registry } from "@web/core/registry";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { Component, onWillStart, useProps, t } from "@odoo/owl";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { cookie } from "@web/core/browser/cookie";
import { user } from "@web/core/user";

export class AccountReviewStateSelectionBadge extends Component {
    static template = "account_reports.AccountReviewStateSelectionBadgeField";
    props = useProps({
        ...standardFieldProps,
        decorations: t.object().optional(),
        options: t.object().optional(),
        class: t.string().optional(),
        size: t.string().optional("normal"),
        onChange: t.function().optional(),
    });

    setup() {
        this.selection_map = new Map(this.props.record.fields[this.props.name].selection);

        onWillStart(async () => {
            this.editableOptions = await this.getEditableOptions();
        });
    }

    static components = {
        Dropdown,
        DropdownItem,
    }

    get options() {
        return this.props.record.fields[this.props.name].selection;
    }

    get value() {
        return this.props.record.data[this.props.name];
    }

    get required() {
        return this.props.record.fields[this.props.name].required;
    }

    get display() {
        const value = this.value;
        if (this.selection_map.has(value)) {
            return this.selection_map.get(value);
        }
        return null;
    }

    async getEditableOptions () {
        const editableOptions = []
        if (this.props.readonly || this.props.record.model.useSampleModel || !this.props.record.resId) {
            return editableOptions;
        }

        if (this.props.options[false] === undefined) {
            editableOptions.push(false);
        }
<<<<<<< 36ade4b2b4e7af8d47f3a285f39943404b6a339f
        for (let [key, value] of Object.entries(this.props.options)) {
            if (
                [true, undefined].includes(value.can_edit)
                || (typeof value.can_edit == 'string' && (await Promise.all(
                    value.can_edit.split(",").map(group => user.hasGroup(group))
                )).some(Boolean))
            ) {
                editableOptions.push(key === 'false' ? false : key);
||||||| 9c1aa44d2ed89d6683546f6d76367de21ffb58ba

        if (this.props.record.resId && await user.checkAccessRight(this.props.record.resModel, "write", this.props.record.resId)) {
            for (let [key, value] of Object.entries(this.props.options)) {
                if (
                    [true, undefined].includes(value.can_edit)
                    || (typeof value.can_edit == 'string' && (await Promise.all(
                        value.can_edit.split(",").map(group => user.hasGroup(group))
                    )).some(Boolean))
                ) {
                    editableOptions.push(key === 'false' ? false : key);
                }
=======

        if (!this.props.record.model.useSampleModel && this.props.record.resId && await user.checkAccessRight(this.props.record.resModel, "write", this.props.record.resId)) {
            for (let [key, value] of Object.entries(this.props.options)) {
                if (
                    [true, undefined].includes(value.can_edit)
                    || (typeof value.can_edit == 'string' && (await Promise.all(
                        value.can_edit.split(",").map(group => user.hasGroup(group))
                    )).some(Boolean))
                ) {
                    editableOptions.push(key === 'false' ? false : key);
                }
>>>>>>> 30317b5cec6609b29d0d3511ff13dfbbe051a964
            }
        }

        return editableOptions;
    }

    getIcon(value) {
        return this.props.options[value]?.icon;
    }

    getIconClass(value) {
        const iconClass = this.props.options[value]?.icon_class;
        return iconClass ? `oi ${iconClass}` : "oi";
    }

    getDropdownButtonFill(value) {
        return this.props.options[value]?.fill;
    }

    getDropdownButtonDecoration(value) {
        const decoration = this.props.options[value]?.decoration
        const fill = this.getDropdownButtonFill(value) ? "btn" : "btn-outline";
        if (!decoration || decoration === 'muted') {
            return `${fill}-secondary`
        }
        return `${fill}-${decoration}`
    }

    getDropdownItemDecoration(value, hasIcon = false) {
        const colorScheme = cookie.get("color_scheme");
        const decoration = this.props.options[value]?.decoration;
        const decorationClassName = hasIcon ? "text" : "text-bg";
        if (decoration) {
            if (decoration === "muted") {
                return colorScheme === 'dark' ? `${decorationClassName}-200` : `${decorationClassName}-300`;
            }
            return `${decorationClassName}-${decoration}`;
        }
        return `${decorationClassName}-200`;
    }

    get additionalClassName() {
        const addClasses = [];
        if (this.props.size === 'small' || this.env.config?.viewType === 'list') {
            addClasses.push('o_account_review_state_selection_badge_button_small');
        }
        if (this.props.class) {
            addClasses.push(this.props.class);
        }
        return addClasses.join(' ');
    }

    async onChange(value) {
        await this.props.record.update(
            { [this.props.name]: value },
            { save: true }
        );
        await this.props.onChange?.(value);
        this.env.reload?.()
    }
}

export const accountReviewStateSelectionBadge = {
    supportedTypes: ["selection"],
    component: AccountReviewStateSelectionBadge,
    extractProps: ({ options }, dynamicInfo) => ({ options, readonly: dynamicInfo.readonly }),
}

registry.category("fields").add("account_review_state_selection_badge", accountReviewStateSelectionBadge)
