import { expect, test } from "@odoo/hoot";
import { unload } from "@odoo/hoot-dom";
import { animationFrame, mockSendBeacon } from "@odoo/hoot-mock";
import {
    clickSave,
    contains,
    fields,
    makeMockServer,
    makeServerError,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";

import { defineHrModels } from "@hr/../tests/hr_test_helpers";
import { HrEmployee } from "@hr/../tests/mock_server/mock_models/hr_employee";
import { HrVersion } from "@hr/../tests/mock_server/mock_models/hr_version";

defineHrModels();

test("a new version gets the version changes, the other changes are saved", async () => {
    HrVersion._fields.job_title = fields.Char();
    HrEmployee._fields.job_title = fields.Char({
        related: "version_id.job_title",
        readonly: false,
    });
    // a contract date, shared by the versions of the contract
    HrVersion._fields.contract_date_start = fields.Date();
    HrEmployee._fields.contract_date_start = fields.Date({
        related: "version_id.contract_date_start",
        readonly: false,
    });
    const { env } = await makeMockServer();
    const employeeId = env["hr.employee"].create({ name: "Employee" });
    const versionId = env["hr.version"].create({
        employee_id: employeeId,
        date_version: "2026-01-01",
        job_title: "Developer",
    });
    const nextVersionId = env["hr.version"].create({
        employee_id: employeeId,
        date_version: "2027-01-01",
    });
    env["hr.employee"].write([employeeId], { version_id: versionId });
    let newVersionId = null;

    onRpc("hr.version", "get_version_update_info", ({ args }) => {
        expect.step(["get_version_update_info", args[1]]);
        return {
            selections: ["current", "next_versions", "new_version"],
            next_version_ids: [nextVersionId],
            new_version_date: "2026-12-01",
            version_id: versionId,
            warnings: [],
            version_changes: args[1],
            changes_display: { job_title: ["Developer", "Manager"] },
        };
    });
    onRpc("hr.version", "get_version_update_warnings", () => []);
    onRpc("hr.version", "create_version_from_update", ({ args }) => {
        expect.step(["create_version_from_update", args[1], args[2]]);
        newVersionId = env["hr.version"].create({
            employee_id: employeeId,
            date_version: args[1],
            ...args[2],
        });
        return newVersionId;
    });
    onRpc("hr.employee", "web_save", ({ args }) => {
        expect.step(["web_save", args[1]]);
    });
    onRpc("hr.employee", "web_read", ({ kwargs }) => {
        expect.step(["web_read", kwargs.context.version_id]);
    });

    await mountView({
        type: "form",
        resModel: "hr.employee",
        resId: employeeId,
        arch: `
            <form js_class="hr_employee_form">
                <field name="version_id" invisible="1"/>
                <field name="name"/>
                <field name="job_title"/>
                <field name="contract_date_start"/>
                <field name="work_phone"/>
            </form>`,
    });
    expect.verifySteps([["web_read", undefined]]);

    // a version field, a contract date and an employee field
    await contains(".o_field_widget[name=job_title] input").edit("Manager");
    await contains(".o_field_widget[name=contract_date_start] input").edit("01/01/2026");
    await contains(".o_field_widget[name=work_phone] input").edit("0499");
    await clickSave();
    await contains("#version_update_new_version").click();
    await contains(".modal-footer .btn-primary").click();

    expect.verifySteps([
        // the version changes, but the contract dates
        ["get_version_update_info", { job_title: "Manager" }],
        // the contract dates are saved as usual, on all the versions of the contract, with the
        // changes of the employee
        ["web_save", { contract_date_start: "2026-01-01", work_phone: "0499" }],
        // once saved, the new version is created with the version changes, then opened
        ["create_version_from_update", "2026-12-01", { job_title: "Manager" }],
        ["web_read", newVersionId],
    ]);
});

test("cancelling the version update dialog discards all the changes", async () => {
    HrVersion._fields.job_title = fields.Char();
    HrEmployee._fields.job_title = fields.Char({
        related: "version_id.job_title",
        readonly: false,
    });
    const { env } = await makeMockServer();
    const employeeId = env["hr.employee"].create({ name: "Employee" });
    const versionId = env["hr.version"].create({
        employee_id: employeeId,
        date_version: "2026-01-01",
        job_title: "Developer",
    });
    env["hr.employee"].write([employeeId], { version_id: versionId });

    onRpc("hr.version", "get_version_update_info", ({ args }) => ({
        selections: ["current", "new_version"],
        next_version_ids: [],
        new_version_date: "2026-12-01",
        version_id: versionId,
        warnings: [],
        version_changes: args[1],
        changes_display: { job_title: ["Developer", "Manager"] },
    }));
    onRpc("hr.employee", "web_save", () => {
        expect.step("web_save");
    });

    await mountView({
        type: "form",
        resModel: "hr.employee",
        resId: employeeId,
        arch: `
            <form js_class="hr_employee_form">
                <field name="version_id" invisible="1"/>
                <field name="name"/>
                <field name="job_title"/>
                <field name="work_phone"/>
            </form>`,
    });

    await contains(".o_field_widget[name=job_title] input").edit("Manager");
    await contains(".o_field_widget[name=work_phone] input").edit("0499");
    await clickSave();
    await contains(".modal .btn-close").click();

    expect(".modal").toHaveCount(0);
    expect.verifySteps([]);
    expect(".o_field_widget[name=job_title] input").toHaveValue("Developer");
    expect(".o_field_widget[name=work_phone] input").toHaveValue("");
    expect(".o_form_status_indicator_buttons").not.toBeVisible();
});

async function mountEmployeeWithVersion() {
    HrVersion._fields.job_title = fields.Char();
    HrEmployee._fields.job_title = fields.Char({
        related: "version_id.job_title",
        readonly: false,
    });
    const { env } = await makeMockServer();
    const employeeId = env["hr.employee"].create({ name: "Employee" });
    const versionId = env["hr.version"].create({
        employee_id: employeeId,
        date_version: "2026-01-01",
        job_title: "Developer",
    });
    env["hr.employee"].write([employeeId], { version_id: versionId });
    mockSendBeacon(() => {
        expect.step("sendBeacon");
        return true;
    });
    await mountView({
        type: "form",
        resModel: "hr.employee",
        resId: employeeId,
        arch: `
            <form js_class="hr_employee_form">
                <field name="version_id" invisible="1"/>
                <field name="name"/>
                <field name="job_title"/>
                <field name="work_phone"/>
            </form>`,
    });
}

test("closing the page with version changes asks to stay instead of saving them", async () => {
    await mountEmployeeWithVersion();
    await contains(".o_field_widget[name=job_title] input").edit("Manager");
    const [event] = await unload();
    await animationFrame();
    expect.verifySteps([]);
    expect(event.defaultPrevented).toBe(true);
});

test("closing the page while typing a version change asks to stay instead of saving it", async () => {
    await mountEmployeeWithVersion();
    await contains(".o_field_widget[name=job_title] input").edit("Manager", { confirm: false });
    const [event] = await unload();
    await animationFrame();
    expect.verifySteps([]);
    expect(event.defaultPrevented).toBe(true);
});

test("closing the page without version changes saves them", async () => {
    await mountEmployeeWithVersion();
    await contains(".o_field_widget[name=work_phone] input").edit("0499");
    const [event] = await unload();
    await animationFrame();
    expect.verifySteps(["sendBeacon"]);
    expect(event.defaultPrevented).toBe(false);
});

test("a failed save creates no version, the next save asks again", async () => {
    HrVersion._fields.job_title = fields.Char();
    HrEmployee._fields.job_title = fields.Char({
        related: "version_id.job_title",
        readonly: false,
    });
    const { env } = await makeMockServer();
    const employeeId = env["hr.employee"].create({ name: "Employee" });
    const versionId = env["hr.version"].create({
        employee_id: employeeId,
        date_version: "2026-01-01",
        job_title: "Developer",
    });
    env["hr.employee"].write([employeeId], { version_id: versionId });
    let failSave = true;

    onRpc("hr.version", "get_version_update_info", ({ args }) => {
        expect.step("get_version_update_info");
        return {
            selections: ["current", "new_version"],
            next_version_ids: [],
            new_version_date: "2026-12-01",
            version_id: versionId,
            warnings: [],
            version_changes: args[1],
            changes_display: { job_title: ["Developer", "Manager"] },
        };
    });
    onRpc("hr.version", "get_version_update_warnings", () => []);
    onRpc("hr.version", "create_version_from_update", ({ args }) => {
        expect.step("create_version_from_update");
        return env["hr.version"].create({
            employee_id: employeeId,
            date_version: args[1],
            ...args[2],
        });
    });
    onRpc("hr.employee", "web_save", () => {
        expect.step("web_save");
        if (failSave) {
            throw makeServerError({ message: "Save failed" });
        }
    });

    await mountView({
        type: "form",
        resModel: "hr.employee",
        resId: employeeId,
        arch: `
            <form js_class="hr_employee_form">
                <field name="version_id" invisible="1"/>
                <field name="name"/>
                <field name="job_title"/>
                <field name="work_phone"/>
            </form>`,
    });

    await contains(".o_field_widget[name=job_title] input").edit("Manager");
    await contains(".o_field_widget[name=work_phone] input").edit("0499");
    expect.errors(1);
    await clickSave();
    await contains("#version_update_new_version").click();
    await contains(".modal-footer .btn-primary").click();
    await contains(".modal .o_error_dialog .btn-primary").click();
    expect.verifyErrors(["Save failed"]);
    // the save failed: no version created, the changes are kept
    expect.verifySteps(["get_version_update_info", "web_save"]);
    expect(".o_field_widget[name=job_title] input").toHaveValue("Manager");

    // saving again asks again, the same new version can be chosen
    failSave = false;
    await clickSave();
    await contains("#version_update_new_version").click();
    await contains(".modal-footer .btn-primary").click();
    expect.verifySteps(["get_version_update_info", "web_save", "create_version_from_update"]);
});
