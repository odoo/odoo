import { expect, test } from "@odoo/hoot";
import { contains, defineModels, mountView, serverState } from "@web/../tests/web_test_helpers";
import { saleManagementModels } from "@sale_management/../tests/sale_management_test_helpers";

class SaleOrder extends saleManagementModels.SaleOrder {
    _records = [{ id: 1, partner_id: serverState.odoobotId }];
}

class SaleOrderTemplate extends saleManagementModels.SaleOrderTemplate {
    _records = [{ id: 1, name: "Template 1", template_type: "quotation" }];
}

defineModels({ ...saleManagementModels, SaleOrder, SaleOrderTemplate });

test("New via template keeps the defaults of the form's context", async () => {
    await mountView({
        type: "form",
        resModel: "sale.order",
        resId: 1,
        arch: `<form js_class="sale_order_form"><field name="partner_id"/></form>`,
        context: { default_partner_id: serverState.partnerId },
    });
    await contains(".o_form_button_create").click();
    await contains(".o_sale_management_template").click();
    expect(".o_field_widget[name=partner_id] input").toHaveValue(serverState.partnerName);
});
