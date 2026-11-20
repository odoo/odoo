# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime

from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from odoo.addons.base.tests.common import BaseCommon


@tagged('post_install', '-at_install')
class TestAttendanceApprovalBackups(BaseCommon):
    _test_user_groups = ('hr.group_hr_user', 'hr_attendance.group_hr_attendance_user')

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.approver_user = new_test_user(cls.env, login='approver')
        cls.backup_user = new_test_user(cls.env, login='backup')
        cls.stranger_user = new_test_user(cls.env, login='stranger', groups='base.group_user,hr_attendance.group_hr_attendance_officer')
        cls.approver_employee, cls.backup_employee, cls.employee, cls.stranger_employee = cls.env['hr.employee'].create([
            {'name': 'Approver', 'user_id': cls.approver_user.id},
            {'name': 'Backup', 'user_id': cls.backup_user.id},
            {'name': 'Employee', 'attendance_manager_id': cls.approver_user.id},
            {'name': 'Stranger', 'user_id': cls.stranger_user.id},
        ])
        cls.approver_employee.approval_backups = cls.backup_user
        cls.attendance = cls.env['hr.attendance'].create({
            'employee_id': cls.employee.id,
            'check_in': datetime(2026, 11, 2, 8),
            'check_out': datetime(2026, 11, 2, 12),
        })

    def test_approvers_and_backups_get_officer_group(self):
        """Any internal user can be approver or backup: light users become regular ones."""
        light_user = new_test_user(self.env, login='light', groups='base.group_user')
        self.assertEqual(light_user.role, 'light_user')
        self.stranger_employee.attendance_manager_id = light_user
        for user in (self.backup_user, light_user):
            with self.subTest(user=user.login):
                self.assertTrue(user.has_group('hr_attendance.group_hr_attendance_officer'))
                self.assertEqual(user.role, 'regular_user')

    def test_backup_can_manage_attendances(self):
        self.backup_employee.attendance_manager_id = self.approver_user
        backup_attendance = self.env['hr.attendance'].create({
            'employee_id': self.backup_employee.id,
            'check_in': datetime(2026, 11, 2, 8),
            'check_out': datetime(2026, 11, 2, 12),
        })
        self.env.invalidate_all()
        attendance = self.attendance.with_user(self.backup_user)
        self.assertEqual(attendance.search([('id', '=', self.attendance.id)]), self.attendance)
        self.assertTrue(attendance.is_manager)
        attendance.check_out = datetime(2026, 11, 2, 13)
        self.assertEqual(self.attendance.check_out, datetime(2026, 11, 2, 13))
        self.assertFalse(backup_attendance.with_user(self.backup_user).is_manager)
        # an officer who is neither the approver nor its backup
        self.assertFalse(self.attendance.with_user(self.stranger_user).search([('id', '=', self.attendance.id)]))

    def test_removed_backup_loses_access(self):
        self.approver_employee.approval_backups = False
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            self.attendance.with_user(self.backup_user).check_out = datetime(2026, 11, 2, 13)

    def test_officer_group_kept_for_backups(self):
        """A former approver loses the officer group, unless it is the backup of an approver."""
        other_user = new_test_user(self.env, login='other')
        for user in (self.backup_user, other_user):
            self.stranger_employee.attendance_manager_id = user
            self.stranger_employee.attendance_manager_id = self.approver_user
        self.assertTrue(self.backup_user.has_group('hr_attendance.group_hr_attendance_officer'))
        self.assertFalse(other_user.has_group('hr_attendance.group_hr_attendance_officer'))
