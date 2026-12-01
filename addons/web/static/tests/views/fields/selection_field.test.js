import {
    animationFrame,
    click,
    expect,
    press,
    queryAllTexts,
    queryFirst,
    queryOne,
    test,
} from "@odoo/hoot";
import {
    clickSave,
    contains,
    defineModels,
    editSelectMenu,
    fields,
    getService,
    makeMockServer,
    mockOffline,
    models,
    mountView,
    mountWithCleanup,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { WebClient } from "@web/webclient/webclient";

class Partner extends models.Model {
    display_name = fields.Char({ string: "Displayed name" });
    int_field = fields.Integer({ string: "int_field" });
    trululu = fields.Many2one({ string: "Trululu", relation: "partner" });
    product_id = fields.Many2one({ string: "Product", relation: "product" });
    color = fields.Selection({
        selection: [
            ["red", "Red"],
            ["black", "Black"],
        ],
        default: "red",
        string: "Color",
    });
    _records = [
        {
            id: 1,
            display_name: "first record",
            int_field: 10,
            trululu: 4,
        },
        {
            id: 2,
            display_name: "second record",
            int_field: 9,
            trululu: 1,
            product_id: 37,
        },
        {
            id: 4,
            display_name: "aaa",
        },
    ];
}

class Product extends models.Model {
    name = fields.Char({ string: "Product Name" });
    _records = [
        {
            id: 37,
            name: "xphone",
        },
        {
            id: 41,
            name: "xpad",
        },
    ];
}
class User extends models.Model {
    _name = "res.users";
    has_group() {
        return true;
    }
}
defineModels([Partner, Product, User]);

test("SelectionField in a list view", async () => {
    Partner._records.forEach((r) => (r.color = "red"));
    onRpc("has_group", () => true);
    await mountView({
        type: "list",
        resModel: "partner",
        arch: '<list string="Colors" editable="top"><field name="color"/></list>',
    });

    expect(".o_data_row").toHaveCount(3);
    await click(".o_data_cell");
    await animationFrame();
    const td = queryFirst("tbody tr.o_selected_row td:not(.o_list_record_selector)");
    expect(queryOne(".o_select_menu input", { root: td })).toHaveCount(1, {
        message: "td should have a child 'select'",
    });
    expect(td.children).toHaveCount(1, { message: "select tag should be only child of td" });
});

test.tags("desktop");
test("SelectionField in a list view with multi_edit", async () => {
    Partner._records.forEach((r) => (r.color = "red"));
    onRpc("has_group", () => true);
    await mountView({
        type: "list",
        resModel: "partner",
        arch: '<list string="Colors" multi_edit="1"><field name="color"/></list>',
    });
    // select two records and edit them
    await click(".o_data_row:eq(0) .o_list_record_selector input:first");
    await animationFrame();
    await click(".o_data_row:eq(1) .o_list_record_selector input:first");
    await animationFrame();

    await contains(".o_field_cell[name='color']").click();
    await editSelectMenu(".o_field_widget[name='color'] input", { value: "" });
    await contains(".o_dialog footer button").click();
    expect(queryAllTexts(".o_field_cell")).toEqual(["", "", "Red"]);

    await contains(".o_field_cell[name='color']").click();
    await editSelectMenu(".o_field_widget[name='color'] input", { value: "Black" });
    await contains(".o_dialog footer button").click();
    expect(queryAllTexts(".o_field_cell")).toEqual(["Black", "Black", "Red"]);
});

test("SelectionField, edition and on many2one field", async () => {
    Partner._onChanges.product_id = () => {};
    Partner._records[0].product_id = 37;
    Partner._records[0].trululu = false;
    onRpc(({ method }) => expect.step(method));
    await mountView({
        type: "form",
        resModel: "partner",
        resId: 1,
        arch: /* xml */ `
            <form>
                <field name="product_id" widget="selection" />
                <field name="trululu" widget="selection" />
                <field name="color" widget="selection" />
            </form>`,
    });
    expect(".o_select_menu").toHaveCount(3);
    await contains(".o_field_widget[name='product_id'] input").click();
    expect(queryAllTexts(".o_select_menu_item")).toEqual(["xphone", "xpad"]);
    expect(".o_field_widget[name='product_id'] input").toHaveValue("xphone");
    expect(".o_field_widget[name='trululu'] input").toHaveValue("");
    await editSelectMenu(".o_field_widget[name='product_id'] input", { value: "xpad" });
    expect(".o_field_widget[name='color'] input").toHaveValue("Red");
    expect.verifySteps(["get_views", "web_read", "name_search", "name_search", "onchange"]);
});

test.tags("desktop");
test("[Offline] SelectionField on many2one field", async () => {
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    onRpc("web_save_offline", () => expect.step(`web_save_offline`));

    Partner._onChanges.product_id = () => {};
    Partner._records[0].product_id = 37;
    Partner._records[0].trululu = false;
    Partner._views = {
        form: `
            <form>
                <field name="product_id" widget="selection" />
            </form>`,
    };

    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        name: "Partner",
        res_model: "partner",
        res_id: 1,
        type: "ir.actions.act_window",
        views: [[false, "form"]],
    });

    await contains(".o_field_selection input").click();
    expect(queryAllTexts(`.o-dropdown-item`)).toEqual(["xphone", "xpad"]);

    //close the dropdown
    await contains(".o_form_renderer").click();

    setOffline(true);

    await contains(".o_field_selection input").click();
    expect(queryAllTexts(`.o-dropdown-item`)).toEqual(["xphone", "xpad"]);

    // select the second one
    await contains(`.dropdown-item:contains(xpad)`).click();
    expect(`.o_field_selection input`).toHaveValue("xpad");

    // save the record (should do the write RPC with the correct commands)
    await clickSave();

    // The created record will be save the next time we are online
    await contains(`.o_menu_systray .o_nav_entry [data-icon="link_off"]`).click();
    expect(queryAllTexts`.o-dropdown--menu .o_offline_systray_content div`).toEqual([
        "PARTNER",
        "first record",
        "Edited",
        "",
    ]);

    // go online and save the record.
    await setOffline(false);

    expect(getService(OfflinePlugin).isOffline()).toBe(false);
    await expect.waitForSteps([
        "offline: /web/dataset/call_kw/partner/onchange",
        "offline: /web/dataset/call_kw/partner/web_save",
        "web_save_offline", // We sync when the connection returns
    ]);
});

