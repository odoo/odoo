# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import time
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from odoo.tests.common import TransactionCase, tagged

_logger = logging.getLogger(__name__)

@tagged('post_install_l10n', 'post_install', '-at_install', 'french_leaves')
class TestFrenchLeaves(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        country_fr = cls.env.ref('base.fr')
        cls.company = cls.env['res.company'].create({
            'name': 'French Company',
            'country_id': country_fr.id,
        })

        cls.employee = cls.env['hr.employee'].create({
            'date_version': '2010-01-01',
            'name': 'Louis',
            'sex': 'male',
            'birthday': '1973-03-29',
            'country_id': country_fr.id,
            'company_id': cls.company.id,
        })

        cls.time_off_type = cls.env['hr.work.entry.type'].create({
            'name': 'Time Off',
            'code': 'Time Off',
            'requires_allocation': False,
            'request_unit': 'half_day',
            'unit_of_measure': 'day',
            'count_as': 'absence',
        })
        cls.company.write({
            'l10n_fr_reference_work_entry_type': cls.time_off_type.id,
        })

        cls.base_calendar = cls.env['resource.calendar'].create({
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
            'name': 'Standard 40h/week',
        })

    def test_no_differences(self):
        # Base case that should not have a different behaviour
        self.company.resource_calendar_id = self.base_calendar
        self.employee.resource_calendar_id = self.base_calendar

        leave = self.env['hr.leave'].create({
            'name': 'Test',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2021-09-06',
            'request_date_to': '2021-09-10',
        })
        self.assertEqual(leave.number_of_days, 5, 'The number of days should be equal to 5.')

    def test_end_of_week(self):
        employee_calendar = self.env['resource.calendar'].create({
            'name': 'Employee Calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '1', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '1', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 17}),
            ],
        })
        self.company.resource_calendar_id = self.base_calendar
        self.employee.resource_calendar_id = employee_calendar

        leave = self.env['hr.leave'].create({
            'name': 'Test',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2021-09-06',
            'request_date_to': '2021-09-08',
        })
        self.assertEqual(leave.number_of_days, 5, 'The number of days should be equal to 5.')

    def test_start_of_week(self):
        employee_calendar = self.env['resource.calendar'].create({
            'name': 'Employee Calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '3', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '3', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '4', 'hour_from': 13, 'hour_to': 17}),
            ],
        })
        self.company.resource_calendar_id = self.base_calendar
        self.employee.resource_calendar_id = employee_calendar

        leave = self.env['hr.leave'].create({
            'name': 'Test',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2021-09-08',
            'request_date_to': '2021-09-10',
        })
        self.assertEqual(leave.number_of_days, 5, 'The number of days should be equal to 5.')

    def test_last_day_half(self):
        employee_calendar = self.env['resource.calendar'].create({
            'name': 'Employee Calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '3', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '3', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '4', 'hour_from': 13, 'hour_to': 17}),
            ],
        })
        self.company.resource_calendar_id = self.base_calendar
        self.employee.resource_calendar_id = employee_calendar

        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Test',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2021-09-10',
            'request_date_to': '2021-09-10',
            'request_duration': 'am',
        })
        # Since the employee works on the afternoon, the date_to is not post-poned
        self.assertEqual(leave.number_of_days, 0.5, 'The number of days should be equal to 0.5.')
        leave.request_duration = 'pm'
        # This however should push the date_to
        self.assertEqual(leave.number_of_days, 2.5, 'The number of days should be equal to 2.5.')

    def test_calendar_with_holes(self):
        employee_calendar = self.env['resource.calendar'].create({
            'name': 'Employee Calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '4', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '4', 'hour_from': 13, 'hour_to': 17}),
            ],
        })
        self.company.resource_calendar_id = self.base_calendar
        self.employee.resource_calendar_id = employee_calendar

        leave = self.env['hr.leave'].create({
            'name': 'Test',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2021-09-06',
            'request_date_to': '2021-09-10',
        })
        self.assertEqual(leave.number_of_days, 5, 'The number of days should be equal to 5.')

    def test_calendar_end_week_hole(self):
        employee_calendar = self.env['resource.calendar'].create({
            'name': 'Employee Calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 17}),
            ],
        })
        self.company.resource_calendar_id = self.base_calendar
        self.employee.resource_calendar_id = employee_calendar

        leave = self.env['hr.leave'].create({
            'name': 'Test',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2021-09-06',
            'request_date_to': '2021-09-08',
        })
        self.assertEqual(leave.number_of_days, 5, 'The number of days should be equal to 5.')

    def test_2_weeks_calendar(self):
        company_calendar = self.env['resource.calendar'].create({
            'name': 'Company Calendar',
            'calendar_type': 'variable',
            'hours_per_day': 8,
            'days_per_week': 4,
            'hours_per_week': 32,
            'attendance_ids': [
                (5, 0, 0),
                *[(0, 0, {
                    'date': date(1, 1, 1) + relativedelta(days=n),
                    'hour_from': 8,
                    'hour_to': 16,
                    'recurrency': True,
                    'recurrency_interval': 2,
                    'recurrency_type': 'weeks',
                }) for n in range(5)],
                *[(0, 0, {
                    'date': date(1, 1, 8) + relativedelta(days=n),
                    'hour_from': 8,
                    'hour_to': 16,
                    'recurrency': True,
                    'recurrency_interval': 2,
                    'recurrency_type': 'weeks',
                }) for n in range(3)],
            ],
        })
        employee_calendar = self.env['resource.calendar'].create({
            'name': 'Employee Calendar',
            'attendance_ids': [
                (5, 0, 0),
                (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 16}),
                (0, 0, {'dayofweek': '1', 'hour_from': 8, 'hour_to': 16}),
                (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 16}),
            ],
        })
        self.company.resource_calendar_id = company_calendar
        self.employee.resource_calendar_id = employee_calendar

        # Week type 0
        leave = self.env['hr.leave'].create({
            'name': 'Test',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2021-09-06',
            'request_date_to': '2021-09-08',
        })
        self.assertEqual(leave.number_of_days, 5, 'The number of days should be equal to 5.')
        leave.unlink()

        # Week type 1
        leave = self.env['hr.leave'].create({
            'name': 'Test',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2021-09-13',
            'request_date_to': '2021-09-15',
        })
        self.assertEqual(leave.number_of_days, 3, 'The number of days should be equal to 3.')
        leave.unlink()

        # Both ending with week type 1
        leave = self.env['hr.leave'].create({
            'name': 'Test',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2021-09-06',
            'request_date_to': '2021-09-15',
        })
        self.assertEqual(leave.number_of_days, 8, 'The number of days should be equal to 8.')
        leave.unlink()

        # Both ending with week type 0
        with self.assertQueryCount(200):  # TODO: [XBO] investigate why planning_* add more queries (127 instead of 118)
            start_time = time.time()
            leave = self.env['hr.leave'].create({
                'name': 'Test',
                'work_entry_type_id': self.time_off_type.id,
                'employee_id': self.employee.id,
                'request_date_from': '2021-09-13',
                'request_date_to': '2021-09-22',
            })
            # --- 0.11486363410949707 seconds ---
            _logger.info("French Leave Creation: --- %s seconds ---", time.time() - start_time)
        self.assertEqual(leave.number_of_days, 8, 'The number of days should be equal to 8.')
        leave.unlink()

    def test_work_entry_type_half_day_different_working_hours(self):
        """
        Test Case:
        ==========
        - Employee works from 8 to 12 and 14 to 17 Monday to Wednesday -> 7h/d
        - Company works from 9 to 12 and 13 to 18 Monday to Friday (except Tuesday) -> 8h/d
        - Company works from 9 to 18 without a lunch break on Tuesday
        - Employee requests 1 day off on Monday -> duration should be 1.0
        - Employee requests 0.5 day off on Monday morning or afternoon -> duration should be 0.5
        - Employee requests a full day off on Tuesday using a time type in half-days -> duration should be 1.0
        - Employee requests a half-day off on Tuesday in the morning -> duration should be 0.5
        """
        employee_calendar = self.env['resource.calendar'].create({
            'name': 'Employee Calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '0', 'hour_from': 14, 'hour_to': 17}),
                (0, 0, {'dayofweek': '1', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '1', 'hour_from': 14, 'hour_to': 17}),
                (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '2', 'hour_from': 14, 'hour_to': 17}),
            ],
        })

        company_calendar = self.env['resource.calendar'].create({
            'name': 'Company Calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'hour_from': 9, 'hour_to': 12, 'day_period': 'morning'}),
                (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 18, 'day_period': 'afternoon'}),
                (0, 0, {'dayofweek': '1', 'hour_from': 9, 'hour_to': 18, 'day_period': 'full_day'}),
                (0, 0, {'dayofweek': '2', 'hour_from': 9, 'hour_to': 12, 'day_period': 'morning'}),
                (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 18, 'day_period': 'afternoon'}),
                (0, 0, {'dayofweek': '3', 'hour_from': 9, 'hour_to': 12, 'day_period': 'morning'}),
                (0, 0, {'dayofweek': '3', 'hour_from': 13, 'hour_to': 18, 'day_period': 'afternoon'}),
                (0, 0, {'dayofweek': '4', 'hour_from': 9, 'hour_to': 12, 'day_period': 'morning'}),
                (0, 0, {'dayofweek': '4', 'hour_from': 13, 'hour_to': 18, 'day_period': 'afternoon'}),
            ],
        })

        self.company.resource_calendar_id = company_calendar
        self.employee.resource_calendar_id = employee_calendar

        (leave_1, leave_2, leave_3_pm, leave_3_am, leave_4_full, leave_4_am, leave_5_pm,
         leave_5_am) = self.env['hr.leave'].with_context(leave_fast_create=True).create([
            {
                'name': 'Test',
                'work_entry_type_id': self.time_off_type.id,
                'employee_id': self.employee.id,
                'request_date_from': '2024-07-29',
                'request_date_to': '2024-07-29',
                'request_duration': 'am',
            },
            {
                'name': 'Test full day leave on tuesday',
                'work_entry_type_id': self.time_off_type.id,
                'employee_id': self.employee.id,
                'request_date_from': '2024-07-30',
                'request_date_to': '2024-07-30',
            },
            {
                'name': 'Test Monday PM',
                'work_entry_type_id': self.time_off_type.id,
                'employee_id': self.employee.id,
                'request_date_from': '2024-08-05',
                'request_date_to': '2024-08-05',
                'request_duration': 'pm',
            },
            {
                'name': 'Test Tuesday AM',
                'work_entry_type_id': self.time_off_type.id,
                'employee_id': self.employee.id,
                'request_date_from': '2024-08-06',
                'request_date_to': '2024-08-06',
                'request_duration': 'am',
            },
            {
                'name': 'Test Monday',
                'work_entry_type_id': self.time_off_type.id,
                'employee_id': self.employee.id,
                'request_date_from': '2024-08-12',
                'request_date_to': '2024-08-12',
            },
            {
                'name': 'Test Tuesday AM after a full Monday',
                'work_entry_type_id': self.time_off_type.id,
                'employee_id': self.employee.id,
                'request_date_from': '2024-08-13',
                'request_date_to': '2024-08-13',
                'request_duration': 'am',
            },
            {
                'name': 'Test Tuesday PM',
                'work_entry_type_id': self.time_off_type.id,
                'employee_id': self.employee.id,
                'request_date_from': '2024-08-20',
                'request_date_to': '2024-08-20',
                'request_duration': 'pm',
            },
            {
                'name': 'Test Wednesday AM',
                'work_entry_type_id': self.time_off_type.id,
                'employee_id': self.employee.id,
                'request_date_from': '2024-08-21',
                'request_date_to': '2024-08-21',
                'request_duration': 'am',
            }
        ])
        self.assertEqual(leave_1.number_of_days, 0.5, 'The duration should be 0.5 day.')
        self.assertEqual(leave_1.date_from.date(), date(2024, 7, 29))
        self.assertEqual(leave_1.date_to.date(), date(2024, 7, 29))
        self.assertNotEqual(leave_1.number_of_hours, 8.0, 'Company and employee hours per day should not match in this case')

        self.assertEqual(leave_2.number_of_days, 1)
        self.assertEqual(leave_2.number_of_hours, 7, "Leave duration should be based on employee's calendar")
        leave_2.request_duration = 'am'
        self.assertEqual(leave_2.number_of_days, 0.5)

        self.assertEqual(leave_3_pm.number_of_days, 0.5)
        self.assertEqual(leave_3_am.number_of_days, 0.5)
        self.assertEqual(leave_4_full.number_of_days, 1)
        self.assertEqual(leave_4_am.number_of_days, 0.5)
        self.assertEqual(leave_5_pm.number_of_days, 0.5)
        self.assertEqual(leave_5_am.number_of_days, 0.5)
        self.assertEqual(leave_5_am.date_to.date(), date(2024, 8, 21), "Time off end should not be pushed as employee works in the afternoon")

        leave_1.request_duration = 'pm'
        self.assertEqual(leave_1.number_of_days, 0.5, 'The duration should be 0.5 day.')
        self.assertEqual(leave_1.date_from.date(), date(2024, 7, 29))
        self.assertEqual(leave_1.date_to.date(), date(2024, 7, 29))
        self.assertNotEqual(leave_1.number_of_hours, 8.0, 'Company and employee hours per day should not match in this case')

        self.time_off_type.request_unit = "day"
        self.time_off_type.unit_of_measure = "day"
        leave = self.env['hr.leave'].create({
            'name': 'Test',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2024-07-22',
            'request_date_to': '2024-07-22',
        })
        self.assertEqual(leave.number_of_days, 1, 'The duration should be 1 day.')
        self.assertNotEqual(leave.number_of_hours, 8.0, 'Company and employee hours per day should not match in this case')

    def test_leave_employee_different_schedule_from_company(self):
        self.company.resource_calendar_id = self.env['resource.calendar'].create({
            'name': 'Company Calendar',
            'attendance_ids': [attendance for i in range(5) for attendance in [
                (0, 0, {'dayofweek': str(i), 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': str(i), 'hour_from': 13, 'hour_to': 17})]
            ]
        })
        self.employee.resource_calendar_id = self.env['resource.calendar'].create({
            'name': 'Employee Calendar',
            'attendance_ids': [attendance for i in range(5) for attendance in [
                (0, 0, {'dayofweek': str(i), 'hour_from': 9, 'hour_to': 12}),
                (0, 0, {'dayofweek': str(i), 'hour_from': 13, 'hour_to': 17.50})]
            ]
        })

        leave_1 = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Test leave',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2025-08-04',
            'request_date_to': '2025-08-04',
        })

        work_hours_data = self.employee.with_context(compute_leaves=False)._list_work_time_per_day(
            leave_1.date_from,
            leave_1.date_to)

        self.assertEqual(work_hours_data[self.employee.id][0][1], 7.50)

    def test_leave_full_day_different_working_hours(self):
        """Check full days leave creation for an employee with different working hours than the 2 weeks company's calendar."""

        self.company.resource_calendar_id = self.env['resource.calendar'].create({
            'name': 'Company Calendar - 2 weeks with different working hours for each week',
            'calendar_type': 'variable',
            'hours_per_day': 8,
            'days_per_week': 5,
            'hours_per_week': 32,
            'attendance_ids': [
                (5, 0, 0),
                *[(0, 0, {
                    'date': date(1, 1, 1) + relativedelta(days=n, weeks=w),
                    'hour_from': 8 - w,
                    'hour_to': 16 - w,
                    'recurrency': True,
                    'recurrency_interval': 2,
                    'recurrency_type': 'weeks',
                }) for n in range(5) for w in range(2)],
            ],
        })
        self.employee.resource_calendar_id = self.env['resource.calendar'].create({
            'name': 'Employee Calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'hour_from': 8.5, 'hour_to': 16.5}),
                (0, 0, {'dayofweek': '1', 'hour_from': 8.5, 'hour_to': 12.5}),
            ],
        })

        leave_1 = self.env['hr.leave'].create({
            'name': 'Test leave',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2024-10-14',
            'request_date_to': '2024-10-14',
        })
        self.assertEqual(leave_1.number_of_days, 1.0)
        self.assertEqual(leave_1.date_from.date(), date(2024, 10, 14))
        self.assertEqual(leave_1.date_to.date(), date(2024, 10, 14))

        leave_2 = self.env['hr.leave'].create({
            'name': 'Test leave',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2024-10-21',
            'request_date_to': '2024-10-22',
        })
        self.assertEqual(leave_2.number_of_days, 5.0)
        self.assertEqual(leave_2.date_from.date(), date(2024, 10, 21))
        self.assertEqual(leave_2.date_to.date(), date(2024, 10, 27))

    def test_leave_on_non_working_day(self):
        """Check that a one day time off taken on a non-working day of the
        employee (a Saturday for a Monday-to-Friday schedule) keeps its own
        date range instead of being shifted onto the surrounding working days."""
        employee_calendar = self.env['resource.calendar'].create({
            'name': 'Employee Calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': weekday, 'hour_from': hour, 'hour_to': hour + 4})
                for weekday in ['0', '1', '2', '3', '4']
                for hour in [8, 13]
            ],
        })
        self.company.resource_calendar_id = self.base_calendar
        self.employee.resource_calendar_id = employee_calendar

        # 2021-09-11 is a Saturday
        leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Test',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2021-09-11',
            'request_date_to': '2021-09-11',
        })
        self.assertEqual(leave.date_from.date(), date(2021, 9, 11))
        self.assertEqual(leave.date_to.date(), date(2021, 9, 11))

    def test_leave_flexible_employee(self):
        self.company.resource_calendar_id = self.base_calendar
        flexible_calendar = self.env['resource.calendar'].create({
            'name': 'Flexible',
            'company_id': self.company.id,
            'calendar_type': 'undefined',
            'hours_per_week': 40,
            'hours_per_day': 8,
        })
        self.employee.write({
            'resource_calendar_id': flexible_calendar.id,
        })
        self.time_off_type.requires_allocation = True
        self.env['hr.leave.allocation'].with_company(self.company).create({
            'name': 'Paid Time Off for flexible employee',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'number_of_days': 5,
            'date_from': '2026-09-01',
        })

        leave = self.env['hr.leave'].with_company(self.company).create({
            'name': 'Paid Time Off',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2026-09-07',
            'request_date_to': '2026-09-07',
        })

        self.assertEqual(leave.number_of_days, 1)

    def test_holiday_in_week(self):
        """
        Test Case:
        ==========
        - Employee works from Monday to Wednesday
        - Company works from Monday to Friday
        - Employee requests monday to wednesday off -> according to french law, he has to take all week (5 days)
        - In a given week thursday is a holiday -> in that week a whole week is 4 days -> 4 days off
        """
        employee_calendar = self.env['resource.calendar'].create({
            'name': 'Employee Calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '0', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '1', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '1', 'hour_from': 13, 'hour_to': 17}),
                (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 17}),
            ],
        })

        self.employee.resource_calendar_id = employee_calendar
        self.company.resource_calendar_id = self.base_calendar

        # Here we have to create a holiday with company, since the company is set based on the env
        # We also need to take into account that in the frontend this is a one day leave from
        # 00h00 to 23h59 , but in the server it is saved as utc, so we consider the current user tz
        # and subtract that from the holiday. With this, wherever you may be running the tests, the
        # result should be consistent
        tz = ZoneInfo(self.env.user.tz or 'UTC')
        self.env['resource.calendar.leaves'].with_company(self.company).create({
            'name': 'Public Holiday',
            'calendar_id': False,
            'date_from': datetime(2024, 12, 26, 0, 0, 0, tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None),
            'date_to': datetime(2024, 12, 26, 23, 59, 59, tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None),
            'resource_id': False,
        })

        leave = self.env['hr.leave'].create({
            'name': 'Test leave',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': self.employee.id,
            'request_date_from': '2024-12-23',
            'request_date_to': '2024-12-25',
        })
        self.assertEqual(leave.number_of_days, 4.0, 'Public holidays for French part-time employees should be considered')

    def test_time_off_outside_versions_has_no_duration(self):
        # The days before the first version count for nothing, whatever the french rules
        employee_calendar = self.env['resource.calendar'].create({
            'name': 'Employee Calendar',
            'attendance_ids': [
                (0, 0, {'dayofweek': '2', 'hour_from': 8, 'hour_to': 12}),
                (0, 0, {'dayofweek': '2', 'hour_from': 13, 'hour_to': 17}),
            ],
        })
        self.company.resource_calendar_id = self.base_calendar
        employee = self.env['hr.employee'].create({
            'name': 'Late arrival',
            'company_id': self.company.id,
            'date_version': '2021-09-06',
            'resource_calendar_id': employee_calendar.id,
        })
        self.env['hr.leave'].create({
            'name': 'Test',
            'work_entry_type_id': self.time_off_type.id,
            'employee_id': employee.id,
            'request_date_from': '2021-09-01',
            'request_date_to': '2021-09-08',
        })
        outside, inside = self.env['hr.leave'].search([('employee_id', '=', employee.id)], order='request_date_from')
        self.assertEqual((outside.request_date_to.isoformat(), outside.number_of_days, outside.state), ('2021-09-05', 0, 'validate'))
        self.assertEqual(inside.request_date_from.isoformat(), '2021-09-06')
        self.assertTrue(inside.number_of_days)
