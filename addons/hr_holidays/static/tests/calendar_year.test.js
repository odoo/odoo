import { describe, expect, test } from "@odoo/hoot";
import { queryAllTexts, waitFor } from "@odoo/hoot-dom";
import { mockDate, mockTimeZone } from "@odoo/hoot-mock";
import { mountView, onRpc } from "@web/../tests/web_test_helpers";
<<<<<<< 6fa1f36d387554545ba156b531c062e7d487d3da
import { clickDate, closeCwPopOver } from "@web/../tests/views/calendar/calendar_test_helpers";
||||||| 6062f40f26a2b7071c8b42b9d22dfd7169ebde97
import { clickDate } from "@web/../tests/views/calendar/calendar_test_helpers";
=======
import {
    changeScale,
    clickDate,
    resizeEventToDate,
} from "@web/../tests/views/calendar/calendar_test_helpers";
>>>>>>> 16e4a1ba4d7eb3b47a3536511e70cba1581ba36e
import { defineHrHolidaysModels } from "@hr_holidays/../tests/hr_holidays_test_helpers";
import { HrLeave } from "@hr_holidays/../tests/mock_server/mock_models/hr_leave";
import { TimeOffCalendarModel } from "@hr_holidays/views/calendar/calendar_model";
import { TimeOffCalendarCommonRenderer } from "@hr_holidays/views/calendar/common/calendar_common_renderer";

describe.current.tags("desktop");
defineHrHolidaysModels();

async function mountYearCalendar(
    context = {},
    getUnusualDays = () => ({}),
    jsClass = "time_off_calendar_dashboard"
) {
    onRpc("get_mandatory_days", () => ({}));
    onRpc("get_unusual_days", getUnusualDays);
    onRpc("get_special_days_data", () => ({ bankHolidays: [], mandatoryDays: [] }));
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

for (const [requestUnit, dateTo, resizedDateTo] of [
    ["day", "2024-01-10 00:00:00", "2024-01-11 00:00:00"],
    // a morning lasts less than 24h, yet it gets a resize handle in month view
    ["half_day", "2024-01-09 12:00:00", "2024-01-10 12:00:00"],
]) {
    test(`a time off in ${requestUnit} is resized by whole days in month view`, async () => {
        mockDate("2024-01-03 12:00:00", 0);
        HrLeave._records = [
            {
                id: 1,
                employee_id: 100,
                state: "confirm",
                date_from: "2024-01-09 00:00:00",
                date_to: dateTo,
                work_entry_type_request_unit: requestUnit,
                can_reschedule: true,
            },
        ];
        onRpc("hr.leave", "reschedule_from_calendar", ({ args }) => {
            expect.step(args);
            return true;
        });
        await mountYearCalendar();
        await changeScale("month");

        await resizeEventToDate(1, "2024-01-10");
        expect.verifySteps([[[1], "2024-01-09 00:00:00", resizedDateTo]]);
    });
}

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
        },
    ];
    await mountYearCalendar();

    // midnight on the 11th closes the 10th
    await clickDate("2024-01-09");
    await waitFor(".o_calendar_popover_holidays");
    expect(queryAllTexts(".o_calendar_popover_holidays .fw-bold")).toEqual(["January 9-10, 2024"]);

    // the popover covers the next days
    await closeCwPopOver();
    await clickDate("2024-01-10");
    await waitFor(".o_calendar_popover_holidays");
    expect(".o_calendar_popover_holidays .o_calendar_popover_link").toHaveCount(1);

    await closeCwPopOver();
    await clickDate("2024-01-11");
    expect(".o_calendar_popover_holidays").toHaveCount(0);
});

test("time off covering the same days shares a group", async () => {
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
        {
            id: 2,
            employee_id: 200,
            state: "validate",
            date_from: "2024-01-09 08:00:00",
            date_to: "2024-01-09 12:00:00",
            work_entry_type_request_unit: "hour",
        },
    ];
    await mountYearCalendar();

    // the day request stops at midnight on the 10th, so both name the 9th alone
    await clickDate("2024-01-09");
    await waitFor(".o_calendar_popover_holidays");
    expect(queryAllTexts(".o_calendar_popover_holidays .fw-bold")).toEqual(["January 9, 2024"]);
    expect(".o_calendar_popover_holidays .o_calendar_popover_link").toHaveCount(2);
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
        },
    ];
    await mountYearCalendar();

    await clickDate("2024-01-09");
    await waitFor(".o_calendar_popover_holidays");
    expect(queryAllTexts(".o_calendar_popover_holidays .fw-bold")).toEqual(["January 9, 2024"]);

    await clickDate("2024-01-10");
    expect(".o_calendar_popover_holidays").toHaveCount(0);
});
<<<<<<< 6fa1f36d387554545ba156b531c062e7d487d3da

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
||||||| 6062f40f26a2b7071c8b42b9d22dfd7169ebde97
=======

