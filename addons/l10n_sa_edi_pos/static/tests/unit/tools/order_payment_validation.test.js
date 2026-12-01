import { expect, test } from "@odoo/hoot";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { getFilledOrder, setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { onRpc } from "@web/../tests/web_test_helpers";

definePosModels();

test("validateOrder invoices the order after a cancelled settlement", async () => {
    const syncedToInvoice = [];
    onRpc("pos.order", "sync_from_ui", ({ args }) => {
        syncedToInvoice.push(args[0][0].to_invoice);
    });
    const store = await setupPosEnv();
    const country = store.models["res.country"].create({ name: "Saudi Arabia", code: "SA" });
    store.company.update({ country_id: country });
    const order = await getFilledOrder(store);
    order.is_settling_account = true;
    order.setPartner(store.models["res.partner"].get(3));
    order.is_settling_account = false;
    expect(order.to_invoice).toBe(false);

    const validation = new OrderPaymentValidation({
        pos: store,
        orderUuid: order.uuid,
        fastPaymentMethod: order.config.fast_payment_method_ids[0],
    });
    await validation.validateOrder(false);
    expect(order.to_invoice).toBe(true);
    expect(order.state).toBe("paid");
    expect(syncedToInvoice).toEqual([true]);
});
