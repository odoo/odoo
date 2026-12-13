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

    def test_two_versions_different_calendar(self):
        """ An employee can have more than one active `hr_version` row whose
            day ranges genuinely overlap (e.g. a mid-contract change recorded
            as a new version without shortening the previous one). `emp_day`
            must resolve each day to the version with the latest
            `date_version`, not an arbitrary one -- exercises the
            `DISTINCT ON (employee_id, day) ... ORDER BY ... date_version DESC`
            tie-break directly. """
        emp = self.employee_emp
        calendar_a = emp.resource_calendar_id
        Report = self.env['hr.leave.attendance.report']

        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday() + 7 * 8)

        def day(week, weekday=0):
            return monday + timedelta(days=7 * week + weekday)

        def row(d):
            return Report.search([('employee_id', '=', emp.id), ('date', '=', d)])

        # A second calendar that doesn't work Thursdays, unlike calendar_a
        # (Mon-Fri) -- makes the switch observable on a specific day.
        calendar_b = self.env['resource.calendar'].create({
            'name': 'No Thursday',
            'company_id': self.company.id,
            'attendance_ids': [
                (0, 0, {'dayofweek': str(weekday), 'hour_from': 8, 'hour_to': 16})
                for weekday in ['0', '1', '2', '4']  # Mon, Tue, Wed, Fri
            ],
        })

        # version A: the whole contract span, weeks 0-2, on calendar_a.
        emp.version_id.write({
            'contract_date_start': day(0, 0),
            'date_version': day(0, 0),
            'contract_date_end': day(2, 6),
        })
        # version B: a later date_version over the SAME span, switching to
        # calendar_b from week 1 onward. Both rows are active and their
        # generated day ranges overlap for the whole of weeks 1-2.
        self.env['hr.version'].create({
            'employee_id': emp.id,
            'contract_date_start': day(0, 0),
            'contract_date_end': day(2, 6),
            'date_version': day(1, 0),
            'resource_calendar_id': calendar_b.id,
        })

        self.env.flush_all()

        # week 0: only version A's range covers it -> calendar_a.
        self.assertRecordValues(row(day(0, 3)), [{
            'schedule_id': calendar_a.id,
            'expected_hours': round(calendar_a.hours_per_day, 2),
        }])
        # week 1 Monday: both versions cover it -- the later date_version
        # (version B) must win.
        self.assertRecordValues(row(day(1, 0)), [{
            'schedule_id': calendar_b.id,
            'expected_hours': round(calendar_b.hours_per_day, 2),
        }])
        # week 1 Thursday: calendar_b doesn't work Thursdays -> no row, even
        # though version A (still active, on calendar_a) would have worked it.
        self.assertFalse(row(day(1, 3)), "Thursday isn't worked on calendar_b -> no row")

    def test_expected_hours_follow_variable_schedule(self):
        """ On a variable calendar the hours belong to real dates, not to
            weekdays: each day must show what that date is scheduled for, and a
            date with nothing scheduled must not produce a row at all. """
        emp = self.employee_emp
        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday() + 7 * 8)
        tuesday = monday + timedelta(days=1)
        wednesday = monday + timedelta(days=2)
        next_monday = monday + timedelta(days=7)
        Report = self.env['hr.leave.attendance.report']

        calendar = self.env['resource.calendar'].create({
            'name': 'Monday 8h / Tuesday 4h, once',
            'company_id': self.company.id,
            'calendar_type': 'variable',
            'attendance_ids': [
                (0, 0, {'date': monday, 'hour_from': 8, 'hour_to': 16}),
                (0, 0, {'date': tuesday, 'hour_from': 8, 'hour_to': 12}),
            ],
        })
        emp.contract_date_start = monday - timedelta(days=7)
        emp.resource_calendar_id = calendar.id
        self.env.flush_all()

        def row(d):
            return Report.search([('employee_id', '=', emp.id), ('date', '=', d)])

        self.assertRecordValues(row(monday), [{'expected_hours': 8.0, 'difference_hours': -8.0}])
        self.assertRecordValues(row(tuesday), [{'expected_hours': 4.0, 'difference_hours': -4.0}])
        self.assertFalse(row(wednesday), "Nothing scheduled on Wednesday -> no row")
        self.assertFalse(row(next_monday), "A dated attendance holds for its own date only -> no row")

    def test_expected_hours_follow_variable_recurrency(self):
        """ A recurring attendance of a variable calendar must be expanded on
            the dates it really falls on: every other Friday here, minus the
            occurrence removed from the series. """
        emp = self.employee_emp
        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday() + 7 * 8)
        first_friday = monday + timedelta(days=4)
        skipped_friday = first_friday + timedelta(days=7)     # off week -> no occurrence
        second_friday = first_friday + timedelta(days=14)
        excluded_friday = first_friday + timedelta(days=28)   # occurrence, excluded by hand
        Report = self.env['hr.leave.attendance.report']

        calendar = self.env['resource.calendar'].create({
            'name': 'Every other Friday, 6h',
            'company_id': self.company.id,
            'calendar_type': 'variable',
            'attendance_ids': [(0, 0, {
                'date': first_friday,
                'hour_from': 8,
                'hour_to': 14,
                'recurrency': True,
                'recurrency_type': 'weeks',
                'recurrency_interval': 2,
                'recurrency_end_type': 'forever',
                'recurrency_excluded_occurences': [fields.Date.to_string(excluded_friday)],
            })],
        })
        emp.contract_date_start = monday - timedelta(days=7)
        emp.resource_calendar_id = calendar.id
        self.env.flush_all()

        def row(d):
            return Report.search([('employee_id', '=', emp.id), ('date', '=', d)])

        self.assertRecordValues(row(first_friday), [{'expected_hours': 6.0, 'difference_hours': -6.0}])
        self.assertRecordValues(row(second_friday), [{'expected_hours': 6.0, 'difference_hours': -6.0}])
        self.assertFalse(row(skipped_friday), "Off week of the recurrency -> no row")
        self.assertFalse(row(excluded_friday), "Occurrence excluded from the series -> no row")
