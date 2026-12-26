import { userHasEmployeeInCurrentCompany } from "@hr_holidays/utils";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { pick } from "@web/core/utils/objects";
import { AllocationFormViewDialog } from "./view_dialog/allocation_form_view_dialog";
import { TimeOffFormViewDialog } from "./view_dialog/form_view_dialog";

/** Opens the request dialog, unless there is no employee to request for. */
function useNewRequest(openDialog) {
    const dialog = useService("dialog");
    const orm = useService("orm");
    return async (action, options) => {
        const employeeId = action.context.default_employee_id;
        if (!employeeId && !(await userHasEmployeeInCurrentCompany(orm))) {
            dialog.add(AlertDialog, {
                title: _t("UserError"),
                body: _t(
                    "This operation is not allowed as you are not linked to an employee in the current company."
                ),
            });
            return;
        }
        openDialog(dialog, action.context, () => options.onClose?.());
    };
}

function newTimeOffRequest(action, options) {
    return useNewRequest((dialog, context, onSaved) =>
        dialog.add(TimeOffFormViewDialog, {
            resModel: "hr.leave",
            title: _t("New Time Off"),
            viewId: context.time_off_form_view_id,
            onRecordSaved: onSaved,
            onRecordDeleted: () => {},
            onLeaveCancelled: () => {},
            size: "md",
            context: pick(context, "default_employee_id", "default_date_from", "default_date_to"),
        })
    )(action, options);
}

function newAllocationRequest(action, options) {
    return useNewRequest((dialog, context, onSaved) => {
        const isLarge = context.default_employee_id || context.hide_employee_name;
        dialog.add(AllocationFormViewDialog, {
            resModel: "hr.leave.allocation",
            title: _t("New Allocation"),
            context: {
                form_view_ref: isLarge
                    ? "hr_holidays.hr_leave_allocation_view_form_manager_dashboard"
                    : "hr_holidays.hr_leave_allocation_view_form_dashboard",
                is_employee_allocation: true,
                ...pick(context, "default_employee_id"),
            },
            size: isLarge ? "lg" : "md",
            onRecordSaved: onSaved,
        });
    })(action, options);
}

registry.category("actions").add("hr_holidays.new_time_off", newTimeOffRequest);
registry.category("actions").add("hr_holidays.new_allocation_request", newAllocationRequest);
