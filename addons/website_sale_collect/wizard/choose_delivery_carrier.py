import json

from odoo import models

from odoo.addons.website_sale_collect import utils


class ChooseDeliveryCarrier(models.TransientModel):
    _inherit = "choose.delivery.carrier"

    def button_confirm(self):
        """Override of `website_sale_stock` to select a default store if none is selected, and to
        apply the selected store to the quotation, or to reset it when leaving in-store delivery."""
        order = self.order_id
        in_store = self.delivery_type == "in_store"
        if not in_store and order.carrier_id.delivery_type != "in_store":
            return super().button_confirm()

        is_store_selected = self.partner_shipping_id.pickup_delivery_method_id == self.carrier_id
        if in_store and not is_store_selected and (default_store := self._get_default_store()):
            self.set_pickup_location(json.dumps(default_store._prepare_pickup_location_data()))

        fpos_before = order.fiscal_position_id
        res = super().button_confirm()
        if order.state in ("draft", "sent"):  # Confirmed orders keep their warehouse and taxes
            if in_store:
                order.warehouse_id = self.partner_shipping_id.pickup_location_data["id"]
            else:  # No longer in store
                order._compute_warehouse_id()
            order._compute_fiscal_position_id()
            if order.fiscal_position_id != fpos_before:
                order._recompute_taxes()
        return res

    def _get_default_store(self):
        """Return the order's warehouse if it is a store, for a confirmed order. For a quotation,
        return the store closest to the customer, else the first store."""
        order = self.order_id
        # The order company's stores, with an address to pick up from
        stores = self.carrier_id.warehouse_ids.filtered(
            lambda wh: wh.company_id == order.company_id and wh.partner_id
        )
        if order.state not in ("draft", "sent"):  # Only quotations can change their warehouse
            return stores & order.warehouse_id
        if len(stores) <= 1:
            return stores

        customer = self.partner_shipping_id or order.partner_shipping_id
        for partner in customer | stores.partner_id:  # Needed for the distances below
            if not partner._is_geolocalized() and not partner.geo_localization_error:
                partner.geo_localize()
        geolocalized_stores = stores.filtered(lambda wh: wh.partner_id._is_geolocalized())
        if not customer._is_geolocalized() or not geolocalized_stores:
            return stores[0]  # The distances can't be computed
        return min(
            geolocalized_stores,
            key=lambda wh: utils.calculate_partner_distance(customer, wh.partner_id),
        )
