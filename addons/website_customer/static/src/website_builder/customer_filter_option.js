import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { onWillStart, usePlugin } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { GoogleMapsPlugin } from "@website/services/google_maps_plugin";

export class CustomerFilterOption extends BaseOptionComponent {
    static id = "customer_filter_option";
    static template = "website_customer.CustomerFilterOption";

    googleMaps = usePlugin(GoogleMapsPlugin);

    setup() {
        super.setup();
        onWillStart(async () => {
            this.hasGoogleMapsApiKey = !!(await this.googleMaps.getGMapsAPIKey());
        });
    }
}

registry.category("website-options").add(CustomerFilterOption.id, CustomerFilterOption);
