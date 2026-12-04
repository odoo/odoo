// Tests of the form view, copied from `views/form/form_view.test.js` and run
// against the form view of `next/`: the "form" view is replaced by it, so that
// the tests are kept as they are.

import {
    animationFrame,
    beforeEach,
    click,
    expect,
    queryFirst,
    resize,
    test,
} from "@odoo/hoot";
import { EventBus } from "@odoo/owl";
import {
    contains,
    defineModels,
    fields,
    mockService,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { registry } from "@web/core/registry";
import { SIZES } from "@web/core/ui/ui_utils";
import { formView } from "@web/next/form_view/form_view";

const oldXXL = 1534;

class Partner extends models.Model {
    name = fields.Char({ translate: true });
    foo = fields.Char({ default: "My little Foo Value" });
    bar = fields.Boolean();
    int_field = fields.Integer();
    float_field = fields.Float({ aggregator: "sum" });
    child_ids = fields.One2many({ string: "one2many field", relation: "partner" });
    parent_id = fields.Many2one({ relation: "partner" });
    type_ids = fields.Many2many({ relation: "partner.type" });
    product_id = fields.Many2one({ relation: "product" });
    product_ids = fields.One2many({ relation: "product" });
    state = fields.Selection({
        selection: [
            ["ab", "AB"],
            ["cd", "CD"],
            ["ef", "EF"],
        ],
    });
    date = fields.Date();
    datetime = fields.Datetime();
    reference = fields.Reference({
        selection: [
            ["product", "Product"],
            ["partner_type", "Partner Type"],
            ["partner", "Partner"],
        ],
    });
    user_id = fields.Many2one({ relation: "res.users" });

    _records = [
        {
            id: 1,
            name: "first record",
            product_id: 37,
            bar: true,
            foo: "yop",
            int_field: 10,
            float_field: 0.44,
            child_ids: [],
            type_ids: [],
            parent_id: 4,
            state: "ab",
            date: "2017-01-25",
            datetime: "2016-12-12 10:55:05",
        },
        {
            id: 2,
            name: "second record",
            bar: true,
            foo: "blip",
            int_field: 9,
            float_field: 13,
            child_ids: [],
            type_ids: [],
            parent_id: 1,
            state: "cd",
        },
        {
            id: 4,
            name: "aaa",
            state: "ef",
        },
        {
            id: 5,
            name: "aaa",
            foo: "",
            bar: false,
            state: "ef",
        },
    ];
}

class PartnerType extends models.Model {
    _name = "partner.type";

    name = fields.Char();
    color = fields.Integer();
    foo = fields.Char();

    _records = [
        { id: 12, name: "gold", color: 2 },
        { id: 14, name: "silver", color: 5 },
    ];
}

class Product extends models.Model {
    name = fields.Char();
    partner_type_id = fields.Many2one({ relation: "partner.type" });

    _records = [
        { id: 37, name: "xphone" },
        { id: 41, name: "xpad" },
    ];
}

class ResUsers extends models.Model {
    _name = "res.users";

    name = fields.Char();
    partner_ids = fields.One2many({ relation: "partner", relation_field: "user_id" });

    _records = [
        { id: 17, name: "Aline", partner_ids: [1] },
        { id: 19, name: "Christine" },
    ];
}

class ResCompany extends models.Model {
    _name = "res.company";
    name = fields.Char();
}

defineModels([Partner, PartnerType, Product, ResUsers, ResCompany]);

onRpc("has_group", () => true);

beforeEach(() => {
    registry.category("views").add("form", formView, { force: true });
});

test(`simple form rendering`, async () => {
    await mountView({
        resModel: "partner",
        type: "form",
        arch: `
            <form>
                <div class="test" style="opacity: 0.5;">some html<span>aa</span></div>
                <sheet>
                    <group>
                        <group style="background-color: red">
                            <field name="foo" style="color: blue;"/>
                            <field name="bar"/>
                            <field name="int_field" string="f3_description"/>
                            <field name="float_field"/>
                        </group>
                        <group>
                            <div class="hello"></div>
                        </group>
                    </group>
                    <notebook>
                        <page string="Partner Yo">
                            <field name="child_ids">
                                <list>
                                    <field name="foo"/>
                                    <field name="bar"/>
                                </list>
                            </field>
                        </page>
                    </notebook>
                </sheet>
            </form>
        `,
        resId: 2,
    });
    expect(`div.test`).toHaveCount(1);
    expect(`div.test`).toHaveStyle({ opacity: "0.5" });
    expect(`label:contains(Foo)`).toHaveCount(1);
    expect(`.o_field_char input`).toHaveCount(1);
    expect(`.o_field_char input`).toHaveValue("blip");
    expect(`.o_group .o_inner_group:eq(0)`).toHaveStyle({ backgroundColor: "rgb(255, 0, 0)" });
    expect(`.o_field_widget[name=foo]`).toHaveStyle({ color: "rgb(0, 0, 255)" });
    expect(`label:contains(something_id)`).toHaveCount(0);
    expect(`label:contains(f3_description)`).toHaveCount(1);
    expect(`div.o_field_one2many table`).toHaveCount(1);
    expect(`div.o_cell:not(.o_list_record_selector) .o-checkbox input:checked`).toHaveCount(1);
    expect(`label.o_form_label_empty:contains(type_ids)`).toHaveCount(0);
});

test(`form rendering with class and style attributes`, async () => {
    await mountView({
        resModel: "partner",
        type: "form",
        arch: /* xml */ `<form class="myCustomClass" style="border: 1px solid red;"/>`,
        resId: 2,
    });
    expect(
        `.o_view_controller[style*='border: 1px solid red;'], .o_view_controller [style*='border: 1px solid red;']`
    ).toHaveCount(0);
    expect(`.o_view_controller.o_form_view.myCustomClass`).toHaveCount(1);
    expect(`.myCustomClass`).toHaveCount(1);
});

test(`generic tags are case insensitive`, async () => {
    await mountView({
        resModel: "partner",
        type: "form",
        arch: `<form><Div class="test">Hello</Div></form>`,
    });
    expect(`div.test`).toHaveCount(1);
});

test(`form view with a group that contains an invisible group`, async () => {
    await mountView({
        resModel: "partner",
        type: "form",
        arch: `
            <form>
                <sheet>
                    <group>
                        <group invisible="1">
                            <field name="foo"/>
                        </group>
                    </group>
                </sheet>
            </form>
        `,
        resId: 2,
    });
    expect(`.o_form_view .o_group`).toHaveCount(1);
});

test.tags("mobile");
test(`button box rendering on small screen`, async () => {
    await mountView({
        resModel: "partner",
        type: "form",
        arch: `<form><sheet><div name="button_box"><button id="btn1">MyButton</button><button id="btn2">MyButton2</button><button id="btn3">MyButton3</button><button id="btn4">MyButton4</button></div></sheet></form>`,
        resId: 2,
    });
    expect(`.o-form-buttonbox > button`).toHaveCount(0);
    expect(`.oe_stat_button .o_button_more`).toHaveCount(1);

    await contains(`div.oe_stat_button .o_button_more`).click();
    expect(`.o-form-buttonbox-small button.oe_stat_button`).toHaveCount(4);
    expect(`.o-dropdown--menu #btn4`).toHaveCount(1);
});

test.tags("desktop");
test(`button box rendering on big screen`, async () => {
    const bus = new EventBus();
    mockService("ui", (env) => {
        Object.defineProperty(env, "isSmall", {
            value: false,
        });
        return {
            bus,
            get size() {
                return SIZES.XXL;
            },
            get isSmall() {
                return false;
            },
        };
    });
    let btnString = "";
    for (let i = 0; i < 9; i++) {
        btnString += `<button class="oe_stat_button" id="btn${i}">My Button ${i}</button>`;
    }

    await resize({ width: oldXXL });
    await mountView({
        resModel: "partner",
        type: "form",
        arch: `<form><sheet><div name="button_box">${btnString}</div></sheet></form>`,
        resId: 2,
    });
    expect(`.o-form-buttonbox > button`).toHaveCount(7);
    expect(`.o-form-buttonbox > .oe_stat_button .o-dropdown`).toHaveCount(1);

    const buttonBox = queryFirst(`.o-form-buttonbox`);
    const buttonBoxRect = buttonBox.getBoundingClientRect();
    // we asserted that we have 7 buttons + 1 dropdown
    for (const btn of buttonBox.children) {
        expect(btn).toHaveRect({ top: buttonBoxRect.top });
    }

    await resize({ width: oldXXL - 2 });
    await animationFrame();
    expect(`.o-form-buttonbox > button`).toHaveCount(6);
});

test.tags("desktop");
test(`button box is not pushed out by a long record name`, async () => {
    Partner._records[0].name = "A very long record name ".repeat(20);
    await mountView({
        resModel: "partner",
        type: "form",
        arch: `<form><sheet><div name="button_box"><button class="oe_stat_button" id="btn1">My Button</button></div></sheet></form>`,
        resId: 1,
    });
    const buttonBoxRect = queryFirst(`.o-form-buttonbox`).getBoundingClientRect();
    const controlPanelRect = queryFirst(`.o_control_panel_main`).getBoundingClientRect();
    expect(buttonBoxRect.right).toBeLessThan(controlPanelRect.right);
});

test(`button box rendering invisible`, async () => {
    await mountView({
        resModel: "partner",
        type: "form",
        arch: `<form><div name="button_box" invisible="1"><button id="btn1">MyButton</button></div></form>`,
        resId: 2,
    });
    expect(`.o_control_panel .o_control_panel_actions`).toHaveInnerHTML("");
});

test(`form view gets size class on small and big screens`, async () => {
    let uiSize = SIZES.MD;
    const bus = new EventBus();
    mockService("ui", (env) => {
        Object.defineProperty(env, "isSmall", {
            value: false,
        });
        return {
            bus,
            get size() {
                return uiSize;
            },
            get isSmall() {
                return uiSize <= SIZES.SM;
            },
        };
    });

    await mountView({
        resModel: "partner",
        type: "form",
        arch: `<form><sheet><div></div></sheet></form>`,
        resId: 2,
    });
    expect(`.o_xxl_form_view, .o_xxs_form_view`).toHaveCount(0);

    uiSize = SIZES.XXL;
    bus.trigger("resize");
    await animationFrame();
    expect(`.o_xxs_form_view`).toHaveCount(0);
    expect(`.o_xxl_form_view`).toHaveCount(1);

    uiSize = SIZES.XS;
    bus.trigger("resize");
    await animationFrame();
    expect(`.o_xxl_form_view`).toHaveCount(0);
    expect(`.o_xxs_form_view`).toHaveCount(1);
});

test(`duplicate fields rendered properly`, async () => {
    await mountView({
        resModel: "partner",
        type: "form",
        arch: `
            <form>
                <group>
                    <group>
                        <field name="foo" class="foo_1" invisible="not bar"/>
                        <field name="foo" class="foo_2" invisible="bar"/>
                        <field name="foo" class="foo_3"/>
                        <field name="int_field" class="int_field_1" readonly="bar"/>
                        <field name="int_field" class="int_field_2" readonly="not bar"/>
                        <field name="bar"/>
                    </group>
                </group>
            </form>
        `,
    });
    expect(`.o_field_widget[name=foo].foo_1`).toHaveCount(0);
    expect(`.o_field_widget[name=foo].foo_2`).toHaveCount(1);
    expect(`.o_field_widget[name=foo].foo_3`).toHaveCount(1);

    await contains(`.o_field_widget[name=foo].foo_3 input`).edit("hello");
    expect(`.o_field_widget[name=foo].foo_2 input`).toHaveValue("hello");
    expect(`.o_field_widget[name=int_field].int_field_1`).not.toHaveClass("o_readonly_modifier");
    expect(`.o_field_widget[name=int_field].int_field_2`).toHaveClass("o_readonly_modifier");
    expect(`.int_field_1 input`).toHaveCount(1);
    expect(`.int_field_2 span`).toHaveCount(1);

    await contains(`.o_field_widget[name=bar] input`).check();
    expect(`.o_field_widget[name=int_field].int_field_1`).toHaveClass("o_readonly_modifier");
    expect(`.o_field_widget[name=int_field].int_field_2`).not.toHaveClass("o_readonly_modifier");
    expect(`.int_field_1 span`).toHaveCount(1);
    expect(`.int_field_2 input`).toHaveCount(1);
});

test(`duplicate fields rendered properly (one2many)`, async () => {
    Partner._records.push({ id: 6, child_ids: [1] });
    await mountView({
        resModel: "partner",
        type: "form",
        arch: `
            <form>
                <field name="child_ids">
                    <list editable="bottom">
                        <field name="foo"/>
                    </list>
                    <form/>
                </field>
                <field name="child_ids" readonly="True">
                    <list editable="bottom">
                        <field name="foo"/>
                    </list>
                    <form/>
                </field>
            </form>
        `,
        resId: 6,
    });
    expect(`.o_field_one2many`).toHaveCount(2);
    expect(`.o_field_one2many:eq(0)`).not.toHaveClass("o_readonly_modifier");
    expect(`.o_field_one2many:eq(1)`).toHaveClass("o_readonly_modifier");

    await contains(`.o_field_one2many:eq(0) .o_data_cell`).click();
    expect(`.o_field_one2many`).toHaveCount(2);
    expect(`.o_field_one2many:eq(0) .o_selected_row .o_field_widget[name=foo] input`).toHaveValue(
        "yop"
    );
    expect(`.o_field_one2many:eq(1) .o_data_row:eq(0) .o_data_cell[name=foo]`).toHaveText("yop");

    await contains(`.o_field_one2many:eq(0) .o_selected_row .o_field_widget[name=foo] input`).edit(
        "hello",
        { confirm: false }
    );
    await click(`.o_content`); // confirm change by focusing out the input.
    await animationFrame();
    await animationFrame();
    await animationFrame();
    await animationFrame();
    await animationFrame();
    await animationFrame();
    expect(`.o_field_one2many:eq(1) .o_data_row:eq(0) .o_data_cell[name=foo]`).toHaveText("hello");

    await contains(`.o_field_one2many:eq(0) .o_field_x2many_list_row_add button`).click();
    expect(`.o_field_one2many:eq(0) .o_selected_row .o_field_widget[name="foo"] input`).toHaveValue(
        "My little Foo Value"
    );
    expect(`.o_field_one2many:eq(1) .o_data_row:eq(1) .o_data_cell[name=foo]`).toHaveText(
        "My little Foo Value"
    );
});

test(`properly apply onchange in simple case`, async () => {
    Partner._onChanges = {
        foo(record) {
            record.int_field = record.foo.length + 1000;
        },
    };
    await mountView({
        resModel: "partner",
        type: "form",
        arch: `<form><field name="foo"/><field name="int_field"/></form>`,
        resId: 2,
    });
    expect(`.o_field_widget[name=int_field] input`).toHaveValue("9");

    await contains(`.o_field_widget[name=foo] input`).edit("tralala");
    expect(`.o_field_widget[name=int_field] input`).toHaveValue("1,007");
});
