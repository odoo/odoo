import { expect, test } from "@odoo/hoot";
import { runAllTimers } from "@odoo/hoot-mock";
import {
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { defineAccountModels } from "@account/../tests/account_test_helpers";

class InvoiceLine extends models.Model {
    _name = "invoice.line";

    name = fields.Char();
    l10n_in_hsn_code = fields.Char();

    _records = [{ id: 1, name: "Wooden chair", l10n_in_hsn_code: "9403" }];
}

defineAccountModels();
defineModels([InvoiceLine]);

test("HSN code is displayed as text in readonly mode", async () => {
    await mountView({
        type: "form",
        resModel: "invoice.line",
        resId: 1,
        arch: `
            <form>
                <field name="l10n_in_hsn_code" widget="l10n_in_hsn_autocomplete" readonly="1"/>
            </form>`,
    });

    expect(".o_field_widget[name='l10n_in_hsn_code'] span").toHaveText("9403");
    expect(".o_field_widget[name='l10n_in_hsn_code'] input").toHaveCount(0);
});

test("selecting a suggestion only sets the HSN code", async () => {
    onRpc("https://services.gst.gov.in/commonservices/hsn/search/qsearch", (request) => {
        const { searchParams } = new URL(request.url);
        expect.step(`${searchParams.get("selectedType")} ${searchParams.get("inputText")}`);
        return { data: [{ c: "94031010", n: "OF STEEL" }] };
    });
    onRpc("invoice.line", "web_save", ({ args }) => {
        expect.step("web_save");
        expect(args[1]).toEqual({ l10n_in_hsn_code: "94031010" });
    });
    await mountView({
        type: "form",
        resModel: "invoice.line",
        resId: 1,
        arch: `
            <form>
                <field name="name"/>
                <field name="l10n_in_hsn_code" widget="l10n_in_hsn_autocomplete"/>
            </form>`,
    });

    await contains(".o_field_widget[name='l10n_in_hsn_code'] input").edit("94031", {
        confirm: false,
    });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-item").toHaveText("94031010\nOF STEEL");

    await contains(".o-autocomplete--dropdown-item a").click();
    await runAllTimers();
    expect(".o_field_widget[name='l10n_in_hsn_code'] input").toHaveValue("94031010");
    expect(".o_field_widget[name='name'] input").toHaveValue("Wooden chair");

    await contains(".o_form_button_save").click();
    expect.verifySteps(["byCode 94031", "web_save"]);
});
