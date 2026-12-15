import { patch } from "@web/core/utils/patch";
import { TaxTotalsComponent } from "@account/components/tax_totals/tax_totals";

patch(TaxTotalsComponent.prototype, {
    get cashRoundingFieldName() {
        if (this.props.record.resModel === "sale.order") {
            return "cash_rounding_id";
        }
        return super.cashRoundingFieldName;
    },

    get showCashRounding() {
        if (this.props.record.resModel === "sale.order") {
            // The rounding method can only be changed on quotations
            const state = this.props.record.data.state;
            return this.hasCashRoundingAccess && ["draft", "sent"].includes(state);
        }
        return super.showCashRounding;
    },
});
