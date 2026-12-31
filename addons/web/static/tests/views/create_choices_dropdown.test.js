import { expect, test } from "@odoo/hoot";
import { mockDate } from "@odoo/hoot-mock";
import {
    contains,
    defineActions,
    defineModels,
    fields,
    getService,
    mockService,
    models,
    mountView,
    mountWithCleanup,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { registry } from "@web/core/registry";
import { WebClient } from "@web/webclient/webclient";

class Foo extends models.Model {
    name = fields.Char();
    date = fields.Datetime();
    _records = [{ id: 1, name: "Template A", date: "2017-01-25 10:00:00" }];
    _views = {
        form: `<form create_choices="get_create_choices"><field name="name"/></form>`,
        list: `<list create_choices="get_create_choices"><field name="name"/></list>`,
        kanban: `
            <kanban create_choices="get_create_choices">
                <templates><t t-name="card"><field name="name"/></t></templates>
            </kanban>`,
        calendar: `<calendar create_choices="get_create_choices" date_start="date" mode="day"/>`,
    };
}

class User extends models.Model {
    _name = "res.users";

    has_group() {
        return true;
    }
}

defineModels([Foo, User]);

const CHOICES = {
    new_label: "New Foo",
    choices: [
        {
            key: 1,
            name: "Template A",
            method: "action_create_from_template",
            args: [[1]],
            res_model: "foo",
            res_id: 1,
            can_edit: true,
            can_delete: true,
        },
        { key: "wizard", name: "Wizard", description: "Asks first", method: "action_wizard" },
        { key: "report", name: "Report", action: "foo.action_report", context: { from: "report" } },
        { key: "named", name: "Named", context: { default_name: "Named foo" } },
    ],
    view_more: false,
};

test("list: New stays a plain button while there is nothing to choose", async () => {
    onRpc("foo", "get_create_choices", () => ({ new_label: "New Foo", choices: [] }));
    await mountView({
        resModel: "foo",
        type: "list",
        createRecord: () => expect.step("createRecord"),
    });
    expect(".o_list_button_add").not.toHaveClass("dropdown-toggle");
    await contains(".o_list_button_add").click();
    expect.verifySteps(["createRecord"]);
});

test("kanban: pick a template, a wizard or an action from New", async () => {
    onRpc("foo", "get_create_choices", ({ kwargs }) => {
        expect(kwargs.context.default_project).toBe(7, {
            message: "the choices are computed in the view's context",
        });
        return CHOICES;
    });
    onRpc("foo", "action_create_from_template", ({ args }) => {
        expect.step(`action_create_from_template ${args[0]}`);
        return 2;
    });
    onRpc("foo", "action_wizard", () => ({ type: "ir.actions.act_window", res_model: "wizard" }));
    onRpc("unlink", () => expect.step("unlink"));
    mockService("action", {
        doAction(action, { additionalContext } = {}) {
            expect.step(["doAction", action.res_model || action, additionalContext]);
        },
        switchView(viewType, { resId }) {
            expect.step(`switchView ${viewType} ${resId}`);
        },
    });
    await mountView({ resModel: "foo", type: "kanban", context: { default_project: 7 } });

    await contains(".o-kanban-button-new.dropdown-toggle").click();
    expect(".o-dropdown-item").toHaveCount(5);
    expect(".o_create_choice_new").toHaveText("New Foo");
    expect(".o_create_choice:contains(Wizard) small").toHaveText("Asks first");
    expect(".o_create_choice_actions button").toHaveCount(2, {
        message: "only the template can be edited or deleted",
    });

    await contains(".o_create_choice:contains(Template A)").click();
    expect.verifySteps(["action_create_from_template 1", "switchView form 2"]);

    await contains(".o-kanban-button-new").click();
    await contains(".o_create_choice:contains(Wizard)").click();
    expect.verifySteps([["doAction", "wizard", undefined]]);

    await contains(".o-kanban-button-new").click();
    await contains(".o_create_choice:contains(Report)").click();
    expect.verifySteps([["doAction", "foo.action_report", { from: "report" }]]);

    await contains(".o-kanban-button-new").click();
    await contains(".o_create_choice:contains(Template A)").hover();
    await contains(".o_create_choice_actions button[data-icon='edit']").click();
    expect.verifySteps([["doAction", "foo", undefined]]);

    await contains(".o_create_choice_actions button[data-icon='delete']").click();
    expect(".modal-footer .btn-primary").toHaveText("Delete");
    await contains(".modal-footer .btn-primary").click();
    expect.verifySteps(["unlink", ["doAction", "soft_reload", undefined]]);
});

test.tags("desktop");
test("a choice with a context starts the record it creates, and only that one", async () => {
    defineActions([
        { id: 1, name: "Foo", res_model: "foo", views: [[false, "list"], [false, "form"]] },
    ]);
    onRpc("foo", "get_create_choices", () => CHOICES);
    onRpc("foo", "onchange", ({ kwargs }) => {
        expect.step(`onchange ${kwargs.context.default_name}`);
    });
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);

    await contains(".o_list_button_add").click();
    await contains(".o_create_choice:contains(Named)").click();
    expect.verifySteps(["onchange Named foo"]);
    expect(".o_breadcrumb").toHaveText("Foo\nNew");
    expect(".o_field_widget[name=name] input").toHaveValue("Named foo");

    await contains(".o_form_button_create").click();
    await contains(".o_create_choice_new").click();
    expect.verifySteps(["onchange undefined"]);
    expect(".o_field_widget[name=name] input").toHaveValue("", {
        message: "the blank row of the form opened from the list starts blank",
    });

    await contains(".o_form_button_create").click();
    await contains(".o_create_choice:contains(Named)").click();
    expect.verifySteps(["onchange Named foo"]);
    expect(".o_field_widget[name=name] input").toHaveValue("Named foo");
});

