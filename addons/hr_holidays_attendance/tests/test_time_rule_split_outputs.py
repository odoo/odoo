# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime

from odoo import Command
from odoo.tests import tagged
from odoo.tests.common import HttpCase, TransactionCase, freeze_time


class TimeRuleOutputsCommon:
    """Helpers reading the time off written by the time rules for the attendances."""

    def _hours(self, leaves):
        return sum((leave.date_to - leave.date_from).total_seconds() / 3600 for leave in leaves)

    def _outputs(self, employee):
        """The time off written by the time rules for the employee, in chronological order."""
        return self.env['hr.leave'].search([
            ('employee_id', '=', employee.id),
            ('time_rule_id', '!=', False),
        ], order='date_from')

    def _attendances(self, employee):
        return self.env['hr.attendance'].search([('employee_id', '=', employee.id)], order='check_in')

    def _assert_attendance_kept(self, attendance, check_in, check_out, break_duration=0.0):
        """The attendance stays as recorded: no cut, no type, its break is kept."""
        self.assertEqual(attendance.check_in, check_in)
        self.assertEqual(attendance.check_out, check_out)
        self.assertAlmostEqual(attendance.break_duration, break_duration, places=4)
        self.assertEqual(self._attendances(attendance.employee_id), attendance, "no other attendance is created")


@tagged('post_install', '-at_install', 'time_rule_pipeline')
class TestAttendanceCheckOutOutputs(TimeRuleOutputsCommon, HttpCase):
    """The time off written after a check-out from the systray and the kiosk. The day of the
    check-out is still running: its rules run from the daily cron, the day after."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(
            cls.env.context,
            mail_create_nolog=True,
            mail_create_nosubscribe=True,
            mail_notrack=True,
            tracking_disable=True,
        ))
        cls.company = cls.add_class_company('base.test_company', {'name': 'Split Check-Out Company'})
        cls.att_type = cls.env.ref('hr_work_entry.generic_work_entry_type_attendance')
        cls.ot_type = cls.env['hr.work.entry.type'].create({
            'name': 'Check-Out Test Overtime',
            'code': 'OT_CHECKOUT_TEST',
        })
        cls.env['hr.time.rule'].search([]).write({'active': False})
        cls.env['hr.time.rule'].create({
            'name': 'Schedule Overtime (Check-Out Test)',
            'company_id': cls.company.id,
            'calendar_source': 'employee',
            'quantity_period': 'day',
            'work_entry_type_id': cls.ot_type.id,
            'condition_work_entry_type_ids': [Command.link(cls.att_type.id)],
        })
        cls.user = cls.env['res.users'].create({
            'name': 'split_user',
            'login': 'split_user',
            'password': 'split_user',
            'company_id': cls.company.id,
            'company_ids': [(6, 0, cls.company.ids)],
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id])],
        })
        # company calendar: Mon-Fri, 8h a day
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Split Employee',
            'company_id': cls.company.id,
            'user_id': cls.user.id,
            'tz': 'UTC',
            'barcode': 'SPLIT123',
            'work_entry_source': 'attendance',
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
        })

    def _check_in(self, check_in):
        # a check-in from a device: a manual one waits for a manager at check-out
        self.env['hr.attendance'].with_company(self.company).create({
            'employee_id': self.employee.id,
            'check_in': check_in,
            'in_mode': 'systray',
        })

    def _systray_check_out(self):
        self.authenticate('split_user', 'split_user')
        return self.make_jsonrpc_request('/hr_attendance/systray_check_in_out', {})

    def _kiosk_check_out(self):
        return self.make_jsonrpc_request('/hr_attendance/attendance_barcode_scanned', {
            'token': self.company.attendance_kiosk_key,
            'barcode': 'SPLIT123',
        })

    def _run_daily_cron(self):
        """The day after the check-out, the daily cron evaluates the attendances of the day."""
        with freeze_time('2026-06-09 01:00:00'):
            self.env['hr.attendance']._cron_process_day_time_rules()

    def _assert_overtime_output(self, hours, start):
        outputs = self._outputs(self.employee)
        self.assertEqual(len(outputs), 1)
        self.assertEqual(outputs.work_entry_type_id, self.ot_type)
        self.assertEqual(outputs.attendance_id, self.employee.last_attendance_id)
        self.assertEqual(outputs.date_from, start)
        self.assertAlmostEqual(self._hours(outputs), hours, places=4)


    @freeze_time('2026-06-08 08:00:00')
    def test_systray_check_in_creates_no_output(self):
        self._systray_check_out()
        self.assertEqual(self.employee.attendance_state, 'checked_in')
        self.assertFalse(self.employee.last_attendance_id.check_out)
        self.assertFalse(self._outputs(self.employee))

    @freeze_time('2026-06-08 17:00:00')
    def test_kiosk_check_out_outputs(self):
        self.company.attendance_validation_tolerance = 60
        self._check_in(datetime(2026, 6, 8, 8, 0))
        self._kiosk_check_out()
        self.assertFalse(self._outputs(self.employee))
        self._run_daily_cron()
        self._assert_overtime_output(1.0, datetime(2026, 6, 8, 16, 0))
        self.assertEqual(self._attendances(self.employee), self.employee.last_attendance_id)
