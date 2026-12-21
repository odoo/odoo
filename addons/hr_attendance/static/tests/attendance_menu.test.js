import { beforeEach, expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import { mockDate } from "@odoo/hoot-mock";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import {
    allowTranslations,
    contains,
    defineActions,
    defineModels,
    fields,
    getService,
    models,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { localization } from "@web/core/l10n/localization";
import { utils as uiUtils } from "@web/core/ui/ui_utils";
import { LazySessionPlugin } from "@web/webclient/lazy_session_plugin";
import { WebClient } from "@web/webclient/webclient";
import { ActivityMenu } from "@hr_attendance/components/attendance_menu/attendance_menu";

class HrAttendance extends models.Model {
    _name = "hr.attendance";

    check_in = fields.Datetime({ required: true });
    check_out = fields.Datetime();
    break_duration = fields.Float();
    can_edit = fields.Boolean();
    in_location = fields.Char();
    out_location = fields.Char();

    _views = {
        list: `<list><field name="check_in"/></list>`,
    };
}

defineModels([HrAttendance]);
defineMailModels();
defineActions([
    {
        id: 1,
        xml_id: "hr_attendance.hr_attendance_my_action",
        name: "My Attendances",
        res_model: "hr.attendance",
        type: "ir.actions.act_window",
        views: [[false, "list"]],
    },
]);

beforeEach(() => {
    allowTranslations();
    patchWithCleanup(localization, {
        dateTimeFormat: "MM/dd/yyyy HH:mm:ss",
        locale: "en-US",
        timeFormat: "HH:mm:ss",
    });
});

test("the attendance review keeps its dropdown open when using a datetime field", async () => {
    patchWithCleanup(LazySessionPlugin.prototype, {
        getValue(key, callback) {
            if (key === "attendance_check_in_ability") {
                callback(true);
            } else if (key === "attendance_state") {
                callback("checked_in");
            } else {
                callback(false);
            }
        },
    });
    onRpc("/hr_attendance/attendance_user_data", () => ({
        id: 7,
        name: "Test Employee",
        attendance_state: "checked_in",
        last_attendance_worked_hours: 7,
        today_attendance_ids: [{
            id: 42,
            check_in: "2026-08-27 09:00:00",
            check_out: "2026-08-27 17:00:00",
            worked_hours: 7,
            break_duration: 1,
            can_edit: true,
            in_location: false,
            out_location: false,
        }],
    }));

    await mountWithCleanup(ActivityMenu);

    await contains("button:has(i[aria-label='Attendance'])").click();
    await waitFor(".o_att_today_wrap .list-group-item");
    expect(".o_att_today_wrap [data-field]").toHaveCount(0, {
        message: "the attendances are folded when the review is opened",
    });

    await contains(".o_att_today_wrap .list-group-item .cursor-pointer").click();
    await waitFor(".o_att_today_wrap [data-field]");
    expect(".o_att_today_wrap [data-field]").toHaveCount(2);
    expect(".o_att_today_wrap .o_field_widget[name='check_in']").toHaveClass(
        "o_required_modifier",
        { message: "the check in cannot be removed from an attendance" }
    );
    expect(".o_att_today_wrap button:contains(Save)").toHaveCount(1, {
        message: "the save button shows up without waiting for a change",
    });
    await contains(".o_att_today_wrap [data-field='check_in']").click();
    await waitFor(".o_datetime_picker");
    expect(".o_att_today_wrap").toHaveCount(1);
});

function mockCheckedOutEmployee(todayAttendances, monthSummary = undefined) {
    patchWithCleanup(LazySessionPlugin.prototype, {
        getValue(key, callback) {
            if (key === "attendance_check_in_ability" || key === "attendance_break_management") {
                callback(true);
            } else if (key === "attendance_state") {
                callback("checked_out");
            } else {
                callback(false);
            }
        },
    });
    onRpc("/hr_attendance/attendance_user_data", () => ({
        id: 7,
        name: "Test Employee",
        attendance_state: "checked_out",
        last_attendance_worked_hours: 0,
        today_attendance_ids: todayAttendances,
        month_summary: monthSummary,
    }));
}

test.tags("desktop");
test("on desktop, the Attendances app of a user opens their attendances", async () => {
    mockCheckedOutEmployee([]);
    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        type: "ir.actions.client",
        tag: "hr_attendance_my_attendance",
    });
    await waitFor(".o_list_view");
    expect(".o_breadcrumb").toHaveText("My Attendances");
    expect(".att_container").toHaveCount(0, { message: "the check in panel stays closed" });
});

