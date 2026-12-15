import { describe, expect, test } from "@odoo/hoot";
import { queryAllTexts, waitFor } from "@odoo/hoot-dom";
import { mockDate, mockTimeZone } from "@odoo/hoot-mock";
import { mountView, onRpc } from "@web/../tests/web_test_helpers";
import { clickDate, closeCwPopOver } from "@web/../tests/views/calendar/calendar_test_helpers";
import { defineHrHolidaysModels } from "@hr_holidays/../tests/hr_holidays_test_helpers";
import { HrLeave } from "@hr_holidays/../tests/mock_server/mock_models/hr_leave";
import { TimeOffCalendarModel } from "@hr_holidays/views/calendar/calendar_model";

describe.current.tags("desktop");
defineHrHolidaysModels();

async function mountYearCalendar(
    context = {},
    getUnusualDays = () => ({}),
    jsClass = "time_off_calendar_dashboard",
    mandatoryDays = {}
) {
    onRpc("get_mandatory_days", () => mandatoryDays);
    onRpc("get_unusual_days", getUnusualDays);
    onRpc("get_special_days_data", () => ({ bankHolidays: [], mandatoryDays: [] }));
    onRpc("hr.employee", "get_time_off_dashboard_data", () => ({
        allocation_data: {},
        allocations_number: "",
    }));
    await mountView({
        type: "calendar",
        resModel: "hr.leave",
        context,
        arch: `
            <calendar js_class="${jsClass}"
                      date_start="date_from"
                      date_stop="date_to"
                      event_open_popup="1"
                      quick_create="0"
                      create="0"
                      hide_time="1"
                      show_unusual_days="1"
                      mode="year">
                <field name="display_name" string=""/>
                <field name="work_entry_type_id" filters="1" invisible="1" color="color"/>
                <field name="state" invisible="1"/>
                <field name="is_hatched" invisible="1"/>
            </calendar>`,
    });
}

test("time off calendar uses the grid timezone for record reads and unusual days", async () => {
    mockDate("2024-01-03 12:00:00", 0);
    mockTimeZone("Australia/Sydney");
    const contexts = {};
    onRpc("search_read", ({ model, kwargs }) => {
        if (model === "hr.leave") {
            contexts.records = kwargs.context;
        }
    });
    await mountYearCalendar({ tz: "Europe/Brussels", employee_id: [100] }, ({ kwargs }) => {
        contexts.unusualDays = kwargs.context;
        return {};
    });

    expect(contexts.records.tz).toBe("Australia/Sydney");
    expect(contexts.unusualDays.tz).toBe("Australia/Sydney");
    expect(contexts.unusualDays.employee_id).toBe(100);
});

test("calendar rescheduling passes the model context", async () => {
    mockTimeZone("Australia/Sydney");
    const model = Object.create(TimeOffCalendarModel.prototype);
    model.meta = { resModel: "hr.leave", context: { tz: "Australia/Sydney", active_id: 100 } };
    model.orm = {
        async call(resModel, method, args, kwargs) {
            expect(resModel).toBe("hr.leave");
            expect(method).toBe("reschedule_from_calendar");
            expect(args).toEqual([[1], "2024-01-08 22:00:00", "2024-01-09 01:00:00"]);
            expect(kwargs.context).toEqual({ tz: "Australia/Sydney", active_id: 100 });
            expect.step("reschedule");
        },
    };
    model.load = async () => expect.step("reload");

    await model._rescheduleRecord({
        id: 1,
        start: luxon.DateTime.fromISO("2024-01-09T09:00:00"),
        end: luxon.DateTime.fromISO("2024-01-09T12:00:00"),
    });
    expect.verifySteps(["reschedule", "reload"]);
});

