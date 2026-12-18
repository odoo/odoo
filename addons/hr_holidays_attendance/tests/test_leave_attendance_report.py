from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from freezegun import freeze_time

from odoo import fields
from odoo.tests import tagged

from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon


@tagged('-at_install', 'post_install', 'holidays_attendance')
class TestLeaveAttendanceReport(TestHrHolidaysCommon):

    def test_overlap_leave_and_public_holiday(self):
        emp = self.employee_emp
        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday() + 7 * 8)
        tuesday = monday + timedelta(days=1)
        wednesday = monday + timedelta(days=2)

        emp.contract_date_start = monday - timedelta(days=7)
        self.env['resource.calendar.leaves'].create({
            'name': 'Some Public Holiday',
            'calendar_id': emp.resource_calendar_id.id,
            'date_from': datetime(tuesday.year, tuesday.month, tuesday.day, 0, 0),
            'date_to': datetime(tuesday.year, tuesday.month, tuesday.day, 18, 0),
            'resource_id': False,
        })
        work_entry_type = self.env['hr.work.entry.type'].create({
            'code': 'LEAVE',
            'name': 'Ignore Public Holiday Leave',
            'count_as': 'absence',
            'requires_allocation': False,
            'include_public_holidays_in_duration': True,
        })
        leave = self.env['hr.leave'].create({
            'name': 'Some leave',
            'work_entry_type_id': work_entry_type.id,
            'employee_id': emp.id,
            'request_date_from': monday,
            'request_date_to': wednesday,
        })
        leave.action_approve()
        non_overlap_days = self.env["hr.leave.attendance.report"].search([
            '&', '|', ('date', '=', monday), ('date', '=', wednesday),
            ('employee_id', '=', emp.id),
        ])
        self.assertRecordValues(non_overlap_days, [{
            'expected_hours': 8.0,
            'leave_hours': 8.0,
            'difference_hours': 0.0,
        } for _ in range(2)])

    def test_report_all_branches(self):
        """ Characterisation test for the report's SQL view.

            One fixture exercises every branch of the view: attendance worked
            below / equal to / above the expected hours, leave pro-ration with
            both `include_public_holidays_in_duration` values, a public
            holiday, a company-wide closure (calendar-less leave), weekends
            and contract bounds.  The resulting values are pinned below.

            An employee with several `hr_version` rows, and the timezone
            rollover at local midnight, are covered separately below
            (`test_two_versions_different_calendar` and
            `test_holiday_timezone_midnight_rollover`).
        """
        emp = self.employee_emp
        company = self.company
        calendar = emp.resource_calendar_id
        Report = self.env['hr.leave.attendance.report']

        today = fields.Date.today()
        # Monday eight weeks before this week: comfortably inside the report's
        # ~13-month window and clear of both its edges.
        monday = today - timedelta(days=today.weekday() + 7 * 8)

        def day(week, weekday=0):
            return monday + timedelta(days=7 * week + weekday)

        def at(d, hour):
            return datetime(d.year, d.month, d.day, hour)

        def closure(d, calendar_id):
            self.env['resource.calendar.leaves'].create({
                'name': 'Closure',
                'calendar_id': calendar_id,
                'company_id': company.id,
                'date_from': at(d, 6),
                'date_to': at(d, 18),
                'resource_id': False,
            })

        def approve_leave(work_entry_type, date_from, date_to):
            self.env['hr.leave'].create({
                'name': 'Leave',
                'employee_id': emp.id,
                'work_entry_type_id': work_entry_type.id,
                'request_date_from': date_from,
                'request_date_to': date_to,
            }).action_approve()

        def row(d):
            return Report.search([
                ('employee_id', '=', emp.id), ('date', '=', d)])

        leave_type_excl = self.env['hr.work.entry.type'].create({
            'name': 'Leave excluding public holidays',
            'code': 'LEAVE_EXCL',
            'count_as': 'absence',
            'requires_allocation': False,
            'include_public_holidays_in_duration': False,
        })
        leave_type_incl = self.env['hr.work.entry.type'].create({
            'name': 'Leave including public holidays',
            'code': 'LEAVE_INCL',
            'count_as': 'absence',
            'requires_allocation': False,
            'include_public_holidays_in_duration': True,
        })

        # contract: starts two weeks before week 0, ends week 5 Wednesday
        emp.contract_date_start = monday - timedelta(days=14)
        emp.contract_date_end = day(5, 2)

        # week 0 -- one attendance per day (Mon/Tue/Wed).  hr.attendance
        # worked_hours is calendar-aware (it discounts lunch breaks), so the
        # expected value is read back from the records, not hardcoded.
        attendances = self.env['hr.attendance'].create([
            {'employee_id': emp.id, 'check_in': at(day(0, 0), 12), 'check_out': at(day(0, 0), 17)},
            {'employee_id': emp.id, 'check_in': at(day(0, 1), 12), 'check_out': at(day(0, 1), 18)},
            {'employee_id': emp.id, 'check_in': at(day(0, 2), 12), 'check_out': at(day(0, 2), 20)},
        ])
        worked = {wd: round(att.worked_hours, 2)
                  for wd, att in zip((0, 1, 2), attendances)}
        closure(day(0, 4), calendar.id)               # public holiday, Friday

        # week 1 -- 3-day leave, type EXCLUDES holidays, holiday on Tuesday
        closure(day(1, 1), calendar.id)
        approve_leave(leave_type_excl, day(1, 0), day(1, 2))

        # week 2 -- 3-day leave, type INCLUDES holidays, holiday on Tuesday
        closure(day(2, 1), calendar.id)
        approve_leave(leave_type_incl, day(2, 0), day(2, 2))

        # week 3 -- company-wide closure (no calendar_id) on Monday
        closure(day(3, 0), False)

        # the report is an _auto=False SQL view, so searching it does not
        # flush the stored hr.attendance.worked_hours -- force it to the DB
        self.env.flush_all()

        # -- attendance: the report sums hr.attendance.worked_hours --------
        for wd in (0, 1, 2):
            self.assertRecordValues(row(day(0, wd)), [{
                'worked_hours': worked[wd],
                'expected_hours': 8.0,
                'leave_hours': 0.0,
                'difference_hours': round(worked[wd] - 8.0, 2),
            }])
        # plain working day: no attendance, no leave
        self.assertRecordValues(row(day(0, 3)), [{
            'worked_hours': 0.0, 'expected_hours': 8.0,
            'leave_hours': 0.0, 'difference_hours': -8.0}])

        # -- non-report days ---------------------------------------------
        self.assertFalse(row(day(0, 4)), "public holiday -> no row")
        self.assertFalse(row(day(0, 5)), "Saturday -> no row")
        self.assertFalse(row(day(0, 6)), "Sunday -> no row")
        self.assertFalse(row(day(3, 0)), "company-wide closure -> no row")

        # -- leave, type EXCLUDES public holidays (16h over 2 working days)
        self.assertRecordValues(row(day(1, 0)), [{
            'worked_hours': 0.0, 'expected_hours': 8.0,
            'leave_hours': 8.0, 'difference_hours': 0.0}])
        self.assertFalse(row(day(1, 1)), "public holiday inside leave -> no row")
        self.assertRecordValues(row(day(1, 2)), [{
            'worked_hours': 0.0, 'expected_hours': 8.0,
            'leave_hours': 8.0, 'difference_hours': 0.0}])

        # -- leave, type INCLUDES public holidays (24h over 3 working days)
        self.assertRecordValues(row(day(2, 0)), [{
            'worked_hours': 0.0, 'expected_hours': 8.0,
            'leave_hours': 8.0, 'difference_hours': 0.0}])
        self.assertFalse(row(day(2, 1)), "public holiday inside leave -> no row")
        self.assertRecordValues(row(day(2, 2)), [{
            'worked_hours': 0.0, 'expected_hours': 8.0,
            'leave_hours': 8.0, 'difference_hours': 0.0}])

        # -- contract bounds ---------------------------------------------
        self.assertFalse(row(monday - timedelta(days=21)),
                         "working day before contract start -> no row")
        self.assertRecordValues(row(day(5, 2)), [{   # last contracted day
            'worked_hours': 0.0, 'expected_hours': 8.0,
            'leave_hours': 0.0, 'difference_hours': -8.0}])
        self.assertFalse(row(day(5, 3)),
                         "working day after contract end -> no row")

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

    def test_expected_hours_follow_weekday_schedule(self):
        """ `expected_hours` must reflect the hours actually scheduled for
            that specific weekday, not the calendar's average hours/day: a
            calendar working Monday 8h and Tuesday 4h averages to 6h/day, but
            the report must still show 8.0 on Monday and 4.0 on Tuesday."""
        emp = self.employee_emp
        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday() + 7 * 8)
        tuesday = monday + timedelta(days=1)
        Report = self.env['hr.leave.attendance.report']

        calendar = self.env['resource.calendar'].create({
            'name': 'Monday 8h / Tuesday 4h',
            'company_id': self.company.id,
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 16}),
                (0, 0, {'dayofweek': '1', 'hour_from': 8, 'hour_to': 12}),
            ],
        })
        emp.contract_date_start = monday - timedelta(days=7)
        emp.resource_calendar_id = calendar.id
        self.env.flush_all()

        # hours per day is 6, not 8 or 4 because it is an average of the week
        self.assertEqual(calendar.hours_per_day, 6.0)

        def row(d):
            return Report.search([('employee_id', '=', emp.id), ('date', '=', d)])

        self.assertRecordValues(row(monday), [{'expected_hours': 8.0, 'difference_hours': -8.0}])
        self.assertRecordValues(row(tuesday), [{'expected_hours': 4.0, 'difference_hours': -4.0}])

        # A leave over both days (12h) must be split following each day's
        # scheduled hours, not evenly (6h / 6h).
        leave_type = self.env['hr.work.entry.type'].create({
            'name': 'Uneven schedule leave',
            'code': 'LEAVE',
            'count_as': 'absence',
            'requires_allocation': False,
        })
        self.env['hr.leave'].create({
            'employee_id': emp.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': monday,
            'request_date_to': monday + timedelta(days=2),
        }).action_approve()
        # the report rows were already read above: drop their cached values
        self.env.invalidate_all()

        self.assertRecordValues(row(monday), [{'leave_hours': 8.0, 'difference_hours': 0.0}])
        self.assertRecordValues(row(tuesday), [{'leave_hours': 4.0, 'difference_hours': 0.0}])

    def test_expected_hours_follow_biweekly_schedule(self):
        """ `expected_hours` on a two-weeks calendar must follow the exact week
            actually in effect for a given date, not blend both weeks together. """
        emp = self.employee_emp
        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday() + 7 * 8)
        Report = self.env['hr.leave.attendance.report']
        get_week_type = self.env['resource.calendar.attendance'].get_week_type

        def row(d):
            return Report.search([('employee_id', '=', emp.id), ('date', '=', d)])

        emp.contract_date_start = monday - timedelta(days=7)

        # Test for calendar matches actual week: a weekday worked in one week
        # and not the other (e.g. every-other-Friday-off) must show hours on
        # the week it's worked, and no row at all on the week it's not. We
        # look up each date's real week_type instead of hardcoding '0'/'1',
        # so the test works no matter which week "today" happens to be in.
        friday_full = monday + timedelta(days=4)
        friday_short = friday_full + timedelta(days=7)  # next week -> opposite parity
        monday_short = friday_short - timedelta(days=4)
        full_week_type = str(get_week_type(friday_full))
        short_week_type = str(get_week_type(friday_short))

        calendar = self.env['resource.calendar'].create({
            'name': 'Every other Friday off',
            'company_id': self.company.id,
            'two_weeks_calendar': True,
            'attendance_ids': (
                [(0, 0, {'dayofweek': str(wd), 'week_type': full_week_type,
                          'hour_from': 8, 'hour_to': 16}) for wd in range(5)]  # Mon-Fri
                + [(0, 0, {'dayofweek': str(wd), 'week_type': short_week_type,
                            'hour_from': 8, 'hour_to': 16}) for wd in range(4)]  # Mon-Thu
            ),
        })
        emp.resource_calendar_id = calendar.id
        self.env.flush_all()

        self.assertRecordValues(row(friday_full), [{'expected_hours': 8.0, 'difference_hours': -8.0}])
        self.assertFalse(row(friday_short), "Friday isn't worked on the short week -> no row")
        self.assertRecordValues(row(monday_short), [{'expected_hours': 8.0, 'difference_hours': -8.0}])

        # Test for different hours per week: the same weekday worked in both
        # weeks but for a different number of hours (e.g. Monday 8h in week 1,
        # 8.5h in week 2) must also follow the exact week in effect.
        monday_next = monday + timedelta(days=7)  # next week -> opposite parity
        week_a_type = str(get_week_type(monday))
        week_b_type = str(get_week_type(monday_next))

        calendar = self.env['resource.calendar'].create({
            'name': 'Bi weekly calendar',
            'company_id': self.company.id,
            'two_weeks_calendar': True,
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'week_type': week_a_type,
                        'hour_from': 8, 'hour_to': 16}),
                (0, 0, {'dayofweek': '0', 'week_type': week_b_type,
                        'hour_from': 8, 'hour_to': 16.5}),
            ],
        })
        emp.resource_calendar_id = calendar.id
        self.env.flush_all()

        self.assertRecordValues(row(monday), [{'expected_hours': 8.0, 'difference_hours': -8.0}])
        self.assertRecordValues(row(monday_next), [{'expected_hours': 8.5, 'difference_hours': -8.5}])

    def test_holiday_timezone_midnight_rollover(self):
        """ A closure covering one Brussels-local day must exclude that day
            only, not the previous UTC day its start timestamp falls on. """
        emp = self.employee_emp
        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday() + 7 * 8)
        tuesday = monday + timedelta(days=1)

        emp.contract_date_start = monday - timedelta(days=7)
        calendar = emp.resource_calendar_id
        emp.version_id.tz = 'Europe/Brussels'
        Report = self.env['hr.leave.attendance.report']

        def row(d):
            return Report.search([('employee_id', '=', emp.id), ('date', '=', d)])

        tz = ZoneInfo('Europe/Brussels')
        day_start = datetime.combine(tuesday, time.min, tzinfo=tz)
        day_end = datetime.combine(tuesday, time.max, tzinfo=tz)

        self.env['resource.calendar.leaves'].create({
            'name': 'Closure',
            'calendar_id': calendar.id,
            'company_id': self.company.id,
            'date_from': day_start.astimezone(timezone.utc).replace(tzinfo=None),
            'date_to': day_end.astimezone(timezone.utc).replace(tzinfo=None),
            'resource_id': False,
        })

        self.env.flush_all()

        self.assertFalse(row(tuesday), "closure covers Tuesday in Brussels time -> no row")
        self.assertRecordValues(row(monday), [{
            'worked_hours': 0.0,
            'expected_hours': round(calendar.hours_per_day, 2),
            'leave_hours': 0.0,
            'difference_hours': -round(calendar.hours_per_day, 2),
        }])

    def test_overlap_leave_and_public_holiday_excluded(self):
        """ When the leave type excludes public holidays from its duration,
            the holiday is dropped from the leave's pro-rated working-day
            count (exercises the holiday anti-join in `leave_day`). """
        emp = self.employee_emp
        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday() + 7 * 8)
        tuesday = monday + timedelta(days=1)
        wednesday = monday + timedelta(days=2)

        emp.contract_date_start = monday - timedelta(days=7)
        self.env['resource.calendar.leaves'].create({
            'name': 'Some Public Holiday',
            'calendar_id': emp.resource_calendar_id.id,
            'date_from': datetime(tuesday.year, tuesday.month, tuesday.day, 0, 0),
            'date_to': datetime(tuesday.year, tuesday.month, tuesday.day, 18, 0),
            'resource_id': False,
        })
        leave_type = self.env['hr.work.entry.type'].create({
            'name': 'Count Public Holiday Leave',
            'code': 'LEAVE',
            'count_as': 'absence',
            'requires_allocation': False,
            'include_public_holidays_in_duration': False,
        })
        leave = self.env['hr.leave'].create({
            'name': 'Some leave',
            'work_entry_type_id': leave_type.id,
            'employee_id': emp.id,
            'request_date_from': monday,
            'request_date_to': wednesday,
        })
        leave.action_approve()
        non_overlap_days = self.env["hr.leave.attendance.report"].search([
            '&', '|', ('date', '=', monday), ('date', '=', wednesday),
            ('employee_id', '=', emp.id),
        ])
        # Tuesday is a public holiday -> no report row; the leave's 16h are
        # spread over the 2 remaining working days -> 8h each.
        self.assertRecordValues(non_overlap_days, [{
            'expected_hours': 8.0,
            'leave_hours': 8.0,
            'difference_hours': 0.0,
        } for _ in range(2)])

    def test_automatic_checkout_working_time_leave(self):
        """
        Checks that when an employee has no contract, and they take a leave considered as working time, the automatic
        checkout action doesn't check the employee out, as they're supposed to be working during the entire day.
        """
        self.env.company.write({
            'auto_check_out': True,
            'auto_check_out_tolerance': 2
        })
        employee = self.env['hr.employee'].create({
            'name': 'Test User Without Version',
            'company_id': self.env.company.id,
            'resource_calendar_id': self.employee_emp.resource_calendar_id.id
        })
        homework_type = self.env['hr.work.entry.type'].create({
            'name': 'Homework Time',
            'code': 'Test homework Time',
            'count_as': 'working_time',
            'requires_allocation': False,
        })
        with freeze_time('2025-09-01 10:00:00'):
            leave = self.env['hr.leave'].create({
                'name': 'Some leave',
                'work_entry_type_id': homework_type.id,
                'employee_id': employee.id,
                'request_date_from': '2025-09-01',
                'request_date_to': '2025-09-01',
            })
            self.env['resource.calendar.leaves'].create({
                'resource_id': employee.resource_id.id,
                'calendar_id': employee.resource_calendar_id.id,
                'date_from': datetime(2025, 9, 1, 8),
                'date_to': datetime(2025, 9, 1, 17),
                'holiday_id': leave.id
            })
            attendance = self.env['hr.attendance'].create(
                {'employee_id': employee.id, 'check_in': datetime(2025, 9, 1, 9, 0, 0)}
            )
            self.env['hr.attendance']._cron_auto_check_out()
        self.assertFalse(attendance.check_out)

    def test_absence_attendances_are_not_expected_hours(self):
        """ A schedule line whose work entry type counts as an absence is not
            working time: the calendar's hours per day leave it out, and so must
            the report's expected hours and the time off taken on such a day,
            whatever the time off's duration unit."""
        emp = self.employee_emp
        today = fields.Date.today()
        monday = today - timedelta(days=today.weekday() + 7 * 8)
        Report = self.env['hr.leave.attendance.report']

        not_worked = self.env['hr.work.entry.type'].create({
            'name': 'Not worked',
            'code': 'NOT_WORKED',
            'count_as': 'absence',
        })
        attendances = []
        for dayofweek in '01234':
            attendances += [
                (0, 0, {'dayofweek': dayofweek, 'hour_from': 0, 'hour_to': 0, 'duration_hours': 8}),
                (0, 0, {'dayofweek': dayofweek, 'hour_from': 0, 'hour_to': 0, 'duration_hours': 0.5,
                        'work_entry_type_id': not_worked.id}),
            ]
        calendar = self.env['resource.calendar'].create({
            'name': '8h worked + 30min not worked',
            'company_id': self.company.id,
            'attendance_ids': [(5, 0, 0)] + attendances,
        })
        emp.contract_date_start = monday - timedelta(days=7)
        emp.resource_calendar_id = calendar.id
        self.assertEqual(calendar.hours_per_day, 8.0)

        hours_leave, half_day_leave = self.env['hr.leave'].create([{
            'employee_id': emp.id,
            'work_entry_type_id': self.env['hr.work.entry.type'].create({
                'name': f'{unit} leave',
                'code': f'{unit.upper()}_LEAVE',
                'count_as': 'absence',
                'request_unit': unit,
                'requires_allocation': False,
            }).id,
            'request_date_from': date_from,
            'request_date_to': date_from + timedelta(days=1),
        } for unit, date_from in (('hour', monday), ('half_day', monday + timedelta(days=2)))])
        (hours_leave | half_day_leave).action_approve()
        friday = monday + timedelta(days=4)
        self.env['hr.attendance'].create({
            'employee_id': emp.id,
            'check_in': datetime.combine(friday, time(8)),
            'check_out': datetime.combine(friday, time(16)),
        })
        self.env.flush_all()

        self.assertRecordValues(hours_leave | half_day_leave, [
            {'number_of_days': 2, 'number_of_hours': 16},
            {'number_of_days': 2, 'number_of_hours': 16},
        ])
        rows = Report.search([('employee_id', '=', emp.id), ('date', '>=', monday), ('date', '<=', friday)], order='date')
        self.assertRecordValues(rows, [
            {'date': monday + timedelta(days=d), 'expected_hours': 8.0, 'difference_hours': 0.0}
            for d in range(5)
        ])
