import json

from odoo import models

from odoo.addons.website_sale_collect import utils


class ChooseDeliveryCarrier(models.TransientModel):
    _inherit = "choose.delivery.carrier"

    def button_confirm(self):
        """Override of `website_sale_stock` to select the store closest to the customer, or the
        first store if the customer's address cannot be geolocalized."""
        if (
            self.delivery_type == "in_store"
            and self.carrier_id.warehouse_ids
            and self.partner_shipping_id.pickup_delivery_method_id != self.carrier_id
        ):
            partner = self.partner_shipping_id
            if not partner._is_geolocalized() and not partner.geo_localization_error:
                partner.geo_localize()
            locations = {  # Also geolocalizes the stores, needed for the distances below
                wh: wh._prepare_pickup_location_data() for wh in self.carrier_id.warehouse_ids
            }
            warehouse = self.carrier_id.warehouse_ids[0]
            if partner._is_geolocalized():
                warehouse = min(
                    locations,
                    key=lambda wh: utils.calculate_partner_distance(partner, wh.partner_id),
                )
            self.set_pickup_location(json.dumps(locations[warehouse]))
        return super().button_confirm()
