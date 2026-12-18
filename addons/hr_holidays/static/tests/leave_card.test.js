import { HrLeave } from "@hr_holidays/../tests/mock_server/mock_models/hr_leave";
import { ResUsers } from "@hr_holidays/../tests/mock_server/mock_models/res_users";
import { defineHrHolidaysModels } from "@hr_holidays/../tests/hr_holidays_test_helpers";
import {
    contains,
    mockService,
    mountView,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { clickDate } from "@web/../tests/views/calendar/calendar_test_helpers";
<<<<<<< 614fd47e350140eee542bccf2c78d69989c8d472
import { describe, test } from "@odoo/hoot";
import { mockDate } from "@odoo/hoot-mock";
import { click, waitFor, waitForNone } from "@odoo/hoot-dom";
||||||| 6062f40f26a2b7071c8b42b9d22dfd7169ebde97
import { describe, test } from "@odoo/hoot";
import { mockDate } from "@odoo/hoot-mock";
import { click, waitFor } from "@odoo/hoot-dom";
=======
import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, mockDate } from "@odoo/hoot-mock";
import { click, waitFor } from "@odoo/hoot-dom";
>>>>>>> 16e4a1ba4d7eb3b47a3536511e70cba1581ba36e
import { user } from "@web/core/user";
import { TimeOffCard } from "@hr_holidays/dashboard/time_off_card";

describe.current.tags("desktop");
defineHrHolidaysModels();

test("Test request creator buttons", async () => {
    mockDate("2024-01-03 12:00:00", 0);
    patchWithCleanup(user, { userId: 100 });

    HrLeave._views = {
        "form,hr_leave_view_form_dashboard_new_time_off": `
            <form>
                <field name="state"/>
                <field name="work_entry_type_id"/>
                <field name="employee_id"/>
                <field name="user_id"/>
                <field name="can_cancel"/>
            </form>
        `,
    };

    HrLeave._records = [
        {
            id: 1,
            state: "confirm",
            work_entry_type_id: 55,
            employee_id: 100,
            user_id: 100,
            date_from: "2024-01-09 09:00:00",
            date_to: "2024-01-09 18:00:00",
        },
        {
            id: 2,
            state: "validate1",
            work_entry_type_id: 55,
            employee_id: 100,
            can_cancel: true,
            user_id: 100,
            date_from: "2024-01-10 09:00:00",
            date_to: "2024-01-10 18:00:00",
        },
    ];

    ResUsers._records = [...ResUsers._records, { id: 100, name: "User 1", employee_id: 100 }];

    onRpc("get_mandatory_days", () => ({}));
    onRpc("get_unusual_days", () => ({}));
    onRpc("get_allocation_data_request", () => ({}));
    onRpc("get_special_days_data", () => ({ bankHolidays: [], mandatoryDays: [] }));
    onRpc("hr.employee", "get_time_off_dashboard_data", () => ({
        allocation_data: {},
        allocations_number: "",
    }));

    await mountView({
        type: "calendar",
        resModel: "hr.leave",
        arch: `
            <calendar js_class="time_off_calendar_dashboard"
                    string="Time Off Request"
                    form_view_id="hr_leave_view_form_dashboard_new_time_off"
                    event_open_popup="true"
                    date_start="date_from"
                    date_stop="date_to"
                    quick_create="0"
                    show_date_picker="0"
                    show_unusual_days="True"
                    hide_time="True"
                    mode="year">
                <field name="display_name" string=""/>
                <field name="work_entry_type_id" filters="1" invisible="1" color="color"/>
                <field name="state" invisible="1"/>
                <field name="is_hatched" invisible="1" />
                <field name="is_striked" invisible="1"/>
            </calendar>`,
        context: user.context,
    });
    await clickDate("2024-01-09");
    await click(".o_calendar_popover_link");
    await waitFor("button:contains(Delete Time Off)");
    await click(".btn-close");
    // the dialog covers the calendar
    await waitForNone(".modal");
    await clickDate("2024-01-10");
    await click(".o_calendar_popover_link");
    await waitFor("button:contains(Cancel Time Off)");
<<<<<<< 614fd47e350140eee542bccf2c78d69989c8d472
});
||||||| 6062f40f26a2b7071c8b42b9d22dfd7169ebde97
})

=======
})

test("TimeOffCard popover opens Allocated, Approved and Pending list views", async () => {
    mockDate("2024-06-15 12:00:00", 0);
    onRpc("has_group", () => true);
    mockService("action", {
        doAction(action) {
            expect.step(`${action.res_model}:${action.name}:${JSON.stringify(action.domain)}`);
        },
    });

    await mountWithCleanup(TimeOffCard, {
        props: {
            name: "Paid Time Off",
            data: {
                accrual_bonus: 0,
                accrual_diff: 0,
                allows_negative: false,
                closest_allocation_duration: false,
                closest_allocation_expire: false,
                closest_allocation_remaining: 0,
                color: 1,
                employee_company: 1,
                employee_country: 233,
                exceeding_duration: 0,
                future_accrual_exceeding_duration: 0,
                holds_changes: false,
                leaves_approved: 2,
                leaves_requested: 1,
                leaves_taken: 2,
                max_allowed_negative: 0,
                max_leaves: 10,
                remaining_leaves: 8,
                total_virtual_excess: 0,
                unit_of_measure: "day",
                virtual_excess_data: {},
                virtual_leaves_taken: 3,
                virtual_remaining_leaves: 7,
            },
            requires_allocation: true,
            holidayStatusId: 55,
            employeeId: 100,
        },
    });
    await animationFrame();

    await contains(".o_timeoff_card_inner").click();
    await waitFor(".o_popover");
    await contains(".o_popover .btn-link:contains('Allocated')").click();
    await contains(".o_popover .btn-link:contains('Approved')").click();
    await contains(".o_popover .btn-link:contains('Pending')").click();

    expect.verifySteps([
        'hr.leave.allocation:My Allocations:[["work_entry_type_id","=",55],["employee_company_id","=",1],"|",["date_to","=",false],["date_to",">=","2024-06-15"],["employee_id","=",100]]',
        'hr.leave:My Time Off:[["state","in",["validate"]],["work_entry_type_id","=",55],["employee_id","=",100]]',
        'hr.leave:My Time Off:[["state","in",["confirm","validate1"]],["work_entry_type_id","=",55],["employee_id","=",100]]',
    ]);
});
>>>>>>> 16e4a1ba4d7eb3b47a3536511e70cba1581ba36e
