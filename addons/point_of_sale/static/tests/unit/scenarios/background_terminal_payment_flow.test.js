import { expect, test } from "@odoo/hoot";
import { advanceTime, waitUntil } from "@odoo/hoot-dom";
import { patchWithCleanup } from "@web/../tests/web_test_helpers";
import { getFilledOrder, setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";

definePosModels();

function captureNotifications(store) {
    const notifications = [];
    patchWithCleanup(store.notification, {
        add(message, options) {
            notifications.push({
                message: message.toString(),
                type: options.type,
                buttons: options.buttons.map((button) => button.name),
            });
            return () => {};
        },
    });
    return notifications;
}

// Sends a terminal payment for the whole order, then shows another order while it runs. The
// terminal is the card payment method, known by the server so that the order can be synced.
async function startBackgroundPayment(store) {
    const terminal = store.models["pos.payment.method"].get(2);
    terminal.payment_method_type = "terminal";
    terminal.payment_interface = new PaymentInterface(store, terminal);
    let answer;
    patchWithCleanup(terminal.payment_interface, {
        sendPaymentRequest() {
            return new Promise((resolve) => (answer = resolve));
        },
    });
    const order = await getFilledOrder(store);
    const line = order.addPaymentline(terminal).data;
    const otherOrder = store.addNewOrder();
    store.navigate("ProductScreen", { orderUuid: otherOrder.uuid });
    const request = store.sendPaymentRequest(line);
    const settle = async (isPaymentSuccessful) => {
        answer(isPaymentSuccessful);
        await request;
    };
    return { order, otherOrder, line, paymentInterface: terminal.payment_interface, settle };
}

test("a paid order not on screen is validated in the background", async () => {
    const store = await setupPosEnv();
    const notifications = captureNotifications(store);
    const { order, otherOrder, settle } = await startBackgroundPayment(store);
    expect(order.getTerminalPaymentStatus()).toBe("pending");

    await settle(true);
    expect(order.finalized).toBe(true);
    expect(order.getTerminalPaymentStatus()).toBe("validated");
    expect(store.getOrder()).toBe(otherOrder);
    expect(notifications).toEqual([
        { message: `Order ${order.getName()} paid`, type: "success", buttons: ["Open"] },
    ]);

    store.openOrderFromTerminalPayment(order);
    expect(store.router.currentScreen()).toBe("FeedbackScreen");
    expect(order.getTerminalPaymentStatus()).toBe(false);
});

test("a failed terminal payment reports its reason", async () => {
    const store = await setupPosEnv();
    const notifications = captureNotifications(store);
    const { order, line, paymentInterface, settle } = await startBackgroundPayment(store);

    paymentInterface.showPaymentError("Card declined", { line });
    await settle(false);
    expect(line.payment_status).toBe("retry");
    expect(order.getTerminalPaymentStatus()).toBe("failed");
    expect(notifications).toEqual([
        {
            message: `<div>Payment failed for order ${order.getName()}</div><div class="small text-muted">Card declined</div>`,
            type: "danger",
            buttons: ["Open"],
        },
    ]);
});

test("an unknown payment status waits for the cashier and ignores a late answer", async () => {
    const store = await setupPosEnv();
    const notifications = captureNotifications(store);
    const { order, line, paymentInterface, settle } = await startBackgroundPayment(store);

    line.setPaymentStatus("force_done");
    paymentInterface.showPaymentError("Connection lost", { line });
    await settle(false);
    expect(line.payment_status).toBe("force_done");
    expect(order.getTerminalPaymentStatus()).toBe("unknown");
    expect(notifications).toEqual([
        {
            message: `<div>Payment status unknown for order ${order.getName()}</div><div class="small text-muted">Connection lost</div>`,
            type: "warning",
            buttons: ["Open"],
        },
    ]);

    store.navigate("PaymentScreen", { orderUuid: order.uuid });
    line.forceDone();
    await store.autoValidateOrder({ order });
    await waitUntil(() => order.finalized);

    await paymentInterface.handleLostPaymentResponse(line, false);
    expect(line.payment_status).toBe("done");
    expect(notifications).toHaveLength(1);
});

test("a paid order whose validation needs the cashier is left to validate", async () => {
    const store = await setupPosEnv();
    const notifications = captureNotifications(store);
    const { order, settle } = await startBackgroundPayment(store);
    order.setToInvoice(true);

    await settle(true);
    expect(order.finalized).toBe(false);
    expect(order.getTerminalPaymentStatus()).toBe("paid");
    expect(notifications).toEqual([
        {
            message: `Order ${order.getName()} paid, to validate`,
            type: "warning",
            buttons: ["Open"],
        },
    ]);
});

test("the tab of an order whose receipt is printed fades out", async () => {
    const store = await setupPosEnv();
    store.config.iface_print_auto = true;
    patchWithCleanup(store.ticketPrinter, {
        async printOrderReceipt() {
            return { successful: true };
        },
    });
    const notifications = captureNotifications(store);
    const { order, settle } = await startBackgroundPayment(store);

    await settle(true);
    expect(order.getTerminalPaymentStatus()).toBe("validated");
    expect(notifications).toEqual([
        { message: `Order ${order.getName()} paid`, type: "success", buttons: [] },
    ]);

    await advanceTime(3000);
    expect(order.getTerminalPaymentStatus()).toBe("fading");
    await advanceTime(5000);
    expect(order.getTerminalPaymentStatus()).toBe(false);
});
