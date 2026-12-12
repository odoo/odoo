import { describe, expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import { AccountAnalyticAccount } from "@analytic/../tests/mock_server/mock_models/account_analytic_account";
import { clickSave, contains, fieldInput, mountView, onRpc } from "@web/../tests/web_test_helpers";

import { defineTimesheetModels, ProjectProject } from "./hr_timesheet_models";

defineTimesheetModels();
describe.current.tags("desktop");

test("project.project (form): removing the analytic account requires confirmation on save", async () => {
    AccountAnalyticAccount._records = [{ id: 101, name: "Test Analytic Account" }];
    ProjectProject._records = [
        { id: 1, name: "Project 1", allow_timesheets: true, account_id: 101 },
    ];
    onRpc("web_save", ({ method }) => expect.step(method));

    await mountView({
        resModel: "project.project",
        resId: 1,
        type: "form",
        arch: `
            <form js_class="project_project_form">
                <group>
                    <field name="name"/>
                    <field name="account_id"/>
                    <field name="allow_timesheets"/>
                </group>
            </form>`,
    });

    await fieldInput("account_id").clear({ confirm: "blur" });
    await clickSave();
    await waitFor(".modal-body");
    expect.verifySteps([]);

    await contains(".modal-footer .btn-primary").click();
    expect.verifySteps(["web_save"]);
});
