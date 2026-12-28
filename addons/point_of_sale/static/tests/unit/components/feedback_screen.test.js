import { expect, test } from "@odoo/hoot";
import { FeedbackScreen } from "@point_of_sale/app/screens/feedback_screen/feedback_screen";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { definePosModels } from "../data/generate_model_definitions";
import { addTestTerminals, getFilledOrder, setupPosEnv } from "../utils";

definePosModels();

test("Total on receipt always incl", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    order.config.iface_tax_included = "total";
    await mountWithCleanup(FeedbackScreen, {
        props: { orderUuid: order.uuid },
    });
    expect(".feedback-screen .amount-container .amount:only").toHaveText("$595.00");
});

test("Total on receipt always incl with tax excluded", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    order.config.iface_tax_included = "subtotal";
    await mountWithCleanup(FeedbackScreen, {
        props: { orderUuid: order.uuid },
    });
    expect(".feedback-screen .amount-container .amount:only").toHaveText("$595.00");
});

test("Feedback total uses converted order amount, not payment amount", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const eur = store.models["res.currency"].get(125);
    const payment = order.addPaymentline(store.config.payment_method_ids[0], {
        currency: eur,
    }).data;
    payment.setAmount(3000, eur);

    await mountWithCleanup(FeedbackScreen, {
        props: { orderUuid: order.uuid },
    });

    const expectedAmount = order.orderCurrency
        .convertFormatted(order.totalDue)
        .replace(/\u00a0/g, "");
    expect(".feedback-screen .amount-container .amount:only").toHaveText(expectedAmount);
    expect(payment.getAmount()).toBeGreaterThan(order.totalDue);
    expect(order.remainingDueAmount).toBe(-2482.35);
});

test("canEditPayment", async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    // edit
    order.state = "paid";
    // Refused by the server (invoiced, refund, tax service, ...)
    expect(store.canEditPayment(order)).toBe(false);
    order.can_edit_payment = true;
    store.config.iface_print_auto = true;
    expect(store.canEditPayment(order)).toBe(true);
    store.config.iface_print_auto = false;
    expect(store.canEditPayment(order)).toBe(true);
    order.nb_print = 1;
    expect(store.canEditPayment(order)).toBe(true);
    // A terminal payment added while editing the printed order isn't processed yet: it isn't locked
    const [terminal] = addTestTerminals(store, 1);
    const terminalPayment = order.addPaymentline(terminal).data;
    expect(terminalPayment.isLockedInPaidOrder).toBe(false);
    expect(store.canEditPayment(order)).toBe(true);
    // Once processed, it locks the printed order
    terminalPayment.is_edit_locked = true;
    expect(terminalPayment.isLockedInPaidOrder).toBe(true);
    expect(store.canEditPayment(order)).toBe(false);
    expect(() => order.assertEditable()).toThrow();
    // Paid only by terminal: "Edit Payment" is hidden, but a tip after payment can still be added before printing
    order.can_edit_payment = false;
    order.nb_print = 0;
    expect(() => order.assertEditable()).not.toThrow();
});
