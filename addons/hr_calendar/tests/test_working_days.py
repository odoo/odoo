# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from odoo import Command

from odoo.tests import tagged

from odoo.addons.hr_calendar.tests.common import TestHrContractCalendarCommon


@tagged("work_days", "event_interval", "work_hours", "at_install", "-post_install")  # LEGACY at_install
class TestWorkingDaysWithVersion(TestHrContractCalendarCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()


    def test_flexible_employee_is_available_in_the_middle_of_a_day(self):
        self.env.user.company_id = self.company_A
        self.contractD.resource_calendar_id = self.calendar_flexible

        work_days = self.env["res.partner"]._get_unusual_days(
            [self.partnerD.id],
            datetime(2023, 12, 25).isoformat(),
            datetime(2023, 12, 31).isoformat(),
        )
        expected_days = {
            "2023-12-25": False,  # Monday
            "2023-12-26": False,  # Tuesday
            "2023-12-27": False,  # Wednesday
            "2023-12-28": False,  # Thursday
            "2023-12-29": False,  # Friday
            "2023-12-30": False,  # Saturday
            "2023-12-31": False,  # Sunday
        }

        self.assertEqual(
            work_days,
            expected_days,
        )


    def test_fully_flexible_employee_is_always_available(self):
        self.env.user.company_id = self.company_A
        self.contractD.resource_calendar_id = self.calendar_fully_flexible

        work_days = self.env["res.partner"]._get_unusual_days(
            [self.partnerD.id],
            datetime(2023, 12, 25).isoformat(),
            datetime(2023, 12, 31).isoformat(),
        )
        expected_days = {
            "2023-12-25": False,  # Monday
            "2023-12-26": False,  # Tuesday
            "2023-12-27": False,  # Wednesday
            "2023-12-28": False,  # Thursday
            "2023-12-29": False,  # Friday
            "2023-12-30": False,  # Saturday
            "2023-12-31": False,  # Sunday
        }

        self.assertEqual(
            work_days,
            expected_days,
        )


    def test_get_unusual_days_when_employee_belongs_to_other_company(self):
        """
        Assert that an employee is not available when their company is not selected.
        """
        self.employeeA_company_B.user_id = self.env.user
        unusual_days = self.env["res.partner"].with_context(
            allowed_company_ids=[self.env.company.id],
        )._get_unusual_days(
            [self.env.user.partner_id.id],
            datetime(2026, 7, 20).isoformat(),
            datetime(2026, 7, 20).isoformat(),
        )

        self.assertEqual(unusual_days, {"2026-07-20": True})  # Monday

    def test_allday_event_during_working_day(self):
        self.company_A.resource_calendar_id = self.calendar_35h
        event = self.env['calendar.event'].with_context(company_id=self.company_A.id).create([
            {
                'start': datetime(2024, 7, 12),
                'stop': datetime(2024, 7, 12, 23, 59, 59),
                'allday': True,
                'name': "Event 1"
            }
        ])
        result = event._get_events_interval()
        self.assertEqual(result.get(event)._items, [
            (
                datetime(2024, 7, 12, 8, 0, 0).replace(tzinfo=ZoneInfo('Europe/Brussels')),
                datetime(2024, 7, 12, 12, 0, 0).replace(tzinfo=ZoneInfo('Europe/Brussels')),
                self.env['resource.calendar']
            ),
            (
                datetime(2024, 7, 12, 13, 0, 0).replace(tzinfo=ZoneInfo('Europe/Brussels')),
                datetime(2024, 7, 12, 16, 0, 0).replace(tzinfo=ZoneInfo('Europe/Brussels')),
                self.env['resource.calendar']
            )
        ])

    def test_allday_event_during_no_working_day(self):
        """
        An allday event is calculated using the company's calendar. If the event is scheduled on a day when the company
        is closed, the duration of the event will be set to zero.
        """
        self.company_A.resource_calendar_id = self.calendar_35h

        # A : Saturday
        # B : Friday - Saturday
        # C : Sunday - Monday
        # D : Friday - Saturday - Sunday - Monday
        events = self.env['calendar.event'].with_context(company_id=self.company_A.id).create([
            {
                'start': datetime(2024, 7, 13),
                'stop': datetime(2024, 7, 13, 23, 59, 59),
                'allday': True,
                'name': "Event A"
            },
            {
                'start': datetime(2024, 7, 12),
                'stop': datetime(2024, 7, 13, 23, 59, 59),
                'allday': True,
                'name': "Event B"
            },
            {
                'start': datetime(2024, 7, 14),
                'stop': datetime(2024, 7, 15, 23, 59, 59),
                'allday': True,
                'name': "Event C"
            },
            {
                'start': datetime(2024, 7, 12),
                'stop': datetime(2024, 7, 15, 23, 59, 59),
                'allday': True,
                'name': "Event D"
            }
        ])
        result = events._get_events_interval()
        for interval in result.values():
            self.assertEqual(interval._items, [])

    def test_working_hours_split_correctly_with_negative_difference_in_timezones(self):
        """
        The working hours of a calendar are localized to the "viewer's"/currently logged in user's timezone.
        if employee A starts working at 08:00 in the timezone GMT+5 and employee B, working in timezone GMT+1, views the
        calendar they will see employee A starting at 04:00 as the difference between the two timezones is -4 hours and
        08:00 + (-4hrs) is 04:00.
        Additionally if a localization makes the workday of employee A start "yesterday" or ends "tomorrow", the working
        hours should be split across the "yesterday", "today" and "tomorrow" depending on the scenario.
        """
        self.contractD.resource_calendar_id = self.sunday_morning_calendar
        self.contractD.tz = "Asia/Ashgabat"
        # "viewer"/self.env.user.tz = "Etc/GMT+1"
        work_hours = self.env["res.partner"].get_working_hours_for_all_attendees(
            self.partnerD.ids,
            datetime(2023, 12, 29).isoformat(),  # Friday
            datetime(2024, 1, 1).isoformat(),  # Monday
        )
        # sunday_morning_calendar.tz = GMT+5, viewers_calendar.tz = GMT +1, difference = 4 hours "back in time"
        expected_hours = [
            {"daysOfWeek": [6], "startTime": "20:00", "endTime": "23:59"},  # Saturday
            {"daysOfWeek": [0], "startTime": "00:00", "endTime": "04:00"},  # Sunday
        ]
        self.assertEqual(work_hours, expected_hours)

    def test_working_hours_with_employee_without_contract(self):
        self.env.user.company_id = self.company_A
        self.env.user.company_ids = [self.company_A.id]
        date_from = datetime(2023, 12, 25).isoformat()
        date_to = datetime(2023, 12, 31).isoformat()

        work_hours_a = self.env['res.partner'].get_working_hours_for_all_attendees(
            [self.partnerA.id], date_from, date_to
        )
        self.assertTrue(work_hours_a)
        work_hours_a_e = self.env['res.partner'].get_working_hours_for_all_attendees(
            [self.partnerA.id, self.partnerE.id], date_from, date_to
        )
        # Employee E doesn't have a contract: no known schedule, so E is ignored and only A's working hours are displayed.
        self.assertEqual(work_hours_a, work_hours_a_e)

        work_hours_e = self.env['res.partner'].get_working_hours_for_all_attendees(
            [self.partnerE.id], date_from, date_to
        )
        # Employee E doesn't have a contract
        self.assertEqual(work_hours_e, [])

    def test_fully_flexible_employee_is_always_available_working_hours(self):
        self.env.user.company_id = self.company_A
        self.contractD.resource_calendar_id = self.calendar_fully_flexible

        work_hours = self.env["res.partner"].get_working_hours_for_all_attendees(
            [self.partnerD.id],
            datetime(2023, 12, 25).isoformat(),
            datetime(2023, 12, 31).isoformat(),
        )
        expected_hours = [
            {"daysOfWeek": [1], "startTime": "00:00", "endTime": "23:59"},  # Monday
            {"daysOfWeek": [2], "startTime": "00:00", "endTime": "23:59"},  # Tuesday
            {"daysOfWeek": [3], "startTime": "00:00", "endTime": "23:59"},  # Wednesday
            {"daysOfWeek": [4], "startTime": "00:00", "endTime": "23:59"},  # Thursday
            {"daysOfWeek": [5], "startTime": "00:00", "endTime": "23:59"},  # Friday
            {"daysOfWeek": [6], "startTime": "00:00", "endTime": "23:59"},  # Saturday
            {"daysOfWeek": [0], "startTime": "00:00", "endTime": "23:59"},  # Sunday
        ]

        self.assertEqual(
            work_hours,
            expected_hours,
        )

    def test_partner_on_leave_with_calendar_leave(self):
        """Check that resource leaves are correctly reflected in the unavailable_partner_ids field.
        Overlapping times between the leave time of an employee and the meeting should add the partner
        to the list of unavailable partners.
        """
        event_date = datetime(2023, 12, 28, 9, 0, 0)
        calendar_event = self.env["calendar.event"].create({
            "name": "Meeting 1",
            "start": event_date,
            "stop": event_date + timedelta(hours=2),
            "partner_ids": [(4, self.partnerD.id)],
        })

        self.assertFalse(calendar_event.unavailable_partner_ids)

        _leave = self.env["resource.calendar.leaves"].create({
            "calendar_id": self.calendar_35h.id,
            "date_from": event_date,
            "date_to": event_date + timedelta(hours=2),
            "name": "Casual Leave",
        })

        calendar_event.invalidate_recordset()
        self.assertEqual(calendar_event.unavailable_partner_ids, self.partnerD)
