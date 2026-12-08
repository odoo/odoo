import { expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import {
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
} from "@web/../tests/web_test_helpers";

class Partner extends models.Model {
    char = fields.Char();
    model_name = fields.Char();
    foo = fields.Char({ string: "Foo" });

    _records = [
        { id: 1, char: "", model_name: "partner" },
        { id: 2, char: "", model_name: "partner" },
        { id: 3, char: "foo", model_name: "partner" },
    ];

    _views = {
        form: /* xml */ `
            <form>
                <field name="char" widget="DynamicModelFieldSelectorChar" required="id == 1" readonly="id == 2" options="{'model': 'model_name'}"/>
            </form>
        `,
    };
}

defineModels([Partner]);

test("Dynamic model field selector char - required layout", async () => {
    await mountView({ type: "form", resModel: "partner", resId: 1 });
    await waitFor(".o_model_field_selector");
    expect(".o_model_field_selector_warning").toHaveCount(1);
    await contains(".o_model_field_selector_value").click();
    await contains(".o_model_field_selector_popover_item button:contains('Char')").click();
    await waitFor(".o_model_field_selector_value:contains('Char')");
    expect(".o_model_field_selector_warning").toHaveCount(0);
});

test("Dynamic model field selector char - readonly layout", async () => {
    await mountView({ type: "form", resModel: "partner", resId: 2 });
    await waitFor(".o_model_field_selector");
    expect(".o_model_field_selector_warning").toHaveCount(0);
    expect(".o_model_field_selector").toHaveClass("o_read_mode");
});

test("invalid path typed in debug input is discarded", async () => {
    serverState.debug = "1";
    onRpc("onchange", () => expect.step("onchange"));
    await mountView({ type: "form", resModel: "partner", resId: 3 });
    expect(getModelFieldSelectorValues()).toEqual(["Foo"]);

    await openModelFieldSelectorPopover();
    await contains(".o_model_field_selector_debug").edit("not_a_field");
    expect(getModelFieldSelectorValues()).toEqual(["not_a_field"]);

    await contains(".o_model_field_selector_popover_close").click();
    expect(getModelFieldSelectorValues()).toEqual(["Foo"]);
    expect(".o_model_field_selector_warning").toHaveCount(0);
    expect(".o_form_status_indicator_buttons").toHaveClass("invisible");
    expect.verifySteps([]);
});

test("invalid path typed in debug input is discarded on click away", async () => {
    serverState.debug = "1";
    onRpc("onchange", () => expect.step("onchange"));
    await mountView({ type: "form", resModel: "partner", resId: 3 });
    expect(getModelFieldSelectorValues()).toEqual(["Foo"]);

    await openModelFieldSelectorPopover();
    await contains(".o_model_field_selector_debug").edit("not_a_field", { confirm: false });

    // clicking away closes the popover (pointerdown), then blurs the input (change),
    // in the same task
    await contains(".o_form_view").click();
    expect(".o_model_field_selector_popover").toHaveCount(0);
    expect(getModelFieldSelectorValues()).toEqual(["Foo"]);
    expect(".o_model_field_selector_warning").toHaveCount(0);
    expect(".o_form_status_indicator_buttons").toHaveClass("invisible");
    expect.verifySteps([]);
});
