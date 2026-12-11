import { PosPayment } from "@point_of_sale/app/models/pos_payment";
import { patch } from "@web/core/utils/patch";

patch(PosPayment.prototype, {
    getQrPopupProps() {
        const base = super.getQrPopupProps();
        return {
            ...base,
            order: {
                ...base.order,
                uuid: this.pos_order_id.uuid,
                company_id: this.pos_order_id.company.id,
            },
            paymentAmount: this.amount,
            paymentMethod: { ...base.paymentMethod, id: this.payment_method_id.id },
        };
    },
});
