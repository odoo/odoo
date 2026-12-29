import { describe, expect, test } from "@odoo/hoot";
import { press, queryAllTexts, queryFirst } from "@odoo/hoot-dom";
import { animationFrame, runAllTimers } from "@odoo/hoot-mock";

import {
    Command,
    MockServer,
    clickKanbanRecord,
    clickModalButton,
    clickSave,
    contains,
    defineModels,
    editSelectMenu,
    fieldInput,
    fields,
    models,
    mountView,
    onRpc,
    patchWithCleanup,
    serverState,
    stepAllNetworkCalls,
    mockService,
} from "@web/../tests/web_test_helpers";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { X2ManyField, x2ManyField } from "@web/views/fields/x2many/x2many_field";
import { Many2XAutocomplete, many2XAutocompleteProps } from "@web/views/fields/relational_utils";
import { cookie } from "@web/core/browser/cookie";
import { t } from "@odoo/owl";
import { ListRenderer } from "@web/views/list/list_renderer";

describe.current.tags("desktop");

class Partner extends models.Model {
    _name = "partner";

    name = fields.Char();
    foo = fields.Char({ default: "My little Foo Value" });
    bar = fields.Boolean({ default: true });
    int_field = fields.Integer();
    p = fields.Many2many({ relation: "partner", relation_field: "trululu" });
    turtles = fields.One2many({ relation: "turtle", relation_field: "turtle_trululu" });
    trululu = fields.Many2one({ relation: "partner" });
    timmy = fields.Many2many({ relation: "partner.type", string: "pokemon" });
    product_id = fields.Many2one({ relation: "product.product" });
    color = fields.Selection({
        selection: [
            ["red", "Red"],
            ["black", "Black"],
        ],
        default: "red",
    });
    date = fields.Date();
    datetime = fields.Datetime();
    user_id = fields.Many2one({ relation: "res.users" });
    reference = fields.Reference({
        selection: [
            ["product.product", "Product"],
            ["partner.type", "Partner Type"],
            ["partner", "Partner"],
        ],
    });

    _records = [
        {
            id: 1,
            name: "first record",
            foo: "yop",
            int_field: 10,
            turtles: [2],
            trululu: 3,
            user_id: 1,
            reference: "product.product,1",
        },
        {
            id: 2,
            name: "second record",
            foo: "blip",
            int_field: 9,
            trululu: 1,
            product_id: 1,
            date: "2017-01-25",
            datetime: "2016-12-12 10:55:05",
            user_id: 1,
        },
        {
            id: 3,
            name: "aaa",
            bar: false,
        },
    ];
}

class PartnerType extends models.Model {
    color = fields.Integer({ string: "Color index" });
    name = fields.Char();

    _records = [
        {
            id: 1,
            name: "gold",
            color: 2,
        },
        {
            id: 2,
            name: "silver",
            color: 5,
        },
    ];
}

class Product extends models.Model {
    _name = "product.product";

    name = fields.Char();

    _records = [
        {
            id: 1,
            name: "xphone",
        },
        {
            id: 2,
            name: "xpad",
        },
    ];
}

class Turtle extends models.Model {
    _name = "turtle";

    name = fields.Char();
    turtle_foo = fields.Char();
    turtle_bar = fields.Boolean({ default: true });
    turtle_int = fields.Integer();
    turtle_trululu = fields.Many2one({ relation: "partner" });
    turtle_ref = fields.Reference({
        selection: [
            ["product.product", "Product"],
            ["partner", "Partner"],
        ],
    });
    product_id = fields.Many2one({ relation: "product.product", required: true });
    partner_ids = fields.Many2many({ relation: "partner" });

    _records = [
        {
            id: 1,
            name: "leonardo",
            turtle_foo: "yop",
        },
        {
            id: 2,
            name: "donatello",
            turtle_foo: "blip",
            turtle_int: 9,
            partner_ids: [2, 3],
        },
        {
            id: 3,
            name: "raphael",
            product_id: 1,
            turtle_bar: false,
            turtle_foo: "kawa",
            turtle_int: 21,
            turtle_ref: "product.product,1",
        },
    ];
}

class Users extends models.Model {
    _name = "res.users";

    name = fields.Char();
    partner_ids = fields.One2many({ relation: "partner", relation_field: "user_id" });

    has_group() {
        return true;
    }

    _records = [
        {
            id: 1,
            name: "Aline",
            partner_ids: [1, 2],
        },
        {
            id: 2,
            name: "Christine",
        },
    ];
}

defineModels([Partner, PartnerType, Product, Turtle, Users]);

test.tags("desktop");
test("many2many kanban: edition", async () => {
    expect.assertions(24);

    onRpc("partner.type", "web_save", ({ args }) => {
        if (args[0].length) {
            expect(args[1].name).toBe("new name");
        } else {
            expect(args[1].name).toBe("A new type");
        }
    });
    onRpc("partner", "web_save", ({ args }) => {
        const commands = args[1].timmy;
        const [record] = MockServer.env["partner.type"].search_read([["name", "=", "A new type"]]);
        // get the created type's id
        expect(commands).toEqual([
            Command.link(3),
            Command.link(4),
            Command.link(record.id),
            Command.unlink(2),
        ]);
    });

    Partner._records[0].timmy = [1, 2];
    PartnerType._records.push(
        { id: 3, name: "red", color: 6 },
        { id: 4, name: "yellow", color: 4 },
        { id: 5, name: "blue", color: 1 }
    );

    PartnerType._views = {
        form: /* xml */ `
            <form>
                <field name="name" />
            </form>
        `,
        list: /* xml */ `
            <list>
                <field name="name" />
            </list>
        `,
        search: /* xml */ `
            <search>
                <field name="name" string="Name" />
            </search>
        `,
    };

    await mountView({
        type: "form",
        resModel: "partner",
        resId: 1,
        arch: /* xml */ `
            <form>
                <field name="timmy">
                    <kanban>
                        <templates>
                            <t t-name="card">
                                <div>
                                    <a
                                        type="delete"
                                        class="oi float-end delete_icon"
                                        data-icon="close"
                                    />
                                    <field name="name"/>
                                </div>
                            </t>
                        </templates>
                    </kanban>
                    <form>
                        <field name="name" />
                    </form>
                </field>
            </form>`,
    });

    expect(`.o_kanban_record:visible:not(.o-kanban-button-new)`).toHaveCount(2);
    expect(`.o_kanban_record:first`).toHaveText("gold");
    expect(`.o_kanban_renderer .delete_icon`).toBeVisible();
    expect(`.o_field_many2many .o-kanban-button-new:visible`).toHaveText("Add pokemon");

    // edit existing subrecord

    await clickKanbanRecord({ text: "gold" });

    await fieldInput("name").edit("new name");
    await clickModalButton({ text: "Save" });
    await animationFrame(); // todo: ????

    expect(".o_kanban_record:first:visible").toHaveText("new name");

    // add subrecords
    // -> single select
    await contains(".o_view_controller .btn:contains(Add pokemon)").click();

    expect(".modal .o_list_view tbody .o_list_record_selector").toHaveCount(3);

    await contains(".modal .o_list_view tbody tr:contains(red) .o_data_cell").click();

    expect(".o_kanban_record:visible:not(.o-kanban-button-new)").toHaveCount(3);
    expect(".o_kanban_record:contains(red)").toBeVisible();

    // -> multiple select
    await contains(".o_view_controller .btn:contains(Add pokemon)").click();
    expect(".modal .o_select_button").not.toBeEnabled();
    await animationFrame();

    expect(".modal .o_list_view tbody .o_list_record_selector").toHaveCount(2);

    await contains(".modal .o_list_view thead .o_list_record_selector input").click();
    await clickModalButton({ text: "Select" });

    expect(".modal .o_list_view").toHaveCount(0);
    expect(".o_kanban_record:visible:not(.o-kanban-button-new)").toHaveCount(5);

    // -> created record
    await contains(".o_view_controller .btn:contains(Add pokemon)").click();
    await clickModalButton({ text: "New" });

    expect(".modal .o_form_view .o_form_editable").toBeVisible();

    await fieldInput("name").edit("A new type");
    await clickModalButton({ text: "Save & Close" });

    expect(".o_kanban_record:visible:not(.o-kanban-button-new)").toHaveCount(6);
    expect(".o_kanban_record:contains(A new type)").toBeVisible();

    // delete subrecords
    await clickKanbanRecord({ text: "silver" });

    expect(".modal .modal-footer .o_btn_remove").toHaveCount(1);
    await clickModalButton({ text: "Remove" });

    expect(".modal").toHaveCount(0);
    expect(".o_kanban_record:visible:not(.o-kanban-button-new)").toHaveCount(5);
    expect(".o_kanban_record:contains(silver)").toHaveCount(0);

    await clickKanbanRecord({ text: "blue", target: ".delete_icon" });

    expect(".o_kanban_record:visible:not(.o-kanban-button-new)").toHaveCount(4);
    expect(".o_kanban_record:contains(blue)").toHaveCount(0);

    // save the record
    await clickSave();
});

