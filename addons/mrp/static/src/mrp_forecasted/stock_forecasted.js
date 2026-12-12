import { StockForecasted } from "@stock/stock_forecasted/stock_forecasted";
import { patch } from "@web/core/utils/patch";

patch(StockForecasted.prototype, {
    getForecastedButtonsProps() {
        return {
            ...super.getForecastedButtonsProps(),
            bomId: this.docs.bom_id,
            variantBomIds: this.docs.variant_bom_ids,
        };
    },
});
