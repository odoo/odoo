from odoo import models


class LoyaltyRule(models.Model):
    _inherit = 'loyalty.rule'

    def _counts_for_points(self, line):
        split_payment_product = line.order_id.config_id.split_payment_product_id
        return line.product_id != split_payment_product and super()._counts_for_points(line)
