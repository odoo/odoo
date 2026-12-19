import { expect, test } from "@odoo/hoot";
import { animationFrame, queryAllTexts } from "@odoo/hoot-dom";
import {
    followRelation,
    getModelFieldSelectorValues,
    openModelFieldSelectorPopover,
} from "@web/../tests/core/tree_editor/condition_tree_editor_test_helpers";
import {
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
    serverState,
} from "../../web_test_helpers";

class Contact extends models.Model {
    email = fields.Char();
    child_ids = fields.One2many({ relation: "contact" });
}

class Lead extends models.Model {
    contact_id = fields.Many2one({ relation: "contact" });
    salesperson_id = fields.Many2one({ relation: "contact" });
    note = fields.Text();
}

class UpdateRecordAction extends models.Model {
    model = fields.Char();
    update_path = fields.Char();
    non_searchable = fields.Char({ searchable: false });
}

defineModels([Contact, Lead, UpdateRecordAction]);

test("readonly", async () => {
    UpdateRecordAction._records = [
        {
            id: 1,
            update_path: "non_searchable",
        },
    ];
    await mountView({
        type: "form",
        resModel: "update.record.action",
        resId: 1,
        arch: /* xml */ `
            <form>
                <field name="update_path" widget="field_selector" readonly="1"/>
            </form>
        `,
    });
    expect(".o_field_widget[name='update_path']").toHaveText("non_searchable");
    expect(".o_field_widget[name='update_path']").toHaveClass(
        "o_field_widget o_readonly_modifier o_field_field_selector"
    );
    expect(".o_field_widget[name='update_path'] .o_input").toHaveCount(0);
});

test("required", async () => {
    await mountView({
        type: "form",
        resModel: "update.record.action",
        arch: /* xml */ `
            <form>
                <field name="update_path" widget="field_selector" required="1"/>
            </form>
        `,
    });
    expect(".o_model_field_selector_warning").toHaveCount(1);
    await contains(".o_field_widget[name='update_path'] .o_input").click();
    await contains(".o_model_field_selector_popover_item button:contains('model')").click();
    expect(".o_model_field_selector_warning").toHaveCount(0);
});

test("no specified options", async () => {
    await mountView({
        type: "form",
        resModel: "update.record.action",
        arch: /* xml */ `
            <form>
                <field name="update_path" widget="field_selector"/>
            </form>
        `,
    });
    await contains(".o_field_widget[name='update_path'] .o_input").click();
    expect(queryAllTexts(".o_model_field_selector_popover_item")).toEqual(
        [
            "Created on",
            "Display name",
            "Id",
            "Last Modified on",
            "Model",
            "Non searchable",
            "Update path",
        ],
        { message: "should display fields from same model by default" }
    );
});

test("only_searchable option", async () => {
    await mountView({
        type: "form",
        resModel: "update.record.action",
        arch: /* xml */ `
            <form>
                <field name="update_path" widget="field_selector" options="{'only_searchable': true}"/>
            </form>
        `,
    });
    await contains(".o_field_widget[name='update_path'] .o_input").click();
    expect(queryAllTexts(".o_model_field_selector_popover_item")).toEqual(
        ["Created on", "Display name", "Id", "Last Modified on", "Model", "Update path"],
        { message: "should not display non searchable fields" }
    );
});

test("model option", async () => {
    await mountView({
        type: "form",
        resModel: "update.record.action",
        arch: /* xml */ `
            <form>
                <field name="model"/>
                <field name="update_path" widget="field_selector" options="{'model': 'model'}"/>
            </form>
        `,
    });
    await contains(".o_field_widget[name='update_path'] .o_input").click();
    expect(queryAllTexts(".o_model_field_selector_popover_item")).toEqual(
        [
            "Created on",
            "Display name",
            "Id",
            "Last Modified on",
            "Model",
            "Non searchable",
            "Update path",
        ],
        { message: "should display fields from same model by default" }
    );
    await contains(".o_field_widget[name='model'] .o_input").edit("lead");
    await contains(".o_field_widget[name='update_path'] .o_input").click();
    expect(queryAllTexts(".o_model_field_selector_popover_item")).toEqual(
        ["Contact", "Created on", "Display name", "Id", "Last Modified on", "Note", "Salesperson"],
        { message: "should display fields of the specified model" }
    );
    expect(".o_model_field_selector_popover_item_relation").toHaveCount(2, {
        message: "following relations is supported by default",
    });
    await followRelation();
    await animationFrame();
    expect(queryAllTexts(".o_model_field_selector_popover_item")).toEqual(
        ["Childs", "Created on", "Display name", "Email", "Id", "Last Modified on"],
        { message: "should display fields of the selected relation" }
    );
});

