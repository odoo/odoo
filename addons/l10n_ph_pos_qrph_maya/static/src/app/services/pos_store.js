import { PosStore } from "@point_of_sale/app/services/pos_store";
import { patch } from "@web/core/utils/patch";

patch(PosStore.prototype, {
    getQRCodeValueContext(payment) {
        const context = super.getQRCodeValueContext(payment);
        if (this.company.country_id?.code !== "PH") {
            return context;
        }
        return {
            ...context,
            l10n_ph_qrph_model: "pos.order",
            l10n_ph_qrph_model_uuid: payment.pos_order_id.uuid,
            l10n_ph_qrph_company_id: this.company.id,
        };
    },
});
