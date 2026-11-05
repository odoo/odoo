from datetime import date, datetime, timedelta
from unittest.mock import patch

from freezegun import freeze_time
from lxml import etree

from odoo.exceptions import ValidationError
from odoo.fields import Command, Date, Datetime
from odoo.tests import Form, tagged, users
from odoo.tools import format_date
from odoo.tools.float_utils import float_compare

from odoo.addons.hr_holidays.tools.leave_consumption_utils import LEAVE_CONSUMPTION_PRECISION
from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon


@tagged('allocation')
class TestAllocations(TestHrHolidaysCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.work_entry_type = cls.env['hr.work.entry.type'].create({
            'name': 'Time Off with no validation for approval',
            'code': 'Time Off with no validation for approval',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'no_validation',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        cls.department = cls.env['hr.department'].create({
            'name': 'Test Department',
        })
        cls.category_tag = cls.env['hr.employee.category'].create({
            'name': 'Test category'
        })
        cls.employee = cls.env['hr.employee'].create({
            'name': 'My Employee',
            'company_id': cls.company.id,
            'department_id': cls.department.id,
            'category_ids': [(4, cls.category_tag.id)],
        })

        cls.work_entry_type_paid = cls.env['hr.work.entry.type'].create({
            'name': 'Paid Time Off',
            'code': 'Paid Time Off',
            'requires_allocation': True,
            'allocation_validation_type': 'no_validation',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        cls.calendar_35h = cls.env['resource.calendar'].create({
            'name': 'Calendar - 35H',
            'company_id': cls.company.id,
            'attendance_ids': [(5, 0, 0),
                    (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '1', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '1', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '3', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '3', 'hour_from': 13, 'hour_to': 16}),
                    (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 12}),
                    (0, 0, {'dayofweek': '4', 'hour_from': 13, 'hour_to': 16})
                ]
        })
        cls.work_entry_type_diff_gran = cls.env['hr.work.entry.type'].create({
            'name': 'TO with hours unit of measure and day request unit',
            'code': 'TO with hours unit of measure and day request unit',
            'unit_of_measure': 'hour',
            'request_unit': 'day',
        })

    def test_allocation_multi_employee(self):
        employee_allocation = self.env['hr.leave.allocation.generate.multi.wizard'].create({
            'name': 'Bank Holiday',
            'employee_ids': [(4, self.employee.id), (4, self.employee_emp.id)],
            'work_entry_type_id': self.work_entry_type.id,
            'duration': 2,
        })

        employee_allocation.action_generate_allocations()

        num_of_allocations = self.env['hr.leave.allocation'].search_count([('employee_id', '=', self.employee.id)])
        self.assertEqual(num_of_allocations, 1)

    @users('Titus')
    def test_create_group_allocation_without_hr_right(self):
        employee_1, employee_2 = self.env['hr.employee'].sudo().create([
            {
                'name': 'Emp1',
                'leave_manager_id': self.user_responsible_id,
            }, {
                'name': 'Emp2',
                'leave_manager_id': self.user_responsible_id,
            },
        ])
        allocation_wizard = self.env['hr.leave.allocation.generate.multi.wizard'].create({
            'work_entry_type_id': self.work_entry_type.id,
            'date_from': date(2019, 5, 6),
            'date_to': date(2019, 5, 6),
            'employee_ids': (employee_1 + employee_2).ids,
            'duration': 2,
        })
        allocation_wizard.action_generate_allocations()

    def test_officer_own_allocation_request(self):
        """ A time off officer can request an allocation for themselves: it waits for the approval of someone else. """
        self.work_entry_type.allocation_validation_type = 'hr'
        allocation = self.env['hr.leave.allocation'].with_user(self.user_hruser).create({
            'employee_id': self.employee_hruser_id,
            'work_entry_type_id': self.work_entry_type.id,
            'number_of_days': 2,
        })
        self.assertEqual(allocation.state, 'confirm')

    def test_allocation_validated_notification(self):
        """ The employee is only notified of the approval of the allocations they requested themselves. """
        self.work_entry_type.allocation_validation_type = 'hr'
        subtype = self.env.ref('hr_holidays.mt_leave_allocation')
        partner = self.employee_emp.work_contact_id

        def approval_notifications(allocation):
            self.env.cr.precommit.run()
            return allocation.message_ids.filtered(lambda m: m.subtype_id == subtype and partner in m.partner_ids)

        given_allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager).create({
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.work_entry_type.id,
            'number_of_days': 2,
        })
        self.assertEqual(given_allocation.state, 'validate')
        self.assertFalse(approval_notifications(given_allocation), "An allocation given by the HR is not notified")

        requested_allocation = self.env['hr.leave.allocation'].with_user(self.user_employee).create({
            'employee_id': self.employee_emp_id,
            'work_entry_type_id': self.work_entry_type.id,
            'number_of_days': 2,
        })
        self.env.cr.precommit.run()
        requested_allocation.with_user(self.user_hrmanager).action_approve()
        self.assertEqual(requested_allocation.state, 'validate')
        self.assertTrue(approval_notifications(requested_allocation), "The approval of a requested allocation is notified")

    def test_allocation_request_day(self):
        self.work_entry_type.write({
            'name': 'Custom Time Off Test',
            'allocation_validation_type': 'hr'
        })

        employee_allocation = self.env['hr.leave.allocation'].create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type.id,
        })

        with Form(employee_allocation.with_context(is_employee_allocation=True), 'hr_holidays.hr_leave_allocation_view_form_dashboard') as allocation:
            allocation.number_of_days_display = 10
            employee_allocation = allocation.save()

        self.assertEqual(employee_allocation.name, "Custom Time Off Test (10.0 day(s))")

    def test_allocation_request_default_work_entry_type(self):
        company = self.add_company('base.test_company_template2', {'name': 'Antarctic Company', 'country_id': self.env.ref('base.aq').id})
        employee = self.env['hr.employee'].create({'name': 'Penguin', 'company_id': company.id})
        legal, requestable = self.env['hr.work.entry.type'].create([{
            'name': name,
            'code': name,
            'count_as': 'absence',
            'country_id': company.country_id.id,
            'requires_allocation': True,
            'employee_requests': employee_requests,
            'allocation_validation_type': 'no_validation',
            'sequence': sequence,
        } for name, employee_requests, sequence in [('Legal Time Off', False, 1), ('Requestable Time Off', True, 2)]])
        Allocation = self.env['hr.leave.allocation'].with_context(default_employee_id=employee.id)
        # nothing allocated yet: the first time type, even when the employee can't request it
        self.assertEqual(Allocation.default_get(['employee_id', 'work_entry_type_id'])['work_entry_type_id'], legal.id)
        self.env['hr.leave.allocation'].create({
            'employee_id': employee.id,
            'work_entry_type_id': legal.id,
            'number_of_days': 10,
            'date_from': date(date.today().year, 1, 1),
        }).action_approve()

        self.assertEqual(Allocation.default_get(['employee_id', 'work_entry_type_id'])['work_entry_type_id'], legal.id)
        # an allocation requested by the employee is of a time type they can request
        employee_request_defaults = Allocation.with_context(is_employee_allocation=True).default_get(['employee_id', 'work_entry_type_id'])
        self.assertEqual(employee_request_defaults['work_entry_type_id'], requestable.id)

    def test_allocation_request_half_days(self):
        self.work_entry_type.write({
            'name': 'Custom Time Off Test',
            'allocation_validation_type': 'hr'
        })

        employee_allocation = self.env['hr.leave.allocation'].create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type.id,
            'type_request_unit': 'half_day',
        })

        with Form(employee_allocation.with_context(is_employee_allocation=True), 'hr_holidays.hr_leave_allocation_view_form_dashboard') as allocation:
            allocation.number_of_days_display = 10
            employee_allocation = allocation.save()

        self.assertEqual(employee_allocation.name, "Custom Time Off Test (10.0 day(s))")

    def test_change_allocation_day_unit(self):
        self.work_entry_type.write({
            'name': 'Custom Time Off Test',
            'allocation_validation_type': 'hr',
        })

        employee_allocation = self.env['hr.leave.allocation'].create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type.id,
        })

        self.assertEqual(employee_allocation.number_of_days, 1.0)

    def test_allocation_hours_with_resource_calendar(self):
        self.work_entry_type.request_unit = 'hour'
        self.work_entry_type.unit_of_measure = 'hour'
        self.employee.resource_calendar_id = self.calendar_35h

        hour_type_allocation = self.env['hr.leave.allocation.generate.multi.wizard'].create({
            'name': 'Hours Allocation',
            'employee_ids': [(4, self.employee.id), (4, self.employee_emp.id)],
            'work_entry_type_id': self.work_entry_type.id,
            'duration': 10,
        })

        self.assertEqual(self.employee.resource_calendar_id.hours_per_day, 7.0)
        self.assertEqual(self.employee_emp.resource_calendar_id.hours_per_day, 8.0)

        hour_type_allocation.action_generate_allocations()

        # Find allocations created for individual employees
        employee_allocation = self.env['hr.leave.allocation'].search([
            ('employee_id', '=', self.employee.id),
        ])
        employee_emp_allocation = self.env['hr.leave.allocation'].search([
            ('employee_id', '=', self.employee_emp.id),
        ])

        self.assertEqual(employee_allocation.number_of_hours, 10)
        self.assertEqual(employee_emp_allocation.number_of_hours, 10)

    def test_allocation_hours_0_hour_calendar(self):
        self.work_entry_type.request_unit = 'hour'
        self.work_entry_type.unit_of_measure = 'hour'
        calendar_8h = self.employee_emp.resource_calendar_id
        self.employee.resource_calendar_id = self.env['resource.calendar'].create({
            'name': 'Calendar - 0H',
            'company_id': self.company.id,
            'calendar_type': 'fixed',
            'days_per_week': 5,
            'hours_per_day': 0,
        })
        self.assertEqual(self.employee.resource_calendar_id.hours_per_day, 0.0)
        self.assertEqual(calendar_8h.hours_per_day, 8.0)

        self.env['hr.leave.allocation.generate.multi.wizard'].create({
            'name': 'Hours Allocation',
            'employee_ids': [(4, self.employee.id), (4, self.employee_emp.id)],
            'work_entry_type_id': self.work_entry_type.id,
            'duration': 10,
        }).action_generate_allocations()

        employee_allocation = self.env['hr.leave.allocation'].search([
            ('employee_id', '=', self.employee.id),
        ])
        employee_emp_allocation = self.env['hr.leave.allocation'].search([
            ('employee_id', '=', self.employee_emp.id),
        ])
        self.assertEqual(employee_emp_allocation.number_of_hours, 10)

        # Editing the hours and switching back to a working schedule must not divide by zero
        employee_allocation.number_of_hours = 16
        self.assertEqual(employee_allocation.number_of_days, 0)
        self.employee.resource_calendar_id = calendar_8h
        employee_allocation.number_of_hours = 16
        self.assertEqual(employee_allocation.number_of_days, 2)

    def test_allocation_hours_recompute_on_schedule_change(self):
        self.work_entry_type.request_unit = 'hour'
        self.work_entry_type.unit_of_measure = 'hour'
        self.employee.resource_calendar_id = self.employee_emp.resource_calendar_id  # 8 hours/day

        allocation = self.env['hr.leave.allocation'].create({
            'name': 'Hours Allocation',
            'work_entry_type_id': self.work_entry_type.id,
            'employee_id': self.employee.id,
            'number_of_days': 7,  # 7 days * 8 hours/day = 56 hours
        })
        self.assertEqual(allocation.number_of_hours, 56)

        # Moving the employee to a 7 hours/day schedule must recompute the
        # allocation duration so the accrued hours stay unchanged.
        self.employee.resource_calendar_id = self.calendar_35h
        self.assertEqual(allocation.number_of_days, 8)  # 56 hours / 7 hours/day
        self.assertEqual(allocation.number_of_hours, 56)

        # A later accrual adds time at the new schedule (number_of_days += days).
        # The hours accrued under the old schedule must not be revalued.
        allocation.number_of_days += 8  # +8 days * 7 hours/day = +56 hours
        self.assertEqual(allocation.number_of_hours, 112)  # 56 + 56

    def test_change_allocation_hours_unit(self):
        self.work_entry_type.write({
            'name': 'Custom Time Off Test',
            'allocation_validation_type': 'hr',
        })

        employee_allocation = self.env['hr.leave.allocation'].create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type.id,
            'type_request_unit': 'hour',
        })

        self.assertEqual(employee_allocation.number_of_days, 1.0)

    def test_allowed_change_allocation(self):
        self.work_entry_type_paid.leave_validation_type = 'hr'
        allocation = self.env['hr.leave.allocation'].create({
            'name': 'Initial Allocation',
            'work_entry_type_id': self.work_entry_type_paid.id,
            'number_of_days': 20,
            'employee_id': self.employee.id,
            'date_from': date(2024, 1, 1),
        })

        leave_request = self.env['hr.leave'].create({
            'name': 'Leave Request',
            'work_entry_type_id': self.work_entry_type_paid.id,
            'request_date_from': date(2024, 1, 5),
            'request_date_to': date(2024, 1, 10),
            'employee_id': self.employee.id,
        })
        leave_request.action_approve()
        allocation.write({'number_of_days_display': 14, 'number_of_days': 14})
        self.assertEqual(allocation.number_of_days_display, 14)

        with self.assertRaisesRegex(ValidationError,
                r'You cannot reduce the duration below the duration of leaves already taken by the employee\.'):
            allocation.write({'number_of_days_display': 2, 'number_of_days': 2})

        allocation_with_pending_leave = self.env['hr.leave.allocation'].create({
            'name': 'Allocation With Pending Leave',
            'work_entry_type_id': self.work_entry_type_paid.id,
            'number_of_days': 5,
            'employee_id': self.employee_responsible.id,
            'date_from': date(2024, 1, 15),
        })
        pending_leave = self._create_leave(
            self.employee_responsible, self.work_entry_type_paid, date(2024, 1, 15), date(2024, 1, 19),
            validate=False, user=self.user_responsible,
        )
        self.assertEqual(pending_leave.state, 'confirm')
        with self.assertRaisesRegex(ValidationError,
                r'You cannot reduce the duration below the duration of leaves already taken by the employee\.'):
            allocation_with_pending_leave.write({'number_of_days_display': 4, 'number_of_days': 4})

    def test_disallowed_change_allocation_with_overlapping_allocations(self):
        # Creating the first allocation
        allocation_one = self.env['hr.leave.allocation'].create({
            'name': 'First Allocation',
            'work_entry_type_id': self.work_entry_type_paid.id,
            'number_of_days': 5,
            'employee_id': self.employee.id,
            'date_from': date(2024, 1, 1),
            'date_to': date(2024, 1, 30),
        })

        # Creating the second overlapping allocation
        self.env['hr.leave.allocation'].create({
            'name': 'Second Half Allocation',
            'work_entry_type_id': self.work_entry_type_paid.id,
            'number_of_days': 5,
            'employee_id': self.employee.id,
            'date_from': date(2024, 1, 20),
            'date_to': date(2024, 2, 20),
        })

        # Creating a leave request consuming days from both allocations
        leave_request = self.env['hr.leave'].create({
            'name': 'Leave Request Spanning Allocations',
            'work_entry_type_id': self.work_entry_type_paid.id,
            'request_date_from': date(2024, 1, 25),
            'request_date_to': date(2024, 2, 5),
            'employee_id': self.employee.id,
        })
        leave_request.action_approve()

        with self.assertRaises(ValidationError):
            allocation_one.write({'number_of_days_display': 2, 'number_of_days': 2})

        allocation_one.write({'number_of_days_display': 3, 'number_of_days': 3})

    def test_leave_spanning_two_allocations_in_western_timezone(self):
        """ A leave overlapping two consecutive allocations is split between
            them. The working hours used to split it are read in the employee's
            timezone, otherwise the parts do not add up to the duration of the
            leave and the difference is reported as a missing allocation.
        """
        self.employee.tz = 'America/Chicago'
        allocation_2025, allocation_2026 = self.env['hr.leave.allocation'].create([{
            'name': 'Allocation %s' % year,
            'work_entry_type_id': self.work_entry_type_paid.id,
            'employee_id': self.employee.id,
            'number_of_days': 10,
            'date_from': date(year, 1, 1),
            'date_to': date(year, 12, 31),
        } for year in (2025, 2026)])
        (allocation_2025 + allocation_2026).action_approve()

        # 3 working days covered by the 2025 allocation, 2 by the 2026 one
        leave = self.env['hr.leave'].create({
            'name': 'Leave Spanning Allocations',
            'work_entry_type_id': self.work_entry_type_paid.id,
            'request_date_from': date(2025, 12, 29),
            'request_date_to': date(2026, 1, 2),
            'employee_id': self.employee.id,
        })
        leave.action_approve()

        self.assertEqual(leave.number_of_days, 5)
        self.assertEqual(allocation_2025.leaves_taken, 3)
        self.assertEqual(allocation_2026.leaves_taken, 2)

    @users('admin')
    @freeze_time('2024-03-25')
    def test_allocation_dropdown_after_period(self):
        """
        Test when having two allocations of the same type with different
        time range and submitting a request will the allocations be
        shown correctly in the dropdown menu or not
        :return:
        """
        self.employee.company_id.country_id = self.env.ref('base.us')
        self.env.user.write({
            'company_ids': [(4, self.employee.company_id.id)]
        })

        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Compensatory Time Off',
            'code': 'LEAVE105',
            'count_as': 'absence',
            'requires_allocation': True,
            'country_id': self.employee.company_id.country_id.id,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        self.env['hr.leave.allocation'].create({
            'name': 'Alloc',
            'employee_id': self.employee.id,
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': 3,
            'date_from': date(2024, 1, 1),
            'date_to': date(2024, 4, 30)
        })

        self.env['hr.leave.allocation'].create({
            'name': 'Alloc2',
            'employee_id': self.employee.id,
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': 9,
            'date_from': date(2024, 5, 1),
            'date_to': date(2024, 12, 31)
        })

        # _compute_leaves depends on the context that is getting cleared
        self.env['hr.work.entry.type'].invalidate_model(['max_leaves', 'leaves_taken', 'virtual_remaining_leaves'])
        work_entry_type = work_entry_type.with_company(self.employee.company_id).with_context(
            employee_id=self.employee.id,
            leave_date_from='2024-08-18 06:00:00',  # for _compute_leaves
            default_date_from='2024-08-18 06:00:00',
            default_date_to='2024-08-18 15:00:00'
        )
        result = work_entry_type.name_search(domain=[['id', '=', work_entry_type.id]])
        display_country_name = not bool(self.env.companies and len(self.env.companies.mapped('country_id')) == 1)
        if display_country_name:
            self.assertEqual(result[0][1], f'Compensatory Time Off ({work_entry_type.country_id.name})')
        else:
            self.assertEqual(result[0][1], 'Compensatory Time Off')
        self.assertEqual(work_entry_type.remaining_leaves_label, '9 days left')

    def test_allocation_hourly_work_entry_type(self):
        """
        Make sure that the number of hours is correctly set on the allocation for an hourly leave type
        for an employee who works some other schedule than the default 8 hours per day.
        """
        employee = self.env['hr.employee'].create({
            'name': 'My Employee',
            'company_id': self.company.id,
            'resource_calendar_id': self.calendar_35h.id,
        })

        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Hourly Leave Type',
            'code': 'Hourly Leave Type',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'no_validation',
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
        })

        with Form(self.env['hr.leave.allocation'].with_user(self.user_hrmanager)) as allocation_form:
            allocation_form.employee_id = employee
            allocation_form.work_entry_type_id = work_entry_type
            allocation_form.number_of_hours = 10
            allocation = allocation_form.save()

        self.assertEqual(allocation.number_of_hours, 10.0)

    def test_create_allocation_from_company_with_no_employee_for_current_user(self):
        """
            This test makes sure that the allocation can be created if the current company doesn't have an employee
            linked to the loggedIn user.
        """
        self.user_hrmanager.employee_ids = False
        allocation_form = Form(self.env['hr.leave.allocation'].with_user(self.user_hrmanager))
        self.assertFalse(allocation_form.employee_id)
        allocation_form.employee_id = self.employee
        allocation_form.work_entry_type_id = self.work_entry_type
        allocation = allocation_form.save()
        self.assertTrue(allocation)

    @freeze_time('2026-01-01 12:00:00')
    def test_hr_leave_allocation_balance(self):
        """
            This test makes sure that the time off balance showed on the time off management kanban card is correct
        """
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Compensatory Time Off',
            'code': 'LEAVE105',
            'count_as': 'absence',
            'requires_allocation': True,
            'country_id': self.employee.company_id.country_id.id or self.env.ref('base.us').id,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        self.env['hr.leave.allocation'].sudo().create({
            'name': 'Alloc',
            'employee_id': self.employee.id,
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': 5,
            'date_from': date(2024, 1, 1),
            'date_to': date(2024, 4, 30)
        })

        self.env['hr.leave.allocation'].sudo().create({
            'name': 'Alloc',
            'employee_id': self.employee.id,
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': 10,
            'date_from': date(2024, 1, 1),
            'date_to': False
        })

        self.env['hr.leave.allocation'].sudo().create({
            'name': 'Alloc',
            'employee_id': self.employee.id,
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': 12,
            'date_from': date(2025, 1, 1),
            'date_to': date.today()
        })

        leave = self.env['hr.leave'].create({
            'employee_id': self.employee.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': date(2025, 1, 1),
            'request_date_to': date(2025, 1, 10)
        })
        leave._action_validate()

        self.assertEqual(leave.max_leaves, 22)
        self.assertEqual(leave.virtual_remaining_leaves, 14)

    def test_allocation_request_with_date_from(self):
        allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager)
        allocation_view = 'hr_holidays.hr_leave_allocation_view_form'
        with self.assertRaises(AssertionError):
            with Form(allocation, allocation_view) as allocation_form:
                allocation_form.work_entry_type_id = self.work_entry_type
                allocation_form.date_from = False

        with Form(allocation, allocation_view) as allocation_form:
            date_from = Date.today()
            allocation_form.work_entry_type_id = self.work_entry_type
            allocation_form.date_from = date_from

            self.assertEqual(allocation_form.date_from, date_from)
            self.assertEqual(
                allocation_form.name_validity,
                "%(allocation_name)s (from %(date_from)s to No Limit)" % {
                    'allocation_name': allocation_form.name,
                    'date_from': format_date(allocation.env, Date.context_today(allocation, Datetime.to_datetime(allocation_form.date_from))),
                },
                "The name_validity field was not set correctly."
            )

    def test_different_granularity(self):
        allocation = self.env['hr.leave.allocation'].create({
            'name': '1 day regular allocation in hours',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_diff_gran.id,
            'date_from': date(2025, 10, 1),
        })

        self.assertEqual(allocation.type_request_unit, 'hour')

        leave = self.env['hr.leave'].create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_diff_gran.id,
            'request_date_from': date(2025, 10, 31),
            'request_date_to': date(2025, 10, 31),
        })
        leave.action_approve()
        self.assertEqual(leave.work_entry_type_request_unit, 'day')

    def test_different_granularity_insufficient_hours(self):
        allocation_insufficient_hours = self.env['hr.leave.allocation'].create({
            'name': 'Allocation less than a day',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_diff_gran.id,
            'date_from': date(2025, 10, 1),
            'number_of_days': 3.0 / 8.0,  # the employee's day is 8 hours
        })
        self.assertEqual(allocation_insufficient_hours.type_request_unit, 'hour')
        with self.assertRaises(ValidationError):
            self.env['hr.leave'].create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_diff_gran.id,
            'request_date_from': date(2025, 11, 10),
            'request_date_to': date(2025, 11, 10),
            })

    def test_different_granularity_warning_unit(self):
        """Test that the allocation warning displayed below the requested dates is
        expressed in unit_of_measure and not the leave type's request_unit
        """
        self.env['hr.leave.allocation'].create({
            'name': 'allocation in hours',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_diff_gran.id,
            'date_from': date(2026, 10, 1),
            # number_of_days will be multiplied by hours_per_day (8.0) to compute allocation duration
            # so this allocation is for 8.5 hours
            'number_of_days': 8.5 / 8.0,
        })

        leave = self.env['hr.leave'].with_context(skip_allocation_check=True).create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type_diff_gran.id,
            'request_date_from': date(2026, 10, 29),
            'request_date_to': date(2026, 10, 30),
        })
        self.assertEqual(leave.work_entry_type_request_unit, 'day')  # leave request is for 2 days -> 16 hours > 8.5 hours
        self.assertEqual(leave.number_of_hours, 16)
        self.assertEqual(leave.allocation_display_warning, "Only 8.5 hour(s) available")

    def test_leave_allocation_by_removing_employee(self):
        """
        Test that creating a leave allocation and then removing the employee will
        not raise an error
        """
        self.work_entry_type.request_unit = "hour"
        self.work_entry_type.unit_of_measure = "hour"
        with self.assertRaises(AssertionError):  # AssertionError raised by Form as employee is required
            with Form(self.env['hr.leave.allocation']) as allocation_form:
                allocation_form.work_entry_type_id = self.work_entry_type
                allocation_form.number_of_hours = 10
                allocation_form.employee_id = self.env["hr.employee"]
            allocation_form.save()

    def test_employee_holidays_archived_display(self):
        admin_user = self.env.ref('base.user_admin')

        employee = self.env['hr.employee'].create({
            'name': 'test_employee',
        })

        work_entry_type = self.env['hr.work.entry.type'].with_user(admin_user)

        holidays_type_1 = work_entry_type.create({
            'name': 'archived_holidays',
            'code': 'archived_holidays',
            'allocation_validation_type': 'no_validation',
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'count_as': 'absence',
        })

        self.env['hr.leave.allocation'].create({
            'name': 'archived_holidays_allocation',
            'employee_id': employee.id,
            'work_entry_type_id': holidays_type_1.id,
            'number_of_days': 10,
            'state': 'confirm',
            'date_from': '2022-01-01',
        })

        self.assertEqual(employee.allocation_display, '10')

        holidays_type_1.active = False
        employee._compute_allocation_remaining_display()

        self.assertEqual(employee.allocation_display, '0')

    @freeze_time('2024-03-25')
    def test_refuse_validated_allocation_with_leaves(self):
        """
        Test that an allocation can be refused after being validated only if the existing leave's taken days can be
        handled by the other allocations
        """

        today = date.today()
        start_of_week = today - timedelta(days=today.weekday())

        leave_employee = self.env['hr.employee'].create({
            'name': 'Test Employee',
            'user_id': self.env.uid,
        })

        def _create_allocation(days):
            return self.env['hr.leave.allocation'].with_context(allocation_skip_auto_approve=True).create({
                'name': f'{days} days Allocation',
                'work_entry_type_id': self.work_entry_type_paid.id,
                'number_of_days': days,
                'employee_id': leave_employee.id,
                'date_from': start_of_week,
            })

        allocation_5_days = _create_allocation(days=5)
        allocation_5_days.action_approve()
        self.assertEqual(allocation_5_days.state, 'validate')

        # 4 Days leave - Can be only on the 5 days allocation
        leave_request = self.env['hr.leave'].create({
            'name': 'Leave Request',
            'work_entry_type_id': self.work_entry_type_paid.id,
            'request_date_from': start_of_week,
            'request_date_to': start_of_week + timedelta(days=3),
            'employee_id': leave_employee.id,
        })
        leave_request.action_approve()

        allocation_3_days = _create_allocation(days=3)
        allocation_3_days.date_to = start_of_week + timedelta(days=5)
        allocation_3_days.action_approve()
        self.assertEqual(allocation_3_days.state, 'validate')

        # Can't Refuse 5 days allocation
        with self.assertRaises(ValidationError):
            allocation_5_days.action_refuse()
        self.assertEqual(allocation_5_days.state, 'validate')

        # But can Refuse 3 days one
        allocation_3_days.action_refuse()
        self.assertEqual(allocation_3_days.state, 'refuse')
        allocation_3_days.state = 'confirm'
        allocation_3_days.action_approve()
        self.assertEqual(allocation_3_days.state, 'validate')

        # 2 Days leave - Both allocations can be refused / but not at the same time
        leave_request.state = 'confirm'
        leave_request.request_date_to = start_of_week + timedelta(days=1)
        leave_request.action_approve()

        allocation_5_days.action_refuse()
        self.assertEqual(allocation_5_days.state, 'refuse')

        with self.assertRaises(ValidationError):
            allocation_3_days.action_refuse()
        self.assertEqual(allocation_3_days.state, 'validate')

        allocation_5_days.state = 'confirm'
        allocation_5_days.action_approve()
        self.assertEqual(allocation_5_days.state, 'validate')
        allocation_3_days.action_refuse()
        self.assertEqual(allocation_3_days.state, 'refuse')

    @freeze_time('2024-03-25')
    def test_allocation_count_date_previous_year(self):
        """Checks that the allocation count is calculated correctly when an employee has an allocation starting during
        the prevous year, but which hasn't expired yet."""

        self.env['hr.leave.allocation'].create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type.id,
            'date_from': '2023-12-25'
        })
        self.assertEqual(1, self.work_entry_type.allocation_count)

    def test_negative_allocation_open_end_overlap_limit(self):
        """Ensure ValidationError is raised when overlapping negative allocations exceed max limit
        """
        self.work_entry_type.write({
            'allows_negative': True,
            'max_allowed_negative': 5,
        })
        self.env['hr.leave.allocation'].create({
            'name': 'Negative Allocation 1',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type.id,
            'number_of_days': -3,
            'date_from': date(2024, 1, 1),
        })
        with self.assertRaises(ValidationError):
            self.env['hr.leave.allocation'].create({
                'name': 'Negative Allocation 2',
                'employee_id': self.employee.id,
                'work_entry_type_id': self.work_entry_type.id,
                'number_of_days': -3,
                'date_from': date(2024, 6, 1),
                'date_to': date(2024, 6, 30),
            })

    @users('admin')
    def test_action_generate_group_allocations(self):
        self.env.user.write({
            'company_ids': [(4, self.company.id)]
        })
        self.work_entry_type.write({
            'allocation_validation_type': 'hr'
        })

        wizard_env = self.env['hr.leave.allocation.generate.multi.wizard'].with_company(self.company)
        wizard_group = wizard_env.create({
            'name': 'Company Wide Allocation',
            'work_entry_type_id': self.work_entry_type.id,
            'duration': 10,
        })
        wizard_group.action_generate_allocations()
        allocations = self.env['hr.leave.allocation'].search([
            ('work_entry_type_id', '=', self.work_entry_type.id),
            ('name', '=', 'Company Wide Allocation')
        ])

        expected_employee_count = self.env['hr.employee'].search_count([
            ('company_id', '=', self.company.id)
        ])
        self.assertTrue(
            len(allocations) == expected_employee_count,
            "Group allocation should generate records for all employees in the company."
        )
        self.assertIn(self.employee, allocations.mapped('employee_id'))
        self.assertIn(self.employee_emp, allocations.mapped('employee_id'))
        self.assertTrue(
            all(state == 'validate' for state in allocations.mapped('state')),
            "All group allocations should be automatically validated for an HR admin."
        )

    def _create_validated_allocation(
        self, work_entry_type, employee, date_from, date_to=False, days=20, accrual_plan=False,
    ):
        allocation = self.env['hr.leave.allocation'].create({
            'name': 'Allocation',
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': days,
            'employee_id': employee.id,
            'date_from': date_from,
            'date_to': date_to,
            'accrual_plan_id': accrual_plan and accrual_plan.id,
        })
        return allocation

    def test_change_regular_allocation_date_to(self):
        allocation = self._create_validated_allocation(
            self.work_entry_type_paid, self.employee, date(2024, 1, 1), date(2024, 1, 30),
        )
        allocation.write({'date_to': date(2024, 1, 31)})
        self.assertEqual(allocation.date_to, date(2024, 1, 31))

        self._create_leave(self.employee, self.work_entry_type_paid, date(2024, 1, 5), date(2024, 1, 10))
        allocation.write({'date_to': date(2024, 1, 10)})
        self.assertEqual(allocation.date_to, date(2024, 1, 10))

        with self.assertRaises(ValidationError):
            allocation.write({'date_to': date(2024, 1, 9)})

        self._create_validated_allocation(
            self.work_entry_type_paid, self.employee, date(2024, 1, 1), date(2024, 12, 31),
        )
        allocation.write({'date_to': date(2024, 1, 4)})
        self.assertEqual(allocation.date_to, date(2024, 1, 4))

    def test_change_accrual_allocation_date_to(self):
        with freeze_time('2024-01-05'):
            work_entry_type = self.env['hr.work.entry.type'].create({
                'name': 'Accrual Leave Type',
                'code': 'Accrual Leave Type',
                'count_as': 'absence',
                'requires_allocation': True,
                'allocation_validation_type': 'no_validation',
                'leave_validation_type': 'hr',
                'request_unit': 'day',
                'unit_of_measure': 'day',
            })
            accrual_plan = self.env['hr.leave.accrual.plan'].with_context(tracking_disable=True).create({
                'name': 'Daily Accrual Plan',
                'work_entry_type_id': work_entry_type.id,
                'accrued_gain_time': 'end',
                'level_ids': [(0, 0, {
                    'added_value': 1,
                    'added_value_type': 'day',
                    'frequency': 'daily',
                })],
            })
            allocation = self._create_validated_allocation(
                work_entry_type, self.employee_emp, date(2024, 1, 1), accrual_plan=accrual_plan, days=0,
            )
            allocation.write({'date_to': date(2024, 1, 20)})
            self.assertEqual(allocation.date_to, date(2024, 1, 20))

            self._create_leave(self.employee_emp, work_entry_type, date(2024, 1, 10), date(2024, 1, 10))
            allocation.write({'date_to': date(2024, 1, 11)})
            self.assertEqual(allocation.date_to, date(2024, 1, 11))

            # Assert modifying the allocation date_to so that the leaves is not covered by any allocation anymore will raise an error!
            with self.assertRaisesRegex(ValidationError, r'You cannot reduce the duration below the duration of leaves already taken by the employee\.'):
                allocation.write({'date_to': date(2024, 1, 8)})

            allocation.write({'date_to': date(2024, 1, 20)})
            pending_leave = self._create_leave(
                self.employee_emp, work_entry_type, date(2024, 1, 12), date(2024, 1, 12),
                validate=False, user=self.user_employee,
            )
            self.assertEqual(pending_leave.state, 'confirm')
            with self.assertRaises(ValidationError):
                allocation.write({'date_to': date(2024, 1, 11)})

    @freeze_time('2024-01-05')
    def test_employee_form_time_off_not_defined(self):
        """ The employee form shows a red "Not defined" Time Off button when the employee has no
            currently valid allocation; an accrual allocation that has not accrued anything yet
            is an allocation (no red button). """
        arch = etree.fromstring(self.env['hr.employee'].get_views([(False, 'form')])['views']['form']['arch'])
        not_defined_button = arch.xpath("//button[@name='action_time_off_dashboard'][.//span[text()='Not defined']]")
        self.assertEqual(len(not_defined_button), 1)
        # based on the number of valid allocations, not on the number of allocated days
        self.assertIn('allocations_count', not_defined_button[0].get('invisible'))

        self.assertEqual(self.employee.allocations_count, 0)
        self.assertEqual(self.employee.allocation_display, '0')

        accrual_plan = self.env['hr.leave.accrual.plan'].with_context(tracking_disable=True).create({
            'name': 'Monthly Accrual Plan',
            'work_entry_type_id': self.work_entry_type_paid.id,
            'accrued_gain_time': 'end',
            'level_ids': [(0, 0, {
                'added_value': 1,
                'added_value_type': 'day',
                'frequency': 'monthly',
            })],
        })
        self._create_validated_allocation(
            self.work_entry_type_paid, self.employee, date(2024, 1, 1), accrual_plan=accrual_plan, days=0,
        )
        self.employee.invalidate_recordset(['allocations_count', 'allocation_display'])
        self.assertEqual(self.employee.allocation_display, '0', "nothing accrued yet")
        self.assertEqual(self.employee.allocations_count, 1, "but the employee has an allocation")

    @freeze_time('2026-03-02')
    def test_leave_form_keeps_time_type_on_employee_change(self):
        """ Changing the employee of a request keeps its time type, even without allocation:
            the warning shows the balance and the save check refuses the request. """
        self._create_validated_allocation(self.work_entry_type, self.employee, date(2026, 1, 1), days=5)
        other_employee = self.env['hr.employee'].create({
            'name': 'Employee Without Allocation',
            'company_id': self.company.id,
        })
        leave_form = Form(self.env['hr.leave'])
        leave_form.employee_id = self.employee
        leave_form.work_entry_type_id = self.work_entry_type
        leave_form.request_date_from = date(2026, 3, 2)
        leave_form.request_date_to = date(2026, 3, 3)
        self.assertFalse(leave_form.allocation_display_warning)
        leave_form.employee_id = other_employee
        self.assertEqual(leave_form.work_entry_type_id, self.work_entry_type)
        self.assertEqual(leave_form.allocation_display_warning, "Only 0.0 day(s) available")
        with self.assertRaises(ValidationError):
            leave_form.save()

    @freeze_time('2026-03-02')
    def test_time_type_balance_ignores_edited_leave(self):
        """ The balance shown in the time type dropdown of a saved request does not count the
            request itself (``ignored_leave_ids`` in the field context). """
        self._create_validated_allocation(self.work_entry_type, self.employee, date(2026, 1, 1), days=2)
        leave = self.env['hr.leave'].create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': date(2026, 3, 2),
            'request_date_to': date(2026, 3, 3),
        })
        context = {'employee_id': self.employee.id, 'leave_date_from': '2026-03-02'}
        self.assertEqual(self.work_entry_type.with_context(context).virtual_remaining_leaves, 0)
        self.assertEqual(
            self.work_entry_type.with_context(context, ignored_leave_ids=leave.ids).virtual_remaining_leaves, 2)
        self.assertFalse(leave.allocation_display_warning)

    @freeze_time('2026-06-01')
    def test_leaves_without_allocation_are_counted(self):
        """ The time off of a type that doesn't require an allocation is counted in the balance. """
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Time off without allocation',
            'code': 'Time off without allocation',
            'count_as': 'absence',
            'requires_allocation': False,
            'leave_validation_type': 'no_validation',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        leave = self._create_leave(self.employee_emp, work_entry_type, date(2026, 3, 2), date(2026, 3, 3))
        self.assertEqual(leave.state, 'validate')

        consumed_data = self.employee_emp._get_consumed_leaves(work_entry_type, date(2026, 6, 1))[0]
        self.assertEqual(list(consumed_data), [self.employee_emp])
        leave_data = consumed_data[self.employee_emp][work_entry_type][False]
        self.assertEqual(leave_data['day_leaves_taken'], leave.number_of_days)
        self.assertEqual(leave_data['hour_leaves_taken'], leave.number_of_hours)

        allocation_data = work_entry_type.get_allocation_data(self.employee_emp, date(2026, 6, 1))
        self.assertEqual(allocation_data[self.employee_emp][0][1]['leaves_taken'], 2)

    def test_negative_secondary_balance_stays_on_its_allocation_day(self):
        self._test_negative_secondary_balance_stays_on_its_allocation('day')

    def test_negative_secondary_balance_stays_on_its_allocation_hour(self):
        self._test_negative_secondary_balance_stays_on_its_allocation('hour')

    @freeze_time('2026-11-30')
    def _test_negative_secondary_balance_stays_on_its_allocation(self, unit):
        """ For a regular and an accrual allocations sharing the same time type:
            - Assert taken leaves balance is computed properly (see _get_consumed_leaves)
            - Assert accrual allocation data 'leaves_taken' entry is computed properly
            - Assert the allocation which includes the leave is the one that goes negativ
        """
        calendar_36h = self.env['resource.calendar'].create({
            'name': '8 hours a day, 4 hours on Friday',
            'company_id': self.company.id,
            'attendance_ids': [(5, 0, 0)] + [
                (0, 0, {'dayofweek': str(dayofweek), 'hour_from': hour_from, 'hour_to': hour_to})
                for dayofweek in range(5)
                for hour_from, hour_to in ([(8, 12), (13, 17)] if dayofweek < 4 else [(8, 12)])
            ],
        })
        employee = self.employee
        employee.write({
            'resource_calendar_id': calendar_36h.id,
            'tz': 'UTC',
        })
        hours_per_day = employee._get_hours_per_day(date(2026, 11, 2))
        self.assertLess(hours_per_day, 8)
        work_entry_type = self.work_entry_type
        work_entry_type.leave_validation_type = 'no_validation'
        # Accrual plan with no level (doesn't accrue anything)
        accrual_plan = self.env['hr.leave.accrual.plan'].create({
            'name': f'Plan {unit}',
            'added_value_type': unit,
            'work_entry_type_id': work_entry_type.id,
        })
        # Only this allocation covers the first leave, so it gets the negative balance
        first_allocation = self._create_validated_allocation(
            work_entry_type, employee, date(2026, 11, 2), date(2026, 11, 30), days=1,
            accrual_plan=accrual_plan)
        second_allocation = self._create_validated_allocation(
            work_entry_type, employee, date(2026, 11, 3), days=5, accrual_plan=accrual_plan)
        for leave_date in (date(2026, 11, 2), date(2026, 11, 4)):
            leave = self._create_leave(
                employee, work_entry_type, leave_date, leave_date)
            self.assertEqual(leave.state, 'validate')
            self.assertEqual((leave.number_of_days, leave.number_of_hours), (1, 8))

        # Also look at the allocation data given to the accrual computation
        Allocation = self.env.registry['hr.leave.allocation']
        with patch.object(
            Allocation, '_process_accrual_plans_iteration', autospec=True,
            side_effect=Allocation._process_accrual_plans_iteration,
        ) as process_accruals:
            consumed, excess = employee._get_consumed_leaves(work_entry_type, date(2026, 11, 30))
        data = consumed[employee][work_entry_type]
        self.assertFalse(excess[employee][work_entry_type]['excess_days'])

        self.assertAlmostEqual(data[first_allocation]['hour_virtual_leaves_taken'], 8)
        self.assertAlmostEqual(data[first_allocation]['hour_virtual_remaining_leaves'], hours_per_day - 8)
        self.assertAlmostEqual(data[first_allocation]['hour_leaves_taken'], 8)
        self.assertAlmostEqual(data[second_allocation]['hour_virtual_leaves_taken'], 8)
        self.assertAlmostEqual(data[second_allocation]['hour_virtual_remaining_leaves'], 5 * hours_per_day - 8)
        self.assertAlmostEqual(data[second_allocation]['hour_leaves_taken'], 8)

        accrual_data = process_accruals.call_args.args[1]
        by_hour = first_allocation.type_request_unit == 'hour'
        self.assertEqual(by_hour, unit == 'hour')
        self.assertAlmostEqual(
            accrual_data[first_allocation]['leaves_taken'], hours_per_day if by_hour else 1)
        self.assertAlmostEqual(accrual_data[second_allocation]['leaves_taken'], 8 if by_hour else 1)

    # ------------------------------------------------------------------
    # LEAVE_CONSUMPTION_PRECISION
    # ------------------------------------------------------------------
    # In a hr.leave.allocation, the allocated time is always stored in days (`number_of_days`)
    # and converted back and forth into hours with the hours per day of the employee, while
    # the leaves are measured from the working schedule.
    #
    # Both introduce binary representation errors, which is why the consumption of the allocations
    # is compared with `LEAVE_CONSUMPTION_PRECISION` digits.
    #
    # The tests below check that this value is at the same time:
    #   - large enough: the errors accumulated by those conversions never make a fully
    #     consumed allocation look exceeded (which would wrongly refuse a time off);
    #   - small enough: a real shortage, even of a few seconds, is still detected.

    def _create_precision_employee(self, hours_per_day_attendances, name='Precision Employee'):
        calendar = self.env['resource.calendar'].create({
            'name': name,
            'company_id': self.company.id,
            'attendance_ids': [(5, 0, 0)] + [
                (0, 0, {
                    'dayofweek': str(dayofweek),
                    'hour_from': hour_from,
                    'hour_to': hour_to,
                })
                for dayofweek in range(5)
                for hour_from, hour_to in hours_per_day_attendances
            ],
        })
        employee = self.env['hr.employee'].create({
            'name': name,
            'company_id': self.company.id,
            'resource_calendar_id': calendar.id,
            'tz': 'UTC',
        })
        return employee

    def _get_allocation_consumption(self, allocation, target_date, unit='hour'):
        employee = allocation.employee_id
        work_entry_type = allocation.work_entry_type_id
        consumed_data, excess_data = employee._get_consumed_leaves(work_entry_type, target_date)
        allocation_data = consumed_data[employee][work_entry_type][allocation]
        return {
            'remaining': allocation_data[f'{unit}_virtual_remaining_leaves'],
            'taken': allocation_data[f'{unit}_virtual_leaves_taken'],
            'excess': excess_data[employee][work_entry_type]['excess_days'],
        }

    @freeze_time('2026-11-16')
    def test_leave_consumption_precision_no_false_excess_in_hours(self):
        """ An allocation consumed by many leaves whose duration is not representable as a
            float (3.1 hours) must not be considered exceeded because of the accumulated error.
            (0.1 contains a lot of binary noise: 0.000110011001100110011, that's why we're using 3.1)
        """
        # 7 hours per day: 31 hours is stored as 31 / 7 days, which does not give back exactly
        # 31 hours once converted again.
        employee = self._create_precision_employee([(8, 12), (13, 16)])
        self.assertEqual(employee._get_hours_per_day(date(2026, 11, 2)), 7)

        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Hourly time off with allocation',
            'code': 'Hourly time off with allocation',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'no_validation',
            'leave_validation_type': 'no_validation',
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
        })
        allocation = self._create_validated_allocation(
            work_entry_type, employee, date(2026, 11, 1), days=31 / 7)
        self.assertEqual(float_compare(allocation.number_of_hours, 31, LEAVE_CONSUMPTION_PRECISION), 0,
            "The allocation is worth 31 hours, up to the conversion error")

        # 10 leaves of 3.1 hours = the whole allocation, none of them may be refused
        working_days = [date(2026, 11, day) for day in (2, 3, 4, 5, 6, 9, 10, 11, 12, 13)]
        leaves = self.env['hr.leave']
        for leave_date in working_days:
            leaves |= self._create_leave(
                employee, work_entry_type, leave_date, leave_date, hour_from=8, hour_to=11.1, validate=True)

        self.assertEqual(float_compare(sum(leaves.mapped('number_of_hours')), 31, LEAVE_CONSUMPTION_PRECISION), 0)

        consumption = self._get_allocation_consumption(allocation, date(2026, 11, 16))
        self.assertFalse(consumption['excess'],
            "The fully consumed allocation must not be reported as exceeded")
        self.assertEqual(float_compare(consumption['remaining'], 0, LEAVE_CONSUMPTION_PRECISION), 0)
        self.assertAlmostEqual(consumption['remaining'], 0, places=9,
            msg="The remaining duration is only off by a binary representation error")

    @freeze_time('2026-11-16')
    def test_leave_consumption_precision_no_false_excess_in_days(self):
        """ Same as above with a type measured in hours but requested in days, on a schedule
            whose average day (6.6 hours) is not representable as a float either.
        """
        employee = self._create_precision_employee([(8, 12), (13, 15.6)], name='6.6 hours a day')
        self.assertEqual(float_compare(employee._get_hours_per_day(date(2026, 11, 2)), 6.6, 6), 0)

        allocation = self._create_validated_allocation(
            self.work_entry_type_diff_gran, employee, date(2026, 11, 1), days=10)
        self.assertEqual(allocation.type_request_unit, 'hour')
        self.assertEqual(float_compare(allocation.number_of_hours, 66, LEAVE_CONSUMPTION_PRECISION), 0)

        # 10 full days of 6.6 hours: the sum of the leaves is 66 hours up to the float error
        working_days = [date(2026, 11, day) for day in (2, 3, 4, 5, 6, 9, 10, 11, 12, 13)]
        for leave_date in working_days:
            self._create_leave(
                employee, self.work_entry_type_diff_gran, leave_date, leave_date, validate=True)

        consumption = self._get_allocation_consumption(allocation, date(2026, 11, 16))
        self.assertFalse(consumption['excess'],
            "Taking exactly the 10 allocated days must not create an excess")
        self.assertEqual(float_compare(consumption['remaining'], 0, LEAVE_CONSUMPTION_PRECISION), 0)
        self.assertAlmostEqual(consumption['remaining'], 0, places=9)
        self.assertAlmostEqual(consumption['taken'], 66, places=9)

    @freeze_time('2026-11-16')
    def test_leave_consumption_precision_no_false_refusal_rounded_hours_per_day(self):
        """ The average hours per day is stored with 5 digits: 6 allocated days are worth
            6 * 6.33333 = 37.99998 hours on a 38 hours schedule over 6 days. Such a residue is not
            a real shortage: taking the whole 38 hours must not be refused.
        """
        employee = self._create_precision_employee([(8, 12), (13, 16)])
        employee.resource_calendar_id.attendance_ids = [(0, 0, {'dayofweek': '5', 'hour_from': 8, 'hour_to': 11})]
        self.assertEqual(employee.resource_calendar_id.hours_per_day, 6.333333333333333)

        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Hourly time off with allocation',
            'code': 'Hourly time off with allocation',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'no_validation',
            'leave_validation_type': 'no_validation',
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
        })
        self._create_validated_allocation(work_entry_type, employee, date(2026, 11, 1), days=6)

        leave = self._create_leave(employee, work_entry_type, date(2026, 11, 2), date(2026, 11, 7))
        self.assertEqual(leave.number_of_hours, 38)
        self.assertEqual(leave.state, 'validate')

    @freeze_time('2026-11-16')
    def test_leave_consumption_precision_detects_real_shortage(self):
        """ The tolerance only hides representation errors: a request exceeding the allocation
            by more than the precision (about 2 seconds on a time type in hours) is still refused.
        """
        employee = self._create_precision_employee([(8, 12), (13, 16)])
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Hourly time off with allocation',
            'code': 'Hourly time off with allocation',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'no_validation',
            'leave_validation_type': 'no_validation',
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
        })

        # 3.1 hours allocated, 3.1 hours requested: accepted
        allocation = self._create_validated_allocation(
            work_entry_type, employee, date(2026, 11, 1), days=3.1 / 7)
        leave = self._create_leave(
            employee, work_entry_type, date(2026, 11, 2), date(2026, 11, 2),
            hour_from=8, hour_to=11.1, validate=True)
        self.assertEqual(leave.state, 'validate')
        leave.action_refuse()

        # 7.2 seconds missing (0.002 hour): refused
        allocation.write({'number_of_days': 3.098 / 7})
        with self.assertRaises(ValidationError):
            self._create_leave(
                employee, work_entry_type, date(2026, 11, 3), date(2026, 11, 3),
                hour_from=8, hour_to=11.1)

        # 6 minutes missing: refused as well
        allocation.write({'number_of_days': 3.0 / 7})
        with self.assertRaises(ValidationError):
            self._create_leave(
                employee, work_entry_type, date(2026, 11, 4), date(2026, 11, 4),
                hour_from=8, hour_to=11.1)

    def test_leave_consumption_precision_is_above_float_errors(self):
        """ Assert converting back and forth a duration (from hours to days then to hours,
            like done in an hr.leave.allocation) doesn't modify the duration (at least,
            when rounding the result to LEAVE_CONSUMPTION_PRECISION)
        """
        tolerance = 10 ** -LEAVE_CONSUMPTION_PRECISION
        # Realistic numbers of hours per day, none of them representable as a float
        hours_per_day_values = (6.6, 7.0, 7.2, 7.6, 7.8, 8.0, 38 / 5, 35 / 5, 32.5 / 5)
        durations = (0.1, 0.25, 1 / 3, 0.5, 1.2, 2.5, 3.1, 7.7, 20.6, 31.0, 182.5)

        max_error = 0
        for hours_per_day in hours_per_day_values:
            for duration in durations:
                # Run the same computation as the allocation: store the duration in days, then read it back in hours
                round_trip = (duration / hours_per_day) * hours_per_day
                max_error = max(max_error, abs(round_trip - duration))
                self.assertEqual(float_compare(round_trip, duration, LEAVE_CONSUMPTION_PRECISION), 0,
                    f"{duration} hours converted with {hours_per_day} hours per day")
                # Consuming the whole duration may not leave a positive residual
                self.assertLessEqual(float_compare(duration - round_trip, 0, LEAVE_CONSUMPTION_PRECISION), 0)

        self.assertLess(max_error, tolerance / 10 ** 6,
            "The conversion error is at least a million times smaller than the precision")

        # The error accumulated by consuming an allocation with a thousand leaves stays negligible as well
        hours_per_day = 7.6
        allocated = 1000 * 0.1
        remaining = allocated
        for _unused in range(1000):
            remaining -= (0.1 / hours_per_day) * hours_per_day
        self.assertNotEqual(remaining, 0, "The accumulated error is not exactly zero...")
        self.assertEqual(float_compare(remaining, 0, LEAVE_CONSUMPTION_PRECISION), 0,
            "...but it is not seen as a leftover nor as an excess")
        self.assertLess(abs(remaining), tolerance / 10 ** 6)

        # A duration that makes business sense is never swallowed by the tolerance
        one_minute_in_hours = 1 / 60
        one_minute_in_days = 1 / (8 * 60)
        self.assertEqual(float_compare(one_minute_in_hours, 0, LEAVE_CONSUMPTION_PRECISION), 1)
        self.assertEqual(float_compare(one_minute_in_days, 0, LEAVE_CONSUMPTION_PRECISION), 1)

    def test_allocation_name_follows_duration(self):
        """ A generated name follows the duration, in the form before saving too; a custom name
            is kept, also once the allocation is saved and reopened. """
        view = 'hr_holidays.hr_leave_allocation_view_form_manager'
        with Form(self.env['hr.leave.allocation'], view) as allocation_form:
            allocation_form.employee_id = self.employee
            allocation_form.work_entry_type_id = self.work_entry_type_paid
            allocation_form.number_of_days_display = 3
            self.assertEqual(allocation_form.name, 'Paid Time Off (3.0 day(s))', "updated in the form")
        allocation = allocation_form.record
        self.assertEqual(allocation.name, 'Paid Time Off (3.0 day(s))')

        allocation.number_of_days = 4
        self.assertEqual(allocation.name, 'Paid Time Off (4.0 day(s))', "updated when written from code")

        with Form(allocation, view) as allocation_form:
            allocation_form.name = 'Custom name'
        with Form(allocation, view) as allocation_form:
            allocation_form.number_of_days_display = 5
            self.assertEqual(allocation_form.name, 'Custom name')
        self.assertEqual(allocation.name, 'Custom name', "kept when the duration changes after reopening")

    @freeze_time('2026-08-17')
    def test_consumed_leaves_no_recursion_on_tz_boundary(self):
        """An employee in Riyadh (UTC+3) starts work at 08:00, which Odoo stores
        as 05:00 UTC. For a user in Mexico City (UTC-6), searching leaves up to
        Dec 1 covers everything before Dec 2 06:00 UTC, so the search keeps the
        Dec 2 leave while Python sees its UTC date (Dec 2) as future."""
        self.employee.write({'tz': 'Asia/Riyadh', 'resource_calendar_id': self.calendar_35h.id})
        plan = self.env['hr.leave.accrual.plan'].create({
            'name': 'Monthly',
            'work_entry_type_id': self.work_entry_type.id,
            'level_ids': [Command.create({'added_value': 1, 'frequency': 'monthly'})],
        })
        self.env['hr.leave.allocation'].create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type.id,
            'accrual_plan_id': plan.id,
            'date_from': date(2026, 1, 1),
        })
        leave = self.env['hr.leave'].create({
            'employee_id': self.employee.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': date(2026, 12, 2),
            'request_date_to': date(2026, 12, 2),
        })
        self.assertEqual(leave.date_from, datetime(2026, 12, 2, 5, 0))

        # RecursionError before the fix
        self.employee.with_context(tz='America/Mexico_City')._get_consumed_leaves(self.work_entry_type)


