# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    total_overtime = fields.Float(groups="hr_attendance.group_hr_attendance_officer,hr.group_hr_user,hr_holidays.group_hr_holidays_user")
