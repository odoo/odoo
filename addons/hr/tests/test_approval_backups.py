# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date

from dateutil.relativedelta import relativedelta

from odoo.fields import Command
from odoo.tests import new_test_user, tagged

from odoo.addons.base.tests.common import BaseCommon


@tagged('post_install', '-at_install')
class TestApprovalBackups(BaseCommon):
    _test_user_groups = ('hr.group_hr_user',)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.approver_user = new_test_user(cls.env, login='approver', name='Approver')
        cls.backup_user = new_test_user(cls.env, login='backup', name='Backup')
        cls.approver_employee = cls.env['hr.employee'].create({
            'name': 'Approver',
            'user_id': cls.approver_user.id,
        })

    def test_search_approval_backups_without_employee_access(self):
        """The access rules of the approved records search the approvers by their backups:
        this must not depend on the access to the employees of the approvers."""
        self.approver_employee.approval_backup_ids = self.backup_user
        stranger = new_test_user(self.env, login='stranger')
        self.env.invalidate_all()
        self.assertFalse(self.env['hr.employee'].with_user(stranger).has_access('read'))
        approvers = self.env['res.users'].with_user(stranger).search([
            ('approval_backup_ids', 'in', self.backup_user.ids),
        ])
        self.assertEqual(approvers, self.approver_user)

    def test_set_own_approval_backups_from_preferences(self):
        self.env.invalidate_all()
        self.approver_user.with_user(self.approver_user).write({
            'approval_backup_ids': [Command.link(self.backup_user.id)],
        })
        self.assertEqual(self.approver_employee.approval_backup_ids, self.backup_user)

    def test_approval_backups_shared_by_versions(self):
        future_version = self.approver_employee.create_version({
            'date_version': date.today() + relativedelta(months=1),
        })
        self.approver_employee.approval_backup_ids = self.backup_user
        self.assertEqual(
            self.approver_employee.with_context(version_id=future_version.id).approval_backup_ids,
            self.backup_user,
        )
