# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.tools import format_list
from odoo.tools.translate import _


class AccountAnalyticAccount(models.Model):
    _inherit = 'account.analytic.account'

    def _get_project_account_removal_warning(self, projects):
        if projects.filtered('allow_timesheets'):
            return _(
                "Moving the analytic account(s) to another plan will prevent timesheet entries "
                "and exclude the related costs and revenues from profitability on the following project(s): %(projects)s.",
                projects=format_list(self.env, projects.mapped('display_name')),
            )
        return super()._get_project_account_removal_warning(projects)
