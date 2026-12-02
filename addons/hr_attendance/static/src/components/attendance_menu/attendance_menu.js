import { Component, onWillStart, proxy, signal, usePlugin } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { deserializeDateTime, serializeDateTime } from "@web/core/l10n/dates";
import { rpc, ConnectionLostError } from "@web/core/network/rpc";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { registry } from "@web/core/registry";
import { formatFloatTime, formatDateTime } from "@web/views/fields/formatters";
import { getPropertyFieldInfo } from "@web/views/fields/field";
import { useBus, useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { Record } from "@web/model/record";
import { usePopover } from "@web/core/popover/popover_hook";
import { useSubEnv } from "@web/owl2/utils";
import { useReminder } from "@hr/components/reminder/reminder_hook";
import { AttendanceInlineForm } from "@hr_attendance/components/attendance_inline_form/attendance_inline_form";
import { AttendanceVideoStream } from "@hr_attendance/components/attendance_video_stream/attendance_video_stream";
import { LazySessionPlugin } from "@web/webclient/lazy_session_plugin";
import { GlobalBusPlugin } from "@web/core/global_bus_plugin";

const { DateTime } = luxon;

const ATTENDANCE_FIELD_NAMES = [
    "id",
    "check_in",
    "check_out",
    "break_duration",
    "can_edit",
    "in_location",
    "out_location",
];

export class ActivityMenu extends Component {
    static components = { Dropdown, Record, AttendanceInlineForm, AttendanceVideoStream };
    static template = "hr_attendance.attendance_menu";

    setup() {
        this.ui = useService("ui");
        this.action = useService("action");
        this.lazySession = usePlugin(LazySessionPlugin);
        this.offline = usePlugin(OfflinePlugin);
        this.notification = useService("notification");
        this.dialogService = useService("dialog");
        const { services } = this.env;
        const datetimePicker = services.datetime_picker;
        const attendanceDateTimePicker = Object.create(datetimePicker);
        // Keep datetime picker popovers within the dropdown scope.
        attendanceDateTimePicker.create = (params, options) =>
            datetimePicker.create(
                Object.assign(Object.create(params), {
                    createPopover: (component, popoverOptions) =>
                        usePopover(component, { ...popoverOptions, withScope: true }),
                }),
                options
            );
        useSubEnv({ services: { ...services, datetime_picker: attendanceDateTimePicker } });
        this.state = proxy({
            employee: null,
            attendances: [],
            checkedIn: false,
            isDisplayed: false,
            captureCheckInEnabled: false,
            deviceTrackingEnabled: false,
            breakManagementEnabled: false,
            streamAvailable: null,
            activeAttendance: null,
            attendanceReviewExpanded: false,
            editingAttendanceId: null,
            gettingPosition: false,
        });

        this.cameraCapture = null;
        this.attendanceRecord = null;
        this.dropdown = useDropdownState({ onOpen: () => this.reminder.close() });
        // opened by the Attendances app of the users who do not manage attendances
        useBus(this.env.bus, "HR_ATTENDANCE:OPEN_SYSTRAY", () => this.dropdown.open());

        this.reminderButtonRef = signal.ref();
        this.reminder = useReminder({
            target: this.reminderButtonRef,
            isEligible: () => this.isReminderEligible(),
            message: _t("Looks like you're working. Don't forget to check in."),
            dropdown: this.dropdown,
        });

        onWillStart(() => {
            this.lazySession.getValue("attendance_based", (value) => {
                this.attendanceBased = value;
            });
            this.lazySession.getValue("attendance_check_in_ability", (hasAbility) => {
                this.state.isDisplayed = hasAbility;
            });
            this.lazySession.getValue("attendance_state", (attendanceState) => {
                this.state.checkedIn = attendanceState === "checked_in";
            });
            this.lazySession.getValue("attendance_device_tracking", (enabled) => {
                this.state.deviceTrackingEnabled = enabled;
            });
            this.lazySession.getValue("attendance_capture_check_in", (enabled) => {
                this.state.captureCheckInEnabled = enabled;
            });
            this.lazySession.getValue("attendance_break_management", (enabled) => {
                this.state.breakManagementEnabled = enabled;
            });
        });
    }

    isReminderEligible() {
        return this.state.isDisplayed && !this.state.checkedIn && this.attendanceBased;
    }

    async searchReadEmployee() {
        const route = "/hr_attendance/attendance_user_data";
        let employee;
        try {
            // always fetched, and kept in the browser to be shown while offline
            employee = await rpc(route, {}, { cache: { type: "disk", noCache: true } });
        } catch (error) {
            if (!(error instanceof ConnectionLostError)) {
                throw error;
            }
            let cachedEmployee;
            try {
                cachedEmployee = await rpc(route, {}, { cache: { type: "disk" } });
            } catch {
                return; // never loaded online in this browser: keep what is displayed
            }
            // The attendances are the last ones known, but the state follows the check-ins/outs
            // made since then, offline included.
            const checkedIn = this.state.checkedIn;
            this._searchReadEmployeeFill(cachedEmployee);
            this.state.checkedIn = checkedIn;
            return;
        }
        this._searchReadEmployeeFill(employee);
    }

    _searchReadEmployeeFill(employee) {
        this.state.employee = employee || null;
        if (!employee?.id && !employee?.name) {
            this.state.isDisplayed = false;
            this.state.attendances = [];
            this.state.activeAttendance = null;
            return;
        }

        const wasCheckedIn = this.state.checkedIn;
        this.state.checkedIn = employee.attendance_state === "checked_in";
        if (!wasCheckedIn && this.state.checkedIn) {
            this.reminder.dismiss();
        } else if (wasCheckedIn && !this.state.checkedIn) {
            this.reminder.reset();
        }

        const activeAttendanceId = this.state.activeAttendance?.id;
        this.state.attendances = [...(employee.today_attendance_ids || [])].sort(
            (attendanceA, attendanceB) =>
                deserializeDateTime(attendanceA.check_in).ts -
                deserializeDateTime(attendanceB.check_in).ts
        );

        this.state.activeAttendance =
            this.state.attendances.find((attendance) => attendance.id === activeAttendanceId) ||
            this.state.attendances.at(-1) ||
            null;
        const editingAttendance = this._getAttendanceById(this.state.editingAttendanceId);
        if (this.state.editingAttendanceId && (!editingAttendance || !editingAttendance.can_edit)) {
            this._stopInlineEdit();
        }
    }

    get attendanceDetails() {
        const attendance = this.state.activeAttendance;
        if (!attendance) {
            return null;
        }
        let totalDisplayMinutes = 0;
        let totalBreakMinutes = 0;
        const sessions = this.state.attendances.map((att) => {
            const checkInDate = deserializeDateTime(att.check_in);
            const checkOutDate = att.check_out ? deserializeDateTime(att.check_out) : null;
            const duration = att.check_out
                ? att.worked_hours
                : this.state.employee.last_attendance_worked_hours;
            const displayMinutes = Math.round(duration * 60);
            totalDisplayMinutes += displayMinutes;
            totalBreakMinutes += Math.round((att.break_duration || 0) * 60);
            return {
                id: att.id,
                selected:
                    att.id === this.state.activeAttendance?.id &&
                    this.state.attendanceReviewExpanded !== false,
                checkIn: checkInDate,
                checkOut: checkOutDate,
                durationLabel: formatFloatTime(displayMinutes, {
                    numeric: true,
                    unit: "minutes",
                }),
            };
        });
        const checkIn = deserializeDateTime(attendance.check_in);
        const checkOut = attendance.check_out ? deserializeDateTime(attendance.check_out) : null;
        return {
            id: attendance.id,
            checkIn,
            checkOut,
            inLocation: attendance.in_location || false,
            outLocation: attendance.out_location || false,
            breakDurationLabel: attendance.break_duration
                ? formatFloatTime(attendance.break_duration, { numeric: true })
                : false,
            breakDisplay:
                totalBreakMinutes > 0 &&
                formatFloatTime(totalBreakMinutes, { numeric: true, unit: "minutes" }),
            totalDisplay: formatFloatTime(totalDisplayMinutes, {
                numeric: true,
                unit: "minutes",
            }),
            sessions,
        };
    }

    async openMyAttendances() {
        this.dropdown.close();
        await this.action.doAction("hr_attendance.hr_attendance_my_action", { clearBreadcrumbs: true });
    }

    get todayDateLabel() {
        return DateTime.now().toLocaleString({
            day: "numeric",
            month: "short",
            year: "numeric",
        });
    }

    _getAttendanceById(attendanceId) {
        if (!attendanceId) {
            return null;
        }
        return this.state.attendances.find((attendance) => attendance.id === attendanceId);
    }

    setCameraCapture(capturePicture) {
        this.cameraCapture = capturePicture;
    }

    setStreamAvailable(isAvailable) {
        this.state.streamAvailable = isAvailable;
    }

    get showVideoStream() {
        return (
            this.state.captureCheckInEnabled &&
            !this.state.checkedIn &&
            this.state.streamAvailable !== false
        );
    }

    async beforeDropdownOpen() {
        this.setStreamAvailable(null);
        if (this.state.checkedIn && this.state.showTimesheetsSystray) {
            return;
        }
        await this.refreshAttendanceReview();
    }

    async openAttendanceReview() {
        await this.refreshAttendanceReview();
    }

    async refreshAttendanceReview() {
        await this.searchReadEmployee();
        const latestAttendance = this.state.attendances.at(-1);
        if (latestAttendance) {
            this.state.activeAttendance = latestAttendance;
        }
        this._foldAttendanceReview();
    }

    _foldAttendanceReview() {
        this._stopInlineEdit();
        this.state.attendanceReviewExpanded = false;
    }

    _formatAttendanceTime(dateTime) {
        return formatDateTime(dateTime, { showDate: false });
    }

    async selectAttendance(attendanceId) {
        if (this.attendanceRecord?.dirty && !(await this.saveAttendanceRecord())) {
            return;
        }
        const attendance = this._getAttendanceById(attendanceId);
        if (!attendance) {
            return;
        }
        if (attendance.id === this.state.activeAttendance?.id && this.state.attendanceReviewExpanded) {
            this._foldAttendanceReview();
            return;
        }
        if (attendance.can_edit) {
            this.startInlineEdit(attendance);
        } else {
            this._stopInlineEdit();
            this.state.activeAttendance = attendance;
            this.state.attendanceReviewExpanded = true;
        }
    }

    startInlineEdit(attendance = this.state.activeAttendance) {
        if (!attendance?.can_edit) {
            return;
        }
        this.attendanceRecord = null;
        this.state.activeAttendance = attendance;
        this.state.attendanceReviewExpanded = true;
        this.state.editingAttendanceId = attendance.id;
    }

    _stopInlineEdit() {
        this.state.editingAttendanceId = null;
        this.attendanceRecord = null;
    }

    get attendanceRecordProps() {
        const activeFields = Object.fromEntries(
            ATTENDANCE_FIELD_NAMES.map((fieldName) => [fieldName, {}])
        );
        activeFields.check_in = {
            ...getPropertyFieldInfo({
                name: "check_in",
                string: _t("Check In"),
                type: "datetime",
            }),
            options: { show_seconds: false, rounding: 1 },
            required: "1",
        };
        return {
            resModel: "hr.attendance",
            fieldNames: ATTENDANCE_FIELD_NAMES,
            activeFields,
            resId: this.state.editingAttendanceId,
            mode: "edit",
            values: this.attendanceRecord
                ? undefined
                : this._getAttendanceById(this.state.editingAttendanceId),
            hooks: {
                onRootLoaded: (record) => {
                    this.attendanceRecord = record;
                },
            },
        };
    }

    async saveAttendanceRecord(record = this.attendanceRecord) {
        if (!record) {
            return true;
        }
        if (!(await record.checkValidity({ displayNotification: true }))) {
            return false;
        }
        try {
            if (!(await record.save())) {
                return false;
            }
        } catch (error) {
            this._notifyAttendanceError(error);
            return false;
        }
        try {
            await this.searchReadEmployee();
        } catch {
            this.notification.add(_t("Attendance saved, but the display could not be refreshed."), {
                type: "warning",
            });
        }
        return true;
    }

    async discardAttendanceRecord(record = this.attendanceRecord) {
        if (record) {
            await record.discard();
        }
    }

    async saveReviewedAttendance(record) {
        if (await this.saveAttendanceRecord(record)) {
            this._foldAttendanceReview();
        }
    }

    async discardReviewedAttendance(record) {
        await this.discardAttendanceRecord(record);
        this._foldAttendanceReview();
    }

    onFormKeydown(ev) {
        if (ev.key === "Tab") {
            ev.stopPropagation();
        }
    }

    _notifyAttendanceError(error) {
        this.notification.add(
            error?.data?.message || error?.message || _t("Could not update this attendance."),
            { type: "danger" }
        );
    }

    async checking({ latitude = false, longitude = false, checkInImage = null } = {}) {
        try {
            const employee = await rpc("/hr_attendance/systray_check_in_out", {
                latitude,
                longitude,
                check_in_image: checkInImage,
            });
            this._searchReadEmployeeFill(employee);
            this._foldAttendanceReview();
            if (employee?.notification?.message) {
                this.notification.add(employee.notification.message, {
                    type: employee.notification.type,
                });
            }
        } catch (error) {
            if (error instanceof ConnectionLostError) {
                this.checkingOffline();
            } else {
                throw error;
            }
        } finally {
            this.state.gettingPosition = false;
        }
    }

    /**
     * Check in or out while the server is unreachable: the check-in/out is scheduled with the
     * time it is made, and recorded once the connection is back (see `check_in_out_offline`).
     * Neither the location nor a picture is recorded.
     */
    checkingOffline() {
        const action = this.state.checkedIn ? "check_out" : "check_in";
        const timeStamp = Date.now();
        this.offline.scheduleORM(
            "hr.attendance",
            "check_in_out_offline",
            [action, serializeDateTime(DateTime.fromMillis(timeStamp))],
            { context: { allowed_company_ids: user.context.allowed_company_ids } },
            {
                extras: {
                    timeStamp,
                    actionName: _t("Attendances"),
                    displayName: this.state.employee?.name || user.name,
                    status:
                        action === "check_in"
                            ? { label: _t("Check In"), color: 10 }
                            : { label: _t("Check Out"), color: 2 },
                },
            }
        );
        this.state.checkedIn = action === "check_in";
        this.notification.add(
            action === "check_in"
                ? _t("You are offline: your check-in will be recorded once the connection is back.")
                : _t("You are offline: your check-out will be recorded once the connection is back."),
            { type: "warning" }
        );
    }

    confirmChecking(checkInImage = null) {
        this.dialogService.add(ConfirmationDialog, {
            body: _t(
                "Unable to get a valid location. Do you want to proceed with your check-in/out anyway?"
            ),
            confirmLabel: _t("Proceed Anyway"),
            confirm: async () => await this.checking({ checkInImage }),
            cancel: () => { this.state.gettingPosition = false; },
        });
    }

    get closeSystrayOnCheckIn() {
        return true;
    }

    async signInOut() {
        if (this.state.gettingPosition) {
            return;
        }
        this.state.gettingPosition = true;
        const attendanceWasCheckedIn = this.state.checkedIn;
        if (this.attendanceRecord?.dirty) {
            if (!(await this.saveAttendanceRecord())) {
                this.state.gettingPosition = false;
                return;
            }
            if (attendanceWasCheckedIn && !this.state.checkedIn) {
                this._stopInlineEdit();
                this.dropdown.close();
                this.state.gettingPosition = false;
                return;
            }
        }
        if (this.closeSystrayOnCheckIn) {
            this.dropdown.close();
        }
        if (this.offline.isOffline()) {
            this.checkingOffline();
            this.state.gettingPosition = false;
            return;
        }
        const checkInImage = this.cameraCapture?.();

        const trackingEnabled = this.state.deviceTrackingEnabled;
        if (trackingEnabled && navigator.geolocation && navigator.onLine) {
            navigator.geolocation.getCurrentPosition(
                async ({ coords: { latitude, longitude } }) => {
                    await this.checking({ latitude, longitude, checkInImage });
                },
                () => {
                    this.confirmChecking(checkInImage);
                },
                {
                    enableHighAccuracy: true,
                    timeout: 10000,
                }
            );
        } else if (trackingEnabled) {
            this.confirmChecking(checkInImage);
        } else {
            await this.checking({ checkInImage });
        }
    }
}

/**
 * Home of the Attendances app for the users who do not manage attendances: their attendances
 * on desktop, where the systray stays at hand in the top bar; on small screens, the check
 * in/out panel of the systray over the current screen (a bottom sheet on touch devices).
 */
function openAttendanceHome() {
    const action = useService("action");
    const ui = useService("ui");
    const bus = usePlugin(GlobalBusPlugin).bus;
    if (!ui.isSmall) {
        return "hr_attendance.hr_attendance_my_action";
    }
    bus.trigger("HR_ATTENDANCE:OPEN_SYSTRAY");
    if (!action.currentController) {
        // nothing on screen yet (the app was opened at loading): show the attendances below the panel
        return "hr_attendance.hr_attendance_my_action";
    }
}

registry.category("actions").add("hr_attendance_my_attendance", openAttendanceHome);

export const systrayAttendance = {
    Component: ActivityMenu,
};

registry
    .category("systray")
    .add("hr_attendance.attendance_menu", systrayAttendance, { sequence: 70 });
