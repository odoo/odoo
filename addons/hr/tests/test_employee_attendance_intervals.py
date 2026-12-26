# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import date, datetime, UTC

from odoo import Command
from odoo.tests import TransactionCase, freeze_time


class TestEmployeeAttendanceIntervals(TransactionCase):
    """Tests for hr.employee._attendance_intervals (inherited from resource.mixin), whose behavior
    is driven by resource.resource's override of _get_calendar_tz_periods (calendar per hr.version)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.full_time_calendar = cls.env['resource.calendar'].create({
            'name': '40h/week',
            'attendance_ids': [Command.clear()] + [
                Command.create({'dayofweek': str(day), 'hour_from': hour, 'hour_to': hour + 4})
                for day in range(5) for hour in (8, 13)
            ],
        })
        cls.part_time_calendar = cls.env['resource.calendar'].create({
            'name': 'Part time 12h/week',
            'attendance_ids': [Command.clear()] + [
                Command.create({'dayofweek': str(day), 'hour_from': 9, 'hour_to': 12})
                for day in (0, 2, 4)  # Monday, Wednesday, Friday
            ],
        })
        # Monday 2026-01-05 .. Sunday 2026-01-11
        cls.monday = datetime(2026, 1, 5, 0, 0, 0, tzinfo=UTC)
        cls.sunday = datetime(2026, 1, 11, 23, 59, 59, tzinfo=UTC)

    def _times(self, employee, dt_from, dt_to, **kwargs):
        intervals = employee._attendance_intervals(dt_from, dt_to, **kwargs)[employee]
        return [(start, stop) for start, stop, dummy_attendance in intervals]

    def _employee(self, calendar, **vals):
        return self.env['hr.employee'].create({
            'name': 'Employee',
            'tz': 'UTC',
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
            'resource_calendar_id': calendar.id,
            **vals,
        })

    def test_employee_gets_the_attendances_of_their_calendar(self):
        """An employee gets the attendances of their calendar, fixed or variable (see
        ``resource.calendar._attendance_intervals``), and the domain is forwarded to it."""
        variable_calendar = self.env['resource.calendar'].create({'name': 'Variable', 'calendar_type': 'variable'})
        # dated attendances are only kept once the calendar is variable
        variable_calendar.attendance_ids = [Command.create({
            'date': date(2026, 1, 5),
            'hour_from': 9,
            'hour_to': 17,
            'recurrency': True,
            'recurrency_type': 'weeks',
            'recurrency_interval': 1,
        })]
        for calendar, expected in (
            (self.full_time_calendar, [(day, hour, hour + 4) for day in range(5, 10) for hour in (8, 13)]),
            (self.part_time_calendar, [(day, 9, 12) for day in (5, 7, 9)]),
            (variable_calendar, [(5, 9, 17)]),
        ):
            with self.subTest(calendar=calendar.name):
                self.assertEqual(self._times(self._employee(calendar), self.monday, self.sunday), [
                    (datetime(2026, 1, day, hour_from, tzinfo=UTC), datetime(2026, 1, day, hour_to, tzinfo=UTC))
                    for day, hour_from, hour_to in expected
                ])
        employee = self._employee(self.full_time_calendar)
        self.assertEqual(self._times(employee, self.monday, self.sunday, domain=[('hour_from', '=', 13)]), [
            (datetime(2026, 1, day, 13, tzinfo=UTC), datetime(2026, 1, day, 17, tzinfo=UTC)) for day in range(5, 10)
        ], "Only the afternoons match the domain")

    def test_employee_without_contract_uses_current_calendar(self):
        """An employee who never had a contract works according to their current calendar."""
        employee = self.env['hr.employee'].create({
            'name': 'No contract employee',
            'tz': 'UTC',
            'date_version': date(2026, 1, 1),
            'resource_calendar_id': self.part_time_calendar.id,
        })
        result = self._times(employee, self.monday, self.sunday)
        self.assertEqual(result, [
            (datetime(2026, 1, day, 9, 0, tzinfo=UTC), datetime(2026, 1, day, 12, 0, tzinfo=UTC))
            for day in (5, 7, 9)
        ], "The current calendar should be used without any contract")

    def test_employee_out_of_contract_has_no_attendance(self):
        """An employee with contracts has no attendance outside of them, before the first one
        included: the current calendar is only a fallback for employees who never had one."""
        employee = self.env['hr.employee'].create({
            'name': 'Future contract employee',
            'tz': 'UTC',
            'date_version': date(2026, 2, 1),
            'contract_date_start': date(2026, 2, 1),
            'resource_calendar_id': self.full_time_calendar.id,
        })
        result = self._times(employee, self.monday, self.sunday)
        self.assertEqual(result, [], "No attendance should be returned before the first contract")

    def test_unavailable_out_of_contract_in_gantt(self):
        """The gantt views flag the employees out of contract as unavailable, including the ones who
        never had a contract, whose attendances still follow their current calendar."""
        never_contracted, later_contracted = (
            self._employee(self.full_time_calendar, contract_date_start=False),
            self._employee(self.full_time_calendar, date_version=date(2026, 1, 7), contract_date_start=date(2026, 1, 7)),
        )
        self.assertTrue(self._times(never_contracted, self.monday, self.sunday))

        saturday = datetime(2026, 1, 10, tzinfo=UTC)
        unavailabilities = (never_contracted | later_contracted)._get_employee_unavailable_intervals(self.monday, saturday)
        self.assertEqual(unavailabilities[never_contracted.id], [{'start': self.monday, 'stop': saturday}])

        def at(day, hour):
            return datetime(2026, 1, day, hour, tzinfo=UTC)
        # out of contract until Wednesday, then out of the schedule
        self.assertEqual(unavailabilities[later_contracted.id], [{'start': at(*start), 'stop': at(*stop)} for start, stop in [
            ((5, 0), (7, 8)),
            ((7, 12), (7, 13)), ((7, 17), (8, 8)),
            ((8, 12), (8, 13)), ((8, 17), (9, 8)),
            ((9, 12), (9, 13)), ((9, 17), (10, 0)),
        ]])

    def test_first_version_applies_from_contract_start(self):
        """The first version of a contract is in effect from the contract start, even when it is
        dated later, and the last one until the contract end, even when it is open-ended."""
        employee = self.env['hr.employee'].create({
            'name': 'Late version employee',
            'tz': 'UTC',
            'date_version': date(2026, 1, 7),  # Wednesday
            'contract_date_start': date(2026, 1, 5),  # Monday
            'contract_date_end': date(2026, 1, 8),  # Thursday
            'resource_calendar_id': self.part_time_calendar.id,
        })
        result = self._times(employee, self.monday, self.sunday)
        self.assertEqual(result, [
            (datetime(2026, 1, day, 9, 0, tzinfo=UTC), datetime(2026, 1, day, 12, 0, tzinfo=UTC))
            for day in (5, 7)
        ], "The version should apply from the contract start (Monday) to the contract end (Thursday)")

    def test_timezone_only_localizes_without_shifting_hours(self):
        """The calendar's naive hours represent wall-clock time in the employee's own timezone:
        changing the employee's tz must not shift the hours, only change the attached tzinfo."""
        employee = self.env['hr.employee'].create({
            'name': 'New York employee',
            'tz': 'America/New_York',
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
            'resource_calendar_id': self.full_time_calendar.id,
        })
        result = employee._attendance_intervals(self.monday, self.sunday)[employee]
        start, _stop, _attendance = next(iter(result))
        self.assertEqual((start.hour, start.minute), (8, 0), "Wall-clock hour must stay 8:00, not shift with the timezone")
        self.assertEqual(str(start.tzinfo), 'America/New_York')

    def test_employee_spanning_two_versions_with_different_calendars(self):
        """When an employee changes calendar mid-period (new hr.version), _attendance_intervals
        must use each calendar exactly on its own version's date range, switching precisely on the
        version's date_version boundary."""
        # A daily (every week day) 9-12 calendar, distinct from self.part_time_calendar (which only
        # works Mon/Wed/Fri), so the switch is directly visible on the boundary day itself.
        second_calendar = self.env['resource.calendar'].create({
            'name': 'Every day mornings',
            'attendance_ids': [Command.clear()] + [
                Command.create({'dayofweek': str(day), 'hour_from': 9, 'hour_to': 12})
                for day in range(5)
            ],
        })
        employee = self.env['hr.employee'].create({
            'name': 'Multi version employee',
            'tz': 'UTC',
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
            'resource_calendar_id': self.full_time_calendar.id,
        })
        # New version starting Thursday 2026-01-08, same contract, different calendar.
        employee.create_version({
            'date_version': date(2026, 1, 8),
            'resource_calendar_id': second_calendar.id,
        })

        result = self._times(employee, self.monday, self.sunday)
        self.assertEqual(result, [
            # Monday, Tuesday, Wednesday: still on the full time calendar (version 1)
            (datetime(2026, 1, 5, 8, 0, tzinfo=UTC), datetime(2026, 1, 5, 12, 0, tzinfo=UTC)),
            (datetime(2026, 1, 5, 13, 0, tzinfo=UTC), datetime(2026, 1, 5, 17, 0, tzinfo=UTC)),
            (datetime(2026, 1, 6, 8, 0, tzinfo=UTC), datetime(2026, 1, 6, 12, 0, tzinfo=UTC)),
            (datetime(2026, 1, 6, 13, 0, tzinfo=UTC), datetime(2026, 1, 6, 17, 0, tzinfo=UTC)),
            (datetime(2026, 1, 7, 8, 0, tzinfo=UTC), datetime(2026, 1, 7, 12, 0, tzinfo=UTC)),
            (datetime(2026, 1, 7, 13, 0, tzinfo=UTC), datetime(2026, 1, 7, 17, 0, tzinfo=UTC)),
            # Thursday, Friday: switched to the second calendar (version 2), mornings only
            (datetime(2026, 1, 8, 9, 0, tzinfo=UTC), datetime(2026, 1, 8, 12, 0, tzinfo=UTC)),
            (datetime(2026, 1, 9, 9, 0, tzinfo=UTC), datetime(2026, 1, 9, 12, 0, tzinfo=UTC)),
        ], "The calendar switch should take effect exactly on the new version's date_version")

    def test_employee_spanning_two_versions_with_separate_contracts(self):
        """Same as above, but the 2 versions belong to 2 distinct contracts with a gap in between:
        the gap period must not produce any attendance interval."""
        employee = self.env['hr.employee'].create({
            'name': 'Two contracts employee',
            'tz': 'UTC',
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
            'contract_date_end': date(2026, 1, 6),  # Contract 1 ends Tuesday
            'resource_calendar_id': self.full_time_calendar.id,
        })
        employee.create_version({
            'date_version': date(2026, 1, 9),
            'contract_date_start': date(2026, 1, 9),  # Contract 2 starts Friday: gap on Jan 7-8
            'resource_calendar_id': self.part_time_calendar.id,
        })

        result = self._times(employee, self.monday, self.sunday)
        self.assertEqual(result, [
            (datetime(2026, 1, 5, 8, 0, tzinfo=UTC), datetime(2026, 1, 5, 12, 0, tzinfo=UTC)),
            (datetime(2026, 1, 5, 13, 0, tzinfo=UTC), datetime(2026, 1, 5, 17, 0, tzinfo=UTC)),
            (datetime(2026, 1, 6, 8, 0, tzinfo=UTC), datetime(2026, 1, 6, 12, 0, tzinfo=UTC)),
            (datetime(2026, 1, 6, 13, 0, tzinfo=UTC), datetime(2026, 1, 6, 17, 0, tzinfo=UTC)),
            (datetime(2026, 1, 9, 9, 0, tzinfo=UTC), datetime(2026, 1, 9, 12, 0, tzinfo=UTC)),
        ], "No attendance should be found during the gap between the two contracts (Jan 7-8)")

    def test_adjacent_leaves_stay_distinct(self):
        """A morning and an afternoon leave touching each other are two leave intervals, each
        carrying its own leave, as with resource.calendar._leave_intervals_batch."""
        employee = self.env['hr.employee'].create({
            'name': 'Half days employee',
            'tz': 'UTC',
            'date_version': date(2026, 1, 1),
            'resource_calendar_id': self.full_time_calendar.id,
        })
        morning, afternoon = self.env['resource.calendar.leaves'].create([{
            'name': name,
            'resource_id': employee.resource_id.id,
            'date_from': datetime(2026, 1, 5, hour_from),
            'date_to': datetime(2026, 1, 5, hour_to),
        } for name, hour_from, hour_to in (('Morning', 8, 12), ('Afternoon', 12, 16))])
        intervals = employee._leave_intervals(self.monday, self.sunday)[employee]
        self.assertEqual(list(intervals), [
            (datetime(2026, 1, 5, 8, 0, tzinfo=UTC), datetime(2026, 1, 5, 12, 0, tzinfo=UTC), morning),
            (datetime(2026, 1, 5, 12, 0, tzinfo=UTC), datetime(2026, 1, 5, 16, 0, tzinfo=UTC), afternoon),
        ])

    @freeze_time('2026-01-05 10:00:00')
    def test_employee_without_calendar_is_never_working_now(self):
        """Only employees with a working schedule can be expected to work now."""
        employees = self.env['hr.employee'].create([{
            'name': name,
            'tz': 'UTC',
            'date_version': date(2026, 1, 1),
            'resource_calendar_id': self.full_time_calendar.id,
        } for name in ('Full time', 'No calendar')])
        employees[1].resource_calendar_id = False
        self.assertEqual(employees._get_employee_working_now(), employees[0].ids)

    def test_global_leaves_of_the_company_and_calendar_only(self):
        """A resource gets the global leaves of its company that apply to its calendar or to every
        calendar, not those of another company or restricted to another calendar."""
        employee = self._employee(self.full_time_calendar)
        other_company = self.env['res.company'].create({'name': 'Other company'})
        own, _other_company, _other_calendar = self.env['resource.calendar.leaves'].create([{
            'name': 'Company holiday',
            'date_from': datetime(2026, 1, 5, 8),
            'date_to': datetime(2026, 1, 5, 17),
        }, {
            'name': 'Holiday of another company',
            'company_id': other_company.id,
            'date_from': datetime(2026, 1, 6, 8),
            'date_to': datetime(2026, 1, 6, 17),
        }, {
            'name': 'Holiday of another calendar',
            'calendar_id': self.part_time_calendar.id,
            'date_from': datetime(2026, 1, 7, 8),
            'date_to': datetime(2026, 1, 7, 17),
        }])
        self.assertEqual(list(employee._leave_intervals(self.monday, self.sunday)[employee]), [
            (datetime(2026, 1, 5, 8, tzinfo=UTC), datetime(2026, 1, 5, 17, tzinfo=UTC), own),
        ])

    def test_global_leave_across_versions_is_one_interval(self):
        """A global leave over a change of version is cut at the boundary, then joined back."""
        employee = self._employee(self.full_time_calendar)
        employee.create_version({'date_version': date(2026, 1, 8), 'resource_calendar_id': self.part_time_calendar.id})
        leave = self.env['resource.calendar.leaves'].create({
            'name': 'Company holiday',
            'date_from': datetime(2026, 1, 7, 8),
            'date_to': datetime(2026, 1, 9, 17),
        })
        self.assertEqual(list(employee._leave_intervals(self.monday, self.sunday)[employee]), [
            (datetime(2026, 1, 7, 8, tzinfo=UTC), datetime(2026, 1, 9, 17, tzinfo=UTC), leave),
        ])

    @freeze_time('2026-01-05 10:00:00')
    def test_working_now_ignores_own_time_off(self):
        """An employee on time off is still expected to work now (``hr_presence`` then shows them
        absent), but not during a company holiday."""
        employee = self._employee(self.full_time_calendar)
        self.env['resource.calendar.leaves'].create({
            'name': 'Time off',
            'resource_id': employee.resource_id.id,
            'date_from': datetime(2026, 1, 5, 8),
            'date_to': datetime(2026, 1, 5, 17),
        })
        self.assertEqual(employee._get_employee_working_now(), employee.ids)
        self.env['resource.calendar.leaves'].create({
            'name': 'Company holiday',
            'date_from': datetime(2026, 1, 5, 8),
            'date_to': datetime(2026, 1, 5, 17),
        })
        self.assertEqual(employee._get_employee_working_now(), [])
