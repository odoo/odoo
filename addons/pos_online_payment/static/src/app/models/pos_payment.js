import { PosPayment } from "@point_of_sale/app/models/pos_payment";
import { patch } from "@web/core/utils/patch";

patch(PosPayment.prototype, {
    //@override
    canBeAdjusted() {
        if (this.payment_method_id.type === "online") {
            return false;
        } else {
            return super.canBeAdjusted();
        }
    },
    get isEditLocked() {
        return this.payment_method_id.type === "online" || super.isEditLocked;
    },
    get currency() {
        if (this.payment_method_id.type === "online") {
            return this.config.currency_id;
        }

        return super.currency;
    },
});
