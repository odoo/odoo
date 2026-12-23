# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _post(self, soft=True):
        # EXTENDS account
        # Lines without analytic distribution create no analytic item, hence are not reinvoiced:
        # give one to those of the expenses whose order was set after the entry was created.
        # sudo: the accountant posting the entry may have no access to the expenses
        expenses_sudo = self.sudo().expense_ids.filtered('sale_order_id')
        if expenses_sudo:
            expenses_sudo._sale_expense_ensure_analytic_distribution()
            lines_sudo = self.sudo().line_ids.filtered(
                lambda line: line.expense_id in expenses_sudo
                and line.display_type == 'product'
                and not line.analytic_distribution
            )
            for line_sudo in lines_sudo:
                line_sudo.analytic_distribution = line_sudo.expense_id.analytic_distribution
        return super()._post(soft=soft)

    def _reverse_moves(self, default_values_list=None, cancel=False):
        # EXTENDS sale
        self.expense_ids._sale_expense_reset_sol_quantities()
        return super()._reverse_moves(default_values_list, cancel)

    def button_draft(self):
        # EXTENDS sale
        self.expense_ids._sale_expense_reset_sol_quantities()
        return super().button_draft()

    def unlink(self):
        # EXTENDS sale
        self.expense_ids._sale_expense_reset_sol_quantities()
        return super().unlink()
