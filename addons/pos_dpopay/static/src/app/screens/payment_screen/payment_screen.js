import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { patch } from "@web/core/utils/patch";
import { onMounted } from "@odoo/owl";

patch(PaymentScreen.prototype, {
    setup() {
        super.setup(...arguments);
        onMounted(async () => {
            const waitingPaymentLine = this.currentOrder.payment_ids.find(
                (paymentLine) =>
                    paymentLine.payment_method_id.use_payment_terminal === "dpopay" &&
                    ["waiting", "waitingCard", "waitingCancel"].includes(
                        paymentLine.getPaymentStatus()
                    )
            );
            if (waitingPaymentLine) {
                waitingPaymentLine.setPaymentStatus("waitingCard");
                const paymentStatus =
                    await waitingPaymentLine.payment_method_id.payment_terminal._waitForPaymentToConfirm(
                        waitingPaymentLine
                    );
                if (
                    paymentStatus &&
                    (paymentStatus === true ||
                        paymentStatus.success ||
                        paymentStatus.resultCode === "00")
                ) {
                    waitingPaymentLine.setPaymentStatus("done");
                    this.pos.paymentTerminalInProgress = false;
                } else if (paymentStatus?.inProgress) {
                    waitingPaymentLine.setPaymentStatus("waitingCard");
                } else {
                    waitingPaymentLine.setPaymentStatus("retry");
                    this.pos.paymentTerminalInProgress = false;
                }
            }
        });
    },
});
