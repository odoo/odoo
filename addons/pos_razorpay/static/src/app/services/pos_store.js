import { patch } from "@web/core/utils/patch";
import { PosStore } from "@point_of_sale/app/services/pos_store";

patch(PosStore.prototype, {
    async pay() {
        const currentOrder = this.getOrder();
        const refundedOrder = currentOrder?.lines[0]?.refunded_orderline_id?.order_id;
        const razorpayPaymentMethod = currentOrder.config_id.payment_method_ids.find(
            (pm) => pm.payment_provider === "razorpay"
        );
        await super.pay();
        if (razorpayPaymentMethod && refundedOrder) {
            const paymentIds = refundedOrder.payment_ids || [];
            // Add all the available payment lines in the refunded order if the current order amount is the same as the refunded order
            if (Math.abs(currentOrder.totalDue) === refundedOrder.amount_total) {
                paymentIds.forEach((pi) => {
                    if (pi.payment_method_id) {
                        const result = currentOrder.addPaymentline(pi.payment_method_id);
                        if (!result.status) {
                            return;
                        }

                        result.data.setAmount(-pi.amount);
                        result.data.updateRefundPaymentLine(pi);
                    }
                });
            } else {
                // Add available payment lines of refunded order based on conditions.
                // Settle current order terminal based payment lines with refunded order terminal based payment lines
                const razorpayPaymentlines = paymentIds.filter(
                    (pi) => pi.payment_method_id.payment_provider === "razorpay"
                );
                // Terminal refund lines stay pending until sent, out of the remaining due: count
                // what is allocated here instead
                let due = currentOrder.remainingDue;
                razorpayPaymentlines.forEach((pi) => {
                    if (due < 0) {
                        const result = currentOrder.addPaymentline(pi.payment_method_id);
                        if (!result.status) {
                            return false;
                        }

                        const amount = -Math.min(Math.abs(due), pi.amount);
                        result.data.setAmount(amount);
                        result.data.updateRefundPaymentLine(pi);
                        due -= amount;
                    }
                });
                if (due < 0) {
                    paymentIds.forEach((pi) => {
                        if (
                            due < 0 &&
                            pi.payment_method_id &&
                            pi.payment_method_id.payment_provider !== "razorpay"
                        ) {
                            const result = currentOrder.addPaymentline(pi.payment_method_id);
                            if (!result.status) {
                                return;
                            }
                            const amount = -Math.min(Math.abs(due), pi.amount);
                            result.data.setAmount(amount);
                            due -= amount;
                        }
                    });
                }
            }
        }
    },
});
