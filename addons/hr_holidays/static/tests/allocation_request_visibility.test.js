import { describe, expect, test } from "@odoo/hoot";
import { mountView, onRpc } from "@web/../tests/web_test_helpers";
import { HrLeaveAllocation } from "./mock_server/mock_models/hr_leave_allocation";
import { defineHrHolidaysModels } from "./hr_holidays_test_helpers";

describe.current.tags("desktop");

defineHrHolidaysModels();

onRpc("has_group", () => true);
onRpc("hr.employee", "get_time_off_dashboard_data", () => ({
    allocation_data: {},
    allocations_number: "",
}));
onRpc("hr.employee", "get_mandatory_days", () => ({}));
onRpc("hr.employee", "get_special_days_data", () => ({ mandatoryDays: [], bankHolidays: [] }));
onRpc("hr.leave", "get_unusual_days", () => ({}));

for (const canRequest of [true, false]) {
    describe(`has_requestable_work_entry_type returns ${canRequest}`, () => {
        onRpc("hr.leave.allocation", "has_requestable_work_entry_type", () => canRequest);

        test("calendar New offers allocation requests only when allowed", async () => {
            await mountView({
                type: "calendar",
                resModel: "hr.leave",
                arch: `<calendar js_class="time_off_calendar_dashboard" date_start="date_from" date_stop="date_to" mode="year"/>`,
            });
            expect(".o_control_panel button.btn-primary:contains(New)").toHaveCount(1);
            expect(".o_control_panel .o-dropdown-caret").toHaveCount(canRequest ? 1 : 0);
        });

        test("allocation list New button", async () => {
            await mountView({
                type: "list",
                resModel: "hr.leave.allocation",
                arch: `<list js_class="hr_holidays_payslip_list"><field name="name"/></list>`,
            });
            expect(".o_list_button_add").toHaveCount(canRequest ? 1 : 0);
        });

        test("allocation kanban New button", async () => {
            await mountView({
                type: "kanban",
                resModel: "hr.leave.allocation",
                arch: `
                    <kanban js_class="hr_leave_allocation_kanban">
                        <templates><t t-name="card"><field name="name"/></t></templates>
                    </kanban>`,
            });
            expect(".o-kanban-button-new").toHaveCount(canRequest ? 1 : 0);
        });

        test("allocation form New button", async () => {
            HrLeaveAllocation._records = [{ id: 1, name: "Allocation" }];
            await mountView({
                type: "form",
                resModel: "hr.leave.allocation",
                resId: 1,
                arch: `<form js_class="hr_leave_allocation_form"><field name="name"/></form>`,
            });
            expect(".o_form_button_create").toHaveCount(canRequest ? 1 : 0);
        });
    });
}
