import { expect, test } from "@odoo/hoot";
import { animationFrame, hover } from "@odoo/hoot-dom";
import { Component, xml } from "@odoo/owl";
import { useSubEnv } from "@web/owl2/utils";
import {
    contains,
    defineModels,
    fields,
    mockService,
    models,
    mountWithCleanup,
    onRpc,
} from "@web/../tests/web_test_helpers";

import { NewFromTemplateDropdown } from "@web/views/view_components/new_from_template_dropdown";

class Template extends models.Model {
    _name = "template.model";

    name = fields.Char();
    is_template = fields.Boolean();

    _records = [
        { id: 1, name: "Template A", is_template: true },
        { id: 2, name: "Template B", is_template: true },
        { id: 3, name: "Not a template", is_template: false },
    ];

    has_access() {
        return true;
    }
}

defineModels([Template]);

async function mountNewFromTemplateDropdown(props = {}, { viewType } = {}) {
    class Parent extends Component {
        static components = { NewFromTemplateDropdown };
        static template = xml`<NewFromTemplateDropdown t-props="this.dropdownProps"/>`;
        setup() {
            if (viewType) {
                useSubEnv({ config: { ...this.env.config, viewType } });
            }
        }
        get dropdownProps() {
            return {
                newButtonClasses: "btn btn-primary o_new_button",
                newItemLabel: "New Record",
                resModel: "template.model",
                domain: [["is_template", "=", true]],
                onCreate: () => expect.step("create"),
                onSelectTemplate: (template) => expect.step(`select ${template.name}`),
                ...props,
            };
        }
    }
    await mountWithCleanup(Parent);
}

test("is a plain button when there is no template", async () => {
    await mountNewFromTemplateDropdown({ domain: [["id", "=", 0]] });

    expect(".o_new_button").toHaveCount(1);
    expect(".o_new_button").toHaveText("New");
    expect(".o_new_button").not.toHaveClass("dropdown-toggle");

    await contains(".o_new_button").click();
    expect.verifySteps(["create"]);
});

test("is a dropdown to create a blank record or from a template", async () => {
    await mountNewFromTemplateDropdown();

    expect(".o_new_button").toHaveClass("dropdown-toggle");
    await contains(".o_new_button").click();
    expect("button.dropdown-item.o_new_from_template_dropdown_new").toHaveText("New Record");
    expect("span.dropdown-item.o_new_from_template_dropdown_item").toHaveCount(2, {
        message: "Only the records matching the domain are listed",
    });

    await contains("span.dropdown-item:contains('Template B')").click();
    expect.verifySteps(["select Template B"]);

    await contains(".o_new_button").click();
    await contains("button.dropdown-item.o_new_from_template_dropdown_new").click();
    expect.verifySteps(["create"]);
});

test("loads the templates with a custom loader", async () => {
    await mountNewFromTemplateDropdown({
        loadTemplates: (cachedOrm) =>
            cachedOrm.searchRead("template.model", [["id", "=", 3]], ["id", "name"]),
    });

    await contains(".o_new_button").click();
    expect("span.dropdown-item.o_new_from_template_dropdown_item").toHaveCount(1);
    expect("span.dropdown-item.o_new_from_template_dropdown_item").toHaveText("Not a template");
});

test("templates can be edited and deleted from the dropdown", async () => {
    onRpc("template.model", "unlink", ({ args }) => {
        expect.step(`unlink ${args[0]}`);
    });
    mockService("action", {
        doAction(action) {
            if (action.res_model === "template.model") {
                expect.step(`open ${action.res_id}`);
            }
        },
    });
    await mountNewFromTemplateDropdown();

    await contains(".o_new_button").click();
    await hover("span.dropdown-item:contains('Template A')");
    await animationFrame();
    await contains(".o_template_icon_group:first > button[data-icon='edit']").click();
    expect.verifySteps(["open 1"]);

    // The actions don't select the row, so the dropdown is still open
    await contains(".o_template_icon_group:first > button[data-icon='delete']").click();
    expect(".modal-body").toHaveCount(1);
    await contains(".modal-footer .btn-primary").click();
    expect.verifySteps(["unlink 1"]);
});

test("edit and delete actions follow the access rights on the templates", async () => {
    onRpc("has_access", ({ args: [ids, operation] }) => {
        expect.step(`has_access ${operation} on ${ids}`);
        return operation === "write";
    });
    await mountNewFromTemplateDropdown();
    expect.verifySteps(["has_access write on 1,2", "has_access unlink on 1,2"]);

    await contains(".o_new_button").click();
    expect(".o_template_icon_group button[data-icon='edit']").toHaveCount(2);
    expect(".o_template_icon_group button[data-icon='delete']").toHaveCount(0);
});

test("access rights are not asked when there is no template", async () => {
    onRpc("has_access", () => expect.step("has_access"));
    await mountNewFromTemplateDropdown({ domain: [["id", "=", 0]] });
    expect.verifySteps([]);
});

test("the button takes the classes of the current view's New button", async () => {
    await mountNewFromTemplateDropdown({ newButtonClasses: undefined }, { viewType: "kanban" });
    expect("button.btn.btn-primary.o-kanban-button-new.dropdown-toggle").toHaveCount(1);
});

test("the plain button can be made available offline", async () => {
    await mountNewFromTemplateDropdown({ domain: [["id", "=", 0]], availableOffline: true });
    expect(".o_new_button").toHaveAttribute("data-available-offline");
});

test("the plain button is not available offline by default", async () => {
    await mountNewFromTemplateDropdown({ domain: [["id", "=", 0]] });
    expect(".o_new_button").not.toHaveAttribute("data-available-offline");
});

test("shows a limited number of templates followed by View More", async () => {
    await mountNewFromTemplateDropdown({
        limit: 1,
        onViewMore: () => expect.step("view more"),
    });

    await contains(".o_new_button").click();
    expect("span.dropdown-item.o_new_from_template_dropdown_item").toHaveCount(1);
    await contains(".o_new_from_template_dropdown_view_more").click();
    expect.verifySteps(["view more"]);
});
