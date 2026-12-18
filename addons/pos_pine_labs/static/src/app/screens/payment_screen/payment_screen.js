import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { patch } from "@web/core/utils/patch";
import { onMounted } from "@odoo/owl";

patch(PaymentScreen.prototype, {
    setup() {
        super.setup(...arguments);
        onMounted(async () => {
            const waitingPaymentLine = this.currentOrder.payment_ids.find(
                (paymentLine) =>
                    paymentLine.payment_method_id.payment_provider === "pine_labs" &&
                    paymentLine.isProcessing() &&
                    !paymentLine.payment_method_id.payment_interface.isPolling
            );
            if (waitingPaymentLine) {
                waitingPaymentLine.setPaymentStatus("waitingCard");
                const payment_status =
                    await waitingPaymentLine.payment_method_id.payment_interface._waitForPaymentToConfirm();
                if (payment_status?.status === "TXN APPROVED") {
                    waitingPaymentLine.setPaymentStatus("done");
                } else if (payment_status?.status === "TXN UPLOADED") {
                    waitingPaymentLine.setPaymentStatus("waitingCard");
                } else if (waitingPaymentLine.getPaymentStatus() !== "force_done") {
                    waitingPaymentLine.setPaymentStatus("retry");
                }
            }
        });
    },
});
