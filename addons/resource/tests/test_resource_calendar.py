# Part of Odoo. See LICENSE file for full copyright and licensing details.
import pytz
from datetime import datetime

from odoo.fields import Command
from odoo.tests import Form, TransactionCase


class TestResourceCalendar(TransactionCase):

    def test_fully_flexible_attendance_interval_duration(self):
        """
        Test that the duration of a fully flexible attendance interval is correctly computed.
        """
        calendar = self.env['resource.calendar'].create({
            'name': 'Standard Calendar',
            'two_weeks_calendar': False,
        })
        resource = self.env['resource.resource'].create({
            'name': 'Wade Wilson',
            'calendar_id': False,  # Fully-flexible because no calendar is set
            'tz': 'America/New_York',  # -04:00 UTC offset in the summer
        })
        self.env['resource.calendar.attendance'].create({
            'name': 'TEMP',
            'calendar_id': calendar.id,
            'dayofweek': '2',  # Wednesday
            'hour_from': 14,   # 18:00 UTC
            'hour_to': 17,     # 21:00 UTC
        })
        UTC = pytz.timezone('UTC')
        start_dt = datetime(2025, 6, 4, 18, 0, 0).astimezone(UTC)
        end_dt = datetime(2025, 6, 4, 21, 0, 0).astimezone(UTC)
        result_per_resource_id = calendar._attendance_intervals_batch(
            start_dt, end_dt, resource
        )
        start, end, attendance = result_per_resource_id[resource.id]._items[0]
        # For a flexible resource, we expect the output times to match the
        # input times exactly, since the resource has no fixed calendar.
        # Further, the dummy attendance that is created should have a duration
        # equal to the difference between the start and end times.
        self.assertEqual(start, start_dt, "Output start time should match the input start time")
        self.assertEqual(end, end_dt, "Output end time should match the input end time")
        self.assertEqual(attendance.duration_hours, 3.0, "Attendance duration should be 3 hours")
        self.assertEqual(attendance.duration_days, 0.125, "Attendance duration should be 0.125 days (3 hours)")

    def test_flexible_calendar_attendance_interval_duration(self):
        """
        Test that the duration of an attendance interval for flexible calendar is correctly computed.
        """
        flexible_calendar = self.env['resource.calendar'].create({
            'name': 'Flexible Calendar',
            'hours_per_day': 7.0,
            'hours_per_week': 30,
            'full_time_required_hours': 30,
            'flexible_hours': True,
            'tz': 'UTC',
        })

        # Case 1: get attendances for the full week.
        # Expected: 7-7-7-7-2 (30 hours total)
        expected_hours = [7, 7, 7, 7, 2]

        start_dt = datetime(2025, 6, 2, 0, 0, 0).astimezone(pytz.UTC)
        end_dt = datetime(2025, 6, 7, 23, 59, 59).astimezone(pytz.UTC)
        result_per_resource_id = flexible_calendar._attendance_intervals_batch(
            start_dt, end_dt
        )
        self.assertEqual(expected_hours, [(end - start).total_seconds() / 3600 for start, end, dummy_attendance in result_per_resource_id[0]._items])
        self.assertEqual(expected_hours, [dummy_attendance.duration_hours for start, end, dummy_attendance in result_per_resource_id[0]._items])

        # Case 2: check attendances are all contained between start_dt and end_dt
        start_dt = datetime(2025, 6, 2, 11, 0, 0).astimezone(pytz.UTC)
        end_dt = datetime(2025, 6, 7, 13, 0, 0).astimezone(pytz.UTC)
        result_per_resource_id = flexible_calendar._attendance_intervals_batch(
            start_dt, end_dt
        )

        self.assertTrue(start_dt <= result_per_resource_id[0]._items[0][0], "First attendance interval should not start before start_dt")
        self.assertTrue(end_dt >= result_per_resource_id[0]._items[4][1], "Last attendance interval should not end after end_dt")

    def test_public_holiday_calendar_no_company(self):
        self.env['resource.calendar.leaves'].create([{
            'name': "Public Holiday for company",
            'company_id': self.env.company.id,
            'date_from': datetime(2019, 5, 29, 0, 0, 0),
            'date_to': datetime(2019, 5, 30, 0, 0, 0),
            'resource_id': False,
            'time_type': "leave",
        }])
        calendar = self.env['resource.calendar'].create({
            'name': '40 hours/week',
            'hours_per_day': 8,
            'full_time_required_hours': 40,
        })
        calendar.company_id = False
        date_from = datetime(2019, 5, 27, 0, 0, 0).astimezone(pytz.UTC)
        date_to = datetime(2019, 5, 31, 23, 59, 59).astimezone(pytz.UTC)
        days = calendar._get_unusual_days(date_from, date_to, self.env.company)
        expected_res = {
            '2019-05-27': False,
            '2019-05-28': False,
            '2019-05-29': True,
            '2019-05-30': False,
            '2019-05-31': False,
        }
        self.assertEqual(days, expected_res)

    def test_company_leave_applies_to_resource_without_company(self):
        """ A time off set on no resource blocks resources that have no company. """
        calendar = self.env['resource.calendar'].create({
            'name': 'Tennis Courts',
            'company_id': False,
            'tz': 'UTC',
            'attendance_ids': [Command.clear()] + [
                Command.create({
                    'name': 'Day %s' % weekday,
                    'dayofweek': str(weekday),
                    'hour_from': 8,
                    'hour_to': 18,
                })
                for weekday in range(5)
            ],
        })
        resource = self.env['resource.resource'].create({
            'name': 'Court 1',
            'company_id': False,
            'calendar_id': calendar.id,
            'tz': 'UTC',
        })
        # Wednesday 10:00 -> 12:00, inside the working hours of the calendar
        date_from = datetime(2019, 5, 29, 10, 0, 0).astimezone(pytz.UTC)
        date_to = datetime(2019, 5, 29, 12, 0, 0).astimezone(pytz.UTC)

        work_intervals = calendar._work_intervals_batch(date_from, date_to, resource)
        self.assertTrue(work_intervals[resource.id], "the resource should work before any time off is created")

        leave = self.env['resource.calendar.leaves'].create({
            'name': 'Closed for holidays',
            'calendar_id': calendar.id,
            'date_from': datetime(2019, 5, 29, 8, 0, 0),
            'date_to': datetime(2019, 5, 29, 18, 0, 0),
        })
        self.assertEqual(leave.company_id, self.env.company, "a time off on a calendar without company falls back on the current company")

        work_intervals = calendar._work_intervals_batch(date_from, date_to, resource)
        self.assertFalse(work_intervals[resource.id], "the resource should be off, its lack of company should not discard the time off")

    def test_company_leave_skips_resource_of_another_company(self):
        """ A time off of a company, set on no resource, does not block a resource of another company. """
        other_company = self.env['res.company'].create({'name': 'Other Company'})
        calendar = self.env['resource.calendar'].create({
            'name': 'Tennis Courts',
            'company_id': False,
            'tz': 'UTC',
        })
        resource = self.env['resource.resource'].create({
            'name': 'Court 1',
            'company_id': self.env.company.id,
            'calendar_id': calendar.id,
            'tz': 'UTC',
        })
        leave = self.env['resource.calendar.leaves'].with_company(other_company).create({
            'name': 'Closed for holidays',
            'calendar_id': False,
            'date_from': datetime(2019, 5, 29, 8, 0, 0),
            'date_to': datetime(2019, 5, 29, 18, 0, 0),
        })
        self.assertEqual(leave.company_id, other_company)
        date_from = datetime(2019, 5, 29, 10, 0, 0).astimezone(pytz.UTC)
        date_to = datetime(2019, 5, 29, 12, 0, 0).astimezone(pytz.UTC)
        leave_intervals = calendar._leave_intervals_batch(date_from, date_to, resource)
        self.assertFalse(leave_intervals[resource.id], "the time off of another company should not apply")

    def test_calendar_leave_applies_to_resource_of_another_calendar(self):
        """ A time off set on no resource and on a calendar applies when this calendar is computed for a resource of another calendar. """
        calendar, other_calendar = self.env['resource.calendar'].create([
            {'name': 'Tennis Courts', 'company_id': False, 'tz': 'UTC'},
            {'name': 'Padel Courts', 'company_id': False, 'tz': 'UTC'},
        ])
        resource = self.env['resource.resource'].create({
            'name': 'Court 1',
            'company_id': False,
            'calendar_id': other_calendar.id,
            'tz': 'UTC',
        })
        self.env['resource.calendar.leaves'].create({
            'name': 'Closed for holidays',
            'calendar_id': calendar.id,
            'date_from': datetime(2019, 5, 29, 8, 0, 0),
            'date_to': datetime(2019, 5, 29, 18, 0, 0),
        })
        date_from = datetime(2019, 5, 29, 10, 0, 0).astimezone(pytz.UTC)
        date_to = datetime(2019, 5, 29, 12, 0, 0).astimezone(pytz.UTC)
        leave_intervals = calendar._leave_intervals_batch(date_from, date_to, resource)
        self.assertTrue(leave_intervals[resource.id], "the time off of the computed calendar should apply")
        leave_intervals = other_calendar._leave_intervals_batch(date_from, date_to, resource)
        self.assertFalse(leave_intervals[resource.id], "the time off of another calendar should not apply")

    def test_resource_calendar_form_view(self):
        calendar = self.env['resource.calendar'].create({
            'name': 'Test calendar',
            'attendance_ids': [(5, 0, 0),
                               (0, 0, {
                                   'name': 'Monday',
                                   'hour_from': 8,
                                   'hour_to': 16,
                                   'day_period': 'full_day',
                                   'dayofweek': '0',
                               }),
                               (0, 0, {
                                   'name': 'Tuesday',
                                   'hour_from': 8,
                                   'hour_to': 16,
                                   'day_period': 'full_day',
                                   'dayofweek': '1',
                               }),
                               (0, 0, {
                                   'name': 'Wednesday',
                                   'hour_from': 8,
                                   'hour_to': 16,
                                   'day_period': 'full_day',
                                   'dayofweek': '2',
                               })],
        })
        calendar_form = Form(calendar)

        self.assertEqual(calendar_form.hours_per_day, 8)
        self.assertEqual(calendar_form.hours_per_week, 24)

        with calendar_form.attendance_ids.edit(0) as line_form:
            line_form.hour_from = 11
        line_form.save()

        # The calendar form values should be recomputed
        self.assertEqual(calendar_form.hours_per_day, 7)
        self.assertEqual(calendar_form.hours_per_week, 21)

        calendar_form.save()
        self.assertEqual(calendar.hours_per_day, 7)
        self.assertEqual(calendar.hours_per_week, 21)

    def test_resource_calendar_form_view_duration_based(self):
        calendar = self.env['resource.calendar'].create({
            'name': 'Test calendar',
            'attendance_ids': [(5, 0, 0),
                               (0, 0, {
                                   'name': 'Monday',
                                   'hour_from': 8,
                                   'hour_to': 16,
                                   'day_period': 'full_day',
                                   'dayofweek': '0',
                               }),
                               (0, 0, {
                                   'name': 'Tuesday',
                                   'hour_from': 8,
                                   'hour_to': 16,
                                   'day_period': 'full_day',
                                   'dayofweek': '1',
                               }),
                               (0, 0, {
                                   'name': 'Wednesday',
                                   'hour_from': 8,
                                   'hour_to': 16,
                                   'day_period': 'full_day',
                                   'dayofweek': '2',
                               })],
        })
        calendar.duration_based = True
        calendar_form = Form(calendar)

        self.assertEqual(calendar_form.hours_per_day, 8)
        self.assertEqual(calendar_form.hours_per_week, 24)

        with calendar_form.attendance_ids.edit(0) as line_form:
            line_form.duration_hours = 5
        line_form.save()

        # The calendar form values should be recomputed
        self.assertEqual(calendar_form.hours_per_day, 7)
        self.assertEqual(calendar_form.hours_per_week, 21)

        calendar_form.save()
        self.assertEqual(calendar.hours_per_day, 7)
        self.assertEqual(calendar.hours_per_week, 21)

    def test_duration_based_average_hours(self):
        """Checks that the average hours for days and weeks are correctly computed when the option Define Amount of
        Hours per Day has been checked."""
        calendar = self.env['resource.calendar'].create({
            'name': 'Duration based Calendar',
            'attendance_ids': False,
            'duration_based': True,
        })
        with Form(calendar) as form:
            with form.attendance_ids.new() as monday_attendance:
                monday_attendance.name = 'Mon'
                monday_attendance.dayofweek = '0'
                monday_attendance.day_period = 'full_day'
                monday_attendance.duration_hours = 4.0

            with form.attendance_ids.new() as tuesday_attendance:
                tuesday_attendance.name = 'Tue'
                tuesday_attendance.dayofweek = '1'
                tuesday_attendance.day_period = 'full_day'
                tuesday_attendance.duration_hours = 4.0

            with form.attendance_ids.new() as wednesday_attendance:
                wednesday_attendance.name = 'Wed'
                wednesday_attendance.dayofweek = '2'
                wednesday_attendance.day_period = 'full_day'
                wednesday_attendance.duration_hours = 4.0
            self.assertEqual(
                (form.hours_per_week, form.hours_per_day),
                (12, 4),
            )

    def test_create_WS_when_company_two_weeks_calendar(self):
        self.env.company.resource_calendar_id = False

        calendar_two_week = self.env['resource.calendar'].create({
            'name': 'Company Calendar',
        })

        calendar_two_week.company_id.resource_calendar_id = calendar_two_week
        calendar_two_week.switch_calendar_type()

        with Form(self.env['resource.calendar']) as calendar:
            calendar.save()
            self.assertEqual(len(calendar.attendance_ids_1st_week), 16)
            self.assertEqual(len(calendar.attendance_ids_2nd_week), 16)
            self.assertTrue(calendar.two_weeks_calendar)

    def test_duration_switch_keeps_company_hours_on_two_weeks_calendar(self):
        company_calendar = self.env.company.resource_calendar_id
        company_calendar.attendance_ids.filtered(lambda a: a.day_period != 'morning').unlink()
        company_calendar.attendance_ids.write({'hour_from': 9, 'hour_to': 18})
        self.assertFalse(company_calendar.two_weeks_calendar)

        calendar = self.env['resource.calendar'].create({
            'name': 'Two Weeks Calendar',
            'attendance_ids': self.env['resource.calendar']._get_default_attendance_ids(self.env.company),
        })
        calendar.switch_calendar_type()
        calendar.switch_based_on_duration()  # based on duration
        calendar.switch_based_on_duration()  # back to fixed hours

        self.assertEqual(
            set(calendar.attendance_ids.filtered(lambda a: not a.display_type).mapped(
                lambda a: (a.hour_from, a.hour_to))),
            {(9.0, 18.0)},
            "the working hours of the company calendar must be restored, not the default ones",
        )

    def test_company_change_attendance_persistence(self):
        """
        Test to ensure that altering the company does not wipe the current schedule.
        """
        work_schedule = self.env['resource.calendar'].create({
            'name': 'Test Work Schedule',
            'company_id': False,
            'attendance_ids': False
        })
        attendance_1 = self.env['resource.calendar.attendance'].create({
            'name': 'Attendance 1',
            'calendar_id': work_schedule.id,
            'dayofweek': '1',
            'hour_from': 8,
            'hour_to': 17,
        })
        self.env.user.group_ids += self.env.ref('base.group_multi_company')
        with Form(work_schedule) as form:
            form.company_id = self.env.company

        self.assertEqual(work_schedule.attendance_ids, attendance_1)

    def test_company_change_fills_empty_schedule(self):
        """
        A schedule without attendances gets the ones of its new company's
        schedule when the company is changed.
        """
        company = self.env['res.company'].create({'name': 'Company B'})
        company_attendances = company.resource_calendar_id.attendance_ids
        self.assertTrue(company_attendances)
        work_schedule = self.env['resource.calendar'].create({
            'name': 'Empty Work Schedule',
            'company_id': False,
            'attendance_ids': False,
        })
        self.assertFalse(work_schedule.attendance_ids)
        self.env.user.group_ids += self.env.ref('base.group_multi_company')
        self.env.user.company_ids += company
        with Form(work_schedule.with_context(allowed_company_ids=(self.env.company + company).ids)) as form:
            form.company_id = company

        self.assertEqual(
            work_schedule.attendance_ids.mapped(lambda a: (a.dayofweek, a.hour_from, a.hour_to)),
            company_attendances.mapped(lambda a: (a.dayofweek, a.hour_from, a.hour_to)),
        )
