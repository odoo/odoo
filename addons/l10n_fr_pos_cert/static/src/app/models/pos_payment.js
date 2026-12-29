import { PosPayment } from "@point_of_sale/app/models/pos_payment";
import { FRENCH_COUNTRIES } from "@l10n_fr_pos_cert/app/services/pos";
import { patch } from "@web/core/utils/patch";

patch(PosPayment.prototype, {
    canBeAdjusted() {
        // According to the French law, a paid order cannot be modified to add a tip
        return FRENCH_COUNTRIES.includes(this.pos_order_id.company.country_id?.code)
            ? false
            : super.canBeAdjusted();
    },
});
