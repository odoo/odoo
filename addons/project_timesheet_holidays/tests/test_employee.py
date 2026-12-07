# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from freezegun import freeze_time

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestEmployee(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref('base.test_company')
        cls.company.country_id = cls.env.ref('base.us')
        cls.company.tz = 'UTC'
        cls.global_leave = cls.env['resource.calendar.leaves'].create({
            'name': 'Test Global Leave',
            'date_from': '2020-01-01 00:00:00',
            'date_to': '2020-01-01 23:59:59',
            'calendar_id': cls.company.resource_calendar_id.id,
            'company_id': cls.company.id,
        })

    @freeze_time('2020-01-01')
    def test_create_employee(self):
        """ Test the timesheets representing the time off of this new employee
            is correctly generated once the employee is created

            Test Case:
            =========
            1) Create a new employee
            2) Check the timesheets representing the time off of this new employee
               is correctly generated
        """
        existing_employee = self.env['hr.employee'].create({
            'name': 'Test Employee',
            'company_id': self.company.id,
            'resource_calendar_id': self.company.resource_calendar_id.id,
        })
        resource_leave = self.env['resource.calendar.leaves'].with_company(self.company).create({
            'name': 'Future resource specific leave without a calendar',
            'date_from': '2020-01-02 00:00:00',
            'date_to': '2020-01-02 23:59:59',
            'calendar_id': False,
            'resource_id': existing_employee.resource_id.id,
            'company_id': self.company.id,
        })

        employee = self.env['hr.employee'].create({
            'name': 'Test Employee',
            'company_id': self.company.id,
            'resource_calendar_id': self.company.resource_calendar_id.id,
        })
        # Check resource-specific leave does not create a timesheet
        resource_timesheet = self.env['account.analytic.line'].search([
            ('employee_id', '=', employee.id),
            ('global_leave_id', '=', resource_leave.id),
        ])
        self.assertFalse(resource_timesheet, 'No timesheet should be created for resource-specific leaves')

        timesheet = self.env['account.analytic.line'].search([
            ('employee_id', '=', employee.id),
            ('global_leave_id', '=', self.global_leave.id),
        ])
        self.assertEqual(len(timesheet), 1, 'A timesheet should have been created for the global leave of the employee')
        self.assertEqual(str(timesheet.date), '2020-01-01', 'The timesheet should be created for the correct date')
        self.assertEqual(timesheet.unit_amount, 8, 'The timesheet should be created for the correct duration')

        # simulate the company of the employee updated is not in the allowed_company_ids of the current user
        employee2 = self.env['hr.employee'].with_company(self.env.company).create({
            'name': 'Test Employee',
            'company_id': self.company.id,
            'resource_calendar_id': self.company.resource_calendar_id.id,
        })
        timesheet = self.env['account.analytic.line'].search([
            ('employee_id', '=', employee2.id),
            ('global_leave_id', '=', self.global_leave.id),
        ])
        self.assertEqual(len(timesheet), 1, 'A timesheet should have been created for the global leave of the employee')
        self.assertEqual(str(timesheet.date), '2020-01-01', 'The timesheet should be created for the correct date')
        self.assertEqual(timesheet.unit_amount, 8, 'The timesheet should be created for the correct duration')

    @freeze_time('2020-01-01')
    def test_write_employee(self):
        """ Test the timesheets representing the time off of this employee
            is correctly generated once the employee is updated

            Test Case:
            =========
            1) Create a new employee
            2) Check the timesheets representing the time off of this new employee
               is correctly generated
            3) Update the employee
            4) Check the timesheets representing the time off of this employee
               is correctly updated
        """
        employee = self.env['hr.employee'].create({
            'name': 'Test Employee',
            'company_id': self.company.id,
        })
        employee.write({'resource_calendar_id': self.company.resource_calendar_id.id})
        timesheet = self.env['account.analytic.line'].search([
            ('employee_id', '=', employee.id),
            ('global_leave_id', '=', self.global_leave.id),
        ])
        self.assertEqual(len(timesheet), 1, 'A timesheet should have been created for the global leave of the employee')
        self.assertEqual(str(timesheet.date), '2020-01-01', 'The timesheet should be created for the correct date')
        self.assertEqual(timesheet.unit_amount, 8, 'The timesheet should be created for the correct duration')

        employee.write({'active': False})
        timesheet = self.env['account.analytic.line'].search([
            ('employee_id', '=', employee.id),
            ('global_leave_id', '=', self.global_leave.id),
        ])
        self.assertFalse(timesheet, 'The timesheet should have been deleted when the employee was archived')

        employee.write({'active': True})
        timesheet = self.env['account.analytic.line'].search([
            ('employee_id', '=', employee.id),
            ('global_leave_id', '=', self.global_leave.id),
        ])
        self.assertEqual(len(timesheet), 1, 'A timesheet should have been created for the global leave of the employee')
        self.assertEqual(str(timesheet.date), '2020-01-01', 'The timesheet should be created for the correct date')
        self.assertEqual(timesheet.unit_amount, 8, 'The timesheet should be created for the correct duration')

        # test unarchiving on an already active employee does not create duplicate public leaves
        employee.write({'active': True})
        timesheet = self.env['account.analytic.line'].search([
            ('employee_id', '=', employee.id),
            ('global_leave_id', '=', self.global_leave.id),
        ])
        self.assertEqual(len(timesheet), 1, 'We should not have created duplicate public holiday leaves')

        # simulate the company of the employee updated is not in the allowed_company_ids of the current user
        employee.with_company(self.env.company).write({'resource_calendar_id': self.company.resource_calendar_id.id})
        timesheet = self.env['account.analytic.line'].search([
            ('employee_id', '=', employee.id),
            ('global_leave_id', '=', self.global_leave.id),
        ])
        self.assertEqual(len(timesheet), 1, 'A timesheet should have been created for the global leave of the employee')
        self.assertEqual(str(timesheet.date), '2020-01-01', 'The timesheet should be created for the correct date')
        self.assertEqual(timesheet.unit_amount, 8, 'The timesheet should be created for the correct duration')

    @freeze_time('2020-01-01')
    def test_timesheet_inactive_employee(self):
        """ Test if the timesheets representing the time off of this employee,
            are correctly generated once the employee is set to inactive
        """
        employee = self.env['hr.employee'].create({
            'name': 'Test Employee',
            'resource_calendar_id': self.company.resource_calendar_id.id,
            'company_id': self.company.id,
        })
        old_timesheet_count = len(self.env['account.analytic.line'].search([
            ('employee_id', '=', employee.id)]))
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Legal Leaves',
            'code': 'Legal Leaves',
            'count_as': 'absence',
            'leave_validation_type': 'both',
            'requires_allocation': False,
            'unit_of_measure': 'day',
            'country_id': self.company.country_id.id,
        })
        leave = self.env['hr.leave'].create({
            'employee_id': employee.id,
            'state': 'confirm',
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': '2020-01-02 08:00:00',
            'request_date_to': '2020-01-07 17:00:00',
        })
        leave._action_validate()
        timesheets = self.env['account.analytic.line'].search([
            ('employee_id', '=', employee.id)])
        self.assertEqual(len(timesheets), old_timesheet_count + 4, "4 new Timesheets should be generated for timeoff that doesn't fall on a week-end")

        employee.write({'active': False})  # Archiveing an employee will delete the timesheet related to its future holidays, this will change the number of timesheets
        old_timesheet_count = len(self.env['account.analytic.line'].search([
            ('employee_id', '=', employee.id)]))

        leave._generate_timesheets()
        self.assertTrue(timesheets, "Timesheet should not have been regenerated and therefore old timesheet shouldn't be deleted")
        timesheets = self.env['account.analytic.line'].search([
            ('employee_id', '=', employee.id)])
        self.assertEqual(len(timesheets), old_timesheet_count, "New timesheets should not have been generated due to employee being inactive/archived")

    @freeze_time('2020-01-01')
    def test_delete_employee_with_public_holiday_timesheets(self):
        """
        The timesheets generated for the public holidays do not prevent the deletion of the employee.
        """
        employee = self.env['hr.employee'].create({
            'name': 'Test Employee',
            'company_id': self.company.id,
            'resource_calendar_id': self.company.resource_calendar_id.id,
        })
        public_holiday_timesheets = self.env['account.analytic.line'].search([('employee_id', '=', employee.id)])
        self.assertTrue(public_holiday_timesheets.global_leave_id, "A timesheet should be generated for the public holiday")

        wizard = self.env['hr.employee.delete.wizard'].create({'employee_ids': employee.ids})
        self.assertFalse(wizard.has_timesheet, "The public holiday timesheets should not prevent the deletion")

        wizard.action_confirm_delete()
        self.assertFalse(employee.exists(), "The employee should be deleted")
        self.assertFalse(public_holiday_timesheets.exists(), "The public holiday timesheets should be deleted with the employee")

    @freeze_time('2020-01-01')
    def test_delete_employee_with_public_holiday_and_encoded_timesheets(self):
        """
        An encoded timesheet prevents the deletion of the employee,
        even when there are other timesheets generated for the public holidays.
        """
        employee = self.env['hr.employee'].create({
            'name': 'Test Employee',
            'company_id': self.company.id,
            'resource_calendar_id': self.company.resource_calendar_id.id,
        })

        public_holiday_timesheets = self.env['account.analytic.line'].search([('employee_id', '=', employee.id)])
        self.assertTrue(public_holiday_timesheets.global_leave_id, "A timesheet should be generated for the public holiday")

        encoded_timesheet = self.env['account.analytic.line'].create({
            'name': 'Encoded timesheet',
            'project_id': self.company.internal_project_id.id,
            'employee_id': employee.id,
            'unit_amount': 1,
        })

        wizard = self.env['hr.employee.delete.wizard'].create({'employee_ids': employee.ids})
        self.assertTrue(wizard.has_timesheet, "The encoded timesheet should prevent the deletion")
        self.assertTrue(encoded_timesheet.exists(), "The encoded timesheet should not be deleted")
        self.assertTrue(public_holiday_timesheets.exists(), "The public holiday timesheets should not be deleted")
