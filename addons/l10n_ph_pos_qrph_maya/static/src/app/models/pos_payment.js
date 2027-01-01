import { PosPayment } from "@point_of_sale/app/models/pos_payment";
import { patch } from "@web/core/utils/patch";

patch(PosPayment.prototype, {
    getQrPopupProps() {
        const base = super.getQrPopupProps();
        const paymentMethod = this.payment_method_id;
        if (
            paymentMethod.payment_method_type !== "bank_qr_code" ||
            paymentMethod.qr_code_method !== "ph_qrph_maya"
        ) {
            return base;
        }
        return {
            ...base,
            order: {
                ...base.order,
                uuid: this.pos_order_id.uuid,
                company_id: this.pos_order_id.company.id,
            },
            paymentAmount: this.amount,
            paymentMethod: {
                ...base.paymentMethod,
                id: paymentMethod.id,
                qr_code_method: paymentMethod.qr_code_method,
            },
        };
    },
});
