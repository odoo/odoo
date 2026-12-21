import { Component, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { SelectMenu } from "@web/core/select_menu/select_menu";
import { getFieldDomain } from "@web/model/relational_model/utils";
import { useSpecialData } from "@web/views/fields/relational_utils";
import { hasTouch } from "@web/core/browser/feature_detection";
import { standardFieldProps } from "../standard_field_props";
import { ConnectionLostError } from "@web/core/network/rpc";

export const selectionFieldProps = {
    ...standardFieldProps,
    placeholder: t.string().optional(),
    required: t.boolean().optional(),
    domain: t.or([t.array(), t.function()]).optional(),
    selectionField: t.string().optional(),
};

export class SelectionField extends Component {
    static components = {
        SelectMenu,
    };
    static template = "web.SelectionField";
    props = useProps(selectionFieldProps);

    setup() {
        this.type = this.props.record.fields[this.props.name].type;
        if (this.type === "many2one") {
            this.specialData = useSpecialData((orm, props) => {
                const { relation } = props.record.fields[props.name];
                const domain = getFieldDomain(props.record, props.name, props.domain);
                return orm.call(relation, "name_search", ["", domain]).catch((error) => {
                    if (error instanceof ConnectionLostError) {
                        if (this.props.record.data[this.props.name]) {
                            return [Object.values(this.props.record.data[this.props.name])];
                        }
                        return [];
                    }
                    throw error;
                });
            });
        }
    }

    get choices() {
        const choices = this.options.map(([value, label]) => ({ value, label }));

        // For selection fields, if the current value is not in the options list,
        // add it as a temporary choice so it can be displayed in the SelectMenu.
        // Mark it as disabled so it appears in dropdown but cannot be selected.
        if (this.type === "selection") {
            const currentValue = this.value;
            if (currentValue !== false && !choices.some((c) => c.value === currentValue)) {
                // Add the unknown value as a disabled choice
                choices.unshift({
                    value: currentValue,
                    label: String(currentValue),
                    enabled: false, // Appears grayed out and cannot be selected
                });
            }
        }

        return choices;
    }
    get isBottomSheet() {
        return hasTouch();
    }
    get options() {
        switch (this.type) {
            case "many2one":
                return [...this.specialData.data];
            case "selection":
                if (this.props.selectionField) {
                    return this.props.record.data[this.props.selectionField] || [];
                }
                return this.props.record.fields[this.props.name].selection.filter(
                    (option) => option[1] !== ""
                );
            default:
                return [];
        }
    }
    get string() {
        switch (this.type) {
            case "many2one":
                return this.props.record.data[this.props.name]
                    ? this.props.record.data[this.props.name].display_name
                    : "";
            case "selection": {
                const value = this.props.record.data[this.props.name];
                return value !== false
                    ? this.options.find((o) => o[0] === value)?.[1] ?? value
                    : "";
            }
            default:
                return "";
        }
    }
    get value() {
        const rawValue = this.props.record.data[this.props.name];
        return this.type === "many2one" && rawValue ? rawValue.id : rawValue;
    }

    stringify(value) {
        return JSON.stringify(value);
    }

    onChange(value) {
        switch (this.type) {
            case "many2one":
                if (value === null) {
                    this.props.record.update({ [this.props.name]: false });
                } else {
                    const option = this.options.find((option) => option[0] === value);
                    this.props.record.update({
                        [this.props.name]: { id: option[0], display_name: option[1] },
                    });
                }
                break;
            case "selection":
                this.props.record.update({ [this.props.name]: value ?? false });
                break;
        }
    }
}

export const selectionField = {
    component: SelectionField,
    displayName: _t("Selection"),
    supportedOptions: [
        {
            label: _t("Dynamic Placeholder"),
            name: "placeholder_field",
            type: "field",
            availableTypes: ["char"],
        },
        {
            label: _t("Options Field"),
            name: "selection_field",
            type: "field",
            availableTypes: ["json"],
            help: _t("Field holding the list of [value, label] options, instead of the field's own selection."),
        },
    ],
    supportedTypes: ["many2one", "selection"],
    isEmpty: (record, fieldName) => record.data[fieldName] === false,
    extractProps({ viewType, placeholder, options }, dynamicInfo) {
        const props = {
            placeholder,
            required: dynamicInfo.required,
            domain: dynamicInfo.domain,
            selectionField: options.selection_field,
        };
        if (viewType === "card") {
            props.readonly = dynamicInfo.readonly;
        }
        return props;
    },
};

registry.category("fields").add("selection", selectionField);
