import { describe, expect, test } from "@odoo/hoot";
import { defineModels, fields, models, mountView } from "@web/../tests/web_test_helpers";
import {
    checkDatasets,
    checkLabels,
    clickSort,
    selectMode,
} from "@web/../tests/views/graph/graph_test_helpers";
import { defineHrHolidaysModels } from "./hr_holidays_test_helpers";

describe.current.tags("desktop");

class HrLeaveReport extends models.Model {
    _name = "hr.leave.report";

    employee_id = fields.Many2one({ relation: "hr.employee" });
    leave_type = fields.Selection({
        selection: [
            ["allocation", "Allocation"],
            ["request", "Time Off"],
        ],
    });
    number_of_days = fields.Float();
    number_of_hours = fields.Float();

    // Jane first by days, Richard first by days + hours
    _records = [
        { employee_id: 100, leave_type: "allocation", number_of_days: 1, number_of_hours: 9 },
        { employee_id: 200, leave_type: "allocation", number_of_days: 2, number_of_hours: 3 },
    ];
}

defineHrHolidaysModels();
defineModels([HrLeaveReport]);

test("sorted bar graph only uses the displayed measure", async () => {
    // pie loads both measures, bar only displays the first one
    const view = await mountView({
        type: "graph",
        resModel: "hr.leave.report",
        arch: `<graph js_class="hr_holidays_graph" type="pie"><field name="employee_id"/><field name="leave_type"/></graph>`,
        context: { graph_measure: ["number_of_days", "number_of_hours"] },
    });
    await selectMode("bar");
    await clickSort("desc");
    checkLabels(view, ["Jane", "Richard"]);
    checkDatasets(view, "data", { data: [2, 1] });
});

test("hr_holidays_graph renders stacked bar without pie/line buttons and sorts cleanly", async () => {
    const view = await mountView({
        type: "graph",
        resModel: "hr.leave.report",
        arch: `
            <graph string="Time off Summary" stacked="1" js_class="hr_holidays_graph">
                <field name="employee_id"/>
                <field name="leave_type"/>
                <field name="number_of_days" type="measure"/>
                <field name="number_of_hours"/>
            </graph>`,
    });
    expect(".o_graph_canvas_container").toHaveCount(1);
    expect("button[data-mode='bar']").toHaveCount(1);
    expect("button[data-mode='bar']").toHaveClass("active");
    expect("button[data-mode='pie']").toHaveCount(0);
    expect("button[data-mode='line']").toHaveCount(0);
    await clickSort("asc");
    checkLabels(view, ["Richard", "Jane"]);
    await clickSort("desc");
    checkLabels(view, ["Jane", "Richard"]);
    checkDatasets(view, "data", { data: [2, 1] });
});
