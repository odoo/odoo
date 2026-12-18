# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime
from freezegun import freeze_time

from odoo import tests
from odoo.tests import Form, new_test_user, TransactionCase
from odoo.exceptions import ValidationError


@tests.tagged('access_rights', 'post_install', '-at_install')
class TestHrLeaveMandatoryDays(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.company = cls.add_class_company('base.test_company', {
            'name': 'super company',
            'country_id': cls.env.ref('base.us').id,
        })
        cls.env.company.country_id = cls.env.ref('base.us')

        cls.default_calendar = cls.env['resource.calendar'].create({
            'name': 'moon calendar',
            'company_id': cls.company.id,
        })
        cls.company.resource_calendar_id = cls.default_calendar

        cls.employee_user = new_test_user(cls.env, login='user', groups='base.group_user,hr_holidays.group_hr_holidays_employee', company_ids=[(6, 0, cls.company.ids)], company_id=cls.company.id)
        cls.manager_user = new_test_user(cls.env, login='manager', groups='base.group_user,hr_holidays.group_hr_holidays_manager', company_ids=[(6, 0, cls.company.ids)], company_id=cls.company.id)
        cls.user_emp_leave_manager = new_test_user(cls.env, login='employee_leave_manager', groups='base.group_user,hr_holidays.group_hr_holidays_employee', company_ids=[(6, 0, cls.company.ids)], company_id=cls.company.id)
        cls.hr_user = new_test_user(cls.env, login='HR_user', groups='hr_holidays.group_hr_holidays_manager', company_ids=[(6, 0, cls.company.ids)], company_id=cls.company.id)

        cls.leave_manager = cls.env['hr.employee'].create({
            'name': 'timeoff_officer',
            'company_id': cls.company.id,
            'user_id': cls.user_emp_leave_manager.id,
            'resource_calendar_id': cls.default_calendar.id,
        })
        cls.manager_emp = cls.env['hr.employee'].create({
            'name': 'Toto Mananger',
            'company_id': cls.company.id,
            'user_id': cls.manager_user.id,
        })
        cls.employee_emp = cls.env['hr.employee'].create({
            'name': 'Toto Employee',
            'company_id': cls.company.id,
            'user_id': cls.employee_user.id,
            'resource_calendar_id': cls.default_calendar.id,
            'leave_manager_id': cls.user_emp_leave_manager.id,
            'parent_id': cls.manager_emp.id,
        })

        cls.work_entry_type = cls.env['hr.work.entry.type'].create({
            'name': 'Unlimited',
            'code': 'Unlimited',
            'leave_validation_type': 'hr',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'count_as': 'absence',
            'country_id': cls.company.country_id.id,
        })

        cls.mandatory_day = cls.env['hr.leave.mandatory.day'].create({
            'name': 'Super Event',
            'company_id': cls.company.id,
            'start_date': datetime(2021, 11, 2),
            'end_date': datetime(2021, 11, 2),
            'color': 1,
            'resource_calendar_id': cls.default_calendar.id,
        })
        cls.mandatory_week = cls.env['hr.leave.mandatory.day'].create({
            'name': 'Super Event End Of Week',
            'company_id': cls.company.id,
            'start_date': datetime(2021, 11, 8),
            'end_date': datetime(2021, 11, 12),
            'color': 2,
            'resource_calendar_id': cls.default_calendar.id,
        })

    @freeze_time('2021-10-15')
    def test_request_mandatory_days(self):
        """Employees cannot request time off overlapping a mandatory day, but a time off officer can."""
        # An employee can request time off outside mandatory days
        self.env['hr.leave'].with_user(self.employee_user.id).create({
            'name': 'coucou',
            'work_entry_type_id': self.work_entry_type.id,
            'employee_id': self.employee_emp.id,
            'request_date_from': datetime(2021, 11, 3),
            'request_date_to': datetime(2021, 11, 3),
        })

        # Taking a time off during a Mandatory Day is not allowed for a simple employee...
        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_user(self.employee_user.id).create({
                'name': 'coucou',
                'work_entry_type_id': self.work_entry_type.id,
                'employee_id': self.employee_emp.id,
                'request_date_from': datetime(2021, 11, 3),
                'request_date_to': datetime(2021, 11, 17),
            })

        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_user(self.employee_user.id).create({
                'name': 'coucou',
                'work_entry_type_id': self.work_entry_type.id,
                'employee_id': self.employee_emp.id,
                'request_date_from': datetime(2021, 11, 9),
                'request_date_to': datetime(2021, 11, 9),
            })

        # ... but is allowed for a Time Off Officer
        self.env['hr.leave'].with_user(self.manager_user.id).create({
            'name': 'coucou',
            'work_entry_type_id': self.work_entry_type.id,
            'employee_id': self.employee_emp.id,
            'request_date_from': datetime(2021, 11, 2),
            'request_date_to': datetime(2021, 11, 2),
        })

    @freeze_time('2021-10-15')
    def test_get_mandatory_days(self):
        """Mandatory days are split per day with their color, and leaves covering one get has_mandatory_day."""
        mandatory_days = self.employee_emp.get_mandatory_days('2021-11-01', '2021-11-30')

        # Mandatory Days spanning multiple days should be split in single days
        expected_data = {'2021-11-02': 1, '2021-11-08': 2, '2021-11-09': 2, '2021-11-10': 2, '2021-11-11': 2, '2021-11-12': 2}

        self.assertEqual(len(mandatory_days), len(expected_data))
        for day, color in expected_data.items():
            self.assertTrue(day in mandatory_days)
            self.assertEqual(color, mandatory_days[day])

        with Form(self.env['hr.leave'].with_user(self.manager_user).with_context(default_employee_id=self.employee_emp.id)) as leave_form1:
            leave_form1.work_entry_type_id = self.work_entry_type
            leave_form1.request_date_from = datetime(2021, 11, 1)
            leave_form1.request_date_to = datetime(2021, 11, 1)
        leave1 = leave_form1.save()     # need to be saved to have access to record
        self.assertFalse(leave1.has_mandatory_day)

        with Form(self.env['hr.leave'].with_user(self.manager_user).with_context(default_employee_id=self.employee_emp.id)) as leave_form2:
            leave_form2.work_entry_type_id = self.work_entry_type
            leave_form2.request_date_from = datetime(2021, 11, 2)
            leave_form2.request_date_to = datetime(2021, 11, 5)
        leave2 = leave_form2.save()     # need to be saved to have access to record
        self.assertTrue(leave2.has_mandatory_day)

    @freeze_time('2021-10-15')
    def test_department_mandatory_days(self):
        """Mandatory days of the employee's department or parent block requests; a sibling department's do not."""
        production_department = self.env['hr.department'].create({
            'name': 'Production Department',
            'company_id': self.company.id,
        })
        post_production_department = self.env['hr.department'].create({
            'name': 'Post-Production Department',
            'company_id': self.company.id,
            'parent_id': production_department.id,
        })
        deployment_department = self.env['hr.department'].create({
            'name': 'Deployment Department',
            'company_id': self.company.id,
            'parent_id': production_department.id,
        })

        self.employee_emp.write({
            'department_id': post_production_department.id
        })

        # Create one mandatory day for each department
        self.env['hr.leave.mandatory.day'].create({
            'name': 'Last Rush Before Launch (production)',
            'company_id': self.company.id,
            'start_date': datetime(2021, 11, 3),
            'end_date': datetime(2021, 11, 3),
            'color': 1,
            'resource_calendar_id': self.default_calendar.id,
            'department_ids': [production_department.id],
        })
        self.env['hr.leave.mandatory.day'].create({
            'name': 'Last Rush Before Launch (post-production)',
            'company_id': self.company.id,
            'start_date': datetime(2021, 11, 4),
            'end_date': datetime(2021, 11, 4),
            'color': 1,
            'resource_calendar_id': self.default_calendar.id,
            'department_ids': [post_production_department.id],
        })
        self.env['hr.leave.mandatory.day'].create({
            'name': 'Last Rush Before Launch (deployment)',
            'company_id': self.company.id,
            'start_date': datetime(2021, 11, 5),
            'end_date': datetime(2021, 11, 5),
            'color': 1,
            'resource_calendar_id': self.default_calendar.id,
            'department_ids': [deployment_department.id],
        })

        # The employee should only be able to create a time off on mandatory days
        # that do not include his department
        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_user(self.employee_user.id).create({
                'name': 'have been given the black spot',
                'work_entry_type_id': self.work_entry_type.id,
                'employee_id': self.employee_emp.id,
                'request_date_from': datetime(2021, 11, 3),
                'request_date_to': datetime(2021, 11, 3),
            })
        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_user(self.employee_user.id).create({
                'name': 'have been given the black spot',
                'work_entry_type_id': self.work_entry_type.id,
                'employee_id': self.employee_emp.id,
                'request_date_from': datetime(2021, 11, 4),
                'request_date_to': datetime(2021, 11, 4),
            })
        self.env['hr.leave'].with_user(self.employee_user.id).create({
            'name': 'have been given the black spot',
            'work_entry_type_id': self.work_entry_type.id,
            'employee_id': self.employee_emp.id,
            'request_date_from': datetime(2021, 11, 5),
            'request_date_to': datetime(2021, 11, 5),
        })

    @freeze_time('2021-10-15')
    def test_job_position_mandatory_days(self):
        """
            Test mandatory leave restrictions based on job positions and departments.

            This test ensures that employees cannot request time off on mandatory leave days
            that are assigned to their specific job position or department. The logic includes:

            - Creating a production department and job positions.
            - Assigning an employee to a department and job position.
            - Defining mandatory leave days for specific jobs and departments.
            - Validating that the employee cannot take leave on restricted days.
            - Allowing leave requests on days without conflicts.

            Expected behavior:
            - Raises a ValidationError if the employee's department or job position is linked to a mandatory leave day.
            - Allows leave requests on days that do not conflict with their assigned job or department.
        """
        production_department = self.env['hr.department'].create({
            'name': 'Production Department',
            'company_id': self.company.id,
        })

        # Create job positions
        production_manager, post_production_manager = self.env['hr.job'].create([{
            'name': 'Production Manager',
            'company_id': self.company.id,
        },{
            'name': 'Post-Production Manager',
            'company_id': self.company.id,
        }])

        self.employee_emp.write({
            'department_id': production_department.id,
            'job_id': production_manager.id,
        })

        # Create mandatory leave days for job positions and departments
        self.env['hr.leave.mandatory.day'].create([{
            'name': 'Production Deadline',
            'company_id': self.company.id,
            'start_date': datetime(2021, 11, 3),
            'end_date': datetime(2021, 11, 3),
            'color': 1,
            'resource_calendar_id': self.default_calendar.id,
            'department_ids': [production_department.id],
            'job_ids': [production_manager.id],
        },{
            'name': 'Post-Production Deadline',
            'company_id': self.company.id,
            'start_date': datetime(2021, 11, 4),
            'end_date': datetime(2021, 11, 4),
            'color': 2,
            'resource_calendar_id': self.default_calendar.id,
            'department_ids': [production_department.id],
        }, {
            'name': 'Team General Meeting',
            'company_id': self.company.id,
            'start_date': datetime(2021, 11, 6),
            'end_date': datetime(2021, 11, 6),
            'color': 3,
            'resource_calendar_id': self.default_calendar.id,
            'job_ids': [production_manager.id]
        }, {
            'name': 'Department General Meeting',
            'company_id': self.company.id,
            'start_date': datetime(2021, 11, 5),
            'end_date': datetime(2021, 11, 5),
            'color': 3,
            'resource_calendar_id': self.default_calendar.id,
            'department_ids': [production_department.id],
            'job_ids': [post_production_manager.id]
        }])

        # The employee should only be able to create a time off on mandatory days
        # that do not conflict with their job or department restrictions
        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_user(self.employee_user.id).create({
                'name': 'Vacation during Production Deadline',
                'work_entry_type_id': self.work_entry_type.id,
                'employee_id': self.employee_emp.id,
                'request_date_from': datetime(2021, 11, 3),
                'request_date_to': datetime(2021, 11, 3),
            })
        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_user(self.employee_user.id).create({
                'name': 'Vacation during Post-Production Deadline',
                'work_entry_type_id': self.work_entry_type.id,
                'employee_id': self.employee_emp.id,
                'request_date_from': datetime(2021, 11, 4),
                'request_date_to': datetime(2021, 11, 4),
            })
        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_user(self.employee_user.id).create({
                'name': 'Holiday During Team General Meating',
                'work_entry_type_id': self.work_entry_type.id,
                'employee_id': self.employee_emp.id,
                'request_date_from': datetime(2021, 11, 6),
                'request_date_to': datetime(2021, 11, 6),
            })
        self.env['hr.leave'].with_user(self.employee_user.id).create({
            'name': 'Vacation during General Meeting',
            'work_entry_type_id': self.work_entry_type.id,
            'employee_id': self.employee_emp.id,
            'request_date_from': datetime(2021, 11, 5),
            'request_date_to': datetime(2021, 11, 5),
        })

    @freeze_time('2021-10-15')
    def test_multiple_employees_and_companies_mandatory_days(self):
        """ Mandatory days must be computed correctly for several employees at once,
        including employees of different companies: a mandatory day of one company
        must never apply to an employee of another company, even when their leaves
        are computed together. """
        self.company.tz = 'Europe/Brussels'
        production_department = self.env['hr.department'].create({
            'name': 'Production Department',
            'company_id': self.company.id,
        })
        post_production_department, deployment_department = self.env['hr.department'].create([{
            'name': 'Post-Production Department',
            'company_id': self.company.id,
            'parent_id': production_department.id,
        }, {
            'name': 'Deployment Department',
            'company_id': self.company.id,
            'parent_id': production_department.id,
        }])

        employee_emp_2 = self.env['hr.employee'].create({
            'name': 'Tototo Employee',
            'company_id': self.company.id,
            'resource_calendar_id': self.default_calendar.id,
            'department_id': deployment_department.id,
            'tz': 'Asia/Tokyo',
        })

        self.employee_emp.write({
            'department_id': post_production_department.id,
            'tz': 'Pacific/Honolulu',
        })

        # Employee of another company, with a mandatory day only in that company
        company_b = self.env['res.company'].create({'name': 'Company B'})
        employee_b = self.env['hr.employee'].create({
            'name': 'Company B Employee',
            'company_id': company_b.id,
        })
        self.manager_user.company_ids |= company_b

        self.env['hr.leave.mandatory.day'].create([{
            'name': 'Last Rush Before Launch (post-production)',
            'company_id': self.company.id,
            'start_date': datetime(2021, 11, 4),
            'end_date': datetime(2021, 11, 4),
            'color': 3,
            'resource_calendar_id': self.default_calendar.id,
            'department_ids': [post_production_department.id],
        }, {
            'name': 'Last Rush Before Launch (deployment)',
            'company_id': self.company.id,
            'start_date': datetime(2021, 11, 5),
            'end_date': datetime(2021, 11, 5),
            'color': 4,
            'resource_calendar_id': self.default_calendar.id,
            'department_ids': [deployment_department.id],
        }, {
            'name': 'Company B Event',
            'company_id': company_b.id,
            'start_date': datetime(2021, 11, 6),
            'end_date': datetime(2021, 11, 6),
            'color': 5,
        }])

        mandatory_days = (self.employee_emp + employee_emp_2).get_mandatory_days('2021-11-01', '2021-11-30')

        # Mandatory Days spanning multiple days should be split in single days,
        # and the mandatory day of Company B must not be returned
        expected_data = {'2021-11-02': 1, '2021-11-04': 3, '2021-11-05': 4, '2021-11-08': 2, '2021-11-09': 2, '2021-11-10': 2, '2021-11-11': 2, '2021-11-12': 2}

        # All mandatory days for both employees should be returned
        self.assertEqual(len(mandatory_days), len(expected_data),
            "All mandatory days of both employees, and only those, should be returned")
        for day, color in expected_data.items():
            self.assertIn(day, mandatory_days, f"{day} should be a mandatory day for one of the employees")
            self.assertEqual(color, mandatory_days[day], f"The mandatory day on {day} should have color {color}")

        # Check that has_mandatory_day is computed correctly for multiple leaves
        # of employees of different companies computed together
        leave_1, leave_2, leave_b = self.env['hr.leave'].with_user(self.manager_user.id).with_context(
            leave_fast_create=True,
            allowed_company_ids=[self.company.id, company_b.id],
        ).create([{
            'name': 'have been given the black spot',
            'work_entry_type_id': self.work_entry_type.id,
            'employee_id': self.employee_emp.id,
            'request_date_from': datetime(2021, 11, 3),
            'request_date_to': datetime(2021, 11, 4),
        }, {
            'name': 'have been given the gray spot',
            'work_entry_type_id': self.work_entry_type.id,
            'employee_id': employee_emp_2.id,
            'request_date_from': datetime(2021, 11, 6),
            'request_date_to': datetime(2021, 11, 6),
        }, {
            'name': 'Company B leave',
            'work_entry_type_id': self.work_entry_type.id,
            'employee_id': employee_b.id,
            'request_date_from': datetime(2021, 11, 6),
            'request_date_to': datetime(2021, 11, 6),
        }])

        (leave_1 + leave_2 + leave_b).invalidate_recordset(['has_mandatory_day'])
        self.assertTrue(leave_1.has_mandatory_day,
            "The leave overlapping the post-production mandatory day should have a mandatory day")
        self.assertFalse(leave_2.has_mandatory_day,
            "The leave of the main company employee should not be affected by the mandatory day of Company B")
        self.assertTrue(leave_b.has_mandatory_day,
            "The leave of the Company B employee should have the mandatory day of Company B")

    @freeze_time('2025-05-11')
    def test_cancel_leave_on_mandatory_days(self):
        """
            Case: Test case for once a leave is approved, and mandatory days are added to the leave period afterward,
            Expectation: The leave requester must be able to cancel the leave unconditionally,
        """
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Sick Time Off',
            'code': 'Sick Time Off',
            'count_as': 'absence',
            'requires_allocation': False,
            'leave_validation_type': 'both',
        })
        employee_leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Holiday 5 days',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': datetime(2025, 5, 12),
            'request_date_to': datetime(2025, 5, 16),
        })
        employee_leave.with_user(self.user_emp_leave_manager).action_approve()
        employee_leave.with_user(self.manager_user).action_approve()
        self.env['hr.leave.mandatory.day'].create({
            'name': 'Super duper mandatory day1',
            'company_id': self.company.id,
            'start_date': datetime(2025, 5, 13),
            'end_date': datetime(2025, 5, 13),
            'resource_calendar_id': self.default_calendar.id,
        })
        self.env['hr.holidays.cancel.leave'].with_user(self.employee_user).create({
            'leave_id': employee_leave.id,
            'reason': 'mandatory days collision',
        }).action_cancel_leave()
        self.assertEqual(employee_leave.state, 'cancel', 'employee leave state should be in cancel state')

    @freeze_time('2025-05-11')
    def test_refuse_leave_on_mandatory_days(self):
        """
            Case: Test case for once a leave is approved, and mandatory days are added to the leave period afterward,
            Expectation: User with the "refuse" access rights must be able to refuse the leave.
        """
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Sick Time Off',
            'code': 'Sick Time Off',
            'count_as': 'absence',
            'requires_allocation': False,
            'leave_validation_type': 'both',
        })
        employee_leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Holiday 4 days',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': datetime(2025, 5, 20),
            'request_date_to': datetime(2025, 5, 23),
        })
        employee_leave.with_user(self.user_emp_leave_manager).action_approve()
        self.env['hr.leave.mandatory.day'].create({
            'name': 'Super duper mandatory day2',
            'company_id': self.company.id,
            'start_date': datetime(2025, 5, 22),
            'end_date': datetime(2025, 5, 22),
            'resource_calendar_id': self.default_calendar.id,
        })
        employee_leave.with_user(self.user_emp_leave_manager).action_refuse()
        self.assertEqual(employee_leave.state, 'refuse', 'employee leave state should be in refuse state')

    @freeze_time('2025-05-11')
    def test_approve_leave_timeoff_officer_on_mandatory_days(self):
        """
            Case1: Test case for when a leave is raised, and mandatory days are added to the leave period afterward.
            Expectation: The timeoff officer(HR) should be able to approve/refuse the request.
        """
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Sick Time Off',
            'code': 'Sick Time Off',
            'count_as': 'absence',
            'requires_allocation': False,
            'leave_validation_type': 'both',
        })
        employee_leave = self.env['hr.leave'].create({
            'name': 'Holiday 5 days',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': datetime(2025, 5, 12),
            'request_date_to': datetime(2025, 5, 16),
        })
        self.env['hr.leave.mandatory.day'].create({
            'name': 'Super duper mandatory day1',
            'company_id': self.company.id,
            'start_date': datetime(2025, 5, 13),
            'end_date': datetime(2025, 5, 13),
            'resource_calendar_id': self.default_calendar.id,
        })
        self.assertEqual(employee_leave.state, 'validate', 'employee leave state should be in validate state')
        employee_leave.with_user(self.hr_user).action_back_to_approval()
        employee_leave.with_user(self.hr_user).action_refuse()
        self.assertEqual(employee_leave.state, 'refuse', 'employee leave state should be in refuse state')
