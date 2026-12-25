import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { CalendarController } from "@web/views/calendar/calendar_controller";
import { AttendanceDashboard } from "@hr_attendance/components/attendance_dashboard/attendance_dashboard";
import { onWillStart, usePlugin } from "@odoo/owl";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";

export class AttendanceCalendarController extends CalendarController {
    static template = "hr_attendance.AttendanceCalendarController";
    static components = { ...CalendarController.components, AttendanceDashboard };

    setup() {
        super.setup();
        this.notification = usePlugin(NotificationPlugin);
        this.hasEmployee = false;
        onWillStart(async () => {
            const [readUser] = await this.orm.read("res.users", [user.userId], ["employee_id"]);
            this.hasEmployee = Boolean(readUser.employee_id);
            if (!this.hasEmployee) {
                this.notification.add(
                    _t("You are not linked to an employee in the current company, so you cannot view your own attendances."),
                    { type: "warning" }
                );
            }
        });
    }

    get rendererProps() {
        return {
            ...super.rendererProps,
            employeeId: this.props.context.active_id,
        };
    }

    createRecord(record) {
        if (!this.hasEmployee) {
            this.displayDialog(AlertDialog, {
                title: _t("Error"),
                body: _t(
                    "This operation is not allowed as you are not linked to an employee in the current company."
                ),
            });
            return;
        }
        return super.createRecord(record);
    }

    editRecordInCreation(record) {
        const isOneDay = !record.end || record.end.hasSame(record.start, "day");
        if (!record.isAllDay || !isOneDay) {
            return super.editRecordInCreation(record);
        }
        // a day was clicked: the server proposes the employee's schedule for that day
        const rawRecord = this.model.buildRawRecord(record);
        const context = {
            ...this.model.makeContextDefaults(rawRecord),
            isAllDay: true,
            allDayDate: record.start.toISODate(),
        };
        return this.editRecord(record, context);
    }

    async editRecord(record, context = {}) {
        await super.editRecord(record, context);
        if (this.model.hasEditDialog && record.id) {
            // the attendance may have been deleted from the dialog
            await this.model.load();
        }
    }

    get editRecordDefaultDisplayText() {
        return _t("New Attendance");
    }

    getQuickCreateFormViewProps(record) {
        const props = super.getQuickCreateFormViewProps(record);
        props.title = _t("Create");
        props.onRecordSaved = () => this.model.load();
        return props;
    }
}
