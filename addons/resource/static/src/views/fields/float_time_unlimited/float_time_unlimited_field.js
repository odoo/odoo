import { registry } from "@web/core/registry";
import { useProps, useEffect, t } from "@odoo/owl";
import { FloatTimeField, floatTimeField, floatTimeFieldProps} from "@web/views/fields/float_time/float_time_field";

/**
 * Extension class to support "Not Limited" type value: an empty value, "Not Limited" or zero is considered as
 * matching any positive value, and is displayed as an empty input with the placeholder. This widget should only
 * be used when the domain correspond to the positive.
 */

export const floatTimeUnlimitedFieldProps = {
    ...floatTimeFieldProps,
    placeholder: t.string().optional(),
};

export class FloatTimeUnlimitedField extends FloatTimeField {
    props = useProps(floatTimeUnlimitedFieldProps);

    setup() {
        super.setup();

        useEffect(() => {
            const el = this.inputFloatTimeRef?.() ||
                (typeof this.numpadDecimalRef === "function" ? this.numpadDecimalRef() : this.numpadDecimalRef?.el);
            if (el && this.props.placeholder) {
                el.placeholder = this.props.placeholder;
            }
        });
    }

    get formattedValue() {
        const val = this.value;
        if (val === 0 || val === false || val === undefined || val === null) {
            return "";
        }
        return super.formattedValue;
    }

    parseValue(value) {
        const trimmed = typeof value === "string" ? value.trim() : "";
        if (trimmed === "" || trimmed.toLowerCase() === "not limited") {
            return 0.0;
        }
        return super.parseValue(value);
    }
}

export const floatTimeUnlimitedField = {
    ...floatTimeField,
    component: FloatTimeUnlimitedField,
    extractProps: ({ attrs, options }) => ({
        ...floatTimeField.extractProps({ attrs, options }),
        placeholder: attrs.placeholder,
    }),
};

registry.category("fields").add("float_time_unlimited", floatTimeUnlimitedField);
