import { expect, test } from "@odoo/hoot";
import { runAllTimers } from "@odoo/hoot-mock";
import {
    contains,
    makeMockServer,
    mockService,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { defineHrModels } from "@hr/../tests/hr_test_helpers";

defineHrModels();

// the many2one opens a select dialog instead of a dropdown on mobile
test.tags("desktop");
test("hr_employee_company directly changes company when action_change_company returns false", async () => {
    const { env } = await makeMockServer();
    const companyA = env["res.company"].create({ name: "Company A" });
    const companyB = env["res.company"].create({ name: "Company B" });
    const employeeId = env["hr.employee"].create({
        name: "Moving Employee",
        company_id: companyA,
    });

    onRpc("hr.employee", "action_change_company", ({ args }) => {
        expect.step(`action_change_company:${args[0]}:${args[1]}`);
        return false;
    });

    await mountView({
        type: "form",
        resModel: "hr.employee",
        resId: employeeId,
        arch: `
            <form>
                <field name="name"/>
                <field name="company_id" widget="hr_employee_company"/>
            </form>`,
    });

    await contains(".o_field_widget[name='company_id'] input").edit("Company B", { confirm: false });
    await runAllTimers();
    await contains(".o-autocomplete--dropdown-menu .dropdown-item:contains('Company B')").click();

    expect.verifySteps([`action_change_company:${employeeId}:${companyB}`]);
    expect(".o_field_widget[name='company_id'] input").toHaveValue("Company B");
});

// the many2one opens a select dialog instead of a dropdown on mobile
test.tags("desktop");
test("hr_employee_company opens move wizard and resets input on cancel", async () => {
    const { env } = await makeMockServer();
    const companyA = env["res.company"].create({ name: "Company A" });
    const companyB = env["res.company"].create({ name: "Company B" });
    const employeeId = env["hr.employee"].create({
        name: "Moving Employee",
        company_id: companyA,
    });

    onRpc("hr.employee", "action_change_company", ({ args }) => {
        expect.step(`action_change_company:${args[0]}:${args[1]}`);
        return {
            type: "ir.actions.act_window",
            name: "Move employee to a new company",
            res_model: "hr.employee.company.change.wizard",
            views: [[false, "form"]],
            target: "new",
        };
    });

    mockService("action", {
        async doAction(action, options) {
            expect.step(`doAction:${action.res_model}`);
            if (options?.onClose) {
                await options.onClose();
            }
        },
    });

    await mountView({
        type: "form",
        resModel: "hr.employee",
        resId: employeeId,
        arch: `
            <form>
                <field name="name"/>
                <field name="company_id" widget="hr_employee_company"/>
            </form>`,
    });

    await contains(".o_field_widget[name='company_id'] input").edit("Company B", { confirm: false });
    await runAllTimers();
    await contains(".o-autocomplete--dropdown-menu .dropdown-item:contains('Company B')").click();

    expect.verifySteps([
        `action_change_company:${employeeId}:${companyB}`,
        "doAction:hr.employee.company.change.wizard",
    ]);
    expect(".o_field_widget[name='company_id'] input").toHaveValue("Company A");
});
