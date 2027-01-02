# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from odoo import modules
from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.exceptions import ValidationError
from freezegun import freeze_time

from odoo.tests import Form, tagged
from odoo.tools import config, file_open

@tagged('global_leaves')
class TestGlobalLeaves(TestHrHolidaysCommon):
    """ Test global leaves for a whole company, conflict resolutions """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.calendar_1 = cls.env['resource.calendar'].create({
            'name': 'Classic 40h/week',
            'hours_per_day': 8.0,
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '1', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '1', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '3', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '3', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '4', 'hour_from': 13, 'hour_to': 17})
            ]
        })

        cls.calendar_2 = cls.env['resource.calendar'].create({
            'name': 'Classic 20h/week',
            'hours_per_day': 4.0,
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '1', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '3', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 12}),
            ]
        })

        cls.global_leave = cls.env['resource.calendar.leaves'].create({
            'name': 'Global Time Off',
            'date_from': date(2022, 3, 7),
            'date_to': date(2022, 3, 7),
        })

        cls.calendar_leave = cls.env['resource.calendar.leaves'].create({
            'name': 'Global Time Off',
            'date_from': date(2022, 3, 8),
            'date_to': date(2022, 3, 8),
            'calendar_id': cls.calendar_1.id,
        })

    def test_leave_on_global_leave(self):
        with self.assertRaises(ValidationError):
            self.env['resource.calendar.leaves'].create({
                'name': 'Wrong Time Off',
                'date_from': date(2022, 3, 7),
                'date_to': date(2022, 3, 7),
                'calendar_id': self.calendar_1.id,
            })

        with self.assertRaises(ValidationError):
            self.env['resource.calendar.leaves'].create({
                'name': 'Wrong Time Off',
                'date_from': date(2022, 3, 7),
                'date_to': date(2022, 3, 7),
            })

    def test_leave_on_calendar_leave(self):
        self.env['resource.calendar.leaves'].create({
                'name': 'Correct Time Off',
                'date_from': date(2022, 3, 8),
                'date_to': date(2022, 3, 8),
                'calendar_id': self.calendar_2.id,
            })

        with self.assertRaises(ValidationError):
            self.env['resource.calendar.leaves'].create({
                'name': 'Wrong Time Off',
                'date_from': date(2022, 3, 8),
                'date_to': date(2022, 3, 8),
            })

        with self.assertRaises(ValidationError):
            self.env['resource.calendar.leaves'].create({
                'name': 'Wrong Time Off',
                'date_from': date(2022, 3, 8),
                'date_to': date(2022, 3, 8),
                'calendar_id': self.calendar_1.id,
            })

    def test_global_leave_working_schedule_without_company(self):
        """
        Check public holidays for a company apply to employees of this company
        when using a working schedule without a company.
        """
        calendar_no_company = self.env['resource.calendar'].create({
            'name': 'Schedule without company',
            'company_id': False,
        })
        self.employee_emp.resource_calendar_id = calendar_no_company

        self.env['resource.calendar.leaves'].create({
            'name': 'Public Holiday',
            'date_from': datetime(2024, 1, 3, 0, 0),
            'date_to': datetime(2024, 1, 3, 23, 59),
            'calendar_id': calendar_no_company.id,
            'company_id': self.employee_emp.company_id.id,
        })
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Paid Time Off',
            'code': 'Test Paid Time Off',
            'count_as': 'absence',
            'requires_allocation': False,
        })
        leave = self.env['hr.leave'].create({
            'name': 'Time Off',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': date(2024, 1, 2),
            'request_date_to': date(2024, 1, 4),
        })

        self.assertEqual(leave.number_of_days, 2, "Public holiday duration should not be included")

    def test_global_leave_number_of_days_with_new(self):
        """
            Check that leaves stored in memory (and not in the database)
            take into account global leaves.
        """
        global_leave = self.env['resource.calendar.leaves'].create({
            'name': 'Global Time Off',
            'date_from': datetime(2024, 1, 3, 6, 0, 0),
            'date_to': datetime(2024, 1, 3, 19, 0, 0),
            'calendar_id': self.calendar_1.id,
        })
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Paid Time Off',
            'code': 'Paid Time Off',
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        self.employee_emp.resource_calendar_id = self.calendar_1.id

        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Test new leave',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': global_leave.date_from,
            'request_date_to': global_leave.date_to,
        })
        self.assertEqual(leave.number_of_days, 0, 'It is a global leave')

        leave = self.env['hr.leave'].new({
            'name': 'Test new leave',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': global_leave.date_from,
            'request_date_to': global_leave.date_to,
        })
        self.assertEqual(leave.number_of_days, 0, 'It is a global leave')

        leave = self.env['hr.leave'].new({
            'name': 'Test new leave',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': global_leave.date_from - timedelta(days=1),
            'request_date_to': global_leave.date_to + timedelta(days=1),
        })
        self.assertEqual(leave.number_of_days, 2, 'There is a global leave')

    @freeze_time('2026-03-19')
    def test_load_public_holidays_opens_preview_wizard(self):
        self.company.country_id = self.env.ref('base.be')
        self.company.tz = 'Europe/Brussels'
        self.external_company.country_id = self.env.ref('base.in')
        self.external_company.tz = 'Asia/Kolkata'
        companies = self.company + self.external_company
        public_holidays_domain = [
            ('company_id', 'in', companies.ids),
            ('resource_id', '=', False),
            ('date_from', '>=', datetime(2025, 12, 31, 0, 0, 0)),
            ('date_to', '<=', datetime(2027, 1, 2, 0, 0, 0)),
        ]
        existing_public_holidays = self.env['resource.calendar.leaves'].search(public_holidays_domain)

        action = self.env['resource.calendar.leaves'].with_context(
            allowed_company_ids=companies.ids,
        ).load_public_holidays()

        self.assertEqual(action['res_model'], 'load.public.holiday.wizard')
        self.assertEqual(action['target'], 'new')

        wizard = self.env['load.public.holiday.wizard'].create({})
        self.assertEqual(wizard.year, 2026)
        self.assertTrue(wizard.line_ids.filtered(
            lambda line: line.company_id == self.company
            and line.start_date == date(2026, 1, 1)
            and line.name == "New Year's Day"
        ))
        self.assertTrue(wizard.line_ids.filtered(
            lambda line: line.company_id == self.external_company
            and line.start_date == date(2026, 1, 26)
            and line.name == "Republic Day"
        ))
        self.assertEqual(
            self.env['resource.calendar.leaves'].search(public_holidays_domain),
            existing_public_holidays,
        )

    def test_public_holidays_files(self):
        """ The public holidays are read in chronological order until the end of the loaded period: every
            shipped file must have the expected header, no BOM and its dates in ascending order """
        manifest = modules.get_manifest('hr_holidays')
        public_holidays_files = [path for path in manifest['other_files'] if path.startswith('data/public_holidays/')]
        self.assertTrue(public_holidays_files)
        for path in public_holidays_files:
            with self.subTest(path=path), file_open(f'hr_holidays/{path}', 'rb') as f:
                lines = f.read().decode().splitlines()
                self.assertIn(lines[0], ('year,date,holiday', 'year,date,holiday,observed'))
                dates = [line.split(',')[1] for line in lines[1:] if line]
                self.assertEqual(dates, sorted(dates))
                self.assertTrue(all(line.split(',')[0] == line.split(',')[1][:4] for line in lines[1:] if line))

    def test_public_holiday_wizard_add_creates_records_only_on_confirmation(self):
        self.company.country_id = self.env.ref('base.be')
        self.company.tz = 'Europe/Brussels'

        wizard_model = self.env['load.public.holiday.wizard'].with_context(
            allowed_company_ids=self.company.ids,
            params={'view_type': 'list'},
        )
        wizard = wizard_model.create({'year': 2026})

        wizard.line_ids.work_entry_type_id = self.env['hr.work.entry.type'].create({
            'name': 'Paid Time Off',
            'code': 'Paid Time Off',
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        expected_count = len(wizard.line_ids)
        public_holidays_domain = [
            ('company_id', '=', self.company.id),
            ('resource_id', '=', False),
            ('date_from', '>=', datetime(2025, 12, 31, 0, 0, 0)),
            ('date_to', '<=', datetime(2027, 1, 2, 0, 0, 0)),
        ]
        existing_public_holidays = self.env['resource.calendar.leaves'].search(public_holidays_domain)

        action = wizard.action_add_public_holidays()

        self.assertEqual(action['type'], 'ir.actions.client')
        public_holidays = self.env['resource.calendar.leaves'].search(public_holidays_domain)
        created_leaves = public_holidays - existing_public_holidays
        self.assertEqual(len(created_leaves), expected_count)
        self.assertTrue(created_leaves.filtered(lambda leave: leave.name == "New Year's Day"))

        second_wizard = wizard_model.create({'year': 2026})

        self.assertFalse(second_wizard.line_ids)
        self.assertIn('All public holidays for 2026 are already present', second_wizard.warning_message)

    @freeze_time('2026-03-19')
    def test_cron_public_holidays_are_unusual_days(self):
        """
        Test that public holidays generated by the cron cover the whole day,
        so they get greyed out in calendar view
        """
        self.company.country_id = self.env.ref('base.be')
        self.company.tz = 'Europe/Brussels'
        test_emp = self.env['hr.employee'].create({
            'name': 'Test Emp',
            'company_id': self.company.id,
            'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1),
            'resource_calendar_id': self.calendar_1.id,
        })

        # the cron is skipped during tests
        with patch.dict(config._runtime_options, {'test_enable': False}), \
                patch.object(modules.module, 'current_test', False):
            self.env['resource.calendar.leaves'].with_context(
                allowed_company_ids=self.company.ids,
            )._cron_generate_public_holidays()

        unusual_days = self.env['hr.leave'].with_context(employee_id=test_emp.id).get_unusual_days(
            '2026-04-06 00:00:00', '2026-04-07 00:00:00')
        self.assertEqual(unusual_days, {
            '2026-04-06': True,  # Easter Monday
            '2026-04-07': False,
        })

    @freeze_time('2026-03-19')
    def test_company_creation_generates_its_public_holidays_only(self):
        self.company.country_id = self.env.ref('base.be')
        public_holidays_domain = [('resource_id', '=', False), ('company_id', 'in', self.company.ids)]
        existing_public_holidays = self.env['resource.calendar.leaves'].search(public_holidays_domain)
        with patch.dict(config._runtime_options, {'test_enable': False}), \
                patch.object(modules.module, 'current_test', False):
            new_company = self.env['res.company'].with_context(install_mode=True).create({
                'name': 'New Company',
                'country_id': self.env.ref('base.fr').id,
            })
        self.assertEqual(
            self.env['resource.calendar.leaves'].search(public_holidays_domain), existing_public_holidays,
        )
        new_company_holidays = self.env['resource.calendar.leaves'].search([
            ('resource_id', '=', False),
            ('company_id', '=', new_company.id),
        ])
        self.assertIn("New Year's Day", new_company_holidays.mapped('name'))

    @freeze_time('2024-12-01')
    def test_global_leave_keeps_employee_resource_leave(self):
        """
            When a global leave is created, and it happens during a leave period of an employee,
            if the employee's leave is not fully covered by the global leave, the employee's leave
            should still have resource leaves linked to it.
        """
        employee = self.employee_emp
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Paid Time Off',
            'code': 'Paid Time Off',
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
            'leave_validation_type': 'both',
        })
        self.env['hr.leave.allocation'].create({
            'name': '20 days allocation',
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': 20,
            'employee_id': employee.id,
            'state': 'confirm',
            'date_from': date(2024, 12, 1),
            'date_to': date(2024, 12, 30),
        })

        partially_covered_leave = self.env['hr.leave'].create({
            'name': 'Holiday 1 week',
            'employee_id': employee.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': datetime(2024, 12, 3, 7, 0),
            'request_date_to': datetime(2024, 12, 5, 18, 0),
        })

        global_leave = self.env['resource.calendar.leaves'].with_user(self.env.user).create({
            'name': 'Public holiday',
            'date_from': "2024-12-04 06:00:00",
            'date_to': "2024-12-04 23:00:00",
            'calendar_id': self.calendar_1.id,
        })

        # retrieve resource leaves linked to the employee's leave
        resource_leaves = self.env['resource.calendar.leaves'].search([
            ('holiday_id', '=', partially_covered_leave.id)
        ])
        self.assertTrue(resource_leaves, 'Resource leaves linked to the employee leave should exist.')

    @freeze_time('2025-05-11')
    def test_employee_leave_with_global_leave(self):
        """
            When an employee's leave is created, if there are any public holidays within the leave period,
            the number of leave days is reduced accordingly.
            eg,.
            ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
            | Leave Requested  |  Leave State  | Public Holiday days  |  # days leave remains |
            |---------------------------------------------------------------------------------|
            |       5 Days     |    confirm    |        1 Days        |         4 Days        |
            |---------------------------------------------------------------------------------|
            |       4 Days     |   validate1   |        1 Days        |         3 Days        |
            |---------------------------------------------------------------------------------|
            |       3 Days     |    validate   |        1 Days        |         2 Days        |
            ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

        """
        user_david = mail_new_test_user(self.env, login='david', groups='base.group_user,hr_holidays.group_hr_holidays_employee')
        user_timeoff_officer_david = mail_new_test_user(self.env, login='timeoff_officer', groups='base.group_user,hr_holidays.group_hr_holidays_employee')

        employee_david = self.env['hr.employee'].create({
            'name': 'David Employee',
            'user_id': user_david.id,
            'leave_manager_id': user_timeoff_officer_david.id,
            'parent_id': self.employee_hruser.id,
            'department_id': self.rd_dept.id,
            'resource_calendar_id': self.calendar_1.id,
        })
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Sick Time Off',
            'code': 'Sick Time Off',
            'count_as': 'absence',
            'requires_allocation': False,
            'leave_validation_type': 'both',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        employee_leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Holiday 5 days',
            'employee_id': employee_david.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': datetime(2025, 5, 12),
            'request_date_to': datetime(2025, 5, 16),
        })

        self.env['resource.calendar.leaves'].with_user(self.user_hrmanager).create({
            'name': 'Public holiday day 1',
            'date_from': datetime(2025, 5, 13),
            'date_to': datetime(2025, 5, 13, 23, 59),
            'calendar_id': employee_david.resource_calendar_id.id,
        })

        self.assertEqual(employee_leave.number_of_days, 4, 'Leave duration should be reduced because of public holiday day 1')

        employee_leave.with_user(user_timeoff_officer_david).action_approve()
        self.env['resource.calendar.leaves'].with_user(self.user_hrmanager).create({
            'name': 'Public holiday day 2',
            'date_from': datetime(2025, 5, 14),
            'date_to': datetime(2025, 5, 14, 23, 59),
            'calendar_id': employee_david.resource_calendar_id.id,
        })
        self.assertEqual(employee_leave.number_of_days, 3, 'Leave duration should be reduced because of public holiday day 2')

        employee_leave.with_user(self.user_hruser).action_approve()
        self.env['resource.calendar.leaves'].with_user(self.user_hrmanager).create({
            'name': 'Public holiday day 3',
            'date_from': datetime(2025, 5, 15),
            'date_to': datetime(2025, 5, 15, 23, 59),
            'calendar_id': employee_david.resource_calendar_id.id,
        })
        self.assertEqual(employee_leave.number_of_days, 2, 'Leave duration should be reduced because of public holiday day 3')

    def test_get_unusual_days_for_leaves(self):
        """
        Test that get_unusual_days return True
        for out of contract days so they get greyed out in calendar view
        """
        test_emp = self.env['hr.employee'].create({
            'name': 'Test Emp',
            'date_version': date(2026, 1, 8),
            'contract_date_start': date(2026, 1, 8),
            'contract_date_end': date(2026, 1, 13),
            'resource_calendar_id': self.calendar_1.id,
        })
        test_emp.create_version({
            'date_version': date(2026, 1, 16),
            'contract_date_start': date(2026, 1, 16),
            'contract_date_end': date(2026, 1, 21),
            'resource_calendar_id': self.calendar_1.id,
        })
        start = '2026-01-05 00:00:00'
        end = '2026-01-24 00:00:00'

        unusual_days = self.env['hr.leave'].with_context(employee_id=test_emp.id).get_unusual_days(start, end)
        expected = {  # starting Monday
            '2026-01-05': True,  # No contract
            '2026-01-06': True,  # No contract
            '2026-01-07': True,  # No contract
            '2026-01-08': False,
            '2026-01-09': False,
            '2026-01-10': True,  # Weekend
            '2026-01-11': True,  # Weekend
            '2026-01-12': False,
            '2026-01-13': False,
            '2026-01-14': True,  # No contract
            '2026-01-15': True,  # No contract
            '2026-01-16': False,
            '2026-01-17': True,  # Weekend
            '2026-01-18': True,  # Weekend
            '2026-01-19': False,
            '2026-01-20': False,
            '2026-01-21': False,
            '2026-01-22': True,  # No contract
            '2026-01-23': True,  # No contract
            '2026-01-24': True,  # No contract
        }
        self.assertDictEqual(unusual_days, expected)

    def test_multi_day_public_holidays_for_flexible_schedule(self):
        """
        Test that _get_unusual_days return correct value for
        multi-day holidays in flexible schedules
        """

        flex_calendar = self.env['resource.calendar'].create({
            'name': 'Flexible Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 40.0,
            'hours_per_day': 8,
        })
        flex_resource = self.env['resource.resource'].create({
            'name': 'Flexible',
            'calendar_id': flex_calendar.id,
            'tz': 'UTC',
        })

        # tuesday to thursday
        self.env['resource.calendar.leaves'].create({
            'name': '3 day holiday', 'calendar_id': False,
            'date_from': datetime(2024, 3, 5), 'date_to': datetime(2024, 3, 7, 23, 59, 59)
        })

        # monday to saturday
        start = datetime(2024, 3, 4)
        end = datetime(2024, 3, 10)

        flex_days = self.env['resource.calendar']._get_unusual_days(start, end, resource=flex_resource)

        expected = {
            '2024-03-04': False,
            '2024-03-05': True,
            '2024-03-06': True,
            '2024-03-07': True,
            '2024-03-08': False,
            '2024-03-09': False,
            '2024-03-10': False,
        }
        for day, value in expected.items():
            self.assertEqual(flex_days.get(day), value, f"Day {day} should be {'unusual' if value else 'normal'}")

    def test_public_holidays_for_consecutive_allocations(self):
        employee = self.employee_emp
        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Paid Time Off',
            'code': 'Paid Time Off',
            'count_as': 'absence',
            'requires_allocation': 'yes',
        })
        self.env['hr.leave.allocation'].create([
            {
                'name': '2025 allocation',
                'work_entry_type_id': work_entry_type.id,
                'number_of_days': 20,
                'employee_id': employee.id,
                'state': 'confirm',
                'date_from': date(2025, 1, 1),
                'date_to': date(2025, 12, 31),
            },
            {
                'name': '2026 allocation',
                'work_entry_type_id': work_entry_type.id,
                'number_of_days': 20,
                'employee_id': employee.id,
                'state': 'confirm',
                'date_from': date(2026, 1, 1),
                'date_to': date(2026, 12, 31),
            }
        ])

        leave = self.env['hr.leave'].create({
            'name': 'Holiday 1 week',
            'employee_id': employee.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': datetime(2025, 12, 8, 7, 0),
            'request_date_to': datetime(2026, 1, 3, 18, 0),
        })
        leave.action_approve()

        self.assertEqual(leave.number_of_days, 20, "Number of days should be 20")

        public_holiday = self.env['resource.calendar.leaves'].create({
            'name': 'Global Time Off',
            'date_from': datetime(2025, 12, 31, 23, 0, 0),
            'date_to': datetime(2026, 1, 1, 22, 59, 59),
        })

        self.assertTrue(public_holiday)
        self.assertEqual(leave.number_of_days, 19, "Number of days should be 19 as one day has been granted back to the"
                                                   "the employee for the public holiday")

    def test_public_holiday_wizard_partially_existing_holidays_info_message(self):
        """
        Verify that:
        1. Loading all public holidays initially displays no info message.
        2. Deleting a subset of public holidays and reopening the wizard for the same year
           displays an info message indicating that some holidays are already present.
        """
        self.company.country_id = self.env.ref('base.be')
        self.company.tz = 'Europe/Brussels'

        wizard_model = self.env['load.public.holiday.wizard'].with_context(allowed_company_ids=self.company.ids)

        public_holidays_domain = [
            ('company_id', '=', self.company.id),
            ('resource_id', '=', False),
            ('date_from', '>=', datetime(2025, 12, 31, 0, 0, 0)),
            ('date_to', '<=', datetime(2027, 1, 2, 0, 0, 0)),
        ]

        # no public holidays present in the system
        existing_holidays = self.env['resource.calendar.leaves'].search(public_holidays_domain)
        self.assertFalse(len(existing_holidays) > 1)

        # loading all the public holidays
        wizard_initial = wizard_model.create({'year': 2026})
        self.assertFalse(wizard_initial.info_message, "No info message should be present prior to initial creation.")
        wizard_initial.action_add_public_holidays()

        created_holidays = self.env['resource.calendar.leaves'].search(public_holidays_domain)
        self.assertTrue(len(created_holidays) > 1, "Multiple public holidays should be created for 2026.")

        # remove one holiday and re-try
        created_holidays[0].unlink()
        wizard_partial = wizard_model.create({'year': 2026})

        self.assertTrue(wizard_partial.info_message, "An info message should appear when public holidays are partially present.")

    def _nz_public_holidays(self, year, calendars):
        """ Load the NZ public holidays of ``year`` for ``self.external_company`` with only
        ``calendars`` as working schedules, return the created holidays as a set of
        ``(name, date, calendar)`` """
        # The schedules other modules add must not split the holidays
        self.env['resource.calendar'].search([
            ('company_id', 'in', [self.external_company.id, False]),
            ('id', 'not in', calendars.ids),
        ]).active = False
        self.external_company.country_id = self.env.ref('base.nz')
        self.external_company.tz = 'Pacific/Auckland'
        # through the form, as the client does not save the readonly fields of the lines by default
        with Form(self.env['load.public.holiday.wizard'].with_context(
            allowed_company_ids=self.external_company.ids,
        )) as wizard_form:
            wizard_form.year = year
        wizard_form.record.action_add_public_holidays()
        holidays = self.env['resource.calendar.leaves'].search([
            ('company_id', '=', self.external_company.id),
            ('resource_id', '=', False),
            ('date_from', '>=', datetime(year - 1, 12, 31)),
            ('date_to', '<=', datetime(year + 1, 1, 1)),
        ])
        nz_tz = ZoneInfo('Pacific/Auckland')
        return {
            (holiday.name, holiday.date_from.replace(tzinfo=UTC).astimezone(nz_tz).date(), holiday.calendar_id)
            for holiday in holidays
        }

    def test_nz_public_holidays_monday_to_friday(self):
        """ With only Monday to Friday schedules, a holiday falling on a weekend moves to the
        following Monday or Tuesday for the whole company """
        no_calendar = self.env['resource.calendar']
        holidays = self._nz_public_holidays(2027, self.external_company.resource_calendar_id)
        self.assertEqual(holidays, {
            ("New Year's Day", date(2027, 1, 1), no_calendar),
            ("Day after New Year's Day", date(2027, 1, 4), no_calendar),
            ("Waitangi Day", date(2027, 2, 8), no_calendar),
            ("Good Friday", date(2027, 3, 26), no_calendar),
            ("Easter Monday", date(2027, 3, 29), no_calendar),
            ("ANZAC Day", date(2027, 4, 26), no_calendar),
            ("King's Birthday", date(2027, 6, 7), no_calendar),
            ("Matariki", date(2027, 6, 25), no_calendar),
            ("Labour Day", date(2027, 10, 25), no_calendar),
            ("Christmas Day", date(2027, 12, 27), no_calendar),
            ("Boxing Day", date(2027, 12, 28), no_calendar),
        })

    def test_nz_public_holidays_weekend_schedule(self):
        """ A holiday falling on a day worked by a schedule stays on that day for it, and moves
        to the following Monday or Tuesday for the schedules not working that day """
        tuesday_to_saturday = self.env['resource.calendar'].create({
            'name': 'Tuesday to Saturday',
            'company_id': self.external_company.id,
            'attendance_ids': [
                (0, 0, {'dayofweek': weekday, 'hour_from': hour, 'hour_to': hour + 4})
                for weekday in ['1', '2', '3', '4', '5']
                for hour in [8, 13]
            ],
        })
        monday_to_friday = self.external_company.resource_calendar_id
        no_calendar = self.env['resource.calendar']

        holidays = self._nz_public_holidays(2027, monday_to_friday | tuesday_to_saturday)
        expected = {
            ("New Year's Day", date(2027, 1, 1), no_calendar),
            ("Good Friday", date(2027, 3, 26), no_calendar),
            ("Easter Monday", date(2027, 3, 29), no_calendar),
            # Sunday is not worked by any schedule
            ("ANZAC Day", date(2027, 4, 26), no_calendar),
            ("King's Birthday", date(2027, 6, 7), no_calendar),
            ("Matariki", date(2027, 6, 25), no_calendar),
            ("Labour Day", date(2027, 10, 25), no_calendar),
            # Christmas Day on Saturday and Boxing Day on Sunday: Boxing Day moves to Tuesday for
            # both schedules, even when Christmas Day is kept on Saturday
            ("Boxing Day", date(2027, 12, 28), no_calendar),
            # Saturdays
            ("Day after New Year's Day", date(2027, 1, 2), tuesday_to_saturday),
            ("Waitangi Day", date(2027, 2, 6), tuesday_to_saturday),
            ("Christmas Day", date(2027, 12, 25), tuesday_to_saturday),
            ("Day after New Year's Day", date(2027, 1, 4), monday_to_friday),
            ("Waitangi Day", date(2027, 2, 8), monday_to_friday),
            ("Christmas Day", date(2027, 12, 27), monday_to_friday),
        }
        self.assertEqual(holidays, expected)
