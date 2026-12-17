import { defineHrModels } from "@hr/../tests/hr_test_helpers";
import { describe, expect, test } from "@odoo/hoot";
import {
    contains,
    makeMockServer,
    mockService,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineHrModels();

test("another company is set directly, or through the move dialog", async () => {
    const { env } = await makeMockServer();
    const [companyA] = env["res.company"].create([{ name: "Company A" }, { name: "Company B" }]);
    const employeeId = env["hr.employee"].create({ name: "Employee", company_id: companyA });
    let action = { type: "ir.actions.act_window", name: "Move" };
    onRpc("hr.employee", "action_change_company", () => action);
    mockService("action", {
        doAction(request) {
            expect.step(request.name);
        },
    });
    await mountView({
        type: "form",
        resModel: "hr.employee",
        resId: employeeId,
        arch: `<form><field name="company_id" widget="hr_employee_company"/></form>`,
    });
    const selectCompanyB = async () => {
        await contains("[name=company_id] input").edit("Company B", { confirm: false });
        await contains(".o-autocomplete--dropdown-item:contains(Company B)").click();
    };

    await selectCompanyB();
    expect.verifySteps(["Move"]);
    expect("[name=company_id] input").toHaveValue("Company A");

    action = false;
    await selectCompanyB();
    expect.verifySteps([]);
    expect("[name=company_id] input").toHaveValue("Company B");
});