test.tags("desktop");
test("on small screens, the Attendances app of a user opens the check in panel over the current screen", async () => {
    // a small window without touch: the panel opens as a dropdown rather than a bottom sheet
    patchWithCleanup(uiUtils, { isSmall: () => true });
    mockCheckedOutEmployee([]);
    await mountWithCleanup(WebClient);
    await getService("action").doAction("hr_attendance.hr_attendance_my_action");
    expect(".att_container").toHaveCount(0);

    await getService("action").doAction({
        type: "ir.actions.client",
        tag: "hr_attendance_my_attendance",
    });
    await waitFor(".att_container button[name='my_attendances']");
    expect(".o_breadcrumb").toHaveText("My Attendances", {
        message: "no screen is opened behind the panel",
    });
});

const morningAttendance = {
    id: 42,
    check_in: "2026-08-27 09:00:00",
    check_out: "2026-08-27 12:00:00",
    worked_hours: 3,
    break_duration: 0,
    can_edit: true,
};
const afternoonAttendance = {
    id: 43,
    check_in: "2026-08-27 13:00:00",
    check_out: "2026-08-27 17:00:00",
    worked_hours: 4,
    break_duration: 0,
    can_edit: true,
};

test("the totals of the reviewed attendances are displayed next to the check in", async () => {
    mockCheckedOutEmployee([morningAttendance, afternoonAttendance]);

    await mountWithCleanup(ActivityMenu);

    await contains("button:has(i[aria-label='Attendance'])").click();
    await waitFor(".o_wrap_btn_sign_out [name='attendance_totals']");
    expect(".o_wrap_btn_sign_out [name='attendance_totals']").toHaveText("Worked\n7:00", {
        message: "a break of 0 hour is not displayed in the totals",
    });
});

test("the totals display the break of the day once there is one", async () => {
    mockCheckedOutEmployee([
        { ...morningAttendance, break_duration: 0.25 },
        { ...afternoonAttendance, break_duration: 0.25 },
    ]);

    await mountWithCleanup(ActivityMenu);

    await contains("button:has(i[aria-label='Attendance'])").click();
    await waitFor(".o_wrap_btn_sign_out [name='attendance_totals']");
    expect(".o_wrap_btn_sign_out [name='attendance_totals']").toHaveText("Worked\n7:00\nBreak: 0:30");
});

test("the month summary compares the worked hours to the expected ones", async () => {
    // already July for the browser, still June for the employee timezone
    mockDate("2026-07-01 01:00:00");
    mockCheckedOutEmployee([], {
        month: 6,
        worked: 91.5,
        expected: 88,
        overtime: 3.5,
        overtime_validated: 2,
        overtime_draft: 1.5,
        is_fully_flexible: false,
    });
    await mountWithCleanup(ActivityMenu);
    await contains("button:has(i[aria-label='Attendance'])").click();
    await waitFor("[name='attendance_month_summary']");

    expect("[name='month_label']").toHaveText("June");
    expect("[name='month_expected']").toHaveText("Expected\n88:00");
    expect("[name='month_worked']").toHaveText("Worked\n91:30");
    expect("[name='month_overtime']").toHaveText("Overtime\n+3:30");
    expect("[name='month_overtime'] strong").toHaveClass("text-success");
    expect("[name='month_progress']").toHaveText("104 % of expected hours · closed attendances");
    expect("[name='month_overtime_validated']").toHaveText("Overtime reviewed\n2:00");
    expect("[name='month_overtime_draft']").toHaveText("Overtime to review\n1:30");
});

