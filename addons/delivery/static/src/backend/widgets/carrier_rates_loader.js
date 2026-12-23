import { Component, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/**
 * "Get all rates" button of the delivery method wizard, set on its `rate_ids` field.
 *
 * It computes the rate of each available carrier in parallel, since some of them call a
 * third-party service, then reloads the wizard to show the cached rates.
 */
export class CarrierRatesLoader extends Component {
    static template = "delivery.CarrierRatesLoader";
    props = useProps(standardFieldProps);

    setup() {
        this.orm = useService("orm");
    }

    async loadRates() {
        const { record } = this.props;
        // The rates are computed for the saved weight
        if (!(await record.save())) {
            return;
        }

        await record.update({ is_loading_prices: true });
        try {
            await Promise.all(
                record.data.available_carrier_ids.currentIds.map((carrierId) =>
                    this.orm.call(record.resModel, "load_carrier_rate", [record.resId, carrierId])
                )
            );
        } finally {
            await record.load();
        }
    }
}

registry.category("fields").add("delivery_carrier_rates_loader", {
    component: CarrierRatesLoader,
    supportedTypes: ["one2many"],
    // Read by the delivery_carrier_rate_many2one widget of carrier_id
    relatedFields: [
        { name: "carrier_id", type: "many2one" },
        { name: "weight", type: "float" },
        { name: "display_price", type: "monetary" },
        { name: "no_rate", type: "boolean" },
        { name: "error_message", type: "text" },
    ],
});
