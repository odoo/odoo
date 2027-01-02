# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    def _clean_expense_approvers(self):
        """Remove the Expense Approver group of the users of ``self`` who approve nobody anymore."""
        approver_group = self.env.ref('hr_expense.group_hr_expense_approver')
        users = self.filtered(lambda user: approver_group in user.group_ids)
        employees = self.env['hr.employee']
        users -= employees._get_approvers('expense_manager_id', users)
        # keep the group of the approval backups of expense approvers
        users -= employees._get_backups_of_approvers('expense_manager_id', users)
        if users:
            users.write({'group_ids': [Command.unlink(approver_group.id)]})