test("the month summary shows the undertime and the progress halfway through the month", async () => {
    mockCheckedOutEmployee([], {
        month: 6,
        worked: 44,
        expected: 88,
        overtime: -1.5,
        overtime_validated: 0,
        overtime_draft: -1.5,
        is_fully_flexible: false,
    });
    await mountWithCleanup(ActivityMenu);
    await contains("button:has(i[aria-label='Attendance'])").click();
    await waitFor("[name='attendance_month_summary']");

    expect("[name='month_expected']").toHaveText("Expected\n88:00");
    expect("[name='month_worked']").toHaveText("Worked\n44:00");
    expect("[name='month_overtime']").toHaveText("Overtime\n-1:30");
    expect("[name='month_overtime'] strong").toHaveClass("text-danger");
    expect("[name='month_progress']").toHaveText("50 % of expected hours · closed attendances");
    expect("[name='month_progress'] .progress").toHaveAttribute("aria-valuenow", "50");
    expect("[name='month_overtime_draft']").toHaveText("Overtime to review\n-1:30");
});

test("with a fully flexible schedule, the month summary only shows the worked hours", async () => {
    mockCheckedOutEmployee([], {
        month: 6,
        worked: 91.5,
        expected: 0,
        overtime: 0,
        overtime_validated: 0,
        overtime_draft: 0,
        is_fully_flexible: true,
    });
    await mountWithCleanup(ActivityMenu);
    await contains("button:has(i[aria-label='Attendance'])").click();
    await waitFor("[name='attendance_month_summary']");

    expect("[name='month_worked']").toHaveText("Worked\n91:30");
    expect("[name='month_expected'], [name='month_overtime'], [name='month_progress']").toHaveCount(0);
    expect("[name='month_overtime_validated'], [name='month_overtime_draft']").toHaveCount(0);
});

test("the totals are hidden when a single attendance is reviewed", async () => {
    mockCheckedOutEmployee([morningAttendance]);

    await mountWithCleanup(ActivityMenu);

    await contains("button:has(i[aria-label='Attendance'])").click();
    await waitFor(".o_att_today_wrap .list-group-item");
    expect("[name='attendance_totals']").toHaveCount(0);
});

test("the displayed total sums the rounded attendance durations", () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    const attendances = [
        {
            id: 42,
            check_in: "2026-07-13 09:00:00",
            check_out: "2026-07-13 09:00:31",
            worked_hours: 31 / 3600,
        },
        {
            id: 43,
            check_in: "2026-07-13 10:00:00",
            check_out: "2026-07-13 10:00:31",
            worked_hours: 31 / 3600,
        },
    ];
    attendanceMenu.state = {
        activeAttendance: attendances[0],
        employee: {
            break_management_enabled: false,
            last_attendance_worked_hours: 0,
        },
        attendances,
    };
    const details = attendanceMenu.attendanceDetails;

    expect(details.sessions.map((session) => session.durationLabel)).toEqual(["0:01", "0:01"]);
    expect(details.totalDisplay).toBe("0:02");
});

test("the displayed break total sums the reviewed attendance breaks", () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    const nightShift = {
        id: 41,
        check_in: "2026-07-12 22:00:00",
        check_out: "2026-07-13 06:00:00",
        break_duration: 1,
        worked_hours: 7,
    };
    const attendance = {
        id: 42,
        check_in: "2026-07-13 14:00:00",
        check_out: "2026-07-13 19:45:00",
        break_duration: 2,
        worked_hours: 3.75,
    };
    attendanceMenu.state = {
        activeAttendance: attendance,
        employee: {
            break_management_enabled: true,
            last_attendance_worked_hours: 0,
        },
        attendances: [nightShift, attendance],
    };
    const details = attendanceMenu.attendanceDetails;

    expect(details.breakDisplay).toBe("3:00", {
        message: "the total is the sum of the breaks of the listed attendances",
    });
    expect(details.breakDurationLabel).toBe("2:00");
});

