# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models
from odoo.exceptions import UserError


class HrExpenseRefuseWizard(models.TransientModel):
    """ Wizard to specify reason on expense refusal """

    _name = 'hr.expense.refuse.wizard'
    _description = "Expense Refuse Reason Wizard"

    reason = fields.Char(string='Reason', required=True)
    expense_ids = fields.Many2many(comodel_name='hr.expense')

    def action_refuse(self):
        if any(expense.state not in ['submitted', 'approved'] for expense in self.expense_ids):
            raise UserError(self.env._('All expenses must have the status "Submitted" or "Approved" to perform this action.'))
        self.expense_ids._do_refuse(self.reason)
        return {'type': 'ir.actions.act_window_close'}
