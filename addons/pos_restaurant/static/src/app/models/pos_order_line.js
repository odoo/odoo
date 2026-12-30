import { PosOrderline } from "@point_of_sale/app/models/pos_order_line";
import { patch } from "@web/core/utils/patch";

patch(PosOrderline.prototype, {
    setup() {
        super.setup(...arguments);
        this.note = this.note || "";
    },
    //@override
    clone() {
        const orderline = super.clone(...arguments);
        orderline.note = this.note;
        return orderline;
    },
    getDisplayClasses() {
        return {
            ...super.getDisplayClasses(),
            "has-change": this.uiState.hasChange && this.config.module_pos_restaurant,
        };
    },
    canBeMergedWith(orderline) {
        if (this.course_id) {
            if (this.course_id.uuid !== orderline.course_id?.uuid) {
                return false;
            }
        } else if (orderline.course_id?.uuid) {
            // In case of order merge
            return false;
        }
        return super.canBeMergedWith(orderline);
    },
    getCourse() {
        if (!this.config?.module_pos_restaurant || !this.course_id) {
            return super.getCourse();
        }
        return { index: this.course_id.index, name: this.course_id.name };
    },

    get isSplitPaymentLine() {
        return this.product_id.id === this.config.split_payment_product_id?.id;
    },

    isServiceFeeApplicable() {
        return super.isServiceFeeApplicable(...arguments) && !this.isSplitPaymentLine;
    },

    isGlobalDiscountApplicable() {
        return super.isGlobalDiscountApplicable(...arguments) && !this.isSplitPaymentLine;
    },
});
