import { expect, test } from "@odoo/hoot";
import { runAllTimers } from "@odoo/hoot-mock";
import {
    clickFieldDropdown,
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
    MockServer,
} from "@web/../tests/web_test_helpers";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";

import "@hr_work_entry/components/work_entry_type_field/work_entry_type_field";

class HrWorkEntryType extends models.Model {
    _name = "hr.work.entry.type";
    name = fields.Char();
    display_code = fields.Char();
    code = fields.Char();
    color = fields.Integer();
    _records = [
        { id: 10, name: "Attendance", display_code: "A", code: "002.00", color: 2 },
        { id: 20, name: "Time Off", display_code: "T", code: "LEAVE", color: 5 },
        { id: 30, name: "Other Attendance", display_code: "OA", code: "002.00", color: 3 },
    ];
}

class HrWorkEntry extends models.Model {
    _name = "hr.work.entry";
    name = fields.Char();
    work_entry_type_id = fields.Many2one({ relation: "hr.work.entry.type" });
    display_code = fields.Char();
    color = fields.Integer();
    _records = [
        { id: 1, name: "Entry 1", work_entry_type_id: 10, display_code: "A", color: 2 },
        { id: 2, name: "Entry 2", work_entry_type_id: false },
        { id: 3, name: "Entry 3", work_entry_type_id: false },
    ];

    _onChanges = {
        work_entry_type_id(record) {
            const id = Array.isArray(record.work_entry_type_id)
                ? record.work_entry_type_id[0]
                : record.work_entry_type_id;
            const type = MockServer.env["hr.work.entry.type"].find((r) => r.id === id);
            record.display_code = type ? type.display_code : false;
            record.color = type ? type.color : false;
        },
    };
}

defineMailModels();
defineModels([HrWorkEntryType, HrWorkEntry]);

const FORM_ARCH = `
    <form>
        <field name="work_entry_type_id" widget="many2one_work_entry_type"/>
    </form>`;

const AVATAR = ".o_field_widget[name=work_entry_type_id] .o_work_entry_type_badge";

test.tags("desktop");
test("dropdown selection shows display_code and color", async () => {
    await mountView({
        type: "form",
        resModel: "hr.work.entry",
        resId: 1,
        arch: FORM_ARCH,
    });

    expect(AVATAR).toHaveText("A");
    expect(AVATAR).toHaveStyle({ "--o-calendar-color": "var(--o-colors-2)" }, { inline: true });

    await clickFieldDropdown("work_entry_type_id");
    await contains(
        ".o_field_widget[name=work_entry_type_id] .dropdown-menu li:contains('Time Off')"
    ).click();

    expect(AVATAR).toHaveText("T");
    expect(AVATAR).toHaveStyle({ "--o-calendar-color": "var(--o-colors-5)" }, { inline: true });
});

test.tags("desktop");
test("search more selection refetches display_code and color", async () => {
    for (let i = 0; i < 10; i++) {
        HrWorkEntryType._records.push({
            id: 100 + i,
            name: `Type ${i}`,
            display_code: `X${i}`,
            color: 1,
        });
    }
    HrWorkEntryType._records.push({ id: 200, name: "Special", display_code: "S", color: 7 });
    HrWorkEntryType._views = {
        list: `<list><field name="name"/></list>`,
        search: `<search/>`,
    };

    onRpc("hr.work.entry.type", "web_read", ({ args }) => {
        expect.step(`web_read:${args[0].join(",")}`);
    });

    await mountView({
        type: "form",
        resModel: "hr.work.entry",
        resId: 1,
        arch: FORM_ARCH,
    });

    await contains(`.o_field_widget[name=work_entry_type_id] input`).click();
    await runAllTimers();
    await contains(
        `.o_field_widget[name=work_entry_type_id] .o_m2o_dropdown_option_search_more`
    ).click();
    await contains(".modal .o_data_row .o_data_cell:contains('Special')").click();

    expect.verifySteps(["web_read:200"]);
    expect(AVATAR).toHaveText("S");
    expect(AVATAR).toHaveStyle({ "--o-calendar-color": "var(--o-colors-7)" }, { inline: true });
});

