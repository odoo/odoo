import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { beforeEach, describe, expect, test } from "@odoo/hoot";
import {
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
    selectFieldDropdownItem,
    toggleActionMenu,
    toggleMenuItem,
} from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");

class AccountAnalyticPlan extends models.Model {
    _name = "account.analytic.plan";

    name = fields.Char();

    _records = [
        { id: 1, name: "Project" },
        { id: 2, name: "Departments" },
    ];
}

class AccountAnalyticAccount extends models.Model {
    _name = "account.analytic.account";

    name = fields.Char();
    active = fields.Boolean({ default: true });
    plan_id = fields.Many2one({ relation: "account.analytic.plan" });
    project_count = fields.Integer();

    _records = [
        { id: 1, name: "Account 1", plan_id: 1, project_count: 1 },
        { id: 2, name: "Account 2", plan_id: 1, project_count: 1 },
    ];
    _views = {
        form: `
            <form js_class="analytic_account_form_view">
                <field name="plan_id"/>
            </form>`,
        list: `
            <list js_class="analytic_account_list_view" multi_edit="1">
                <field name="active" column_invisible="1"/>
                <field name="project_count" column_invisible="1"/>
                <field name="name"/>
                <field name="plan_id"/>
            </list>`,
    };
}

defineMailModels();
defineModels([AccountAnalyticPlan, AccountAnalyticAccount]);

beforeEach(() => {
    onRpc("get_plan_change_warning", () => "Projects are impacted.");
    onRpc("web_save", () => expect.step("save"));
    onRpc("write", ({ args }) => expect.step(["write", args[0]]));
});

test("form: changing the plan asks for a confirmation", async () => {
    await mountView({ resModel: "account.analytic.account", resId: 1, type: "form" });

    await selectFieldDropdownItem("plan_id", "Departments");
    await contains(".o_form_button_save").click();
    expect(".modal-body").toHaveText("Projects are impacted.");
    await contains(".modal-footer .btn:contains(Discard)").click();
    expect(".o_field_widget[name=plan_id] input").toHaveValue("Project");
    expect.verifySteps([]);

    await selectFieldDropdownItem("plan_id", "Departments");
    await contains(".o_form_button_save").click();
    await contains(".modal-footer .btn:contains(Confirm)").click();
    expect(".o_field_widget[name=plan_id] input").toHaveValue("Departments");
    expect.verifySteps(["save"]);
});

test("list: changing the plan in batch asks for a confirmation", async () => {
    await mountView({ resModel: "account.analytic.account", type: "list" });

    await contains(".o_list_view thead .o_list_record_selector input").click();
    await contains(".o_data_row:eq(0) .o_data_cell[name=plan_id]").click();
    await selectFieldDropdownItem("plan_id", "Departments");
    // standard confirmation of the batch edition
    await contains(".modal-footer .btn-primary").click();
    expect(".modal-body").toHaveText("Projects are impacted.");
    expect.verifySteps([]);
    await contains(".modal-footer .btn:contains(Confirm)").click();
    expect.verifySteps([["write", [1, 2]]]);
});

test("list: archiving only mentions timesheets for the accounts of the project plan", async () => {
    onRpc("project.project", "search_read", () => [{ id: 1, account_id: [2, "Account 2"] }]);
    await mountView({ resModel: "account.analytic.account", type: "list", actionMenus: {} });

    await contains(".o_list_view thead .o_list_record_selector input").click();
    await toggleActionMenu();
    await toggleMenuItem("Archive");
    expect(".modal-body:contains(log timesheets)").toHaveCount(1);
    expect(".modal-body:contains(Account 2)").toHaveCount(1);
    expect(".modal-body:contains(Account 1)").toHaveCount(0);
});
