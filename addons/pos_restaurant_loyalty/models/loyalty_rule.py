from odoo import models


class LoyaltyRule(models.Model):
    _inherit = 'loyalty.rule'

    def _counts_for_points(self, line):
        return not line._is_split_payment_line() and super()._counts_for_points(line)
