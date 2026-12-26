import { StockForecasted } from "@stock/stock_forecasted/stock_forecasted";
import { patch } from "@web/core/utils/patch";

patch(StockForecasted.prototype, {
    _getFilteredDocs() {
        const docs = super._getFilteredDocs();
        const warehouse = this.warehouseId;
        const variant = this.variantId;
        if (!docs.is_stock_manager || (!variant && !warehouse)) {
            return docs;
        }
        return {
            ...docs,
            values_per_warehouse: Object.fromEntries(
                Object.entries(docs.values_per_warehouse).filter(([key]) => {
                    const [productId, warehouseId] = key.split("_").map(Number);
                    return (
                        (!variant || productId === variant) &&
                        (!warehouse || warehouseId === warehouse)
                    );
                })
            ),
        };
    },
});
