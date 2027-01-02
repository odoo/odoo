# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def _prepare_base_line_for_taxes_computation(self, **kwargs):
        """Override to count free shipping rewards in the order's advantages."""
        self.ensure_one()
        if self.reward_id.sudo().reward_type == "shipping":
            kwargs["special_type"] = "loyalty_discount"
        return super()._prepare_base_line_for_taxes_computation(**kwargs)
