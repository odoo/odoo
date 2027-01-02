import { beforeEach, describe, expect, test } from "@odoo/hoot";
import {
    clickSave,
    contains,
    defineModels,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { defineProjectModels } from "@project/../tests/project_models";
import { ProductProduct, ProjectProject, SaleOrder, SaleOrderLine } from "./project_task_model";

describe.current.tags("desktop");
defineProjectModels();
defineModels([ProjectProject, SaleOrder, SaleOrderLine, ProductProduct]);

const arch = `
    <form js_class="project_project_form">
        <field name="name"/>
        <field name="allow_billable"/>
    </form>
`;

beforeEach(() => {
    ProjectProject._records = [{ id: 1, name: "Billable project", allow_billable: true }];
    onRpc("check_allow_billable_projects", ({ args }) => {
        expect.step(`check_allow_billable_projects ${JSON.stringify(args)}`);
        return false;
    });
    onRpc("web_save", ({ args }) => {
        expect.step(`web_save ${JSON.stringify(args[0])} allow_billable=${args[1].allow_billable}`);
    });
});

test("unticking Billable on an unsaved project saves without checking linked records", async () => {
    await mountView({ resModel: "project.project", type: "form", arch });

    await contains(".o_field_widget[name=name] input").edit("New project");
    await contains(".o_field_widget[name=allow_billable] input").click();
    await contains(".o_field_widget[name=allow_billable] input").click();
    await clickSave();

    expect.verifySteps(["web_save [] allow_billable=false"]);
});

test("unticking Billable on a saved project checks its linked records", async () => {
    await mountView({ resModel: "project.project", type: "form", arch, resId: 1 });

    await contains(".o_field_widget[name=allow_billable] input").click();
    await clickSave();

    expect.verifySteps([
        "check_allow_billable_projects [[1]]",
        "web_save [1] allow_billable=false",
    ]);
});
