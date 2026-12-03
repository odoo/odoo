# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from odoo.fields import Date
from odoo.http import request

from odoo.addons.website_sale.controllers.product import Product
from odoo.addons.website_sale_collect.models.website import CLICK_AND_COLLECT_SESSION_CACHE_KEY


class WebsiteSaleCollectProduct(Product):
    def _prepare_product_values(self, product, **kwargs):
        """Override of `website_sale` to configure the Click & Collect Availability widget."""
        res = super()._prepare_product_values(product, **kwargs)
        if not res.get("combination_info", {}).get("show_click_and_collect_availability", False):
            # Click & Collect disabled or product doesn't require delivery.
            return res

        in_store_dm_sudo = self.env.website.sudo().in_store_dm_id
        order_sudo = request.cart
        pending_selection = (
            {} if order_sudo else request.session.get(CLICK_AND_COLLECT_SESSION_CACHE_KEY, {})
        )
        selected_location_data = {}
        single_location = len(in_store_dm_sudo.warehouse_ids) == 1
        is_in_store_selected = (
            order_sudo.carrier_id.delivery_type == "in_store"
            or pending_selection.get("type") == "in_store"
        )
        estimated_dates = [
            Date.from_string(date) for date in in_store_dm_sudo._get_delivery_estimate_dates()
        ]

        if is_in_store_selected and order_sudo.partner_shipping_id.pickup_location_data:
            selected_location_data = order_sudo.partner_shipping_id.pickup_location_data
            selected_location_data.update(
                **order_sudo.warehouse_id._prepare_pickup_availability_data(
                    estimated_dates=estimated_dates
                )
            )
        elif pending_selection.get("type") == "in_store":
            pickup_location_data = json.loads(pending_selection["pickup_location_data"])
            warehouse_sudo = (
                self.env["stock.warehouse"].sudo().browse(pickup_location_data.get("id")).exists()
            )
            if warehouse_sudo:
                selected_location_data = pickup_location_data
                selected_location_data.update(
                    **warehouse_sudo._prepare_pickup_availability_data(
                        estimated_dates=estimated_dates
                    )
                )
        elif single_location:
            warehouse_sudo = in_store_dm_sudo.warehouse_ids[0]
            selected_location_data = warehouse_sudo._prepare_pickup_location_data(
                estimated_dates=estimated_dates
            )

        res.update({
            "selected_location_data": selected_location_data,
            "show_select_store_button": not single_location,
            "is_in_store_selected": is_in_store_selected,
            "zip_code": (  # Define the zip code.
                order_sudo.partner_shipping_id.zip
                or selected_location_data.get("zip_code")
                or ""  # String expected for the widget.
            ),
            "country_code": (
                order_sudo.partner_shipping_id.country_id.code
                or selected_location_data.get("country_code")
                or request.geoip.country_code
                or ""
            ),
        })
        return res
