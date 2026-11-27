import { patch } from "@web/core/utils/patch";
import { SelfOrder } from "@pos_self_order/app/services/self_order_service";
import { QFPayError } from "@pos_qfpay/app/qfpay";
import { KioskQFPay } from "@pos_self_order_qfpay/app/kiosk_qfpay";

patch(SelfOrder.prototype, {
    async setup() {
        await super.setup(...arguments);

        const QFPayPaymentMethod = this.models["pos.payment.method"].find(
            (p) => p.use_payment_terminal === "qfpay"
        );

        if (QFPayPaymentMethod) {
            this.qfpay = new KioskQFPay(
                this.env,
                QFPayPaymentMethod,
                this.handleQFPayError.bind(this),
                this.access_token
            );
        }
    },

    handleQFPayError(error, type) {
        this.paymentError = true;
        this.handleErrorNotification(error, type);
    },

    handleErrorNotification(error, type = "danger") {
        let errorMessage = "";
        if (error instanceof QFPayError) {
            errorMessage = `QFPay POS: ${error.message}`;
            this.notification.add(errorMessage, {
                type: type,
            });
        } else {
            super.handleErrorNotification(...arguments);
        }
    },
});
