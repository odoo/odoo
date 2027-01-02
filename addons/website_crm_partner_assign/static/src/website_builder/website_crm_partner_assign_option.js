import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { onWillStart, proxy, usePlugin } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { GoogleMapsPlugin } from "@website/services/google_maps_plugin";

export class WebsiteCRMPartnersPageOption extends BaseOptionComponent {
    static id = "website_crm_partners_page_option"
    static template = "website_crm_partner_assign.PartnersPageOption";

    googleMaps = usePlugin(GoogleMapsPlugin);

    setup() {
        super.setup();
        this.state = proxy({
            has_google_maps_api_key: false,
        });

        onWillStart(async () => {
            this.state.has_google_maps_api_key = !!(await this.googleMaps.getGMapsAPIKey(false));
        });
    }
}

registry.category("website-options").add(WebsiteCRMPartnersPageOption.id, WebsiteCRMPartnersPageOption);

