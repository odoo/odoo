import { describe, expect, test } from "@odoo/hoot";
import { clickSave, contains, makeMockServer, mountView, onRpc } from "@web/../tests/web_test_helpers";
import { defineHrModels } from "@hr/../tests/hr_test_helpers";

describe.current.tags("desktop");
defineHrModels();

test("changes of the contract of an old version are not proposed to the next versions", async () => {
    const { env } = await makeMockServer();
    const employeeId = env["hr.employee"].create({ name: "Employee" });
    const [oldVersionId] = env["hr.version"].create([
        { employee_id: employeeId, date_version: "2026-01-01" },
        { employee_id: employeeId, date_version: "2026-03-01" },
    ]);
    env["hr.employee"].write([employeeId], { version_id: oldVersionId });
    onRpc("hr.employee", "get_multi_version_changes", ({ kwargs }) => {
        expect.step(Object.keys(kwargs.version_changes));
        return { "Dependent Children": [0, 2] };
    });
    await mountView({
        type: "form",
        resModel: "hr.employee",
        resId: employeeId,
        arch: `
            <form js_class="hr_employee_form">
                <field name="version_id" invisible="1"/>
                <field name="children"/>
                <field name="contract_date_start"/>
                <field name="contract_date_end"/>
                <field name="fixed_term"/>
            </form>`,
    });

    await contains("div[name='contract_date_start'] input").edit("01/01/2026");
    await contains("div[name='contract_date_end'] input").edit("02/28/2026");
    await contains("div[name='fixed_term'] input").check();
    await clickSave();
    expect(".modal").toHaveCount(0);
    expect.verifySteps([]);

    // any other change of the version is proposed to the next versions
    await contains("div[name='children'] input").edit("2");
    await clickSave();
    await contains(".modal-footer button:contains(This version)").click();
    expect.verifySteps([["children"]]);
});
