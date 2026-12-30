/** @odoo-module **/

import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";
import { Stripe } from "@pos_self_order_stripe/app/stripe";
import * as Utils from "@pos_self_order/../tests/helpers/utils";
import * as CartPage from "@pos_self_order/../tests/helpers/cart_page";
import * as ProductPage from "@pos_self_order/../tests/helpers/product_page";

const paymentIntent = { id: "pi_test" };
let bus = null;
let capturedOrder = null;

patch(Stripe.prototype, {
    createTerminal() {
        this.terminal = {
            getConnectionStatus: () => "connected",
            collectPaymentMethod: async () => ({ paymentIntent }),
            processPayment: async () => ({ paymentIntent }),
        };
    },
    async capturePayment(paymentIntentId, order) {
        await super.capturePayment(...arguments);
        bus = this.env.services.self_order_bus_service;
        capturedOrder = order;
        document.body.classList.add("payment-captured");
    },
});

function notifyPayment(paymentResult, idOffset = 0) {
    return {
        content: `Receive the payment result '${paymentResult}'`,
        trigger: ".payment-captured .payment-state-container",
        run: () =>
            bus.dispatch({
                type: "PAYMENT_STATUS",
                payload: { payment_result: paymentResult, order_id: capturedOrder.id + idOffset },
            }),
    };
}

registry.category("web_tour.tours").add("self_order_kiosk_stripe_payment", {
    test: true,
    steps: () => [
        Utils.clickBtn("Order Now"),
        ProductPage.clickProduct("Coca-Cola"),
        Utils.clickBtn("Order"),
        CartPage.checkProduct("Coca-Cola", "2.53", "1"),
        Utils.clickBtn("Pay"),
        {
            content: "The unpaid order can still be edited and sent as a new one",
            trigger: ".payment-captured .payment-state-container",
            run: () => {
                if (bus.selfOrder.currentOrder.isAlreadySent) {
                    throw new Error("The unpaid order should not be considered as already sent");
                }
            },
        },
        notifyPayment("fail", 1),
        notifyPayment("Success", 1),
        {
            content: "The payment of another order is ignored",
            trigger: ".payment-state-container",
            run: () => {
                if (document.body.innerText.includes("Retry")) {
                    throw new Error("The failed payment of another order should be ignored");
                }
            },
        },
        notifyPayment("Success"),
        {
            content: "The order is confirmed",
            trigger: "h1:contains('preparing your order')",
            run: () => {},
        },
        Utils.clickBtn("Close"),
        Utils.checkIsNoBtn("My Order"),
    ],
});
