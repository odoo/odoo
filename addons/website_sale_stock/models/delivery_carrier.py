# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import UserError


class DeliveryCarrier(models.Model):
    _name = "delivery.carrier"
    _inherit = ["delivery.carrier", "website.published.multi.mixin"]

    support_pickup_locations = fields.Boolean(compute="_compute_support_pickup_locations")

    @api.depends("delivery_type")
    def _compute_support_pickup_locations(self):
        for carrier in self:
            carrier.support_pickup_locations = hasattr(
                carrier, f"{carrier.delivery_type}_use_locations"
            ) and getattr(carrier, f"{carrier.delivery_type}_use_locations")

    def _match_address(self, partner):
        """Use the customer address when matching a generated pickup location."""
        if partner.pickup_delivery_method_id:
            partner = partner.parent_id
        return super()._match_address(partner)

    def _get_distance_origin_partner(self, source):
        """Override of `stock_delivery` to use the company address when the website has no
        warehouse, as website orders then get an arbitrary default warehouse."""
        if (
            source._name == "sale.order"
            and source.website_id
            and not source.website_id.warehouse_id
        ):
            return source.company_id.partner_id
        return super()._get_distance_origin_partner(source)

    def _get_pickup_locations(self, zip_code=None, country=None, **kwargs):
        """Return the pickup locations of the delivery method close to a given zip code.

        Use provided `zip_code` and `country` or the order's delivery address to determine the zip
        code and the country to use.

        Note: self.ensure_one()

        :param int zip_code: The zip code to look up to, optional.
        :param res.country country: The country to look up to, required if `zip_code` is provided.
        :return: The close pickup locations' data.
        :rtype: dict
        """
        self.ensure_one()
        partner_address = self.env["res.partner"]
        if country:
            partner_address = self.env["res.partner"].new({
                "active": False,
                "country_id": country.id,
                "zip": zip_code,
            })
        try:
            error = {
                "error": self.env._("No pick-up points are available for this delivery address.")
            }
            function_name = f"_{self.delivery_type}_get_close_locations"
            if not hasattr(self, function_name):
                return error
            pickup_locations = getattr(self, function_name)(partner_address, **kwargs)
            if not pickup_locations:
                return error
            return {"pickup_locations": pickup_locations}
        except UserError as e:
            return {"error": str(e)}
