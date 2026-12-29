import { registry } from "@web/core/registry";
import { ListDateTimeField, listDateField } from "@web/views/fields/datetime/list_datetime_field";

export class AvcoReportDateField extends ListDateTimeField {
    getFormattedValue(valueIndex, numeric) {
        const value = this.values[valueIndex];
        // The initial cost line is dated at datetime.min, serialized either as
        // "1-01-01" or "0001-01-01", depending on the platform
        if (value && (!value.isValid || value.year <= 1)) {
            return "";
        }
        return super.getFormattedValue(valueIndex, numeric);
    }
}

registry.category("fields").add("avco_report_date", {
    ...listDateField,
    component: AvcoReportDateField,
});
