# Part of Odoo. See LICENSE file for full copyright and licensing details.

import time
from datetime import date, datetime, timedelta
from dateutil.relativedelta import relativedelta
from freezegun import freeze_time
from psycopg2 import IntegrityError

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, reports as test_reports, tagged
from odoo.tools import date_utils, mute_logger

from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon


@tagged('negative_time_off')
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
            self.assertFalse(employee.is_absent)
            self.assertEqual(employee.leave_date_from, leave_0.request_date_from)
            self.assertEqual(employee.leave_date_to, employee._get_first_working_interval_batch({employee.id: leave_0.date_to}).get(employee.id).date())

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

        with freeze_time('2025-09-04 13:00:00'):
            employee._compute_leave_status()
            self.assertFalse(employee.is_absent)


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

        The resource computation does not prorate the day: per
        `_get_attendance_intervals_days_data`, a day worth 3/4 of the theoretical
        day or less counts as half a day, above that as a full one. 3 hours is
        below 8 * 3 / 4, hence half a day for 3 hours.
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

        self.assertEqual(calendar_leave._get_durations()[calendar_leave.id], (0.5, 3.0))
        self.assertEqual(
            working_leave._get_durations()[working_leave.id], (0.5, 3.0),
            "On a working day both counting modes give the same duration")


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

    def test_work_entry_type_display_and_version_schedule_helpers(self):
        from odoo.addons.hr_holidays.controllers.webmanifest import WebManifest
        self.assertTrue(WebManifest()._has_share_target())

        # Cover hr_work_entry_type._compute_remaining_leaves_label early continue and display_name with country
        country_q = self.env['res.country'].create({'name': 'Display Country', 'code': 'Q9'})
        self.external_company.country_id = country_q
        typed, generic = self.env['hr.work.entry.type'].create([
            {'name': 'Typed Leave', 'code': 'TYPED_DISP', 'requires_allocation': False, 'country_id': country_q.id},
            {'name': 'Generic Leave', 'code': 'GEN_DISP', 'requires_allocation': False, 'country_id': False},
        ])
        self.assertFalse(typed.remaining_leaves_label)
        multi_ctx = {'allowed_company_ids': [self.company.id, self.external_company.id]}
        (typed | generic).with_context(**multi_ctx).invalidate_recordset(['display_name'])
        self.assertIn('Display Country', typed.with_context(**multi_ctx).display_name)
        self.assertIn('Generic', generic.with_context(**multi_ctx).display_name)

        # Cover hr_leave_display_name_mixin (hide_employee + scale='month' + <= 1 day)
        leave = self.env['hr.leave'].create({
            'name': 'One Day',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': generic.id,
            'request_date_from': date(2025, 9, 3),
            'request_date_to': date(2025, 9, 3),
        })
        self.assertTrue(
            leave.with_context(hide_employee_name=True, group_by=['employee_id'], scale='month').display_name
        )

        # Cover hr_version._action_trigger_accrual_plan_working_schedule unlinking previous_allocation
        alloc_type = self.env['hr.work.entry.type'].create({
            'name': 'Alloc Type', 'code': 'ALLOC_WS', 'requires_allocation': True,
        })
        alloc = self.env['hr.leave.allocation'].create({
            'name': 'Previous Schedule Alloc',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': alloc_type.id,
            'number_of_days': 1,
        })
        self.employee_emp.version_id.allocation_from_working_schedule_id = alloc
        self.employee_emp.version_id._action_trigger_accrual_plan_working_schedule()
        self.assertFalse(alloc.exists())

    @mute_logger('odoo.addons.base.models.ir_access', 'odoo.models')
    def test_01_leave_request_flow_limited(self):
        """ Testing leave request flow: limited type of leave request """
        with freeze_time('2022-01-15'):
            Requests = self.env['hr.leave']
            Allocations = self.env['hr.leave.allocation']
            HolidaysStatus = self.env['hr.work.entry.type']

            self.admin_employee.tz = "Europe/Brussels"

            work_entry_type_paid_time_off = self.env['hr.work.entry.type'].create({
                'name': 'Paid Time Off',
                'code': 'Paid Time Off',
                'requires_allocation': True,
                'employee_requests': False,
                'allocation_validation_type': 'hr',
                'leave_validation_type': 'both',
                'request_unit': 'day',
                'unit_of_measure': 'day',
            })

            self.env['hr.leave.allocation'].create([
                {
                    'name': 'Paid Time off for David',
                    'work_entry_type_id': work_entry_type_paid_time_off.id,
                    'number_of_days': 20,
                    'employee_id': self.employee_emp_id,
                    'state': 'confirm',
                    'date_from': time.strftime('%Y-%m-01'),
                }, {
                    'name': 'Paid Time off for Admin',
                    'work_entry_type_id': work_entry_type_paid_time_off.id,
                    'number_of_days': 20,
                    'employee_id': self.admin_employee.id,
                    'state': 'confirm',
                    'date_from': time.strftime('%Y-%m-01'),
                }
            ])

            def _check_holidays_status(work_entry_type, employee, ml, lt, rl, vrl):
                result = work_entry_type.get_allocation_data(employee)[employee][0][1]
                self.assertEqual(result['max_leaves'], ml,
                                'hr_holidays: wrong type days computation')
                self.assertEqual(result['leaves_taken'], lt,
                                'hr_holidays: wrong type days computation')
                self.assertEqual(result['remaining_leaves'], rl,
                                'hr_holidays: wrong type days computation')
                self.assertEqual(result['virtual_remaining_leaves'], vrl,
                                'hr_holidays: wrong type days computation')

            # HrManager creates some holiday statuses
            HolidayStatusManagerGroup = HolidaysStatus.with_user(self.user_hrmanager_id)
            HolidayStatusManagerGroup.create({
                'name': 'WithMeetingType',
                'code': 'WithMeetingType',
                'requires_allocation': False,
                'request_unit': 'day',
                'unit_of_measure': 'day',
            })

            self.holidays_status_limited = HolidayStatusManagerGroup.create({
                'name': 'Limited',
                'code': 'Limited',
                'requires_allocation': True,
                'employee_requests': False,
                'allocation_validation_type': 'hr',
                'leave_validation_type': 'both',
                'request_unit': 'day',
                'unit_of_measure': 'day',
            })
            HolidaysEmployeeGroup = Requests.with_user(self.user_employee_id)

            # HrUser allocates some leaves to the employee that are automatically approved
            Allocations.with_user(self.user_hruser_id).create({
                'name': 'Days for limited category',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.holidays_status_limited.id,
                'number_of_days': 2,
                'state': 'confirm',
                'date_from': time.strftime('%Y-%m-01'),
            })
            self.env.flush_all()

            # Checks Employee has effectively some days left
            hol_status_2_employee_group = self.holidays_status_limited.with_user(self.user_employee_id)
            _check_holidays_status(hol_status_2_employee_group, self.employee_emp, 2.0, 0.0, 2.0, 2.0)

            # Employee creates a leave request in the limited category, now that he has some days left
            hol2 = HolidaysEmployeeGroup.create({
                'name': 'Hol22',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.holidays_status_limited.id,
                'request_date_from': (date.today() + relativedelta(days=2)),
                'request_date_to': (date.today() + relativedelta(days=2)),
            })
            self.env.flush_all()
            hol2_user_group = hol2.with_user(self.user_hruser_id)
            # Check left days: - 1 virtual remaining day
            hol_status_2_employee_group.invalidate_model()
            _check_holidays_status(hol_status_2_employee_group, self.employee_emp, 2.0, 0.0, 2.0, 1.0)

            # HrManager validates the second step
            hol2_user_group.with_user(self.user_hrmanager_id).action_approve()
            self.assertEqual(hol2.state, 'validate',
                            'hr_holidays: second validation should lead to validate state')
            # Check left days: - 1 day taken
            hol_status_2_employee_group.invalidate_model(['max_leaves', 'leaves_taken'])
            _check_holidays_status(hol_status_2_employee_group, self.employee_emp, 2.0, 1.0, 1.0, 1.0)

            # HrManager finds an error: he refuses the leave request
            hol2.with_user(self.user_hrmanager_id).action_refuse()
            self.assertEqual(hol2.state, 'refuse',
                            'hr_holidays: refuse should lead to refuse state')
            # Check left days: 2 days left again

            hol_status_2_employee_group.invalidate_model(['max_leaves'])
            _check_holidays_status(hol_status_2_employee_group, self.employee_emp, 2.0, 0.0, 2.0, 2.0)

            self.assertEqual(hol2.state, 'refuse',
                            'hr_holidays: hr_user should not be able to reset a refused leave request')

            employee_id = self.admin_employee.id
            # cl can be of maximum 20 days for admin_emp
            hol3_status = work_entry_type_paid_time_off.with_context(employee_id=employee_id)
            # I assign the dates in the holiday request for 1 day
            hol3 = Requests.create({
                'name': 'Sick Time Off',
                'work_entry_type_id': hol3_status.id,
                'request_date_from': date.today() + relativedelta(day=10),
                'request_date_to': date.today() + relativedelta(day=10),
                'employee_id': employee_id,
                'number_of_days': 1,
            })
            # I find a small mistake on my leave request to I click on "Refuse" button to correct a mistake.
            hol3.action_refuse()
            self.assertEqual(hol3.state, 'refuse', 'hr_holidays: refuse should lead to refuse state')
            # Validate it again
            hol3.action_approve()
            self.assertEqual(hol3.state, 'validate', 'hr_holidays: validation should lead to validate state')
            # Check left days for casual leave: 19 days left
            _check_holidays_status(hol3_status, self.env['hr.employee'].browse(employee_id), 20.0, 1.0, 19.0, 19.0)

    def test_10_leave_summary_reports(self):
        # Print the HR Holidays(Summary Employee) Report through the wizard
        ctx = {
            'model': 'hr.employee',
            'active_ids': [self.admin_employee.id]
        }
        data_dict = {
            'date_from': datetime.today().strftime('%Y-%m-01'),
            'emp': [(6, 0, [self.admin_employee.id])],
            'holiday_type': 'Approved'
        }
        self.env.company.external_report_layout_id = self.env.ref('web.external_layout_standard').id
        test_reports.try_report_action(self.env.cr, self.env.uid, 'action_hr_holidays_summary_employee', wiz_data=data_dict, context=ctx, our_module='hr_holidays')

    def test_sql_constraint_dates(self):
        # The goal is mainly to verify that a human friendly
        # error message is triggered if the date_from is after
        # date_to. Coming from a bug due to the new ORM 13.0

        work_entry_type_paid_time_off = self.env['hr.work.entry.type'].create({
            'name': 'Paid Time Off',
            'code': 'Paid Time Off',
            'requires_allocation': True,
            'employee_requests': False,
            'allocation_validation_type': 'hr',
            'leave_validation_type': 'both',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        self.env['hr.leave.allocation'].create({
            'name': 'Paid Time off for David',
            'work_entry_type_id': work_entry_type_paid_time_off.id,
            'number_of_days': 20,
            'employee_id': self.admin_employee.id,
            'state': 'confirm',
            'date_from': time.strftime('%Y-%m-01'),
            'date_to': time.strftime('%Y-12-31'),
        })

        leave_vals = {
            'name': 'Sick Time Off',
            'work_entry_type_id': work_entry_type_paid_time_off.id,
            'request_date_from': date.today() + relativedelta(day=11),
            'request_date_to': date.today() + relativedelta(day=10),
            'employee_id': self.admin_employee.id,
        }
        with mute_logger('odoo.sql_db'), self.assertRaises(IntegrityError):
            self.env['hr.leave'].create(leave_vals)

        leave_vals = {
            'name': 'Sick Time Off',
            'work_entry_type_id': work_entry_type_paid_time_off.id,
            'request_date_from': date.today() + relativedelta(day=10),
            'request_date_to': date.today() + relativedelta(day=11),
            'employee_id': self.admin_employee.id,
        }
        leave = self.env['hr.leave'].create(leave_vals)

        with mute_logger('odoo.sql_db'), self.assertRaises(IntegrityError):
            leave.write({
                'request_date_from': date.today() + relativedelta(day=11),
                'request_date_to': date.today() + relativedelta(day=10),
            })

    def test_compute_associated_leaves_count(self):
        """Test the computation of associated_leaves_count, ensuring it correctly sums
        leaves specific to the calendar (calendar_id=self.id) and global leaves (calendar_id=False).
        """
        calendar_a = self.env['resource.calendar'].create({'name': 'Calendar A'})
        calendar_b = self.env['resource.calendar'].create({'name': 'Calendar B'})

        leave_a_1 = self.env['resource.calendar.leaves'].create({
            'name': 'CalendarA Specific Leave_1',
            'calendar_id': calendar_a.id,
            'date_from': datetime(2025, 1, 1),
            'date_to': datetime(2025, 1, 1),
        })

        leave_b_1 = self.env['resource.calendar.leaves'].create({
            'name': 'CalendarB Specific Leave_1',
            'calendar_id': calendar_b.id,
            'date_from': datetime(2025, 2, 1),
            'date_to': datetime(2025, 2, 1),
        })

        global_leave_1 = self.env['resource.calendar.leaves'].create({
            'name': 'Global Leave 1',
            'calendar_id': False,
            'date_from': datetime(2025, 3, 1),
            'date_to': datetime(2025, 3, 1),
        })

        # 1. Initial check: calendar_a (1 specific + 1 global = 2), calendar_b (1 specific + 1 global = 2)
        (calendar_a | calendar_b)._compute_associated_leaves_count()
        self.assertEqual(calendar_a.associated_leaves_count, 2, "Calendar A should have 1 specific + 1 global leave.")
        self.assertEqual(calendar_b.associated_leaves_count, 2, "Calendar B should have 1 specific + 1 global leave.")

        self.env['resource.calendar.leaves'].create({
            'name': 'Global Leave 2',
            'calendar_id': False,
            'date_from': datetime(2025, 4, 1),
            'date_to': datetime(2025, 4, 1),
        })

        # 2. Test updated counts: calendar_a (1 specific + 2 global = 3), calendar_b (1 specific + 2 global = 3)
        (calendar_a | calendar_b)._compute_associated_leaves_count()
        self.assertEqual(calendar_a.associated_leaves_count, 3, "Calendar A should have 1 specific + 2 global leaves.")
        self.assertEqual(calendar_b.associated_leaves_count, 3, "Calendar B should have 1 specific + 2 global leaves.")

        self.env['resource.calendar.leaves'].create({
            'name': 'CalendarA Specific Leave_2',
            'calendar_id': calendar_a.id,
            'date_from': datetime(2025, 2, 1),
            'date_to': datetime(2025, 2, 1),
        })

        # 3. Test updated counts: calendar_a (2 specific + 2 global = 4), calendar_b (1 specific + 2 global = 3)
        (calendar_a | calendar_b)._compute_associated_leaves_count()
        self.assertEqual(calendar_a.associated_leaves_count, 4, "Calendar A should have 2 specific + 2 global leaves.")
        self.assertEqual(calendar_b.associated_leaves_count, 3, "Calendar B should have 1 specific + 2 global leaves.")

        # 4. Test Remove a global leave: calendar_a (2 specific + 1 global = 3), calendar_b (1 specific + 1 global = 2)
        global_leave_1.unlink()
        (calendar_a | calendar_b)._compute_associated_leaves_count()
        self.assertEqual(calendar_a.associated_leaves_count, 3, "Calendar A should have 2 specific + 1 remaining global leave.")
        self.assertEqual(calendar_b.associated_leaves_count, 2, "Calendar B should have 1 specific + 1 remaining global leave.")

        # 5. Test Remove a specific leave to have no leaves specific to calendar_b:
        # calendar_a (2 specific + 1 global = 3), calendar_b (0 specific + 1 global = 1)
        leave_b_1.unlink()
        (calendar_a | calendar_b)._compute_associated_leaves_count()
        self.assertEqual(calendar_a.associated_leaves_count, 3, "Calendar A should still have 2 specific + 1 global leave.")
        self.assertEqual(calendar_b.associated_leaves_count, 1, "Calendar B should have 0 specific + 1 global leave.")

        # 6. Test Remove a specific leave calendar_a: calendar_a (1 specific + 1 global = 2), calendar_b (0 specific + 1 global = 1)
        leave_a_1.unlink()
        (calendar_a | calendar_b)._compute_associated_leaves_count()
        self.assertEqual(calendar_a.associated_leaves_count, 2, "Calendar A should still have 2 specific + 1 global leave.")
        self.assertEqual(calendar_b.associated_leaves_count, 1, "Calendar B should have 0 specific + 1 global leave.")

    def test_dashboard_special_days(self):
        self.uid = self.user_hrmanager.id
        employee = self.env.user.employee_id
        other_calendar = self.env['resource.calendar'].sudo().create({
            'name': 'Other calendar',
        })

        mandatory_day_vals = [
            {
                'name': 'Super Event (employee schedule)',
                'company_id': employee.company_id.id,
                'start_date': datetime(2021, 6, 12),
                'end_date': datetime(2021, 6, 12),
                'resource_calendar_id': employee.resource_calendar_id.id,
            },
            {
                'name': 'Super Event (no schedule)',
                'company_id': employee.company_id.id,
                'start_date': datetime(2021, 6, 12),
                'end_date': datetime(2021, 6, 12),
            },
            {
                'name': 'Super Event (other schedule)',
                'company_id': employee.company_id.id,
                'start_date': datetime(2021, 6, 12),
                'end_date': datetime(2021, 6, 12),
                'resource_calendar_id': other_calendar.id,
            }
        ]
        self.env['hr.leave.mandatory.day'].create(mandatory_day_vals)

        public_holiday_vals = [
            {
                'name': 'Public holiday (employee schedule)',
                'date_from': "2021-06-15 06:00:00",
                'date_to': "2021-06-15 15:00:00",
                'calendar_id': employee.resource_calendar_id.id,
            },
            {
                'name': 'Public holiday (no schedule)',
                'date_from': "2021-06-16 06:00:00",
                'date_to': "2021-06-16 15:00:00",
            },
            {
                'name': 'Public holiday (other schedule)',
                'date_from': "2021-06-17 06:00:00",
                'date_to': "2021-06-17 15:00:00",
                'calendar_id': other_calendar.id,
            },
        ]
        self.env['resource.calendar.leaves'].create(public_holiday_vals)

        dashboard_data = self.env['hr.employee'].get_special_days_data("2021-06-01", "2021-07-01")

        self.assertEqual({d["title"] for d in dashboard_data["mandatoryDays"]}, {'Super Event (employee schedule)', 'Super Event (no schedule)'})
        self.assertEqual({d["title"] for d in dashboard_data["bankHolidays"]}, {'Public holiday (employee schedule)', 'Public holiday (no schedule)'})

    def test_no_videocall_url_in_timeoff_event(self):
        """ Test that the timeoff event does not need a video call """

        self.hr_work_entry_type = self.env['hr.work.entry.type'].with_user(self.user_hrmanager).create({
            'name': 'Time Type',
            'code': 'Time Type',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        self.holiday = self.env['hr.leave'].with_user(self.user_employee).create({
            'name': 'Time Off 1 sura',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.hr_work_entry_type.id,
            'request_date_from': datetime(2020, 1, 15),
            'request_date_to': datetime(2020, 1, 15) + relativedelta(days=1),
        })
        self.holiday.with_user(self.user_hrmanager).action_approve()

        # Finding the event corresponding to the leave
        search_criteria = [
            ('name', 'like', self.holiday.employee_id.name),
            ('start_date', '>=', self.holiday.request_date_from),
            ('stop_date', '<=', self.holiday.request_date_to),
        ]
        timeoff_event = self.env['calendar.event'].search(search_criteria)
        self.assertTrue(timeoff_event, "The timeoff event should exist")
        self.assertFalse(timeoff_event._need_video_call(), "The timeoff event does not need a video call")

    def _setup_automatic_leave_dates(self):
        self.work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Automatic Test',
            'code': 'Automatic Test',
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'half_day',
            'unit_of_measure': 'day',
        })

    def test_no_attendances(self):
        self._setup_automatic_leave_dates()
        calendar = self.env['resource.calendar'].create({
            'name': 'No Attendances',
            'attendance_ids': [(5, 0, 0)],
        })
        employee = self.employee_emp
        employee.resource_calendar_id = calendar

        with Form(self.env['hr.leave'].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form:
            leave_form.work_entry_type_id = self.work_entry_type
            leave_form.request_date_from = date(2019, 9, 2)
            leave_form.request_date_to = date(2019, 9, 2)
            leave_form.request_duration = 'am'

        leave = leave_form.record
        self.assertEqual(leave.number_of_days, 0)
        self.assertEqual(leave.number_of_hours, 0)

    def test_variable_calendar_next_week(self):
        # The difference in hours between the calendar and the result in this test is due to the timezones.
        # Times in the calendars do not have a timezone. The same hour in the user's timezone is 2 hours before the one in calendar.
        self._setup_automatic_leave_dates()
        self.env.user.tz = 'Europe/Brussels'
        calendar = self.env['resource.calendar'].create({
            'name': 'auto next day',
            'calendar_type': 'variable',
            'attendance_ids': [(5, 0, 0),
                               (0, 0, {'date': datetime(2019, 9, 9), 'hour_from': 8, 'hour_to': 12})],
        })
        employee = self.employee_emp
        employee.resource_calendar_id = calendar

        with Form(self.env['hr.leave'].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form:
            leave_form.work_entry_type_id = self.work_entry_type
            # even week, does not work
            leave_form.request_date_from = date(2019, 9, 2)
            leave_form.request_date_to = date(2019, 9, 2)
            leave_form.request_duration = 'am'

        leave = leave_form.record
        self.assertEqual(leave.number_of_days, 0)
        self.assertEqual(leave.number_of_hours, 0)
        self.assertEqual(leave.date_from, datetime(2019, 9, 2, 6, 0, 0))
        self.assertEqual(leave.date_to, datetime(2019, 9, 2, 10, 0, 0))

    def _setup_cancel_leave(self):
        leave_start_date = date(2018, 2, 5)  # this is monday
        leave_end_date = leave_start_date + relativedelta(days=2)
        self.hr_work_entry_type = self.env['hr.work.entry.type'].with_user(self.user_hrmanager).create({
            'name': 'Time Type',
            'code': 'Time Type',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        self.holiday = self.env['hr.leave'].with_user(self.user_employee).create({
            'name': 'Time Off 1',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.hr_work_entry_type.id,
            'request_date_from': leave_start_date,
            'request_date_to': leave_end_date,
        })
        self.holiday.with_user(self.user_hrmanager).action_approve()

    def test_action_cancel_leave_from_another_person(self):
        """ Test if the user may cancel a validated leave from another person. """
        self._setup_cancel_leave()
        self.assertFalse(self.holiday.with_user(self.user_hruser).can_cancel, 'The user should not be able to cancel the leave from another one.')
        with self.assertRaises(ValidationError, msg='The leave could not be cancel since it is leave in the past.'):
            self.env['hr.holidays.cancel.leave'].with_user(self.user_hruser).with_context(default_leave_id=self.holiday.id) \
                .new({'reason': 'Test remove holiday'}) \
                .action_cancel_leave()

    @freeze_time('2018-02-05')  # useful to be able to cancel the validated time off
    def test_user_cannot_unarchive_leave(self):
        """ Test the user cannot manually unarchive a canceled leave """
        self._setup_cancel_leave()
        self.env['hr.holidays.cancel.leave'].with_user(self.user_employee).with_context(default_leave_id=self.holiday.id) \
            .new({'reason': 'Test remove holiday'}) \
            .action_cancel_leave()
        with self.assertRaises(UserError, msg='Only a manager can modify a canceled leave.'):
            self.holiday.with_user(self.user_employee).write({'state': 'cancel'})

    def _setup_leave_report(self):
        self.overtime_work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Overtime Type',
            'code': 'overtime_test',
            'requires_allocation': True,
            'leave_validation_type': 'no_validation',
            'request_unit': 'hour',
            'count_as': 'absence',
        })
        self.leave_type = self.env['hr.work.entry.type'].create({
            'name': 'Test Leave Type 2025 Scenarios',
            'code': 'overlapping_allocations_test',
            'requires_allocation': True,
            'leave_validation_type': 'no_validation',
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'count_as': 'absence'
        })
        self.alloc_a, self.alloc_b = self.env['hr.leave.allocation'].create([
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.leave_type.id,
                'date_from': '2024-01-01',
                'date_to': '2025-12-31',
                'number_of_days': 10,
            },
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.leave_type.id,
                'date_from': '2025-01-01',
                'date_to': '2026-12-31',
                'number_of_days': 10,
            },
        ])

    @freeze_time("2026-03-20")
    def test_hr_leave_employee_report(self):
        self._setup_leave_report()
        self.env['hr.leave.allocation'].create([
            {
                'name': 'Overtime',
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.overtime_work_entry_type.id,
                'date_from': '2025-12-01',
                'number_of_days': '1.875',
            },
            {
                'name': 'Overtime',
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.overtime_work_entry_type.id,
                'date_from': '2026-01-01',
                'number_of_days': '12.6875',
            },
            {
                'name': 'Overtime',
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.overtime_work_entry_type.id,
                'date_from': '2026-02-01',
                'number_of_days': '1.5',
            },
        ])

        self.env['hr.leave'].create([
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.overtime_work_entry_type.id,
                'request_date_from': '2025-12-02',
                'request_date_to': '2025-12-02',
                'request_hour_from': 8,
                'request_hour_to': 17,
            },
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.overtime_work_entry_type.id,
                'request_date_from': '2026-01-02',
                'request_date_to': '2026-01-02',
                'request_hour_from': 8,
                'request_hour_to': 17,
            },
            {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.overtime_work_entry_type.id,
                'request_date_from': '2026-02-02',
                'request_date_to': '2026-02-02',
                'request_hour_from': 8,
                'request_hour_to': 17,
            },
        ]).action_approve()

        self.env.flush_all()

        domain = [
            ('employee_id', '=', self.employee_emp.id),
            ('work_entry_type_id', '=', self.overtime_work_entry_type.id),
        ]
        leave_balance = self.env['hr.leave.employee.type.report'].search(domain)

        left_allocation = leave_balance.filtered(lambda l: l.holiday_status == 'left')
        allocated_allocation = leave_balance.filtered(lambda l: l.holiday_status == 'allocated')

        self.assertEqual(sum(left_allocation.mapped('number_of_hours')), 104.5)
        self.assertEqual(sum(allocated_allocation.mapped('number_of_hours')), 128.5)

    def _setup_negative(self):
        self.work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Limited with negative',
            'code': 'Limited with negative',
            'leave_validation_type': 'no_validation',
            'requires_allocation': True,
            'allows_negative': True,
            'max_allowed_negative': 5,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        self.allocation_2022 = self.env['hr.leave.allocation'].create({
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.work_entry_type.id,
            'date_from': '2022-01-01',
            'date_to': '2022-12-31',
            'number_of_days': 1,
        })
        self.allocation_2023 = self.env['hr.leave.allocation'].create({
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.work_entry_type.id,
            'date_from': '2023-01-01',
            'number_of_days': 5,
        })

    def test_negative_time_off(self):
        self._setup_negative()
        with freeze_time('2022-10-02'):
            # At the start of 2022, the user receives 1 days, his balance is at 1
            # The first 2022 leave brings the user balance at -4
            self.env['hr.leave'].with_user(self.user_employee_id).create({
                'name': 'first 2022 leave of 5 days',
                'work_entry_type_id': self.work_entry_type.id,
                'employee_id': self.employee_emp.id,
                'request_date_from': datetime(2022, 10, 24),
                'request_date_to': datetime(2022, 10, 28),
            })

        with freeze_time('2023-10-02'):
            # At the start of 2023, the user receives 5 days, his balance is at 1
            # The first leave of 2023 brings the balance at -4
            self.env['hr.leave'].with_user(self.user_employee_id).create({
                'name': 'first 2023 leave of 5 days',
                'work_entry_type_id': self.work_entry_type.id,
                'employee_id': self.employee_emp.id,
                'request_date_from': datetime(2023, 10, 9),
                'request_date_to': datetime(2023, 10, 13),
            })

            # The leave should not be possible to take since it would bring the balance at -9
            with self.assertRaises(ValidationError):
                self.env['hr.leave'].with_user(self.user_employee_id).create({
                    'name': 'not takable leaves of 5 days',
                    'work_entry_type_id': self.work_entry_type.id,
                    'employee_id': self.employee_emp_id,
                    'request_date_from': datetime(2023, 10, 16),
                    'request_date_to': datetime(2023, 10, 20),
                })

            # The second leave of 2023 brings the balance at -5
            one_day_leave = self.env['hr.leave'].with_user(self.user_employee_id).create({
                'name': 'Second 2023 leave of 1 day',
                'work_entry_type_id': self.work_entry_type.id,
                'employee_id': self.employee_emp_id,
                'request_date_from': datetime(2023, 10, 23),
                'request_date_to': datetime(2023, 10, 23),
            })

            # The leave should not be possible to edit since it would bring the balance at -6
            with self.assertRaises(ValidationError):
                one_day_leave.with_user(self.user_hrmanager_id).write({
                    'request_date_to': datetime(2023, 10, 24),
                })

    def test_negative_allocation_not_allowed(self):
        """Negative allocation should fail when leave type doesn't allow it."""
        self._setup_negative()
        work_entry_type_no_negative = self.env['hr.work.entry.type'].create({
            'name': 'No Negative Allowed',
            'code': 'No Negative Allowed',
            'requires_allocation': True,
            'allows_negative': False,
        })
        with self.assertRaises(ValidationError):
            self.env['hr.leave.allocation'].create({
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': work_entry_type_no_negative.id,
                'number_of_days': -3,
            })

    def _create_allocation(self, employee, leave_type, days, date_from, date_to=False):
        allocation = self.env['hr.leave.allocation'].create({
            'name': 'Test Allocation',
            'employee_id': employee.id,
            'work_entry_type_id': leave_type.id,
            'number_of_days': days,
            'date_from': date_from,
            'date_to': date_to,
        })
        allocation._action_validate()
        return allocation

    def _create_balance_leave(self, employee, leave_type, date_from, date_to):
        leave = self.env['hr.leave'].create({
            'name': 'Test Leave',
            'employee_id': employee.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': date_from,
            'request_date_to': date_to,
        })
        leave.action_approve()
        leave._action_validate()
        return leave

    def _get_report_data(self, employee, leave_type):
        """Returns (allocated, left) from the balance report."""
        domain = [
            ('employee_id', '=', employee.id),
            ('work_entry_type_id', '=', leave_type.id),
        ]
        report = self.env['hr.leave.employee.type.report'].search(domain)
        allocated = report.filtered(lambda r: r.holiday_status == 'allocated').number_of_days
        left = report.filtered(lambda r: r.holiday_status == 'left').number_of_days
        return allocated, left

    @freeze_time("2026-05-25")
    def test_07_allows_negative_shows_negative_balance(self):
        """
        Leave type with allows_negative=True.
        5 days allocated, 8 days taken → left should be -3 (not floored to 0).
        """
        today = date.today()
        negative_leave_type = self.env['hr.work.entry.type'].create({
            'name': 'Negative Time Off',
            'code': 'Negative Time Off',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'hr',
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'allows_negative': True,
            'max_allowed_negative': 10,
        })
        self._create_allocation(
            self.employee_emp, negative_leave_type, 5,
            today - relativedelta(months=6), today + relativedelta(months=6),
        )
        # 8-day leave exceeds allocation
        leave_start = today - relativedelta(months=2, day=2)
        leave_end = today - relativedelta(months=2, day=11)
        self._create_balance_leave(self.employee_emp, negative_leave_type, leave_start, leave_end)

        allocated, left = self._get_report_data(self.employee_emp, negative_leave_type)
        self.assertEqual(allocated, 5)
        self.assertEqual(left, -3, "Left should be negative for allows_negative types")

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
