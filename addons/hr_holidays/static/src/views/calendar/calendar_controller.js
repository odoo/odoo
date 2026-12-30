import { userHasEmployeeInCurrentCompany } from "@hr_holidays/utils";
import { AlertDialog, ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { user } from "@web/core/user";
import { CalendarController } from "@web/views/calendar/calendar_controller";

import { serializeDate } from "@web/core/l10n/dates";

import { onWillStart, usePlugin, providePlugins } from "@odoo/owl";
import { useLeaveCancelWizard, useNewAllocationRequest } from "../hooks";
import { TimeOffPlugin } from "../time_off_plugin";
import { TimeOffFormViewDialog } from "../view_dialog/form_view_dialog";
import { TimeOffCalendarMobileFilterPanel } from "./calendar_filter_panel/calendar_mobile_filter_panel";
import { TimeOffCalendarSidePanel } from "./calendar_side_panel/calendar_side_panel";

export class TimeOffCalendarController extends CalendarController {
    static components = {
        ...CalendarController.components,
        CalendarSidePanel: TimeOffCalendarSidePanel,
        MobileFilterPanel: TimeOffCalendarMobileFilterPanel,
        Dropdown,
        DropdownItem,
    };

    setup() {
        super.setup();

        providePlugins([TimeOffPlugin]);

        this.timeOffPlugin = usePlugin(TimeOffPlugin);

        this.leaveCancelWizard = useLeaveCancelWizard();
        this.newAllocRequest = useNewAllocationRequest();

        onWillStart(async () => {
            const [hasEmployee, isOfficer] = await Promise.all([
                userHasEmployeeInCurrentCompany(this.orm),
                user.hasGroup("hr_holidays.group_hr_holidays_user"),
            ]);
            this.hasEmployee = hasEmployee;
            if (!this.employeeId && !hasEmployee && !isOfficer) {
                this.env.services.notification.add(
                    _t(
                        "You are not linked to an employee in the current company, so you cannot create requests for yourself."
                    ),
                    { type: "warning" }
                );
            }
        });
    }

    get employeeId() {
        return this.model.employeeId;
    }

    /** Nobody to request a time off for: neither the employee of the view, nor the reader. */
    get isEmployeeMissing() {
        return !this.employeeId && !this.hasEmployee;
    }

    newTimeOffRequest() {
        if (this.isEmployeeMissing) {
            this.displayDialog(AlertDialog, {
                title: _t("UserError"),
                body: _t(
                    "This operation is not allowed as you are not linked to an employee in the current company."
                ),
            });
            return;
        }
        const context = {};
        if (this.props.context.active_id && this.props.context.active_model === "hr.employee") {
            context["default_employee_id"] = this.props.context.active_id;
        } else if (this.employeeId) {
            context["default_employee_id"] = this.employeeId;
        }
        if (this.model.meta.scale == "day") {
            context["default_date_from"] = serializeDate(
                this.model.data.range.start.set({ hours: 7 }),
                "datetime"
            );
            context["default_date_to"] = serializeDate(
                this.model.data.range.end.set({ hours: 19 }),
                "datetime"
            );
        }

        this.displayDialog(TimeOffFormViewDialog, {
            resModel: "hr.leave",
            title: _t("New Time Off"),
            viewId: this.model.formViewId,
            onRecordSaved: () => {
                this.model.load();
                this.timeOffPlugin.updateDashboard();
            },
            onRecordDeleted: (record) => {},
            onLeaveCancelled: (record) => {},
            size: "md",
            context: context,
        });
    }

    newAllocationRequest() {
        if (!this.employeeId && !this.hasEmployee) {
            this.displayDialog(AlertDialog, {
                title: _t("UserError"),
                body: _t(
                    "This operation is not allowed as you are not linked to an employee in the current company."
                ),
            });
            return;
        }
        let empId;
        if (this.props.context.active_id && this.props.context.active_model === "hr.employee") {
            empId = this.props.context.active_id;
        } else if (this.employeeId) {
            empId = this.employeeId;
        }
        this.newAllocRequest({
            employeeId: empId,
            forceLargeDialog: this.props.context.hide_employee_name ?? false,
        });
    }

    _deleteRecord(resId, canCancel) {
        if (!canCancel) {
            this.displayDialog(ConfirmationDialog, {
                title: _t("Confirmation"),
                body: _t("Are you sure you want to delete this record?"),
                confirm: async () => {
                    await this.model.unlinkRecord(resId);
                    this.timeOffPlugin.updateDashboard();
                },
                cancel: () => {},
            });
        } else {
            this.leaveCancelWizard(resId, () => {
                this.model.load();
                this.timeOffPlugin.updateDashboard();
            });
        }
    }

    deleteRecord(record) {
        this._deleteRecord(record.id, record.rawRecord.can_cancel);
    }

    _editRecord(record, context, props = {}) {
        // An existing time off can always be opened
        if (!record.id && this.isEmployeeMissing) {
            this.displayDialog(AlertDialog, {
                title: _t("UserError"),
                body: _t(
                    "This operation is not allowed as you are not linked to an employee in the current company."
                ),
            });
            return;
        }
        const onDialogClosed = () => {
            this.model.load();
            this.timeOffPlugin.updateDashboard();
        };

        return new Promise((resolve) => {
            this.displayDialog(
                TimeOffFormViewDialog,
                {
                    ...props,
                    resModel: this.model.resModel,
                    resId: record.id || false,
                    context,
                    title: _t("Time Off Request"),
                    viewId: this.model.formViewId,
                    onRecordSaved: onDialogClosed,
                    onRecordDeleted: (record) =>
                        this._deleteRecord(record.resId, record.data.can_cancel),
                    onLeaveCancelled: onDialogClosed,
                    size: "sm",
                },
                { onClose: () => resolve() }
            );
        });
    }

    async editRecord(record, context = {}) {
        return this._editRecord(record, context);
    }
}
