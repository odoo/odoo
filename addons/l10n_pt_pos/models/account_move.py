from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _l10n_pt_is_paid_at_issue(self):
        # EXTENDS l10n_pt_certification
        # A PoS invoice is posted before its payments are reconciled: its orders tell whether it was paid at
        # the till, or charged to the customer's account.
        if super()._l10n_pt_is_paid_at_issue():
            return True
        # sudo: users confirming invoices may have no access to the PoS orders.
        paid_orders = self.sudo().pos_order_ids.filtered(lambda o: o.state in ('paid', 'done'))
        return bool(paid_orders) and 'pay_later' not in paid_orders.payment_ids.payment_method_id.mapped('type')
