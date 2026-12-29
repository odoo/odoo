from odoo import api, models


class AccountAnalyticAccount(models.Model):
    _inherit = 'account.analytic.account'

    @api.ondelete(at_uninstall=False)
    def _unlink_disable_timesheets(self):
        # sudo: the user deleting the account may not have write access on its projects
        projects = self.env['project.project'].sudo().with_context(active_test=False).search([
            ('account_id', 'in', self.ids),
            ('allow_timesheets', '=', True),
        ])
        if projects:
            return lambda: projects.write({'allow_timesheets': False})
        return None