test("opening the systray reviews the latest attendance from today, folded", async () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    attendanceMenu.state = {
        employee: null,
        attendances: [],
        activeAttendance: null,
        attendanceReviewExpanded: true,
        editingAttendanceId: 41,
    };
    attendanceMenu.setStreamAvailable = () => {};
    attendanceMenu.searchReadEmployee = async () => {
        attendanceMenu.state.attendances = [
            { id: 41, can_edit: true },
            { id: 42, can_edit: true },
        ];
    };
    attendanceMenu.startInlineEdit = (attendance) => expect.step(`edit ${attendance.id}`);

    await attendanceMenu.beforeDropdownOpen();

    expect(attendanceMenu.state.activeAttendance.id).toBe(42);
    expect(attendanceMenu.state.attendanceReviewExpanded).toBe(false);
    expect(attendanceMenu.state.editingAttendanceId).toBe(null);
    expect.verifySteps([]);
});

test("opening the timesheet systray does not wait for attendance review data", async () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    attendanceMenu.state = {
        checkedIn: true,
        showTimesheetsSystray: true,
    };
    attendanceMenu.setStreamAvailable = () => {};
    attendanceMenu.searchReadEmployee = async () => expect.step("refresh");

    await attendanceMenu.beforeDropdownOpen();

    expect.verifySteps([]);
});

test("a readonly attendance can be selected after saving the edited attendance", async () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    attendanceMenu.state = {
        activeAttendance: { id: 42 },
        editingAttendanceId: 42,
        attendances: [
            { id: 42, can_edit: true },
            { id: 43, can_edit: false },
        ],
    };
    attendanceMenu.attendanceRecord = { dirty: true };
    attendanceMenu.saveAttendanceRecord = async () => {
        expect.step("save");
        attendanceMenu.attendanceRecord.dirty = false;
        return true;
    };

    await attendanceMenu.selectAttendance(43);

    expect(attendanceMenu.state.activeAttendance.id).toBe(43);
    expect(attendanceMenu.state.editingAttendanceId).toBe(null);
    expect.verifySteps(["save"]);
});

test("the selected attendance can be collapsed", async () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    attendanceMenu.state = {
        activeAttendance: { id: 42 },
        attendanceReviewExpanded: true,
        editingAttendanceId: 42,
        attendances: [{ id: 42, can_edit: true }],
    };
    attendanceMenu.attendanceRecord = { dirty: false };

    await attendanceMenu.selectAttendance(42);

    expect(attendanceMenu.state.activeAttendance.id).toBe(42);
    expect(attendanceMenu.state.attendanceReviewExpanded).toBe(false);
    expect(attendanceMenu.state.editingAttendanceId).toBe(null);
    expect(attendanceMenu.attendanceRecord).toBe(null);

    await attendanceMenu.selectAttendance(42);

    expect(attendanceMenu.state.activeAttendance.id).toBe(42);
    expect(attendanceMenu.state.attendanceReviewExpanded).toBe(true);
    expect(attendanceMenu.state.editingAttendanceId).toBe(42);
});

test("refresh stops editing when attendance access is lost", () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    const activeAttendance = { id: 42, can_edit: true };
    const employee = {
        id: 7,
        attendance_state: "checked_out",
        today_attendance_ids: [
            {
                id: 42,
                can_edit: false,
                check_in: "2026-07-13 09:00:00",
            },
        ],
    };
    attendanceMenu.state = {
        activeAttendance,
        editingAttendanceId: 42,
        attendances: [],
    };

    attendanceMenu._searchReadEmployeeFill(employee);

    expect(attendanceMenu.state.activeAttendance.id).toBe(42);
    expect(attendanceMenu.state.activeAttendance).not.toBe(activeAttendance);
    expect(attendanceMenu.state.editingAttendanceId).toBe(null);
    expect(attendanceMenu.attendanceRecord).toBe(null);
});