test("month view renders day and half_day leaves as resizable all-day events, not hour leaves", async () => {
    mockDate("2026-10-01 12:00:00", 0);
    HrLeave._records = [
        {
            id: 1,
            display_name: "Full day leave",
            employee_id: 100,
            state: "confirm",
            date_from: "2026-10-05 00:00:00",
            date_to: "2026-10-06 00:00:00",
            work_entry_type_request_unit: "day",
            can_reschedule: true,
        },
        {
            id: 2,
            display_name: "Half day leave",
            employee_id: 100,
            state: "confirm",
            date_from: "2026-10-07 08:00:00",
            date_to: "2026-10-07 12:00:00",
            work_entry_type_request_unit: "half_day",
            request_duration: "am",
            can_reschedule: true,
        },
        {
            id: 3,
            display_name: "Hour leave",
            employee_id: 100,
            state: "confirm",
            date_from: "2026-10-08 08:00:00",
            date_to: "2026-10-08 10:00:00",
            work_entry_type_request_unit: "hour",
            can_reschedule: true,
        },
    ];
    onRpc("get_mandatory_days", () => ({}));
    onRpc("get_unusual_days", () => ({}));
    onRpc("get_special_days_data", () => ({ bankHolidays: [], mandatoryDays: [] }));
    onRpc("hr.employee", "get_time_off_dashboard_data", () => ({
        allocation_data: {},
        allocations_number: "",
    }));
    onRpc("has_group", () => false);

    await mountView({
        type: "calendar",
        resModel: "hr.leave",
        arch: `
            <calendar js_class="time_off_calendar_dashboard"
                      date_start="date_from"
                      date_stop="date_to"
                      event_open_popup="1"
                      quick_create="0"
                      hide_time="1"
                      mode="month">
                <field name="display_name" string=""/>
                <field name="work_entry_type_id" filters="1" invisible="1" color="color"/>
                <field name="state" invisible="1"/>
            </calendar>`,
    });

    // Full-day and half-day leaves both get the all-day remap and end resize handle on month grid;
    // hour leaves do not get a day-border resize handle on month grid
    expect(".o_event[data-event-id='1'] .fc-event-resizer-end").toHaveCount(1);
    expect(".o_event[data-event-id='2'] .fc-event-resizer-end").toHaveCount(1);
    expect(".o_event[data-event-id='3'] .fc-event-resizer-end").toHaveCount(0);

    // Direct unit check on convertRecordToEvent for hour vs day/half_day on month grid
    const renderer = Object.create(TimeOffCalendarCommonRenderer.prototype);
    renderer.props = {
        model: {
            resModel: "hr.leave",
            scale: "month",
            canEdit: true,
            isDateHidden: () => false,
        },
    };
    const hourEv = renderer.convertRecordToEvent({
        id: 3,
        title: "Hour leave",
        start: luxon.DateTime.fromISO("2026-10-08T08:00:00"),
        end: luxon.DateTime.fromISO("2026-10-08T10:00:00"),
        isAllDay: false,
        rawRecord: { work_entry_type_request_unit: "hour", can_reschedule: true },
    });
    expect(hourEv.durationEditable).toBe(false);
    expect(hourEv.startEditable).toBe(true);
});

test("makeContextDefaults sets 07:00-19:00 request_date_hour defaults on year click", async () => {
    mockTimeZone("Etc/UTC");
    const model = Object.create(TimeOffCalendarModel.prototype);
    model.meta = {
        fieldMapping: {
            date_start: "request_date_hour_from",
            date_stop: "request_date_hour_to",
        },
        fields: {
            request_date_hour_from: { type: "datetime" },
            request_date_hour_to: { type: "datetime" },
        },
        scale: "year",
        context: { employee_id: [100] },
    };
    const ctx = model.makeContextDefaults({
        request_date_hour_from: "2026-01-01",
        request_date_hour_to: "2026-01-01",
    });
    expect(ctx.default_employee_id).toBe(100);
    expect(ctx.default_request_date_hour_from).toBe("2026-01-01 07:00:00");
    expect(ctx.default_request_date_hour_to).toBe("2026-01-01 19:00:00");
});
>>>>>>> 16e4a1ba4d7eb3b47a3536511e70cba1581ba36e
