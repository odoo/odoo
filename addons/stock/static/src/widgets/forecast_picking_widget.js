import { ForecastWidgetField, forecastWidgetField } from "@stock/widgets/forecast_widget";
import { formatFloat } from "@web/views/fields/formatters";
import { registry } from "@web/core/registry";

export class ForecastPickingWidgetField extends ForecastWidgetField {

    get quantity() {
        return parseFloat(formatFloat(this.props.record.data.quantity, this.options));
    }

    get forecastStatus() {
        if (this.quantity <= 0) return "unavailable";
        if (this.quantity < this.productQty) return "partial";
        if (this.forecastExpectedDate) return this.forecastIsLate ? "late" : "expected";
        return "available";
    }
}

registry.category("fields").add("forecast_picking_widget", {
    ...forecastWidgetField,
    component: ForecastPickingWidgetField,
});