test("attendance record save validates, saves and refreshes the display", async () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    attendanceMenu.searchReadEmployee = async () => expect.step("refresh");
    const record = {
        async checkValidity(options) {
            expect(options.displayNotification).toBe(true);
            expect.step("valid");
            return true;
        },
        async save() {
            expect.step("save");
            return true;
        },
    };

    expect(await attendanceMenu.saveAttendanceRecord(record)).toBe(true);
    expect.verifySteps(["valid", "save", "refresh"]);
});

test("a rejected attendance record save reports the error", async () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    attendanceMenu.notification = {
        add(message) {
            expect(message).toBe("The attendance overlaps another entry.");
            expect.step("notified");
        },
    };
    const record = {
        checkValidity: async () => true,
        save() {
            throw new Error("The attendance overlaps another entry.");
        },
    };

    expect(await attendanceMenu.saveAttendanceRecord(record)).toBe(false);
    expect.verifySteps(["notified"]);
});

test("saving the reviewed attendance folds it back", async () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    attendanceMenu.state = { attendanceReviewExpanded: true, editingAttendanceId: 42 };
    attendanceMenu.saveAttendanceRecord = async () => true;

    await attendanceMenu.saveReviewedAttendance();

    expect(attendanceMenu.state.attendanceReviewExpanded).toBe(false);
    expect(attendanceMenu.state.editingAttendanceId).toBe(null);
});

test("a refused save leaves the reviewed attendance unfolded", async () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    attendanceMenu.state = { attendanceReviewExpanded: true, editingAttendanceId: 42 };
    attendanceMenu.saveAttendanceRecord = async () => false;

    await attendanceMenu.saveReviewedAttendance();

    expect(attendanceMenu.state.attendanceReviewExpanded).toBe(true);
    expect(attendanceMenu.state.editingAttendanceId).toBe(42);
});

test("discarding the reviewed attendance folds it back", async () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    attendanceMenu.state = { attendanceReviewExpanded: true, editingAttendanceId: 42 };
    attendanceMenu.discardAttendanceRecord = async () => expect.step("discard");

    await attendanceMenu.discardReviewedAttendance();

    expect(attendanceMenu.state.attendanceReviewExpanded).toBe(false);
    expect(attendanceMenu.state.editingAttendanceId).toBe(null);
    expect.verifySteps(["discard"]);
});

test("check-out saves pending attendance changes", async () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    attendanceMenu.state = {
        checkedIn: true,
        editingAttendanceId: 42,
    };
    attendanceMenu.attendanceRecord = { dirty: true };
    attendanceMenu.state.deviceTrackingEnabled = false;
    attendanceMenu.saveAttendanceRecord = async () => {
        expect.step("save attendance");
        return true;
    };
    attendanceMenu.dropdown = { close: () => expect.step("close") };
    attendanceMenu.checking = async () => expect.step("check out");

    await attendanceMenu.signInOut();

    expect.verifySteps(["save attendance", "close", "check out"]);
});

test("check-out is not toggled again when editing already closed the attendance", async () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    attendanceMenu.state = {
        checkedIn: true,
        editingAttendanceId: 42,
    };
    attendanceMenu.attendanceRecord = { dirty: true };
    attendanceMenu.saveAttendanceRecord = async () => {
        attendanceMenu.state.checkedIn = false;
        expect.step("save attendance");
        return true;
    };
    attendanceMenu.dropdown = { close: () => expect.step("close") };
    attendanceMenu.checking = async () => expect.step("unexpected toggle");

    await attendanceMenu.signInOut();

    expect.verifySteps(["save attendance", "close"]);
    expect(attendanceMenu.state.gettingPosition).toBe(false);
});

test("a failed attendance save re-enables check-in/out", async () => {
    const attendanceMenu = Object.create(ActivityMenu.prototype);
    attendanceMenu.state = {
        checkedIn: true,
        editingAttendanceId: 42,
    };
    attendanceMenu.attendanceRecord = { dirty: true };
    attendanceMenu.saveAttendanceRecord = async () => false;
    attendanceMenu.checking = async () => expect.step("unexpected check out");

    await attendanceMenu.signInOut();

    expect.verifySteps([]);
    expect(attendanceMenu.state.gettingPosition).toBe(false);
});
