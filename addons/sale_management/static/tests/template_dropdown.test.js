import { expect, test } from "@odoo/hoot";
import { saleManagementModels } from "@sale_management/../tests/sale_management_test_helpers";
import { contains, defineModels, mountView, onRpc } from "@web/../tests/web_test_helpers";

class SaleOrderTemplate extends saleManagementModels.SaleOrderTemplate {
    _records = [{ id: 1, name: "Test Template", template_type: "quotation" }];
}

defineModels({ ...saleManagementModels, SaleOrderTemplate });

test("selecting a template on a new quotation keeps its values", async () => {
    onRpc("web_save", () => expect.step("web_save"));

    await mountView({
        type: "form",
        resModel: "sale.order",
        arch: `
            <form js_class="sale_order_form">
                <field name="name"/>
                <field name="sale_order_template_id"/>
            </form>
        `,
    });

    await contains(".o_field_widget[name=name] input").edit("Kept value");
    await contains(".o_form_button_create").click();
    await contains(".o_sale_management_template:contains(Test Template)").click();

    expect(".o_field_widget[name=name] input").toHaveValue("Kept value");
    expect(".o_field_widget[name=sale_order_template_id] input").toHaveValue("Test Template");
    expect.verifySteps([]);
});