test("many2many kanban(editable): properly handle add-label node attribute", async () => {
    Partner._records[0].timmy = [1];

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
                <form>
                    <field name="timmy" add-label="Add timmy" mode="kanban">
                        <kanban>
                            <templates>
                                <t t-name="card">
                                    <field name="name"/>
                                </t>
                            </templates>
                        </kanban>
                    </field>
                </form>`,
        resId: 1,
    });

    expect(".o_field_many2many[name=timmy] .o-kanban-button-new").toHaveText("Add timmy", {
        message: "In M2M Kanban, Add button should have 'Add timmy' label",
    });
});

test("field string is used in the SelectCreateDialog", async () => {
    PartnerType._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name"/></search>',
    };
    Turtle._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name"/></search>',
    };
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy">
                    <list>
                        <field name="name"/>
                    </list>
                </field>
                <field name="turtles" widget="many2many" string="Abcde">
                    <list>
                        <field name="name"/>
                    </list>
                </field>
            </form>`,
    });

    await contains(".o_field_x2many_list_row_add button:eq(0)").click();
    expect(".modal").toHaveCount(1);
    expect(".modal .modal-title").toHaveText("Add: pokemon");

    await contains(".modal .o_form_button_cancel").click();
    expect(".modal").toHaveCount(0);

    await contains(".o_field_x2many_list_row_add button:eq(1)").click();
    expect(".modal").toHaveCount(1);
    expect(".modal .modal-title").toHaveText("Add: Abcde");
});

test("many2many kanban: create action disabled", async () => {
    Partner._records[0].timmy = [1, 2];
    PartnerType._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name" string="Name"/></search>',
    };

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy">
                    <kanban create="0">
                        <templates>
                            <t t-name="card">
                                <div>
                                    <a type="delete" class="oi float-end delete_icon" data-icon="close"/>
                                    <field name="name"/>
                                </div>
                            </t>
                        </templates>
                    </kanban>
                </field>
            </form>`,
        resId: 1,
    });

    expect(".o-kanban-button-new").toHaveCount(1);
    expect(".o_kanban_renderer .delete_icon").toHaveCount(2);

    await contains(".o-kanban-button-new:eq(0)").click();
    expect(".modal .modal-footer .btn-primary").toHaveCount(1);
});

test("many2many kanban: conditional create/delete attrs", async () => {
    PartnerType._views = {
        form: '<form><field name="name"/></form>',
        list: '<list><field name="name"/></list>',
    };
    Partner._records[0].timmy = [1, 2];

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="color"/>
                <field name="timmy" create="color == 'red'" delete="color == 'red'">
                    <kanban>
                        <templates>
                            <t t-name="card">
                                <field name="name"/>
                            </t>
                        </templates>
                    </kanban>
                </field>
            </form>`,
        resId: 1,
    });

    // color is red
    expect(".o-kanban-button-new").toHaveCount(1, {
        message: '"Add" button should be available',
    });

    await contains(".o_kanban_record:contains(silver):eq(0)").click();
    expect(".modal .modal-footer .o_btn_remove").toHaveCount(1);
    await contains(".modal .modal-footer .o_form_button_cancel:eq(0)").click();

    await contains(".o-kanban-button-new:eq(0)").click();
    expect(".modal .modal-footer button").toHaveCount(3);
    await contains(".modal .modal-footer .o_form_button_cancel:eq(0)").click();

    // set color to black
    await editSelectMenu(".o_field_widget[name='color'] input", { value: "Black" });
    expect(".o-kanban-button-new").toHaveCount(1, {
        message: '"Add" button should still be available even after color field changed',
    });

    await contains(".o-kanban-button-new:eq(0)").click();
    // only select and cancel button should be available, create
    // button should be removed based on color field condition
    expect(".modal .modal-footer button").toHaveCount(2);
    await contains(".modal .modal-footer .o_form_button_cancel:eq(0)").click();

    await contains(".o_kanban_record:contains(silver):eq(0)").click();
    expect(".modal .modal-footer .o_btn_remove").toHaveCount(0);
});

test("many2many list (non editable): create a new record and click on action button 1", async () => {
    PartnerType._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name"/></search>',
    };
    onRpc((args) => {
        expect.step(args.method);
        if (args.method === "web_save") {
            expect(args.args[1]).toEqual({ name: "Hello" });
        }
    });
    onRpc("myaction", () => {
        expect.step(`action: myaction`);
        return true;
    });
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy">
                    <list>
                        <field name="name"/>
                    </list>
                    <form>
                        <header>
                            <button name="myaction" string="coucou" type="object"/>
                        </header>
                        <field name="name"/>
                    </form>
                </field>
            </form>`,
        resId: 1,
    });
    await contains(".o_field_x2many_list_row_add button").click();

    await contains(".modal .o_create_button").click();
    expect.verifySteps([
        "get_views",
        "web_read",
        "get_views",
        "web_search_read",
        "has_group",
        "onchange",
    ]);
    await contains(".modal [name='name'] input").edit("Hello");
    expect("[name='name'] input").toHaveValue("Hello");

    await contains(".modal .o_statusbar_buttons [name='myaction']").click();
    expect("[name='name'] input").toHaveValue("Hello");
    expect.verifySteps(["web_save", "action: myaction", "web_read"]);
});

test("many2many list (non editable): create a new record and click on action button 2", async () => {
    PartnerType._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name"/></search>',
    };
    onRpc((args) => {
        expect.step(args.method);
        if (args.method === "web_save" && args.args[0].length === 0) {
            expect(args.args[1]).toEqual({ name: "Hello" });
        }
    });
    onRpc("myaction", () => {
        expect.step(`action: myaction`);
        return true;
    });
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy">
                    <list>
                        <field name="name"/>
                    </list>
                    <form>
                        <header>
                            <button name="myaction" string="coucou" type="object"/>
                        </header>
                        <field name="name"/>
                    </form>
                </field>
            </form>`,
        resId: 1,
    });
    await contains(".o_field_x2many_list_row_add button").click();

    await contains(".modal .o_create_button").click();
    expect.verifySteps([
        "get_views",
        "web_read",
        "get_views",
        "web_search_read",
        "has_group",
        "onchange",
    ]);

    await contains(".modal [name='name'] input").edit("Hello");
    expect("[name='name'] input").toHaveValue("Hello");

    await contains(".modal .o_statusbar_buttons [name='myaction']").click();
    expect("[name='name'] input").toHaveValue("Hello");
    expect(queryAllTexts(".modal  .modal-footer button")).toEqual([
        "Save & Close",
        "Save & New",
        "Discard",
    ]);

    await contains(".modal [name='name'] input").edit("Hello (edited)");

    await contains(".modal-footer button").click();
    expect(".modal").toHaveCount(0);
    expect(queryAllTexts("[name='timmy'] .o_data_row")).toEqual(["Hello (edited)"]);

    expect.verifySteps(["web_save", "action: myaction", "web_read", "web_save", "web_read"]);
});

