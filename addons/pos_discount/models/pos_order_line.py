# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class PosOrderLine(models.Model):
    _inherit = 'pos.order.line'

    def _filter_remapped_on_fiscal_position_change(self):
        # Discount lines are built from the taxes of the other lines by the PoS
        lines = self.filtered(lambda line: line.product_id != line.order_id.config_id.discount_product_id)
        return super(PosOrderLine, lines)._filter_remapped_on_fiscal_position_change()
