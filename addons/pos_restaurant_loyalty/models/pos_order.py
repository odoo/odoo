from odoo import models


class PosOrder(models.Model):
    _inherit = 'pos.order'

    def _counts_for_refund_reversal(self, line):
        return not line._is_split_payment_line() and super()._counts_for_refund_reversal(line)
