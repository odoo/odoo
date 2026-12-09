from datetime import date, datetime

from odoo.exceptions import AccessError
from odoo.tests import common, tagged, new_test_user


@tagged('access_rights', 'post_install', '-at_install')
class TestHrAttendanceAccessRights(common.TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.attendance_officer_user = new_test_user(
            cls.env,
            login='attendance_officer',
            groups='hr_attendance.group_hr_attendance_officer',
        )
        cls.attendance_officer = cls.env['hr.employee'].create({
            'name': 'Attendance Officer Employee',
            'user_id': cls.attendance_officer_user.id,
        })

    def test_attendance_officer_cannot_self_edit(self):
        with self.assertRaises(AccessError):
            self.env['hr.attendance'].with_user(self.attendance_officer_user).create({
                'employee_id': self.attendance_officer.id,
                'check_in': datetime(2025, 1, 1, 8, 0, 0),
                'check_out': datetime(2025, 1, 1, 17, 0, 0),
            })

    def test_attendance_manager_ruleset_versions_count(self):
        attendance_manager_user = new_test_user(
            self.env,
            login='attendance_manager',
            groups='hr_attendance.group_hr_attendance_manager',
        )
        ruleset = self.env['hr.attendance.overtime.ruleset'].create({'name': 'Test Ruleset'})
        self.env['hr.employee'].create({
            'name': 'Ruleset Employee',
            'ruleset_id': ruleset.id,
            'contract_date_start': date(2025, 1, 1),
        })
        ruleset = ruleset.with_user(attendance_manager_user)
        self.assertEqual(ruleset.versions_count, 1)
