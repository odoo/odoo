import { test, expect } from "@odoo/hoot";
import { mockDate, mockTimeZone } from "@odoo/hoot-mock";
import { mountView, models, defineModels } from "@web/../tests/web_test_helpers";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";

class HrEmployee extends models.ServerModel {
    _name = "hr.employee";
}
defineMailModels();
defineModels([HrEmployee]);

test("Show Time Off before Work Location", async () => {
    HrEmployee._records = [
        {
            id: 1,
            name: "Employee test",
            work_location_name: "Office 1",
            work_location_type: "office",
            show_hr_icon_display: true,
            hr_icon_display: "presence_holiday_absent",
            leave_date_to: "2025-01-06 00:00:00",
        },
    ];
    await mountView({
        resModel: "hr.employee",
        type: "form",
        resId: 1,
        arch: `
            <form>
                <field name="hr_icon_display" widget="hr_presence_status"/>
            </form>`,
    });
    expect(".o_employee_availability[data-icon='business']").toHaveCount(0);
    expect(".o_employee_availability[data-icon='travel']").toBeVisible();
    expect(".o_employee_availability[data-icon='travel']").toHaveAttribute(
        "title",
        "On leave, back on Jan 6, 2025"
    );
    expect(".o_employee_availability[data-icon='travel']").toHaveClass("o_icon_employee_absent");
});

test("Show back at time when back later today", async () => {
    mockDate("2025-01-06 10:00:00");
    mockTimeZone(0);
    HrEmployee._records = [
        {
            id: 1,
            name: "Employee test",
            show_hr_icon_display: true,
            hr_icon_display: "presence_holiday_absent",
            leave_back_datetime: "2025-01-06 13:00:00",
            leave_date_to: "2025-01-06",
        },
    ];
    await mountView({
        resModel: "hr.employee",
        type: "form",
        resId: 1,
        arch: `
            <form>
                <field name="hr_icon_display" widget="hr_presence_status"/>
            </form>`,
    });
    expect(".o_employee_availability[data-icon='travel']").toHaveAttribute(
        "title",
        /^On leave, back at 1:00\sPM$/
    );
});

test("Show back in the afternoon after a morning half day", async () => {
    mockDate("2025-01-06 10:00:00");
    HrEmployee._records = [
        {
            id: 1,
            name: "Employee test",
            show_hr_icon_display: true,
            hr_icon_display: "presence_holiday_absent",
            leave_back_datetime: "2025-01-06 12:00:00",
            leave_back_in_afternoon: true,
            leave_date_to: "2025-01-06",
        },
    ];
    await mountView({
        resModel: "hr.employee",
        type: "form",
        resId: 1,
        arch: `
            <form>
                <field name="hr_icon_display" widget="hr_presence_status"/>
            </form>`,
    });
    expect(".o_employee_availability[data-icon='travel']").toHaveAttribute(
        "title",
        "On leave, back in the afternoon"
    );
});
