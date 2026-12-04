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
        const { product_variants_ids, multiple_product, product_templates } = this.props.docs;
        const context = {
            search_default_incoming: 1,
            search_default_remaining: 1,
            warehouse_id: this.action.currentController.action.context.warehouse_id,
        };
        const actionContext = { additionalContext: context };
        if (!multiple_product) {
            context.search_default_product_id = product_variants_ids[0];
        } else {
            actionContext.props = {
                dynamicFilters: [
                    {
                        description: product_templates[0].display_name,
                        domain: [["product_id", "in", product_variants_ids]],
                    },
                ],
            };
        }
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
