# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class PosOrderLine(models.Model):
    _inherit = 'pos.order.line'

    def _get_taxes_before_fiscal_position(self):
        if self.product_id == self.order_id.config_id.discount_product_id:
            return None
        return super()._get_taxes_before_fiscal_position()
