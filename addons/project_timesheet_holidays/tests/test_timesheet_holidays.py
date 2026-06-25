# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, timedelta
from dateutil.relativedelta import relativedelta
from freezegun import freeze_time

from odoo import fields, SUPERUSER_ID

from odoo.exceptions import UserError
from odoo.tests import tagged, common, new_test_user
from odoo.addons.hr_timesheet.tests.test_timesheet import TestCommonTimesheet
import time


class TestTimesheetHolidaysCreate(common.TransactionCase):

    def test_company_create(self):
        main_company = self.env.ref('base.main_company')
        user = new_test_user(self.env, login='fru',
                             groups='base.group_user,base.group_erp_manager,base.group_partner_manager',
                             company_id=main_company.id,
                             company_ids=[(6, 0, main_company.ids)])
        Company = self.env['res.company']
        Company = Company.with_user(user)
        Company = Company.with_company(main_company)
        company = Company.create({'name': "Wall Company"})
        self.assertEqual(company.internal_project_id.sudo().company_id, company, "It should have created a project for the company")


class TestTimesheetHolidays(TestCommonTimesheet):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.calendar_flexible_40_8 = cls.env['resource.calendar'].create({
            'name': 'Flexible Calendar 40h/week',
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 40,
            'hours_per_day': 8.0,
        })

    def setUp(self):
        super().setUp()

        self.employee_working_calendar = self.empl_employee.resource_calendar_id
        # leave dates : from next monday to next wednesday (to avoid crashing tests on weekend, when
        # there is no work days in working calendar)
        # NOTE: second and millisecond can add a working days
        self.leave_start_datetime = datetime(2018, 2, 5)  # this is monday
        self.leave_end_datetime = self.leave_start_datetime + relativedelta(days=2)

        # all company have those internal project/task (created by default)
        self.internal_project = self.env.company.internal_project_id
        self.internal_task_leaves = self.env.company.leave_timesheet_task_id

        self.hr_work_entry_type_with_ts = self.env['hr.work.entry.type'].sudo().create({
            'name': 'Time Type with timesheet generation (absence)',
            'code': 'TOWITHTS',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'count_as': 'absence',
        })

        self.hr_work_entry_type_worked = self.env['hr.work.entry.type'].sudo().create({
            'name': 'Time Type (worked time)',
            'code': 'TOWT',
            'requires_allocation': False,
            'count_as': 'working_time',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        self.hr_work_entry_type_half_day = self.env['hr.work.entry.type'].sudo().create({
            'name': 'Time Type (half day)',
            'code': 'LEAVEHALFDAY',
            'requires_allocation': False,
            'request_unit': 'half_day',
            'count_as': 'absence',
        })

        # HR Officer allocates some leaves to the employee 1
        self.Requests = self.env['hr.leave']
        self.Allocations = self.env['hr.leave.allocation']
        self.hr_leave_allocation_with_ts = self.Allocations.sudo().create({
            'name': 'Days for limited category with timesheet',
            'employee_id': self.empl_employee.id,
            'work_entry_type_id': self.hr_work_entry_type_with_ts.id,
            'number_of_days': 10,
            'state': 'confirm',
            'date_from': time.strftime('%Y-01-01'),
            'date_to': time.strftime('%Y-12-31'),
        })
        self.user_employee.group_ids |= self.env.ref('hr_holidays.group_hr_holidays_employee')

    def test_validate_with_timesheet(self):
        # employee creates a leave request
        holiday = self.Requests.with_user(self.user_employee).create({
            'name': 'Time Off 1',
            'employee_id': self.empl_employee.id,
            'work_entry_type_id': self.hr_work_entry_type_with_ts.id,
            'request_date_from': self.leave_start_datetime,
            'request_date_to': self.leave_end_datetime,
        })
        holiday.with_user(SUPERUSER_ID).action_approve()

        # The leave type and timesheet are linked to the same project and task of hr_work_entry_type_with_ts as the company is set
        self.assertEqual(holiday.timesheet_ids.project_id.id, self.internal_project.id)
        self.assertEqual(holiday.timesheet_ids.task_id.id, self.internal_task_leaves.id)

        self.assertEqual(len(holiday.timesheet_ids), holiday.number_of_days, 'Number of generated timesheets should be the same as the leave duration (1 per day between %s and %s)' % (fields.Datetime.to_string(self.leave_start_datetime), fields.Datetime.to_string(self.leave_end_datetime)))

        # manager refuse the leave
        holiday.with_user(SUPERUSER_ID).action_refuse()
        self.assertEqual(len(holiday.timesheet_ids), 0, 'Number of linked timesheets should be zero, since the leave is refused.')

        # Ensure timesheets generated from a time off are deleted when the leave is removed
        holiday.with_user(SUPERUSER_ID).action_approve()
        timesheets = holiday.timesheet_ids
        self.assertEqual(
            len(timesheets),
            holiday.number_of_days,
            'Number of generated timesheets should be the same as the leave duration'
        )

        holiday.with_user(SUPERUSER_ID).unlink()
        self.assertFalse(timesheets.exists(), 'Timesheet should be deleted')

        company = self.env['res.company'].create({"name": "new company"})
        self.empl_employee.write({
            "company_id": company.id,
        })

        hr_work_entry_type_with_ts_without_company = self.hr_work_entry_type_with_ts.copy(default={
            'code': 'TOWITHTSCOPY',
        })

        holiday = self.Requests.create({
            'name': 'Time Off 2',
            'employee_id': self.empl_employee.id,
            'work_entry_type_id': hr_work_entry_type_with_ts_without_company.id,
            'request_date_from': self.leave_start_datetime,
            'request_date_to': self.leave_end_datetime,
        })
        holiday.with_user(SUPERUSER_ID).action_approve()

        # The leave type and timesheet are linked to the same project and task of the employee company as the company is not set
        self.assertEqual(holiday.timesheet_ids.project_id.id, company.internal_project_id.id)
        self.assertEqual(holiday.timesheet_ids.task_id.id, company.leave_timesheet_task_id.id)

    def test_back_to_approval_removes_timesheets(self):
        holiday = self.Requests.with_user(self.user_employee).create({
            'name': 'Time Off 1',
            'employee_id': self.empl_employee.id,
            'work_entry_type_id': self.hr_work_entry_type_with_ts.id,
            'request_date_from': self.leave_start_datetime,
            'request_date_to': self.leave_end_datetime,
        })
        holiday.with_user(SUPERUSER_ID).action_approve()
        timesheets = holiday.timesheet_ids
        self.assertEqual(len(timesheets), 3)

        holiday.with_user(SUPERUSER_ID).action_back_to_approval()
        self.assertEqual(holiday.state, 'confirm')
        self.assertFalse(timesheets.exists(), 'Timesheets should be removed when the time off goes back to approval')

        # the employee moves the time off by one day, only the new dates are timesheeted on validation
        holiday.with_user(self.user_employee).write({
            'request_date_from': self.leave_start_datetime + relativedelta(days=1),
            'request_date_to': self.leave_end_datetime + relativedelta(days=1),
        })
        holiday.with_user(SUPERUSER_ID).action_approve()
        self.assertEqual(
            sorted(holiday.timesheet_ids.mapped('date')),
            [(self.leave_start_datetime + relativedelta(days=d)).date() for d in (1, 2, 3)],
        )

    def test_timesheet_generation_multi_day_half_day_time_off_duration_based_calendar(self):
        """
        On a duration-based calendar (8h per day), a half-day time off from
        Monday PM to Tuesday AM must generate two 4h timesheets.
        """
        duration_based_calendar = self.env['resource.calendar'].create({
            'name': 'Duration based',
            'attendance_ids': [
                fields.Command.clear(),
                *[fields.Command.create({'duration_hours': 8, 'dayofweek': str(i)}) for i in range(5)],
            ],
        })
        self.empl_employee.resource_calendar_id = duration_based_calendar

        time_off = self.Requests.with_user(self.user_employee).create({
            'name': 'Test Multi-Day Half Days',
            'employee_id': self.empl_employee.id,
            'work_entry_type_id': self.hr_work_entry_type_half_day.id,
            'request_date_from': datetime(2026, 2, 9),  # Monday
            'request_date_from_period': 'pm',
            'request_date_to': datetime(2026, 2, 10),  # Tuesday
            'request_date_to_period': 'am',
        })
        self.assertAlmostEqual(time_off.number_of_days, 1)
        time_off.with_user(SUPERUSER_ID).action_approve()

        self.assertEqual(len(time_off.timesheet_ids), 2)
        self.assertEqual(time_off.timesheet_ids.sorted('date').mapped('unit_amount'), [4.0, 4.0])

    def test_validate_worked_leave(self):
        # employee creates a leave request of worked time type
        holiday = self.Requests.with_user(self.user_employee).create({
            'name': 'Time Off 3',
            'employee_id': self.empl_employee.id,
            'work_entry_type_id': self.hr_work_entry_type_worked.id,
            'request_date_from': self.leave_start_datetime,
            'request_date_to': self.leave_end_datetime,
        })
        holiday.with_user(SUPERUSER_ID).action_approve()

        self.assertEqual(len(holiday.timesheet_ids), 0, 'No timesheet should be created for a leave of worked time type')

    @freeze_time('2018-02-05')  # useful to be able to cancel the validated time off
    def test_cancel_validate_holidays(self):
        holiday = self.Requests.with_user(self.user_employee).create({
            'name': 'Time Off 1',
            'employee_id': self.empl_employee.id,
            'work_entry_type_id': self.hr_work_entry_type_with_ts.id,
            'request_date_from': self.leave_start_datetime,
            'request_date_to': self.leave_end_datetime,
        })
        holiday.with_user(self.env.user).action_approve()
        self.assertEqual(len(holiday.timesheet_ids), holiday.number_of_days, 'Number of generated timesheets should be the same as the leave duration (1 per day between %s and %s)' % (fields.Datetime.to_string(self.leave_start_datetime), fields.Datetime.to_string(self.leave_end_datetime)))

        self.env['hr.holidays.cancel.leave'].with_user(self.user_employee).with_context(default_leave_id=holiday.id) \
            .new({'reason': 'Test remove holiday'}) \
            .action_cancel_leave()
        self.assertEqual(holiday.state, 'cancel', 'The time off should be archived')
        self.assertEqual(len(holiday.timesheet_ids), 0, 'The timesheets generated should be unlink.')

    def test_timesheet_time_off_including_public_holiday(self):
        """ Generate one timesheet for the public holiday and 4 timesheets for the time off.
            Test Case:
            =========
            1) Create a public time off on Wednesday
            2) In the same week, create a time off during one week for an employee
            3) Check if there are five timesheets generated for time off and public
               holiday.4 timesheets should be linked to the time off and 1 for
               the public one.
            4) Reconfigure the company's time off task and verify the old task
               becomes writable while the new one becomes restricted.
            5) Verify this still holds correctly in a multi-company environment,
               including when the timeoff task has no company_id set.
        """

        leave_start_datetime = datetime(2022, 1, 24, 7, 0, 0, 0) # Monday
        leave_end_datetime = datetime(2022, 1, 28, 18, 0, 0, 0)

        # Create a public holiday
        self.env['resource.calendar.leaves'].create({
            'name': 'Test',
            'calendar_id': self.employee_working_calendar.id,
            'date_from': datetime(2022, 1, 26, 7, 0, 0, 0),  # This is Wednesday and India Independence
            'date_to': datetime(2022, 1, 26, 18, 0, 0, 0),
        })

        holiday = self.Requests.with_user(self.user_employee).create({
            'name': 'Time Off 1',
            'employee_id': self.empl_employee.id,
            'work_entry_type_id': self.hr_work_entry_type_with_ts.id,
            'request_date_from': leave_start_datetime,
            'request_date_to': leave_end_datetime,
        })
        holiday.with_user(SUPERUSER_ID).action_approve()
        self.assertEqual(len(holiday.timesheet_ids), 4, '4 timesheets should be generated for this time off.')

        timesheets = self.env['account.analytic.line'].search([
            ('date', '>=', leave_start_datetime),
            ('date', '<=', leave_end_datetime),
            ('employee_id', '=', self.empl_employee.id),
        ])

        # should not able to update timeoff timesheets
        with self.assertRaises(UserError):
            timesheets.with_user(self.user_employee).write({'task_id': 4})

        # should not able to create timesheet in timeoff task
        with self.assertRaises(UserError):
            self.env['account.analytic.line'].with_user(self.user_employee).create({
                'name': "my timesheet",
                'project_id': self.internal_project.id,
                'task_id': self.internal_task_leaves.id,
                'date': '2021-10-04',
                'unit_amount': 8.0,
            })

        self.assertEqual(len(timesheets.filtered('holiday_id')), 4, "4 timesheet should be linked to employee's timeoff")
        self.assertEqual(len(timesheets.filtered('global_leave_id')), 1, '1 timesheet should be linked to global leave')

        new_time_off_task = self.env['project.task'].create({
            'name': 'New Time off task',
            'project_id': self.internal_project.id
        })
        self.env.company.leave_timesheet_task_id = new_time_off_task
        # Should be able to create a timesheet on the previous time off task
        self.env['account.analytic.line'].with_user(self.user_employee).create({
            'name': "my timesheet",
            'project_id': self.internal_project.id,
            'task_id': self.internal_task_leaves.id,
            'date': '2026-08-10',
            'unit_amount': 8.0,
        })

        # should not able to create a timesheet in newly configured timeoff task
        with self.assertRaises(UserError):
            self.env['account.analytic.line'].with_user(self.user_employee).create({
                'name': "my timesheet",
                'task_id': new_time_off_task.id,
                'date': '2026-08-10',
                'unit_amount': 8.0,
            })

        company_b = self.env['res.company'].create({'name': 'Company B'})
        self.user_employee.write({'company_ids': [(4, company_b.id)]})

        time_off_task_company_b = company_b.leave_timesheet_task_id
        time_off_task_company_b.company_id = False

        # should not able to create timesheet in company b timeoff task
        with self.assertRaises(UserError):
            self.env['account.analytic.line'].with_user(self.user_employee).create({
                'name': "my timesheet",
                'task_id': time_off_task_company_b.id,
                'date': '2026-08-10',
                'unit_amount': 8.0,
            })

    def test_delete_timesheet_after_new_holiday_covers_whole_timeoff(self):
        """ A timesheet created from a validated time off should be removed
            when a new public holiday fully covers that time off period.

            Test Case:
            =========
            1) Create a Time off, approve and validate it.
            2) Create a new Public Holiday, covering the whole time off created in step 1.
            3) The associated timesheet should be deleted to avoid orphan records.
        """

        leave_start_datetime = datetime(2022, 1, 31, 7, 0, 0, 0)    # Monday
        leave_end_datetime = datetime(2022, 1, 31, 18, 0, 0, 0)

        # (1) Create a timeoff and validate it
        time_off = self.Requests.with_user(self.user_employee).create({
            'name': 'Test Time off please',
            'employee_id': self.empl_employee.id,
            'work_entry_type_id': self.hr_work_entry_type_with_ts.id,
            'request_date_from': leave_start_datetime,
            'request_date_to': leave_end_datetime,
        })
        time_off.with_user(SUPERUSER_ID).action_approve()

        # (2) Create a public holiday
        self.env['resource.calendar.leaves'].create({
            'name': 'New Public Holiday',
            'calendar_id': self.employee_working_calendar.id,
            'date_from': datetime(2022, 1, 31, 5, 0, 0, 0),     # Covers the whole time off
            'date_to': datetime(2022, 1, 31, 23, 0, 0, 0),
        })

        # The timeoff should have been force_cancelled and its associated timesheet should be removed.
        self.assertFalse(time_off.timesheet_ids, '0 timesheet should remain for this time off.')

        # (3) Ensure no timesheet exists for that employee and date
        timesheets = self.env['account.analytic.line'].search([
            ('date', '>=', leave_start_datetime),
            ('date', '<=', leave_end_datetime),
            ('employee_id', '=', self.empl_employee.id),
        ])

        self.assertFalse(timesheets.exists(), 'Timesheet should be deleted')

    def test_timeoff_task_creation_with_holiday_leave(self):
        """ Test the search method on is_timeoff_task"""
        company = self.env['res.company'].create({"name": "new company"})
        self.empl_employee.write({'company_id': company.id})

        # New company already has an auto-configured timeoff task
        self.assertTrue(company.leave_timesheet_task_id)
        self.assertTrue(company.leave_timesheet_task_id.is_timeoff_task)

        task_count = self.env['project.task'].search_count([('is_timeoff_task', '!=', False)])
        timesheet_count = self.env['account.analytic.line'].search_count([('holiday_id', '!=', False)])

        leave = self.Requests.with_user(SUPERUSER_ID).create({
            'name': 'Test Leave',
            'employee_id': self.empl_employee.id,
            'work_entry_type_id': self.hr_work_entry_type_with_ts.id,
            'request_date_from': datetime(2024, 6, 24),
            'request_date_to': datetime(2024, 6, 24),
        })
        leave.with_user(SUPERUSER_ID).action_approve()

        # Approving the leave adds a timesheet, but should NOT change the
        # task_count, since the task was already counted via config, not
        # via the historical-timesheet query
        new_task_count = self.env['project.task'].search_count([('is_timeoff_task', '!=', False)])
        self.assertEqual(task_count, new_task_count)

        new_timesheet_count = self.env['account.analytic.line'].search_count([('holiday_id', '!=', False)])
        self.assertEqual(timesheet_count + 1, new_timesheet_count)

    def test_timesheet_timeoff_flexible_employee(self):
        calendar_flexible = self.calendar_flexible_40_8
        self.empl_employee.write({
            'resource_calendar_id': calendar_flexible.id,
        })

        time_off = self.Requests.with_user(self.user_employee).create({
            'name': 'Test Time off please',
            'employee_id': self.empl_employee.id,
            'work_entry_type_id': self.hr_work_entry_type_with_ts.id,
            'request_date_from': self.leave_start_datetime,
            'request_date_to': self.leave_end_datetime,
        })
        time_off.with_user(SUPERUSER_ID)._action_validate()

        timesheet = self.env['account.analytic.line'].search([
            ('date', '>=', self.leave_start_datetime),
            ('date', '<=', self.leave_end_datetime),
            ('employee_id', '=', self.empl_employee.id),
        ])
        self.assertEqual(len(timesheet), 3, "Three timesheets should be created for each leave day")
        self.assertEqual(sum(timesheet.mapped('unit_amount')), 24, "The duration of the timesheet for flexible employee leave "
                                                        "should be number of days * hours per day")

    def test_multi_create_timesheets_from_calendar(self):
        """
        Simulate creating timesheets using the multi-create feature in the calendar view
        """

        self.env['resource.calendar.leaves'].create({
            'name': 'Public holiday',
            'date_from': datetime(2025, 5, 27, 0, 0),
            'date_to': datetime(2025, 5, 28, 23, 59),
        })

        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Legal Leaves',
            'code': 'Legal Leaves',
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        self.env['hr.leave'].sudo().create([
            {
                'work_entry_type_id': work_entry_type.id,
                'employee_id': self.empl_employee.id,
                'request_date_from': datetime(2025, 5, 26, 8, 0),
                'request_date_to': datetime(2025, 5, 26, 17, 0),
            }, {
                'work_entry_type_id': work_entry_type.id,
                'employee_id': self.empl_employee2.id,
                'request_date_from': datetime(2025, 5, 29, 8, 0),
                'request_date_to': datetime(2025, 5, 29, 17, 0),
            },
        ])._action_validate()

        # At this point:
        # - empl_employee is on time off the 26th
        # - both empl_employee and empl_employee2 are on public time off the 27th and 28th
        # - empl_employee2 is on time off the 29th

        timesheets = self.env['account.analytic.line'].with_context(timesheet_calendar=True).create([{
            'project_id': self.project_customer.id,
            'unit_amount': 1,
            'date': f'2025-05-{day}',
            'employee_id': employee.id,
        } for day in ('26', '27', '28', '29') for employee in (self.empl_employee, self.empl_employee2)])
        self.assertEqual(len(timesheets), 2, "Two leaves should have been created: one for each employee")
        self.assertEqual(timesheets[0].employee_id, self.empl_employee2)
        self.assertEqual(fields.Date.to_string(timesheets[0].date), '2025-05-26')
        self.assertEqual(timesheets[1].employee_id, self.empl_employee)
        self.assertEqual(fields.Date.to_string(timesheets[1].date), '2025-05-29')

    def test_one_day_timesheet_timeoff_flexible_employee(self):
        calendar_flexible = self.env['resource.calendar'].create({
            'name': 'Flexible Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 10,
            'hours_per_day': 10,
        })
        self.empl_employee.write({
            'resource_calendar_id': calendar_flexible.id,
        })

        time_off = self.Requests.with_user(self.user_employee).create({
            'name': 'Test 1 day Time off',
            'employee_id': self.empl_employee.id,
            'work_entry_type_id': self.hr_work_entry_type_with_ts.id,
            'request_date_from': datetime(2025, 7, 12),  # Random saturday
            'request_date_to': datetime(2025, 7, 12),
        })
        time_off.with_user(SUPERUSER_ID)._action_validate()

        timesheet = self.env['account.analytic.line'].search([
            ('date', '>=', datetime(2025, 7, 12)),
            ('date', '<=', datetime(2025, 7, 12)),
            ('employee_id', '=', self.empl_employee.id),
        ])
        self.assertEqual(len(timesheet), 1, "One timesheet should be created")
        self.assertEqual(sum(timesheet.mapped('unit_amount')), 10, "The duration of the timesheet for flexible employee leave "
                                                        "should be 10 hours")

    def test_timeoff_validation_fully_flexible_employee(self):
        calendar_fully_flexible = self.env['resource.calendar'].create({
            'name': 'Fully Flexible Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
        })
        self.empl_employee.resource_calendar_id = calendar_fully_flexible

        time_off = self.Requests.with_user(self.user_employee).create({
            'name': 'Test Fully Flexible Employee Validation',
            'employee_id': self.empl_employee.id,
            'work_entry_type_id': self.hr_work_entry_type_with_ts.id,
            'request_date_from': datetime(2025, 8, 12),
            'request_date_to': datetime(2025, 8, 12)
        })
        time_off.with_user(SUPERUSER_ID)._action_validate()

        self.assertEqual(time_off.state, 'validate', "The time off for a fully flexible employee should be validated")

    def test_timesheet_generation_with_past_contract_timeoff(self):
        """
        Test that timesheets are correctly generated for time off requests that with past contracts.
        """
        # Define attendance lines for the standard 35h/week to prevent auto-generating the default 8h/day schedule.
        attendance_lines = []
        for i in range(5):
            attendance_lines.extend([
                (0, 0, {'dayofweek': str(i), 'hour_from': 8.0, 'hour_to': 12.0, 'day_period': 'morning'}),
                (0, 0, {'dayofweek': str(i), 'hour_from': 13.0, 'hour_to': 16.0, 'day_period': 'afternoon'}),
            ])
        standard_35h_calendar = self.env['resource.calendar'].create({
            'name': 'Standard 35h/week',
            'hours_per_day': 7,
            'attendance_ids': attendance_lines,
        })
        past_version = self.env['hr.version'].create({
            'name': 'Past Contract 40h',
            'employee_id': self.empl_employee.id,
            'resource_calendar_id': self.employee_working_calendar.id,
            'contract_date_start': '2025-01-01',
            'contract_date_end': '2025-12-31',
            'date_version': '2025-01-01',
        })

        existing_version = self.empl_employee.version_ids.filtered(lambda v: v.id != past_version.id)
        existing_version.write({
            'name': 'Current Contract 35h',
            'resource_calendar_id': standard_35h_calendar.id,
            'contract_date_start': '2026-01-01',
            'date_version': '2026-01-01',
        })
        self.empl_employee.resource_calendar_id = standard_35h_calendar.id
        past_leave, current_leave = self.env['hr.leave'].sudo().create([
            {
                'name': "leave with past contract",
                'work_entry_type_id': self.hr_work_entry_type_with_ts.id,
                'employee_id': self.empl_employee.id,
                'request_date_from': datetime(2025, 12, 29, 8, 0),
                'request_date_to': datetime(2025, 12, 29, 17, 0),
            }, {
                'name': "leave with current contract",
                'work_entry_type_id': self.hr_work_entry_type_with_ts.id,
                'employee_id': self.empl_employee.id,
                'request_date_from': datetime(2026, 2, 2, 8, 0),
                'request_date_to': datetime(2026, 2, 2, 17, 0),
            },
        ])
        (past_leave | current_leave).with_user(SUPERUSER_ID).action_approve()

        self.assertTrue(len(past_leave.timesheet_ids), 1)
        self.assertTrue(len(current_leave.timesheet_ids), 1)
        self.assertEqual(past_leave.timesheet_ids.unit_amount, 8, "The timesheet for the past contract should have 8 hours")
        self.assertEqual(current_leave.timesheet_ids.unit_amount, 7, "The timesheet for the Current contract should have 7 hours")

    def test_timesheet_generation_for_flexible_employee_with_half_day_time_off_type(self):
        """
        Ensure timesheet entries are generated correctly for employees
        with flexible schedules using a 'half-day' leave type:
            - A full-day request creates an 8h entry.
            - A half-day request creates a 4h entry.
            - Multi-day requests aggregate correctly across days.
        """
        calendar_flexible = self.calendar_flexible_40_8
        self.empl_employee.write({
            'resource_calendar_id': calendar_flexible.id,
        })

        # Create 3 scenarios: Full Day, Single Half Day, and Multi-Day
        time_off, time_off_half_day, time_off_multi_day = self.Requests.with_user(self.user_employee).create([
            {
                'name': 'Test Full Day',
                'employee_id': self.empl_employee.id,
                'work_entry_type_id': self.hr_work_entry_type_half_day.id,
                'request_date_from': datetime(2026, 2, 9),
                'request_date_to': datetime(2026, 2, 9),
            },
            {
                'name': 'Test Single Half Day',
                'employee_id': self.empl_employee.id,
                'work_entry_type_id': self.hr_work_entry_type_half_day.id,
                'request_date_from': datetime(2026, 2, 10),
                'request_date_to': datetime(2026, 2, 10),
                'request_date_from_period': 'am',
                'request_date_to_period': 'am',
            },
            {
                'name': 'Test Multi-Day',
                'employee_id': self.empl_employee.id,
                'work_entry_type_id': self.hr_work_entry_type_half_day.id,
                'request_date_from': datetime(2026, 2, 11),
                'request_date_to': datetime(2026, 2, 12),
            }]
        )

        (time_off | time_off_half_day | time_off_multi_day).with_user(SUPERUSER_ID).action_approve()
        validation_data = [
            (time_off, 1, 8.0),
            (time_off_half_day, 1, 4.0),
            (time_off_multi_day, 2, 16.0),
        ]
        for leave, expected_entries, expected_hours in validation_data:
            self.assertEqual(len(leave.timesheet_ids), expected_entries, f"{leave.name}: incorrect number of timesheet entries.")
            self.assertEqual(sum(leave.timesheet_ids.mapped('unit_amount')), expected_hours, f"{leave.name}: incorrect total timesheet hours.")

    @freeze_time('2026-10-15')
    def test_archive_employee_timesheet_with_leave(self):
        """ Test that future timesheets linked to leaves are successfully deleted upon departure. """
        Timesheet = self.env['account.analytic.line']
        today = fields.Date.context_today(self.env.user)
        yesterday = today - timedelta(days=1)
        tomorrow = today + timedelta(days=1)
        self.empl_employee.version_ids.sudo().write({
            'date_version': today - timedelta(days=10),
            'contract_date_start': today - timedelta(days=10),
        })
        global_leave = self.env['resource.calendar.leaves'].create({
            'name': 'Test Public Holiday',
            'date_from': tomorrow,
            'date_to': tomorrow + timedelta(days=1),
        })

        leave_timesheet = Timesheet.create({
            'project_id': self.project_customer.id,
            'task_id': self.task1.id,
            'name': 'Future Timesheet (With Leave)',
            'unit_amount': 2,
            'employee_id': self.empl_employee.id,
            'date': tomorrow,
            'global_leave_id': global_leave.id,
        })

        self.env['hr.employee.departure'].with_context(employee_termination=True).create({
            'employee_id': self.empl_employee.id,
            'departure_date': yesterday,
            'dismissal_date': yesterday,
        }).action_register()

        self.assertFalse(leave_timesheet.exists(), "The timesheet should be safely unlinked from the leave and deleted.")

    def test_holiday_with_calendar_timezone(self):
        """
        Tests that the timesheets for public holidays use the working schedule's company's timezone
        """
        self.env.company.tz = 'Asia/Dubai'
        dubai_calendar = self.env['resource.calendar'].create({
            'name': 'Dubai tz calendar',
            'hours_per_day': 8.0,
            'attendance_ids': [
                (0, 0, {
                    'dayofweek': str(day),
                    'hour_from': 8.0,
                    'hour_to': 16.0,
                    'day_period': 'morning',
                }) for day in range(5)
            ]
        })

        self.empl_employee.resource_calendar_id = dubai_calendar.id
        christmas = self.env['resource.calendar.leaves'].create({
            'name': 'Christmas',
            'calendar_id': dubai_calendar.id,
            'date_from': datetime(2026, 12, 24, 4, 0, 0),
            'date_to': datetime(2026, 12, 24, 8, 0, 0),
        })
        timesheet = self.env['account.analytic.line'].search([
            ('global_leave_id', '=', christmas.id),
            ('employee_id', '=', self.empl_employee.id),
        ])
        self.assertEqual(timesheet.unit_amount, 4.0, "The amount of leaves should use the company's timezone and not blindly take UTC")

    def test_public_holiday_timesheet_date_flexible_employee_timezone(self):
        """
        Tests that a public holiday timesheet of a flexible employee is in the company's timezone
        """
        company = self.env['res.company'].create({"name": "new company", "tz": "Asia/Tokyo"})
        calendar_flexible = self.env['resource.calendar'].create({
            'name': 'Flexible Calendar',
            'company_id': company.id,
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 7,
            'hours_per_day': 7,
        })
        flexible_employee = self.env['hr.employee'].create({
            'name': 'Flexible',
            'company_id': company.id,
            'resource_calendar_id': calendar_flexible.id,
        })

        _normal_leave, public_holiday = self.env['resource.calendar.leaves'].with_company(company).create([
            {
                'name': 'Normal Leave',
                'date_from': datetime(2021, 1, 3, 15, 0, 0),
                'date_to': datetime(2021, 1, 3, 15, 30, 0),
            },
            {
                'name': 'Public Holiday',
                'date_from': datetime(2021, 1, 10, 23, 45, 0),
                'date_to': datetime(2021, 1, 11, 10, 0, 0),
            },
        ])
        timesheet = self.env['account.analytic.line'].search([
            ('employee_id', '=', flexible_employee.id),
            ('global_leave_id', '=', public_holiday.id),
        ])
        self.assertEqual(timesheet.date, datetime(2021, 1, 11).date())