test("unset selection field with string keys", async () => {
    // The server doesn't make a distinction between false value (the field
    // is unset), and selection 0, as in that case the value it returns is
    // false. So the client must convert false to value 0 if it exists. In
    // this test, it doesn't exist as keys are strings.
    Partner._fields.selection = fields.Selection({
        selection: [
            ["0", "Value O"],
            ["1", "Value 1"],
        ],
    });
    await mountView({
        type: "form",
        resModel: "partner",
        resId: 1,
        arch: /* xml */ '<form edit="0"><field name="selection" /></form>',
    });

    expect(".o_field_widget").toHaveText("", { message: "there should be no displayed value" });
    expect(".o_field_widget").toHaveClass("o_field_empty", {
        message: "should have class o_field_empty",
    });
});

test("unset selection on a many2one field", async () => {
    expect.assertions(1);
    onRpc("web_save", ({ args }) => {
        expect(args[1].trululu).toBe(false, {
            message: "should send 'false' as trululu value",
        });
    });
    await mountView({
        type: "form",
        resModel: "partner",
        resId: 1,
        arch: /* xml */ '<form><field name="trululu" widget="selection" /></form>',
    });

    await editSelectMenu(".o_field_widget[name='trululu'] input", { value: "" });
    await animationFrame();
    await clickSave();
    await animationFrame();
});

test("field selection with many2ones and special characters", async () => {
    // edit the partner with id=4
    Partner._records[2].display_name = "<span>hey</span>";

    await mountView({
        type: "form",
        resModel: "partner",
        resId: 1,
        arch: /* xml */ '<form><field name="trululu" widget="selection" /></form>',
    });

    await contains(".o_field_widget[name='trululu'] input").click();
    expect(".o_select_menu_item:contains(<span>hey</span>)").toHaveCount(1);
});

test("required selection widget should not have blank option", async () => {
    Partner._fields.feedback_value = fields.Selection({
        required: true,
        selection: [
            ["good", "Good"],
            ["bad", "Bad"],
        ],
        default: "good",
        string: "Good",
    });
    await mountView({
        type: "form",
        resModel: "partner",
        resId: 1,
        arch: /* xml */ `
                <form>
                    <field name="feedback_value" />
                    <field name="color" required="feedback_value == 'bad'" />
                </form>`,
    });

    await contains(".o_field_widget[name='feedback_value'] input").click();
    expect(queryAllTexts(".o_select_menu_item")).toEqual(["Good", "Bad"]);

    // change value to update widget modifier values
    await editSelectMenu(".o_field_widget[name='feedback_value'] input", { value: "Bad" });
    await contains(".o_field_widget[name='color'] input").click();
    expect(queryAllTexts(".o_select_menu_item")).toEqual(["Red", "Black"]);
});

