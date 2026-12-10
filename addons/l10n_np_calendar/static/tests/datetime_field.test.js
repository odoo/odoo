import { describe, expect, test } from "@odoo/hoot";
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
    expect(".o_field_date input").toHaveValue("बैशाख १, २०८३");

    await contains(".o_field_date input").click();
    expect(".o_l10n_np_bs_calendar .o_header_part").toHaveText("बैशाख २०८३");
    expect(".o_l10n_np_bs_calendar .o_l10n_np_ad_title").toHaveText("Apr–May 2026");
    expect(".o_l10n_np_bs_calendar .o_selected .o_l10n_np_ad_label").toHaveText("14");

    await contains(
        '.o_l10n_np_bs_calendar .o_date_item_cell:not(.o_out_of_range) > div:contains("/^१५$/")'
    ).click();
    expect(".o_field_date input").toHaveValue("बैशाख १५, २०८३");

    await clickSave();
    expect.verifySteps(["2026-04-28"]);
});
