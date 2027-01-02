# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime
from freezegun import freeze_time

from odoo.exceptions import AccessError, ValidationError

from odoo.tests import new_test_user

from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon


class TestHrWorkEntryType(TestHrHolidaysCommon):

    def test_count_as(self):
        employee = self.env['hr.employee'].create({'name': 'Test Employee'})

        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Paid Time Off',
            'code': 'Paid Time Off',
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        with self.assertRaises(ValidationError):
            work_entry_type.allow_request_on_top = True

        worked_work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Worked Time',
            'code': 'Worked Time',
            'count_as': 'working_time',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        with self.assertRaises(ValidationError):
            worked_work_entry_type.elligible_for_accrual_rate = False

        leave_0 = self.env['hr.leave'].create({
            'name': 'Remote Work',
            'employee_id': employee.id,
            'work_entry_type_id': worked_work_entry_type.id,
            'request_date_from': '2025-09-01',  # Monday
            'request_date_to': '2025-09-05',
        })
        self.assertEqual(
            self.env['resource.calendar.leaves'].search([('holiday_id', '=', leave_0.id)]).count_as,
            'working_time',
        )
        with freeze_time('2025-09-03 13:00:00'):
            employee._compute_leave_status()
            # time off counted as working time does not make the employee away
            self.assertFalse(employee.is_absent)
            self.assertFalse(employee.leave_date_from)
            self.assertFalse(employee.leave_date_to)
            self.assertFalse(employee.current_work_entry_type_id)
            self.assertNotIn(employee, self.env['hr.employee'].search([('is_absent', '=', True)]))

        # leaves overlap between time on and time off is allowed even without allow_request_on_top
        leave_1 = self.env['hr.leave'].create({
                'name': 'Doctor Appointment',
                'employee_id': employee.id,
                'work_entry_type_id': work_entry_type.id,
                'request_date_from': '2025-09-03',
                'request_date_to': '2025-09-03',
        })
        with self.assertRaises(ValidationError):
            self.env['hr.leave'].create({
                'name': 'Doctor Appointment',
                'employee_id': employee.id,
                'work_entry_type_id': work_entry_type.id,
                'request_date_from': '2025-09-03',
                'request_date_to': '2025-09-03',
            })

        self.assertEqual(
            self.env['resource.calendar.leaves'].search([('holiday_id', '=', leave_1.id)]).count_as,
            'absence'
        )
        with freeze_time('2025-09-03 13:00:00'):
            employee._compute_leave_status()
            self.assertTrue(employee.is_absent)
            self.assertEqual(employee.leave_date_from, leave_1.request_date_from)
            # back on the next day: the remote work does not keep the employee away
            self.assertEqual(employee.leave_date_to, date(2025, 9, 4))
            employee.invalidate_recordset(['current_work_entry_type_id'])
            self.assertEqual(employee.current_work_entry_type_id, work_entry_type)

        with freeze_time('2025-09-04 13:00:00'):
            employee._compute_leave_status()
            self.assertFalse(employee.is_absent)

    def test_type_creation_right(self):
        # HrUser creates some holiday statuses -> crash because only HrManagers should do this
        with self.assertRaises(AccessError):
            self.env['hr.work.entry.type'].with_user(self.user_hruser_id).create({
                'name': 'UserCheats',
                'requires_allocation': False,
                'request_unit': 'day',
                'unit_of_measure': 'day',
            })

    def test_users_tz_shift_back(self):
        """This test follows closely related bug report and simulates its situation.
        We're located in Saipan (GMT+10) and we allocate some employee a leave from 19Aug-20Aug.
        Then we simulate opening the employee's calendar and attempting to allocate 21August.
        We should not get any valid allocation there as is it outsite of valid alocation period.

        2024-08-19      2024-08-20        2024-08-21
        ────┬─────────────────┬─────────────────┬─────►
            └─────────────────┘             requested
          Valid allocation period              day
        """
        employee = self.env['hr.employee'].create({'name': 'Test Employee'})
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Leave',
            'code': 'Test Leave',
            'request_unit': 'day',
            'unit_of_measure': 'day',
            })

        self.env['hr.leave.allocation'].sudo().create({
            'state': 'confirm',
            'work_entry_type_id': work_entry_type.id,
            'employee_id': employee.id,
            'date_from': '2024-08-19',
            'date_to': '2024-08-20',
        })

        work_entry_types = self.env['hr.work.entry.type'].with_context(
            default_date_from='2024-08-20 21:00:00',
            default_date_to='2024-08-21 09:00:00',
            tz='Pacific/Saipan',
            employee_id=employee.id,
            ).search([('has_valid_allocation', '=', True)], limit=1)

        self.assertFalse(work_entry_types, "Got valid leaves outside vaild period")

    def test_valid_allocations_are_approved(self):
        """An allocation to approve does not make its type requestable"""
        employee = self.env['hr.employee'].create({'name': 'Test Employee'})
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Accrued Leave',
            'code': 'Accrued Leave',
            'requires_allocation': True,
            'allocation_validation_type': 'hr',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        accrual_plan = self.env['hr.leave.accrual.plan'].create({
            'name': 'Accrual Plan',
            'work_entry_type_id': work_entry_type.id,
        })
        allocation = self.env['hr.leave.allocation'].with_context(allocation_skip_auto_approve=True).create({
            'name': 'Accrual allocation',
            'accrual_plan_id': accrual_plan.id,
            'employee_id': employee.id,
            'work_entry_type_id': work_entry_type.id,
            'date_from': date(2024, 1, 1),
            'number_of_days': 0,
        })
        self.assertEqual(allocation.state, 'confirm')
        self.assertFalse(work_entry_type.get_work_entry_types_with_valid_allocations(
            date(2024, 6, 3), date(2024, 6, 3), employee.id))
        allocation.action_approve()
        self.assertEqual(work_entry_type.get_work_entry_types_with_valid_allocations(
            date(2024, 6, 3), date(2024, 6, 3), employee.id), work_entry_type)

    def test_calendar_duration_excluding_public_holidays(self):
        """Test calendar duration calculation excluding public holidays"""

        calendar_work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Time Off (Exclude PH)',
            'code': 'Test Time Off 1',
            'requires_allocation': False,
            'count_days_as': 'calendar',
            'include_public_holidays_in_duration': False,
        })

        self.env['resource.calendar.leaves'].create({
            'name': 'Public Holiday',
            'date_from': datetime(2024, 6, 3, 0, 0, 0),
            'date_to': datetime(2024, 6, 3, 23, 59, 59),
            'calendar_id': False,
            'company_id': self.env.company.id,
        })

        leave = self.env['hr.leave'].create({
            'employee_id': self.employee_hruser_id,
            'work_entry_type_id': calendar_work_entry_type.id,
            'request_date_from': date(2024, 6, 1),
            'request_date_to': date(2024, 6, 7),
        })

        days, hours = leave._get_durations()[leave.id]
        self.assertEqual(days, 6, "Duration should exclude 1 public holiday, resulting in 6 days")
        self.assertEqual(hours, 48, "Duration should be 6 * 8 hours when excluding public holidays")

    def test_calendar_duration_including_public_holidays(self):
        """Test calendar duration calculation including public holidays"""

        calendar_work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Time Off (Include PH)',
            'code': 'Test Time Off 2',
            'requires_allocation': False,
            'count_days_as': 'calendar',
            'include_public_holidays_in_duration': True,
        })

        self.env['resource.calendar.leaves'].create({
            'name': 'Public Holiday',
            'date_from': datetime(2024, 6, 3, 0, 0, 0),
            'date_to': datetime(2024, 6, 3, 23, 59, 59),
            'calendar_id': False,
            'company_id': self.env.company.id,
        })

        leave = self.env['hr.leave'].create({
            'employee_id': self.employee_hruser_id,
            'work_entry_type_id': calendar_work_entry_type.id,
            'request_date_from': date(2024, 6, 1),
            'request_date_to': date(2024, 6, 7),
        })

        days, hours = leave._get_durations()[leave.id]
        self.assertEqual(days, 7, "Duration should include all 7 days even with public holiday")
        self.assertEqual(hours, 56, "Duration should be 7 * 8 hours when including public holidays")

    def test_calendar_duration_hours_public_holidays_and_weekend(self):
        """Hourly 'calendar days' leaves count the weekend days around public holidays"""
        calendar_work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Time Off (Hourly Calendar)',
            'code': 'Test Time Off 7',
            'requires_allocation': False,
            'count_days_as': 'calendar',
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
        })
        utc_employee, tokyo_employee = self.env['hr.employee'].create([{
            'name': f'Employee {tz}',
            'tz': tz,
            'resource_calendar_id': self.company.resource_calendar_id.id,
        } for tz in ('UTC', 'Asia/Tokyo')])
        self.env['resource.calendar.leaves'].create({
            'name': 'Public Holiday',
            'date_from': datetime(2024, 5, 3, 0, 0, 0),  # Friday
            'date_to': datetime(2024, 5, 3, 23, 59, 59),
            'calendar_id': False,
            'company_id': utc_employee.company_id.id,
        })
        # Thursday to Monday: the public holiday is not counted, Saturday and Sunday are
        leave = self.env['hr.leave'].create({
            'employee_id': utc_employee.id,
            'work_entry_type_id': calendar_work_entry_type.id,
            'request_date_from': date(2024, 5, 2),
            'request_date_to': date(2024, 5, 6),
            'request_hour_from': 8,
            'request_hour_to': 17,
        })
        self.assertEqual(leave._get_durations()[leave.id], (4, 32))
        # a Saturday morning starts on Friday in UTC
        leave = self.env['hr.leave'].create({
            'employee_id': tokyo_employee.id,
            'work_entry_type_id': calendar_work_entry_type.id,
            'request_date_from': date(2024, 5, 11),
            'request_date_to': date(2024, 5, 11),
            'request_hour_from': 8,
            'request_hour_to': 12,
        })
        self.assertEqual(leave._get_durations()[leave.id], (0.5, 4))

    def test_calendar_duration_without_employee(self):
        """Duration of a 'calendar days' leave that has no employee yet

        This is the state of the form view when it is opened: no employee is set
        yet, so the leave is not part of the batched per-employee mappings and the
        calendar branch used to raise a KeyError. It has to fall back on the
        company calendar computation instead.
        """
        calendar_work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Time Off (No Employee)',
            'code': 'Test Time Off 5',
            'requires_allocation': False,
            'count_days_as': 'calendar',
            'request_unit': 'hour',
        })
        working_work_entry_type = calendar_work_entry_type.copy({
            'name': 'Test Time Off (No Employee, Working)',
            'code': 'Test Time Off 6',
            'count_days_as': 'working',
        })

        values = {
            'request_date_from': date(2024, 6, 3),
            'request_date_to': date(2024, 6, 3),
            'request_hour_from': 8,
            'request_hour_to': 12,
        }
        # this simulates opening a form with new employee ,
        # because here .new() creates an unsaved record with a NewId, the same thing the web client works with when you open the form before filling anything in.
        calendar_leave = self.env['hr.leave'].new(
            dict(values, work_entry_type_id=calendar_work_entry_type.id))

        working_leave = self.env['hr.leave'].new(
            dict(values, work_entry_type_id=working_work_entry_type.id))

        # in case of traceback this would fail first
        days, hours = calendar_leave._get_durations()[calendar_leave.id]
        self.assertTrue(hours, "Duration should be computed from the company calendar")
        self.assertEqual(
            (days, hours),
            working_leave._get_durations()[working_leave.id],
            "Without an employee, the duration falls back on the company calendar in both modes")

    def test_count_days_as_working_days(self):
        """Test duration calculation when count_days_as is worked days"""
        working_work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Time Off',
            'code': 'Test Time Off 3',
            'requires_allocation': False,
            'count_days_as': 'working',
        })
        leave = self.env['hr.leave'].create({
            'employee_id': self.employee_hruser_id,
            'work_entry_type_id': working_work_entry_type.id,
            'request_date_from': date(2024, 6, 1),
            'request_date_to': date(2024, 6, 7),
        })

        days, hours = leave._get_durations()[leave.id]
        self.assertEqual(days, 5, "Working days should exclude weekends")
        self.assertEqual(hours, 40, "Working hours should be 5 * 8 hours")

    def test_belgian_compensatory_rest_counts_working_days(self):
        """A compensatory rest day of the reduction of working time (019.00, 181.00) is a whole planned day: from
        Friday to Monday, the weekend is not taken."""
        for xmlid in ('l10n_be_work_entry_type_paid_compensatory_rest', 'l10n_be_work_entry_type_unpaid_compensatory_rest'):
            with self.subTest(xmlid=xmlid):
                work_entry_type = self.env.ref(f'hr_work_entry.{xmlid}')
                leave = self.env['hr.leave'].new({
                    'employee_id': self.employee_hruser_id,
                    'work_entry_type_id': work_entry_type.id,
                    'request_date_from': date(2024, 6, 7),
                    'request_date_to': date(2024, 6, 10),
                })
                days, hours = leave._get_durations()[leave.id]
                self.assertEqual((days, hours), (2, 16), "Two working days of 8 hours, the weekend excluded")

    def test_belgian_absences_without_allocation(self):
        """The Belgian absences that are no entitlement (justified or unjustified absence, absence during the notice,
        time credit, hours not worked but paid, breast-feeding breaks) are requested without any allocation."""
        xmlids = (
            'l10n_be_work_entry_type_justified_reason_unpaid',  # 154.00
            'l10n_be_work_entry_type_unjustified_reason',  # 155.00
            'l10n_be_work_entry_type_solicitation_time_off',  # 022.00
            'l10n_be_work_entry_type_credit_time',  # 147.00
            'l10n_be_work_entry_type_justified_reason_paid',  # 020.20
            'l10n_be_work_entry_type_breast_feeding',  # 146.00
        )
        # one weekday each, from Monday 3 June 2024
        for day, xmlid in zip((3, 4, 5, 6, 7, 10), xmlids, strict=True):
            with self.subTest(xmlid=xmlid):
                leave = self.env['hr.leave'].create({
                    'employee_id': self.employee_hruser_id,
                    'work_entry_type_id': self.env.ref(f'hr_work_entry.{xmlid}').id,
                    'request_date_from': date(2024, 6, day),
                    'request_date_to': date(2024, 6, day),
                })
                self.assertTrue(leave.number_of_hours)

    def test_change_count_days_as(self):
        """Changing count_days_as after leave is validated should raise ValidationError"""
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Time Off',
            'code': 'Test Time Off 4',
            'requires_allocation': False,
            'count_days_as': 'working',
        })

        work_entry_type.count_days_as = 'calendar'

        leave = self.env['hr.leave'].create({
            'employee_id': self.employee_hruser_id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': date(2024, 7, 1),
            'request_date_to': date(2024, 7, 5),
        })
        leave.action_approve()

        with self.assertRaises(ValidationError):
            work_entry_type.count_days_as = 'working'

    # --- _get_durations branch coverage --------------------------------------
    # _get_durations dispatches on (has an employee, count_days_as, request
    # unit) into five mutually exclusive branches. The tests above already pin
    # the employee-less branch and the whole day "calendar days" one. These pin
    # the partial day paths: the weekend adjustment of a "calendar days" leave,
    # the flexible employee shortcut, and the generic resource computation.

    def _duration_employee(self, name, resource_calendar_id=None):
        """Employee used by the duration tests, with a pinned timezone.

        The partial day computation compares `leave.date_from.date()`, which is
        UTC, with dates built from the naive `request_date_from`. Leaving the
        resource timezone to whatever the environment provides makes those two
        fall on different days depending on the machine running the test.
        """
        values = {'name': name, 'company_id': self.company.id}
        if resource_calendar_id is not None:
            values['resource_calendar_id'] = resource_calendar_id
        employee = self.env['hr.employee'].create(values)
        employee.resource_id.tz = 'Europe/Brussels'
        return employee

    def _hourly_work_entry_type(self, code, count_days_as):
        return self.env['hr.work.entry.type'].create({
            'name': code,
            'code': code,
            'requires_allocation': False,
            'count_days_as': count_days_as,
            'request_unit': 'hour',
        })

    def test_duration_partial_day_on_working_day(self):
        """A partial day on a working day: both counting modes agree.

        Wednesday 2024-06-05, 09:00 -> 12:00 Brussels, on the standard 40h/week
        schedule. "Calendar days" goes through the partial day branch, finds no
        non working day to compensate, and keeps the resource result; "working
        days" reaches the same result through the generic branch.

        A request in hours counts the share of the day's work hours it takes:
        3 of the 8 hours of that Wednesday.
        """
        calendar_leave = self.env['hr.leave'].create({
            'employee_id': self._duration_employee('Calendar Wednesday').id,
            'work_entry_type_id': self._hourly_work_entry_type('DUR_CAL_WD', 'calendar').id,
            'request_date_from': date(2024, 6, 5),
            'request_date_to': date(2024, 6, 5),
            'request_hour_from': 9,
            'request_hour_to': 12,
        })
        working_leave = self.env['hr.leave'].create({
            'employee_id': self._duration_employee('Working Wednesday').id,
            'work_entry_type_id': self._hourly_work_entry_type('DUR_WRK_WD', 'working').id,
            'request_date_from': date(2024, 6, 5),
            'request_date_to': date(2024, 6, 5),
            'request_hour_from': 9,
            'request_hour_to': 12,
        })

        self.assertEqual(calendar_leave._get_durations()[calendar_leave.id], (0.375, 3.0))
        self.assertEqual(
            working_leave._get_durations()[working_leave.id], (0.375, 3.0),
            "On a working day both counting modes give the same duration")

    def test_duration_partial_day_on_weekend(self):
        """A partial day on a Saturday: this is where the modes diverge.

        Saturday 2024-06-08 is not in the schedule, so the resource computation
        returns nothing and the entire "calendar days" duration comes from the
        non working day adjustment:

            day_hours = min(day_end, request_hour_to) - max(day_start, request_hour_from)

        with (day_start, day_end) == (8.0, 16.0), the 8h day centred on noon that
        `_get_hours_for_date(..., count_non_working_days=True)` returns for an
        employee whose calendar declares 8 hours a day. That is 12 - 9 = 3 hours.

        Note that this branch prorates the day (`day_hours / hours_per_day`,
        3 / 8 = 0.375) where the resource computation used on a working day snaps
        to a half or a full day. The very same three hour request is therefore
        worth half a day on the Wednesday and 0.375 day on the Saturday. This is
        not what the refactor introduced, it is pinned here as it stands.

        Counted as working days the same request is worth no day at all; it still
        reports its hours because the type counts as working time.
        """
        calendar_leave = self.env['hr.leave'].create({
            'employee_id': self._duration_employee('Calendar Saturday').id,
            'work_entry_type_id': self._hourly_work_entry_type('DUR_CAL_WE', 'calendar').id,
            'request_date_from': date(2024, 6, 8),
            'request_date_to': date(2024, 6, 8),
            'request_hour_from': 9,
            'request_hour_to': 12,
        })
        working_leave = self.env['hr.leave'].create({
            'employee_id': self._duration_employee('Working Saturday').id,
            'work_entry_type_id': self._hourly_work_entry_type('DUR_WRK_WE', 'working').id,
            'request_date_from': date(2024, 6, 8),
            'request_date_to': date(2024, 6, 8),
            'request_hour_from': 9,
            'request_hour_to': 12,
        })

        self.assertEqual(
            calendar_leave._get_durations()[calendar_leave.id], (0.375, 3.0),
            "Calendar days count a Saturday like any other day")
        self.assertEqual(
            working_leave._get_durations()[working_leave.id], (0, 3.0),
            "Working days count no day outside the schedule, only the hours")

    def test_duration_partial_day_flexible_employee(self):
        """A flexible employee takes the single day shortcut.

        With no working schedule the employee has no interval to intersect, so
        the duration is the requested window itself and the day count is that
        window over a 24h day: 3 / 24 = 0.125. The custom hours unit means the
        result is left unrounded.
        """
        flexible_calendar = self.env['resource.calendar'].create({
            'name': 'Flexible',
            'company_id': self.company.id,
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 0,
            'hours_per_day': 0,
        })
        employee = self._duration_employee('Flexible', resource_calendar_id=flexible_calendar.id)
        self.assertTrue(
            employee.sudo()._is_flexible(),
            "This test is only meaningful for an employee without a schedule")

        leave = self.env['hr.leave'].create({
            'employee_id': employee.id,
            'work_entry_type_id': self._hourly_work_entry_type('DUR_FLEX', 'working').id,
            'request_date_from': date(2024, 6, 5),
            'request_date_to': date(2024, 6, 5),
            'request_hour_from': 9,
            'request_hour_to': 12,
        })

        self.assertEqual(leave._get_durations()[leave.id], (0.125, 3.0))

    def test_group_time_off_wizard_time_types(self):
        """ The group time off only proposes the time types selectable in time off, except to the
        time off administrators """
        not_selectable_type = self.env['hr.work.entry.type'].create({
            'name': 'Not Selectable',
            'code': 'Not Selectable',
            'requires_allocation': False,
            'time_off_selectable': False,
            'country_id': self.env.company.country_id.id,
        })
        for user, expected in ((self.user_responsible, False), (self.user_hrmanager, True)):
            wizard = self.env['hr.leave.generate.multi.wizard'].with_user(user).new({})
            self.assertEqual(not_selectable_type in wizard.allowed_work_entry_type_ids._origin, expected)

    def test_allow_request_on_top_on_absence(self):
        """A type allowing requests on top cannot become an absence."""
        leave_type = self.env['hr.work.entry.type'].create({
            'name': 'Training',
            'code': 'TEST001',
            'count_as': 'working_time',
            'allow_request_on_top': True,
        })
        with self.assertRaises(ValidationError):
            leave_type.count_as = 'absence'

    @freeze_time('2026-06-01')
    def test_time_off_time_types_sorted_by_allocation(self):
        """The time types of a time off list the ones with an allocation first, then by sequence and code"""
        allocated, variant, not_allocated, generic, used_up, common = self.env['hr.work.entry.type'].create([
            {'name': 'Allocated', 'code': 'ZZZ.00', 'sequence': 25, 'requires_allocation': True},
            {'name': 'Variant', 'code': 'AAA.08', 'sequence': 25, 'requires_allocation': False},
            {'name': 'Not Allocated', 'code': 'AAA.04', 'sequence': 25, 'requires_allocation': True},
            {'name': 'Generic', 'code': 'AAA.00', 'sequence': 25, 'requires_allocation': False},
            {'name': 'Used Up', 'code': 'AAA.02', 'sequence': 25, 'requires_allocation': True,
             'leave_validation_type': 'no_validation', 'request_unit': 'day', 'unit_of_measure': 'day'},
            {'name': 'Common', 'code': 'BBB.00', 'sequence': 2, 'requires_allocation': False},
        ])
        self.env['hr.leave.allocation'].create([{
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': number_of_days,
            'date_from': date(2026, 1, 1),
        } for work_entry_type, number_of_days in ((allocated, 10), (used_up, 1))])
        self.env['hr.leave'].create({
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': used_up.id,
            'request_date_from': date(2026, 6, 2),
            'request_date_to': date(2026, 6, 2),
        })
        types = allocated | variant | not_allocated | generic | used_up | common
        WorkEntryType = self.env['hr.work.entry.type'].with_context(employee_id=self.employee_emp_id)
        self.assertFalse(WorkEntryType.browse(used_up.id).has_valid_allocation)
        time_off_context = self.env['hr.leave']._fields['work_entry_type_id'].context

        self.assertEqual(
            WorkEntryType.with_context(**time_off_context).search([('id', 'in', types.ids)]).ids,
            (used_up | allocated | common | generic | not_allocated | variant).ids,
        )
        self.assertEqual(
            WorkEntryType.with_context(employee_id=False, **time_off_context).search([('id', 'in', types.ids)]).ids,
            (common | generic | used_up | not_allocated | variant | allocated).ids,
            "No employee selected yet",
        )
        self.assertEqual(
            WorkEntryType.search([('id', 'in', types.ids)])[:1], common,
            "Outside of a time off, the time types keep their sequence order",
        )

    def test_favorite_types_first(self):
        """ The favorite time types come first, then the others by sequence, with or without an
        employee in the context. On a time off, they also come before the types with an allocation """
        WorkEntryType = self.env['hr.work.entry.type']
        types = WorkEntryType.create([{
            'name': name,
            'code': name,
            'requires_allocation': name == 'Allocated',
            'sequence': sequence,
            'is_favorite': is_favorite,
        } for name, sequence, is_favorite in [
            ('First', 1, False), ('Second', 2, False), ('Allocated', 3, False), ('Favorite', 4, True)]])
        first, second, allocated, favorite = types
        expected = favorite + first + second + allocated
        domain = [('id', 'in', types.ids)]
        self.assertEqual(WorkEntryType.with_context(employee_id=False).search(domain), expected)
        # with an employee, the types are sorted in Python
        with_employee = WorkEntryType.with_context(employee_id=self.employee_emp_id)
        self.assertEqual(with_employee.search(domain), expected)
        # time type dropdown of the time off form
        self.env['hr.leave.allocation'].create({
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': allocated.id,
            'number_of_days': 10,
        })
        time_off = with_employee.with_context(**self.env['hr.leave']._fields['work_entry_type_id'].context)
        self.assertEqual(
            [type_id for type_id, _name in time_off.name_search(domain=domain)],
            (favorite + allocated + first + second).ids,
        )

    def test_default_time_type_favorite_first(self):
        """ A new time off is prefilled with a favorite time type, even if others have a lower sequence """
        _not_favorite, favorite = self.env['hr.work.entry.type'].create([{
            'name': name,
            'code': name,
            'country_id': self.employee_emp.company_id.country_id.id,
            'requires_allocation': False,
            'time_off_selectable': True,
            'sequence': sequence,
            'is_favorite': is_favorite,
        } for name, sequence, is_favorite in [('Not Favorite', -2, False), ('Favorite', -1, True)]])
        defaults = self.env['hr.leave'].with_context(default_employee_id=self.employee_emp_id).default_get(
            ['employee_id', 'work_entry_type_id'])
        self.assertEqual(defaults['work_entry_type_id'], favorite.id)

    def test_belgian_default_favorites(self):
        """ The Belgian time types used daily are favorites by default, without the Belgian payroll """
        favorites = self.env['hr.work.entry.type'].search([
            ('is_favorite', '=', True),
            ('country_id', '=', self.env.ref('base.be').id),
        ])
        self.assertCountEqual(favorites.mapped('code'), [
            '000.02', '000.03', '000.05', '002.00', '002.08', '007.00', '011.00', '016.00', '019.00', '024.00',
            '046.00', '128.00', '135.00', '142.00', '142.20', '142.49', '142.99', '155.00', '158.00',
        ])

    def test_favorite_only_by_time_off_administrator(self):
        """ Only the Time Off administrators can change the favorite time types, even if other
        users can edit the time types """
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Paid Time Off',
            'code': 'Paid Time Off',
            'requires_allocation': False,
        })
        hr_manager = new_test_user(self.env, login='hr_manager', groups='base.group_user,hr.group_hr_manager')
        with self.assertRaises(AccessError):
            work_entry_type.with_user(hr_manager).is_favorite = True
        with self.assertRaises(AccessError):
            self.env['hr.work.entry.type'].with_user(hr_manager).create({
                'name': 'Favorite Time Off',
                'code': 'Favorite Time Off',
                'requires_allocation': False,
                'is_favorite': True,
            })
        # nor through a default value
        with self.assertRaises(AccessError):
            self.env['hr.work.entry.type'].with_user(hr_manager).with_context(default_is_favorite=True).create({
                'name': 'Favorite Time Off',
                'code': 'Favorite Time Off',
                'requires_allocation': False,
            })
        # the other fields stay editable
        work_entry_type.with_user(hr_manager).name = 'Legal Leave'
        work_entry_type.with_user(self.user_hrmanager).is_favorite = True
        self.assertTrue(work_entry_type.is_favorite)
        # a copy does not keep the favorite
        self.assertFalse(work_entry_type.copy().is_favorite)