test("form: an edited record is saved before a template is used, and kept if it can't be", async () => {
    Foo._views = {
        form: `<form create_choices="get_create_choices"><field name="name" required="1"/></form>`,
    };
    defineActions([{ id: 1, name: "Foo", res_model: "foo", res_id: 1, views: [[false, "form"]] }]);
    onRpc("foo", "get_create_choices", () => CHOICES);
    onRpc("foo", "web_save", () => expect.step("web_save"));
    onRpc("foo", "action_create_from_template", () => {
        expect.step("action_create_from_template");
        return 1;
    });
    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);

    await contains(".o_field_widget[name=name] input").clear();
    await contains(".o_form_button_create").click();
    await contains(".o_create_choice:contains(Template A)").click();
    expect.verifySteps([]);
    expect(".o_field_widget[name=name]").toHaveClass("o_field_invalid");

    await contains(".o_field_widget[name=name] input").edit("Edited");
    await contains(".o_form_button_create").click();
    await contains(".o_create_choice:contains(Template A)").click();
    expect.verifySteps(["web_save", "action_create_from_template"]);
});

test.tags("desktop");
test("list: View More lists the choices left out of the dropdown", async () => {
    onRpc("foo", "get_create_choices", () => ({
        new_label: false,
        choices: [CHOICES.choices[0]],
        view_more: { title: "All templates", domain: [], context: {}, method: "action_create_from_template" },
    }));
    onRpc("foo", "action_create_from_template", ({ args }) => {
        expect.step(`action_create_from_template ${args[0]}`);
        return 1;
    });
    mockService("action", {
        switchView(viewType, { resId }) {
            expect.step(`switchView ${viewType} ${resId}`);
        },
    });
    await mountView({ resModel: "foo", type: "list" });
    await contains(".o_list_button_add").click();
    expect(".o_create_choice_new").toHaveCount(0, { message: "new_label is false: no blank row" });

    await contains(".o_create_choice_view_more").click();
    expect(".modal-title").toHaveText("All templates");
    await contains(".modal .o_data_row .o_data_cell").click();
    expect.verifySteps(["action_create_from_template 1", "switchView form 1"]);
});

test.tags("desktop");
test("calendar: the choices get the focused day as default dates", async () => {
    registry.category("actions").add("foo.report", ({ context }) => {
        expect.step([context.default_date.slice(0, 10), context.from]);
    });
    onRpc("foo", "get_create_choices", () => ({
        ...CHOICES,
        choices: [
            CHOICES.choices[1],
            {
                key: "report",
                name: "Report",
                action: { type: "ir.actions.client", tag: "foo.report" },
                context: { from: "report" },
            },
            CHOICES.choices[3],
        ],
    }));
    onRpc("foo", "action_wizard", ({ kwargs }) => {
        expect.step(kwargs.context.default_date.slice(0, 10));
        return { type: "ir.actions.act_window_close" };
    });
    mockService("action", {
        switchView(viewType, { createContext }) {
            expect.step([viewType, createContext.default_date.slice(0, 10), createContext.default_name]);
        },
    });
    mockDate("2017-01-25T08:00:00", 0);
    await mountView({ resModel: "foo", type: "calendar" });
    await contains(".o_calendar_button_new").click();
    await contains(".o_create_choice:contains(Wizard)").click();
    await contains(".o_calendar_button_new").click();
    await contains(".o_create_choice:contains(Report)").click();
    await contains(".o_calendar_button_new").click();
    await contains(".o_create_choice:contains(Named)").click();
    expect.verifySteps([
        "2017-01-25",
        ["2017-01-25", "report"],
        ["form", "2017-01-25", "Named foo"],
    ]);

    await contains(".o_calendar_button_next").click();
    await contains(".o_calendar_button_new").click();
    await contains(".o_create_choice:contains(Report)").click();
    expect.verifySteps([["2017-01-26", "report"]]);
});
