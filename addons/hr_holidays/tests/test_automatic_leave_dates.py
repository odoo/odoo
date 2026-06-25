from datetime import date, datetime, timedelta

from odoo.fields import Command
from odoo.tests import tagged, Form

from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon


class TestAutomaticLeaveDates(TestHrHolidaysCommon):
    @classmethod
    def setUpClass(cls):
        super(TestAutomaticLeaveDates, cls).setUpClass()
        cls.work_entry_type = cls.env['hr.work.entry.type'].create({
            'name': 'Automatic Test',
            'code': 'Automatic Test',
            'count_as': 'absence',
            'requires_allocation': False,
            'request_unit': 'half_day',
            'unit_of_measure': 'day',
        })
        cls.duration_based_calendar = cls.env["resource.calendar"].create({
            "name": "Duration based",
            "attendance_ids": [
                Command.clear(),
                *[Command.create({"duration_hours": 8, "dayofweek": str(i)}) for i in range(7)],
            ],
        })
        cls.mixed_duration_and_fixed_calendar = cls.env["resource.calendar"].create({
            "name": "Mixed Duration and Fixed",
            "attendance_ids": [
                Command.clear(),
                Command.create({"duration_hours": 8, "dayofweek": "0"}),
                Command.create({"hour_from": 8, "hour_to": 13, "dayofweek": "1"}),
                Command.create({"hour_from": 14, "hour_to": 17, "dayofweek": "1"}),
            ],
        })

    def test_no_attendances(self):
        calendar = self.env['resource.calendar'].create({
            'name': 'No Attendances',
            'attendance_ids': [(5, 0, 0)],
        })
        employee = self.employee_emp
        employee.resource_calendar_id = calendar

        with Form(self.env['hr.leave'].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form:
            leave_form.work_entry_type_id = self.work_entry_type
            leave_form.request_date_from = date(2019, 9, 2)
            leave_form.request_date_to = date(2019, 9, 2)
            leave_form.request_duration = 'am'

        leave = leave_form.record
        self.assertEqual(leave.number_of_days, 0)
        self.assertEqual(leave.number_of_hours, 0)

    def test_single_attendance_on_morning_and_afternoon(self):
        calendar = self.env['resource.calendar'].create({
            'name': 'simple morning + afternoon',
            'attendance_ids': [(5, 0, 0),
                               (0, 0, {
                                   'hour_from': 8,
                                   'hour_to': 12,
                                   'dayofweek': '0',
                               }),
                               (0, 0, {
                                   'hour_from': 13,
                                   'hour_to': 17,
                                   'dayofweek': '0',
                               })]
        })

        employee = self.employee_emp
        employee.resource_calendar_id = calendar

        with Form(self.env['hr.leave'].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form_am:
            leave_form_am.work_entry_type_id = self.work_entry_type
            leave_form_am.request_date_from = date(2019, 9, 2)
            leave_form_am.request_date_to = date(2019, 9, 2)
            leave_form_am.request_duration = 'am'

            leave_form_am.save()  # need to be saved to have access to record
            self.assertEqual(leave_form_am.record.number_of_days, .5)
            self.assertEqual(leave_form_am.record.number_of_hours, 4)

        with Form(self.env['hr.leave'].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form_pm:
            leave_form_pm.work_entry_type_id = self.work_entry_type
            leave_form_pm.request_date_from = date(2019, 9, 2)
            leave_form_pm.request_date_to = date(2019, 9, 2)
            leave_form_pm.request_duration = 'pm'

            leave_form_pm.save()  # need to be saved to have access to record
            self.assertEqual(leave_form_pm.record.number_of_days, .5)
            self.assertEqual(leave_form_pm.record.number_of_hours, 4)

    def test_multiple_attendance_on_morning(self):
        calendar = self.env['resource.calendar'].create({
            'name': 'multi morning',
            'attendance_ids': [(5, 0, 0),
                               (0, 0, {
                                   'hour_from': 8,
                                   'hour_to': 10,
                                   'dayofweek': '0',
                               }),
                               (0, 0, {
                                   'hour_from': 10.25,
                                   'hour_to': 12.25,
                                   'dayofweek': '0',
                               }),
                               (0, 0, {
                                   'hour_from': 13,
                                   'hour_to': 17,
                                   'dayofweek': '0',
                               })]
        })
        employee = self.employee_emp
        employee.resource_calendar_id = calendar

        with Form(self.env['hr.leave'].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form_am:
            leave_form_am.work_entry_type_id = self.work_entry_type
            leave_form_am.request_date_from = date(2019, 9, 2)
            leave_form_am.request_date_to = date(2019, 9, 2)
            leave_form_am.request_duration = 'am'

            leave_form_am.save()  # need to be saved to have access to record
            self.assertEqual(leave_form_am.record.number_of_days, .5)
            self.assertEqual(leave_form_am.record.number_of_hours, 4)

        with Form(self.env['hr.leave'].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form_pm:
            leave_form_pm.work_entry_type_id = self.work_entry_type
            leave_form_pm.request_date_from = date(2019, 9, 2)
            leave_form_pm.request_date_to = date(2019, 9, 2)
            leave_form_pm.request_duration = 'pm'

            leave_form_pm.save()  # need to be saved to have access to record
            self.assertEqual(leave_form_pm.record.number_of_days, .5)
            self.assertEqual(leave_form_pm.record.number_of_hours, 4)

    def test_attendance_on_morning(self):
        calendar = self.env['resource.calendar'].create({
            'name': 'Morning only',
            'attendance_ids': [(5, 0, 0),
                               (0, 0, {
                                   'hour_from': 8,
                                   'hour_to': 16,
                                   'dayofweek': '0',
                               })],
        })
        employee = self.employee_emp
        employee.resource_calendar_id = calendar

        with Form(self.env['hr.leave'].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form_am:
            leave_form_am.work_entry_type_id = self.work_entry_type
            leave_form_am.request_date_from = date(2019, 9, 2)
            leave_form_am.request_date_to = date(2019, 9, 2)
            leave_form_am.request_duration = 'am'

            leave_form_am.save()  # need to be saved to have access to record
            self.assertEqual(leave_form_am.record.number_of_days, .5)
            self.assertEqual(leave_form_am.record.number_of_hours, 4)

        with (Form(self.env['hr.leave'].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form_pm):
            leave_form_pm.work_entry_type_id = self.work_entry_type
            leave_form_pm.request_date_from = date(2019, 9, 2)
            leave_form_pm.request_date_to = date(2019, 9, 2)
            leave_form_pm.request_duration = 'pm'

            leave_form_pm.save()  # need to be saved to have access to record
            self.assertEqual(leave_form_pm.record.number_of_days, .5)
            self.assertEqual(leave_form_pm.record.number_of_hours, 4)

    def test_attendance_full_day(self):
        calendar = self.env["resource.calendar"].create({
            "name": "Full Days",
            "attendance_ids": [
                Command.clear(),
                Command.create({
                    "hour_from": 8,
                    "hour_to": 16,
                    "dayofweek": "0",
                }),
            ],
        })
        employee = self.employee_emp
        employee.resource_calendar_id = calendar
        with Form(self.env["hr.leave"].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form_am:
            leave_form_am.work_entry_type_id = self.work_entry_type
            leave_form_am.request_date_from = date(2019, 9, 2)  # Monday
            leave_form_am.request_date_to = date(2019, 9, 2)  # Monday
            leave_form_am.request_duration = "am"

            leave_form_am.save()  # need to be saved to have access to record
            self.assertEqual(leave_form_am.record.number_of_days, 0.5)
            self.assertEqual(leave_form_am.record.number_of_hours, 4)
            # dates are checked in UTC that why -2
            self.assertEqual(leave_form_am.record.date_from, datetime(2019, 9, 2, 6, 0, 0))
            self.assertEqual(leave_form_am.record.date_to, datetime(2019, 9, 2, 10, 0, 0))

        with Form(self.env["hr.leave"].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form_pm:
            leave_form_pm.work_entry_type_id = self.work_entry_type
            leave_form_pm.request_date_from = date(2019, 9, 2)  # Monday
            leave_form_pm.request_date_to = date(2019, 9, 2)  # Monday
            leave_form_pm.request_duration = "pm"

            leave_form_pm.save()  # need to be saved to have access to record
            self.assertEqual(leave_form_pm.record.number_of_days, 0.5)
            self.assertEqual(leave_form_pm.record.number_of_hours, 4)
            # dates are checked in UTC that why -2
            self.assertEqual(leave_form_pm.record.date_from, datetime(2019, 9, 2, 10, 0, 0))
            self.assertEqual(leave_form_pm.record.date_to, datetime(2019, 9, 2, 14, 0, 0))

    def test_attendance_based_on_duration(self):
        calendar = self.env["resource.calendar"].create({
            "name": "Full Days",
            "attendance_ids": [
                Command.clear(),
                Command.create({
                    "duration_hours": 8,
                    "dayofweek": "0"}),
            ],
        })
        employee = self.employee_emp
        employee.resource_calendar_id = calendar
        with Form(self.env["hr.leave"].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form_am:
            leave_form_am.work_entry_type_id = self.work_entry_type
            leave_form_am.request_date_from = date(2019, 9, 2)  # Monday
            leave_form_am.request_date_to = date(2019, 9, 2)  # Monday
            leave_form_am.request_duration = "am"

            leave_form_am.save()  # need to be saved to have access to record
            self.assertEqual(leave_form_am.record.number_of_days, 0.5)
            self.assertEqual(leave_form_am.record.number_of_hours, 4)
            # dates are checked in UTC that why -2
            self.assertEqual(leave_form_am.record.date_from, datetime(2019, 9, 2, 6, 0, 0))
            self.assertEqual(leave_form_am.record.date_to, datetime(2019, 9, 2, 10, 0, 0))

        with Form(self.env["hr.leave"].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form_pm:
            leave_form_pm.work_entry_type_id = self.work_entry_type
            leave_form_pm.request_date_from = date(2019, 9, 2)  # Monday
            leave_form_pm.request_date_to = date(2019, 9, 2)  # Monday
            leave_form_pm.request_duration = "pm"

            leave_form_pm.save()  # need to be saved to have access to record
            self.assertEqual(leave_form_pm.record.number_of_days, 0.5)
            self.assertEqual(leave_form_pm.record.number_of_hours, 4)
            # dates are checked in UTC that why -2
            self.assertEqual(leave_form_pm.record.date_from, datetime(2019, 9, 2, 10, 0, 0))
            self.assertEqual(leave_form_pm.record.date_to, datetime(2019, 9, 2, 14, 0, 0))

    def test_attendance_based_on_duration_full_day(self):
        calendar = self.env["resource.calendar"].create({
            "name": "Full Days",
            "attendance_ids": [
                Command.clear(),
                Command.create({
                    "duration_hours": 6,  # hour_from: 9, hour_to: 15
                    "dayofweek": "0",
                }),
            ],
        })
        employee = self.employee_emp
        employee.resource_calendar_id = calendar
        with Form(self.env["hr.leave"].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form_am:
            leave_form_am.work_entry_type_id = self.work_entry_type
            leave_form_am.request_date_from = date(2019, 9, 2)  # Monday
            leave_form_am.request_date_to = date(2019, 9, 2)  # Monday
            leave_form_am.request_duration = "am"

            leave_form_am.save()    # need to be saved to have access to record
            self.assertEqual(leave_form_am.record.number_of_days, 0.5)
            self.assertEqual(leave_form_am.record.number_of_hours, 3)
            # dates are checked in UTC that why -2
            self.assertEqual(leave_form_am.record.date_from, datetime(2019, 9, 2, 7, 0, 0))
            self.assertEqual(leave_form_am.record.date_to, datetime(2019, 9, 2, 10, 0, 0))

        with Form(self.env["hr.leave"].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form_pm:
            leave_form_pm.work_entry_type_id = self.work_entry_type
            leave_form_pm.request_date_from = date(2019, 9, 2)
            leave_form_pm.request_date_to = date(2019, 9, 2)
            leave_form_pm.request_duration = "pm"

            leave_form_pm.save()    # need to be saved to have access to record
            self.assertEqual(leave_form_pm.record.number_of_days, 0.5)
            self.assertEqual(leave_form_pm.record.number_of_hours, 3)
            # dates are checked in UTC that why -2
            self.assertEqual(leave_form_pm.record.date_from, datetime(2019, 9, 2, 10, 0, 0))
            self.assertEqual(leave_form_pm.record.date_to, datetime(2019, 9, 2, 13, 0, 0))

    def test_time_off_half_day_duration_based_calendar(self):
        attendance_ids = []
        for dayofweek in ['0', '1', '2', '3', '4']:
            attendance_ids += [
                Command.create({
                    'dayofweek': dayofweek,
                    'duration_hours': 3.36,
                    'day_period': 'morning',
                }),
                Command.create({
                    'dayofweek': dayofweek,
                    'duration_hours': 3.36,
                    'day_period': 'afternoon',
                }),
            ]

        calendar = self.env['resource.calendar'].create({
            'name': 'Duration based calendar',
            'attendance_ids': attendance_ids,
        })
        employee = self.employee_emp
        employee.resource_calendar_id = calendar

        leave = self.env['hr.leave'].create({
            'name': 'Full week half day leave',
            'employee_id': employee.id,
            'work_entry_type_id': self.work_entry_type.id,
            'request_date_from': date(2026, 4, 20),
            'request_date_to': date(2026, 4, 24),
            'request_date_from_period': 'am',
            'request_date_to_period': 'pm',
        })

        self.assertEqual(leave.number_of_days, 5)

    def test_attendance_based_on_duration_multi_day_half_day(self):
        employee = self.employee_emp
        employee.resource_calendar_id = self.duration_based_calendar
        with Form(
            self.env["hr.leave"].with_context(default_employee_id=employee.id, leave_fast_create=True),
        ) as leave_form:
            leave_form.work_entry_type_id = self.work_entry_type
            leave_form.request_date_from = date(2019, 9, 2)  # Monday
            leave_form.request_date_to = date(2019, 9, 3)  # Tuesday

            leave_form.request_date_from_period = "am"
            leave_form.request_date_to_period = "am"

            leave_form.save()  # need to be saved to have access to record
            self.assertEqual(leave_form.record.number_of_days, 1.5)
            self.assertEqual(leave_form.record.number_of_hours, 12)

            leave_form.request_date_from_period = "pm"
            leave_form.request_date_to_period = "pm"

            leave_form.save()  # need to be saved to have access to record
            self.assertEqual(leave_form.record.number_of_days, 1.5)
            self.assertEqual(leave_form.record.number_of_hours, 12)

    def test_attendance_based_on_duration_multi_day_half_day_public_holiday(self):
        employee = self.employee_emp
        employee.resource_calendar_id = self.duration_based_calendar
        self.env['resource.calendar.leaves'].create({
            'name': 'Public Holiday',
            'date_from': datetime(2019, 9, 3, 0, 0, 0),  # Tuesday
            'date_to': datetime(2019, 9, 3, 23, 59, 59),
            'resource_id': False,
            'calendar_id': False,
            'company_id': employee.company_id.id,
        })
        with Form(
            self.env["hr.leave"].with_context(default_employee_id=employee.id, leave_fast_create=True),
        ) as leave_form:
            leave_form.work_entry_type_id = self.work_entry_type
            leave_form.request_date_from = date(2019, 9, 2)  # Monday
            leave_form.request_date_to = date(2019, 9, 3)  # Tuesday, public holiday

            leave_form.request_date_from_period = "am"
            leave_form.request_date_to_period = "am"

            leave_form.save()  # need to be saved to have access to record
            self.assertEqual(leave_form.record.number_of_days, 1)
            self.assertEqual(leave_form.record.number_of_hours, 8)

            leave_form.request_date_from_period = "pm"
            leave_form.request_date_to_period = "pm"

            leave_form.save()  # need to be saved to have access to record
            self.assertEqual(leave_form.record.number_of_days, 0.5)
            self.assertEqual(leave_form.record.number_of_hours, 4)

    def test_attendance_based_on_duration_multi_day_half_day_mixed_calendar(self):
        employee = self.employee_emp
        employee.resource_calendar_id = self.mixed_duration_and_fixed_calendar
        with Form(
            self.env["hr.leave"].with_context(default_employee_id=employee.id, leave_fast_create=True),
        ) as leave_form:
            leave_form.work_entry_type_id = self.work_entry_type
            leave_form.request_date_from = date(2019, 9, 2)  # Monday
            leave_form.request_date_to = date(2019, 9, 3)  # Tuesday

            leave_form.request_date_from_period = "am"
            leave_form.request_date_to_period = "am"

            leave_form.save()  # need to be saved to have access to record
            self.assertEqual(leave_form.record.number_of_days, 1.5)
            self.assertEqual(leave_form.record.number_of_hours, 13)

            leave_form.request_date_from_period = "pm"
            leave_form.request_date_to_period = "pm"

            leave_form.save()  # need to be saved to have access to record
            self.assertEqual(leave_form.record.number_of_days, 1.5)
            self.assertEqual(leave_form.record.number_of_hours, 12)

    def test_attendance_next_day(self):
        self.env.user.tz = 'Europe/Brussels'
        calendar = self.env['resource.calendar'].create({
            'name': 'auto next day',
            'attendance_ids': [(5, 0, 0),
                               (0, 0, {
                                   'hour_from': 8,
                                   'hour_to': 12,
                                   'dayofweek': '1',
                               })]
        })
        employee = self.employee_emp
        employee.resource_calendar_id = calendar

        with Form(self.env['hr.leave'].with_user(self.user_hrmanager).with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form:
            leave_form.work_entry_type_id = self.work_entry_type
            # does not work on mondays
            leave_form.request_date_from = date(2019, 9, 2)
            leave_form.request_date_to = date(2019, 9, 2)
            leave_form.request_duration = 'am'

        leave = leave_form.save()
        self.assertEqual(leave.number_of_days, 0)
        self.assertEqual(leave.number_of_hours, 0)
        self.assertEqual(leave.date_from, datetime(2019, 9, 2, 6, 0, 0))
        self.assertEqual(leave.date_to, datetime(2019, 9, 2, 10, 0, 0))

    def test_attendance_previous_day(self):
        self.env.user.tz = 'Europe/Brussels'
        calendar = self.env['resource.calendar'].create({
            'name': 'auto next day',
            'attendance_ids': [(5, 0, 0),
                               (0, 0, {
                                   'hour_from': 8,
                                   'hour_to': 12,
                                   'dayofweek': '0',
                               })]
        })
        employee = self.employee_emp
        employee.resource_calendar_id = calendar

        with Form(self.env['hr.leave'].with_user(self.user_hrmanager).with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form:
            leave_form.work_entry_type_id = self.work_entry_type
            # does not work on tuesdays
            leave_form.request_date_from = date(2019, 9, 3)
            leave_form.request_date_to = date(2019, 9, 3)
            leave_form.request_duration = 'am'

        leave = leave_form.save()
        self.assertEqual(leave.number_of_days, 0)
        self.assertEqual(leave.number_of_hours, 0)
        self.assertEqual(leave.date_from, datetime(2019, 9, 3, 6, 0, 0))
        self.assertEqual(leave.date_to, datetime(2019, 9, 3, 10, 0, 0))

    def test_variable_calendar(self):
        # The difference in hours between the calendar and the result in this test is due to the timezones.
        # Times in the calendars do not have a timezone. The same hour in the user's timezone is 2 hours before the one in calendar.
        self.env.user.tz = 'Europe/Brussels'
        calendar = self.env['resource.calendar'].create({
            'name': 'auto next day',
            'calendar_type': 'variable',
            'hours_per_day': 6.28,
            'days_per_week': 7,
            'hours_per_week': 40,
            'attendance_ids': [
                (5, 0, 0),
                (0, 0, {
                    'date': date(1, 1, 1),
                    'hour_from': 8,
                    'hour_to': 12,
                    'recurrency': True,
                    'recurrency_interval': 2,
                    'recurrency_type': 'weeks',
                }),
                *[(0, 0, {
                    'date': date(1, 1, 2) + timedelta(days=d),
                    'hour_from': 8,
                    'hour_to': 16,
                    'recurrency': True,
                    'recurrency_interval': 2,
                    'recurrency_type': 'weeks',
                }) for d in range(6)],
                (0, 0, {
                    'date': date(1, 1, 8),
                    'hour_from': 10,
                    'hour_to': 12,
                    'recurrency': True,
                    'recurrency_interval': 2,
                    'recurrency_type': 'weeks',
                }),
                *[(0, 0, {
                    'date': date(1, 1, 9) + timedelta(days=d),
                    'hour_from': 8,
                    'hour_to': 16,
                    'recurrency': True,
                    'recurrency_interval': 2,
                    'recurrency_type': 'weeks',
                }) for d in range(6)],
            ],
        })
        employee = self.employee_emp
        employee.resource_calendar_id = calendar

        with Form(self.env['hr.leave'].with_context(default_employee_id=employee.id)) as leave_form:
            leave_form.work_entry_type_id = self.work_entry_type
            # even week, works 2 hours
            leave_form.request_date_from = date(2019, 9, 2)
            leave_form.request_date_to = date(2019, 9, 2)
            leave_form.request_duration = 'am'

        leave = leave_form.record
        self.assertEqual(leave.number_of_days, 0.5)
        self.assertEqual(leave.number_of_hours, 2)
        self.assertEqual(leave.date_from, datetime(2019, 9, 2, 8, 0, 0))
        self.assertEqual(leave.date_to, datetime(2019, 9, 2, 10, 0, 0))

        with Form(self.env['hr.leave'].with_context(default_employee_id=employee.id)) as leave_form:
            leave_form.work_entry_type_id = self.work_entry_type
            # odd week, works 4 hours
            leave_form.request_date_from = date(2019, 9, 9)
            leave_form.request_date_to = date(2019, 9, 9)
            leave_form.request_duration = 'am'

        leave = leave_form.record
        self.assertEqual(leave.number_of_days, 0.5)
        self.assertEqual(leave.number_of_hours, 4)
        self.assertEqual(leave.date_from, datetime(2019, 9, 9, 6, 0, 0))
        self.assertEqual(leave.date_to, datetime(2019, 9, 9, 10, 0, 0))

    def test_variable_calendar_next_week(self):
        # The difference in hours between the calendar and the result in this test is due to the timezones.
        # Times in the calendars do not have a timezone. The same hour in the user's timezone is 2 hours before the one in calendar.
        self.env.user.tz = 'Europe/Brussels'
        calendar = self.env['resource.calendar'].create({
            'name': 'auto next day',
            'calendar_type': 'variable',
            'attendance_ids': [(5, 0, 0),
                               (0, 0, {'date': datetime(2019, 9, 9), 'hour_from': 8, 'hour_to': 12})],
        })
        employee = self.employee_emp
        employee.resource_calendar_id = calendar

        with Form(self.env['hr.leave'].with_context(default_employee_id=employee.id, leave_fast_create=True)) as leave_form:
            leave_form.work_entry_type_id = self.work_entry_type
            # even week, does not work
            leave_form.request_date_from = date(2019, 9, 2)
            leave_form.request_date_to = date(2019, 9, 2)
            leave_form.request_duration = 'am'

        leave = leave_form.record
        self.assertEqual(leave.number_of_days, 0)
        self.assertEqual(leave.number_of_hours, 0)
        self.assertEqual(leave.date_from, datetime(2019, 9, 2, 6, 0, 0))
        self.assertEqual(leave.date_to, datetime(2019, 9, 2, 10, 0, 0))
