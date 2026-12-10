import { FloatField, floatField } from "@web/views/fields/float/float_field";
import { formatDate } from "@web/core/l10n/dates";
import { formatFloat } from "@web/views/fields/formatters";
import { registry } from "@web/core/registry";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";
import { onWillStart, usePlugin } from "@odoo/owl";
import { ORM } from "@web/core/orm_plugin";

export class ForecastWidgetField extends FloatField {
    static template = "stock.ForecastWidget";
    setup() {
        this.actionPlugin = usePlugin(ActionPlugin);
        this.orm = usePlugin(ORM);

        const digits = this.props.record.fields.forecast_availability.digits;
        this.options = { digits, thousandsSep: "", decimalPoint: "." };

        onWillStart(async () => {
            const rootContext = this.env.model.root.context;
            if (
                rootContext.onReloadForecastProduct &&
                rootContext.onReloadForecastProduct === this.props.record.data.product_id.id
            ) {
                this._openReport();
            }
        });
    }

    get forecastExpectedDate() {
        return formatDate(
            this.props.record.data.forecast_expected_date,
            this.props.record.fields.forecast_expected_date
        );
    }

    get forecastIsLate() {
        const data = this.props.record.data;
        return (
            data.forecast_expected_date &&
            data.date_deadline &&
            data.forecast_expected_date > data.date_deadline
        );
    }

    get forecastAvailability() {
        return parseFloat(formatFloat(this.props.record.data.forecast_availability, this.options));
    }

    get productQty() {
        return parseFloat(formatFloat(this.props.record.data.product_qty, this.options));
    }


    get forecastStatus() {
        if (this.forecastAvailability <= 0) return "unavailable";
        if (this.forecastExpectedDate) return this.forecastIsLate ? "late" : "expected";
        return "available";
    }

    //--------------------------------------------------------------------------
    // Handlers
    //--------------------------------------------------------------------------

    /**
     * Opens the Forecast Report for the `stock.move` product.
     */
    async _openReport(ev) {
        ev?.preventDefault();
        ev?.stopPropagation();
        if (!this.props.record.data.is_storable) {
            return;
        }
        if (!this.props.record.resId) {
            await this.env.model.root.save();
            this.env.config.setDisplayName(this.env.model.root.data.display_name);
            this.env.model.root.context.onReloadForecastProduct =
                this.props.record.data.product_id.id;
            return;
        }
        const action = await this.orm.call("stock.move", "action_product_forecast_report", [
            this.props.record.resId,
        ]);
        this.actionPlugin.doAction(action);
    }

    get decoration() {
        switch (this.forecastStatus) {
            case "available": return "text-bg-success";
            case "partial":   return "text-bg-warning";
            case "expected":  return "text-bg-warning";
            case "late":      return "text-bg-danger";
            default:          return "text-bg-danger";
        }
    }
}

export const forecastWidgetField = {
    ...floatField,
    component: ForecastWidgetField,
};

registry.category("fields").add("forecast_widget", forecastWidgetField);
