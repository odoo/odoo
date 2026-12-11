# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class LoyaltyRule(models.Model):
    _inherit = "loyalty.rule"

    def _get_valid_products(self):
        self.ensure_one()
        return self.env["product.product"].search(self._get_valid_product_domain())
