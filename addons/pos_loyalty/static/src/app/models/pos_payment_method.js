import { PosPaymentMethod } from "@point_of_sale/app/models/pos_payment_method";
import { patch } from "@web/core/utils/patch";

patch(PosPaymentMethod.prototype, {
    /**
     * Whether the method spends a gift card or an eWallet, debited when the order is synced.
     * @returns {boolean}
     */
    get isLoyaltyCardPayment() {
        return ["gift_card", "ewallet"].includes(this.type);
    },
});
