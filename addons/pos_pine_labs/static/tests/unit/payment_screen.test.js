import { test, expect, animationFrame, waitUntil } from "@odoo/hoot";
import { mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { getFilledOrder, setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import "@pos_pine_labs/app/screens/payment_screen/payment_screen";
import "@pos_pine_labs/app/utils/payment/payment_pine_labs";

definePosModels();

const setupPineLabsPaymentLine = async () => {
    const store = await setupPosEnv();
    const order = await getFilledOrder(store);
    const paymentMethod = store.models["pos.payment.method"].get(10);
    // PaymentScreen removes lines whose method is not in the config
    store.config.payment_method_ids = [...store.config.payment_method_ids, paymentMethod];
    const paymentLine = order.addPaymentline(paymentMethod).data;
    return { store, order, paymentLine };
};

test("pending payment line is not sent to the terminal when the payment screen opens", async () => {
    const { order, paymentLine } = await setupPineLabsPaymentLine();
    expect(paymentLine.payment_status).toBe("pending");

    await mountWithCleanup(PaymentScreen, { props: { orderUuid: order.uuid } });
    await animationFrame();

    expect(paymentLine.payment_status).toBe("pending");
});

test("payment line waiting for the terminal resumes polling when the payment screen opens", async () => {
    const { store, order, paymentLine } = await setupPineLabsPaymentLine();
    paymentLine.setPaymentStatus("waitingCard");
    paymentLine.pine_labs_plutus_transaction_ref = "123";
    // Polling only runs while the router is on the payment screen of this order
    store.router.navigate("PaymentScreen", { orderUuid: order.uuid });
    onRpc("pos.payment.method", "pine_labs_fetch_payment_status", () => ({
        status: "TXN APPROVED",
        plutusTransactionReferenceID: 123,
        data: { "Transaction Date": "01122026", "Transaction Time": "101500" },
    }));

    await mountWithCleanup(PaymentScreen, { props: { orderUuid: order.uuid } });

    await waitUntil(() => paymentLine.payment_status === "done");
    expect(paymentLine.payment_status).toBe("done");
});
