import { expect, test } from "@odoo/hoot";
import {
    clickSave,
    contains,
    defineModels,
    fields,
    makeMockServer,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { defineHrModels } from "@hr/../tests/hr_test_helpers";

class HrExpense extends models.Model {
    _name = "hr.expense";

    name = fields.Char();
    state = fields.Selection({
        selection: [
            ["draft", "To Submit"],
            ["submitted", "Submitted"],
            ["approved", "Approved"],
            ["paid", "Paid"],
            ["refused", "Refused"],
        ],
        default: "draft",
    });
    total_amount = fields.Float();
    can_pay = fields.Boolean();

    _records = [
        { id: 1, name: "Lunch", state: "draft", total_amount: 50 },
        { id: 2, name: "Flight", state: "approved", total_amount: 300, can_pay: true },
    ];

    _views = {
        search: `
            <search>
                <filter name="draft" string="To Submit" domain="[('state', '=', 'draft')]"/>
                <filter name="submitted" string="Waiting Approval" domain="[('state', '=', 'submitted')]"/>
                <filter name="to_pay" string="Waiting Reimbursement" domain="[('state', '=', 'approved')]"/>
            </search>`,
        list: `
            <list js_class="hr_expense_dashboard_tree">
                <field name="name"/>
                <field name="state"/>
                <field name="total_amount"/>
            </list>`,
        kanban: `
            <kanban js_class="hr_expense_dashboard_kanban">
                <templates>
                    <t t-name="card">
                        <field name="name"/>
                    </t>
                </templates>
            </kanban>`,
    };
}

class ProductProduct extends models.Model {
    _name = "product.product";

    name = fields.Char();
    standard_price = fields.Float();
}

defineHrModels();
defineModels([HrExpense, ProductProduct]);

function mockExpenseViewRpcs() {
    onRpc("has_group", () => true);
    onRpc("res.users", "read", () => [{ id: 7, employee_id: [1, "Mitchell Admin"] }]);
    onRpc("hr.expense", "get_expense_dashboard", () => ({
        draft: { description: "To Submit", amount: 50, currency: 1 },
        submitted: { description: "Waiting Approval", amount: 0, currency: 1 },
        to_pay: { description: "Waiting Reimbursement", amount: 300, currency: 1 },
    }));
}

const PRODUCT_FORM_ARCH = `
    <form js_class="hr_expense_product_form">
        <sheet>
            <field name="id" invisible="1"/>
            <field name="name"/>
            <field name="standard_price"/>
        </sheet>
    </form>`;

test("expense dashboard filters by card and shows Upload button in dashboard list view", async () => {
    mockExpenseViewRpcs();
    await mountView({
        type: "list",
        resModel: "hr.expense",
    });

    expect(".o_button_upload_expense").toHaveCount(1);
    expect(".o_expense_card").toHaveCount(3);
    expect(".o_data_row").toHaveCount(2);

    await contains(".o_expense_card:contains('Waiting Reimbursement')").click();
    expect(".o_searchview .o_facet_value:contains('Waiting Reimbursement')").toHaveCount(1);
    expect(".o_data_row").toHaveCount(1);
    expect(".o_data_row").toHaveText(/Flight/);
});

test("expense dashboard kanban view shows Upload button", async () => {
    mockExpenseViewRpcs();
    await mountView({
        type: "kanban",
        resModel: "hr.expense",
    });
    expect(".o_button_upload_expense").toHaveCount(1);
});

test("expense analysis list view (hr_expense_tree) shows Upload button", async () => {
    mockExpenseViewRpcs();
    await mountView({
        type: "list",
        resModel: "hr.expense",
        arch: `
            <list js_class="hr_expense_tree">
                <field name="name"/>
                <field name="state"/>
            </list>`,
    });
    expect(".o_button_upload_expense").toHaveCount(1);
});

test("hr_expense_product_form shows confirmation dialog when warning is returned", async () => {
    const { env } = await makeMockServer();
    const prodWithWarning = env["product.product"].create({
        name: "product_a",
        standard_price: 1.0,
    });

    onRpc("product.product", "get_standard_price_update_warning", ({ args }) => {
        const [productId, newPrice] = args;
        expect.step(`warning_check:${productId}:${newPrice}`);
        return "There are draft expenses linked to this product.";
    });

    await mountView({
        type: "form",
        resModel: "product.product",
        resId: prodWithWarning,
        arch: PRODUCT_FORM_ARCH,
    });
    await contains(".o_field_widget[name='standard_price'] input").edit("2");
    await clickSave();
    expect(".modal").toHaveCount(1);
    expect(".modal-body").toHaveText(/There are draft expenses linked to this product/);
    await contains(".modal-footer .btn-primary").click();
    expect(".modal").toHaveCount(0);
    expect.verifySteps([`warning_check:${prodWithWarning}:2`]);
    expect(env["product.product"].browse(prodWithWarning)[0].standard_price).toBe(2);
});

test("hr_expense_product_form saves directly without dialog when no warning is returned", async () => {
    const { env } = await makeMockServer();
    const prodNoWarning = env["product.product"].create({
        name: "product_c",
        standard_price: 0.0,
    });

    onRpc("product.product", "get_standard_price_update_warning", ({ args }) => {
        const [productId, newPrice] = args;
        expect.step(`warning_check:${productId}:${newPrice}`);
        return false;
    });

    await mountView({
        type: "form",
        resModel: "product.product",
        resId: prodNoWarning,
        arch: PRODUCT_FORM_ARCH,
    });
    await contains(".o_field_widget[name='standard_price'] input").edit("3");
    await clickSave();
    expect(".modal").toHaveCount(0);
    expect.verifySteps([`warning_check:${prodNoWarning}:3`]);
    expect(env["product.product"].browse(prodNoWarning)[0].standard_price).toBe(3);
});
