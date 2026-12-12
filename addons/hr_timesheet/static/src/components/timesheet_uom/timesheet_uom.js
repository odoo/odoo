import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { FloatFactorField } from "@web/views/fields/float_factor/float_factor_field";
import { FloatToggleField } from "@web/views/fields/float_toggle/float_toggle_field";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { getTimesheetWidget } from "@hr_timesheet/utils/timesheet_uom";
import { formatFloat } from "@web/views/fields/formatters";

import { Component, t, useProps } from "@odoo/owl";

class TimesheetFloatToggleField extends FloatToggleField {
    get formattedValue() {
        const value = this.props.record.data[this.props.name] * this.factor;
        const rounded = Math.round(value * 2) / 2;
        return formatFloat(rounded, { digits: [0, 1], trailingZeros: false });
    }
}

export class TimesheetUOM extends Component {
    static template = "hr_timesheet.TimesheetUOM";

    // Make 'record' optional since this component can be called elsewhere and doesn't
    // use it.
    props = useProps({
        ...standardFieldProps,
        record: standardFieldProps.record.optional(),
        withLabel: t.boolean().optional(),
    });

    get timesheetWidget() {
        return getTimesheetWidget();
    }

    /** @returns {boolean}  */
    get showLabel() {
        const useDaysAsUnit = this.timesheetWidget === "float_toggle";
        return this.props.withLabel && useDaysAsUnit;
    }

    /**
     * @param {string} fieldName
     */
    getTimesheetComponent(fieldName) {
        if (fieldName === "float_toggle") {
            return TimesheetFloatToggleField;
        }
        return registry.category("fields").get(fieldName, { component: FloatFactorField })
            .component;
    }

    get timesheetComponentProps() {
        const factorDependantComponents = ["float_toggle", "float_factor"];
        if (!factorDependantComponents.includes(this.timesheetWidget)) {
            return this.props;
        }
        const factor = user.activeCompany.timesheet_uom_factor || this.props.factor;
        return { ...this.props, factor, digits: [0, 2], trailingZeros: false };
    }
}

export const timesheetUOM = {
    component: TimesheetUOM,
    extractProps: ({ options }) => ({ withLabel: options.with_label }),
};

registry.category("fields").add("timesheet_uom", timesheetUOM);
