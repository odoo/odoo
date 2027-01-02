import { test, expect } from "@odoo/hoot";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { mountProductScreen } from "@point_of_sale/../tests/unit/ui_utils";
import { setupPosEnv, getFilledOrder } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";

definePosModels();

test("a new order is for the anonymous final consumer", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();
    expect(order.getPartner().name).toBe("Consumidor Final Anónimo");

    order.setPartner(false);
    await mountProductScreen(store);
    expect(order.getPartner().name).toBe("Consumidor Final Anónimo");
});

test("an order is invoiced by default and can be validated without choosing a customer", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const paymentScreen = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });
    expect(order.isToInvoice()).toBe(true);

    await paymentScreen.addNewPaymentLine(store.models["pos.payment.method"].getFirst());
    const validation = new OrderPaymentValidation({ pos: store, orderUuid: order.uuid });
    expect(await validation.isOrderValid(false)).toBe(true);
});
