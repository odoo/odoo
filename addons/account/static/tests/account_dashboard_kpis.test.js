import { expect, test } from "@odoo/hoot";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import {
    contains,
    defineModels,
    fields,
    models,
    mockService,
    mountView,
} from "@web/../tests/web_test_helpers";

class Journal extends models.Model {
    _name = "account.journal";

    name = fields.Char();
    _records = [{ id: 1, name: "Bank" }];

    get_account_dashboard_kpis() {
        expect.step("load kpis");
        return [
            { id: "invoices", name: "Invoices", value: "$ 100.00", action_id: 42 },
            { id: "cash", name: "Cash", value: "$ 60.00", action_id: 43 },
            { id: "expenses", name: "Expenses", value: "$ 10.00", action_id: false },
        ];
    }
}

defineMailModels();
defineModels([Journal]);

test.tags("desktop");
test("account dashboard KPIs are loaded, rendered, and clickable", async () => {
    mockService("action", {
        doAction(action) {
            expect.step(`open action ${action}`);
        },
    });
    await mountView({
        resModel: "account.journal",
        type: "list",
        arch: `
            <list>
                <field name="name"/>
                <banner data_method="get_account_dashboard_kpis">
                    <div t-if="data.length" class="o_account_dashboard_kpis_wrapper">
                        <div class="o_account_dashboard_kpis">
                            <t t-foreach="data" t-as="card" t-key="card.id">
                                <button type="button" do_action="card.action_id"
                                        class="o_account_dashboard_kpi_card btn"
                                        t-att-disabled="!card.action_id"
                                        t-att-data-kpi-id="card.id">
                                    <span class="o_account_dashboard_kpi_name" t-out="card.name"/>
                                    <span t-if="card.value" class="o_account_dashboard_kpi_value" t-out="card.value"/>
                                </button>
                            </t>
                        </div>
                    </div>
                </banner>
            </list>`,
    });
    expect.verifySteps(["load kpis"]);

    expect(".o_account_dashboard_kpi_card").toHaveCount(3);
    expect('[data-kpi-id="invoices"] .o_account_dashboard_kpi_name').toHaveText("Invoices");
    expect('[data-kpi-id="invoices"] .o_account_dashboard_kpi_value').toHaveText("$ 100.00");
    expect('[data-kpi-id="cash"] .o_account_dashboard_kpi_name').toHaveText("Cash");
    expect('[data-kpi-id="cash"] .o_account_dashboard_kpi_value').toHaveText("$ 60.00");
    // a card without action is disabled
    expect('[data-kpi-id="expenses"]').toHaveAttribute("disabled");

    await contains('[data-kpi-id="invoices"]').click();

    expect.verifySteps(["open action 42"]);
});
