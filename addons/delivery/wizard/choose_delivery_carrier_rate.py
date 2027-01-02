# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class ChooseDeliveryCarrierRate(models.TransientModel):
    _name = "choose.delivery.carrier.rate"
    _description = "Delivery Method Rate"
    _order = "carrier_id"
    _rec_name = "carrier_id"

    wizard_id = fields.Many2one(
        comodel_name="choose.delivery.carrier", ondelete="cascade", required=True
    )
    carrier_id = fields.Many2one(
        string="Delivery Method", comodel_name="delivery.carrier", ondelete="cascade", required=True
    )
    delivery_type = fields.Selection(related="carrier_id.delivery_type")
    currency_id = fields.Many2one(comodel_name="res.currency", related="wizard_id.currency_id")
    weight = fields.Float(help="The order weight the rate was computed for.")
    delivery_price = fields.Float()
    display_price = fields.Monetary(string="Cost", currency_field="currency_id")
    delivery_message = fields.Text()
    no_rate = fields.Boolean()
    error_message = fields.Text(string="Error")

    _unique_carrier = models.Constraint(
        "UNIQUE(wizard_id, carrier_id)", "A delivery method can only have one rate per wizard."
    )

    def _fetch(self):
        """Fetch the rate of the carrier for the current weight of the wizard and cache it."""
        for rate in self:
            rate.write({
                # Reset the values of the previous weight, an error comes without them
                "delivery_price": 0.0,
                "display_price": 0.0,
                "delivery_message": False,
                "no_rate": False,
                "error_message": False,
                **rate.wizard_id._get_carrier_delivery_rate(rate.carrier_id),
                "weight": rate.wizard_id.total_weight,
            })

    def _get_delivery_vals(self):
        """Return the rate in the format of `choose.delivery.carrier._get_carrier_delivery_rate`."""
        self.ensure_one()
        if self.error_message:
            return {"error_message": self.error_message}
        return {
            "delivery_message": self.delivery_message,
            "delivery_price": self.delivery_price,
            "display_price": self.display_price,
            "no_rate": self.no_rate,
        }