test("a time off in days ends on the day its exclusive bound closes", async () => {
    mockDate("2024-01-03 12:00:00", 0);
    HrLeave._records = [
        {
            id: 1,
            employee_id: 100,
            state: "validate",
            date_from: "2024-01-09 00:00:00",
            date_to: "2024-01-11 00:00:00",
            work_entry_type_request_unit: "day",
            duration_display: "2 days",
        },
    ];
    await mountYearCalendar();

    // midnight on the 11th closes the 10th
    await clickDate("2024-01-09");
    await waitFor(".o_calendar_popover_holidays");
    expect(queryAllTexts(".o_hr_holidays_popover_dates")).toEqual(["Jan 9-10: 2 days"]);

    // the popover covers the next days
    await closeCwPopOver();
    await clickDate("2024-01-10");
    await waitFor(".o_calendar_popover_holidays");
    expect(".o_calendar_popover_holidays .o_calendar_popover_link").toHaveCount(1);

    await closeCwPopOver();
    await clickDate("2024-01-11");
    expect(".o_calendar_popover_holidays").toHaveCount(0);
});

test("a day and an hour time off of the same day both name it", async () => {
    mockDate("2024-01-03 12:00:00", 0);
    HrLeave._records = [
        {
            id: 1,
            employee_id: 100,
            state: "validate",
            date_from: "2024-01-09 00:00:00",
            date_to: "2024-01-10 00:00:00",
            work_entry_type_request_unit: "day",
            duration_display: "1 day",
        },
        {
            id: 2,
            employee_id: 200,
            state: "validate",
            date_from: "2024-01-09 08:00:00",
            date_to: "2024-01-09 12:00:00",
            work_entry_type_request_unit: "hour",
            duration_display: "4:00 hours",
        },
    ];
    await mountYearCalendar();

    // the day request stops at midnight on the 10th, so both name the 9th alone
    await clickDate("2024-01-09");
    await waitFor(".o_calendar_popover_holidays");
    expect(queryAllTexts(".o_hr_holidays_popover_dates")).toEqual([
        "Jan 9: 1 day",
        "Jan 9: 4:00 hours",
    ]);
});

test("a time off in hours ends inside the day it names", async () => {
    mockDate("2024-01-03 12:00:00", 0);
    HrLeave._records = [
        {
            id: 1,
            employee_id: 100,
            state: "validate",
            date_from: "2024-01-09 08:00:00",
            date_to: "2024-01-09 12:00:00",
            work_entry_type_request_unit: "hour",
            duration_display: "4:00 hours",
        },
    ];
    await mountYearCalendar();

    await clickDate("2024-01-09");
    await waitFor(".o_calendar_popover_holidays");
    expect(queryAllTexts(".o_hr_holidays_popover_dates")).toEqual(["Jan 9: 4:00 hours"]);

    await clickDate("2024-01-10");
    expect(".o_calendar_popover_holidays").toHaveCount(0);
});

for (const [jsClass, shown] of [
    ["time_off_management_calendar", true],
    ["time_off_calendar_dashboard", false],
]) {
    test(`${jsClass} popover ${shown ? "shows" : "hides"} the employee line`, async () => {
        mockDate("2024-01-03 12:00:00", 0);
        HrLeave._records = [
            {
                id: 1,
                employee_id: 100,
                state: "validate",
                date_from: "2024-01-09 00:00:00",
                date_to: "2024-01-10 00:00:00",
                work_entry_type_request_unit: "day",
            },
        ];
        await mountYearCalendar({}, () => ({}), jsClass);

        await clickDate("2024-01-09");
        await waitFor(".o_calendar_popover_holidays");
        const employeeLine = ".o_calendar_popover_holidays .o_calendar_popover_link img.o_avatar";
        expect(employeeLine).toHaveCount(shown ? 1 : 0);
        if (shown) {
            expect(".o_calendar_popover_holidays .o_calendar_popover_link").toHaveText(/Richard/);
        } else {
            expect(".o_calendar_popover_holidays .o_calendar_popover_link").not.toHaveText(/Richard/);
        }
    });
}

