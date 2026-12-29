import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { DateTimeField, dateRangeField } from "@web/views/fields/datetime/datetime_field";

/**
 * The check in/out range of an attendance, with the check in of a late check-in and the check out
 * of an early check-out in red: the issue flagged on the gantt pill, told on the date it is about.
 */
export class AttendanceDateRangeField extends DateTimeField {
    /**
     * @param {number} index 0 for the check in, 1 for the check out
     * @returns {string} the issue of that date, empty if none
     */
    getIssue(index) {
        const { is_late_check_in: lateCheckIn, is_early_check_out: earlyCheckOut } =
            this.props.record.data;
        if (index === 0 && lateCheckIn) {
            return _t("Late Clock In");
        }
        if (index === 1 && earlyCheckOut) {
            return _t("Early Clock Out");
        }
        return "";
    }

    hasWarning(index) {
        return Boolean(this.getIssue(index)) || super.hasWarning(index);
    }

    getWarningMessage(index) {
        return this.getIssue(index) || super.getWarningMessage(index);
    }

    getTooltip(index) {
        const issue = this.getIssue(index);
        return issue ? `${this.getFormattedValue(index, true)}: ${issue}` : super.getTooltip(index);
    }
}

export const attendanceDateRangeField = {
    ...dateRangeField,
    component: AttendanceDateRangeField,
    fieldDependencies: (args) => [
        ...dateRangeField.fieldDependencies(args),
        { name: "is_late_check_in", type: "boolean" },
        { name: "is_early_check_out", type: "boolean" },
    ],
};

registry.category("fields").add("attendance_daterange", attendanceDateRangeField);
