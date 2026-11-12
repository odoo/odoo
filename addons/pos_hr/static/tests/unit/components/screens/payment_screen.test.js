import { test, expect } from "@odoo/hoot";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { setupPosEnv, getFilledOrder } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";

definePosModels();

test("showPaymentMethod", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const card = store.models["pos.payment.method"].get(2);
    const comp = await mountWithCleanup(PaymentScreen, {
        props: { orderUuid: order.uuid },
    });

    const supervisedEmp = store.models["hr.employee"].get(5);
    const manager = store.models["hr.employee"].get(2);

    // Cashier Resteictive
    store.setCashier(supervisedEmp);
    card.type = "pay_later";
    expect(comp.showPaymentMethod(card)).toBe(false);

    card.type = "cash";
    expect(comp.showPaymentMethod(card)).toBe(true);

    // Cashier Admin
    store.setCashier(manager);
    card.type = "pay_later";
    expect(comp.showPaymentMethod(card)).toBe(true);

    card.type = "cash";
    expect(comp.showPaymentMethod(card)).toBe(true);

    // Is Refund + no payment interface
    order.is_refund = true;
    expect(comp.showPaymentMethod(card)).toBe(true);

    // Is Refund + payment interface not supporting refunds
    card.payment_interface = { supportsRefunds: () => false, supportsReversals: () => false };
    expect(comp.showPaymentMethod(card)).toBe(false);

    // Is Refund + payment interface supporting refunds
    card.payment_interface = { supportsRefunds: () => true, supportsReversals: () => false };
    expect(comp.showPaymentMethod(card)).toBe(true);
});
