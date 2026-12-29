# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _get_cart_totals_data(self) -> dict:
        """Override to only show the total, taxes included, to Brazilian companies."""
        cart_totals = super()._get_cart_totals_data()
        if self.company_id.country_code == "BR":
            cart_totals["show_untaxed_amount"] = False
            cart_totals["show_tax_lines"] = False
        return cart_totals