test("add a new record in a many2many non editable list", async () => {
    PartnerType._views = {
        list: '<list><field name="name"/></list>',
        form: '<form><field name="name"/></form>',
        search: '<search><field name="name"/></search>',
    };

    stepAllNetworkCalls();
    onRpc("web_save", ({ kwargs }) => {
        // should not read the record as we're closing the dialog
        expect(kwargs.specification).toEqual({});
    });
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy">
                    <list>
                        <field name="name"/>
                    </list>
                </field>
            </form>`,
    });

    await contains(".o_field_x2many_list_row_add button").click();
    await contains(".o_dialog .o_create_button").click();
    await contains(".o_dialog .o_field_widget[name=name] input").edit("a name");
    await contains(".o_dialog .o_form_button_save").click();
    expect.verifySteps([
        "/web/webclient/translations",
        "/web/webclient/load_menus",
        "get_views",
        "onchange",
        "get_views",
        "web_search_read",
        "has_group",
        "get_views",
        "onchange",
        "web_save",
        "web_read",
    ]);
});

test("add record in a many2many non editable list with context", async () => {
    expect.assertions(1);

    PartnerType._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name"/></search>',
    };
    onRpc("web_search_read", (args) => {
        // done by the SelectCreateDialog
        expect(args.kwargs.context).toEqual({
            abc: 2,
            allowed_company_ids: [1],
            lang: "en",
            tz: "taht",
            uid: 7,
        });
    });
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="int_field"/>
                <field name="timmy" context="{'abc': int_field}">
                    <list>
                        <field name="name"/>
                    </list>
                </field>
            </form>`,
    });

    await contains(".o_field_widget[name=int_field] input").edit("2");
    await contains(".o_field_x2many_list_row_add button").click();
});

test("many2many list (editable): edition", async () => {
    Partner._records[0].timmy = [1, 2];
    PartnerType._records.push({ id: 15, name: "bronze", color: 6 });
    PartnerType._fields.float_field = fields.Float({ string: "Float" });

    PartnerType._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name"/></search>',
    };
    onRpc((args) => {
        expect.step(args.method);
        if (args.method === "write") {
            expect(args.args[1].timmy).toEqual([
                [6, false, [12, 15]],
                [1, 12, { name: "new name" }],
            ]);
        }
    });
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy">
                    <list editable="top">
                        <field name="name"/>
                        <field name="float_field"/>
                    </list>
                </field>
            </form>`,
        resId: 1,
    });

    expect(".o_list_renderer td.o_list_number").toHaveCount(2);
    expect(".o_list_renderer tbody td:eq(1)").toHaveText("gold", {
        message: "name of first subrecord should be the one in DB",
    });
    expect(".o_list_record_remove").toHaveCount(2);
    expect("td.o_list_record_remove button").toHaveAttribute("data-icon", "close");
    expect(".o_field_x2many_list_row_add").toHaveCount(1);

    // edit existing subrecord
    await contains(".o_list_renderer tbody td:eq(1)").click();
    expect(".modal").toHaveCount(0);
    expect(".o_list_renderer tbody tr:eq(1)").toHaveClass("o_selected_row");
    await contains(".o_selected_row div[name=name] input").edit("new name", { confirm: false });
    expect(".o_list_renderer .o_data_row:eq(0)").toHaveClass("o_selected_row");
    expect(".o_list_renderer div[name=name] input").toBeFocused({
        message: "edited field should still have the focus",
    });
    await contains(".o_form_view").click();
    expect(".o_list_renderer tbody tr:eq(1)").not.toHaveClass("o_selected_row");
    expect(".o_list_renderer tbody td:eq(1)").toHaveText("new name", {
        message: "value of subrecord should have been updated",
    });
    expect.verifySteps(["get_views", "web_read"]);

    // add new subrecords
    await contains(".o_field_x2many_list_row_add button").click();
    expect(".modal").toHaveCount(1);
    expect(".modal .o_list_view .o_data_row").toHaveCount(1);
    await contains(".modal .o_list_view .o_data_row .o_data_cell").click();
    expect(".modal .o_list_view").toHaveCount(0);
    expect(".o_list_renderer td.o_list_number").toHaveCount(3);

    // remove subrecords
    await contains(".o_list_record_remove:eq(1)").click();
    expect(".o_list_renderer td.o_list_number").toHaveCount(2);
    expect(".o_list_renderer tbody .o_data_row td:eq(0)").toHaveText("new name", {
        message: "the updated row still has the correct values",
    });

    // save
    await clickSave();
    expect(".o_list_renderer td.o_list_number").toHaveCount(2);
    expect(".o_list_renderer .o_data_row td:eq(0)").toHaveText("new name", {
        message: "the updated row still has the correct values",
    });

    expect.verifySteps([
        "get_views", // list view in dialog
        "web_search_read", // list view in dialog
        "has_group",
        "web_read", // relational field (updated)
        "web_save", // save main record
    ]);
});

test("many2many list (editable): edit and remove a linked record", async () => {
    Partner._records[0].timmy = [1, 2];
    PartnerType._records.push({ id: 15, name: "bronze", color: 6 });
    PartnerType._views = { list: '<list><field name="name"/></list>', search: "<search/>" };
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args[1]).toEqual({ timmy: [[3, 1]] });
    });
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `<form><field name="timmy"><list editable="bottom"><field name="name"/></list></field></form>`,
        resId: 1,
    });
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["gold", "silver"]);

    // link a record
    await contains(".o_field_x2many_list_row_add button").click();
    await contains(".modal .o_data_row .o_data_cell").click();
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["gold", "silver", "bronze"]);

    // edit it
    await contains(".o_data_row:eq(2) .o_data_cell").click();
    await contains(".o_selected_row div[name=name] input").edit("new name", { confirm: "blur" });
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["gold", "silver", "new name"]);

    // remove it, and remove an initial record
    await contains(".o_list_record_remove:eq(2)").click();
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["gold", "silver"]);
    await contains(".o_list_record_remove:eq(0)").click();
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["silver"]);

    // add the initial record back, and remove it again
    await contains(".o_field_x2many_list_row_add button").click();
    await contains(".modal .o_data_row:contains(gold) .o_data_cell").click();
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["silver", "gold"]);
    await contains(".o_list_record_remove:eq(1)").click();
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["silver"]);

    await clickSave();
    expect.verifySteps(["web_save"]);
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["silver"]);
});

test("many2many list (editable): edit, remove and add back a record", async () => {
    Partner._records[0].timmy = [1, 2];
    PartnerType._views = { list: '<list><field name="name"/></list>', search: "<search/>" };
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args[1]).toEqual({
            timmy: [[3, 1], [4, 1], [1, 1, { name: "new name" }]],
        });
    });
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `<form><field name="timmy"><list editable="bottom"><field name="name"/></list></field></form>`,
        resId: 1,
    });
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["gold", "silver"]);

    // edit a record
    await contains(".o_data_row:eq(0) .o_data_cell").click();
    await contains(".o_selected_row div[name=name] input").edit("new name", { confirm: "blur" });
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["new name", "silver"]);

    // remove it
    await contains(".o_list_record_remove:eq(0)").click();
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["silver"]);

    // add it back: the change is kept, and saved
    await contains(".o_field_x2many_list_row_add button").click();
    await contains(".modal .o_data_row .o_data_cell").click();
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["silver", "new name"]);

    await clickSave();
    expect.verifySteps(["web_save"]);
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["silver", "new name"]);
});

test("many2many list (editable): onchange updating and linking back a removed record", async () => {
    Partner._fields.timmy = fields.Many2many({ relation: "partner.type", onChange: () => {} });
    Partner._records[0].timmy = [1, 2];
    onRpc("onchange", () => ({
        value: { timmy: [[1, 1, { name: "from onchange" }], [4, 1]] },
    }));
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args[1]).toEqual({
            timmy: [[3, 1], [1, 1, { name: "from onchange" }], [4, 1]],
        });
    });
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `<form><field name="timmy"><list editable="bottom"><field name="name"/></list></field></form>`,
        resId: 1,
    });
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["gold", "silver"]);

    // remove a record: the onchange updates it and links it back
    await contains(".o_list_record_remove:eq(0)").click();
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["silver", "from onchange"]);

    await clickSave();
    expect.verifySteps(["web_save"]);
    expect(queryAllTexts(".o_data_row .o_data_cell")).toEqual(["silver", "from onchange"]);
});

test("many2many: create & delete attributes (both true)", async () => {
    Partner._records[0].timmy = [1, 2];

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy">
                    <list create="true" delete="true">
                        <field name="color"/>
                    </list>
                </field>
            </form>`,
        resId: 1,
    });

    expect(".o_field_x2many_list_row_add").toHaveCount(1);
    expect(".o_list_record_remove").toHaveCount(2);
});

