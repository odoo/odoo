import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import {
    contains,
    defineModels,
    fields,
    mockService,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";

class Employee extends models.Model {
    _name = "hr.employee";

    child_ids = fields.One2many({
        string: "Subordinates",
        relation: "hr.employee",
        relation_field: "parent_id",
    });

    _records = [
        {
            id: 1,
            child_ids: [],
        },
    ];
}

defineModels([Employee]);
defineMailModels();

test("hr org chart: empty render", async () => {
    expect.assertions(3);

    onRpc("/hr/get_org_chart", async (request) => {
        const { params: args } = await request.json();
        expect(args).toInclude("employee_id", {
            message: "it should have 'employee_id' as argument",
        });
        expect("new_parent_id" in args).toBe(true, {
            message: "it should have 'new_parent_id' as argument",
        });
        return {
            children: [],
            managers: [],
            managers_more: false,
        };
    });
    onRpc("/hr/get_redirect_model", () => "hr.employee");
    await mountView({
        type: "form",
        resModel: "hr.employee",
        arch: `
            <form>
                <field name="child_ids" widget="hr_org_chart"/>
                <field name="id" invisible="1"/>
            </form>`,
        resId: 1,
    });
    expect(queryOne('[name="child_ids"]').children).toHaveLength(3, {
        message: "the chart should have 3 child",
    });
});
test("hr org chart: render without data", async () => {
    expect.assertions(3);

    onRpc("/hr/get_org_chart", async (request) => {
        const { params: args } = await request.json();
        expect(args).toInclude("employee_id", {
            message: "it should have 'employee_id' as argument",
        });
        expect("new_parent_id" in args).toBe(true, {
            message: "it should have 'new_parent_id' as argument",
        });
        return {}; // return no data
    });
    await mountView({
        type: "form",
        resModel: "hr.employee",
        arch: `
            <form>
                <field name="child_ids" widget="hr_org_chart"/>
                <field name="id" invisible="1"/>
            </form>`,
        resId: 1,
    });
    expect(queryOne('[name="child_ids"]').children).toHaveLength(3, {
        message: "the chart should have 3 child",
    });
});
test("hr org chart: basic render", async () => {
    expect.assertions(4);

    onRpc("/hr/get_org_chart", async (request) => {
        const { params: args } = await request.json();
        expect(args).toInclude("employee_id", {
            message: "it should have 'employee_id' as argument",
        });
        expect("new_parent_id" in args).toBe(true, {
            message: "it should have 'new_parent_id' as argument",
        });
        return {
            children: [
                {
                    direct_sub_count: 0,
                    indirect_sub_count: 0,
                    job_id: 2,
                    job_name: "Sub-Gooroo",
                    link: "fake_link",
                    name: "Michael Hawkins",
                    id: 2,
                },
            ],
            managers: [],
            managers_more: false,
            self: {
                direct_sub_count: 1,
                id: 1,
                indirect_sub_count: 1,
                job_id: 1,
                job_name: "Gooroo",
                link: "fake_link",
                name: "Antoine Langlais",
            },
        };
    });
    onRpc("/hr/get_redirect_model", () => "hr.employee");
    await mountView({
        type: "form",
        resModel: "hr.employee",
        arch: `<form>
                <sheet>
                    <div id="o_employee_container">
                        <div id="o_employee_main">
                            <div id="o_employee_org_chart">
                                <field name="child_ids" widget="hr_org_chart"/>
                                <field name="id" invisible="1"/>
                            </div>
                        </div>
                    </div>
                </sheet>
            </form>`,
        resId: 1,
    });
    expect(".o_org_chart_entry_sub").toHaveCount(1, {
        message: "the chart should have 1 subordinate",
    });
    expect(".o_org_chart_entry_self").toHaveCount(1, {
        message: "the current employee should only be displayed once in the chart",
    });
});
test("hr org chart: basic manager render", async () => {
    expect.assertions(5);

    onRpc("/hr/get_org_chart", async (request) => {
        const { params: args } = await request.json();
        expect(args).toInclude("employee_id", {
            message: "it should have 'employee_id' as argument",
        });
        expect("new_parent_id" in args).toBe(true, {
            message: "it should have 'new_parent_id' as argument",
        });
        return {
            children: [
                {
                    direct_sub_count: 0,
                    indirect_sub_count: 0,
                    job_id: 2,
                    job_name: "Sub-Gooroo",
                    link: "fake_link",
                    name: "Michael Hawkins",
                    id: 2,
                },
            ],
            managers: [
                {
                    direct_sub_count: 1,
                    id: 1,
                    indirect_sub_count: 2,
                    job_id: 1,
                    job_name: "Chief Gooroo",
                    link: "fake_link",
                    name: "Antoine Langlais",
                },
            ],
            managers_more: false,
            self: {
                direct_sub_count: 1,
                id: 1,
                indirect_sub_count: 1,
                job_id: 3,
                job_name: "Gooroo",
                link: "fake_link",
                name: "John Smith",
            },
        };
    });
    onRpc("/hr/get_redirect_model", () => "hr.employee");
    await mountView({
        type: "form",
        resModel: "hr.employee",
        arch: `<form>
                <sheet>
                    <div id="o_employee_container">
                        <div id="o_employee_main">
                            <div id="o_employee_org_chart">
                                <field name="child_ids" widget="hr_org_chart"/>
                                <field name="id" invisible="1"/>
                            </div>
                        </div>
                    </div>
                </sheet>
            </form>`,
        resId: 1,
    });
    expect(".o_org_chart_group_up .o_org_chart_entry_manager").toHaveCount(1, {
        message: "the chart should have 1 manager",
    });
    expect(".o_org_chart_group_down .o_org_chart_entry_sub").toHaveCount(1, {
        message: "the chart should have 1 subordinate",
    });
    expect(".o_org_chart_entry_self").toHaveCount(1, {
        message: "the chart should have only once the current employee",
    });
});
test("hr org chart: click on more managers button", async () => {
    const makeManager = (id) => ({
        direct_sub_count: 1,
        id,
        indirect_sub_count: 1,
        job_id: id,
        job_name: `Job ${id}`,
        link: "fake_link",
        name: `Manager ${id}`,
    });

    onRpc("/hr/get_org_chart", async (request) => {
        const { params } = await request.json();
        const maxLevel = params.context.max_level;
        expect.step(`get_org_chart (max_level: ${maxLevel})`);
        return {
            children: [],
            managers: Array.from({ length: maxLevel ? 3 : 2 }, (_, i) => makeManager(i + 1)),
            managers_more: !maxLevel,
            self: {
                direct_sub_count: 0,
                id: 1,
                indirect_sub_count: 0,
                job_id: 1,
                job_name: "Gooroo",
                link: "fake_link",
                name: "Jethalal",
            },
        };
    });
    onRpc("/hr/get_redirect_model", () => "hr.employee");
    await mountView({
        type: "form",
        resModel: "hr.employee",
        arch: `
            <form>
                <field name="child_ids" widget="hr_org_chart"/>
                <field name="id" invisible="1"/>
            </form>`,
        resId: 1,
    });
    expect.verifySteps(["get_org_chart (max_level: null)"]);
    expect(".o_org_chart_group_up .o_org_chart_entry_manager").toHaveCount(2, {
        message: "the chart should initially display 2 managers",
    });
    expect(".o_employee_more_managers").toHaveCount(1);
    await contains(".o_employee_more_managers").click();
    expect.verifySteps(["get_org_chart (max_level: 100)"]);
    expect(".o_org_chart_group_up .o_org_chart_entry_manager").toHaveCount(3, {
        message: "the chart should display the full manager hierarchy after clicking 'More'",
    });
});
test("hr org chart: indirect subordinates popover redirect", async () => {
    onRpc("/hr/get_org_chart", () => ({
        children: [
            {
                direct_sub_count: 1,
                indirect_sub_count: 1,
                job_id: 2,
                job_title: "Manager",
                link: "/mail/view?model=hr.employee.public&res_id=2",
                name: "Paul",
                id: 2,
                write_date: 0,
            },
        ],
        managers: [],
        managers_more: false,
        self: {
            direct_sub_count: 1,
            indirect_sub_count: 2,
            job_id: 1,
            job_title: "Director",
            link: "/mail/view?model=hr.employee.public&res_id=1",
            name: "Georges",
            id: 1,
            write_date: 0,
        },
    }));
    onRpc("/hr/get_redirect_model", () => "hr.employee");
    onRpc("/hr/get_subordinates", async (request) => {
        const { params } = await request.json();
        expect.step(`get_subordinates:${params.employee_id}:${params.subordinates_type}`);
        return [3];
    });
    onRpc("hr.employee", "get_record_default_action", ({ args }) => {
        expect.step(`default_action:${args[0]}`);
        return {
            type: "ir.actions.act_window",
            res_model: "hr.employee",
            res_id: args[0],
        };
    });
    mockService("action", {
        doAction(action) {
            expect.step(`doAction:${action.name}:${JSON.stringify(action.domain)}`);
            expect(action.res_id).toBe(false);
            expect(action.context).toEqual({ default_parent_id: 1 });
        },
    });

    await mountView({
        type: "form",
        resModel: "hr.employee",
        arch: `
            <form>
                <field name="child_ids" widget="hr_org_chart"/>
                <field name="id" invisible="1"/>
            </form>`,
        resId: 1,
    });

    expect("div[name='child_ids'] .o_org_chart_entry_self button > .badge").toHaveText("2");
    await contains("div[name='child_ids'] .o_org_chart_entry_self button > .badge").click();
    expect(".o_org_chart_popup a.o_employee_sub_redirect[data-type='indirect']").toHaveCount(1);
    await contains(".o_org_chart_popup a.o_employee_sub_redirect[data-type='indirect']").click();
    expect.verifySteps([
        "get_subordinates:1:indirect",
        "default_action:1",
        'doAction:Team:[["id","in",[3]]]',
    ]);
});
