import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-dom";
import {
    contains,
    defineModels,
    fields,
    makeServerError,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";

class StockWarehouseOrderpoint extends models.Model {
    _name = "stock.warehouse.orderpoint";

    name = fields.Char();
    product_min_qty = fields.Float();

    _records = [{ id: 1, name: "OP/00001", product_min_qty: 5 }];
}

defineModels([StockWarehouseOrderpoint]);
defineMailModels();

test("Error dialog on save offers to discard changes", async () => {
    // Fake an error to test the discard dialog
    onRpc("web_save", () => {
        throw makeServerError({ message: "Duplicate orderpoint" });
    });

    await mountView({
        type: "list",
        resModel: "stock.warehouse.orderpoint",
        arch: `<list editable="bottom" js_class="stock_orderpoint_list">
                 <field name="name"/>
                 <field name="product_min_qty"/>
               </list>`,
    });

    await contains(".o_data_row [name=product_min_qty]").click();
    await contains(".o_data_row [name=product_min_qty] input").edit("12", { confirm: false });
    await contains(".o_control_panel_main .o_form_button_save").click();
    await animationFrame();

    expect(".o_form_error_dialog").toHaveCount(1);
    expect(".o_form_error_dialog .modal-body").toHaveText("Duplicate orderpoint");

    await contains(".o_form_error_dialog .btn-secondary:contains('Discard changes')").click();
    expect(".o_form_error_dialog").toHaveCount(0);
    expect(".o_data_row.o_selected_row").toHaveCount(0);
    expect(".o_data_row [name=product_min_qty]").toHaveText("5.00");
});