test("many2many: create & delete attributes (both false)", async () => {
    Partner._records[0].timmy = [1, 2];

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy">
                    <list create="false" delete="false">
                        <field name="color"/>
                    </list>
                </field>
            </form>`,
        resId: 1,
    });

    expect(".o_field_x2many_list_row_add").toHaveCount(1);
    expect(".o_list_record_remove").toHaveCount(2);
});

test("many2many list: create action disabled", async () => {
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy">
                    <list create="0">
                        <field name="name"/>
                    </list>
                </field>
            </form>`,
        resId: 1,
    });

    expect(".o_field_x2many_list_row_add").toHaveCount(1);
});

test("fieldmany2many list comodel not writable", async () => {
    /**
     * Many2Many List should behave as the m2m_tags
     * that is, the relation can be altered even if the comodel itself is not CRUD-able
     * This can happen when someone has read access alone on the comodel
     * and full CRUD on the current model
     */
    expect.assertions(12);

    PartnerType._views = {
        list: `
            <list create="false" delete="false" edit="false">
                <field name="name"/>
            </list>`,
        search: '<search><field name="name"/></search>',
    };
    onRpc("partner", "web_save", ({ args }) => {
        if (args[0].length === 0) {
            expect(args[1]).toEqual({ timmy: [[4, 1]] });
        } else {
            expect(args[1]).toEqual({ timmy: [[3, 1]] });
        }
    });
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy" widget="many2many" can_create="False" can_write="False"/>
            </form>`,
    });

    expect(".o_field_many2many .o_field_x2many_list_row_add").toHaveCount(1);
    await contains(".o_field_many2many .o_field_x2many_list_row_add button").click();
    expect(".modal").toHaveCount(1);

    expect(".modal-footer button").toHaveCount(2);
    expect(".modal-footer button.o_select_button").toHaveCount(1);
    expect(".modal-footer button.o_form_button_cancel").toHaveCount(1);

    await contains(".modal .o_list_view .o_data_cell").click();
    expect(".modal").toHaveCount(0);

    expect(".o_field_many2many .o_data_row").toHaveCount(1);
    expect(queryAllTexts(".o_field_many2many .o_data_row")).toEqual(["gold"]);
    expect(".o_field_many2many .o_field_x2many_list_row_add").toHaveCount(1);

    await clickSave();

    expect(".o_field_many2many .o_data_row .o_list_record_remove").toHaveCount(1);
    await contains(".o_field_many2many .o_data_row .o_list_record_remove").click();
    await clickSave();
});

test("many2many list: conditional create/delete attrs", async () => {
    Partner._records[0].timmy = [1, 2];

    PartnerType._views = {
        list: '<list><field name="name"/></list>',
    };

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="color"/>
                <field name="timmy" create="color == 'red'" delete="color == 'red'">
                    <list>
                        <field name="name"/>
                    </list>
                </field>
            </form>`,
        resId: 1,
    });

    // color is red -> create and delete actions are available
    expect(".o_field_x2many_list_row_add").toHaveCount(1, {
        message: "should have the 'Add an item' link",
    });
    expect(".o_list_record_remove").toHaveCount(2);

    await contains(".o_field_x2many_list_row_add button:eq(0)").click();

    expect(".modal .modal-footer button").toHaveCount(3);

    await contains(".modal .modal-footer .o_form_button_cancel:eq(0)").click();

    // set color to black -> create and delete actions are no longer available
    await editSelectMenu(".o_field_widget[name='color'] input", { value: "Black" });

    // add a line and remove icon should still be there as they don't create/delete records,
    // but rather add/remove links
    expect(".o_field_x2many_list_row_add").toHaveCount(1);
    expect(".o_list_record_remove").toHaveCount(2);

    await contains(".o_field_x2many_list_row_add button:eq(0)").click();
    expect(".modal .modal-footer button").toHaveCount(2);
});

test("many2many field with link/unlink attrs (list)", async () => {
    Partner._records[0].timmy = [1, 2];
    PartnerType._views = {
        list: '<list><field name="name"/></list>',
    };

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="color"/>
                <field name="timmy" link="color =='red'" unlink="color == 'red'">
                    <list>
                        <field name="name"/>
                    </list>
                </field>
            </form>`,
        resId: 1,
    });

    // color is red -> link and unlink actions are available
    expect(".o_field_x2many_list_row_add").toHaveCount(1);
    expect(".o_list_record_remove").toHaveCount(2);

    await contains(".o_field_x2many_list_row_add button:eq(0)").click();

    expect(".modal .modal-footer button").toHaveCount(3);

    await contains(".modal .modal-footer .o_form_button_cancel:eq(0)").click();

    // set color to black -> link and unlink actions are no longer available
    await editSelectMenu(".o_field_widget[name='color'] input", { value: "Black" });

    expect(".o_field_x2many_list_row_add").toHaveCount(0);
    expect(".o_list_record_remove").toHaveCount(0);
});

test('many2many field with link/unlink attrs (list, create="0")', async () => {
    Partner._records[0].timmy = [1, 2];
    PartnerType._views = {
        list: '<list><field name="name"/></list>',
    };

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="color"/>
                <field name="timmy" link="color == 'red'" unlink="color == 'red'">
                    <list create="0">
                        <field name="name"/>
                    </list>
                </field>
            </form>`,
        resId: 1,
    });

    // color is red -> link and unlink actions are available
    expect(".o_field_x2many_list_row_add").toHaveCount(1);
    expect(".o_list_record_remove").toHaveCount(2);

    await contains(".o_field_x2many_list_row_add button:eq(0)").click();

    expect(".modal .modal-footer button").toHaveCount(2);

    await contains(".modal .modal-footer .o_form_button_cancel:eq(0)").click();

    // set color to black -> link and unlink actions are no longer available
    await editSelectMenu(".o_field_widget[name='color'] input", { value: "Black" });

    expect(".o_field_x2many_list_row_add").toHaveCount(0);
    expect(".o_list_record_remove").toHaveCount(0);
});

test("many2many field with link attr (kanban)", async () => {
    Partner._records[0].timmy = [1, 2];

    PartnerType._views = {
        list: '<list><field name="name"/></list>',
    };

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="color"/>
                <field name="timmy" link="color == 'red'">
                    <kanban>
                        <templates>
                            <t t-name="card">
                                <field name="name"/>
                            </t>
                        </templates>
                    </kanban>
                </field>
            </form>`,
        resId: 1,
    });

    // color is red -> link and unlink actions are available
    expect(".o-kanban-button-new").toHaveCount(1);

    await contains(".o-kanban-button-new").click();

    expect(".modal .modal-footer button").toHaveCount(3);

    await contains(".modal .modal-footer .o_form_button_cancel:eq(0)").click();

    // set color to black -> link and unlink actions are no longer available
    await editSelectMenu(".o_field_widget[name='color'] input", { value: "Black" });

    expect(".o-kanban-button-new").toHaveCount(0);
});

test('many2many field with link attr (kanban, create="0")', async () => {
    Partner._records[0].timmy = [1, 2];
    PartnerType._views = {
        list: '<list><field name="name"/></list>',
    };

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="color"/>
                <field name="timmy" link="color == 'red'">
                    <kanban create="0">
                        <templates>
                            <t t-name="card">
                                <field name="name"/>
                            </t>
                        </templates>
                    </kanban>
                </field>
            </form>`,
        resId: 1,
    });

    // color is red -> link and unlink actions are available
    expect(".o-kanban-button-new").toHaveCount(1);

    await contains(".o-kanban-button-new").click();

    expect(".modal .modal-footer button").toHaveCount(2);

    await contains(".modal .modal-footer .o_form_button_cancel:eq(0)").click();

    // set color to black -> link and unlink actions are no longer available
    await editSelectMenu(".o_field_widget[name='color'] input", { value: "Black" });

    expect(".o-kanban-button-new").toHaveCount(0);
});

