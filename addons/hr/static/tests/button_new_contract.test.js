import { describe, expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import { mockDate } from "@odoo/hoot-mock";
import { contains, makeMockServer, mountView, onRpc } from "@web/../tests/web_test_helpers";
import { defineHrModels } from "@hr/../tests/hr_test_helpers";

defineHrModels();
describe.current.tags("desktop");

async function createEmployeesWithContract(contractDateEnd) {
    const { env } = await makeMockServer();
    const [employeeId, flexiId] = ["Employee", "Flexi Employee"].map((name) => {
        const id = env["hr.employee"].create({ name });
        const versionId = env["hr.version"].create({
            employee_id: id,
            date_version: "2025-12-01",
            contract_date_start: "2025-12-01",
            contract_date_end: contractDateEnd,
        });
        env["hr.employee"].write([id], { version_id: versionId });
        return id;
    });
    // called by the hr_payroll patch of the form controller when a versioned field changes
    onRpc("hr.version", "action_check_version_status", () => ({ is_last_version: false, valid_payslips_count: 0 }));
    return { env, employeeId, flexiId };
}

function createNewVersion(env, employeeId, flexiId, date, contractDateEnd = false) {
    // as create_contract and create_version do: a new contract, left out of contract for a flexi-job, that the form
    // then displays
    const newVersionId = env["hr.version"].create({
        employee_id: employeeId,
        date_version: date,
        contract_date_start: employeeId === flexiId ? false : date,
        contract_date_end: employeeId === flexiId ? false : contractDateEnd,
    });
    env["hr.employee"].write([employeeId], { version_id: newVersionId });
    return newVersionId;
}

function expectContractDates(start, end) {
    expect("div[name='contract_date_start'] .o_input").toHaveValue(start);
    expect("div[name='contract_date_end'] .o_input").toHaveValue(end);
}

const arch = `
    <form js_class="hr_employee_form">
        <field name="version_id" invisible="1"/>
        <field name="contract_date_start"/>
        <field name="contract_date_end"/>
        <widget name="button_new_contract"/>
    </form>`;

test("new contract left out of contract opens unsaved, with its start date and without end date", async () => {
    mockDate("2026-01-15 10:00:00");
    const { env, employeeId, flexiId } = await createEmployeesWithContract("2025-12-31");
    onRpc("hr.version", "check_contract_finished", () => true);
    onRpc("hr.employee", "check_no_existing_contract", () => true);
    onRpc("hr.employee", "create_contract", ({ args: [[id], date] }) => {
        expect.step(`create_contract ${id} ${date}`);
        return createNewVersion(env, id, flexiId, date);
    });
    await mountView({ type: "form", resModel: "hr.employee", resId: employeeId, resIds: [employeeId, flexiId], arch });

    // any other contract is created with its start date
    await contains("button:contains(New Contract)").click();
    await contains(".o_datetime_picker .o_date_item_cell.o_today").click();
    await waitFor("div[name='contract_date_start'] .o_input:value(01/15/2026)");
    expect.verifySteps([`create_contract ${employeeId} 2026-01-15`]);
    expect(".o_form_saved").toHaveCount(1);
    expectContractDates("01/15/2026", "");
    expect(env["hr.employee"].read([employeeId], ["contract_date_start", "contract_date_end"])).toEqual([
        { id: employeeId, contract_date_start: "2026-01-15", contract_date_end: false },
    ]);

    await contains(".o_pager_next").click();
    await contains("button:contains(New Contract)").click();
    await contains(".o_datetime_picker .o_date_item_cell.o_today").click();
    await waitFor(".o_form_dirty");
    expect.verifySteps([`create_contract ${flexiId} 2026-01-15`]);
    expectContractDates("01/15/2026", "");
});

test("new contract of the end of contract dialog left out of contract opens unsaved, with its start date and without end date", async () => {
    const { env, employeeId, flexiId } = await createEmployeesWithContract("2025-12-31");
    onRpc("hr.employee", "create_version", ({ args: [id, values], kwargs }) => {
        expect.step(
            `create_version ${id} ${values.contract_date_start} ${values.contract_date_end} ${kwargs.context.from_contract_end_dialog}`
        );
        return createNewVersion(env, id, flexiId, values.date_version, values.contract_date_end);
    });
    await mountView({ type: "form", resModel: "hr.employee", resId: employeeId, resIds: [employeeId, flexiId], arch });

    const startNewContract = async () => {
        await contains("div[name='contract_date_end'] .o_input").click();
        await contains("div[name='contract_date_end'] input").edit("12/24/2025");
        await contains(".o_form_button_save").click();
        await contains(".modal #reason_new_contract").click();
        await contains(".modal-footer button:contains(New Contract)").click();
    };

    // any other contract is created with its start date and the former end date of the shortened contract
    await startNewContract();
    await waitFor("div[name='contract_date_start'] .o_input:value(12/25/2025)");
    expect.verifySteps([`create_version ${employeeId} 2025-12-25 2025-12-31 true`]);
    expect(".o_form_saved").toHaveCount(1);
    expectContractDates("12/25/2025", "12/31/2025");
    expect(env["hr.employee"].read([employeeId], ["contract_date_start", "contract_date_end"])).toEqual([
        { id: employeeId, contract_date_start: "2025-12-25", contract_date_end: "2025-12-31" },
    ]);

    await contains(".o_pager_next").click();
    await startNewContract();
    await waitFor(".o_form_dirty");
    expect.verifySteps([`create_version ${flexiId} 2025-12-25 2025-12-31 true`]);
    expectContractDates("12/25/2025", "");
});
