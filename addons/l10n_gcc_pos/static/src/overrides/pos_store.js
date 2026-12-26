import { patch } from "@web/core/utils/patch";
import { PosStore } from "@point_of_sale/app/store/pos_store";
import { roundCurrency } from "@point_of_sale/app/models/utils/currency";

const EXCLUDE_IF_NOT_REGISTERED = ["AE", "OM", "SA"];
const GCC_COUNTRIES = ["SA", "AE", "BH", "OM", "QA", "KW"];

patch(PosStore.prototype, {
    getReceiptHeaderData(order) {
        const country = this.company.country_id?.code;
        const useGCCReport =
            GCC_COUNTRIES.includes(country) &&
            (this.company.vat || !EXCLUDE_IF_NOT_REGISTERED.includes(country));
        const result = {
            ...super.getReceiptHeaderData(...arguments),
            gcc_cashier: order?.getCashierName() || this.get_cashier()?.name,
            show_title: Boolean(order),
            useGCCReport,
        };
        if (country === "OM") {
            // A Simplified Tax Invoice may be issued when the supplies, excluding tax, are below
            // OMR 500 (Decision No. 456/2022, article 146). Refunds keep the Tax Invoice title.
            result.is_simplified =
                Boolean(order) &&
                !order.is_empty() &&
                !order._isRefundOrder() &&
                roundCurrency(order.get_total_without_tax(), this.currency) < 500;
        }
        return result;
    },
});