test("readonly many2many field: edit record", async () => {
    Partner._records[0].timmy = [1, 2];

    onRpc("web_save", ({ args }) => {
        expect.step(`save ${args[1].name}`);
    });
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="color"/>
                <field name="timmy" readonly="1">
                    <list>
                        <field name="name"/>
                    </list>
                    <form>
                        <field name="name"/>
                    </form>
                </field>
            </form>`,
        resId: 1,
    });

    expect(".o_field_widget[name=timmy]").toHaveClass("o_readonly_modifier");
    expect(".o_field_x2many_list_row_add").toHaveCount(0);
    expect(".o_list_record_remove").toHaveCount(0);
    expect(queryAllTexts(".o_data_cell")).toEqual(["gold", "silver"]);

    await contains(".o_data_row:first .o_data_cell").click();
    expect(".o_dialog .o_form_renderer").toHaveClass("o_form_editable");

    await contains(".o_dialog .o_field_widget[name=name] input").edit("new name");
    await contains(".o_dialog .o_form_button_save").click();
    expect(queryAllTexts(".o_data_cell")).toEqual(["new name", "silver"]);
    expect.verifySteps(["save new name"]);
});

test("many2many list: list of id as default value", async () => {
    Partner._fields.turtles = fields.Many2many({
        relation: "turtle",
        relation_field: "turtle_trululu",
        default: [
            [4, 2],
            [4, 3],
        ],
    });

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="turtles">
                    <list>
                        <field name="turtle_foo"/>
                    </list>
                </field>
            </form>
        `,
    });

    expect(queryAllTexts("td.o_data_cell")).toEqual(["blip", "kawa"]);
});

test("context and domain dependent on an x2m must contain the list of current ids for the x2m", async () => {
    expect.assertions(2);

    Partner._fields.turtles = fields.Many2many({
        relation: "turtle",
        relation_field: "turtle_trululu",
        default: [
            [4, 2],
            [4, 3],
        ],
    });
    Turtle._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name"/></search>',
    };
    onRpc("web_search_read", (args) => {
        expect(args.kwargs.domain).toEqual(["&", ["id", "in", [2, 3]], "!", ["id", "in", [2, 3]]]);
        expect(args.kwargs.context.test).toEqual([2, 3]);
    });

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
        <form>
            <field name="turtles" context="{'test': turtles}" domain="[('id', 'in', turtles)]">
                <list>
                    <field name="turtle_foo"/>
                </list>
            </field>
        </form>`,
    });
    await contains(".o_field_x2many_list_row_add button").click();
});

test("many2many list with x2many: add a record", async () => {
    PartnerType._fields.m2m = fields.Many2many({
        string: "M2M",
        relation: "turtle",
    });
    PartnerType._records[0].m2m = [1, 2];
    PartnerType._records[1].m2m = [2, 3];

    PartnerType._views = {
        list: `
            <list>
                <field name="name"/>
                <field name="m2m" widget="many2many_tags"/>
            </list>`,
        search: '<search><field name="name" string="Name"/></search>',
    };
    onRpc((args) => {
        if (args.method !== "get_views") {
            expect.step(args.route.split("/").at(-1) + " on " + args.model);
        }
    });

    await mountView({
        type: "form",
        resModel: "partner",
        arch: '<form><field name="timmy"/></form>',
        resId: 1,
    });

    await contains(".o_field_x2many_list_row_add button").click();
    await contains(".modal .o_data_row:first .o_data_cell:eq(0)").click();

    expect(".o_data_row").toHaveCount(1);
    expect(queryAllTexts(".o_data_row:first .o_tag_badge_text")).toEqual(["leonardo", "donatello"]);

    await contains(".o_field_x2many_list_row_add button").click();
    await contains(".modal .o_data_row .o_data_cell:eq(1)").click();

    expect(".o_data_row").toHaveCount(2);
    expect(queryAllTexts(".o_data_row:eq(1) .o_tag_badge_text")).toEqual(["donatello", "raphael"]);

    expect.verifySteps([
        "web_read on partner",
        "web_search_read on partner.type",
        "has_group on res.users",
        "web_read on partner.type",
        "web_search_read on partner.type",
        "web_read on partner.type",
    ]);
});

test("many2many with a domain", async () => {
    // The domain specified on the field should not be replaced by the potential
    // domain the user writes in the dialog, they should rather be concatenated
    PartnerType._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name" string="Name"/></search>',
    };

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy" domain="[['name', '=', 'gold']]"/>
            </form>`,
        resId: 1,
    });

    await contains(".o_field_x2many_list_row_add button").click();
    expect(".modal .o_data_row").toHaveCount(1);
    await contains(`.modal .o_searchview input`).edit("s");
    await press("enter");
    await animationFrame();

    expect(".modal .o_data_row").toHaveCount(0);
});

test("many2many list (editable): edition concurrence", async () => {
    Partner._records[0].timmy = [1, 2];
    PartnerType._records.push({ id: 15, name: "bronze", color: 6 });
    PartnerType._fields.float_field = fields.Float({ string: "Float" });
    PartnerType._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name" string="Name"/></search>',
    };

    onRpc((args) => {
        expect.step(args.method);
        if (args.method === "web_save") {
            expect(args.args[1]).toEqual({
                timmy: [[3, 1]],
            });
        }
    });

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy">
                    <list editable="top">
                        <field name="display_name"/>
                        <field name="float_field"/>
                    </list>
                </field>
            </form>`,
        resId: 1,
    });

    queryFirst(".o_list_record_remove").click();
    queryFirst(".o_list_record_remove").click();
    await clickSave();
    expect.verifySteps(["get_views", "web_read", "web_save"]);
});

test("many2many editable list: delete with confirmation (cancel, then delete again)", async () => {
    class ListRendererWithConfirmation extends ListRenderer {
        setup() {
            this.dialog = useService("dialog");
            super.setup();
        }
        onDeleteRecord(record) {
            return new Promise((resolve) => {
                this.dialog.add(ConfirmationDialog, {
                    body: "Are you sure you want to delete this record?",
                    confirm: () => super.onDeleteRecord(record).then(resolve),
                    cancel: resolve,
                });
            });
        }
    }
    class X2ManyFieldWithConfirmation extends X2ManyField {
        static components = {
            ...X2ManyField.components,
            ListRenderer: ListRendererWithConfirmation,
        };
    }
    const x2ManyFieldWithConfirmation = {
        ...x2ManyField,
        component: X2ManyFieldWithConfirmation,
        additionalClasses: ["o_field_one2many"],
    };
    registry.category("fields").add("x2many_with_confirmation", x2ManyFieldWithConfirmation);

    Partner._records[0].timmy = [1, 2];

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy" widget="x2many_with_confirmation">
                    <list editable="top">
                        <field name="display_name"/>
                    </list>
                </field>
            </form>`,
        resId: 1,
    });

    expect(".o_data_row").toHaveCount(2);

    await contains(".o_list_record_remove button").click();
    expect(".o_dialog").toHaveCount(1);

    await contains(".o_dialog footer .btn-secondary").click();
    expect(".o_dialog").toHaveCount(0);
    expect(".o_data_row").toHaveCount(2);

    await runAllTimers(); // the button is disabled (programmatically) for a while
    await contains(".o_list_record_remove button").click();
    expect(".o_dialog").toHaveCount(1);

    await contains(".o_dialog footer .btn-primary").click();
    expect(".o_dialog").toHaveCount(0);
    expect(".o_data_row").toHaveCount(1);
});

