import { patch } from "@web/core/utils/patch";
import { PosStore } from "@point_of_sale/app/store/pos_store";
import { roundCurrency } from "@point_of_sale/app/models/utils/currency";

patch(PosStore.prototype, {
    getReceiptHeaderData(order) {
        const result = super.getReceiptHeaderData(...arguments);
        if (order && this.company.country_id?.code === "OM" && this.company.vat) {
            result.l10n_om_show_title = true;
            // Simplified Tax Invoice below OMR 500 excluding tax (Decision 456/2022, art. 146)
            result.l10n_om_is_simplified =
                !order._isRefundOrder() &&
                roundCurrency(order.get_total_without_tax(), this.currency) < 500;
        }
        return result;
    },
});
