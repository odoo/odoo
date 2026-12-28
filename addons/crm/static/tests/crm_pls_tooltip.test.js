import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import {
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";

class Lead extends models.Model {
    _name = "crm.lead";

    name = fields.Char();

    _records = [{ id: 1, name: "Lead without team" }];
}

defineMailModels();
defineModels([Lead]);

test("PLS tooltip opens on a lead without a team", async () => {
    onRpc("crm.lead", "prepare_pls_tooltip_data", () => ({
        low_3_data: [],
        probability: 50,
        // the server returns False when the lead has no team
        team_name: false,
        top_3_data: [],
    }));
    await mountView({
        type: "form",
        resModel: "crm.lead",
        resId: 1,
        arch: `<form><field name="name"/><widget name="pls_tooltip_button"/></form>`,
    });

    await contains(".o_crm_pls_tooltip_button").click();
    await waitFor(".o_crm_pls_tooltip");
    expect(".o_crm_pls_tooltip .fs-3").toHaveText("this lead");
});