test.tags("desktop");
test("search more 'Create New' refetches display_code and color of the new record", async () => {
    HrWorkEntryType._views = {
        list: `<list><field name="name"/></list>`,
        search: `<search/>`,
        form: `<form>
            <field name="name"/>
            <field name="display_code"/>
            <field name="color"/>
        </form>`,
    };

    onRpc("hr.work.entry.type", "web_save", () => {
        expect.step("web_save");
    });
    onRpc("hr.work.entry.type", "web_read", () => {
        expect.step("web_read");
    });

    await mountView({
        type: "form",
        resModel: "hr.work.entry",
        resId: 1,
        arch: FORM_ARCH,
    });

    await contains(`.o_field_widget[name=work_entry_type_id] input`).click();
    await runAllTimers();
    await contains(
        `.o_field_widget[name=work_entry_type_id] .o_m2o_dropdown_option_search_more`
    ).click();

    await contains(".modal .o_create_button").click();

    await contains(".modal .o_field_widget[name=name] input").edit("New Type");
    await contains(".modal .o_field_widget[name=display_code] input").edit("N");
    await contains(".modal .o_field_widget[name=color] input").edit("3");
    await contains(".modal .o_form_button_save").click();

    expect.verifySteps(["web_save", "web_read"]);
    expect(AVATAR).toHaveText("N");
    expect(AVATAR).toHaveStyle({ "--o-calendar-color": "var(--o-colors-3)" }, { inline: true });
});

test.tags("desktop");
test("empty field shows the name of the time type of the default_domain option", async () => {
    await mountView({
        type: "form",
        resModel: "hr.work.entry",
        resId: 2,
        arch: `
            <form>
                <field name="work_entry_type_id" widget="many2one_work_entry_type"
                       options="{'default_domain': [('code', '=', '002.00')]}"/>
            </form>`,
    });

    expect(AVATAR).toHaveCount(0);
    expect(".o_field_widget[name=work_entry_type_id] input").toHaveAttribute(
        "placeholder",
        "Attendance"
    );

    await clickFieldDropdown("work_entry_type_id");
    await contains(
        ".o_field_widget[name=work_entry_type_id] .dropdown-menu li:contains('Time Off')"
    ).click();

    expect(AVATAR).toHaveText("T");
});

test.tags("desktop");
test("default_domain is combined with the domain of the field", async () => {
    await mountView({
        type: "form",
        resModel: "hr.work.entry",
        resId: 2,
        arch: `
            <form>
                <field name="work_entry_type_id" widget="many2one_work_entry_type"
                       domain="[('id', 'in', [20, 30])]"
                       options="{'default_domain': [('code', '=', '002.00')]}"/>
            </form>`,
    });

    expect(".o_field_widget[name=work_entry_type_id] input").toHaveAttribute(
        "placeholder",
        "Other Attendance"
    );
});

test.tags("desktop");
test("readonly empty lines show the name of the default time type, with a single request", async () => {
    onRpc("hr.work.entry.type", "search_read", () => {
        expect.step("search_read");
    });

    await mountView({
        type: "list",
        resModel: "hr.work.entry",
        domain: [["id", "in", [2, 3]]],
        arch: `
            <list>
                <field name="name"/>
                <field name="work_entry_type_id" widget="many2one_work_entry_type"
                       options="{'default_domain': [('code', '=', '002.00')]}"/>
            </list>`,
    });

    expect(".o_field_widget[name=work_entry_type_id] .text-muted").toHaveCount(2);
    expect(".o_field_widget[name=work_entry_type_id] .text-muted:first").toHaveText("Attendance");
    expect.verifySteps(["search_read"]);
});
