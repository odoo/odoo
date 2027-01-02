# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class PaymentProvider(models.Model):
    _inherit = "payment.provider"

    so_reference_type = fields.Selection(
        string="Communication",
        selection=[("so_name", "Based on Document Reference"), ("partner", "Based on Customer ID")],
        default="so_name",
        help="You can set here the communication type that will appear on sales orders."
        "The communication will be given to the customer when they choose the payment method.",
    )

    @api.model
    def _get_pricelist_for_provider_availability(self, partner_id, *, sale_order_id=None, **kwargs):
        """Override of `account_payment` to use the pricelist of the sales order being paid, if
        any."""
        sale_order = self.env["sale.order"].browse(sale_order_id).exists()
        if sale_order.pricelist_id:
            return sale_order.pricelist_id
        return super()._get_pricelist_for_provider_availability(
            partner_id, sale_order_id=sale_order_id, **kwargs
        )
