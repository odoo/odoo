import { test, expect } from "@odoo/hoot";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { OrderSummary } from "@point_of_sale/app/screens/product_screen/order_summary/order_summary";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { deactivateAllProgramsExcept } from "@pos_loyalty/../tests/unit/utils";

definePosModels();

test("manageGiftCard writes the code, amount and expiration date onto the line", async () => {
    const store = await setupPosEnv();
    store.config.use_presets = false;
    const order = store.addNewOrder();
    // No active programs: keep setUnitPrice's recompute from adding reward lines.
    deactivateAllProgramsExcept(store, []);

    const product = store.models["product.product"].get(60);
    const line = await store.addLineToOrder(
        { product_tmpl_id: product.product_tmpl_id, product_id: product, qty: 1 },
        order,
        {},
        false
    );

    const component = await mountWithCleanup(OrderSummary);

    // manageGiftCard opens ManageGiftCardPopup; capture its getPayload and drive it
    // directly instead of going through the dialog.
    let getPayload;
    component.dialog.add = (Comp, props) => {
        getPayload = props.getPayload;
    };
    component.manageGiftCard(line);

    getPayload("ABC123", "100", "2030-01-31");

    expect(line.gift_card_vals).toEqual({ code: "ABC123", expiration_date: "2030-01-31" });
    expect(line.price_unit).toBe(100);
    expect(order.getSelectedOrderline()).toBe(line);

    order.setPartner(store.models["res.partner"].get(3));
    expect(line.price_unit).toBe(100);
});