@tagged('post_install', '-at_install', 'allocation')
class TestAllocationHoursPerDay(TestHrHolidaysCommon):
    """ Allocations are stored in days and converted into hours with the average hours per day
        of the schedule. That average must not be rounded: on a 38 hours schedule over 6 days,
        6 days must be worth exactly 38 hours, not 6 * 6.33333 = 37.99998 hours.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # 7 hours from Monday to Friday, 3 hours on Saturday: 38 hours over 6 days
        cls.calendar_38h = cls.env['resource.calendar'].create({
            'name': '38 hours over 6 days',
            'company_id': cls.company.id,
            'attendance_ids': [(5, 0, 0)] + [
                (0, 0, {'dayofweek': str(day), 'hour_from': hour_from, 'hour_to': hour_to})
                for day in range(5)
                for hour_from, hour_to in ((8, 12), (13, 16))
            ] + [(0, 0, {'dayofweek': '5', 'hour_from': 8, 'hour_to': 11})],
        })
        cls.employee_38h = cls.env['hr.employee'].create({
            'name': '38 hours employee',
            'company_id': cls.company.id,
            'resource_calendar_id': cls.calendar_38h.id,
            'tz': 'UTC',
        })
        cls.hour_work_entry_type = cls.env['hr.work.entry.type'].create({
            'name': 'Hourly time off',
            'code': 'Hourly time off',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'no_validation',
            'leave_validation_type': 'no_validation',
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
        })
        cls.day_work_entry_type = cls.env['hr.work.entry.type'].create({
            'name': 'Daily time off',
            'code': 'Daily time off',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'no_validation',
            'leave_validation_type': 'no_validation',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

    def _allocate(self, work_entry_type, days, employee=None):
        return self.env['hr.leave.allocation'].create({
            'name': 'Allocation',
            'employee_id': (employee or self.employee_38h).id,
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': days,
            'date_from': date(2026, 11, 1),
        })

    def _remaining_days_hours(self, allocation):
        employee, work_entry_type = allocation.employee_id, allocation.work_entry_type_id
        consumed = employee._get_consumed_leaves(work_entry_type, date(2026, 11, 16))[0]
        allocation_consumed = consumed[employee][work_entry_type][allocation]
        return tuple(allocation_consumed[f'{unit}_virtual_remaining_leaves'] for unit in ('day', 'hour'))

    def test_allocation_in_days_is_worth_exact_hours(self):
        allocation = self._allocate(self.hour_work_entry_type, days=6)
        self.assertEqual(allocation.number_of_hours, 38)

    def test_allocation_in_hours_is_worth_exact_days(self):
        with Form(self.env['hr.leave.allocation']) as allocation_form:
            allocation_form.employee_id = self.employee_38h
            allocation_form.work_entry_type_id = self.hour_work_entry_type
            allocation_form.date_from = date(2026, 11, 1)
            allocation_form.number_of_hours = 38
            allocation = allocation_form.save()
        self.assertEqual(allocation.number_of_hours, 38)
        self.assertEqual(allocation.number_of_days, 6)

    @freeze_time('2026-11-01')
    def test_whole_allocation_in_hours_can_be_taken(self):
        allocation = self._allocate(self.hour_work_entry_type, days=6)
        leave = self._create_leave(
            self.employee_38h, self.hour_work_entry_type, date(2026, 11, 2), date(2026, 11, 7))
        self.assertEqual(leave.number_of_hours, 38)
        self.assertEqual(leave.state, 'validate')
        # The days of an hourly request follow the attendances, not the average hours per day:
        # Saturday only has a morning, so the week counts 5.5 days. Only the hours must be used up.
        self.assertEqual(self._remaining_days_hours(allocation)[1], 0)

    @freeze_time('2026-11-01')
    def test_whole_allocation_in_days_can_be_taken(self):
        allocation = self._allocate(self.day_work_entry_type, days=6)
        leave = self._create_leave(
            self.employee_38h, self.day_work_entry_type, date(2026, 11, 2), date(2026, 11, 7))
        self.assertEqual(leave.number_of_days, 6)
        self.assertEqual(leave.state, 'validate')
        self.assertEqual(self._remaining_days_hours(allocation), (0, 0))

    def _create_calendar_employee(self, end_of_day):
        calendar = self.env['resource.calendar'].create({
            'name': 'Schedule',
            'company_id': self.company.id,
            'attendance_ids': [(5, 0, 0)] + [
                (0, 0, {'dayofweek': str(day), 'hour_from': hour_from, 'hour_to': hour_to})
                for day in range(5)
                for hour_from, hour_to in ((8, 12), (13, end_of_day))
            ],
        })
        return self.env['hr.employee'].create({
            'name': 'Employee',
            'company_id': self.company.id,
            'resource_calendar_id': calendar.id,
            'tz': 'UTC',
        })

    def test_schedule_with_recurring_decimals(self):
        """ 7h20 and 7h40 a day: the hours per week have no exact decimal value, the hours of an
            allocation must not inherit their rounding. """
        for end_of_day, hours_per_week, allocated_hours in (
            (16 + 1 / 3, 36.6666666667, 22),
            (16 + 2 / 3, 38.3333333333, 23),
        ):
            with self.subTest(hours_per_week=hours_per_week):
                employee = self._create_calendar_employee(end_of_day)
                calendar = employee.resource_calendar_id
                self.assertEqual(calendar.hours_per_week, hours_per_week)
                self.assertAlmostEqual(calendar.hours_per_day, allocated_hours / 3, places=9)
                allocation = self._allocate(self.hour_work_entry_type, days=3, employee=employee)
                self.assertAlmostEqual(allocation.number_of_hours, allocated_hours, places=9)

    @freeze_time('2026-11-01')
    def test_whole_allocation_with_rounding_residue_can_be_taken(self):
        """ An allocation created when the hours per day were rounded is worth 22.999998 hours:
            that residue must not refuse a request of the whole 23 hours. """
        employee = self._create_calendar_employee(16 + 2 / 3)
        allocation = self._allocate(self.hour_work_entry_type, days=22.999998 / (23 / 3), employee=employee)
        self.assertLess(allocation.number_of_hours, 23)
        leave = self._create_leave(employee, self.hour_work_entry_type, date(2026, 11, 2), date(2026, 11, 4))
        self.assertAlmostEqual(leave.number_of_hours, 23, places=9)
        self.assertEqual(leave.state, 'validate')
        self.assertAlmostEqual(self._remaining_days_hours(allocation)[1], 0, delta=1e-5)

    def _new_leave(self, employee, work_entry_type, date_from, date_to):
        return self.env['hr.leave'].new({
            'employee_id': employee.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': date_from,
            'request_date_to': date_to,
        })

    @freeze_time('2026-11-01')
    def test_no_warning_for_rounding_residue(self):
        """ An allocation created when the hours per day were rounded is worth 22.999998 hours: the form
            must not warn that only 23.0 hours are available when taking a leave during 3 days """
        employee = self._create_calendar_employee(16 + 2 / 3)
        allocation = self._allocate(self.hour_work_entry_type, days=22.999998 / (23 / 3), employee=employee)
        self.assertLess(allocation.number_of_hours, 23)
        leave = self._new_leave(employee, self.hour_work_entry_type, date(2026, 11, 2), date(2026, 11, 4))
        self.assertAlmostEqual(leave.number_of_hours, 23, places=9)
        self.assertFalse(leave.allocation_display_warning)

    @freeze_time('2026-11-01')
    def test_shortage_below_precision_accepted_without_warning(self):
        """ The last shortage the blocking check accepts must not be warned about """
        self._allocate(self.hour_work_entry_type, days=37.9996 / (38 / 6))
        request = self.employee_38h, self.hour_work_entry_type, date(2026, 11, 2), date(2026, 11, 7)
        self.assertFalse(self._new_leave(*request).allocation_display_warning)
        self.assertEqual(self._create_leave(*request).state, 'validate')

    @freeze_time('2026-11-01')
    def test_smallest_refused_shortage_is_warned(self):
        """ The first shortage the blocking check refuses must be warned about """
        self._allocate(self.hour_work_entry_type, days=37.999 / (38 / 6))
        request = self.employee_38h, self.hour_work_entry_type, date(2026, 11, 2), date(2026, 11, 7)
        self.assertTrue(self._new_leave(*request).allocation_display_warning)
        with self.assertRaises(ValidationError):
            self._create_leave(*request)

    @freeze_time('2026-11-01')
    def test_real_shortage_warned_and_refused(self):
        """ One minute is missing: 37h59 are allocated for a request of 38 hours over 6 days """
        # 59 / 60 = 0.9833333333
        self._allocate(self.hour_work_entry_type, days=37.9833333333 / (38 / 6))
        leave_form = Form(self.env['hr.leave'])
        leave_form.employee_id = self.employee_38h
        leave_form.work_entry_type_id = self.hour_work_entry_type
        # hour-based type: the form uses the datetime range (employee in UTC)
        leave_form.request_date_hour_from = datetime(2026, 11, 2, 8)
        leave_form.request_date_hour_to = datetime(2026, 11, 7, 11)
        self.assertEqual(leave_form.number_of_hours, 38)
        self.assertEqual(leave_form.allocation_display_warning, "Only 37.98 hour(s) available")
        with self.assertRaises(ValidationError):
            leave_form.save()
