# Part of Odoo. See LICENSE file for full copyright and licensing details.

import time
from datetime import datetime, date, timedelta, UTC
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from freezegun import freeze_time
from lxml import etree

from odoo import fields, Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import date_utils, mute_logger
from odoo.tests import Form, tagged, users

from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon

@tagged('leave_requests')
@tagged('at_install', '-post_install')  # LEGACY at_install, fails post install
class TestLeaveRequests(TestHrHolidaysCommon):

    def _check_holidays_status(self, work_entry_type, employee, ml, lt, rl, vrl):
        result = work_entry_type.get_allocation_data(employee)[employee][0][1]
        self.assertEqual(
            result['max_leaves'], ml,
            'hr_holidays: wrong type days computation')
        self.assertEqual(
            result['leaves_taken'], lt,
            'hr_holidays: wrong type days computation')
        self.assertEqual(
            result['remaining_leaves'], rl,
            'hr_holidays: wrong type days computation')
        self.assertEqual(
            result['virtual_remaining_leaves'], vrl,
            'hr_holidays: wrong type days computation')

    @classmethod
    def setUpClass(cls):
        super(TestLeaveRequests, cls).setUpClass()

        cls.env.company.country_id = cls.env.ref('base.us')
        # Make sure we have the rights to create, validate and delete the leaves, leave types and allocations
        HrWorkEntryType = cls.env['hr.work.entry.type'].with_user(cls.user_hrmanager_id)

        (
            cls.holidays_type_1,
            cls.holidays_type_2,
            cls.holidays_type_3,
            cls.holidays_type_4,
            cls.holidays_support_document,
            cls.holidays_type_half,
            cls.holidays_type_hours,
            cls.holidays_type_half_with_alloc,
        ) = HrWorkEntryType.create([
            {
                'name': 'NotLimitedHR',
                'code': 'NotLimitedHR',
                'requires_allocation': False,
                'leave_validation_type': 'hr',
                'request_unit': 'day',
                'unit_of_measure': 'day',
                'count_as': 'absence',
            },
            {
                'name': 'Limited',
                'code': 'Limited',
                'requires_allocation': True,
                'employee_requests': True,
                'leave_validation_type': 'hr',
                'request_unit': 'day',
                'unit_of_measure': 'day',
                'count_as': 'absence',
            },
            {
                'name': 'TimeNotLimited',
                'code': 'TimeNotLimited',
                'requires_allocation': False,
                'leave_validation_type': 'manager',
                'request_unit': 'day',
                'unit_of_measure': 'day',
                'count_as': 'absence',
            },
            {
                'name': 'Limited with 2 approvals',
                'code': 'Limited with 2 approvals',
                'requires_allocation': True,
                'employee_requests': True,
                'leave_validation_type': 'both',
                'request_unit': 'day',
                'unit_of_measure': 'day',
                'count_as': 'absence',
            },
            {
                'name': 'Time off with support document',
                'code': 'Time off with support document',
                'support_document': True,
                'requires_allocation': False,
                'leave_validation_type': 'no_validation',
                'request_unit': 'day',
                'unit_of_measure': 'day',
                'count_as': 'absence',
            },
            {
                'name': 'Time off in half-days',
                'code': 'Time off in half-days',
                'requires_allocation': False,
                'leave_validation_type': 'no_validation',
                'request_unit': 'half_day',
                'unit_of_measure': 'day',
                'count_as': 'absence',
            },
            {
                'name': 'Time off in hours',
                'code': 'Time off in hours',
                'requires_allocation': False,
                'leave_validation_type': 'no_validation',
                'request_unit': 'hour',
                'unit_of_measure': 'hour',
                'count_as': 'absence',
            },
            {
                'name': 'Limited time off in half-days',
                'code': 'Limited time off in half-days',
                'requires_allocation': True,
                'leave_validation_type': 'no_validation',
                'request_unit': 'half_day',
                'count_as': 'absence',
            },
        ])
        cls.holidays_type_hours_with_alloc = HrWorkEntryType.create({
            'name': 'Limited time off in hours',
            'code': 'Limited time off in hours',
            'requires_allocation': True,
            'leave_validation_type': 'no_validation',
            'request_unit': 'hour',
            'count_as': 'absence',
        })

        cls.irregular_calendar = cls.env['resource.calendar'].create({
            'name': 'Irregular Calendar With Gaps',
            'company_id': False,
            'hours_per_day': 6.6,
            'hours_per_week': 33,
            'attendance_ids': [(5, 0, 0),
                ## Hours Per Week: 33, Avg hours_per_day = 6.6, 75% = 4.95
                (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 17.6}),
                ## For a single period day, an attendance is considered a full day if hours are more than 75% of avg hours per day
                (0, 0, {'dayofweek': '1', 'hour_from': 14, 'hour_to': 19.6}),

                (0, 0, {'dayofweek': '2', 'hour_from': 6, 'hour_to': 10}),
                (0, 0, {'dayofweek': '2', 'hour_from': 11, 'hour_to': 15.6}),

                (0, 0, {'dayofweek': '3', 'hour_from': 7, 'hour_to': 10}),
                (0, 0, {'dayofweek': '3', 'hour_from': 11, 'hour_to': 14.6}),
                ## Normal Half-Day since it doesn't exceed 75% of average hours per day
                (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 11.6}),
            ],
        })

        cls.set_employee_create_date(cls.employee_emp_id, '2010-02-03 00:00:00')
        cls.set_employee_create_date(cls.employee_hruser_id, '2010-02-03 00:00:00')

        # a week of working days
        cls.monday = date(2030, 9, 2)
        cls.tuesday = cls.monday + timedelta(days=1)
        cls.wednesday = cls.monday + timedelta(days=2)
        cls.thursday = cls.monday + timedelta(days=3)

        cls.calendar_flexible_21_3, cls.calendar_flexible_40_8, cls.calendar_flexible_56_8, cls.calendar_fully_flexible = cls.env['resource.calendar'].create([
            {
                'name': 'Flexible Calendar 21h/week',
                'calendar_type': 'undefined',
                'attendance_ids': [],
                'hours_per_week': 21,
                'hours_per_day': 3,
            },
            {
                'name': 'Flexible Calendar 40h/week',
                'calendar_type': 'undefined',
                'attendance_ids': [],
                'hours_per_week': 40,
                'hours_per_day': 8,
            },
            {
                'name': 'Flexible Calendar 56h/week',
                'calendar_type': 'undefined',
                'attendance_ids': [],
                'hours_per_week': 56,
                'hours_per_day': 8,
            },
            {
                'name': 'Fully Flexible Calendar',
                'calendar_type': 'undefined',
                'attendance_ids': [],
            },
        ])

    def _check_holidays_count(self, holidays_count_result, ml, lt, rl, vrl, vlt):
        self.assertEqual(holidays_count_result['max_leaves'], ml)
        self.assertEqual(holidays_count_result['remaining_leaves'], rl)
        self.assertEqual(holidays_count_result['virtual_remaining_leaves'], vrl)
        self.assertEqual(holidays_count_result['leaves_taken'], lt)
        self.assertEqual(holidays_count_result['virtual_leaves_taken'], vlt)

    @classmethod
    def set_employee_create_date(cls, _id, newdate):
        """ This method is a hack in order to be able to define/redefine the create_date
            of the employees.
            This is done in SQL because ORM does not allow to write onto the create_date field.
        """
        cls.env.cr.execute("""
                       UPDATE
                       hr_employee
                       SET create_date = '%s'
                       WHERE id = %s
                       """ % (newdate, _id))

    def _wall(self, day, hour=0):
        return datetime.combine(day, datetime.min.time()) + timedelta(hours=hour)

    def _utc(self, wall_clock):
        """ What the pair holds for a wall clock read by env.user. """
        return wall_clock.replace(tzinfo=ZoneInfo(self.env.user.tz)).astimezone(UTC).replace(tzinfo=None)

    def _leave(self, work_entry_type, tz=None, employee=None, **vals):
        """ One employee each: requests may not overlap nor move once approved. """
        vals.setdefault('request_date_from', self.monday)
        vals.setdefault('request_date_to', vals['request_date_from'])
        employee = employee or self.env['hr.employee'].create({
            'name': 'Test Employee',
            'company_id': self.company.id,
            'tz': tz or self.env.user.tz,
        })
        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Test leave',
            'employee_id': employee.id,
            'work_entry_type_id': work_entry_type.id,
            **vals,
        })
        return leave.with_context(leave_fast_create=False)

    def _move(self, leave, wall_from=None, wall_to=None):
        """ Write the pair like a view does: only the bounds that moved. """
        leave.write({
            fname: self._utc(wall)
            for fname, wall in (('request_date_hour_from', wall_from), ('request_date_hour_to', wall_to))
            if wall is not None
        })

    def _duration_based_calendar(self):
        """ Eight hours a day told as a duration: such a schedule names no clock hour. """
        calendar = self.env['resource.calendar'].create({
            'name': 'duration based',
            'company_id': self.company.id,
            'attendance_ids': [(5, 0, 0)] + [
                (0, 0, {'dayofweek': str(day), 'hour_from': 0, 'hour_to': 0,
                        'day_period': 'full_day', 'duration_hours': 8})
                for day in range(5)
            ],
        })
        self.assertTrue(all(calendar.attendance_ids.mapped('duration_based')), "premise")
        return calendar

    def _employee_on(self, calendar, name='Scheduled'):
        return self.env['hr.employee'].create({
            'name': name, 'company_id': self.company.id,
            'tz': self.env.user.tz, 'resource_calendar_id': calendar.id,
        })

    def _assert_position(self, leave, date_from, date_to, duration, days):
        self.assertEqual(
            (leave.request_date_from, leave.request_date_to, leave.request_duration, leave.number_of_days),
            (date_from, date_to, duration, days),
        )
        computed_days, computed_hours = leave._get_durations()[leave.id]
        self.assertEqual(leave.number_of_days, computed_days, "stored number_of_days is stale")
        self.assertEqual(leave.number_of_hours, computed_hours, "stored number_of_hours is stale")

    @mute_logger('odoo.models.unlink', 'odoo.addons.mail.models.mail_mail')
    def test_overlapping_requests(self):
        """  Employee cannot create a new leave request at the same time, avoid interlapping  """
        self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'Hol11',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_1.id,
            'request_date_from': (date.today() - relativedelta(days=1)),
            'request_date_to': date.today(),
        })

        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_user(self.user_employee_id).create({
                'name': 'Hol21',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.holidays_type_1.id,
                'request_date_from': (datetime.today() - relativedelta(days=1)),
                'request_date_to': datetime.today(),
            })


    def test_group_time_off_wizard_types_of_selected_employees(self):
        """The time types of the group time off are the ones of the selected employees, not of the user: the ones
        without allocation, and the ones allocated to all of them over the whole period. The time types not selectable
        in time off are left to the allowed ones."""
        employee = self.env['hr.employee'].create({'name': 'Rambo'})
        not_selectable_type = self.holidays_type_1.copy({'name': 'Not Selectable', 'time_off_selectable': False})
        # the user has an allocation of the type, the selected employee too, until the 10th
        self.env['hr.leave.allocation'].create([{
            'name': 'Alloc',
            'employee_id': allocated_employee.id,
            'work_entry_type_id': self.holidays_type_2.id,
            'number_of_days': 5,
            'date_from': date(2020, 1, 1),
            'date_to': date(2020, 1, 10),
        } for allocated_employee in self.env.user.employee_id | employee]).action_approve()

        wizard = self.env['hr.leave.generate.multi.wizard'].new({
            'date_from': date(2020, 1, 2),
            'date_to': date(2020, 1, 2),
        })
        # without employee, the time off is generated for all of them: no type requiring an allocation
        self.assertIn(self.holidays_type_1, wizard.valid_work_entry_type_ids._origin)
        self.assertIn(not_selectable_type, wizard.valid_work_entry_type_ids._origin)
        self.assertNotIn(self.holidays_type_2, wizard.valid_work_entry_type_ids._origin)
        wizard.employee_ids = employee
        self.assertIn(self.holidays_type_2, wizard.valid_work_entry_type_ids._origin)
        # the allocation doesn't cover the whole period
        wizard.date_to = date(2020, 1, 20)
        self.assertNotIn(self.holidays_type_2, wizard.valid_work_entry_type_ids._origin)

        # the form proposes the valid types, not the ones the user has an allocation of
        arch = self.env['hr.leave.generate.multi.wizard'].get_view(
            self.env.ref('hr_holidays.hr_leave_generate_multi_wizard_view_form').id)['arch']
        type_domain = etree.fromstring(arch).xpath("//field[@name='work_entry_type_id']")[0].get('domain')
        self.assertIn('valid_work_entry_type_ids', type_domain)
        self.assertNotIn('has_valid_allocation', type_domain)


    @users('Titus')
    def test_create_group_leave_conflicting_leave_without_write_right(self):
        """ The group time off can't refuse a conflicting time off the Time Off Responsible isn't allowed to modify. """
        leave_date = date_utils.start_of(date.today() + relativedelta(weeks=2), 'week')
        leave = self.env['hr.leave'].sudo().create({
            'employee_id': self.employee_responsible.id,
            'work_entry_type_id': self.holidays_type_1.id,
            'request_date_from': leave_date,
            'request_date_to': leave_date,
        })
        leave.action_approve()
        self.assertEqual(leave.state, 'validate')

        leave_wizard = self.env['hr.leave.generate.multi.wizard'].create({
            'work_entry_type_id': self.holidays_type_1.id,
            'date_from': leave_date,
            'date_to': leave_date,
            'employee_ids': self.employee_responsible.ids,
        })
        with self.assertRaises(AccessError):
            leave_wizard.action_generate_time_off()
        self.assertEqual(leave.state, 'validate')


    @mute_logger('odoo.models.unlink', 'odoo.addons.mail.models.mail_mail')
    def test_allocation_request(self):
        """ Create an allocation request """
        # employee should be set to current user
        allocation_form = Form(self.env['hr.leave.allocation'].with_user(self.user_employee))
        allocation_form.work_entry_type_id = self.holidays_type_2
        allocation_form.name = 'New Allocation Request'
        allocation_form.save()

    def test_allocation_constrain_dates_check(self):
        with self.assertRaises(UserError):
            self.env['hr.leave.allocation'].create({
                'name': 'Test allocation',
                'work_entry_type_id': self.holidays_type_2.id,
                'number_of_days': 1,
                'employee_id': self.employee_emp_id,
                'state': 'confirm',
                'date_from': time.strftime('%Y-%m-10'),
                'date_to': time.strftime('%Y-%m-01'),
            })


    def _test_leave_with_tz(self, tz, local_date_from, local_date_to, number_of_days):
        self.user_employee.tz = tz

        # We use new instead of create to avoid the leaves generated for the
        # different timezones clashing with each other.
        leave = self.env['hr.leave'].with_user(self.user_employee_id).new({
            'name': 'Test',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_1.id,
            'request_date_from': local_date_from,
            'request_date_to': local_date_to,
        })
        self.assertEqual(leave.number_of_days, number_of_days)


    def test_leave_with_public_holiday_other_company(self):
        other_company = self.external_company
        # Create a public holiday for the second company
        p_leave = self.env['resource.calendar.leaves'].create({
            'date_from': datetime(2022, 3, 11),
            'date_to': datetime(2022, 3, 11, 23, 59, 59),
        })
        p_leave.company_id = other_company

        leave = self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'Holiday Request',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.holidays_type_1.id,
            'request_date_from': date(2022, 3, 11),
            'request_date_to': date(2022, 3, 11),
        })
        self.assertEqual(leave.number_of_days, 1)

    def test_several_allocations(self):
        allocation_vals = {
            'name': 'Allocation',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_2.id,
            'number_of_days': 5,
            'state': 'confirm',
            'date_from': '2022-01-01',
            'date_to': '2022-12-31',
        }
        self.env['hr.leave.allocation'].create(allocation_vals)
        self.env['hr.leave.allocation'].create(allocation_vals)

        # Able to create a leave of 10 days with two allocations of 5 days
        self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'Holiday Request',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_2.id,
            'request_date_from': '2022-01-01',
            'request_date_to': '2022-01-15',
        })


    def test_time_off_recovery_on_unlink(self):
        global_time_off = self.env['resource.calendar.leaves'].create({
            'name': 'Global Time Off',
            'date_from': '2021-12-07 00:00:00',
            'date_to': '2021-12-07 23:59:59',
        })
        time_off = self.env['hr.leave'].create({
            'name': 'Holiday Request',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_1.id,
            'request_date_from': '2021-12-06',
            'request_date_to': '2021-12-10',
        })
        self.assertEqual(time_off.number_of_days, 4)
        global_time_off.unlink()
        self.assertEqual(time_off.number_of_days, 5)

    def test_time_off_duration_zero(self):
        time_off = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Holiday Request',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_1.id,
            'request_date_from': '2021-11-15',
            'request_date_to': '2021-11-19',
        })
        self.assertEqual(time_off.number_of_days, 5)
        self.env['resource.calendar.leaves'].create({
            'name': 'Global Time Off',
            'date_from': '2021-11-15 00:00:00',
            'date_to': '2021-11-19 23:59:59',
        })
        self.assertEqual(time_off.state, 'confirm')
        self.assertEqual(time_off.number_of_days, 0)


    @freeze_time('2022-06-13 10:00:00')
    def test_current_leave_status(self):
        types = ('no_validation', 'manager', 'hr', 'both')
        employee = self.employee_emp

        def run_validation_flow(leave_validation_type):
            HrWorkEntryType = self.env['hr.work.entry.type'].with_user(self.user_hrmanager_id)
            work_entry_type = HrWorkEntryType.create({
                'name': leave_validation_type.capitalize(),
                'code': leave_validation_type.capitalize(),
                'leave_validation_type': leave_validation_type,
                'requires_allocation': False,
                'request_unit': 'day',
                'unit_of_measure': 'day',
                'count_as': 'absence',
            })
            current_leave = self.env['hr.leave'].with_user(self.user_employee_id).create({
                'name': 'Holiday Request',
                'employee_id': employee.id,
                'work_entry_type_id': work_entry_type.id,
                'request_date_from': date.today() - timedelta(days=1),
                'request_date_to': date.today() + timedelta(days=1),
            })
            if leave_validation_type in ('manager', 'both'):
                self.assertFalse(employee.is_absent)
                self.assertFalse(employee.current_work_entry_type_id)
                self.assertEqual(employee.filtered_domain([('is_absent', '=', False)]), employee)
                self.assertFalse(employee.filtered_domain([('is_absent', '=', True)]))
                current_leave.with_user(self.user_responsible_id).action_approve()

            if leave_validation_type in ('hr', 'both'):
                self.assertFalse(employee.is_absent)
                self.assertFalse(employee.current_work_entry_type_id)
                self.assertEqual(employee.filtered_domain([('is_absent', '=', False)]), employee)
                self.assertFalse(employee.filtered_domain([('is_absent', '=', True)]))
                current_leave.with_user(self.user_hrmanager_id).action_approve()

            employee.invalidate_recordset(fnames=["is_absent", "current_work_entry_type_id"])
            self.assertTrue(employee.is_absent)
            self.assertEqual(employee.current_work_entry_type_id, current_leave.work_entry_type_id)
            self.assertFalse(employee.filtered_domain([('is_absent', '=', False)]))
            self.assertEqual(employee.filtered_domain([('is_absent', '=', True)]), employee)

            raise RuntimeError()

        for leave_validation_type in types:
            with self.assertRaises(RuntimeError):
                run_validation_flow(leave_validation_type)


    @freeze_time('2024-01-18')
    def test_undefined_working_hours(self):
        """ Ensure time-off can also be allocated with a flexible ResourceCalendar. """
        employee = self.employee_emp

        # set a flexible working schedule
        calendar_flexible = self.calendar_flexible_40_8
        employee.write({
            'resource_calendar_id': calendar_flexible.id,
        })
        self.env['hr.leave.allocation'].create({
            'name': 'Annual Time Off',
            'employee_id': employee.id,
            'work_entry_type_id': self.holidays_type_4.id,
            'number_of_days': 20,
            'state': 'confirm',
            'date_from': '2024-01-01',
            'date_to': '2024-12-31',
        })
        leave = self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'Holiday Request',
            'employee_id': employee.id,
            'work_entry_type_id': self.holidays_type_4.id,
            'request_date_from': '2024-01-23',
            'request_date_to': '2024-01-27',
        })
        work_entry_type = self.holidays_type_4.with_user(self.user_employee_id)
        self._check_holidays_status(work_entry_type, employee, 20.0, 0.0, 20.0, 15.0)
        self.assertEqual(leave.duration_display, '5 days')

    def test_default_request_date_timezone(self):
        """
            The purpose is to test whether the timezone is
            taken into account when requesting a leave.
        """
        self.user_employee.tz = 'Asia/Hong_Kong'  # UTC +08:00
        context = {
            # `date_from/to` in UTC to simulate client values
            'default_date_from': '2024-03-27 23:00:00',
            'default_date_to': '2024-03-28 08:00:00',
            'default_employee_id': self.employee_emp.id,
        }
        leave_form = Form(self.env['hr.leave'].with_user(self.user_employee).with_context(context))
        leave_form.work_entry_type_id = self.holidays_type_3
        leave = leave_form.save()
        self.assertEqual(leave.number_of_days, 1.0)

    def test_filter_time_off_type_multiple_employees(self):
        """ This test mimics the behavior of creating time off for multiple employees.
        We check that the time types that the user can select are correct.
        In this example, we use a time type that requires allocations.
        Only the current user has an allocation for the time type.
        This time type should not appear when multiple employees are select (user included or not).
        """
        self.assertFalse(self.env['hr.leave.allocation'].search([['work_entry_type_id', '=', self.holidays_type_2.id]]))

        self.env.user.employee_ids = self.employee_hruser
        allocation = self.env['hr.leave.allocation'].create({
            'employee_id': self.employee_hruser_id,
            'work_entry_type_id': self.holidays_type_2.id,
        })

        self.assertEqual(allocation.state, 'validate')

        search_domain = ['|',
                        ['requires_allocation', '=', False],
                        '&',
                            ['has_valid_allocation', '=', True],
                            '&',
                                ['max_leaves', '>', '0'],
                                '|',
                                ['allows_negative', '=', True],
                                '&',
                                    ['virtual_remaining_leaves', '>', 0],
                                    ['allows_negative', '=', False]]

        search_result = self.env['hr.work.entry.type'].with_context(employee_id=False).name_search(domain=search_domain)
        self.assertFalse(self.holidays_type_2.id in [alloc_id for (alloc_id, _) in search_result])

    @freeze_time('2026-06-09')  # Tuesday
    def test_holiday_type_allocation_requirement_edit(self):
        # Does not raise an error since no leave of this type exists yet
        self.holidays_type_2.requires_allocation = False
        self.assertFalse(self.holidays_type_2.requires_allocation, 'Allocations should no longer be required')

        self.env['hr.leave'].create({
            'name': 'Test leave',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_2.id,
            'request_date_from': date.today() - relativedelta(days=1),
            'request_date_to': date.today(),
        })

        with self.assertRaises(UserError):
            self.holidays_type_2.requires_allocation = True


    def test_get_default_work_entry_type(self):
        # Description: If the user is applying for leave from the calendar dashboard and has selected a duration in weeks or days.
        # This indicates that the user intends to apply for an hourly leave type.
        # As a result, only hourly leave types should be shown, if available.
        #  ===================================================================
        #  | Case 1 -> Choose hour leave type if hour leave type exists      |
        #  | Case 2 -> Choose first leave type if hour leave type not exists |
        #  | Case 3 -> Choose none if not leave type exists                  |
        #  ===================================================================
        self.env['hr.work.entry.type'].search([]).action_archive()

        half_day_work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Test half day Leave Type',
            'code': 'Test half day Leave Type',
            'requires_allocation': False,
            'request_unit': 'half_day',
            'unit_of_measure': 'day',
            'sequence': 10,
        })
        hour_work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Test hour Leave Type',
            'code': 'Test hour Leave Type',
            'requires_allocation': False,
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
        })

        hr_leave_default_value = self.env['hr.leave'].with_context({
            'default_work_entry_type_request_unit': 'hour',
        }).default_get(list(self.env['hr.leave'].fields_get()) + ['work_entry_type_id'])
        self.assertEqual(hr_leave_default_value.get('work_entry_type_id'), hour_work_entry_type.id)

        self.env['hr.work.entry.type'].search([('id', '=', hour_work_entry_type.id)]).unlink()
        hr_leave_default_value = self.env['hr.leave'].with_context({
            'default_work_entry_type_request_unit': 'hour',
        }).default_get(list(self.env['hr.leave'].fields_get()) + ['work_entry_type_id'])
        self.assertEqual(hr_leave_default_value.get('work_entry_type_id'), half_day_work_entry_type.id)

        self.env['hr.work.entry.type'].search([('id', '=', half_day_work_entry_type.id)]).unlink()
        hr_leave_default_value = self.env['hr.leave'].with_context({
            'default_work_entry_type_request_unit': 'hour',
        }).default_get(list(self.env['hr.leave'].fields_get()) + ['work_entry_type_id'])
        self.assertEqual(hr_leave_default_value.get('work_entry_type_id'), False)

    def test_leave_duration_on_public_holiday_with_flexible_request(self):
        """
            Test the cases with flexible request and having no calendar in public holidays
            Scenarios covered:
            - Leave fully on a public holiday: duration should be 0.
            - Leave partially overlapping with a multi-day public holiday: only working days should count.
            - Leave fully outside any public holidays: all days should count.
            - Single-day leave that falls entirely on a public holiday: duration should be 0.
            - Leave starting before and ending during a public holiday: only non-overlapping portion counts.
        """
        calendar_flexible = self.calendar_flexible_56_8
        self.employee_emp.write({
            'resource_calendar_id': calendar_flexible.id,
        })
        self.env['resource.calendar.leaves'].create([
            {
                'date_from': datetime(2022, 3, 8, 0, 0, 0),
                'date_to': datetime(2022, 3, 10, 23, 59, 59),
                'calendar_id': False,
                'company_id': self.employee_emp.company_id.id,
                'resource_id': False,
            },
            {
                'date_from': datetime(2022, 3, 15, 0, 0, 0),
                'date_to': datetime(2022, 3, 17, 23, 59, 59),
                'calendar_id': False,
                'company_id': self.employee_emp.company_id.id,
                'resource_id': False,
            }
        ])
        leave_data = [
            {
                'name': 'Leave fully on last day of first public holidays (Mar 10)',
                'request_date_from': date(2022, 3, 10),
                'request_date_to': date(2022, 3, 10),
            },
            {
                'name': 'Leave partially overlapping first holiday (Mar 7 to Mar 9)',
                'request_date_from': date(2022, 3, 7),
                'request_date_to': date(2022, 3, 9),
            },
            {
                'name': 'Leave fully outside holidays (Mar 11 to Mar 13)',
                'request_date_from': date(2022, 3, 11),
                'request_date_to': date(2022, 3, 13),
            },
            {
                'name': 'Single day leave overlapping second holiday (Mar 17)',
                'request_date_from': date(2022, 3, 17),
                'request_date_to': date(2022, 3, 17),
            },
            {
                'name': 'Leave partially overlapping second holiday (Mar 14 to Mar 16)',
                'request_date_from': date(2022, 3, 14),
                'request_date_to': date(2022, 3, 16),
            }
        ]
        leaves = self.env["hr.leave"].with_user(self.user_employee_id).create([
            {
                **data,
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.holidays_type_1.id,
            }
            for data in leave_data
        ])
        expected_days_list = [0, 1, 3, 0, 1]
        for leave, expected_days, data in zip(leaves, expected_days_list, leave_data):
            self.assertEqual(
                leave.number_of_days,
                expected_days,
                f"{data['name']} should have {expected_days} days duration"
            )


    def test_unified_time_off_half_day_scenarios(self):
        leave_half_day_am = self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'Half Day Morning',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_half.id,
            'request_date_from': time.strftime('2024-04-01'),
            'request_date_to': time.strftime('2024-04-01'),
            'request_duration': 'am',
        })
        self.assertEqual(leave_half_day_am.duration_display, '0.5 days')

        leave_half_day_pm = self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'Half Day Afternoon',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_half.id,
            'request_date_from': time.strftime('2024-04-02'),
            'request_date_to': time.strftime('2024-04-02'),
            'request_duration': 'pm',
        })
        self.assertEqual(leave_half_day_pm.duration_display, '0.5 days')

        for duration in ('am', 'pm'):
            with self.subTest(duration), self.assertRaises(ValidationError):
                self.env['hr.leave'].with_user(self.user_employee_id).create({
                    'name': 'Day and half',
                    'employee_id': self.employee_emp_id,
                    'work_entry_type_id': self.holidays_type_half.id,
                    'request_date_from': time.strftime('2024-04-03'),
                    'request_date_to': time.strftime('2024-04-04'),
                    'request_duration': duration,
                })

        leave_half_day_multi3 = self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': '2 Days starting Morning',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_half.id,
            'request_date_from': time.strftime('2024-04-10'),
            'request_date_to': time.strftime('2024-04-11'),
        })
        self.assertEqual(leave_half_day_multi3.duration_display, '2 days')

    @freeze_time('2026-03-16')
    def test_leave_duration_with_absence_attendances(self):
        """
        Ensure that a leave on a calendar mixing working time and absence attendances
        only counts the part of the day the employee is supposed to work.
        """
        partial_incapacity = self.env['hr.work.entry.type'].create({
            'name': 'Partial Incapacity',
            'code': 'TESTPARTIALINCAPACITY',
            'count_as': 'absence',
        })
        # The employee works every morning and is medically unavailable every afternoon.
        calendar = self.env['resource.calendar'].create({
            'name': 'Half Time Partial Incapacity',
            'company_id': self.company.id,
            'attendance_ids': [
                Command.create({'dayofweek': str(dayofweek), 'hour_from': 8, 'hour_to': 12})
                for dayofweek in range(5)
            ] + [
                Command.create({
                    'dayofweek': str(dayofweek), 'hour_from': 13, 'hour_to': 17,
                    'work_entry_type_id': partial_incapacity.id,
                })
                for dayofweek in range(5)
            ],
        })
        self.employee_emp.resource_calendar_id = calendar
        # Only the 4 hours of the mornings are working time, the afternoons are not.
        self.assertEqual(calendar.hours_per_day, 4, "Only the mornings should be counted as working time.")

        # A whole week off, from Monday to Friday.
        week_off = self.env['hr.leave'].create({
            'name': 'Week Off',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_half.id,
            'request_date_from': '2026-03-16',
            'request_date_to': '2026-03-20',
        })
        # The afternoons are already off, so the employee only takes 5 mornings.
        self.assertEqual(week_off.number_of_days, 2.5, "A week off should only count the mornings.")
        self.assertEqual(week_off.number_of_hours, 20, "A week off should only count the worked hours.")


    def test_unified_time_off_hours_scenarios(self):
        with self.assertRaises(UserError):
            self.env['hr.leave'].with_user(self.user_employee_id).create({
                'name': 'Non Working Hours',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.holidays_type_hours.id,
                'request_date_from': time.strftime('2024-04-01'),
                'request_date_to': time.strftime('2024-04-01'),
                'request_hour_from': 4,
                'request_hour_to': 6,
            })

        leave_hours_day_mid_break = self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'A leave that surrounds the lunch break',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_hours.id,
            'request_date_from': time.strftime('2024-04-01'),
            'request_date_to': time.strftime('2024-04-01'),
            'request_hour_from': 11,
            'request_hour_to': 15,
        })
        self.assertEqual(leave_hours_day_mid_break.duration_display, '3:00 hours')

        leave_hours_day_end = self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'Leave at end of day',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_hours.id,
            'request_date_from': time.strftime('2024-04-01'),
            'request_date_to': time.strftime('2024-04-01'),
            'request_hour_from': 16,
            'request_hour_to': 23,
        })
        self.assertEqual(leave_hours_day_end.duration_display, '1:00 hours')

        leave_hours_multi = self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'Leave Spanning 2 days',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_hours.id,
            'request_date_from': time.strftime('2024-04-02'),
            'request_date_to': time.strftime('2024-04-03'),
            'request_hour_from': 8,
            'request_hour_to': 9,
        })
        self.assertEqual(leave_hours_multi.duration_display, '9:00 hours')

        leave_hours_multi2 = self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'Leave at the end of a day spanning 3 days',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_hours.id,
            'request_date_from': time.strftime('2024-04-03'),
            'request_date_to': time.strftime('2024-04-05'),
            'request_hour_from': 22,
            'request_hour_to': 14,
        })
        self.assertEqual(leave_hours_multi2.duration_display, '13:00 hours')


    def test_multi_timeoff_wizard_half_day(self):
        employee_1, employee_2 = self.env['hr.employee'].sudo().create([
            {
                'name': 'Emp1',
            }, {
                'name': 'Emp2',
                'resource_calendar_id': self.irregular_calendar.id,
            },
        ])
        leave_wizard = self.env['hr.leave.generate.multi.wizard'].create({
            'work_entry_type_id': self.holidays_type_half.id,
            'date_from': date(2025, 12, 2),
            'date_to': date(2025, 12, 2),
            'employee_ids': (employee_1 + employee_2).ids,
        })
        leave_wizard.request_duration = 'am'
        leave_wizard.action_generate_time_off()
        morning_leaves = self.env['hr.leave'].search([
            ('employee_id', 'in', (employee_1 + employee_2).ids),
            ('work_entry_type_id', '=', self.holidays_type_half.id),
        ])
        self.assertEqual(len(morning_leaves), 1, "Only 1 leave should be generated for the employee with regular calendar")
        leave_wizard.request_duration = 'pm'
        leave_wizard.action_generate_time_off()
        afternoon_leaves = self.env['hr.leave'].search([
            ('employee_id', 'in', (employee_1 + employee_2).ids),
            ('work_entry_type_id', '=', self.holidays_type_half.id),
        ]) - morning_leaves
        self.assertEqual(len(afternoon_leaves), 2, "2 leaves should be generated")
        self.assertEqual(afternoon_leaves.filtered(lambda l: l.employee_id == employee_1).number_of_days, 0.5, "for the regular calendar, the leave is 0.5 day")
        self.assertEqual(afternoon_leaves.filtered(lambda l: l.employee_id == employee_2).number_of_days, 1, "for the irregular calendar, the leave is 1 day")


    def test_multi_timeoff_wizard_hours(self):
        employee_1, employee_2 = self.env['hr.employee'].sudo().create([
            {
                'name': 'Emp1',
            }, {
                'name': 'Emp2',
                'resource_calendar_id': self.irregular_calendar.id,
            },
        ])
        leave_wizard = self.env['hr.leave.generate.multi.wizard'].create({
            'work_entry_type_id': self.holidays_type_hours.id,
            'date_from': date(2025, 12, 2),
            'date_to': date(2025, 12, 2),
            'employee_ids': (employee_1 + employee_2).ids,
        })
        leave_wizard.hour_from = 4
        leave_wizard.hour_to = 6
        leave_wizard.action_generate_time_off()
        generated_leaves = self.env['hr.leave'].search([
            ('employee_id', 'in', (employee_1 + employee_2).ids),
            ('work_entry_type_id', '=', self.holidays_type_hours.id),
        ])
        self.assertEqual(len(generated_leaves), 0, "No leaves should be generated outside of working hours")
        leave_wizard.hour_from = 8
        leave_wizard.hour_to = 12
        leave_wizard.action_generate_time_off()
        generated_leaves = self.env['hr.leave'].search([
            ('employee_id', 'in', (employee_1 + employee_2).ids),
            ('work_entry_type_id', '=', self.holidays_type_hours.id),
        ])
        self.assertEqual(len(generated_leaves), 1, "Only 1 leave should be generated for the employee with regular calendar")


    def test_multi_timeoff_wizard_hours_conflicting(self):
        employee_1, employee_2 = self.env['hr.employee'].sudo().create([
            {'name': 'Emp1'}, {'name': 'Emp2'},
        ])
        leave_wizard = self.env['hr.leave.generate.multi.wizard'].create({
            'work_entry_type_id': self.holidays_type_hours.id,
            'date_from': date(2025, 12, 2),
            'date_to': date(2025, 12, 2),
            'employee_ids': (employee_1 + employee_2).ids,
            'hour_from': 8,
            'hour_to': 10,
        })
        leave_wizard.action_generate_time_off()
        leaves = self.env['hr.leave'].search([
            ('employee_id', 'in', (employee_1 + employee_2).ids),
            ('work_entry_type_id', '=', self.holidays_type_hours.id),
        ])
        self.assertEqual(len(leaves), 2, "2 leaves should be generated")
        leave_wizard.hour_from = 13
        leave_wizard.hour_to = 17
        leave_wizard.action_generate_time_off()
        leaves = self.env['hr.leave'].search([
            ('employee_id', 'in', (employee_1 + employee_2).ids),
            ('work_entry_type_id', '=', self.holidays_type_hours.id),
        ])
        self.assertEqual(len(leaves), 4, "Not conflicting so 2 more leaves are created")
        leave_wizard.hour_from = 11
        leave_wizard.hour_to = 15
        with self.assertRaises(UserError, msg="Automatic split for is not supported for conflicting leaves in hours"):
            leave_wizard.action_generate_time_off()


    def test_leave_request_by_removing_dates_work_entry_type_id(self):
        """
        Test that removing the dates of a leave request or a work_entry_type_id
        does not raise a traceback.
        """
        with Form(self.env['hr.leave']) as leave_form:
            leave_form.name = 'Test leave'
            leave_form.employee_id = self.employee_emp
            leave_form.work_entry_type_id = self.holidays_type_1
            leave_form.request_date_from = date(2022, 3, 11)
            leave_form.request_date_to = date(2022, 3, 11)
            leave_form.request_date_from = False
            leave_form.request_date_to = False
            leave_form.work_entry_type_id = self.env['hr.work.entry.type']
            leave_form.request_date_from = date(2022, 3, 11)
            leave_form.request_date_to = date(2022, 3, 11)
            leave_form.work_entry_type_id = self.holidays_type_1

    def test_calendar_event_create_access_rights(self):
        """Test that a manager can validate a leave request for an employee linked to a portal user.
        Customers defined custom ACLs and record rules to support the possibility to assign a portal user to employees
        and still be able to manage their holidays.
        """
        # Add the required accesses to allow portal users to create `calendar.event`.
        # This reflects the customization done by customers for the reason explained above.
        self.env['ir.access'].create([
            # Read access on `mail.activity.type` for portal required for
            # https://github.com/odoo/odoo/blob/cc0060e889603eb2e47fa44a8a22a70d7d784185/addons/calendar/models/calendar_event.py#L734
            {
                'name': 'Portal can read mail.activity.type',
                'model_id': self.env.ref('mail.model_mail_activity_type').id,
                'group_id': self.env.ref('base.group_portal').id,
                'operation': 'r',
            },
            # Read access on `mail.activity` for portal required for
            # https://github.com/odoo/odoo/blob/cc0060e889603eb2e47fa44a8a22a70d7d784185/addons/calendar/models/calendar_event.py#L786
            # https://github.com/odoo/odoo/blob/cc0060e889603eb2e47fa44a8a22a70d7d784185/addons/calendar/models/calendar_event.py#L882
            # Restrict portals to their own activities
            # so they cannot read the activities of other users
            {
                'name': 'Portal own mail activity',
                'model_id': self.env.ref('mail.model_mail_activity').id,
                'group_id': self.env.ref('base.group_portal').id,
                'operation': 'r',
                'domain': "['|', ('user_id', '=', user.id), ('create_uid', '=', user.id)]",
            },
            # Read and create acess on `calendar.event` for portal required for
            # https://github.com/odoo/odoo/blob/cc0060e889603eb2e47fa44a8a22a70d7d784185/addons/hr_holidays/models/hr_leave.py#L894-L898
            # Write and unlink added to match the customer customization + out of common sense,
            # if you give create to portal for their own events,
            # you give write and unlink so they can manage their own events
            {
                'name': 'Portal own calendar events',
                'model_id': self.env.ref('calendar.model_calendar_event').id,
                'group_id': self.env.ref('base.group_portal').id,
                'operation': 'crud',
                'domain': "[('partner_ids', 'in', user.partner_id.id)]",
            },
            # Read and create acess on `calendar.event` for portal required for
            # https://github.com/odoo/odoo/blob/cc0060e889603eb2e47fa44a8a22a70d7d784185/addons/calendar/models/calendar_event.py#L760-L768
            # Write and unlink added to match the customer customization + out of common sense,
            # if you give create to portal for their own events attendees,
            # you give write and unlink so they can manage their own attendees
            {
                'name': 'Portal own calendar attendees',
                'model_id': self.env.ref('calendar.model_calendar_attendee').id,
                'group_id': self.env.ref('base.group_portal').id,
                'operation': 'crud',
                'domain': "[('partner_id', '=', user.partner_id.id)]",
            }])

        # Create a portal user and assign it to the employee
        user_portal = self.env['res.users'].create({
            'name': 'Portal', 'login': 'portal_user', 'password': 'portal_user',
            'group_ids': [(6, 0, [self.env.ref('base.group_portal').id])],
        })
        self.employee_emp.user_id = user_portal

        # As a manager, create a leave request for the employee linked to a portal user
        with freeze_time('2025, 1, 8'):
            leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
                'name': 'Holiday Request',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.holidays_type_1.id,
                'request_date_from': (datetime.today() - relativedelta(days=7)),
                'request_date_to': datetime.today(),
                'number_of_days': 1,
            })

        # Assert the employee cannot approve his own leave request
        with self.assertRaises(AccessError):
            leave.with_user(self.user_employee_id).action_approve()

        # Assert the manager can approve the leave request assign to portal employee
        leave.with_user(self.user_hrmanager_id).action_approve()


    def test_group_leave_conflicting_days_computation(self):
        """Test that a group leave that overrides existing approved time off days
        correctly computes the duration of each leave.
        """
        LeaveType = self.env['hr.work.entry.type'].with_user(self.user_hrmanager_id)
        self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
            'name': 'Annual Time Off',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_4.id,
            'number_of_days': 20,
            'date_from': '2026-01-01',
        })

        # Create existing approved time off: Feb 23 - Feb 24 (2 days) and Feb 26 - Feb 27
        leave1, leave2 = self.env['hr.leave'].with_user(self.user_employee_id).create([
            {
                'name': 'Approved Leave 1',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.holidays_type_4.id,
                'request_date_from': '2026-02-23',
                'request_date_to': '2026-02-24',
            },
            {
                'name': 'Approved Leave 2',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.holidays_type_1.id,
                'request_date_from': '2026-02-26',
                'request_date_to': '2026-02-27',
            }])

        leave1.with_user(self.user_hrmanager_id).action_approve()
        self.assertEqual(leave1.number_of_days, 2, "Approved Leave 1 should be 2 days")

        leave2.with_user(self.user_hrmanager_id).action_approve()
        self.assertEqual(leave2.number_of_days, 2, "Approved Leave 2 should be 2 days")

        # Create Training Leave Type
        training_type = LeaveType.create({
            'name': 'Training',
            'code': 'Training',
            'requires_allocation': False,
            'leave_validation_type': 'no_validation',
            'request_unit': 'day',
        })

        # Use the Wizard to create a Training for the whole company: Feb 24 - Feb 26
        # This overlaps with two days of approved allocated leaves
        # Last day of leave 1 and first day of leave 2
        leave_wizard = self.env['hr.leave.generate.multi.wizard'].create({
            'work_entry_type_id': training_type.id,
            'date_from': date(2026, 2, 24),
            'date_to': date(2026, 2, 26),
            'employee_ids': [self.employee_emp_id],
        })
        leave_wizard.action_generate_time_off()
        generated_training = self.env['hr.leave'].search([
            ('employee_id', '=', self.employee_emp_id),
            ('work_entry_type_id', '=', training_type.id),
            ('request_date_from', '=', '2026-02-24')
        ])

        # ASSERTS
        # Assert correct duration calculation for the training leave
        self.assertEqual(generated_training.number_of_days, 3.0,
            "The training (Feb 25-27) should be 3 days, since it overrides other leaves.")

        # Assert the original time off was split correctly
        # It should now only cover Feb 23 (1 day) and Feb 27 (1 day)
        leave1.invalidate_recordset(['number_of_days', 'request_date_to'])
        self.assertEqual(leave1.request_date_to, date(2026, 2, 23),
            "Leave 1 should have been shortened to end before the training.")
        self.assertEqual(leave1.number_of_days, 1.0,
            "Leave 1 duration should have been updated to 1 day.")

        leave2.invalidate_recordset(['number_of_days', 'request_date_to'])
        self.assertEqual(leave2.request_date_from, date(2026, 2, 27),
            "Leave 2 should have been shortened to start after the training.")
        self.assertEqual(leave2.number_of_days, 1.0,
            "Leave 2 duration should have been updated to 1 day.")

        resource_calendar_leaves = self.env['resource.calendar.leaves'].search([
            ('holiday_id', 'in', (leave1 + leave2).ids),
        ])
        self.assertEqual(len(resource_calendar_leaves), 2, "There should still be 2 resource calendar leaves for Leave 1 and Leave 2.")

        resource_leave1 = resource_calendar_leaves.filtered(lambda rl: rl.holiday_id == leave1)
        resource_leave2 = resource_calendar_leaves.filtered(lambda rl: rl.holiday_id == leave2)

        self.assertEqual(resource_leave1.date_from, leave1.date_from, "Resource leave 1 start datetime mismatch")
        self.assertEqual(resource_leave1.date_to, leave1.date_to, "Resource leave 1 end datetime mismatch")
        self.assertEqual(resource_leave1.date_to.date(), date(2026, 2, 23))

        self.assertEqual(resource_leave2.date_from, leave2.date_from, "Resource leave 2 start datetime mismatch")
        self.assertEqual(resource_leave2.date_to, leave2.date_to, "Resource leave 2 end datetime mismatch")
        self.assertEqual(resource_leave2.date_from.date(), date(2026, 2, 27))


    def test_leave_request_both_notified_users(self):
        """ Test the Fallback to Responsible Users are notified when a leave request is made
        with ("both","By Employee's Approver and Time Off Officer") set for leave_validation_type,
          even if the employee has no manager or time off officer. """
        user_admin = self.env.ref('base.user_admin')
        employee_admin = self.env['hr.employee'].search([('user_id', '=', user_admin.id)])
        self.employee_emp.write({"parent_id": employee_admin.id, "leave_manager_id": False})
        leave_type = self.env['hr.work.entry.type'].with_user(self.user_hrmanager_id)
        holidays_type_5 = leave_type.create({
            'name': 'Limited with 2 approvals and Responsible IDS',
            'request_unit': 'hour',
            'requires_allocation': False,
            'employee_requests': 'yes',
            'leave_validation_type': 'both',
            'code': 'PARADISE10'
        })

        request = self.env['hr.leave'].with_user(self.employee_emp.user_id).with_context(
            mail_create_nolog=False,
            mail_create_nosubscribe=False,
            mail_notrack=False,
            tracking_disable=False,
        ).create({
            'name': '2 Approvers with no manager or time off Leave Request',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': holidays_type_5.id,
            'request_date_from': '2026-02-24',
            'request_date_to': '2026-02-24',
            'request_hour_from': 8,
            'request_hour_to': 12,
        })
        message_partner_ids = request.message_partner_ids
        self.assertEqual(len(request.message_partner_ids), 2)
        self.assertIn(self.employee_emp.user_id.partner_id, message_partner_ids)
        self.assertIn(user_admin.partner_id, message_partner_ids)


    # request_date_hour_from/to: the writable pair a request is positioned with


    def test_the_report_calendar_shows_the_same_position(self):
        """ The overview draws and filters on that clock too, asking hr.leave as superuser. """
        leave = self._leave(self.holidays_type_hours, tz='Asia/Tokyo',
                            request_hour_from=9, request_hour_to=12)
        self.env.flush_all()  # the report is a SQL view over hr_leave

        report = self.env['hr.leave.report.calendar'].search([('leave_id', '=', leave.id)])
        self.assertEqual(
            (report.request_date_hour_from, report.request_date_hour_to),
            (leave.request_date_hour_from, leave.request_date_hour_to),
            "09:00 in Tokyo is 09:00 on the overview of a reader in Brussels",
        )
        self.assertNotEqual(leave.date_from, report.request_date_hour_from,
                            "premise: the real instant it restamps says another hour")

        found = self.env['hr.leave.report.calendar'].with_user(self.user_employee).search([
            ('request_date_hour_from', '<', self._utc(self._wall(self.tuesday))),
            ('request_date_hour_to', '>', self._utc(self._wall(self.monday))),
            ('employee_id', '=', leave.employee_id.id),
        ])
        self.assertEqual(found.sudo().leave_id, leave,
                         "a plain employee is shown time off hr.leave would keep from them")

    def test_moving(self):
        for label, work_entry_type, vals, move, expected in [
            ("a day, onto its afternoon", self.holidays_type_half,
                {},
                (datetime(2030, 9, 2, 12, 0), datetime(2030, 9, 3, 0, 0)),
                (self.monday, self.monday, 'pm', 0.5)),
            # several days are whole days: half a day of move is a whole one
            ("two days, by half a day", self.holidays_type_half,
                {'request_date_to': self.tuesday},
                (datetime(2030, 9, 2, 12, 0), datetime(2030, 9, 4, 12, 0)),
                (self.tuesday, self.wednesday, 'full', 2)),
            ("a whole day, by half a day", self.holidays_type_half,
                {},
                (datetime(2030, 9, 2, 12, 0), datetime(2030, 9, 3, 12, 0)),
                (self.tuesday, self.tuesday, 'full', 1)),
            ("a morning, across midnight", self.holidays_type_half,
                {'request_duration': 'am'},
                (datetime(2030, 9, 2, 20, 0), datetime(2030, 9, 3, 8, 0)),
                (self.tuesday, self.tuesday, 'am', 0.5)),
            # days have no boundary inside a day: half a day of move is a whole one
            ("in days, by half a day", self.holidays_type_1,
                {'request_date_to': self.tuesday},
                (datetime(2030, 9, 2, 12, 0), datetime(2030, 9, 4, 12, 0)),
                (self.tuesday, self.wednesday, 'full', 2)),
            # the parts of a split carry no duration
            ("in days, with no duration, by half a day", self.holidays_type_1,
                {'request_date_to': self.tuesday, 'request_duration': False},
                (datetime(2030, 9, 2, 12, 0), datetime(2030, 9, 4, 12, 0)),
                (self.tuesday, self.wednesday, 'full', 2)),
            ("in days, by a whole day", self.holidays_type_1,
                {'request_date_to': self.tuesday},
                (datetime(2030, 9, 3, 0, 0), datetime(2030, 9, 5, 0, 0)),
                (self.tuesday, self.wednesday, 'full', 2)),
        ]:
            with self.subTest(label):
                leave = self._leave(work_entry_type, **vals)
                self._move(leave, *move)
                self._assert_position(leave, *expected)


    def test_writing_one_bound_only(self):
        leave = self._leave(self.holidays_type_half)
        self._move(leave, wall_to=datetime(2030, 9, 2, 12, 0))
        self._assert_position(leave, self.monday, self.monday, 'am', 0.5)
        self._move(leave, wall_to=datetime(2030, 9, 3, 0, 0))
        self._assert_position(leave, self.monday, self.monday, 'full', 1)
        self._move(leave, wall_from=datetime(2030, 9, 2, 12, 0))
        self._assert_position(leave, self.monday, self.monday, 'pm', 0.5)


    def test_a_duration_that_followed_a_moved_bound_leaves_that_bound_alone(self):
        """ Hours are placed in wall clock hours but counted in worked ones. """
        worked = self.env['hr.work.entry.type'].create({
            'name': 'Hours worked', 'code': 'test_hours_worked', 'requires_allocation': False,
            'leave_validation_type': 'hr', 'request_unit': 'hour',
            'unit_of_measure': 'hour', 'count_as': 'working_time',
        })
        leave = self._leave(worked, request_date_to=self.wednesday,
                            request_hour_from=8, request_hour_to=17)
        self.assertEqual((leave.state, leave.number_of_hours), ('confirm', 24),
                         "premise: three whole days, still movable")

        with Form(leave) as form:
            form.request_date_hour_to = self._utc(self._wall(self.wednesday, 12))
            self.assertEqual(form.number_of_hours, 20, "premise: the duration followed")
            self.assertEqual(form.request_hour_to, 12,
                             "the end was sent where 20 hours of wall clock would end")
        self.assertEqual((leave.request_date_to, leave.request_hour_to), (self.wednesday, 12))
        self.assertEqual(leave.number_of_hours, 20)

    def test_a_working_time_in_hours_asked_for_without_hours(self):
        """ A working time asking for no hours still covers the day it stands on: a
        request with no extent has nowhere to go. """
        worked = self.env['hr.work.entry.type'].create({
            'name': 'Hours worked', 'code': 'test_hours_worked_alone', 'requires_allocation': False,
            'leave_validation_type': 'hr', 'request_unit': 'hour',
            'unit_of_measure': 'hour', 'count_as': 'working_time',
        })
        leave = self._leave(worked)
        self.assertEqual(
            (leave.date_from, leave.date_to),
            (self._utc(self._wall(self.monday, 8)), self._utc(self._wall(self.monday, 16))),
            "the request borrowed the start and the hours of the day it stands on",
        )
        self.assertEqual(leave.number_of_hours, 8)

        # mapping any of these back would end the request the day before
        for label, wall_from, wall_to in (
            ('an echo of the compute', self._wall(self.monday, 8), self._wall(self.monday, 16)),
            ('the end dragged onto the start', None, self._wall(self.monday, 8)),
            ('the start dragged past the end', self._wall(self.monday, 18), None),
        ):
            with self.subTest(label):
                self._move(leave, wall_from, wall_to)
                leave.flush_recordset()
                self.assertEqual((leave.request_date_from, leave.request_date_to),
                                 (self.monday, self.monday), "the request was left alone")
                self.assertEqual(leave.number_of_hours, 8)


    def test_a_duration_is_planned_within_the_selected_days(self):
        """ A duration is planned in the working hours of the days the request selects:
        what does not fit in them is refused, not spread onto the days after. """
        leave = self._leave(self.holidays_type_hours, request_hour_from=9, request_hour_to=13)
        leave.write({'number_of_hours': 7})
        self.assertEqual(leave.request_hour_to, 17, "the end moved past the break, which is not worked")
        with self.assertRaises(ValidationError):
            leave.write({'number_of_hours': 8})


    def test_export_reimport_time_off(self):
        """ The file of "Export All" (hr_leave_export.js) is re-imported in place: a pending
        request is updated instead of duplicated, and an approved one is refused with an
        explanation."""
        # requested by the employee himself, so that it is not approved right away
        leaves = self.env['hr.leave'].with_user(self.user_hrmanager_id).create([{
            'employee_id': self.employee_hrmanager_id,
            'work_entry_type_id': self.holidays_type_1.id,
            'request_date_from': request_date,
            'request_date_to': request_date,
        } for request_date in ('2026-03-02', '2026-03-09')]).with_env(self.env)
        pending_leave, approved_leave = leaves
        approved_leave._action_validate()
        self.assertEqual(leaves.mapped('state'), ['confirm', 'validate'])

        # same fields as TIME_OFF_EXPORT_FIELDS in hr_leave_export.js, whose "External ID"
        # header is the one the import auto-maps to the id field
        export_fields = ['id', 'employee_id', 'work_entry_type_id/id', 'request_date_from', 'request_date_to']
        rows = [[str(value) for value in row] for row in leaves.export_data(export_fields)['datas']]

        def import_rows(rows):
            # what the import wizard calls, with the context it sets
            return self.env['hr.leave'].with_context(import_file=True).load(export_fields, rows)

        pending_row = [*rows[0][:3], '2026-03-03', '2026-03-03']
        result = import_rows([pending_row])
        self.assertFalse(result['messages'])
        self.assertEqual(result['ids'], pending_leave.ids, "The pending request is updated, not duplicated")
        self.assertEqual(pending_leave.request_date_from, date(2026, 3, 3))
        self.assertEqual(self.env['hr.leave'].search_count([('employee_id', '=', self.employee_hrmanager_id)]), 2)

        result = import_rows([rows[1]])
        self.assertEqual(len(result['messages']), 1)
        self.assertRegex(result['messages'][0]['message'], r"unapprove it first \(Bastien HrManager: .*\)\.\nTo import it as a new time off request")


    def test_display_name_follows_the_user(self):
        leave = self.env['hr.leave'].create({
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_1.id,
            'request_date_from': date(2024, 1, 8),
            'request_date_to': date(2024, 1, 8),
        }).with_context(hide_employee_name=True, group_by=['employee_id'])
        self.assertIn(self.holidays_type_1.name, leave.with_user(self.user_hrmanager).display_name)
        self.assertNotIn(self.holidays_type_1.name, leave.with_user(self.user_employee).display_name,
                         "the time type is only shown to the time off officers")

    def test_limited_type_not_enough_days(self):
        with freeze_time('2022-01-05'):
            self.env['hr.leave.allocation'].with_user(self.user_hruser_id).create({
                'name': 'Days for limited category',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.holidays_type_2.id,
                'number_of_days': 2,
                'state': 'confirm',
                'date_from': time.strftime('%Y-01-01'),
                'date_to': time.strftime('%Y-12-31'),
            })

            # Employee cannot take a leave longer than the allocation
            with self.assertRaises(ValidationError):
                self.env['hr.leave'].with_user(self.user_employee_id).create({
                    'name': 'Invalid Hol21',
                    'employee_id': self.employee_emp_id,
                    'work_entry_type_id': self.holidays_type_2.id,
                    'request_date_from': time.strftime('2022-02-01'),
                    'request_date_to': time.strftime('2022-02-04'),
                })

    def test_limited_type_not_enough_days_on_end_date_write(self):
        """ Moving only the end date of a request checks the allocation """
        with freeze_time('2022-01-05'):
            allocation = self.env['hr.leave.allocation'].with_user(self.user_hruser_id).create({
                'name': 'Days for limited category',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.holidays_type_2.id,
                'number_of_days': 2,
                'state': 'confirm',
                'date_from': '2022-01-01',
                'date_to': '2022-12-31',
            })
            self.assertEqual(allocation.state, 'validate')
            leave = self.env['hr.leave'].with_user(self.user_employee_id).create({
                'name': 'Hol21',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.holidays_type_2.id,
                'request_date_from': '2022-02-01',
                'request_date_to': '2022-02-02',
            })
            with self.assertRaises(ValidationError):
                leave.with_user(self.user_employee_id).write({'request_date_to': '2022-02-04'})

    @mute_logger('odoo.models.unlink', 'odoo.addons.mail.models.mail_mail')
    def test_timezone_company_leave_request(self):
        """ Create a leave request for a company in another timezone """
        company = self.env['res.company'].create({'name': "Hergé"})
        company.tz = 'Australia/Sydney'  # GMT+12
        company.resource_calendar_id = self.env['resource.calendar'].create({
            'attendance_ids': [
                (0, 0,
                    {
                        'dayofweek': weekday,
                        'hour_from': hour,
                        'hour_to': hour + 4,
                    })
                for weekday in ['0', '1', '2', '3', '4']
                for hour in [8, 13]
            ],
            'company_id': company.id,
            'name': 'Standard 40h/week',
        })
        leave = self.env['hr.leave'].new({
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.holidays_type_1.id,
            'company_id': company.id,
            'request_date_from': date(2019, 5, 6),
            'request_date_to': date(2019, 5, 6),
            'request_hour_from': 8,  # 8:00 AM in the company's timezone
            'request_hour_to': 17,  # 5:00 PM in the company's timezone
        })
        self.assertEqual(leave.date_from, datetime(2019, 5, 6, 6, 0, 0), "It should have been localized in the Employee timezone")
        self.assertEqual(leave.date_to, datetime(2019, 5, 6, 15, 0, 0), "It should have been localized in the Employee timezone")

    def test_expired_allocation(self):
        self.env['hr.leave.allocation'].create({
            'name': 'Expired Allocation',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_2.id,
            'number_of_days': 20,
            'state': 'confirm',
            'date_from': '2020-01-01',
            'date_to': '2020-12-31',
        })

        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_user(self.user_employee_id).create({
                'name': 'Holiday Request',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.holidays_type_2.id,
                'request_date_from': '2021-09-01',
                'request_date_to': '2021-09-01',
            })
        self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'Holiday Request',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_2.id,
            'request_date_from': '2020-09-01',
            'request_date_to': '2020-09-01',
        })

    def test_no_days_expired(self):
        # First expired allocation
        self.env['hr.leave.allocation'].create({
            'name': 'Expired Allocation',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_2.id,
            'number_of_days': 20,
            'state': 'confirm',
            'date_from': '2020-01-01',
            'date_to': '2020-12-31',
        })
        self.env['hr.leave.allocation'].create({
            'name': 'Expired Allocation',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_2.id,
            'number_of_days': 3,
            'state': 'confirm',
            'date_from': '2021-01-01',
            'date_to': '2021-12-31',
        })
        # Try creating a request that could be validated if allocation1 was still valid
        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_user(self.user_employee_id).create({
                'name': 'Holiday Request',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': self.holidays_type_2.id,
                'request_date_from': '2021-09-06',
                'request_date_to': '2021-09-10',
            })
        # This time we have enough days
        self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'Holiday Request',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_2.id,
            'request_date_from': '2021-09-06',
            'request_date_to': '2021-09-08',
        })

    def test_time_off_irregular_working_schedule(self):
        # Test a specific case where `_get_attendances` bugged out when a
        # very specific working schedule was used.
        calendar = self.env['resource.calendar'].create({
            'name': 'Irregular Working Schedule (monday morning - wednesday afternoon)',
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 17}),
            ],
        })
        self.employee_emp.resource_calendar_id = calendar
        # Take a time off on the next tuesday (when the employee is not
        # supposed to work) Previously this would raise a ValidationError.
        next_tuesday = date_utils.start_of(fields.Date.today() + relativedelta(days=7), 'week') + relativedelta(days=1)
        time_off = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Holiday Request',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_1.id,
            'request_date_from': next_tuesday,
            'request_date_to': next_tuesday,
        })
        self.assertEqual(time_off.number_of_days, 0)

    def test_prevent_misplacement_of_allocations_without_end_date(self):
        """
            The objective is to check that it is not possible to place leaves
            for which the interval does not correspond to the interval of allocations.
        """
        work_entry_type_A = self.env['hr.work.entry.type'].with_user(self.user_hrmanager_id).create({
            'name': 'Type A',
            'code': 'Type A',
            'requires_allocation': True,
            'employee_requests': True,
            'leave_validation_type': 'hr',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        # Create allocations with no end date
        self.env['hr.leave.allocation'].create([
            {
                'name': 'Type A march 1 day without date to',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': work_entry_type_A.id,
                'number_of_days': 1,
                'state': 'confirm',
                'date_from': '2023-01-03',
            },
            {
                'name': 'Type A april 5 day without date to',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': work_entry_type_A.id,
                'number_of_days': 5,
                'state': 'confirm',
                'date_from': '2023-04-01',
            },
        ])

        trigger_error_leave = {
            'name': 'Holiday Request',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': work_entry_type_A.id,
            'request_date_from': '2023-03-14',
            'request_date_to': '2023-03-16',
        }

        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_user(self.user_employee_id).create(trigger_error_leave)

    def test_time_off_creation_without_allocation(self):
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Smart Leave',
            'code': 'Smart Leave',
            'requires_allocation': True,
            'leave_validation_type': 'hr',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        with self.assertRaises(ValidationError):
            self.env['hr.leave'].create({
                'name': 'Smart Leave Request',
                'employee_id': self.employee_emp_id,
                'work_entry_type_id': work_entry_type.id,
                'request_date_from': '2024-07-01',
                'request_date_to': '2024-07-02',
            })

    def test_group_leave_hourly_conflict(self):
        """Ensure batch generation fails if overlapping hourly time off exists
        and does not unlink the related calendar leaves."""

        # Create an hourly leave and validate it
        LeaveType = self.env['hr.work.entry.type'].with_user(self.user_hrmanager_id)
        hourly_type = LeaveType.create({
            'name': 'Hourly Leave',
            'code': 'Hourly Leave',
            'request_unit': 'hour',
            'requires_allocation': False,
            'leave_validation_type': 'both',
        })
        hourly_leave = self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'Hourly Leave',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': hourly_type.id,
            'request_date_from': '2026-02-24',
            'request_date_to': '2026-02-24',
            'request_hour_from': 8,
            'request_hour_to': 12,
        })
        hourly_leave.with_user(self.user_hrmanager_id).action_approve()

        # Check that the leave exists and is linked to a calendar leave
        calendar_leave = self.env['resource.calendar.leaves'].search([
            ('holiday_id', '=', hourly_leave.id)
        ])
        self.assertTrue(calendar_leave)

        # Create a group leave that overlaps with the hourly leave
        training_type = LeaveType.create({
                    'name': 'Training',
                    'code': 'Training',
                    'requires_allocation': False,
                    'leave_validation_type': 'no_validation',
                    'request_unit': 'day',
                })
        leave_wizard = self.env['hr.leave.generate.multi.wizard'].create({
            'work_entry_type_id': training_type.id,
            'date_from': date(2026, 2, 24),
            'date_to': date(2026, 2, 24),
            'employee_ids': [self.employee_emp_id],
        })

        # ASSERTIONS
        # Should raise an error and the approved leave should not be changed or removed
        with self.assertRaises(UserError):
            leave_wizard.action_generate_time_off()

        self.assertTrue(calendar_leave.exists(), "Calendar leaves should not be unlinked on error")

        hourly_leave.invalidate_recordset()
        self.assertEqual(hourly_leave.state, 'validate')

    def test_group_time_off_wizard_without_work_entry_type(self):
        """Test group time off wizard creation when no work entry types exist."""
        # Archive all existing work entry types to control the test environment
        self.env["hr.work.entry.type"].search([]).write({'active': False})

        wizard = self.env['hr.leave.generate.multi.wizard'].new({
            'employee_ids': (self.employee_emp + self.employee_hruser).ids,
        })

        self.assertFalse(wizard.valid_work_entry_type_ids)

    def test_position_is_unset_without_request_dates(self):
        leave = self.env['hr.leave'].new({
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.holidays_type_1.id,
            'request_date_from': False,
            'request_date_to': False,
        })
        self.assertFalse(leave.request_date_hour_from)
        self.assertFalse(leave.request_date_hour_to)

    def test_overriding_leaves_amends_resource_calendar_dates(self):
        """
        Test that a leave override (employee departure or group leave) correctly amends the resource
        calendar leave instead of just removing it.
        """
        self.employee_emp.create_version({
            'date_version': date(2025, 1, 1),
        })
        self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
            'name': 'Annual Time Off',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_4.id,
            'number_of_days': 30,
            'date_from': '2026-01-01',
        })

        # Create a leave for the whole month
        employee_leave = self.env['hr.leave'].with_user(self.user_employee_id).create({
            'name': 'Employee Full Month Leave',
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.holidays_type_4.id,
            'request_date_from': '2026-03-01',
            'request_date_to': '2026-03-31',
        })
        employee_leave.with_user(self.user_hrmanager_id).action_approve()

        # Assert the leave is for the full month
        self.assertEqual(employee_leave.number_of_days, 22, "Employee Full Month Leave should be 22 days")
        self.assertEqual(employee_leave.date_from.date(), date(2026, 3, 1), "Employee leave start date should initially match the expected start date")
        self.assertEqual(employee_leave.date_to.date(), date(2026, 3, 31), "Employee leave end date should initially match the expected end date")

        # Verify the resource calendar leave was created and matches the employee leave dates
        resource_leave = self.env['resource.calendar.leaves'].search([
            ('holiday_id', '=', employee_leave.id),
        ])
        self.assertTrue(resource_leave)
        self.assertEqual(resource_leave.date_to.date(), employee_leave.date_to.date(), "Employee leave end date should initially match the expected end date")
        self.assertEqual(resource_leave.date_from.date(), employee_leave.date_from.date(), "Resource calendar leave start date should initially match the expected start date")

        # Register employee departure in the middle of the month
        departure_date = date(2026, 3, 15)
        departure = self.env['hr.employee.departure'].create({
            'employee_id': self.employee_emp_id,
            'dismissal_date': departure_date,
            'departure_reason_id': self.env.ref('hr.departure_fired').id,
            'departure_description': "Didn't bring coffee",
        })
        departure.action_register()

        # The leave should be cut at the departure time, but still validated
        self.assertEqual(employee_leave.state, 'validate', "Employee leave should still be validated after departure")
        self.assertEqual(employee_leave.date_from.date(), date(2026, 3, 1), "Employee leave start date should remain unchanged after departure")
        self.assertEqual(employee_leave.date_to.date(), departure_date, "Employee leave end date should be updated to the departure date")

        # resource.calendar.leaves entry should still exist but the dates should be amended to match the updated leave dates
        self.assertTrue(resource_leave.exists(), "Resource calendar leave should still exist after employee departure")
        self.assertEqual(resource_leave.date_from.date(), date(2026, 3, 1), "Resource calendar leave start date should match the updated leave start date")
        self.assertEqual(resource_leave.date_to.date(), departure_date, "Resource calendar leave end date should match the updated leave end date")

    def test_working_time_beyond_the_schedule_becomes_overtime(self):
        """
        10h of Work from 08:00 on a day scheduled 08:00-12:00 and 13:00-17:00 end at 18:00 the
        same day, and the 2 hours beyond the schedule become overtime.
        """
        work = self.env['hr.work.entry.type'].create({
            'name': 'Attendance TEST',
            'code': 'ATT_TEST',
            'request_unit': 'hour',
            'requires_allocation': False,
        })
        overtime_type = self.env['hr.work.entry.type'].create({
            'name': 'Overtime TEST',
            'code': 'OT_TEST',
        })
        overtime_rule = self.env['hr.time.rule'].create({
            'name': 'Employee Schedule Rule TEST',
            'calendar_source': 'employee',
            'quantity_period': 'day',
            'condition_work_entry_type_ids': [Command.link(work.id)],
            'work_entry_type_id': overtime_type.id,
        })
        self.env['hr.time.rule'].search([]).active = False
        overtime_rule.active = True
        employee = self._employee_on(self.company.resource_calendar_id)

        with Form(self.env['hr.leave'].with_context(default_employee_id=employee.id)) as form:
            form.work_entry_type_id = work
            form.request_date_hour_from = self._utc(self._wall(self.monday, 8))
            form.request_date_hour_to = self._utc(self._wall(self.monday, 17))
            form.number_of_hours = 10
            self.assertEqual(form.request_hour_to, 18, "08:00 + 10h ends at 18:00, on the same day")
        leave = form.record

        overtime = self.env['hr.leave'].search([('source_leave_id', '=', leave.id)])
        self.assertEqual((leave.date_from, leave.date_to, leave.number_of_hours),
                         (self._utc(self._wall(self.monday, 8)), self._utc(self._wall(self.monday, 16)), 8),
                         "the 8 scheduled hours stay Work")
        self.assertEqual((overtime.work_entry_type_id, overtime.date_from, overtime.date_to),
                         (overtime_rule.work_entry_type_id,
                          self._utc(self._wall(self.monday, 16)), self._utc(self._wall(self.monday, 18))),
                         "the 2 hours beyond the schedule are overtime")
