import { patch } from "@web/core/utils/patch";
import { formatMonetary } from "@web/views/fields/formatters";
import { ForecastedHeader as Parent } from "@stock/stock_forecasted/forecasted_header";

patch(Parent.prototype, {
    _onClickValuation() {
        return this.action.doAction(
            "stock_account.stock_move_valuation_action",
            this._getActionContext()
        );
    },

    _getActionContext() {
        const { product_variants_ids, multiple_product, product_templates, product_variants, warehouse_ids } = this.props.docs;
        const context = {
            search_default_incoming: 1,
            search_default_remaining: 1,
        };
        const actionContext = { additionalContext: context };
        actionContext.props = {
            dynamicFilters: [
                {
                    description: !multiple_product ? product_variants[0].display_name : product_templates[0].display_name,
                    domain: [
                        ["product_id", "in", product_variants_ids],
                        ["location_dest_id.warehouse_id", "in", warehouse_ids],
                    ],
                },
            ],
        };
        return actionContext;
    },

    get value() {
        const { values_per_warehouse, warehouse_ids, warehouse_currency_ids, currency_id } = this.props.docs;
        const values = Object.values(values_per_warehouse);
        if (warehouse_ids.length === 1) {
            // Single warehouse: original values share the warehouse company currency.
            const value = values.reduce((sum, v) => sum + v.value, 0);
            return formatMonetary(value, { currencyId: warehouse_currency_ids[warehouse_ids[0]] });
        }
        // Several warehouses: only converted values can be summed.
        const value = values.reduce((sum, v) => sum + v.converted_value, 0);
        return formatMonetary(value, { currencyId: currency_id });
    },
});
