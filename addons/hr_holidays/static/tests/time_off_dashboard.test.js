import { describe, expect, test } from "@odoo/hoot";
import { click } from "@odoo/hoot-dom";
import { animationFrame, mockDate } from "@odoo/hoot-mock";
import {
    defineModels,
    fields,
    getService,
    models,
    mountWebClient,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { defineHrHolidaysModels } from "./hr_holidays_test_helpers";

describe.current.tags("desktop");

class HrLeave extends models.Model {
    _views = {
        calendar: `
            <calendar js_class="time_off_calendar_dashboard"
                      string="Time Off Request"
                      form_view_id="%(hr_holidays.hr_leave_view_form_dashboard_new_time_off)d"
                      event_open_popup="1"
                      date_start="date_from"
                      date_stop="date_to"
                      quick_create="0"
                      show_unusual_days="1"
                      color="color"
                      hide_time="1"
                      mode="year"
            >
                <field name="name"/>
                <field name="work_entry_type_id" filters="1" invisible="1" color="color"/>
                <field name="state" invisible="1"/>
            </calendar>
        `,
    };

    color = fields.Integer({ related: "work_entry_type_id.color" });
    date_from = fields.Datetime();
    date_to = fields.Datetime();
    department_id = fields.Many2one({ relation: "hr.department" });
    employee_id = fields.Many2one({ relation: "hr.employee" });
    work_entry_type_id = fields.Many2one({ relation: "hr.work.entry.type" });
    holiday_type = fields.Char();
    name = fields.Char();
    number_of_days = fields.Integer();
    state = fields.Char();
}

class HrWorkEntryType extends models.Model {
    name = fields.Char();
    color = fields.Integer();
}

defineHrHolidaysModels();
defineModels([HrLeave, HrWorkEntryType]);

onRpc("hr.employee", "get_time_off_dashboard_data", () => ({
    has_accrual_allocation: true,
    allocation_data: {},
    allocation_request_days_hours: "",
}));
onRpc("hr.employee", "get_mandatory_days", () => ({}));
onRpc("hr.employee", "get_special_days_data", () => ({ mandatoryDays: [], bankHolidays: [] }));
onRpc("hr.leave", "get_unusual_days", () => ({}));
onRpc("hr.leave", "has_access", () => true);
onRpc("hr.work.entry.type", "has_accrual_allocation", () => true);

test(`test employee is passed to get_time_off_dashboard_data`, async () => {
    onRpc("hr.employee", "get_time_off_dashboard_data", ({ kwargs }) => {
        expect.step(kwargs.context.employee_id);
    });

    await mountWebClient();
    await getService("action").doAction({
        id: 1,
        res_model: "hr.leave",
        type: "ir.actions.act_window",
        views: [[false, "calendar"]],
        context: { employee_id: [200] },
        domain: [["employee_id", "in", [200]]],
    });
    expect.verifySteps([200]);
});

test(`test basic rendering`, async () => {
    mockDate("2025-03-18 08:00:00");
    onRpc("hr.employee", "get_mandatory_days", () => ({ "2025-03-17": 5 }));
    onRpc("hr.employee", "get_special_days_data", () => ({
        mandatoryDays: [
            {
                id: -2,
                colorIndex: 5,
                end: "2025-03-17T23:59:59.999999",
                endType: "datetime",
                isAllDay: true,
                start: "2025-03-17T00:00:00",
                startType: "datetime",
                title: "Test Mandatory Day",
            },
        ],
        bankHolidays: [],
    }));

    await mountWebClient();
    await getService("action").doAction({
        id: 1,
        res_model: "hr.leave",
        type: "ir.actions.act_window",
        views: [[false, "calendar"]],
        context: { employee_id: [200] },
        domain: [["employee_id", "in", [200]]],
    });
    expect(`.o_calendar_filter:contains("Legend")`).toHaveCount(1);
    expect(`.o_calendar_filter:contains("To Approve")`).toHaveCount(1);
    expect(`.o_calendar_filter:contains("Mar 17, 2025 : Test Mandatory Day")`).toHaveCount(1);
    expect(`.fc-day.hr_mandatory_day_5[data-date="2025-03-17"]`).toHaveCount(1);
});

test(`side panel special days are updated when changing the period`, async () => {
    mockDate("2025-03-18 08:00:00");
    onRpc("hr.employee", "get_special_days_data", ({ args }) => {
        const year = args[0].slice(0, 4);
        expect.step(`get_special_days_data ${year}`);
        const day = { start: `${year}-05-01T00:00:00`, end: `${year}-05-01T23:59:59` };
        return {
            mandatoryDays: [{ ...day, id: -1, colorIndex: 5, title: `Mandatory ${year}` }],
            bankHolidays: [{ ...day, id: -2, title: `Holiday ${year}` }],
        };
    });

    await mountWebClient();
    await getService("action").doAction({
        id: 1,
        res_model: "hr.leave",
        type: "ir.actions.act_window",
        views: [[false, "calendar"]],
        context: { employee_id: [200] },
        domain: [["employee_id", "in", [200]]],
    });
    expect.verifySteps(["get_special_days_data 2025"]);
    expect(`.o_calendar_filter li:contains("May 1, 2025 : Mandatory 2025")`).toHaveCount(1);
    expect(`.o_calendar_filter li:contains("May 1, 2025 : Holiday 2025")`).toHaveCount(1);

    await click(".o_calendar_button_next");
    await animationFrame();
    await animationFrame();
    expect.verifySteps(["get_special_days_data 2026"]);
    expect(`.o_calendar_filter li:contains("May 1, 2026 : Mandatory 2026")`).toHaveCount(1);
    expect(`.o_calendar_filter li:contains("May 1, 2026 : Holiday 2026")`).toHaveCount(1);
    expect(`.o_calendar_filter li:contains("2025")`).toHaveCount(0);

    // going back uses the cached data, which must still be displayed properly
    await click(".o_calendar_button_prev");
    await animationFrame();
    await animationFrame();
    expect.verifySteps([]);
    expect(`.o_calendar_filter li:contains("May 1, 2025 : Mandatory 2025")`).toHaveCount(1);
    expect(`.o_calendar_filter li:contains("May 1, 2025 : Holiday 2025")`).toHaveCount(1);
});
