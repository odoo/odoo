import { expect, queryAll, test } from "@odoo/hoot";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import {
    contains,
    defineModels,
    fields,
    getFacetTexts,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";

class HrAttendance extends models.Model {
    _name = "hr.attendance";

    name = fields.Char();
    employee = fields.Char();
    state = fields.Selection({
        selection: [
            ["draft", "To Review"],
            ["validated", "Reviewed"],
        ],
    });

    _records = [
        { id: 1, name: "Monday", employee: "Marc", state: "draft" },
        { id: 2, name: "Tuesday", employee: "Marc", state: "draft" },
        { id: 3, name: "Monday", employee: "Anita", state: "draft" },
    ];

    _views = {
        search: `
            <search>
                <filter name="state_draft" string="To Review" domain="[('state', '=', 'draft')]"/>
                <filter name="state_validated" string="Reviewed" domain="[('state', '=', 'validated')]"/>
                <filter name="nocheckout" string="At Work" domain="[]"/>
                <filter name="late_check_in" string="Late Clock In" domain="[]"/>
                <filter name="early_check_out" string="Early Clock Out" domain="[]"/>
                <filter name="auto_check" string="No Check-Out" domain="[]"/>
                <filter name="overtime" string="Overtime" domain="[]"/>
                <filter name="undertime" string="Undertime" domain="[]"/>
            </search>`,
        list: `
            <list js_class="attendance_list_view">
                <field name="name"/>
                <field name="state"/>
                <button name="action_validate" type="object" string="Approve"/>
            </list>`,
    };
}

defineModels([HrAttendance]);
defineMailModels();

onRpc("hr.attendance", "get_attendance_dashboard_data", function ({ args }) {
    expect.step(`counters of ${JSON.stringify(args[0])}`);
    const domain = [...args[0], ["state", "=", "draft"]];
    return { to_review: this.env["hr.attendance"].search_count(domain) };
});
onRpc("hr.attendance", "action_validate", function ({ args }) {
    this.env["hr.attendance"].write(args[0], { state: "validated" });
    return true;
});

test.tags("desktop");
test("each counter toggles its filter of the attendance search view", async () => {
    // the filter names of hr_attendance_view_filter, see test_hr_attendance_review.py
    await mountView({ type: "list", resModel: "hr.attendance" });
    const filterOfCounter = {
        to_review: "To Review",
        at_work: "At Work",
        late_check_in: "Late Clock In",
        early_check_out: "Early Clock Out",
        no_check_out: "No Check-Out",
        overtime: "Overtime",
        undertime: "Undertime",
    };
    expect(queryAll(".o_attendance_kpi").map((card) => card.getAttribute("name"))).toEqual(
        Object.keys(filterOfCounter)
    );
    expect.verifySteps(["counters of []"]);
    for (const [counter, filter] of Object.entries(filterOfCounter)) {
        await contains(`.o_attendance_kpi[name='${counter}']`).click();
        expect(getFacetTexts()).toEqual([filter]);
        expect.verifySteps(["counters of []"]);
    }
});

test("the counters are those of the action's records, whatever the search", async () => {
    await mountView({
        type: "list",
        resModel: "hr.attendance",
        domain: [["employee", "=", "Marc"]],
    });
    expect(".o_attendance_kpi[name='to_review'] .o_attendance_kpi_value").toHaveText("2");
    expect.verifySteps([`counters of [["employee","=","Marc"]]`]);

    await contains(".o_attendance_kpi[name='to_review']").click();
    expect(".o_attendance_kpi[name='to_review']").toHaveAttribute("aria-pressed", "true");
    expect(".o_data_row").toHaveCount(2);
    expect(".o_attendance_kpi[name='to_review'] .o_attendance_kpi_value").toHaveText("2");
    // reloaded with the list, without the search
    expect.verifySteps([`counters of [["employee","=","Marc"]]`]);
});

test("the counters follow the reviews made from the list", async () => {
    await mountView({
        type: "list",
        resModel: "hr.attendance",
        domain: [["employee", "=", "Marc"]],
    });
    expect(".o_attendance_kpi[name='to_review'] .o_attendance_kpi_value").toHaveText("2");
    expect.verifySteps([`counters of [["employee","=","Marc"]]`]);

    await contains(".o_data_row:first-child button[name='action_validate']").click();
    expect(".o_data_row:first-child .o_data_cell[name='state']").toHaveText("Reviewed");
    expect(".o_attendance_kpi[name='to_review'] .o_attendance_kpi_value").toHaveText("1");
    expect.verifySteps([`counters of [["employee","=","Marc"]]`]);
});

test("the counters are not shown on My Attendances", async () => {
    await mountView({
        type: "list",
        resModel: "hr.attendance",
        context: { my_attendances: true },
    });
    expect(".o_attendance_kpi").toHaveCount(0);
    expect.verifySteps([]);
});
