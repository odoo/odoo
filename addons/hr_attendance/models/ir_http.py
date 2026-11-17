# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @api.model
    def lazy_session_info(self):
        """Add the attendance state and settings of the user's employee to the session info
        (``attendance_state``, ``attendance_check_in_ability``, ...), read by the systray."""
        res = super().lazy_session_info()
<<<<<<< 4d597fa2ea7f35c873e0d64052651abde354460d
        if self.env.user and self.env.user.employee_id:
            employee = self.env.user.employee_id
            company = employee.company_id
            res.update({
                'attendance_state': employee.attendance_state,
                'attendance_check_in_ability': employee._has_attendance_check_in_ability(),
                'attendance_device_tracking': company.attendance_device_tracking,
                'attendance_capture_check_in': company.attendance_capture_check_in,
                'attendance_break_management': company.attendance_break_management,
            })
||||||| 777882c881c13dd910b450f0759cd7a4d81e513d
        if self.env.user and self.env.user.employee_id:
            employee = self.env.user.employee_id
            res['attendance_user_data'] = HrAttendance._get_user_attendance_data(employee)
=======
        res['attendance_user_data'] = HrAttendance._get_user_attendance_data(self.env.user.employee_id)
>>>>>>> 6ec66727b86e9db2375287ee68f05c536e7b7042
        return res
