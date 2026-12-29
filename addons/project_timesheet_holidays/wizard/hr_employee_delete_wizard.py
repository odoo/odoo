# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.fields import Domain


class HrEmployeeDeleteWizard(models.TransientModel):
    _inherit = 'hr.employee.delete.wizard'

    def _get_timesheet_domain(self, employees):
        # The timesheets generated for the public holidays are deleted with the employee
        return super()._get_timesheet_domain(employees) & Domain('global_leave_id', '=', False)
