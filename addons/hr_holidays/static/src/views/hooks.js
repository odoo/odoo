import { usePlugin } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { formatDuration } from "@web/views/fields/formatters";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { TimeOffPlugin } from "./time_off_plugin";
import { AllocationFormViewDialog } from "./view_dialog/allocation_form_view_dialog";

export function formatNumber(lang, number, maxDecimals = 2) {
    const numberFormat = new Intl.NumberFormat(lang, { maximumFractionDigits: maxDecimals });
    return numberFormat.format(number);
}

/**
 * Format a time off duration expressed in the unit of its type (`unit_of_measure`).
 * Hours are formatted as hours and minutes (e.g. 17.37 as "17h 22m"), as a decimal
 * amount of hours is read as hours and minutes by users; days as a number (e.g. "1.5").
 *
 * @param {string} lang
 * @param {number} duration
 * @param {"hour"|"day"} unitOfMeasure
 * @returns {string}
 */
export function formatTimeOffDuration(lang, duration, unitOfMeasure) {
    if (unitOfMeasure === "hour") {
        return formatDuration({ hours: duration || 0 });
    }
    return formatNumber(lang, duration || 0);
}

export function useMandatoryDays(props) {
    return (info) => {
        const date = luxon.DateTime.fromJSDate(info.date).toISODate();
        const mandatoryDay = props.model.mandatoryDays[date];
        if (mandatoryDay) {
            return [`hr_mandatory_day o_colorlist_color_${mandatoryDay}`];
        }
        return [];
    };
}

export function useLeaveCancelWizard() {
    const action = useService("action");

    return (leaveId, callback) => {
        action.doAction(
            {
                name: _t("Cancel Time Off"),
                type: "ir.actions.act_window",
                res_model: "hr.holidays.cancel.leave",
                target: "new",
                views: [[false, "form"]],
                context: {
                    dialog_size: "medium",
                    default_leave_id: leaveId,
                },
            },
            {
                onClose: callback,
            }
        );
    };
}

export function useNewAllocationRequest() {
    const addDialog = useOwnedDialogs();
    const timeOffPlugin = usePlugin(TimeOffPlugin);
    return async ({ employeeId, holidayStatusId, forceLargeDialog }) => {
        let size = "md";
        const context = {
            form_view_ref: "hr_holidays.hr_leave_allocation_view_form_dashboard",
            is_employee_allocation: true,
        };
        if (employeeId || forceLargeDialog) {
            size = "lg";
            context["form_view_ref"] =
                "hr_holidays.hr_leave_allocation_view_form_manager_dashboard";
        }
        if (employeeId) {
            context["default_employee_id"] = employeeId;
        }
        if (holidayStatusId) {
            context["default_work_entry_type_id"] = holidayStatusId;
        }
        addDialog(AllocationFormViewDialog, {
            resModel: "hr.leave.allocation",
            title: _t("New Allocation"),
            context: context,
            size: size,
            onRecordSaved: () => timeOffPlugin.updateDashboard(),
        });
    };
}
