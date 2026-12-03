# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.website_sale.controllers.checkout.checkout import Checkout


class WebsiteSaleCollectCheckout(Checkout):
    def _prepare_checkout_page_values(self, order_sudo, **query_params):
        """Override of `website_sale` to include the unavailable products for the selected pickup
        location and set the pickup location when there is only one warehouse available."""
        res = super()._prepare_checkout_page_values(order_sudo, **query_params)

        if order_sudo.only_services:
            return res

        res.update(order_sudo._prepare_in_store_default_location_data())
        if (
            order_sudo.carrier_id.delivery_type == "in_store"
            and order_sudo.partner_shipping_id.pickup_location_data
        ):
            res["insufficient_stock_data"] = order_sudo._get_insufficient_stock_data(
                order_sudo.partner_shipping_id.pickup_location_data.get("id"), add_alerts=True
            )
        return res
