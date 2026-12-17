import { expect, test } from "@odoo/hoot";
import { animationFrame, press } from "@odoo/hoot-dom";
import { mockTimeZone } from "@odoo/hoot-mock";
import {
    clickSave,
    contains,
    defineModels,
    defineParams,
    fields,
    models,
    MockServer,
    mountView,
    onRpc,
    patchWithCleanup,
    webModels,
} from "@web/../tests/web_test_helpers";
import { user } from "@web/core/user";

const { ResCompany, ResUsers, ResPartner } = webModels;

class Foo extends models.Model {
    qux = fields.Float();

    _records = [{ id: 5, qux: 9.1 }];
}

defineModels([Foo, ResPartner, ResCompany, ResUsers]);

// "Africa/Johannesburg" is UTC+2 all year round, so these tests don't depend on
// the date at which they are run.
function patchTimeZone() {
    patchWithCleanup(user, { tz: "Africa/Johannesburg" });
}

const TZ_ARCH = `
    <form>
        <field name="qux" widget="time" options="{'utc': True}"/>
    </form>`;

test("TimeField in UTC displays the value in the user timezone", async () => {
    patchTimeZone();
    await mountView({
        type: "form",
        resModel: "foo",
        arch: `<form>
            <field name="qux" widget="time" options="{'utc': True}"/>
            <field name="qux" widget="time"/>
            <field name="qux" widget="time" readonly="1" options="{'show_seconds': True}"/>
            <field name="qux" widget="time" readonly="1" options="{'unit': 'minutes'}"/>
        </form>`,
        resId: 5,
    });

    // stored 9.1 (9:06 UTC) + 2h => 11:06 AM
    expect(".o_field_time input:eq(0)").toHaveValue("11:06 AM");
    // without the option, the stored time is the displayed one
    expect(".o_field_time input:eq(1)").toHaveValue("09:06 AM");
    expect(".o_field_time time:eq(0)").toHaveText("09:06:00 AM");
    expect(".o_field_time time:eq(1)").toHaveText("12:09 AM");
});

test.tags("desktop");
test("TimeField in UTC wraps around midnight", async () => {
    expect.assertions(6);
    patchTimeZone();
    defineParams({ lang_parameters: { time_format: "%H:%M:%S" } });
    onRpc("foo", "web_save", ({ args }) => {
        // 01:00 in UTC+2 is 23:00 UTC on the previous day
        expect(args[1].qux).toBe(23, {
            message: "the value should wrap around instead of becoming negative",
        });
    });

    await mountView({ type: "form", resModel: "foo", arch: TZ_ARCH, resId: 5 });

    await contains(".o_field_time[name=qux] input").edit("01:00");
    await clickSave();
    expect(".o_field_time[name=qux] input").toHaveValue("01:00");

    // Multi-edit "+=1h" shifts each record on its own, wraps 23 -> 0, and keeps hidden seconds
    MockServer.env["foo"].create({ qux: 9.125 }); // 11:07:30 local
    const savedMulti = [
        [{ qux: 0 }, { qux: 10.125 }],
        // without utc too, and 24:00 is kept where it ends the day
        [{ qux: 23 }, { qux: 9.125 }],
        [{ qux: 24 }, { qux: 10.125 }],
    ];
    onRpc("foo", "web_save_multi", ({ args }) => {
        expect(args[1]).toEqual(savedMulti.shift());
    });

    await mountView({
        type: "list",
        resModel: "foo",
        arch: `<list multi_edit="1">
            <field name="qux" widget="time" options="{'utc': True}"/>
        </list>`,
    });

    await contains(".o_list_table thead .o_list_record_selector input").click();
    expect(".o_data_row_selected").toHaveCount(2);
    await contains(".o_data_row:eq(0) .o_data_cell").click();
    await contains(".o_data_row:eq(0) .o_data_cell input").edit("+=1h", { confirm: "enter" });
    await contains(".modal .btn-primary").click();

    await mountView({
        type: "list",
        resModel: "foo",
        viewId: 2, // another view than the first list
        arch: `<list multi_edit="1">
            <field name="qux" widget="time" options="{'allow_end_of_day': True}"/>
        </list>`,
    });
    await contains(".o_list_view:last thead .o_list_record_selector input").click();
    for (const operation of ["-=1h", "+=1h"]) {
        await contains(".o_list_view:last .o_data_row:eq(1) .o_data_cell").click();
        await contains(".o_list_view:last .o_data_row:eq(1) .o_data_cell input").edit(operation, {
            confirm: "enter",
        });
        await contains(".modal .btn-primary").click();
    }
});

test("TimeField in UTC uses the default timezone when the user timezone is unset", async () => {
    mockTimeZone(+2);
    patchWithCleanup(user, { tz: false });

    await mountView({ type: "form", resModel: "foo", arch: TZ_ARCH, resId: 5 });
    expect(".o_field_time[name=qux] input").toHaveValue("11:06 AM");
});

test("TimeField can be set with the time picker", async () => {
    defineParams({ lang_parameters: { time_format: "%I:%M:%S %p" } });
    await mountView({
        type: "form",
        resModel: "foo",
        resId: 5,
        arch: `<form>
            <field name="qux" widget="time" options="{'show_picker': True, 'allow_end_of_day': True}"/>
            <field name="qux" widget="time" options="{'show_picker': True, 'any_minute': True}"/>
        </form>`,
    });

    await contains(".o_field_time:eq(0) input").click();
    expect(".o_time_picker_dropdown .focus").toHaveText("09:06 AM");
    await contains(".o_time_picker_dropdown .o-dropdown-item:contains(10:45 PM)").click();
    expect(".o_time_picker_dropdown").toHaveCount(0);
    expect(".o_field_time:eq(0) input").toHaveValue("10:45 PM");
    expect(".o_field_time:eq(0) input").toBeFocused();

    // the arrows start from the current time
    await contains(".o_field_time:eq(0) input").click();
    expect(".o_time_picker_dropdown .focus").toHaveText("10:45 PM");
    await press("ArrowDown");
    await press("Enter");
    await animationFrame();
    expect(".o_time_picker_dropdown").toHaveCount(0);
    expect(".o_field_time:eq(0) input").toHaveValue("11:00 PM");

    // typing closes the list
    await contains(".o_field_time:eq(0) input").click();
    await contains(".o_field_time:eq(0) input").edit("8h20");
    expect(".o_time_picker_dropdown").toHaveCount(0);
    expect(".o_field_time:eq(0) input").toHaveValue("08:20 AM");

    await contains(".o_field_time:eq(0) input").edit("+=1h");
    expect(".o_field_time:eq(0) input").toHaveValue("09:20 AM");

    await contains(".o_field_time:eq(1) input").click();
    expect(".o_time_picker_dropdown select:eq(0)").toHaveValue("9");
    expect(".o_time_picker_dropdown select:eq(1)").toHaveValue("20");
    await contains(".o_time_picker_dropdown select:eq(0)").select("22");
    await contains(".o_time_picker_dropdown select:eq(1)").select("7");
    expect(".o_field_time:eq(1) input").toHaveValue("10:07 PM");

    await contains(".o_field_time:eq(0) input").edit("2400");
    expect(".o_field_time:eq(0) input").toHaveValue("24:00");
    await contains(".o_field_time:eq(0) input").edit("+=1h");
    expect(".o_field_time:eq(0)").toHaveClass("o_field_invalid");
});