test("many2many list with onchange and edition of a record", async () => {
    Partner._fields.turtles = fields.Many2many({
        relation: "turtle",
        relation_field: "turtle_trululu",
        onChange: function () {},
    });

    Turtle._views = {
        form: '<form string="Turtle Power"><field name="turtle_bar"/></form>',
    };
    onRpc((args) => {
        expect.step(args.method);
    });

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="turtles">
                    <list>
                        <field name="turtle_foo"/>
                    </list>
                </field>
            </form>`,
        resId: 1,
    });
    expect.verifySteps(["get_views", "web_read"]);

    await contains("td.o_data_cell").click();
    expect.verifySteps(["get_views", "web_read"]);

    await contains(".modal-body input[type=checkbox]").click();
    await contains(".modal .modal-footer .btn-primary").click();
    expect.verifySteps(["web_save"]);
    expect(".o_form_button_save").not.toBeVisible();
});

test("many2many concurrency edition", async () => {
    Partner._fields.turtles = fields.Many2many({
        relation: "turtle",
        relation_field: "turtle_trululu",
        onChange: function () {},
    });
    Turtle._records.push({
        id: 4,
        name: "Bloop",
        turtle_bar: true,
        turtle_foo: "Bloop",
        partner_ids: [],
    });
    Partner._records[0].turtles = [1, 2, 3, 4];
    Turtle._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name" string="Name"/></search>',
    };

    const def = Promise.withResolvers();
    let firstOnChange = false;
    onRpc("onchange", async () => {
        if (!firstOnChange) {
            firstOnChange = true;
            await def.promise;
        }
    });

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="turtles">
                    <list>
                        <field name="turtle_foo"/>
                    </list>
                </field>
            </form>`,
        resId: 1,
    });
    expect(".o_data_row").toHaveCount(4);
    await contains(".o_data_row .o_list_record_remove").click();
    await contains(".o_data_row .o_list_record_remove").click();
    await contains(".o_field_x2many_list_row_add button").click();
    // the dialog opens once the pending onchange is done
    expect(".modal").toHaveCount(0);
    def.resolve();
    await contains(".modal .o_data_row td.o_data_cell:eq(0)").click();
    expect(".o_data_row").toHaveCount(3);
});

test("many2many widget: creates a new record with a context containing the parentID", async () => {
    Turtle._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name"/></search>',
        form: '<form string="Turtle Power"><field name="turtle_trululu"/></form>',
    };
    onRpc(({ args, method, kwargs }) => {
        expect.step(method);
        if (method === "onchange") {
            expect(kwargs.context.default_turtle_trululu).toBe(1);
            expect(args).toEqual([
                [],
                {},
                [],
                {
                    turtle_foo: {},
                    turtle_trululu: {
                        fields: {
                            display_name: {},
                        },
                    },
                },
            ]);
        }
    });

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="turtles" widget="many2many" context="{'default_turtle_trululu': id}" >
                    <list>
                        <field name="turtle_foo"/>
                    </list>
                </field>
            </form>`,
        resId: 1,
    });
    expect.verifySteps(["get_views", "web_read"]);

    await contains(".o_field_x2many_list_row_add button").click();
    expect.verifySteps(["get_views", "web_search_read", "has_group"]);

    await contains(".o_create_button").click();
    expect("[name='turtle_trululu'] input").toHaveValue("first record");
    expect.verifySteps(["get_views", "onchange"]);
});

test("onchange with 40+ commands for a many2many", async () => {
    // this test ensures that the basic_model correctly handles more LINK_TO
    // commands than the limit of the dataPoint (40 for x2many kanban)
    expect.assertions(10);

    // create a lot of partner_types that will be linked by the onchange
    const commands = [];
    for (let id = 100; id < 145; id++) {
        PartnerType._records.push({ id, name: "type " + id });
        commands.push(Command.link(id));
    }
    Partner._fields.foo = fields.Char({
        default: "My little Foo Value",
        onChange: function (obj) {
            obj.timmy = commands;
        },
    });
    onRpc((args) => {
        expect.step(args.method);
        if (args.method === "web_save") {
            expect(args.args[1].timmy).toEqual(commands.map((c) => [c[0], c[1]]));
        }
    });

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="foo"/>
                <field name="timmy">
                    <kanban>
                        <templates>
                            <t t-name="card">
                                <field name="name"/>
                            </t>
                        </templates>
                    </kanban>
                </field>
            </form>`,
        resId: 1,
    });

    expect.verifySteps(["get_views", "web_read"]);

    await contains(".o_field_widget[name=foo] input").edit("trigger onchange");
    expect.verifySteps(["onchange"]);
    expect(".o_kanban_record:not(.o_kanban_ghost):not(.o-kanban-button-new)").toHaveCount(40);
    await contains(".o_field_widget[name=timmy] .o_pager_next:eq(0)").click();
    expect.verifySteps([]);
    expect(".o_kanban_record:not(.o_kanban_ghost):not(.o-kanban-button-new)").toHaveCount(5);

    await clickSave();

    expect(".o_kanban_record:not(.o_kanban_ghost):not(.o-kanban-button-new)").toHaveCount(40);

    await contains(".o_field_widget[name=timmy] .o_pager_next:eq(0)").click();
    expect(".o_kanban_record:not(.o_kanban_ghost):not(.o-kanban-button-new)").toHaveCount(5);

    await contains(".o_field_widget[name=timmy] .o_pager_next:eq(0)").click();
    expect(".o_kanban_record:not(.o_kanban_ghost):not(.o-kanban-button-new)").toHaveCount(40);

    expect.verifySteps(["web_save", "web_read"]);
});

test.tags("desktop");
test("onchange with 40+ commands for a many2many on desktop", async () => {
    // this test ensures that the basic_model correctly handles more LINK_TO
    // commands than the limit of the dataPoint (40 for x2many kanban)

    // create a lot of partner_types that will be linked by the onchange
    const commands = [];
    for (let id = 100; id < 145; id++) {
        PartnerType._records.push({ id, name: "type " + id });
        commands.push(Command.link(id));
    }
    Partner._fields.foo = fields.Char({
        default: "My little Foo Value",
        onChange: function (obj) {
            obj.timmy = commands;
        },
    });

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="foo"/>
                <field name="timmy">
                    <kanban>
                        <templates>
                            <t t-name="card">
                                <field name="name"/>
                            </t>
                        </templates>
                    </kanban>
                </field>
            </form>`,
        resId: 1,
    });

    await contains(".o_field_widget[name=foo] input").edit("trigger onchange");
    expect(".o_x2m_control_panel .o_pager_counter").toHaveText("1-40 / 45");
    await contains(".o_field_widget[name=timmy] .o_pager_next:eq(0)").click();
    expect(".o_x2m_control_panel .o_pager_counter").toHaveText("41-45 / 45");

    await clickSave();

    expect(".o_x2m_control_panel .o_pager_counter").toHaveText("1-40 / 45");

    await contains(".o_field_widget[name=timmy] .o_pager_next:eq(0)").click();
    expect(".o_x2m_control_panel .o_pager_counter").toHaveText("41-45 / 45");

    await contains(".o_field_widget[name=timmy] .o_pager_next:eq(0)").click();
    expect(".o_x2m_control_panel .o_pager_counter").toHaveText("1-40 / 45");
});

test("default_get, onchange, onchange on m2m", async () => {
    expect.assertions(1);
    Partner._fields.int_field = fields.Integer({ onChange: function () {} });

    let firstOnChange = true;
    onRpc("onchange", (args) => {
        if (firstOnChange) {
            firstOnChange = false;
            return {
                value: {
                    timmy: [[1, 12, { name: "gold" }]],
                },
            };
        } else {
            expect(args.args[1]).toEqual({
                display_name: false,
                int_field: 2,
                timmy: [[1, 12, { name: "gold" }]],
            });
        }
    });

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <sheet>
                    <field name="timmy">
                        <list>
                            <field name="name"/>
                        </list>
                    </field>
                    <field name="int_field"/>
                </sheet>
            </form>`,
    });

    await contains(".o_field_widget[name=int_field] input").edit(2);
});

