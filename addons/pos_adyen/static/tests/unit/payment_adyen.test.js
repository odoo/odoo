import { animationFrame, expect, test, waitUntil } from "@odoo/hoot";
import { onRpc } from "@web/../tests/web_test_helpers";
import { getFilledOrder, setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";

definePosModels();

const adyenSuccessResponse = (serviceId, tipAmount, authorizedAmount) => ({
    header: { ServiceID: serviceId },
    body: {
        PaymentResponse: {
            POIData: { POITransactionID: { TransactionID: "TX1" } },
            PaymentReceipt: [],
            PaymentResult: {
                AmountsResp: { AuthorizedAmount: authorizedAmount, TipAmount: tipAmount },
            },
            Response: { Result: "Success", AdditionalResponse: "pspReference=PSP1" },
        },
    },
});

test("terminal tip goes to the paid order, not the selected one", async () => {
    const store = await setupPosEnv();
    store.config.adyen_ask_customer_for_tip = true;
    const adyen = store.models["pos.payment.method"].find(
        (pm) => pm.use_payment_terminal === "adyen"
    );
    const paidOrder = await getFilledOrder(store);
    const total = paidOrder.priceIncl;
    const line = paidOrder.addPaymentline(adyen).data;
    line.setTerminalServiceId("1234567890");
    line.setPaymentStatus("waitingCard");

    // The cashier moved on to another order before the terminal answered
    const otherOrder = await getFilledOrder(store);
    expect(store.getOrder()).toBe(otherOrder);

    const { header, body } = adyenSuccessResponse("1234567890", 2, total + 2);
    adyen.payment_terminal.processPaymentResponse(line, header, body);
    await animationFrame();

    const tipProductId = store.config.tip_product_id.id;
    const tipLines = (order) => order.lines.filter((l) => l.product_id.id === tipProductId);
    expect(tipLines(otherOrder)).toHaveLength(0);
    expect(tipLines(paidOrder).map((l) => l.price_unit)).toEqual([2]);
    expect(paidOrder.is_tipped).toBe(true);
    expect(paidOrder.priceIncl).toBe(total + 2);
    expect(line.amount).toBe(total + 2);
});

test("terminal tip goes to the paid order when it is still selected", async () => {
    const store = await setupPosEnv();
    store.config.adyen_ask_customer_for_tip = true;
    const adyen = store.models["pos.payment.method"].find(
        (pm) => pm.use_payment_terminal === "adyen"
    );
    const order = await getFilledOrder(store);
    const total = order.priceIncl;
    const line = order.addPaymentline(adyen).data;
    line.setTerminalServiceId("1234567890");
    line.setPaymentStatus("waitingCard");

    const { header, body } = adyenSuccessResponse("1234567890", 2, total + 2);
    adyen.payment_terminal.processPaymentResponse(line, header, body);
    await animationFrame();

    const tipProductId = store.config.tip_product_id.id;
    expect(
        order.lines.filter((l) => l.product_id.id === tipProductId).map((l) => l.price_unit)
    ).toEqual([2]);
    expect(order.priceIncl).toBe(total + 2);
    expect(line.amount).toBe(total + 2);
});

test("paid order includes the terminal tip as soon as the payment resolves", async () => {
    onRpc("pos.payment.method", "proxy_adyen_request", () => true);
    const store = await setupPosEnv();
    store.config.adyen_ask_customer_for_tip = true;
    const adyen = store.models["pos.payment.method"].find(
        (pm) => pm.use_payment_terminal === "adyen"
    );
    const paidOrder = await getFilledOrder(store);
    const total = paidOrder.priceIncl;
    const line = paidOrder.addPaymentline(adyen).data;
    // State of the order when the payment screen decides to auto-validate it
    const payment = line.pay().then((success) => ({
        success,
        isPaid: paidOrder.orderHasZeroRemaining,
        total: paidOrder.priceIncl,
    }));
    await waitUntil(() => line.payment_status === "waitingCard");

    const otherOrder = await getFilledOrder(store);
    const { header, body } = adyenSuccessResponse(line.terminalServiceId, 2, total + 2);
    adyen.payment_terminal.processPaymentResponse(line, header, body);

    expect(await payment).toEqual({ success: true, isPaid: true, total: total + 2 });
    expect(otherOrder.priceIncl).toBe(total);
});
