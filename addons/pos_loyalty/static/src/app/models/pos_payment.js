import { PosPayment } from "@point_of_sale/app/models/pos_payment";
import { patch } from "@web/core/utils/patch";

patch(PosPayment.prototype, {
    get displayName() {
        const card = this.loyalty_card_id;
        return card ? `${super.displayName} (${card.code})` : super.displayName;
    },
    /**
     * The card is debited of the payment amount once, when the order is synced: a tip added
     * after the payment would not be debited.
     */
    canBeAdjusted() {
        return !this.payment_method_id.isLoyaltyCardPayment && super.canBeAdjusted(...arguments);
    },
});