test("the popover names the day and hatches the time off waiting for approval", async () => {
    mockDate("2024-01-03 12:00:00", 0);
    HrLeave._records = [
        {
            id: 1,
            employee_id: 100,
            state: "confirm",
            is_hatched: true,
            date_from: "2024-01-09 00:00:00",
            date_to: "2024-01-11 00:00:00",
            work_entry_type_request_unit: "day",
            duration_display: "2 days",
        },
        {
            id: 2,
            employee_id: 100,
            state: "validate",
            date_from: "2024-01-09 00:00:00",
            date_to: "2024-01-10 00:00:00",
            work_entry_type_request_unit: "day",
            duration_display: "1 day",
        },
    ];
    await mountYearCalendar({}, () => ({}), "time_off_management_calendar");

    // no mandatory day on the 9th, the popover still names it
    await clickDate("2024-01-09");
    await waitFor(".o_calendar_popover_holidays");
    expect(".o_hr_holidays_popover_date").toHaveText("Jan 9, 2024");
    expect(".o_hr_holidays_popover_mandatory_day").toHaveCount(0);

    // the single day comes first, then the request still to approve, hatched
    const cards = ".o_hr_holidays_popover_card";
    expect(queryAllTexts(`${cards} .o_hr_holidays_popover_dates`)).toEqual([
        "Jan 9: 1 day",
        "Jan 9-10: 2 days",
    ]);
    expect(queryAllTexts(`${cards} .badge`)).toEqual(["Approved", "To Approve"]);
    expect(`${cards}:eq(0)`).not.toHaveClass("o_event_hatched");
    expect(`${cards}:eq(1)`).toHaveClass("o_event_hatched");
});

test("the popover lists the mandatory days of the day clicked", async () => {
    mockDate("2024-01-03 12:00:00", 0);
    HrLeave._records = [
        {
            id: 1,
            employee_id: 100,
            state: "validate",
            date_from: "2024-01-09 00:00:00",
            date_to: "2024-01-10 00:00:00",
            work_entry_type_request_unit: "day",
            duration_display: "1 day",
        },
    ];
    onRpc("hr.employee", "get_mandatory_days_data", () => [
        {
            id: -1,
            colorIndex: 2,
            end: "2024-01-09T23:59:59.999999",
            endType: "datetime",
            isAllDay: true,
            start: "2024-01-09T00:00:00",
            startType: "datetime",
            title: "Company Celebration",
        },
    ]);
    await mountYearCalendar({}, () => ({}), "time_off_calendar_dashboard", { "2024-01-09": 2 });

    await clickDate("2024-01-09");
    await waitFor(".o_calendar_popover_holidays");
    expect(".o_hr_holidays_popover_date").toHaveText("Jan 9, 2024");
    expect(queryAllTexts(".o_hr_holidays_popover_mandatory_day")).toEqual([
        "MD: Company Celebration",
    ]);
    // the mandatory day is not a time off card
    expect(".o_hr_holidays_popover_card").toHaveCount(1);
    expect(queryAllTexts(".o_hr_holidays_popover_dates")).toEqual(["Jan 9: 1 day"]);
});

test("a time off across months or years names both ends", async () => {
    mockDate("2024-01-03 12:00:00", 0);
    HrLeave._records = [
        {
            id: 1,
            employee_id: 100,
            state: "validate",
            date_from: "2023-12-29 00:00:00",
            date_to: "2024-01-03 00:00:00",
            work_entry_type_request_unit: "day",
            duration_display: "3 days",
        },
        {
            id: 2,
            employee_id: 100,
            state: "validate",
            date_from: "2024-01-31 00:00:00",
            date_to: "2024-02-02 00:00:00",
            work_entry_type_request_unit: "day",
            duration_display: "2 days",
        },
    ];
    await mountYearCalendar();

    // across years: each end has its year
    await clickDate("2024-01-02");
    await waitFor(".o_calendar_popover_holidays");
    expect(queryAllTexts(".o_hr_holidays_popover_dates")).toEqual([
        "Dec 29, 2023 - Jan 2, 2024: 3 days",
    ]);

    // across months of a year: each end has its month
    await closeCwPopOver();
    await clickDate("2024-01-31");
    await waitFor(".o_calendar_popover_holidays");
    expect(queryAllTexts(".o_hr_holidays_popover_dates")).toEqual(["Jan 31 - Feb 1: 2 days"]);
});
