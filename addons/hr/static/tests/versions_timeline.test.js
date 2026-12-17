import { expect, test } from "@odoo/hoot";
import { queryAllTexts, waitFor, waitForNone } from "@odoo/hoot-dom";
import {
    contains,
    defineActions,
    fields,
    getService,
    makeMockServer,
    mountView,
    mountWithCleanup,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { defineHrModels } from "@hr/../tests/hr_test_helpers";
import { HrEmployee } from "@hr/../tests/mock_server/mock_models/hr_employee";
import { WebClient } from "@web/webclient/webclient";
import { patch } from "@web/core/utils/patch";
import { registry } from "@web/core/registry";

defineHrModels();

async function assertVersionOrderOnCreate(initialDates, newDate, expectedOrder, message) {
    const { env } = await makeMockServer();
    const employeeId = env["hr.employee"].create({ name: "Employee" });

    const versionIds = initialDates.map((date) =>
        env["hr.version"].create({
            date_version: date,
            display_name: luxon.DateTime.fromISO(date).toFormat("MMM dd, yyyy"),
            employee_id: employeeId,
        })
    );
    env["hr.employee"].write([employeeId], { version_id: versionIds[1] });

    const VersionsTimeline = registry.category("fields").get("versions_timeline").component;

    // Capture the record object for triggering the load method
    let testRecord = null;
    patch(VersionsTimeline.prototype, {
        setup() {
            super.setup(...arguments);
            testRecord = this.props.record;
        }
    });

    await mountView({
        type: "form",
        resModel: "hr.employee",
        resId: employeeId,
        arch: `
            <form>
                <header>
                    <field name="version_id" widget="versions_timeline" />
                </header>
            </form>`,
    });

    // Assert the initial order of versions is as expected
    expect(queryAllTexts(".o_arrow_button_wrap .o_arrow_button")).toEqual(
        ["May 01, 2024", "Mar 01, 2024", "Jan 01, 2024"],
        { message }
    );

    const newVersionId = env["hr.version"].create({
        date_version: newDate,
        display_name: luxon.DateTime.fromISO(newDate).toFormat("MMM dd, yyyy"),
        employee_id: employeeId,
    });

    // Load the new version into the record's model context and wait for re-render
    await testRecord.model.load({
        context: {
            ...testRecord.model.env.searchModel.context,
            version_id: newVersionId,
        },
    });
    const expectedLabel = luxon.DateTime.fromISO(newDate).toFormat("MMM dd, yyyy");
    await waitFor(`.o_arrow_button_wrap .o_arrow_button:contains('${expectedLabel}')`);

    // Assert the DOM is in the correct order after the new version is added
    expect(queryAllTexts(".o_arrow_button_wrap .o_arrow_button")).toEqual(expectedOrder, { message });
}

// Note: The DOM elements are ordered descendingly (newest first).
// The UI only looks ascending because CSS row-reverse flips them in StatusBarField widget.

test("Loading a new future version sorts it correctly", async () => {
    await assertVersionOrderOnCreate(
        ["2024-01-01", "2024-03-01", "2024-05-01"],
        "2024-06-01",
        ["Jun 01, 2024", "May 01, 2024", "Mar 01, 2024", "Jan 01, 2024"],
        "new future version should appear first in the descending DOM order"
    );
});

test("Loading a new middle version sorts it correctly", async () => {
    await assertVersionOrderOnCreate(
        ["2024-01-01", "2024-03-01", "2024-05-01"],
        "2024-04-01",
        ["May 01, 2024", "Apr 01, 2024", "Mar 01, 2024", "Jan 01, 2024"],
        "new middle version should be inserted chronologically between the nearest versions"
    );
});

test("Loading a new older version sorts it correctly", async () => {
    await assertVersionOrderOnCreate(
        ["2024-01-01", "2024-03-01", "2024-05-01"],
        "2023-12-01",
        ["May 01, 2024", "Mar 01, 2024", "Jan 01, 2024", "Dec 01, 2023"],
        "new older version should appear last in the descending DOM order"
    );
});

async function openEmployeeFormAction(action) {
    const { env } = await makeMockServer();
    const employeeId = env["hr.employee"].create({ name: "Employee" });
    const versionIds = ["Jan 01, 2024", "Jan 01, 2025"].map((display_name) =>
        env["hr.version"].create({ display_name, employee_id: employeeId })
    );
    env["hr.employee"].write([employeeId], { version_id: versionIds[1] });

    HrEmployee._views.form = /* xml */ `
        <form>
            <header>
                <field name="version_id" widget="versions_timeline"/>
            </header>
        </form>
    `;
    onRpc("hr.version", "search_read", ({ kwargs }) => expect.step(kwargs.fields.toString()));
    defineActions([
        {
            id: 1,
            name: "Employee",
            res_model: "hr.employee",
            res_id: employeeId,
            views: [[false, "form"]],
            ...action,
        },
    ]);

    await mountWithCleanup(WebClient);
    await getService("action").doAction(1);
}

test("versions_timeline widget fetches display_name on a full-page form", async () => {
    await openEmployeeFormAction({});

    expect.verifySteps(["display_name"]);
    expect(".o_arrow_button_current").toHaveText("Jan 01, 2025");
});

test("versions_timeline widget still fetches display_name when the form is opened in a dialog", async () => {
    await openEmployeeFormAction({ target: "new" });

    expect(".o_dialog .o_form_view .o_control_panel").toHaveCount(0);
    expect.verifySteps(["display_name"]);
    expect(".o_dialog .o_arrow_button_current").toHaveText("Jan 01, 2025");
});

test("end of collaboration from a future version forwards version_id in context", async () => {
    const { env } = await makeMockServer();
    const employeeId = env["hr.employee"].create({ name: "Employee" });
    const [, futureVersionId] = ["2026-01-01", "2027-01-01"].map((date_version) =>
        env["hr.version"].create({
            date_version,
            display_name: luxon.DateTime.fromISO(date_version).toFormat("MMM dd, yyyy"),
            employee_id: employeeId,
        })
    );

    onRpc("hr.employee", "action_new_departure", ({ kwargs }) => {
        expect.step(`action_new_departure:${kwargs.context.version_id}`);
        return { type: "ir.actions.act_window_close" };
    });

    await mountView({
        type: "form",
        resModel: "hr.employee",
        resId: employeeId,
        context: { version_id: futureVersionId },
        arch: `
            <form js_class="hr_employee_form">
                <header>
                    <field name="version_id" widget="versions_timeline"/>
                </header>
                <sheet>
                    <field name="contract_date_end"/>
                </sheet>
            </form>`,
    });

    await contains(".o_field_widget[name='contract_date_end'] input").edit("01/31/2027");
    await waitFor(".modal #reason_end_collab");
    await contains(".modal #reason_end_collab").click();
    await contains(".modal .modal-footer .btn-primary").click();

    expect.verifySteps([`action_new_departure:${futureVersionId}`]);
});

test("end of collaboration with the user deactivation from a future version forwards version_id in context", async () => {
    HrEmployee._fields.user_state = fields.Selection({
        selection: [["active", "Confirmed"]],
    });
    const { env } = await makeMockServer();
    const employeeId = env["hr.employee"].create({ name: "Employee", user_state: "active" });
    const [, futureVersionId] = ["2026-01-01", "2027-01-01"].map((date_version) =>
        env["hr.version"].create({
            date_version,
            display_name: luxon.DateTime.fromISO(date_version).toFormat("MMM dd, yyyy"),
            employee_id: employeeId,
        })
    );

    onRpc("hr.employee", "read", () => [{ id: employeeId, is_in_contract: true }]);
    onRpc("hr.employee", "action_deactivate_user_and_depart", ({ kwargs }) => {
        expect.step(`action_deactivate_user_and_depart:${kwargs.context.version_id}`);
        return { type: "ir.actions.act_window_close" };
    });

    await mountView({
        type: "form",
        resModel: "hr.employee",
        resId: employeeId,
        context: { version_id: futureVersionId },
        arch: `
            <form js_class="hr_employee_form">
                <header>
                    <field name="user_state" widget="employee_user_status"/>
                    <field name="version_id" widget="versions_timeline"/>
                </header>
                <sheet>
                    <field name="name"/>
                </sheet>
            </form>`,
    });

    await contains(".o_field_employee_user_status button").click();
    await contains(".o-dropdown-item:contains(Deactivate)").click();
    await contains(".modal .btn-primary:contains(End Collaboration)").click();

    expect.verifySteps([`action_deactivate_user_and_depart:${futureVersionId}`]);
});

test("creating a version first saves the pending changes", async () => {
    const { env } = await makeMockServer();
    const employeeId = env["hr.employee"].create({ name: "Employee" });
    const versionId = env["hr.version"].create({
        display_name: "Jan 01, 2024",
        employee_id: employeeId,
    });
    env["hr.employee"].write([employeeId], { version_id: versionId });
    onRpc("hr.employee", "web_save", ({ args }) => expect.step(["web_save", args[1]]));
    onRpc("hr.employee", "create_version", ({ args }) => {
        expect.step(["create_version", args[0]]);
        return versionId;
    });
    await mountView({
        type: "form",
        resModel: "hr.employee",
        resId: employeeId,
        arch: `
            <form>
                <header>
                    <field name="version_id" widget="versions_timeline"/>
                </header>
                <field name="name"/>
            </form>`,
    });
    await contains("[name=name] input").edit("New name", { confirm: false });
    await contains(".o_arrow_button_wrapper > button").click();
    await contains(".o_datetime_picker .o_date_item_cell:not(.o_out_of_range):first").click();
    await waitForNone(".o_datetime_picker");
    expect.verifySteps([
        ["web_save", { name: "New name" }],
        ["create_version", employeeId],
    ]);
});
