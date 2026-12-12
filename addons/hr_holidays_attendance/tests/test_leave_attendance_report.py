import datetime as dt_mod
from datetime import UTC, datetime, time, timedelta, timezone
from dateutil.relativedelta import relativedelta
from zoneinfo import ZoneInfo
from freezegun import freeze_time

from odoo import fields
from odoo.tests import Form, tagged

from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon


@tagged('-at_install', 'post_install', 'holidays_attendance', 'accruals')
class TestLeaveAttendanceReport(TestHrHolidaysCommon):


    def test_attendance_validated_and_local_date(self):
        """ Only the validated attendances count, on the local day of the employee. """
        emp = self.employee_emp
        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday() + 7 * 8)
        tuesday = monday + timedelta(days=1)
        emp.contract_date_start = monday - timedelta(days=7)
        emp.version_id.tz = 'Pacific/Auckland'
        Report = self.env['hr.leave.attendance.report']

        def row(d):
            return Report.search([('employee_id', '=', emp.id), ('date', '=', d)])

        tz = ZoneInfo('Pacific/Auckland')

        def local(d, hour):
            return datetime.combine(d, time(hour), tzinfo=tz).astimezone(UTC).replace(tzinfo=None)

        # Monday 8:00-12:00 in Auckland is still Sunday in UTC
        validated = self.env['hr.attendance'].create({
            'employee_id': emp.id, 'check_in': local(monday, 8), 'check_out': local(monday, 12)})
        refused = self.env['hr.attendance'].create({
            'employee_id': emp.id, 'check_in': local(tuesday, 8), 'check_out': local(tuesday, 12)})
        validated.state = 'validated'
        refused.state = 'refused'
        self.env.flush_all()

        self.assertEqual(row(monday).worked_hours, round(validated.worked_hours, 2))
        self.assertEqual(row(monday).attendance_ids, validated)
        self.assertEqual(row(tuesday).worked_hours, 0.0)
        self.assertFalse(row(tuesday).attendance_ids)


    def test_attendance_reviewed_after_morning_off(self):
        """A morning off approved after the afternoon was worked: the afternoon is no longer late nor short, so it is
        reviewed. The approval skips the time rules of the time off, but the review runs those of the attendance."""
        employee = self.employee_emp
        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday() + 7 * 8)
        employee.version_id.write({
            'date_version': monday - timedelta(days=7),
            'contract_date_start': monday - timedelta(days=7),
            'work_entry_source': 'attendance',
        })
        # Only an overtime rule on the employee's schedule, as the localizations add their own rules
        self.env['hr.time.rule'].search([]).write({'active': False})
        self.env['hr.time.rule'].create({
            'name': 'Employee schedule',
            'work_entry_type_id': self.env.ref('hr_work_entry.l10n_us_work_entry_type_overtime').id,
        })
        tz = ZoneInfo(employee._get_tz(monday))
        afternoon = self.env['hr.attendance'].create({
            'employee_id': employee.id,
            'check_in': datetime.combine(monday, time(13, 0), tz).astimezone(UTC).replace(tzinfo=None),
            'check_out': datetime.combine(monday, time(17, 10), tz).astimezone(UTC).replace(tzinfo=None),
            'in_mode': 'kiosk',
            'out_mode': 'kiosk',
        })
        self.assertRecordValues(afternoon, [{'is_late_check_in': True, 'state': 'draft'}])
        self.assertLess(afternoon.overtime_hours, 0)
        morning_off = self.env['hr.leave'].create({
            'name': 'Morning off',
            'work_entry_type_id': self.env['hr.work.entry.type'].create({
                'code': 'MORNING_OFF_ISSUES',
                'name': 'Morning off',
                'count_as': 'absence',
                'requires_allocation': False,
                'request_unit': 'half_day',
            }).id,
            'employee_id': employee.id,
            'request_date_from': monday,
            'request_date_to': monday,
            'request_duration': 'am',
        })
        self.assertEqual(morning_off.state, 'validate')
        self.assertRecordValues(afternoon, [{'is_late_check_in': False, 'overtime_hours': 0.0, 'state': 'validated'}])
        self.assertTrue(afternoon.related_leave_ids, "The time rules wrote the extra 10 minutes as an output")

    def _setup_accrual_attendance(self):
        self.work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Paid Time Off',
            'code': 'Paid Time Off',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'hr',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

    def test_frequency_hourly_attendance(self):
        self._setup_accrual_attendance()
        with freeze_time("2017-12-05"):
            accrual_plan = self.env['hr.leave.accrual.plan'].create({
                'is_based_on_worked_time': True,
                'work_entry_type_id': self.work_entry_type.id,
                'can_be_carryover': True,
                'level_ids': [(0, 0, {
                    'milestone_date': 'after',
                    'start_count': 1,
                    'start_type': 'day',
                    'added_value': 1,
                    'added_value_type': 'day',
                    'frequency': 'worked_hours',
                    'cap_accrued_time': True,
                    'maximum_leave': 10000,
                    'action_with_unused_accruals': 'all',
                })],
            })
            allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
                'name': 'Accrual allocation for employee',
                'accrual_plan_id': accrual_plan.id,
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.work_entry_type.id,
                'number_of_days': 0,
            })
            self.assertFalse(allocation.nextcall, 'There should be no nextcall set on the allocation.')
            self.assertEqual(allocation.number_of_days, 0, 'There should be no days allocated yet.')
            allocation._update_accrual()
            tomorrow = dt_mod.date.today() + relativedelta(days=2)
            self.assertEqual(allocation.number_of_days, 0, 'There should be no days allocated yet. The accrual starts tomorrow.')

            self.env['hr.attendance'].create({
                'employee_id': self.employee_emp.id,
                'check_in': dt_mod.datetime(2017, 12, 6, 8, 0, 0),
                'check_out': dt_mod.datetime(2017, 12, 6, 12, 22, 0),
            })

            with freeze_time(tomorrow):
                allocation._update_accrual()
                nextcall = dt_mod.date.today() + relativedelta(days=1)
                self.assertAlmostEqual(allocation.number_of_days, 4.37, places=2)
                self.assertEqual(allocation.nextcall, nextcall, 'The next call date of the cron should be in 2 days.')
                allocation._update_accrual()
                self.assertAlmostEqual(allocation.number_of_days, 4.37, places=2)
