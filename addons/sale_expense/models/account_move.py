# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _reverse_moves(self, default_values_list=None, cancel=False):
        # EXTENDS sale
        self.expense_ids._sale_expense_reset_sol_quantities()
        return super()._reverse_moves(default_values_list, cancel)

    def button_draft(self):
        # EXTENDS sale
        self.expense_ids._sale_expense_reset_sol_quantities()
        return super().button_draft()

    def _post(self, soft=True):
        # EXTENDS sale
        posted = super()._post(soft)
        posted.expense_ids.filtered(
            lambda e: e.has_existing_bill and e.payment_mode == 'company_account' and e.sale_order_id and not e.sale_order_line_id
        )._create_reinvoice_sale_order_line()
        return posted

    def unlink(self):
        # EXTENDS sale
        self.expense_ids._sale_expense_reset_sol_quantities()
        return super().unlink()