test("follow_relations option", async () => {
    await mountView({
        type: "form",
        resModel: "update.record.action",
        arch: /* xml */ `
            <form>
                <field name="model"/>
                <field name="update_path" widget="field_selector" options="{
                    'model': 'model',
                    'follow_relations': false,
                }"/>
            </form>
        `,
    });
    await contains(".o_field_widget[name='model'] .o_input").edit("lead");
    await contains(".o_field_widget[name='update_path'] .o_input").click();
    expect(queryAllTexts(".o_model_field_selector_popover_item")).toEqual(
        ["Contact", "Created on", "Display name", "Id", "Last Modified on", "Note", "Salesperson"],
        { message: "should display fields of the specified model" }
    );
    expect(".o_model_field_selector_popover_item_relation").toHaveCount(0, {
        message: "should not allow to follow relations",
    });
});

test("allow_properties option", async () => {
    Contact._fields.contact_properties_definition = fields.PropertiesDefinition();
    Lead._fields.lead_properties = fields.Properties({
        definition_record: "contact_id",
        definition_record_field: "contact_properties_definition",
    });

    await mountView({
        type: "form",
        resModel: "update.record.action",
        arch: /* xml */ `
            <form>
                <field name="model"/>
                <field name="update_path" widget="field_selector" options="{
                    'model': 'model',
                    'allow_properties': false,
                }"/>
            </form>
        `,
    });
    await contains(".o_field_widget[name='model'] .o_input").edit("lead");
    await contains(".o_field_widget[name='update_path'] .o_input").click();
    expect(queryAllTexts(".o_model_field_selector_popover_item")).toEqual(
        ["Contact", "Created on", "Display name", "Id", "Last Modified on", "Note", "Salesperson"],
        { message: "should display fields of the specified model, except the properties field" }
    );
});

test("invalid path typed in debug input is discarded", async () => {
    serverState.debug = "1";
    onRpc("onchange", () => expect.step("onchange"));
    UpdateRecordAction._records = [{ id: 1, update_path: "model" }];
    await mountView({
        type: "form",
        resModel: "update.record.action",
        resId: 1,
        arch: /* xml */ `
            <form>
                <field name="update_path" widget="field_selector"/>
            </form>
        `,
    });
    expect(getModelFieldSelectorValues()).toEqual(["Model"]);

    await openModelFieldSelectorPopover();
    await contains(".o_model_field_selector_debug").edit("not_a_field");
    expect(getModelFieldSelectorValues()).toEqual(["not_a_field"]);

    await contains(".o_model_field_selector_popover_close").click();
    expect(getModelFieldSelectorValues()).toEqual(["Model"]);
    expect(".o_model_field_selector_warning").toHaveCount(0);
    expect(".o_form_status_indicator_buttons").toHaveClass("invisible");
    expect.verifySteps([]);
});

test("invalid path typed in debug input is discarded on click away", async () => {
    serverState.debug = "1";
    onRpc("onchange", () => expect.step("onchange"));
    UpdateRecordAction._records = [{ id: 1, update_path: "model" }];
    await mountView({
        type: "form",
        resModel: "update.record.action",
        resId: 1,
        arch: /* xml */ `
            <form>
                <field name="update_path" widget="field_selector"/>
            </form>
        `,
    });
    expect(getModelFieldSelectorValues()).toEqual(["Model"]);

    await openModelFieldSelectorPopover();
    await contains(".o_model_field_selector_debug").edit("not_a_field", { confirm: false });

    // clicking away closes the popover (pointerdown), then blurs the input (change),
    // in the same task
    await contains(".o_form_view").click();
    expect(".o_model_field_selector_popover").toHaveCount(0);
    expect(getModelFieldSelectorValues()).toEqual(["Model"]);
    expect(".o_model_field_selector_warning").toHaveCount(0);
    expect(".o_form_status_indicator_buttons").toHaveClass("invisible");
    expect.verifySteps([]);
});
