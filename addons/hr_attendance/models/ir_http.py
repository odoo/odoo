# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @api.model
    def lazy_session_info(self):
        """Add the attendance state and settings of the user's employee to the session info
        (``attendance_state``, ``attendance_check_in_ability``, ...), read by the systray."""
        res = super().lazy_session_info()
        employee = self.env.user.employee_id
        if employee or not employee.search_count([], limit=1):
            company = employee.company_id or self.env.company
            res.update({
                'attendance_based': employee.work_entry_source == 'attendance',
                'attendance_state': employee.attendance_state,
                'attendance_check_in_ability': employee._has_attendance_check_in_ability() if employee else company.attendance_from_systray,
                'attendance_device_tracking': company.attendance_device_tracking,
                'attendance_capture_check_in': company.attendance_capture_check_in,
                'attendance_break_management': company.attendance_break_management,
            })
        return res
