# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime, timedelta
from unittest.mock import patch

from odoo import modules
from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.exceptions import ValidationError
from freezegun import freeze_time

from odoo.tests import tagged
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
