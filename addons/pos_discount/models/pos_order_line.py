# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class PosOrderLine(models.Model):
    _inherit = 'pos.order.line'

    def _is_discount_line(self):
        config = self.order_id.config_id
        return super()._is_discount_line() or bool(
            config.module_pos_discount and self.product_id == config.discount_product_id,
        )