test("selection field with placeholder", async () => {
    await mountView({
        type: "form",
        resModel: "partner",
        arch: /* xml */ `<form><field name="trululu" widget="selection" placeholder="Placeholder"/></form>`,
    });

    expect(`.o_field_widget[name='trululu'] input`).toHaveAttribute("placeholder", "Placeholder");
});

test("placeholder_field shows as placeholder", async () => {
    Partner._fields.char = fields.Char({
        default: "My Placeholder",
    });
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `<form>
            <field name="trululu" widget="selection" options="{'placeholder_field' : 'char'}"/>
            <field name="char"/>
        </form>`,
    });
    expect(`.o_field_widget[name='trululu'] input`).toHaveAttribute(
        "placeholder",
        "My Placeholder"
    );
});

test("SelectionField in kanban view", async () => {
    await mountView({
        type: "kanban",
        resModel: "partner",
        arch: /* xml */ `
            <kanban>
                <templates>
                    <t t-name="card">
                        <field name="color" widget="selection" />
                    </t>
                </templates>
            </kanban>`,
        domain: [["id", "=", 1]],
    });

    await contains(".o_field_widget[name='color'] input").click();
    expect(".o_select_menu_item").toHaveCount(2, {
        message: "Two options are displayed",
    });
    expect(queryAllTexts(".o_select_menu_item")).toEqual(["Red", "Black"]);
});

test("SelectionField - auto save record in kanban view", async () => {
    onRpc("web_save", ({ method }) => expect.step(method));
    await mountView({
        type: "kanban",
        resModel: "partner",
        arch: /* xml */ `
                <kanban>
                    <templates>
                        <t t-name="card">
                            <field name="color" widget="selection" />
                        </t>
                    </templates>
                </kanban>`,
        domain: [["id", "=", 1]],
    });
    await editSelectMenu(".o_field_widget[name='color'] input", { value: "Black" });
    expect.verifySteps(["web_save"]);
});

test("SelectionField don't open form view on click in kanban view", async function (assert) {
    await mountView({
        type: "kanban",
        resModel: "partner",
        arch: /* xml */ `
                <kanban>
                    <templates>
                        <t t-name="card">
                            <field name="color" widget="selection" />
                        </t>
                    </templates>
                </kanban>`,
        domain: [["id", "=", 1]],
        selectRecord: () => {
            expect.step("selectRecord");
        },
    });

    await contains(".o_field_widget[name='color'] input").click();
    expect.verifySteps([]);
});

test("SelectionField is disabled if field readonly", async () => {
    Partner._fields.color = fields.Selection({
        selection: [
            ["red", "Red"],
            ["black", "Black"],
        ],
        default: "red",
        string: "Color",
        readonly: true,
    });

    await mountView({
        type: "kanban",
        resModel: "partner",
        arch: /* xml */ `
                <kanban>
                    <templates>
                        <t t-name="card">
                            <field name="color" widget="selection" />
                        </t>
                    </templates>
                </kanban>
            `,
        domain: [["id", "=", 1]],
    });

    expect(".o_field_widget[name='color'] span").toHaveCount(1, {
        message: "field should be readonly",
    });
});

test("SelectionField is disabled with a readonly attribute", async () => {
    await mountView({
        type: "kanban",
        resModel: "partner",
        arch: /* xml */ `
                <kanban>
                    <templates>
                        <t t-name="card">
                            <field name="color" widget="selection" readonly="1" />
                        </t>
                    </templates>
                </kanban>
            `,
        domain: [["id", "=", 1]],
    });

    expect(".o_field_widget[name='color'] span").toHaveCount(1, {
        message: "field should be readonly",
    });
});

test.tags("mobile");
test("SelectionField search is disabled in BottomSheet", async function (assert) {
    await mountView({
        type: "kanban",
        resModel: "partner",
        arch: /* xml */ `
                <kanban>
                    <templates>
                        <t t-name="card">
                            <field name="color" widget="selection" />
                        </t>
                    </templates>
                </kanban>`,
        domain: [["id", "=", 1]],
    });

    await contains(".o_field_widget[name='color'] input").click();
    expect(".o_bottom_sheet input").toHaveCount(0);
});

