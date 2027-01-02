import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { patch } from "@web/core/utils/patch";

patch(OrderPaymentValidation.prototype, {
    async shouldHideValidationBehindFeedbackScreen() {
        // The Stripe payment is only captured once the tip is settled: keep the order open on
        // the server meanwhile, so the session can't be closed while the payment is uncaptured
        if (
            this.nextPage.page === "TipScreen" &&
            !this.pos.config.module_pos_restaurant &&
            this.order.adjustableTipLine?.payment_method_id.payment_provider === "stripe"
        ) {
            this.pos.addPendingOrder([this.order.id]);
            await this.pos.syncAllOrders({ orders: [this.order] });
        }
        return super.shouldHideValidationBehindFeedbackScreen(...arguments);
    },
});