test("onchange replacing a new record of a many2many", async () => {
    Partner._fields.int_field = fields.Integer({ onChange: function () {} });

    onRpc("onchange", ({ args }) => {
        if (!args[2].length) {
            return { value: { timmy: [[0, 0, { name: "first" }]] } };
        }
        // the server unlinks the new record by its virtual id and creates another one
        const [[, virtualId]] = args[1].timmy;
        return {
            value: {
                timmy: [
                    [3, virtualId],
                    [0, 0, { name: "second" }],
                ],
            },
        };
    });
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        expect(args[1].timmy.map(([command, , values]) => [command, values])).toEqual([
            [0, { name: "second" }],
        ]);
    });

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="int_field"/>
                <field name="timmy">
                    <list>
                        <field name="name"/>
                    </list>
                </field>
            </form>`,
    });
    expect(queryAllTexts(".o_data_cell")).toEqual(["first"]);

    await contains(".o_field_widget[name=int_field] input").edit(2);
    expect(queryAllTexts(".o_data_cell")).toEqual(["second"]);

    await clickSave();
    expect.verifySteps(["web_save"]);
});

test("many2many list add *many* records, remove, re-add", async () => {
    Partner._fields.timmy = fields.Many2many({
        relation: "partner.type",
        string: "pokemon",
        domain: [["color", "=", 2]],
        onChange: true,
    });
    PartnerType._fields.product_ids = fields.Many2many({
        string: "Product",
        relation: "product.product",
    });

    for (let i = 0; i < 50; i++) {
        const new_record_partner_type = { id: 100 + i, name: "batch" + i, color: 2 };
        PartnerType._records.push(new_record_partner_type);
    }

    PartnerType._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name"/><field name="color"/></search>',
    };
    onRpc("get_formview_id", (args) => {
        expect(args.args[0]).toEqual([1]);
    });

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy" widget="many2many">
                    <list>
                        <field name="name"/>
                        <field name="product_ids" widget="many2many_tags"/>
                    </list>
                </field>
            </form>`,
        resId: 1,
    });

    // First round: add 51 records in batch
    await contains(".o_field_x2many_list_row_add button").click();

    expect(".modal-lg").toHaveCount(1);

    await contains("thead input[type=checkbox]:eq(0)").click();
    await animationFrame();

    await contains(".btn.btn-primary.o_select_button:eq(0)").click();

    expect(".o_data_row").toHaveCount(51); // the 50 in batch + 'gold'

    expect(
        ".o_field_many2many.o_field_widget .o_field_x2many.o_field_x2many_list .o_cp_pager"
    ).toHaveCount(0);

    await clickSave();

    expect(
        ".o_field_many2many.o_field_widget .o_field_x2many.o_field_x2many_list .o_cp_pager"
    ).toHaveCount(1);

    expect(
        ".o_field_many2many.o_field_widget .o_field_x2many.o_field_x2many_list .o_pager_value"
    ).toHaveText("1-40");

    // Secound round: remove one record
    await contains(
        ".o_field_many2many.o_field_widget .o_field_x2many.o_field_x2many_list .o_list_record_remove:eq(0)"
    ).click();
    expect(
        ".o_field_many2many.o_field_widget .o_field_x2many.o_field_x2many_list .o_pager_limit"
    ).toHaveText("50");

    // Third round: re-add 1 records
    await contains(".o_field_x2many_list_row_add button:eq(0)").click();

    expect(".modal-lg").toHaveCount(1);

    await contains("thead input[type=checkbox]:eq(0)").click();
    await animationFrame();

    await contains(".btn.btn-primary.o_select_button:eq(0)").click();

    expect(".o_data_row").toHaveCount(41);
});

test("many2many kanban: action/type attribute", async () => {
    Partner._records[0].timmy = [1];
    onRpc("a1", () => {
        expect.step(`action: a1`);
        return true;
    });
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy">
                    <kanban action="a1" type="object">
                        <templates>
                            <t t-name="card">
                                <field name="name"/>
                            </t>
                        </templates>
                    </kanban>
                </field>
            </form>`,
        resId: 1,
    });
    await contains(".o_kanban_record").click();
    expect.verifySteps(["action: a1"]);
});

test("select create with _view_ref as text", async () => {
    PartnerType._views = {
        [["list", "my.little.string"]]: `<list><field name="name"/></list>`,
    };
    patchWithCleanup(many2XAutocompleteProps, {
        searchLimit: t.number().optional(1),
    });
    let checkGetViews = false;
    onRpc("get_views", (args) => {
        if (checkGetViews) {
            expect.step("get_views");
            expect(args.kwargs.views).toEqual([
                [false, "list"],
                [false, "search"],
            ]);
            expect(args.kwargs.context.list_view_ref).toBe("my.little.string");
        }
    });

    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy" widget="many2many_tags" context="{ 'list_view_ref': 'my.little.string' }"/>
            </form>`,
    });
    await contains(".o_field_many2many_selection input").click();
    checkGetViews = true;
    await contains(".o_m2o_dropdown_option_search_more").click();
    expect.verifySteps([`get_views`]);

    expect(".modal").toHaveCount(1);
    expect(".modal-title").toHaveText("Search: pokemon");
});

test("many2many basic keys in field evalcontext -- in list", async () => {
    expect.assertions(5);
    PartnerType._fields.partner_id = fields.Many2one({
        string: "Partners",
        relation: "partner",
    });
    Partner._records.push({ id: 7, name: "default partner" });
    PartnerType._views = {
        form: `<form><field name="partner_id" /></form>`,
    };

    cookie.set("cids", "3");
    serverState.companies = [
        { id: 3, name: "Hermit", sequence: 1 },
        { id: 2, name: "Herman's", sequence: 2 },
        { id: 1, name: "Heroes TM", sequence: 3 },
    ];
    onRpc("onchange", (args) => {
        expect(args.kwargs.context.uid).toBe(7);
        expect(args.kwargs.context.allowed_company_ids).toEqual([3]);
        expect(args.kwargs.context.company_id).toBe(3);
    });

    await mountView({
        type: "list",
        resModel: "partner",
        arch: `
            <list editable="top">
                <field name="timmy" widget="many2many_tags" context="{ 'default_partner_id': uid, 'allowed_company_ids': allowed_company_ids, 'company_id': current_company_id}"/>
            </list>`,
    });

    await contains(".o_data_cell").click();
    await contains(".o_field_many2many_selection input").edit("indianapolis", { confirm: false });
    await runAllTimers();
    await contains(".o_m2o_dropdown_option_create_edit").click();
    expect(".modal .o_field_many2one").toHaveCount(1);
    expect(".modal .o_field_many2one input").toHaveValue("default partner");
});

