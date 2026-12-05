import { PosStore } from "@point_of_sale/app/services/pos_store";
import { patch } from "@web/core/utils/patch";

patch(PosStore.prototype, {
    getQRCodeValueContext(payment) {
        // Tell the server which order the code is minted for, so that the payment it opens on Maya
        // can be tied back to the order when the cashier confirms it.
        return {
            ...super.getQRCodeValueContext(payment),
            l10n_ph_qrph_model: "pos.order",
            l10n_ph_qrph_model_uuid: payment.pos_order_id.uuid,
            l10n_ph_qrph_company_id: this.company.id,
        };
    },
});
