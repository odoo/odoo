import { describe, expect, test } from "@odoo/hoot";
import { getPickerCell } from "@web/../tests/core/datetime/datetime_test_helpers";
import {
    clickSave,
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
    serverState,
} from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");

class Partner extends models.Model {
    _name = "res.partner";

    date = fields.Date();

    _records = [{ id: 1, date: "2026-04-14" }]; // 1 Baisakh 2083 BS
}

defineModels([Partner]);

const arch = /* xml */ `<form><field name="date"/></form>`;

test("standard date picker when the company is not from Nepal", async () => {
    await mountView({ type: "form", resModel: "res.partner", resId: 1, arch });

    await contains(".o_field_date button").click();
    expect(".o_datetime_picker").toHaveCount(1);
    expect(".o_l10n_np_bs_calendar").toHaveCount(0);
});

test("Nepali company: date shown and picked in Bikram Sambat, saved in AD", async () => {
    serverState.companies = [{ ...serverState.companies[0], country_code: "NP" }];
    onRpc("web_save", ({ args }) => expect.step(args[1].date));
    await mountView({ type: "form", resModel: "res.partner", resId: 1, arch });
    expect(".o_field_date input").toHaveValue("01/01/2083");

    await contains(".o_field_date input").click();
    expect(".o_l10n_np_bs_calendar .o_header_part").toHaveText("Baisakh 2083");

    await contains(getPickerCell("15", true)).click();
    expect(".o_field_date input").toHaveValue("01/15/2083");

    await clickSave();
    expect.verifySteps(["2026-04-28"]);
});
