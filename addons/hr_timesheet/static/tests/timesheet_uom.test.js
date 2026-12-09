import { beforeEach, expect, test } from "@odoo/hoot";
import { mountView, serverState } from "@web/../tests/web_test_helpers";

import { HRTimesheet, defineTimesheetModels, patchSession } from "./hr_timesheet_models";

HRTimesheet._views.form = `
    <form>
        <field name="project_id"/>
        <field name="task_id"/>
        <field name="unit_amount" widget="timesheet_uom"/>
    </form>
`;
defineTimesheetModels();

beforeEach(patchSession);

test("hr.timesheet (form): FloatTimeField is used when current company uom uses float_time widget", async () => {
    await mountView({
        type: "form",
        resModel: "account.analytic.line",
        resId: 1,
    });
    expect('div[name="unit_amount"] input').toHaveValue("1h", {
        message: "unit_amount should be displayed as time",
    });
});

test("hr.timesheet (form): FloatTimeField is not dependent of timesheet_uom_factor of the current company when current company uom uses float_time widget", async () => {
    serverState.companies[0].timesheet_uom_factor = 2;
    await mountView({
        type: "form",
        resModel: "account.analytic.line",
        resId: 1,
    });
    expect('div[name="unit_amount"] input').toHaveValue("1h", {
        message: "timesheet_uom_factor shouldn't be taken into account",
    });
});

test("hr.timesheet (form): FloatToggleField is used when current company uom uses float_toggle widget", async () => {
    serverState.companies[0].timesheet_uom_id = 2;
    await mountView({
        type: "form",
        resModel: "account.analytic.line",
        resId: 1,
    });
    expect('div[name="unit_amount"] .o_field_float_toggle').toBeVisible({
        message: "unit_amount should be displayed as float toggle",
    });
});

test("hr.timesheet (form): FloatToggleField is dependent on timesheet_uom_factor of the current company when current company uom uses float_toggle widget", async () => {
    serverState.companies[0].timesheet_uom_id = 2;
    serverState.companies[0].timesheet_uom_factor = 2;
    await mountView({
        type: "form",
        resModel: "account.analytic.line",
        resId: 1,
    });
    expect('div[name="unit_amount"] .o_field_float_toggle').toBeVisible({
        message: "timesheet_uom_factor should be taken into account",
    });
});

test("hr.timesheet (form): FloatFactorField is used when the current_company uom is not part of the session uom", async () => {
    serverState.companies[0].timesheet_uom_id = "dummy";
    await mountView({
        type: "form",
        resModel: "account.analytic.line",
        resId: 1,
    });
    expect('div[name="unit_amount"] input[inputmode="decimal"]').toBeVisible({
        message: "unit_amount is displayed as float",
    });
    expect('div[name="unit_amount"] input').toHaveValue("1", {
        message: "unit_amount is not displayed as float and not as time",
    });
    expect('div[name="unit_amount"].o_field_float_toggle').not.toHaveCount(null, {
        message: "unit_amount is not displayed as float toggle",
    });
});

test("hr.timesheet (form): FloatFactorField is dependent on timesheet_uom_factor of the current company when current company uom uses float_toggle widget", async () => {
    serverState.companies[0].timesheet_uom_id = "dummy";
    serverState.companies[0].timesheet_uom_factor = 2;
    await mountView({
        type: "form",
        resModel: "account.analytic.line",
        resId: 1,
    });
    expect('div[name="unit_amount"] input').toHaveValue("2", {
        message: "timesheet_uom_factor is taken into account",
    });
});

const LABEL = 'div[name="unit_amount"] .o_timesheet_uom_label';

function mountForm(options = "{}") {
    return mountView({
        type: "form",
        resModel: "account.analytic.line",
        resId: 1,
        arch: `
            <form>
                <field name="unit_amount" widget="timesheet_uom" options="${options}"/>
            </form>
        `,
    });
}

function useDays() {
    serverState.companies[0].timesheet_uom_id = 2;
    serverState.companies[0].timesheet_uom_factor = 0.125;
}

test("hr.timesheet (form): one_decimal_days displays days with 1 decimal", async () => {
    useDays();
    await mountForm("{'one_decimal_days': True}");
    expect('div[name="unit_amount"]').toHaveText("0.1", {
        message: "value should be rounded to one decimal",
    });
});

test("hr.timesheet (form): with_label shows the label when company uses days", async () => {
    useDays();
    await mountForm("{'with_label': True}");
    expect(LABEL).toHaveCount(1, {
        message: "label should be displayed in days",
    });
});

test("hr.timesheet (form): with_label shows no label when company uses hours", async () => {
    await mountForm("{'with_label': True}");
    expect(LABEL).toHaveCount(0, {
        message: "label shouldn't be displayed in hours",
    });
});

test("hr.timesheet (form): no label in days without with_label", async () => {
    useDays();
    await mountForm();
    expect(LABEL).toHaveCount(0, {
        message: "label shouldn't be displayed without the option",
    });
});
