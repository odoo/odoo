import { patch } from "@web/core/utils/patch";
import { PosStore } from "@point_of_sale/app/services/pos_store";

patch(PosStore.prototype, {
    async setup() {
        await super.setup(...arguments);
        this.data.connectWebSocket("QFPAY_LATEST_RESPONSE", (data) => {
            const line = this.getQFPayResponseLine(data);
            if (!line) {
                console.warn("QFPay response received for a line that is not in progress.");
                return;
            }
            line.payment_method_id.payment_interface.handleQFPayStatusResponse(data, line);
        });
    },

    // For a refund, the response gives the uuid of the refunded payment
    getQFPayResponseLine(data) {
        const isRefund = data.response.notify_type === "refund";
        return this.models["pos.payment"].find(
            (line) =>
                line.payment_method_id.payment_provider === "qfpay" &&
                line.isProcessing() &&
                (isRefund
                    ? line.pos_order_id.refunded_order_id?.payment_ids.some(
                          (refunded) => refunded.uuid === data.line_uuid
                      )
                    : line.uuid === data.line_uuid)
        );
    },
});
