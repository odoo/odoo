import { beforeEach, expect, test } from "@odoo/hoot";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { openReport } from "@point_of_sale/../tests/unit/backend/reports/utils";

definePosModels();

beforeEach(() => {
    // Extend the shared report metadata with the filters added by pos_hr.
    onRpc("pos.report", "get_report_info", async ({ parent }) => {
        const info = await parent();
        info.filters.push(
            {
                type: "single_select",
                key: "employee_id",
                model: "hr.employee",
                label: "Employee",
            },
            {
                type: "extra_option",
                key: "employee_wise",
                label: "Export Employee-wise",
                no_reload: true,
            }
        );
        return info;
    });
});

test("filters and unfolds by employee", async () => {
    const report = await openReport();

    await contains("button:contains('Employee')").click();
    await contains(".pos_report_filter.singleselect input").click();
    await contains(".o-autocomplete--dropdown-item:contains('Employee1')").click();
    expect(report.options().employee_id).toBe(3);

    await contains(".line_level_1 .o_report_name_cell").click();
    expect(".line_level_2").toHaveCount(2);
});

test("employee-wise export does not reload the report", async () => {
    const report = await openReport();
    onRpc("pos.report", "get_report_data", () => expect.step("reload"));

    await contains("button:contains('Options')").click();
    await contains(".dropdown-item:contains('Export Employee-wise')").click();
    expect(report.options().employee_wise).toBe(true);
    expect.verifySteps([]);
});
