import { userHasEmployeeInCurrentCompany } from "@hr_holidays/utils";
import { AlertDialog, ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { CalendarController } from "@web/views/calendar/calendar_controller";

import { serializeDate } from "@web/core/l10n/dates";

import { onWillStart } from "@odoo/owl";
import { useLeaveCancelWizard } from "../hooks";
import { TimeOffFormViewDialog } from "../view_dialog/form_view_dialog";
import { TimeOffCalendarSidePanel } from "./calendar_side_panel/calendar_side_panel";

export class TimeOffCalendarController extends CalendarController {
    static components = {
        ...CalendarController.components,
        CalendarSidePanel: TimeOffCalendarSidePanel,
    };

    setup() {
        super.setup();

        this.leaveCancelWizard = useLeaveCancelWizard();

        onWillStart(async () => {
            this.hasEmployee = await userHasEmployeeInCurrentCompany(this.orm);
            if (!this.employeeId && !this.hasEmployee) {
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

    showFiltersButton() {
        return this.hasSidePanel;
    }

    getAdditionalContext() {
        const { active_id, active_model, hide_employee_name } = this.props.context;
        const employeeId = (active_model === "hr.employee" && active_id) || this.employeeId;
        const context = { time_off_form_view_id: this.model.formViewId, hide_employee_name };
        if (employeeId) {
            context.default_employee_id = employeeId;
        }
        if (this.model.meta.scale == "day") {
            context.default_date_from = serializeDate(
                this.model.data.range.start.set({ hours: 7 }),
                "datetime"
            );
            context.default_date_to = serializeDate(
                this.model.data.range.end.set({ hours: 19 }),
                "datetime"
            );
        }
        return context;
    }

    _deleteRecord(resId, canCancel) {
        if (!canCancel) {
            this.displayDialog(ConfirmationDialog, {
                title: _t("Confirmation"),
                body: _t("Are you sure you want to delete this record?"),
                confirm: async () => {
                    await this.model.unlinkRecord(resId);
                },
                cancel: () => {},
            });
        } else {
            this.leaveCancelWizard(resId, () => this.model.load());
        }
    }

    deleteRecord(record) {
        this._deleteRecord(record.id, record.rawRecord.can_cancel);
    }

    _editRecord(record, context, props = {}) {
        if (!this.employeeId && !this.hasEmployee) {
            this.displayDialog(AlertDialog, {
                title: _t("UserError"),
                body: _t(
                    "This operation is not allowed as you are not linked to an employee in the current company."
                ),
            });
            return;
        }
        const onDialogClosed = () => this.model.load();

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