test("many2many basic keys in field evalcontext -- in form", async () => {
    expect.assertions(5);
    PartnerType._fields.partner_id = fields.Many2one({
        string: "Partners",
        relation: "partner",
    });
    Partner._records.push({ id: 7, name: "default partner" });
    PartnerType._views = {
        form: `<form><field name="partner_id" /></form>`,
    };
    cookie.set("cids", "3");
    serverState.companies = [
        { id: 3, name: "Hermit", sequence: 1 },
        { id: 2, name: "Herman's", sequence: 2 },
        { id: 1, name: "Heroes TM", sequence: 3 },
    ];

    onRpc("onchange", (args) => {
        expect(args.kwargs.context.default_partner_id).toBe(7);
        expect(args.kwargs.context.allowed_company_ids).toEqual([3]);
        expect(args.kwargs.context.company_id).toBe(3);
    });

    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="timmy" widget="many2many_tags" context="{ 'default_partner_id': uid, 'allowed_company_ids': allowed_company_ids, 'company_id': current_company_id}"/>
            </form>`,
    });

    await contains(".o_field_many2many_selection input").edit("indianapolis", { confirm: false });
    await runAllTimers();
    await contains(".o_m2o_dropdown_option_create_edit").click();
    expect(".modal .o_field_many2one").toHaveCount(1);
    expect(".modal .o_field_many2one input").toHaveValue("default partner");
});

test("many2many basic keys in field evalcontext -- in a x2many in form", async () => {
    expect.assertions(5);
    PartnerType._fields.partner_id = fields.Many2one({
        string: "Partners",
        relation: "partner",
    });
    Partner._records.push({ id: 7, name: "default partner" });
    PartnerType._views = {
        form: `<form><field name="partner_id" /></form>`,
    };

    const rec = Partner._records.find(({ id }) => id === 2);
    rec.p = [1];
    cookie.set("cids", "3");
    serverState.companies = [
        { id: 3, name: "Hermit", sequence: 1 },
        { id: 2, name: "Herman's", sequence: 2 },
        { id: 1, name: "Heroes TM", sequence: 3 },
    ];
    onRpc("onchange", (args) => {
        expect(args.kwargs.context.default_partner_id).toBe(7);
        expect(args.kwargs.context.allowed_company_ids).toEqual([3]);
        expect(args.kwargs.context.company_id).toBe(3);
    });

    await mountView({
        type: "form",
        resId: 2,
        resModel: "partner",
        arch: `
                <form>
                <field name="p">
                    <list editable="top">
                        <field name="timmy" widget="many2many_tags" context="{ 'default_partner_id': uid, 'allowed_company_ids': allowed_company_ids, 'company_id': current_company_id}"/>
                    </list>
                </field>
                </form>`,
    });

    await contains(".o_data_cell").click();
    await contains(".o_field_many2many_selection input").edit("indianapolis", { confirm: false });
    await runAllTimers();
    await contains(".o_m2o_dropdown_option_create_edit").click();
    expect(".modal .o_field_many2one").toHaveCount(1);
    expect(".modal .o_field_many2one input").toHaveValue("default partner");
});

test("`this` inside rendererProps should reference the component", async () => {
    class CustomX2manyField extends X2ManyField {
        setup() {
            super.setup();
            this.selectCreate = (params) => {
                expect.step("selectCreate");
                expect(this.num).toBe(2);
            };
            this.num = 1;
        }

        async onAdd({ context, editable } = {}) {
            this.num = 2;
            expect.step("onAdd");
            super.onAdd(...arguments);
        }
    }

    const customX2ManyField = {
        ...x2ManyField,
        component: CustomX2manyField,
    };
    registry.category("fields").add("custom", customX2ManyField);

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
                <form>
                    <field name="timmy" widget="custom">
                        <list editable="top">
                            <field name="display_name"/>
                        </list>
                        <form>
                            <field name="display_name" />
                        </form>
                    </field>
                </form>`,
        resId: 1,
    });
    await contains(".o_field_x2many_list_row_add button").click();
    expect.verifySteps(["onAdd", "selectCreate"]);
});

test("empty many2many tags field with no result", async () => {
    patchWithCleanup(Many2XAutocomplete.prototype, {
        getCreationContext(value) {
            expect(value).toBe("");
            const context = super.getCreationContext(value);
            expect(context[`default_${this.props.nameCreateField}`]).toBe(undefined);
            return context;
        },
    });
    class M2M extends models.Model {
        m2m = fields.Many2many({ relation: "m2m" });
    }
    defineModels([M2M]);
    await mountView({
        type: "form",
        resModel: "m2m",
        arch: `
            <form>
                <sheet>
                    <group>
                        <field name="m2m" widget="many2many_tags"/>
                    </group>
                </sheet>
            </form>`,
    });

    await contains(".o_field_many2many_selection input").click();
    expect(".dropdown-menu li.o_m2o_dropdown_option").toHaveCount(1);
    expect(".dropdown-menu li.o_m2o_dropdown_option").toHaveText("Create...");
    expect(".dropdown-menu li.o_m2o_start_typing").toHaveCount(0);

    await contains(".dropdown-menu li.o_m2o_dropdown_option").click();
    expect(".o_dialog").toHaveCount(1);
    expect(".o_dialog .o_field_many2many_selection input").toHaveValue("");
    press("Esc");
    await animationFrame();
    expect(".o_dialog").toHaveCount(0);

    await contains(".o_field_many2many_selection input").edit("abc", { confirm: false });
    await runAllTimers();

    expect(".dropdown-menu li.o_m2o_dropdown_option").toHaveCount(2);
    expect(".dropdown-menu li.o_m2o_start_typing").toHaveCount(0);
    expect(".dropdown-menu li.o_m2o_no_result").toHaveCount(0);
});

test("highlight search in many2many", async () => {
    await mountView({
        type: "form",
        resModel: "partner",
        arch: `<form><field name="p" widget="many2many_tags"/></form>`,
    });
    await contains(".o_field_widget[name=p] input").edit("rec", { confirm: false });
    await runAllTimers();
    expect(`.o-autocomplete--dropdown-menu li a > span`).toHaveCount(2);
    expect(`.o-autocomplete--dropdown-menu li:eq(0) a > span`).toHaveInnerHTML(`
    <span>
        first
        <span class="text-primary fw-bold">
            rec
        </span>
        ord
    </span>`);
    expect(`.o-autocomplete--dropdown-menu li:eq(1) a > span`).toHaveInnerHTML(`
    <span>
        second
        <span class="text-primary fw-bold">
            rec
        </span>
        ord
    </span>
    `);
});

test("test view button warning on opening unsaved record", async () => {
    // Making the field required so that we get a sticky notification
    Turtle._fields.name.required = true;

    mockService("notification", {
        add(message, options) {
            expect.step("notification");
            expect(message).toBe("Please save your changes first");
            expect(options).toEqual({ type: "danger" });
        },
    });

    await mountView({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="turtles" context="{'default_turtle_trululu': id}" >
                    <list editable="bottom" open_form_view="True">
                        <field name="name"/>
                        <field name="turtle_foo"/>
                    </list>
                </field>
            </form>
        `,
    });

    await contains(".o_field_x2many_list_row_add button").click();
    await contains(".o_list_record_open_form_view button").click();

    expect.verifySteps(["notification"]);
});

test("add a record with a context depending on a pending onchange of the parent", async () => {
    PartnerType._views = {
        list: '<list><field name="name"/></list>',
        search: '<search><field name="name"/></search>',
    };
    Partner._onChanges = {
        foo(record) {
            record.int_field = 14;
        },
    };
    const def = Promise.withResolvers();
    onRpc("partner", "onchange", async ({ args }) => {
        if (args[2].includes("foo")) {
            await def.promise;
        }
    });
    onRpc("partner.type", "web_search_read", ({ kwargs }) => {
        expect.step(`web_search_read (abc: ${kwargs.context.abc})`);
    });
    await mountView({
        type: "form",
        resModel: "partner",
        resId: 1,
        arch: `
            <form>
                <field name="foo"/>
                <field name="int_field"/>
                <field name="timmy" context="{'abc': int_field}">
                    <list><field name="name"/></list>
                </field>
            </form>`,
    });
    await contains("[name=foo] input").edit("trigger onchange");
    await contains(".o_field_x2many_list_row_add button").click();
    expect(".o_dialog").toHaveCount(0);

    def.resolve();
    await animationFrame();
    expect(".o_dialog").toHaveCount(1);
    expect.verifySteps(["web_search_read (abc: 14)"]);
});
