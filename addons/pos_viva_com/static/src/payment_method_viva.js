import { PaymentMethodViva } from "@pos_payment_method_viva_com/payment_method_viva";
import { patch } from "@web/core/utils/patch";

patch(PaymentMethodViva.prototype, {
    startListening(transactionId) {
        super.startListening(...arguments);
        if (transactionId.startsWith("app2app")) {
            this.getTransactionStatus(transactionId);
        }
    },
});
