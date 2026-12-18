# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon


def _next_weekday(start, weekday):
    """ Return the first date on/after `start` whose date.weekday() is `weekday`. """
    d = start
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d


@tagged('post_install', '-at_install')
class TestLeaveOutsideSchedule(TestHrHolidaysCommon):
    """Encoding a time type outside an employee's working schedule (on
    the payrun time step):
    - working time entries count real duration and get a correct date_from, date_to instead of collapsing to 0.
    - absence entries outside the schedule are rejected with a notification instead of silently persisting.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # employee_emp has a real Mon-Fri 8-12/13-17 calendar, see common.py.
        cls.saturday = _next_weekday(date(2024, 1, 1), 5)

        cls.working_time_type = cls.env['hr.work.entry.type'].create({
            'name': 'Test Overtime (day)',
            'code': 'TESTOVERTIMEDAY',
            'count_as': 'working_time',
            'request_unit': 'day',
            'requires_allocation': False,
        })
        cls.working_time_type_hour = cls.env['hr.work.entry.type'].create({
            'name': 'Test Overtime (hour)',
            'code': 'TESTOVERTIMEHOUR',
            'count_as': 'working_time',
            'request_unit': 'hour',
            'requires_allocation': False,
            'leave_validation_type': 'no_validation',
        })
        cls.absence_type = cls.env['hr.work.entry.type'].create({
            'name': 'Test Absence (day)',
            'code': 'TESTABSENCEDAY',
            'count_as': 'absence',
            'request_unit': 'day',
            'requires_allocation': False,
            'leave_validation_type': 'hr',
        })

    def test_working_time_day_unit_outside_schedule_counts_duration(self):
        """A day-based working-time leave on a non-working day counts one day of the usual daily hours."""
        leave = self.env['hr.leave'].create({
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.working_time_type.id,
            'request_date_from': self.saturday,
            'request_date_to': self.saturday,
        })
        self.assertEqual(leave.number_of_days, 1)
        self.assertEqual(leave.number_of_hours, self.hours_per_day)

    def test_absence_outside_schedule_dropped_with_multi_leave_request(self):
        """A zero-duration absence in a multi leave request is dropped with a danger notification."""
        with patch.object(self.env.registry['bus.bus'], '_sendone') as mock_send:
            leaves = self.env['hr.leave'].with_context(multi_leave_request=True).create([{
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.absence_type.id,
                'request_date_from': self.saturday,
                'request_date_to': self.saturday,
            }])
            self.assertFalse(leaves.exists(), "the zero-duration absence should have been dropped")
            mock_send.assert_called_with(self.env.user, 'simple_notification', {
                'type': 'danger',
                'message': 'The time off is outside the working schedule of the employee',
            })

    def test_leave_without_allocation_dropped_by_time_off_responsible(self):
        """ The time off manager of the employee (without officer rights) creating a group time off:
        the time off not covered by an allocation are dropped, although they can not delete them """
        allocation_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Absence with allocation',
            'code': 'TESTABSENCEALLOC',
            'count_as': 'absence',
            'request_unit': 'day',
            'requires_allocation': True,
        })
        monday = _next_weekday(date.today() + timedelta(days=7), 0)
        with patch.object(self.env.registry['bus.bus'], '_sendone') as mock_send:
            leaves = self.env['hr.leave'].with_user(self.user_responsible).with_context(multi_leave_request=True).create([{
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': allocation_type.id,
                'request_date_from': monday,
                'request_date_to': monday,
            }])
            self.assertFalse(leaves.exists(), "the time off without allocation should have been dropped")
            self.assertEqual(mock_send.call_args.args[2]['type'], 'danger')

    def test_absence_outside_schedule_kept_without_multi_leave_request(self):
        """A single absence on a non-working day is kept with zero days."""
        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.absence_type.id,
            'request_date_from': self.saturday,
            'request_date_to': self.saturday,
        })
        self.assertTrue(leave.exists())
        self.assertEqual(leave.number_of_days, 0)

    def test_hour_unit_working_time_explicit_hours_kept_as_is(self):
        """An hourly working-time leave outside the schedule keeps its explicit hours and duration."""
        leave = self.env['hr.leave'].create({
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.working_time_type_hour.id,
            'request_date_from': self.saturday,
            'request_date_to': self.saturday,
            'request_hour_from': 18,
            'request_hour_to': 22,
        })
        self.assertEqual(leave.request_hour_from, 18)
        self.assertEqual(leave.request_hour_to, 22)
        self.assertEqual(leave.number_of_hours, 4)

    def test_hour_unit_working_time_outside_schedule_no_validation_error_on_approve(self):
        """An hourly working-time leave outside the schedule is auto-validated with its given 4 hours."""
        leave = self.env['hr.leave'].with_context(tracking_disable=True).create({
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.working_time_type_hour.id,
            'request_date_from': self.saturday,
            'request_date_to': self.saturday,
            'request_duration': 'full',
            'number_of_hours': 4,
        })
        self.assertEqual(leave.state, 'validate')
        self.assertEqual(leave.number_of_hours, 4)
        self.assertEqual((leave.date_to - leave.date_from).total_seconds() / 3600.0, 4)

    def test_hour_unit_working_time_outside_schedule_longer_than_the_day(self):
        """ Hours that run past the day they are asked on are refused, not spread onto
        the days after. """
        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_context(tracking_disable=True).create({
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.working_time_type_hour.id,
                'request_date_from': self.saturday,
                'request_date_to': self.saturday,
                'request_duration': 'full',
                'number_of_hours': 20,
            })

    def test_get_hours_for_date_duration_based_calendar_outside_schedule(self):
        """ A calendar whose schedule is defined purely as durations (e.g.
        "8 hours/day", no fixed clock times) still returns a sensible hour
        range for a date outside the schedule, instead of the degenerate
        (0, 0) you'd get from reading meaningless hour_from/hour_to fields. """
        calendar = self.env['resource.calendar'].create({
            'name': 'Test Duration-based 40h/week',
            'company_id': self.company.id,
            'attendance_ids': [(0, 0, {'dayofweek': str(d), 'duration_hours': 8.0}) for d in range(5)],
        })
        employee = self.env['hr.employee'].create({
            'name': 'Test Duration Based Employee',
            'company_id': self.company.id,
            'resource_calendar_id': calendar.id,
        })
        hour_from, hour_to = employee._get_hours_for_date(self.saturday)
        self.assertEqual((hour_from, hour_to), (8.0, 16.0))

    def test_hour_unit_working_time_fully_flexible_centered_not_midnight(self):
        """ For a fully flexible employee, a full-duration hour-unit working
        time request is centered around noon rather than anchored at
        midnight (which would always render as a half-day gantt pill). """
        fully_flexible_calendar = self.env['resource.calendar'].create({
            'name': 'Fully Flexible Calendar',
            'company_id': self.company.id,
            'calendar_type': 'undefined',
            'attendance_ids': [],
        })
        flexible_employee = self.env['hr.employee'].create({
            'name': 'Test Fully Flexible Employee',
            'company_id': self.company.id,
            'resource_calendar_id': fully_flexible_calendar.id,
        })
        leave = self.env['hr.leave'].with_context(tracking_disable=True).create({
            'employee_id': flexible_employee.id,
            'work_entry_type_id': self.working_time_type_hour.id,
            'request_date_from': self.saturday,
            'request_date_to': self.saturday,
            'request_duration': 'full',
            'number_of_hours': 8,
        })
        # the hours of the request may be left unset (0, 0): the dates say where it stands
        local_dates = [dt.replace(tzinfo=UTC).astimezone(ZoneInfo(leave.tz)) for dt in (leave.date_from, leave.date_to)]
        self.assertEqual([(dt.date(), dt.hour) for dt in local_dates], [(self.saturday, 8), (self.saturday, 16)])
        self.assertEqual(leave.number_of_hours, 8)

    def test_hour_unit_working_time_night_shift_crossing_midnight(self):
        """ A night shift running from 22:00 to 02:00 keeps its four hours across the
        midnight it crosses, in the timezone of the employee working it. """
        employee = self.env['hr.employee'].create({
            'name': 'Test Night Shift Employee',
            'company_id': self.company.id,
            'tz': 'Asia/Muscat',  # UTC + 4
        })
        leave = self.env['hr.leave'].create({
            'employee_id': employee.id,
            'work_entry_type_id': self.working_time_type_hour.id,
            'request_date_from': date(2025, 1, 6),
            'request_date_to': date(2025, 1, 7),
            'request_hour_from': 22,
            'request_hour_to': 2,
            'number_of_hours': 4,
        })
        self.assertEqual((leave.date_from, leave.date_to),
                         (datetime(2025, 1, 6, 18), datetime(2025, 1, 6, 22)))
        self.assertEqual(leave.number_of_hours, 4)
