import { ForecastedButtons, forecastedButtonsProps } from "@stock/stock_forecasted/forecasted_buttons";
import { patch } from "@web/core/utils/patch";
import { t } from "@odoo/owl";

Object.assign(forecastedButtonsProps, {
    bomId: t.or([t.number(), t.boolean()]),
    variantBomIds: t.object(),
});

patch(ForecastedButtons.prototype, {
    async _onClickBom(){
        return this.actionPlugin.doAction("mrp.action_report_mrp_bom", {
            additionalContext: {
                active_id: this.bomId,
                active_product_id: this.productId,
                active_model: this.resModel,
                mode: "forecast",
            },
        });
    },

    get bomId() {
        return this.props.variantBomIds[this.productId] || this.props.bomId || Object.values(this.props.variantBomIds)[0];
    },
});
