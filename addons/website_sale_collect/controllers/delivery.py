# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.http import request, route

from odoo.addons.website_sale_collect.models.website import CLICK_AND_COLLECT_SESSION_CACHE_KEY
from odoo.addons.website_sale_stock.controllers.location_selector import LocationSelector


class InStoreDelivery(LocationSelector):
    @route()
    def website_sale_get_pickup_locations(self, **kwargs):
        """Override of `website_sale_stock` to set the in-store delivery method on the order to
        retrieve pickup locations when called from the product page. If there is no order, use the
        website's in-store delivery method directly.
        """
        if kwargs.get("product_id"):  # Called from the product page.
            in_store_dm = self.env.website.sudo().in_store_dm_id
            if not in_store_dm:
                return {}
            order_sudo = request.cart
            if (
                order_sudo
                and order_sudo.carrier_id.delivery_type != "in_store"
                # The goods of carts with services used on site are collected where the services
                # are used, see `_has_deliverable_products`.
                and not order_sudo.onsite_address_id
            ):
                if not order_sudo._set_in_store_delivery_line(in_store_dm):
                    return {}
            else:  # No cart to update: get the locations of in-store delivery method directly
                return in_store_dm._get_pickup_locations(**kwargs)
        return super().website_sale_get_pickup_locations(**kwargs)

    @route("/shop/set_click_and_collect_location", type="jsonrpc", auth="public", website=True)
    def shop_set_click_and_collect_location(self, pickup_location_data):
        """Set the pickup location and the in-store delivery method on the current order.

        This route is called from location selector on /product and is distinct from
        /website_sale_stock/set_pickup_location as the latter is only called from the checkout page
        after the delivery method is selected.

        :param str pickup_location_data: The JSON-formatted pickup location data.
        :return: None
        """
        order_sudo = request.cart
        if not order_sudo:
            request.session[CLICK_AND_COLLECT_SESSION_CACHE_KEY] = {
                "type": "in_store",
                "pickup_location_data": pickup_location_data,
            }
            return
        if order_sudo.onsite_address_id:
            # The goods are collected where the services are used, see `_has_deliverable_products`.
            return
        if order_sudo.carrier_id.delivery_type != "in_store":
            in_store_dm = self.env.website.sudo().in_store_dm_id
            if not order_sudo._set_in_store_delivery_line(in_store_dm):
                return
        order_sudo.set_pickup_location(pickup_location_data)

    @route()
    def shop_set_delivery_method(self, dm_id=None, **kwargs):
        """Override of `website_sale` to keep the selection in the session."""
        if not request.cart:
            request.session[CLICK_AND_COLLECT_SESSION_CACHE_KEY] = {
                "type": "delivery",
                "dm_id": int(dm_id),
            }
            return {}
        return super().shop_set_delivery_method(dm_id=dm_id, **kwargs)

    def _get_additional_delivery_context(self):
        """Override of `website_sale` to include the default pickup location data for in-store
        delivery methods with a single warehouse."""
        res = super()._get_additional_delivery_context()
        order_sudo = request.cart
        if self.env.website.sudo().in_store_dm_id:
            res.update(order_sudo._prepare_in_store_default_location_data())
        return res

    @classmethod
    def _get_delivery_methods_express_checkout(cls, order_sudo):
        """Override to exclude `in_store` delivery methods from express checkout delivery
        options."""
        dm_rate_mapping = super()._get_delivery_methods_express_checkout(order_sudo)
        for dm in list(dm_rate_mapping):
            if dm.delivery_type == "in_store":
                del dm_rate_mapping[dm]
        return dm_rate_mapping
