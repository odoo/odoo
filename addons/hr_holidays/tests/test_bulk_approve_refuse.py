# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date
from dateutil.relativedelta import relativedelta

from odoo.tests import tagged
from odoo.tools import date_utils, mute_logger

from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon


@tagged('post_install', '-at_install', 'bulk_approve_refuse')
class TestBulkApproveRefuse(TestHrHolidaysCommon):
    """Approve/Refuse on a mixed selection: skip what is done or not allowed, warn about the rest."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.work_entry_type = cls.env['hr.work.entry.type'].create({
            'name': 'Bulk Validation',
            'code': 'BULKVAL',
            'leave_validation_type': 'manager',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        # Employees whose time off approver is the responsible user, resp. somebody else
        cls.employee_emp.leave_manager_id = cls.user_responsible
        cls.employee_hruser.leave_manager_id = cls.user_hrmanager
        cls.env['hr.leave.mandatory.day'].search([]).unlink()
        cls.first_day = date_utils.start_of(date.today() + relativedelta(days=60), 'week')
        cls.next_offset = 0

    @classmethod
    def _create_leave(cls, employee=None, state='confirm'):
        employee = employee or cls.employee_emp
        day = cls.first_day + relativedelta(days=cls.next_offset)
        cls.next_offset += 7
        leave = cls.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Bulk test',
            'employee_id': employee.id,
            'work_entry_type_id': cls.work_entry_type.id,
            'request_date_from': day,
            'request_date_to': day,
        })
        # The superuser has no employee: process as an officer, so that the approver is recorded
        if state == 'validate':
            leave.with_user(cls.user_hruser).action_approve()
        elif state == 'refuse':
            leave.with_user(cls.user_hruser).action_refuse()
        return leave

    def _assert_warning(self, result, message):
        self.assertEqual(result['type'], 'ir.actions.client')
        self.assertEqual(result['tag'], 'display_notification')
        self.assertEqual(result['params']['type'], 'warning')
        self.assertFalse(result['params']['sticky'])
        self.assertEqual(result['params']['message'], message)

    def _assert_no_warning(self, result):
        self.assertFalse(isinstance(result, dict) and result.get('tag') == 'display_notification')

    # ------------------------------------------------------------------
    # Approve
    # ------------------------------------------------------------------

    @mute_logger('odoo.addons.base.models.ir_access', 'odoo.models', 'odoo.addons.mail.models.mail_mail')
    def test_approve_skips_already_validated(self):
        """A validated request is neither re-processed nor counted."""
        to_approve = self._create_leave()
        done = self._create_leave(state='validate')
        approver = done.first_approver_id
        message_count = len(done.message_ids)
        self.assertTrue(approver)

        result = (to_approve | done).with_user(self.user_hrmanager).action_approve()

        self.assertEqual(to_approve.state, 'validate')
        self.assertEqual(done.state, 'validate')
        self.assertEqual(done.first_approver_id, approver, "The approver must not be overwritten")
        self.assertEqual(len(done.message_ids), message_count, "No new message for a validated request")
        self._assert_no_warning(result)

    @mute_logger('odoo.addons.base.models.ir_access', 'odoo.models', 'odoo.addons.mail.models.mail_mail')
    def test_approve_not_allowed_is_skipped_with_warning(self):
        """Without the rights, requests are left untouched and counted in the warning."""
        leaves = self._create_leave() | self._create_leave()
        done = self._create_leave(state='validate')

        result = (leaves | done).with_user(self.user_employee).action_approve()

        self.assertEqual(leaves.mapped('state'), ['confirm', 'confirm'])
        self.assertEqual(done.state, 'validate')
        self._assert_warning(result, "2 request(s) could not be approved.")

    @mute_logger('odoo.addons.base.models.ir_access', 'odoo.models', 'odoo.addons.mail.models.mail_mail')
    def test_approve_mixed_selection(self):
        """Only the allowed requests of a mixed selection are processed."""
        mine = self._create_leave(self.employee_emp)
        other = self._create_leave(self.employee_hruser)

        result = (mine | other).with_user(self.user_responsible).action_approve()

        self.assertEqual(mine.state, 'validate')
        self.assertEqual(other.state, 'confirm')
        self._assert_warning(result, "1 request(s) could not be approved.")

    @mute_logger('odoo.addons.base.models.ir_access', 'odoo.models', 'odoo.addons.mail.models.mail_mail')
    def test_approve_all_allowed_has_no_warning(self):
        leaves = self._create_leave() | self._create_leave()
        result = leaves.with_user(self.user_hrmanager).action_approve()
        self.assertEqual(leaves.mapped('state'), ['validate', 'validate'])
        self._assert_no_warning(result)

    # ------------------------------------------------------------------
    # Refuse
    # ------------------------------------------------------------------

    @mute_logger('odoo.addons.base.models.ir_access', 'odoo.models', 'odoo.addons.mail.models.mail_mail')
    def test_refuse_skips_already_refused(self):
        """A refused request is neither re-processed nor counted."""
        to_refuse = self._create_leave()
        done = self._create_leave(state='refuse')
        approver = done.second_approver_id
        message_count = len(done.message_ids)

        result = (to_refuse | done).with_user(self.user_hrmanager).action_refuse()

        self.assertEqual(to_refuse.state, 'refuse')
        self.assertEqual(done.state, 'refuse')
        self.assertEqual(done.second_approver_id, approver, "The approver must not be overwritten")
        self.assertEqual(len(done.message_ids), message_count, "No new message for a refused request")
        self._assert_no_warning(result)

    @mute_logger('odoo.addons.base.models.ir_access', 'odoo.models', 'odoo.addons.mail.models.mail_mail')
    def test_refuse_not_allowed_is_skipped_with_warning(self):
        leaves = self._create_leave() | self._create_leave()
        done = self._create_leave(state='refuse')

        result = (leaves | done).with_user(self.user_employee).action_refuse()

        self.assertEqual(leaves.mapped('state'), ['confirm', 'confirm'])
        self._assert_warning(result, "2 request(s) could not be refused.")

    @mute_logger('odoo.addons.base.models.ir_access', 'odoo.models', 'odoo.addons.mail.models.mail_mail')
    def test_refuse_mixed_selection(self):
        mine = self._create_leave(self.employee_emp)
        other = self._create_leave(self.employee_hruser)

        result = (mine | other).with_user(self.user_responsible).action_refuse()

        self.assertEqual(mine.state, 'refuse')
        self.assertEqual(other.state, 'confirm')
        self._assert_warning(result, "1 request(s) could not be refused.")

    @mute_logger('odoo.addons.base.models.ir_access', 'odoo.models', 'odoo.addons.mail.models.mail_mail')
    def test_refuse_all_allowed_has_no_warning(self):
        leaves = self._create_leave() | self._create_leave(state='validate')
        result = leaves.with_user(self.user_hrmanager).action_refuse()
        self.assertEqual(leaves.mapped('state'), ['refuse', 'refuse'])
        self._assert_no_warning(result)

    # ------------------------------------------------------------------
    # Calendar popover
    # ------------------------------------------------------------------

    @mute_logger('odoo.addons.base.models.ir_access', 'odoo.models', 'odoo.addons.mail.models.mail_mail')
    def test_calendar_report_returns_leave_result(self):
        """The popover returns the result of the leave method, so that the toast is shown."""
        approved = self._create_leave(state='validate')
        report = self.env['hr.leave.report.calendar'].with_user(self.user_hrmanager).search(
            [('leave_id', '=', approved.id)], limit=1)
        self.assertTrue(report)
        # Already validated: nothing to do, nothing to say
        self._assert_no_warning(report.action_approve())

        refused = self._create_leave(state='refuse')
        report = self.env['hr.leave.report.calendar'].with_user(self.user_hrmanager).search(
            [('leave_id', '=', refused.id)], limit=1)
        self._assert_no_warning(report.action_refuse())
        self.assertEqual(refused.state, 'refuse')
