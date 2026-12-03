from datetime import date, timedelta

from freezegun import freeze_time
from lxml import etree

from odoo.exceptions import ValidationError
from odoo.fields import Date, Datetime
from odoo.tests import Form, tagged, users
from odoo.tools import format_date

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
        self.env['hr.leave.allocation'].create({
            'employee_id': employee.id,
            'work_entry_type_id': legal.id,
            'number_of_days': 10,
            'date_from': date(date.today().year, 1, 1),
        }).action_approve()

        Allocation = self.env['hr.leave.allocation'].with_context(default_employee_id=employee.id)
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

        with self.assertRaises(ValidationError):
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
        with self.assertRaises(ValidationError):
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

            with self.assertRaises(ValidationError):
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

    def test_default_generic_type_with_country_types(self):
        """ A generic time off type given by default is not kept on new allocations and time off when
        the employee's country has its own time off types, as it can't be selected there. """
        company = self.env['res.company'].create({
            'name': 'Swiss Company',
            'country_id': self.env.ref('base.ch').id,
        })
        employee = self.env['hr.employee'].create({
            'name': 'Swiss Employee',
            'company_id': company.id,
        })
        type_vals = {
            'name': 'Extra Leave',
            'code': 'EXTRALEAVE',
            'requires_allocation': True,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        }
        generic_type, localized_type = self.env['hr.work.entry.type'].create([
            {**type_vals, 'country_id': False},
            {**type_vals, 'country_id': company.country_id.id},
        ])

        action = generic_type.action_see_days_allocated()
        allocation_form = Form(self.env['hr.leave.allocation'].with_company(company).with_context(
            action['context'], default_employee_id=employee.id))
        self.assertNotEqual(allocation_form.work_entry_type_id, generic_type)

        Leave = self.env['hr.leave'].with_company(company).with_context(default_employee_id=employee.id)
        leave_defaults = Leave.with_context(default_work_entry_type_id=generic_type.id).default_get(['employee_id', 'work_entry_type_id'])
        self.assertNotEqual(leave_defaults['work_entry_type_id'], generic_type.id)
        leave_defaults = Leave.with_context(default_work_entry_type_id=localized_type.id).default_get(['employee_id', 'work_entry_type_id'])
        self.assertEqual(leave_defaults['work_entry_type_id'], localized_type.id)

        # Without country specific types, generic types are kept by default
        company_without_types = self.env['res.company'].create({
            'name': 'Antarctic Company',
            'country_id': self.env.ref('base.aq').id,
        })
        employee_without_types = self.env['hr.employee'].create({
            'name': 'Antarctic Employee',
            'company_id': company_without_types.id,
        })
        leave_defaults = self.env['hr.leave'].with_company(company_without_types).with_context(
            default_employee_id=employee_without_types.id,
            default_work_entry_type_id=generic_type.id,
        ).default_get(['employee_id', 'work_entry_type_id'])
        self.assertEqual(leave_defaults['work_entry_type_id'], generic_type.id)
