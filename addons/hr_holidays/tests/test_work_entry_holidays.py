# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, date
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from odoo import SUPERUSER_ID
from odoo.exceptions import ValidationError
from odoo.tests.common import tagged
from odoo.fields import Command, Date
from odoo.addons.hr_work_entry.tests.common import TestWorkEntryBase
from odoo.addons.hr_holidays.tests.common import TestHolidayContract
from odoo.addons.mail.tests.common import mail_new_test_user


@tagged('work_entry')
@tagged('at_install', '-post_install')  # LEGACY at_install
class TestWorkEntryHolidays(TestWorkEntryBase, TestHolidayContract):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tz = ZoneInfo(cls.richard_emp.tz)
        cls.start = datetime(2015, 11, 1, 1, 0, 0)
        cls.end = datetime(2015, 11, 30, 23, 59, 59)
        cls.resource_calendar_id = cls.env['resource.calendar'].create({'name': 'Zboub'})
        cls.richard_emp.create_version({
            'date_version': cls.start.date() - relativedelta(days=5),
            'contract_date_start': cls.start.date() - relativedelta(days=5),
            'contract_date_end': Date.to_date('2017-12-31'),
            'name': 'dodo',
            'resource_calendar_id': cls.resource_calendar_id.id,
            'wage': 1000,
        })

        cls.work_entry_type = cls.env['hr.work.entry.type'].create({
            'name': 'Extra attendance',
            'code': 'WORKTEST201',
            'count_as': 'working_time',
            'requires_allocation': False,
        })

        cls.work_entry_type_remote = cls.env['hr.work.entry.type'].create({
            'name': 'Remote Work',
            'code': 'WORKTEST100',
            'count_as': 'working_time',
            'requires_allocation': False,
            'allow_request_on_top': True,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        cls.half_day_work_entry_type = cls.env['hr.work.entry.type'].create({
            'name': 'Half-Day Leaves',
            'code': 'Half-Day Leaves',
            'count_as': 'absence',
            'request_unit': 'half_day',
            'requires_allocation': False,
        })

        cls.hours_work_entry_type = cls.env['hr.work.entry.type'].create({
            'name': 'Hours Leaves',
            'code': 'Hours Leaves',
            'count_as': 'absence',
            'request_unit': 'hour',
            'requires_allocation': False,
        })

        cls.external_company = cls.env['res.company'].create({'name': 'External Test company'})
        cls.external_user_employee = mail_new_test_user(cls.env, login='external', password='external', groups='base.group_user')
        cls.employee_external = cls.env['hr.employee'].create({
            'name': 'external Employee',
            'user_id': cls.external_user_employee.id,
            'company_id': cls.external_company.id,
            'date_version': cls.start.date() - relativedelta(days=5),
            'contract_date_start': cls.start.date() - relativedelta(days=5),
        })
        cls.duration_based_calendar = cls.env["resource.calendar"].create({
            "name": "Duration based",
            "attendance_ids": [
                Command.clear(),
                *[Command.create({'duration_hours': 8, "dayofweek": str(i)}) for i in range(7)],
            ],
        })
        cls.mixed_duration_and_fixed_calendar = cls.env["resource.calendar"].create({
            "name": "Mixed Duration and Fixed",
            "attendance_ids": [
                Command.clear(),
                Command.create({"duration_hours": 8, "dayofweek": "0"}),
                Command.create({"duration_hours": 8, "dayofweek": "1"}),
                Command.create({"hour_from": 8, "hour_to": 11, "dayofweek": "2"}),
                Command.create({"hour_from": 13, "hour_to": 18, "dayofweek": "2"}),
            ],
        })

    def test_time_week_leave_work_entry(self):
        # /!\ this is a week day => it exists an calendar attendance at this time
        self.work_entry_type.request_unit = 'hour'
        self.work_entry_type.unit_of_measure = 'hour'
        self.env['hr.leave'].create({
            'name': '1leave',
            'employee_id': self.richard_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': date(2015, 11, 2),
            'request_date_to': date(2015, 11, 2),
            'request_hour_from': 11,
            'request_hour_to': 17,
        })

        work_entries_vals = self.richard_emp.generate_work_entries(self.start.date(), self.end.date())
        leave_work_entries = [vals for vals in work_entries_vals if vals['work_entry_type_id'] == self.work_entry_type]
        sum_hours = sum(vals['duration'] for vals in leave_work_entries)

        self.assertEqual(sum_hours, 6.0, "It should equal the number of hours richard should have worked")

    def test_work_entries_generation_if_parent_leave_zero_hours(self):
        # Test case: The employee has a parental leave at 0 hours per week
        # The employee has a leave during that period

        calendar = self.env['resource.calendar'].create({
            'name': 'Parental 0h',
            'attendance_ids': False,
        })

        employee = self.env['hr.employee'].create({
            'name': 'My employee',
            'contract_date_start': self.start.date() - relativedelta(years=1),
            'contract_date_end': False,
            'resource_calendar_id': calendar.id,
            'wage': 1000,
        })

        work_entry_type = self.env['hr.work.entry.type'].create({
            'name': 'Sick',
            'code': 'Sick',
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
            'leave_validation_type': 'both',
            'requires_allocation': False,
            'count_as': 'absence',
        })

        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': "Sick 1 that doesn't make sense, but it's the prod so YOLO",
            'employee_id': employee.id,
            'work_entry_type_id': work_entry_type.id,
            'request_date_from': date(2020, 9, 4),
            'request_date_to': date(2020, 9, 4),
        })

        # TODO I don't know what this test is supposed to test, but I feel that
        # in any case it should raise a Validation Error, as it's trying to
        # validate a leave in a period the employee is not supposed to work.
        with self.assertRaises(ValidationError):
            leave.action_approve()

        work_entries = employee.version_id.generate_work_entries(date(2020, 7, 1), date(2020, 9, 30))

        self.assertEqual(len(work_entries), 0)

    def test_work_entries_leave_if_leave_conflict_with_public_holiday(self):
        date_from = datetime(2023, 2, 1, 0, 0, 0)
        date_to = datetime(2023, 2, 28, 23, 59, 59)
        work_entry_type_holiday = self.env['hr.work.entry.type'].create({
            'name': 'Public Holiday',
            'count_as': 'absence',
            'code': 'LEAVETEST500'
        })
        self.env['resource.calendar.leaves'].create({
            'name': 'Public Holiday',
            'date_from': datetime(2023, 2, 6, 0, 0, 0),
            'date_to': datetime(2023, 2, 7, 23, 59, 59),
            'calendar_id': self.richard_emp.resource_calendar_id.id,
            'work_entry_type_id': work_entry_type_holiday.id,
        })
        leave = self.env['hr.leave'].create({
            'name': 'AL',
            'employee_id': self.richard_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': date(2023, 2, 3),
            'request_date_to': date(2023, 2, 9),
        })

        work_entries_vals = self.richard_emp.generate_work_entries(date_from, date_to)
        leave_work_entries = [vals for vals in work_entries_vals if vals['work_entry_type_id'] == self.work_entry_type]
        self.assertEqual(leave_work_entries[0]['leave_ids'], leave, "Leave work entry should have leave_ids value")

        public_holiday_work_entry = [vals for vals in work_entries_vals if vals['work_entry_type_id'] == work_entry_type_holiday]
        self.assertFalse(public_holiday_work_entry[0].get('leave_ids'), "Public holiday work entry should not have leave_ids")

    def test_work_entries_overlap_work_leaves(self):
        self.env['hr.leave'].create({
            'name': 'remote1',
            'employee_id': self.richard_emp.id,
            'work_entry_type_id': self.work_entry_type_remote.id,
            'request_date_from': date(2015, 11, 2),  # Monday
            'request_date_to': date(2015, 11, 6),
        })

        self.work_entry_type.request_unit = 'hour'
        self.work_entry_type.unit_of_measure = 'hour'
        self.work_entry_type.count_as = 'absence'
        self.env['hr.leave'].create({
            'name': '1leave',
            'employee_id': self.richard_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': date(2015, 11, 3),
            'request_date_to': date(2015, 11, 3),
            'request_hour_from': 11,
            'request_hour_to': 17,
        })

        work_entries_vals = self.richard_emp.generate_work_entries(self.start.date(), self.end.date())
        remote_work_entry = [vals for vals in work_entries_vals if vals['work_entry_type_id'] == self.work_entry_type_remote]
        leave_work_entry = [vals for vals in work_entries_vals if vals['work_entry_type_id'] == self.work_entry_type]
        self.assertEqual(len(remote_work_entry), 5, "There should be five remote work entries")
        self.assertEqual(len(leave_work_entry), 1, "There should be one leave work entry")
        sum_remote_hours = sum(vals['duration'] for vals in remote_work_entry)
        sum_leave_hours = sum(vals['duration'] for vals in leave_work_entry)
        self.assertEqual(sum_remote_hours, 35, "It should equal the number of hours richard worked in remote")  # 5 days * 8 hours - 5 hours for leave
        self.assertEqual(sum_leave_hours, 5.0, "It should equal the number of hours richard was on leave")

    def test_generate_multi_overlap_preserves_leave_work_entries(self):
        training_type, training_on_top_type = self.env['hr.work.entry.type'].create([{
            'name': 'Training',
            'code': 'TRAININGTESTTOP' if allow_on_top else 'TRAININGTEST100',
            'count_as': 'working_time',
            'requires_allocation': False,
            'leave_validation_type': 'no_validation',
            'allow_request_on_top': allow_on_top,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        } for allow_on_top in (False, True)])
        self.work_entry_type.count_as = 'absence'
        self.work_entry_type.allow_request_on_top = False
        self.work_entry_type_remote.leave_validation_type = 'no_validation'
        leave_type, remote_type = self.work_entry_type, self.work_entry_type_remote
        scenarios = [
            (date(2015, 11, 2), leave_type, training_type,
             [leave_type, leave_type, training_type, training_type, leave_type]),
            (date(2015, 11, 9), leave_type, remote_type, [leave_type] * 5),
            (date(2015, 11, 16), remote_type, training_type,
             [remote_type, remote_type, training_type, training_type, remote_type]),
            (date(2015, 11, 23), remote_type, training_on_top_type,
             [remote_type, remote_type, training_on_top_type, training_on_top_type, remote_type]),
        ]
        for monday, existing_type, wizard_type, expected_types in scenarios:
            with self.subTest(existing_type=existing_type, wizard_type=wizard_type):
                friday = monday + relativedelta(days=4)
                existing_leave = self.env['hr.leave'].create({
                    'name': 'Existing Time Off',
                    'employee_id': self.richard_emp.id,
                    'work_entry_type_id': existing_type.id,
                    'request_date_from': monday,
                    'request_date_to': friday,
                })
                if existing_leave.state != 'validate':
                    existing_leave.action_approve()
                self.env['hr.leave.generate.multi.wizard'].create({
                    'name': 'Generated Time Off',
                    'company_id': self.env.company.id,
                    'employee_ids': [(6, 0, self.richard_emp.ids)],
                    'work_entry_type_id': wizard_type.id,
                    'date_from': monday + relativedelta(days=2),
                    'date_to': monday + relativedelta(days=3),
                }).action_generate_time_off()

                leaves = self.env['hr.leave'].search([
                    ('employee_id', '=', self.richard_emp.id),
                    ('request_date_from', '<=', friday),
                    ('request_date_to', '>=', monday),
                    ('state', '=', 'validate'),
                ])
                should_split = not (existing_type.allow_request_on_top or wizard_type.allow_request_on_top)
                self.assertEqual(len(leaves), 3 if should_split else 2)
                generated_leave = leaves.filtered(lambda leave: leave.name == 'Generated Time Off')
                self.assertEqual(len(generated_leave), 1)
                self.assertEqual(generated_leave.number_of_hours, 16)
                self.assertEqual(existing_leave.request_date_to, monday + relativedelta(days=1) if should_split else friday)
                for leave in leaves:
                    resource_leave = self.env['resource.calendar.leaves'].search([('holiday_id', '=', leave.id)])
                    self.assertEqual(len(resource_leave), 1)
                    self.assertEqual(resource_leave.date_from, leave.date_from)
                    self.assertEqual(resource_leave.date_to, leave.date_to)

                for _ in range(2):
                    values = self.richard_emp.generate_work_entries(monday, friday)
                    self.assertEqual(len(values), 5)
                    self.assertEqual(
                        {vals['date']: vals['work_entry_type_id'] for vals in values},
                        {monday + relativedelta(days=i): entry_type for i, entry_type in enumerate(expected_types)},
                    )
                    self.assertTrue(all(vals['duration'] == 8 for vals in values))
                    linked_leaves = self.env['hr.leave'].union(vals.get('leave_ids', self.env['hr.leave']) for vals in values)
                    contributing_leaves = leaves.filtered(lambda leave: leave.work_entry_type_id in expected_types)
                    self.assertCountEqual(linked_leaves, contributing_leaves)

    def test_work_entries_overlap_half_day_leaves(self):
        """Test that half-day leaves correctly split work entries across multiple days.
        When a half-day leave spans two days (AM on day 1, AM on day 2), verify that:
        - The full-day work entry on day 1 is completely replaced by a leave entry
        - The full-day work entry on day 2 is split into a leave entry and attendance entry
        - All durations are correctly calculated (8h full day, 4h half day)
        """
        work_entries_vals = self.richard_emp.version_id._generate_work_entries(datetime(2025, 11, 1), datetime(2025, 11, 30))
        work_entries_vals = [
            vals for vals in work_entries_vals
            if vals['employee_id'] == self.richard_emp
            and vals['date'] >= date(2025, 11, 27)
            and vals['date'] <= date(2025, 11, 28)
        ]

        self.assertEqual(2, len(work_entries_vals))
        self.assertTrue(all(vals['duration'] == 8.0 for vals in work_entries_vals))
        attendance_work_entry_type_id = work_entries_vals[0]['work_entry_type_id']
        self.env['hr.leave'].create({
            'name': 'Half-Day Leave',
            'employee_id': self.richard_emp.id,
            'request_date_from': date(2025, 11, 27),
            'request_date_from_period': 'am',
            'request_date_to': date(2025, 11, 28),
            'request_date_to_period': 'am',
            'work_entry_type_id': self.half_day_work_entry_type.id,
        })
        work_entries_vals = self.richard_emp.version_id._generate_work_entries(datetime(2025, 11, 1), datetime(2025, 11, 30))
        work_entries_vals = [
            vals for vals in work_entries_vals
            if vals['employee_id'] == self.richard_emp
            and vals['date'] >= date(2025, 11, 27)
            and vals['date'] <= date(2025, 11, 28)
        ]
        self.assertEqual(3, len(work_entries_vals))
        attendance_work_entry = [vals for vals in work_entries_vals if vals['work_entry_type_id'] == attendance_work_entry_type_id]
        self.assertEqual(1, len(attendance_work_entry))
        self.assertEqual(4.0, attendance_work_entry[0]['duration'])
        self.assertEqual(date(2025, 11, 28), attendance_work_entry[0]['date'], "The 27/11 work entry should be replaced")

        leave_work_entries = [vals for vals in work_entries_vals if vals['work_entry_type_id'] != attendance_work_entry_type_id]
        self.assertEqual(2, len(leave_work_entries))
        self.assertTrue(all(vals['work_entry_type_id'] in [self.work_entry_type_leave, self.half_day_work_entry_type] for vals in leave_work_entries))
        self.assertEqual(8.0, next(vals for vals in leave_work_entries if vals['date'] == date(2025, 11, 27))['duration'])
        self.assertEqual(4.0, next(vals for vals in leave_work_entries if vals['date'] == date(2025, 11, 28))['duration'])

    def test_work_entries_duration_based_leave_across_multiple_days(self):
        """
        Verify work entry generation for a multi-day hour-based leave on a duration-based calendar.

        A leave from Monday 18:00 to Wednesday 03:00 should generate:
        - a 6h leave work entry on Monday,
        - an 8h leave work entry on Tuesday,
        - a 3h leave work entry on Wednesday.
        """
        employee = self.env['hr.employee'].create({
            'name': 'Duration Based Employee',
            'wage': 5000.0,
            'date_version': Date.to_date('2018-01-01'),
            'contract_date_start': Date.to_date('2018-01-01'),
            'contract_date_end': Date.today() + relativedelta(years=2),
            'resource_calendar_id': self.duration_based_calendar.id,
        })

        leave = self.env['hr.leave'].create({
            'name': 'Multi-day Leave',
            'employee_id': employee.id,
            'work_entry_type_id': self.hours_work_entry_type.id,
            'request_date_from': date(2025, 11, 3),  # Monday, 18:00
            'request_hour_from': 18,
            'request_date_to': date(2025, 11, 5),  # Wednesday, 03:00
            'request_hour_to': 3,
        })
        self.assertAlmostEqual(leave.number_of_hours, 17)
        leave.action_approve()

        work_entries_vals = employee.version_id._generate_work_entries(datetime(2025, 11, 1), datetime(2025, 11, 30))

        leave_work_entries = {
            vals['date']: vals for vals in work_entries_vals
            if vals['employee_id'] == employee and vals['work_entry_type_id'] == self.hours_work_entry_type
        }
        self.assertAlmostEqual(6.0, leave_work_entries[date(2025, 11, 3)]['duration'])
        self.assertAlmostEqual(8.0, leave_work_entries[date(2025, 11, 4)]['duration'])
        self.assertAlmostEqual(3.0, leave_work_entries[date(2025, 11, 5)]['duration'])

    def test_work_entries_duration_based_leave_across_multiple_days_mixed_calendar(self):
        """
        Verify work entry generation for a multi-day hour-based leave on a mixed calendar.

        A leave from Monday 18:00 to Wednesday 15:00 should generate:
        - a 6h leave work entry on Monday,
        - an 8h leave work entry on Tuesday,
        - a 5h leave work entry on Wednesday.
        """
        employee = self.env['hr.employee'].create({
            'name': 'Mixed Calendar Employee',
            'wage': 5000.0,
            'date_version': Date.to_date('2018-01-01'),
            'contract_date_start': Date.to_date('2018-01-01'),
            'contract_date_end': Date.today() + relativedelta(years=2),
            'resource_calendar_id': self.mixed_duration_and_fixed_calendar.id,
        })

        leave = self.env['hr.leave'].create({
            'name': 'Multi-day Leave',
            'employee_id': employee.id,
            'work_entry_type_id': self.hours_work_entry_type.id,
            'request_date_from': date(2025, 11, 3),  # Monday, 18:00
            'request_hour_from': 18,
            'request_date_to': date(2025, 11, 5),  # Wednesday, 15:00
            'request_hour_to': 15,
        })
        self.assertAlmostEqual(leave.number_of_hours, 19)
        leave.action_approve()

        work_entries_vals = employee.version_id._generate_work_entries(datetime(2025, 11, 1), datetime(2025, 11, 30))
        leave_work_entries = {
            vals['date']: vals for vals in work_entries_vals
            if vals['employee_id'] == employee and vals['work_entry_type_id'] == self.hours_work_entry_type
        }
        self.assertAlmostEqual(6.0, leave_work_entries[date(2025, 11, 3)]['duration'])
        self.assertEqual(8.0, leave_work_entries[date(2025, 11, 4)]['duration'])
        self.assertEqual(5.0, leave_work_entries[date(2025, 11, 5)]['duration'])

    def test_work_entries_overlap_half_day_leaves_duration_based(self):
        """
        Verify work entry generation for overlapping half-day leaves on a duration-based calendar.

        A leave from Thursday AM to Friday AM should generate:
        - a full-day leave work entry on Thursday (8h),
        - a half-day leave work entry on Friday morning (4h),
        - a half-day attendance work entry on Friday afternoon (4h).
        """
        employee = self.env['hr.employee'].create({
            'name': 'Duration Based Employee',
            'wage': 5000.0,
            'date_version': Date.to_date('2018-01-01'),
            'resource_calendar_id': self.duration_based_calendar.id,
        })

        leave = self.env['hr.leave'].create({
            'name': 'Half-Day Leave',
            'employee_id': employee.id,
            'request_date_from': date(2025, 11, 27),
            'request_date_from_period': 'am',
            'request_date_to': date(2025, 11, 28),
            'request_date_to_period': 'am',
            'work_entry_type_id': self.half_day_work_entry_type.id,
        })
        leave.action_approve()

        work_entries_vals = employee.version_id._generate_work_entries(datetime(2025, 11, 1), datetime(2025, 11, 30))
        work_entries_vals = [
            vals for vals in work_entries_vals
            if vals['employee_id'] == employee
            and vals['date'] >= date(2025, 11, 27)
            and vals['date'] <= date(2025, 11, 28)
        ]

        leave_work_entries = {vals['date']: vals for vals in work_entries_vals if vals['work_entry_type_id'] == self.half_day_work_entry_type}
        self.assertEqual(2, len(leave_work_entries))
        self.assertEqual(8.0, leave_work_entries[date(2025, 11, 27)]['duration'])
        self.assertEqual(4.0, leave_work_entries[date(2025, 11, 28)]['duration'])

        attendance_work_entries = [vals for vals in work_entries_vals if vals['work_entry_type_id'] != self.half_day_work_entry_type]
        self.assertEqual(1, len(attendance_work_entries), "Friday afternoon should still be worked")
        self.assertEqual(date(2025, 11, 28), attendance_work_entries[0]['date'])
        self.assertEqual(4.0, attendance_work_entries[0]['duration'])

    def test_work_entries_overlap_half_day_leaves_mixed_calendar(self):
        """
        Verify work entry generation for overlapping half-day leaves on a mixed calendar.

        A leave from Tuesday AM to Wednesday AM should generate:
        - a full-day leave work entry on Tuesday (8h),
        - a half-day leave work entry on Wednesday morning (3h),
        - a half-day attendance work entry on Wednesday afternoon (5h).
        """
        employee = self.env['hr.employee'].create({
            'name': 'Mixed Calendar Employee',
            'wage': 5000.0,
            'date_version': Date.to_date('2018-01-01'),
            'resource_calendar_id': self.mixed_duration_and_fixed_calendar.id,
        })

        leave = self.env['hr.leave'].create({
            'name': 'Half-Day Leave',
            'employee_id': employee.id,
            'request_date_from': date(2025, 11, 4),  # Tuesday
            'request_date_from_period': 'am',
            'request_date_to': date(2025, 11, 5),  # Wednesday
            'request_date_to_period': 'am',
            'work_entry_type_id': self.half_day_work_entry_type.id,
        })
        leave.action_approve()

        work_entries_vals = employee.version_id._generate_work_entries(datetime(2025, 11, 1), datetime(2025, 11, 30))
        work_entries_vals = [
            vals for vals in work_entries_vals
            if vals['employee_id'] == employee
            and vals['date'] >= date(2025, 11, 4)
            and vals['date'] <= date(2025, 11, 5)
        ]

        leave_work_entries = {vals['date']: vals for vals in work_entries_vals if vals['work_entry_type_id'] == self.half_day_work_entry_type}
        self.assertEqual(2, len(leave_work_entries))
        self.assertEqual(8.0, leave_work_entries[date(2025, 11, 4)]['duration'])
        self.assertEqual(3.0, leave_work_entries[date(2025, 11, 5)]['duration'])

        attendance_work_entries = [vals for vals in work_entries_vals if vals['work_entry_type_id'] != self.half_day_work_entry_type]
        self.assertEqual(1, len(attendance_work_entries), "Wednesday afternoon should still be worked")
        self.assertEqual(date(2025, 11, 5), attendance_work_entries[0]['date'])
        self.assertEqual(5.0, attendance_work_entries[0]['duration'])

    def test_work_entries_worked_leave_over_lunch_break_mixed_calendar(self):
        """
        Ensures worked leave overlapping a regular leave is fully swallowed on duration-based calendar days,
        """
        employee = self.env['hr.employee'].create({
            'name': 'Mixed Calendar Employee',
            'wage': 5000.0,
            'date_version': Date.to_date('2018-01-01'),
            'resource_calendar_id': self.mixed_duration_and_fixed_calendar.id,
        })

        self.work_entry_type.request_unit = 'hour'
        self.work_entry_type.unit_of_measure = 'hour'
        self.work_entry_type.allow_request_on_top = True

        self.env['hr.leave'].create([
            {
                'name': 'Days off',
                'employee_id': employee.id,
                'work_entry_type_id': self.hours_work_entry_type.id,
                'request_date_from': date(2025, 11, 4),
                'request_hour_from': 0,
                'request_date_to': date(2025, 11, 5),
                'request_hour_to': 18,
            },
            {
                'name': 'Worked through the absense',
                'employee_id': employee.id,
                'work_entry_type_id': self.work_entry_type.id,
                'request_date_from': date(2025, 11, 4),
                'request_hour_from': 9,
                'request_date_to': date(2025, 11, 5),
                'request_hour_to': 13,
            },
        ]).action_approve()

        work_entries_vals = employee.version_id._generate_work_entries(datetime(2025, 11, 1), datetime(2025, 11, 30))
        worked_entries = [
            vals for vals in work_entries_vals
            if vals['employee_id'] == employee and vals['work_entry_type_id'] == self.work_entry_type
        ]

        tuesday_hours = sum(vals['duration'] for vals in worked_entries if vals['date'] == date(2025, 11, 4))
        self.assertEqual(tuesday_hours, 0.0)

    def test_work_entries_multi_day_half_day_leave_mixed_calendar_full_fixed_day(self):
        """
        A half-day leave from Tuesday PM to Wednesday PM on a mixed calendar
        (Tuesday duration-based, Wednesday fixed 08:00-11:00 / 13:00-18:00) should generate:
        - a 4h leave work entry on Tuesday,
        - an 8h leave work entry on Wednesday (not 8h per fixed attendance).
        """
        employee = self.env['hr.employee'].create({
            'name': 'Mixed Calendar Employee',
            'wage': 5000.0,
            'date_version': Date.to_date('2018-01-01'),
            'resource_calendar_id': self.mixed_duration_and_fixed_calendar.id,
        })

        leave = self.env['hr.leave'].create({
            'name': 'Half-Day Leave',
            'employee_id': employee.id,
            'request_date_from': date(2025, 11, 4),  # Tuesday
            'request_date_from_period': 'pm',
            'request_date_to': date(2025, 11, 5),  # Wednesday
            'request_date_to_period': 'pm',
            'work_entry_type_id': self.half_day_work_entry_type.id,
        })
        self.assertAlmostEqual(leave.number_of_days, 1.5)
        self.assertAlmostEqual(leave.number_of_hours, 12)
        leave.action_approve()

        work_entries_vals = employee.version_id._generate_work_entries(datetime(2025, 11, 1), datetime(2025, 11, 30))
        leave_work_entries = {
            vals['date']: vals for vals in work_entries_vals
            if vals['employee_id'] == employee and vals['work_entry_type_id'] == self.half_day_work_entry_type
        }
        self.assertEqual(4.0, leave_work_entries[date(2025, 11, 4)]['duration'])
        self.assertEqual(8.0, leave_work_entries[date(2025, 11, 5)]['duration'])

    def test_multi_day_half_day_leave_duration_based_public_holiday_timezone(self):
        """
        A public holiday on Wednesday (in Europe/Brussels) starts on Tuesday 23:00 UTC.
        It must only remove Wednesday from a Tuesday PM -> Thursday AM half-day leave,
        not Tuesday as well.
        """
        employee = self.env['hr.employee'].create({
            'name': 'Duration Based Employee',
            'wage': 5000.0,
            'tz': 'Europe/Brussels',
            'date_version': Date.to_date('2018-01-01'),
            'resource_calendar_id': self.duration_based_calendar.id,
        })
        self.env['resource.calendar.leaves'].create({
            'name': 'Public Holiday',
            'calendar_id': self.duration_based_calendar.id,
            'date_from': datetime(2025, 11, 11, 23, 0),  # Wednesday 00:00 in Brussels
            'date_to': datetime(2025, 11, 12, 22, 59, 59),  # Wednesday 23:59:59 in Brussels
        })

        leave = self.env['hr.leave'].create({
            'name': 'Half-Day Leave',
            'employee_id': employee.id,
            'request_date_from': date(2025, 11, 11),  # Tuesday
            'request_date_from_period': 'pm',
            'request_date_to': date(2025, 11, 13),  # Thursday
            'request_date_to_period': 'am',
            'work_entry_type_id': self.half_day_work_entry_type.id,
        })
        self.assertAlmostEqual(leave.number_of_days, 1)
        self.assertAlmostEqual(leave.number_of_hours, 8)

    def test_multi_day_half_day_leave_duration_based_working_time_calendar_leave(self):
        """
        A global calendar leave counted as working time (e.g. a company training day)
        is not a public holiday: it must not be removed from a half-day leave duration.
        """
        employee = self.env['hr.employee'].create({
            'name': 'Duration Based Employee',
            'wage': 5000.0,
            'tz': 'Europe/Brussels',
            'date_version': Date.to_date('2018-01-01'),
            'resource_calendar_id': self.duration_based_calendar.id,
        })
        self.env['resource.calendar.leaves'].create({
            'name': 'Company Training',
            'calendar_id': self.duration_based_calendar.id,
            'count_as': 'working_time',
            'date_from': datetime(2025, 11, 12, 7, 0),
            'date_to': datetime(2025, 11, 12, 16, 0),
        })

        leave = self.env['hr.leave'].create({
            'name': 'Half-Day Leave',
            'employee_id': employee.id,
            'request_date_from': date(2025, 11, 11),  # Tuesday
            'request_date_from_period': 'pm',
            'request_date_to': date(2025, 11, 13),  # Thursday
            'request_date_to_period': 'am',
            'work_entry_type_id': self.half_day_work_entry_type.id,
        })
        self.assertAlmostEqual(leave.number_of_days, 2)
        self.assertAlmostEqual(leave.number_of_hours, 16)

    def test_work_entries_overlap_hours_leaves(self):
        """Test that hour-based leaves correctly split a single day's work entry.
        When an hours-based leave (e.g., 10:00-12:00) is taken within a workday, verify that:
        - The original 8-hour work entry is split into two entries
        - One attendance entry covers the non-leave hours (6h)
        - One leave entry covers the requested leave hours (2h)
        """
        work_entries_vals = self.richard_emp.version_id._generate_work_entries(datetime(2025, 11, 1), datetime(2025, 11, 30))
        work_entries_vals = [vals for vals in work_entries_vals if vals['employee_id'] == self.richard_emp and vals['date'] == date(2025, 11, 27)]
        self.assertEqual(1, len(work_entries_vals))
        self.assertEqual(8.0, work_entries_vals[0]['duration'])
        attendance_work_entry_type_id = work_entries_vals[0]['work_entry_type_id']
        self.env['hr.leave'].create({
            'name': 'Hours Leave',
            'employee_id': self.richard_emp.id,
            'request_date_from': date(2025, 11, 27),
            'request_hour_from': 10.0,
            'request_date_to': date(2025, 11, 27),
            'request_hour_to': 12.0,
            'work_entry_type_id': self.hours_work_entry_type.id,
        })
        work_entries_vals = self.richard_emp.version_id._generate_work_entries(datetime(2025, 11, 1), datetime(2025, 11, 30))
        work_entries_vals = [vals for vals in work_entries_vals if vals['employee_id'] == self.richard_emp and vals['date'] == date(2025, 11, 27)]
        self.assertEqual(2, len(work_entries_vals))
        attendance_work_entry = [vals for vals in work_entries_vals if vals['work_entry_type_id'] == attendance_work_entry_type_id]
        self.assertEqual(1, len(attendance_work_entry))
        self.assertEqual(6.0, attendance_work_entry[0]['duration'])

        leave_work_entry = [vals for vals in work_entries_vals if vals['work_entry_type_id'] != attendance_work_entry_type_id]
        self.assertEqual(1, len(leave_work_entry))
        self.assertTrue(leave_work_entry[0]['work_entry_type_id'] == self.hours_work_entry_type)
        self.assertEqual(2.0, leave_work_entry[0]['duration'])

    def test_time_off_keeps_non_working_schedule_period(self):
        """ Check that a time off over a day whose afternoon is unpaid in the working schedule
        only replaces the working morning in the work entries. """
        calendar = self.env['resource.calendar'].create({
            'name': 'Calendar',
            'attendance_ids': [
                Command.create({'dayofweek': '0', 'hour_from': 8, 'hour_to': 12, 'day_period': 'morning'}),
                Command.create({'dayofweek': '0', 'hour_from': 13, 'hour_to': 17, 'day_period': 'afternoon', 'work_entry_type_id': self.work_entry_type_unpaid.id}),
            ],
        })
        employee = self.env['hr.employee'].create({
            'name': 'Test',
            'resource_calendar_id': calendar.id,
            'tz': 'UTC',
            'date_version': date(2024, 9, 1),
            'contract_date_start': date(2024, 9, 1),
            'contract_date_end': date(2024, 9, 30),
            'wage': 5000.0,
        })
        leave = self.env['hr.leave'].create({
            'employee_id': employee.id,
            'work_entry_type_id': self.hours_work_entry_type.id,
            'request_date_from': date(2024, 9, 2),
            'request_date_to': date(2024, 9, 2),
        })
        leave.action_approve()

        work_entries_vals = employee.version_id._generate_work_entries(datetime(2024, 9, 2), datetime(2024, 9, 2, 23, 59, 59))
        self.assertDictEqual(
            {vals['work_entry_type_id']: vals['duration'] for vals in work_entries_vals},
            {self.hours_work_entry_type: 4.0, self.work_entry_type_unpaid: 4.0},
        )

    def test_create_work_entry_for_flexible_employee_leave(self):
        work_entry_type_paid = self.env['hr.work.entry.type'].create([
            {
                'name': 'Paid leave',
                'code': 'PAID',
                'count_as': 'absence',
                'requires_allocation': False,
                'request_unit': 'hour',
                'unit_of_measure': 'hour',
            },
        ])

        calendar_flexible = self.env['resource.calendar'].create({
            'name': 'Flexible Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 40,
            'hours_per_day': 8,
        })
        self.jules_emp.write({
            'resource_calendar_id': calendar_flexible.id,
            'tz': self.jules_emp.tz
        })

        leave_paid = self.env['hr.leave'].create({
            'name': 'Paid leave',
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': work_entry_type_paid.id,
            'request_date_from': datetime(2024, 9, 10),
            'request_date_to': datetime(2024, 9, 13),
        })
        leave_paid.with_user(SUPERUSER_ID)._action_validate()

        work_entries_vals = self.jules_emp.generate_work_entries(date(2024, 9, 10), date(2024, 9, 13))
        paid_leave_entry = [vals for vals in work_entries_vals if vals['work_entry_type_id'] == work_entry_type_paid]
        self.assertEqual(len(paid_leave_entry), 4, "Four work entries should be created for a flexible employee")
        self.assertEqual(sum(vals['duration'] for vals in work_entries_vals), 32, "The combined duration of the work entries for flexible employee should "
                                                                        "be number of days * hours per day")

    def test_refuse_approved_leave(self):
        start = datetime(2019, 10, 10, 6, 0)
        end = datetime(2019, 10, 10, 18, 0)
        # Setup contract generation state

        leave = self.create_leave(start, end)
        leave_work_entry_vals = self.richard_emp.version_id.generate_work_entries(start.date(), end.date())
        self.assertEqual(leave_work_entry_vals[:1][0]['leave_ids'], leave)
        leave.action_refuse()
        leave_work_entry_vals = self.richard_emp.version_id.generate_work_entries(start.date(), end.date())
        self.assertFalse(leave_work_entry_vals[:1][0].get('leave_ids'))

    def test_change_type_of_validated_leave(self):
        """ Changing the type of a validated time off updates its resource leave. """
        start = datetime(2019, 10, 10, 6, 0)
        end = datetime(2019, 10, 10, 18, 0)
        sick_type = self.env['hr.work.entry.type'].create({
            'name': 'Sick Time Off',
            'code': 'SICKTEST100',
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        leave = self.env['hr.leave'].create({
            'name': 'Sick',
            'employee_id': self.richard_emp.id,
            'work_entry_type_id': sick_type.id,
            'request_date_from': start,
            'request_date_to': end,
        })
        self.assertEqual(leave.state, 'validate')
        resource_leave = self.env['resource.calendar.leaves'].search([('holiday_id', '=', leave.id)])
        self.assertEqual(resource_leave.count_as, 'absence')

        # e.g. hr_payroll replacing the generic types by the country specific ones
        leave_skip_state_check = leave.with_context(leave_skip_state_check=True)
        leave_skip_state_check.work_entry_type_id = self.work_entry_type_remote
        leave_skip_state_check.flush_recordset()
        resource_leave = self.env['resource.calendar.leaves'].search([('holiday_id', '=', leave.id)])
        self.assertEqual(resource_leave.work_entry_type_id, self.work_entry_type_remote)
        self.assertEqual(resource_leave.count_as, 'working_time')
        leave_work_entry_vals = self.richard_emp.version_id.generate_work_entries(start.date(), end.date())
        remote_vals = [vals for vals in leave_work_entry_vals if vals['work_entry_type_id'] == self.work_entry_type_remote]
        self.assertTrue(remote_vals)
        self.assertTrue(all(vals.get('leave_ids') == leave for vals in remote_vals))

    def test_work_entry_generation_company_time_off(self):
        existing_leaves = self.env['hr.leave'].search([])
        existing_leaves.action_refuse()
        start = date(2022, 8, 1)
        end = date(2022, 8, 31)
        work_entries_vals = self.contract_cdi.generate_work_entries(start, end)
        work_entries_vals = [
            vals for vals in work_entries_vals
            if vals['employee_id'] == self.jules_emp
            and vals['date'] >= start
            and vals['date'] <= end
        ]
        self.assertTrue(len(list({vals['work_entry_type_id'] for vals in work_entries_vals})), 1)
        leave = self.env['hr.leave.generate.multi.wizard'].create({
            'name': 'Holiday!!!',
            'company_id': self.env.company.id,
            'work_entry_type_id': self.work_entry_type.id,
            'date_from': datetime(2022, 8, 8),
            'date_to': datetime(2022, 8, 8),
        })
        leave.action_generate_time_off()
        work_entries_vals = self.contract_cdi.generate_work_entries(start, end)
        work_entries_vals = [
            vals for vals in work_entries_vals
            if vals['employee_id'] == self.jules_emp
            and vals['date'] >= start
            and vals['date'] <= end
        ]
        self.assertTrue(len(list({vals['work_entry_type_id'] for vals in work_entries_vals})), 2)

    def test_split_leaves_by_entry_type(self):
        work_entry_type_paid, work_entry_type_unpaid = self.env['hr.work.entry.type'].create([
            {
                'name': 'Paid leave',
                'code': 'PAID',
                'count_as': 'absence',
                'requires_allocation': False,
                'request_unit': 'hour',
                'unit_of_measure': 'hour',
            },
            {
                'name': 'Unpaid leave',
                'code': 'UNPAID',
                'count_as': 'absence',
                'requires_allocation': False,
                'request_unit': 'hour',
                'unit_of_measure': 'hour',
            },
        ])

        self.env['hr.leave'].create([{
            'name': 'Paid leave',
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': work_entry_type_paid.id,
            'request_date_from': datetime(2024, 9, 10),
            'request_date_to': datetime(2024, 9, 10),
            'request_hour_from': '8',
            'request_hour_to': '9',
        },
        {
            'name': 'Unpaid leave',
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': work_entry_type_unpaid.id,
            'request_date_from': datetime(2024, 9, 10),
            'request_date_to': datetime(2024, 9, 10),
            'request_hour_from': '9',
            'request_hour_to': '10',
        }])

        work_entries_vals = self.contract_cdi._generate_work_entries(datetime(2024, 9, 10, 0, 0, 0), datetime(2024, 9, 10, 23, 59, 59))
        paid_leave_entry = [vals for vals in work_entries_vals if vals['work_entry_type_id'] == work_entry_type_paid]
        unpaid_leave_entry = [vals for vals in work_entries_vals if vals['work_entry_type_id'] == work_entry_type_unpaid]

        self.assertEqual(len(work_entries_vals), 3, 'Leaves should have 1 entry per type')
        self.assertEqual(paid_leave_entry[0]['duration'], 1)
        self.assertEqual(unpaid_leave_entry[0]['duration'], 1)

    def test_work_data(self):
        self.create_leave(datetime(2015, 11, 8, 8, 0), datetime(2015, 11, 10, 22, 0), name="Doctor Appointment", employee_id=self.jules_emp.id)

        work_entries_vals = self.jules_emp.version_ids.generate_work_entries(date(2015, 11, 10), date(2015, 11, 21))
        work_entry_type_attendance_id = self.env['hr.work.entry.type'].search([('code', '=', '002.00'), ('country_id', '=', self.env.company.country_id.id)])
        work_entries_vals = [vals for vals in work_entries_vals if vals['work_entry_type_id'] == work_entry_type_attendance_id]
        sum_hours = sum(vals['duration'] for vals in work_entries_vals)
        self.assertEqual(sum_hours, 59, 'It should count 59 attendance hours')  # 24h first contract + 35h second contract

    def test_resource_leave_has_work_entry_type(self):
        leave = self.create_leave()

        resource_leave = leave._create_resource_leave()
        self.assertEqual(resource_leave.work_entry_type_id, self.work_entry_type, "it should have the corresponding work_entry type")

    def test_resource_leave_in_contract_calendar(self):
        other_calendar = self.env['resource.calendar'].create({'name': 'New calendar'})
        contract = self.richard_emp.version_id
        contract.resource_calendar_id = other_calendar
        leave = self.create_leave()

        resource_leave = leave._create_resource_leave()
        self.assertEqual(len(resource_leave), 1, "it should have created only one resource leave")
        self.assertEqual(resource_leave.work_entry_type_id, self.work_entry_type, "it should have the corresponding work_entry type")

    def test_multi_contract_holiday(self):
        self.work_entry_type.request_unit = 'day'
        # Leave during second contract
        leave = self.create_leave(datetime(2015, 11, 17), datetime(2015, 11, 20), name="Doctor Appointment", employee_id=self.jules_emp.id)
        start = datetime(2015, 11, 1, 0, 0, 0)
        end_generate = datetime(2015, 11, 30, 23, 59, 59)
        work_entries_vals = self.jules_emp.version_ids._generate_work_entries(start, end_generate)
        work_entries_vals = [vals for vals in work_entries_vals if vals['version_id'] == self.contract_cdi]

        work_entry_type_attendance_id = self.env['hr.work.entry.type'].search([('code', '=', '002.00'), ('country_id', '=', self.env.company.country_id.id)])
        work = [vals for vals in work_entries_vals if vals['work_entry_type_id'] == work_entry_type_attendance_id]
        leave = [vals for vals in work_entries_vals if vals['work_entry_type_id'] != work_entry_type_attendance_id]
        self.assertEqual(sum(vals['duration'] for vals in work), 49, "It should be 49 hours of work this month for this contract")
        self.assertEqual(sum(vals['duration'] for vals in leave), 28, "It should be 28 hours of leave this month for this contract")

    def test_leave_change_working_schedule(self):
        calendar_20h = self.env['resource.calendar'].create({
            'name': '20h calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '1', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '3', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 12}),
            ],
        })
        self.work_entry_type_leave.requires_allocation = False
        self.work_entry_type_leave.request_unit = 'day'
        self.contract_cdi.resource_calendar_id = calendar_20h
        leave = self.env['hr.leave'].create({
            'name': 'Holiday!!',
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': self.work_entry_type_leave.id,
            'request_date_from': date(2019, 10, 10),
            'request_date_to': date(2019, 10, 10),
        })
        work_entries_vals = self.contract_cdi.generate_work_entries(date(2019, 10, 10), date(2019, 10, 10))
        self.assertEqual(len(work_entries_vals), 1)
        self.assertEqual(work_entries_vals[0]['leave_ids'], leave)
        self.assertEqual(work_entries_vals[0]['work_entry_type_id'], self.work_entry_type_leave)
        self.assertEqual(work_entries_vals[0]['duration'], 4.0)
        self.assertEqual(work_entries_vals[0]['date'], date(2019, 10, 10))
        self.contract_cdi.resource_calendar_id = self.calendar_40h
        work_entries_vals = self.contract_cdi.generate_work_entries(date(2019, 10, 10), date(2019, 10, 10))
        self.assertEqual(len(work_entries_vals), 1)
        self.assertEqual(work_entries_vals[0]['leave_ids'], leave)
        self.assertEqual(work_entries_vals[0]['work_entry_type_id'], self.work_entry_type_leave)
        self.assertEqual(work_entries_vals[0]['duration'], 8.0)
        self.assertEqual(work_entries_vals[0]['date'], date(2019, 10, 10))

    def test_working_on_non_work_period(self):
        """
        Test that creating a time off of type "working time" behaves correctly on non working days (e.g. weekends)
        This test should fail if the display duration or the requested hours are set to 0
        """

        self.work_entry_type.unit_of_measure = "hour"
        self.work_entry_type.request_unit = "hour"

        working_leave = self.env['hr.leave'].create({
            'name': 'Working time',
            'employee_id': self.jules_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': datetime(2026, 6, 7),
            'request_date_to': datetime(2026, 6, 7),
            'request_hour_from': 11,
            'request_hour_to': 17,
        })

        self.assertEqual(working_leave.request_hour_from, 11)
        self.assertEqual(working_leave.request_hour_to, 17)
        self.assertEqual(working_leave.with_context(leave_skip_state_check=True).duration_display, "6:00 hours")

    def test_worked_time_leave_over_public_holiday(self):
        """Worked-time leaves should not duplicate overlapping public holidays.

        When a worked-time leave spans a public holiday, the public holiday takes precedence
        on that day and produces its own work entry (with the holiday wet). The worked-time
        leave entries appear only on the non-holiday days.
        """
        self.richard_emp.version_id.tz = 'UTC'
        worked_time_type = self.env['hr.work.entry.type'].create({
            'name': 'Worked Time Off',
            'code': 'WORKEDTIMEOFF',
            'count_as': 'working_time',
            'requires_allocation': False,
        })
        # resource.calendar.leaves without resource_id auto-computes a public
        # holiday wet via _compute_work_entry_type_id; capture it for assertions
        public_holiday_leave = self.env['resource.calendar.leaves'].create({
            'name': 'Public holiday',
            'date_from': datetime(2026, 1, 6, 0, 0, 0),
            'date_to': datetime(2026, 1, 6, 23, 59, 59),
            'calendar_id': self.richard_emp.resource_calendar_id.id,
            'count_as': 'absence',
        })
        public_holiday_wet = public_holiday_leave.work_entry_type_id
        leave = self.env['hr.leave'].create({
            'name': 'Worked time leave',
            'employee_id': self.richard_emp.id,
            'work_entry_type_id': worked_time_type.id,
            'request_date_from': date(2026, 1, 5),
            'request_date_to': date(2026, 1, 7),
        })
        leave.action_approve()

        work_entries_vals = self.richard_emp.version_id.generate_work_entries(date(2026, 1, 5), date(2026, 1, 7))
        employee_work_entries_vals = [
            vals for vals in work_entries_vals
            if vals['employee_id'] == self.richard_emp and date(2026, 1, 5) <= vals['date'] <= date(2026, 1, 7)
        ]
        pto_entries_vals = [
            vals for vals in employee_work_entries_vals
            if vals['work_entry_type_id'] == worked_time_type
        ]
        public_holiday_entries_vals = [
            vals for vals in employee_work_entries_vals
            if vals['work_entry_type_id'] != worked_time_type
        ]

        self.assertEqual(len(employee_work_entries_vals), 3)
        self.assertEqual(sorted(vals['date'] for vals in pto_entries_vals), [date(2026, 1, 5), date(2026, 1, 7)])
        self.assertEqual(len(public_holiday_entries_vals), 1)
        self.assertEqual(public_holiday_entries_vals[0]['date'], date(2026, 1, 6))
        # the public holiday wet is auto-computed from the resource.calendar.leaves
        self.assertEqual(public_holiday_entries_vals[0]['work_entry_type_id'], public_holiday_wet)
