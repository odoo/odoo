# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.http import request
from odoo.tools import OrderedSet
from odoo.tools.date_utils import localized

from odoo.addons.website_sale.const import DELIVERY_ESTIMATE_MARGIN_DAYS
from odoo.addons.website_sale_collect import utils


class DeliveryCarrier(models.Model):
    _inherit = "delivery.carrier"

    delivery_type = fields.Selection(
        selection_add=[("in_store", "Pick up in store")], ondelete={"in_store": "set default"}
    )
    warehouse_ids = fields.Many2many(string="Stores", comodel_name="stock.warehouse")

    def _compute_provider_icon(self):
        super()._compute_provider_icon()
        for carrier in self.filtered(lambda c: c.delivery_type == "in_store"):
            carrier.provider_icon = "/website_sale_collect/static/description/icon.png"

    @api.depends("delivery_type")
    def _compute_support_test_environment(self):
        super()._compute_support_test_environment()
        self.filtered(
            lambda carrier: carrier.delivery_type == "in_store"
        ).support_test_environment = False

    def _compute_support_pickup_locations(self):
        in_store_dms = self.filtered(lambda dm: dm.delivery_type == "in_store")
        super(DeliveryCarrier, self - in_store_dms)._compute_support_pickup_locations()
        in_store_dms.support_pickup_locations = True

    @api.constrains("delivery_type", "is_published", "warehouse_ids")
    def _check_in_store_dm_has_warehouses_when_published(self):
        if any(
            self.filtered(
                lambda dm: (
                    dm.delivery_type == "in_store" and dm.is_published and not dm.warehouse_ids
                )
            )
        ):
            raise ValidationError(
                self.env._("The delivery method must have at least one warehouse to be published.")
            )

    @api.constrains("delivery_type", "company_id", "warehouse_ids")
    def _check_warehouses_have_same_company(self):
        for dm in self:
            if (
                dm.delivery_type == "in_store"
                and dm.company_id
                and any(wh.company_id and dm.company_id != wh.company_id for wh in dm.warehouse_ids)
            ):
                raise ValidationError(
                    self.env._("The delivery method and a warehouse must share the same company")
                )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("delivery_type") == "in_store":
                vals.update(self._get_in_store_default_vals())

                # Set the default warehouses and publish if one is found.
                if "company_id" in vals:
                    company_id = vals.get("company_id")
                else:
                    company_id = (
                        self.env["product.product"].browse(vals.get("product_id")).company_id.id
                        or self.env.company.id
                    )
                warehouses = self.env["stock.warehouse"].search([("company_id", "in", company_id)])
                vals.update({
                    "warehouse_ids": [Command.set(warehouses.ids)],
                    "is_published": bool(warehouses),
                })
        return super().create(vals_list)

    def write(self, vals):
        if vals.get("delivery_type") == "in_store":
            vals.update(self._get_in_store_default_vals())
        return super().write(vals)

    def _get_delivery_estimate_supported_types(self):
        """Override of `website_sale` to support estimates on in-store delivery methods."""
        return [*super()._get_delivery_estimate_supported_types(), "in_store"]

    @staticmethod
    def _get_in_store_default_vals():
        return {
            "integration_level": "rate",
            "allow_cash_on_delivery": False,
            "delivery_calendar_id": False,  # In-store estimates use the hours of the store.
            "country_ids": False,
            "state_ids": False,
            "zip_prefix_ids": False,
        }

    # === BUSINESS METHODS ===#

    def _in_store_get_close_locations(
        self, partner_address, product_id=None, uom_id=None, **kwargs
    ):
        """Get the formatted close pickup locations sorted by distance to the partner address.

        :param res.partner partner_address: The address to use to sort the pickup locations.
        :param str product_id: The product whose product page was used to open the location
                               selector, if any, as a `product.product` id.
        :param int uom_id: The unit of measure to use for the product stock values, if any.
        :return: The sorted and formatted close pickup locations.
        :rtype: list[dict]
        """
        try:
            product_id = product_id and int(product_id)
        except ValueError:
            product = self.env["product.product"]
        else:
            product = self.env["product.product"].browse(product_id)

        partner_address.geo_localize()  # Calculate coordinates.

        pickup_locations = []
        location_countries = set()
        order_sudo = (request and request.cart) or False
        for wh in self.warehouse_ids:
            pickup_location_values = wh._prepare_pickup_location_data()
            if not pickup_location_values:  # Ignore warehouses with badly configured addresses.
                continue

            # Prepare the stock data based on either the product or the order.
            in_store_stock_data = {}
            if product:  # Called from the product page.
                uom = self.env["uom.uom"].browse(uom_id)
                cart_qty = (order_sudo and order_sudo._get_cart_qty(product.id)) or 0
                in_store_stock_data = utils.format_product_stock_values(
                    product, warehouse_id=wh.id, uom=uom, cart_qty=cart_qty, **kwargs
                )
            elif order_sudo:  # Called from the checkout page.
                in_store_stock_data = {"in_stock": order_sudo._is_in_stock(wh.id)}

            location_countries.add(wh.partner_id.country_id)
            # Calculate the distance between the partner address and the warehouse location.
            pickup_location_values.update({
                "additional_data": (
                    {"in_store_stock_data": in_store_stock_data} if in_store_stock_data else {}
                ),
                "distance": self.env["base.geocoder"]._get_distance(
                    partner_address.partner_latitude,
                    partner_address.partner_longitude,
                    wh.partner_id.partner_latitude,
                    wh.partner_id.partner_longitude,
                ),
            })
            pickup_locations.append(pickup_location_values)

        # Prepare the country data for the location selector's selection menu.
        country_values = [
            {
                "label": country.name,
                "value": {
                    "name": country.name,
                    "code": country.code,
                    "image_url": country.image_url,
                },
            }
            for country in location_countries
            if country
        ]

        return {
            "country_data": country_values,
            "pickup_location_data": sorted(pickup_locations, key=lambda k: k["distance"]),
        }

    def _get_calendar_available_days(self, order=None):
        """Override of `website_sale` to deliver according to the opening hours of the store.

        The store is the one that the customer selected, or the store of the delivery method when
        it has only one. A store without opening hours is open every day.

        :param sale.order order: The order to deliver, if any.
        """
        self.ensure_one()
        if self.delivery_type != "in_store":
            return super()._get_calendar_available_days(order=order)

        if order and order.partner_shipping_id.pickup_delivery_method_id == self:
            warehouse = order.warehouse_id
        elif len(self.warehouse_ids) == 1:
            warehouse = self.warehouse_ids
        else:
            return []

        now = fields.Datetime.now()
        if not warehouse.opening_hours:
            return [
                (now.date() + timedelta(days=day)).isoformat()
                for day in range(self.delivery_estimate_max_days + 1)
            ]

        utc_now = localized(now)  # `_work_intervals_batch` requires a timezone
        utc_end = utc_now + timedelta(
            days=self.delivery_estimate_max_days + DELIVERY_ESTIMATE_MARGIN_DAYS
        )
        availabilities = warehouse.opening_hours._work_intervals_batch(utc_now, utc_end)[False]
        return list(
            OrderedSet(availability[0].date().isoformat() for availability in availabilities)
        )

    def in_store_rate_shipment(self, order):
        return self.in_house_rate_shipment(order)

    def _get_pickup_locations(self, country=None, country_code=None, **kwargs):
        """Override of `website_sale` to include the selected country from the location selector.

        :param res.country country: The country of the shipping partner.
        :param str country_code: The country code from the location selector to look up to.
        :return: The close pickup locations data.
        :rtype: res.partner
        """
        if country_code:
            country = self.env["res.country"].search([("code", "=", country_code)], limit=1)
        return super()._get_pickup_locations(country=country, **kwargs)