test("SelectionField fallback to value when option not found", async () => {
    // Test that when a selection value is not in the options list,
    // it falls back to displaying the raw value instead of crashing
    Partner._fields.color = fields.Selection({
        selection: [
            ["red", "Red"],
            ["black", "Black"],
        ],
        string: "Color",
    });

    // We cannot assign an invalid value from the '_records' since it would
    // crash during mock server setup.
    const { env } = await makeMockServer();
    env["partner"][0].color = "unknown_value"; // Value not in selection list

    await mountView({
        type: "form",
        resModel: "partner",
        resId: 1,
        arch: /* xml */ '<form><field name="color" widget="selection" /></form>',
    });

    // Should display the raw value "unknown_value" instead of crashing
    expect(".o_field_widget[name='color'] input").toHaveValue("unknown_value", {
        message: "should fallback to raw value when option not found",
    });
});

test("SelectionField fallback to value in readonly mode", async () => {
    // Test that fallback also works in readonly mode
    Partner._fields.color = fields.Selection({
        selection: [
            ["red", "Red"],
            ["black", "Black"],
        ],
        string: "Color",
    });

    // We cannot assign an invalid value from the '_records' since it would
    // crash during mock server setup.
    const { env } = await makeMockServer();
    env["partner"][0].color = "deprecated_option";

    await mountView({
        type: "form",
        resModel: "partner",
        resId: 1,
        arch: /* xml */ '<form edit="0"><field name="color" widget="selection" /></form>',
    });

    // In readonly mode, should display the raw value as text
    expect(".o_field_widget[name='color']").toHaveText("deprecated_option", {
        message: "should display raw value in readonly mode when option not found",
    });
});

test("SelectionField fallback in list view", async () => {
    // Test that fallback works in list view using formatSelection
    Partner._fields.color = fields.Selection({
        selection: [
            ["red", "Red"],
            ["black", "Black"],
        ],
        string: "Color",
    });

    // We cannot assign an invalid value from the '_records' since it would
    // crash during mock server setup.
    const { env } = await makeMockServer();
    env["partner"][0].color = "unknown_status";

    await mountView({
        type: "list",
        resModel: "partner",
        arch: /* xml */ '<list><field name="color"/></list>',
    });

    // Check that unknown values fallback to raw value
    expect(".o_data_row:eq(0) .o_data_cell").toHaveText("unknown_status", {
        message: "unknown value should fallback to raw value in list view",
    });
});

test.tags("desktop");
test("SelectionField hotkeys in form view", async () => {
    await mountView({
        type: "form",
        resModel: "partner",
        resId: 1,
        arch: /* xml */ `
            <form>
                <field name="product_id" widget="selection" />
            </form>`,
    });

    await contains(".o_field_widget[name='product_id'] input").click();
    expect(".o_field_widget[name='product_id'] input").toBeFocused();
    expect(queryAllTexts(".o_select_menu_item")).toEqual(["xphone", "xpad"]);

    await press("Tab");
    await animationFrame();
    expect(".o_field_widget[name='product_id'] input").toHaveValue("xphone");
    expect(".o_field_widget[name='product_id'] input").toBeFocused();

    await press("ArrowDown");
    await animationFrame();
    await press("ArrowDown");
    await animationFrame();
    await press("Shift+Tab");
    await animationFrame();
    expect(".o_field_widget[name='product_id'] input").toHaveValue("xpad");
    expect(".o_field_widget[name='product_id'] input").toBeFocused();

    await press("ArrowUp");
    await animationFrame();
    await press("Enter");
    await animationFrame();
    expect(".o_field_widget[name='product_id'] input").toHaveValue("xphone");
    expect(".o_field_widget[name='product_id'] input").toBeFocused();
});

test.tags("desktop");
test("required SelectionField value is not cleared when input is emptied and blurred", async () => {
    Partner._records[0].color = "red";

    await mountView({
        type: "form",
        resModel: "partner",
        resId: 1,
        arch: /* xml */ `<form><field name="color" required="1" /></form>`,
    });

    await contains(".o_field_widget[name='color'] input").edit("", { confirm: "blur" });
    await animationFrame();

    expect(".o_field_widget[name='color'] input").toHaveValue("Red");
});
