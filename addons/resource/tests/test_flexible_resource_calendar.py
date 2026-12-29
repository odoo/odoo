# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime, date, UTC

from odoo.tests.common import tagged, TransactionCase
from odoo.tools.intervals import Intervals


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestFlexibleResourceCalendar(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        fully_flex_calendar, flex_calendar = cls.env['resource.calendar'].create([{
            'name': 'Fully Flexible Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 0,
            'hours_per_day': 0,
        }, {
            'name': 'Flexible Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 40,
            'hours_per_day': 8.0,
        }])
        cls.fully_flex_resource, cls.flex_resource = cls.env['resource.resource'].create([{
            'name': 'Wade Wilson',
            'calendar_id': fully_flex_calendar.id,
            'tz': 'UTC',
        }, {
            'name': 'Wade Wilson',
            'calendar_id': flex_calendar.id,
            'tz': 'UTC',
        }])

        cls.env['resource.calendar.leaves'].create([
            {
                'resource_id': cls.flex_resource.id,
                'date_from': datetime(2025, 7, 29, 8),
                'date_to': datetime(2025, 7, 29, 17),
            },
            {
                'resource_id': cls.flex_resource.id,
                'date_from': datetime(2025, 7, 31, 8),
                'date_to': datetime(2025, 8, 1, 17),
            },
            {
                'resource_id': cls.fully_flex_resource.id,
                'date_from': datetime(2025, 7, 29, 8),
                'date_to': datetime(2025, 7, 29, 17),
            },
            {
                'resource_id': cls.fully_flex_resource.id,
                'date_from': datetime(2025, 7, 31, 8),
                'date_to': datetime(2025, 8, 1, 17),
            },
            {
                'calendar_id': False,
                'date_from': datetime(2025, 8, 4, 8),
                'date_to': datetime(2025, 8, 4, 17),
            },
            {
                'calendar_id': False,
                'date_from': datetime(2025, 8, 5, 8),
                'date_to': datetime(2025, 8, 5, 17),
            },
        ])

        cls.resources = cls.flex_resource | cls.fully_flex_resource

    def test_flexible_resource_hours_per_week(self):
        # create a standard 40h/week calendar and make it the company's default
        cal_40 = self.env['resource.calendar'].create({
            'name': 'Company 40h',
            'hours_per_week': 40.0,
            'full_time_required_hours': 40.0,
            'attendance_ids': [
                (0, 0, {'dayofweek': str(d), 'hour_from': 9.0, 'hour_to': 17.0})
                for d in range(5)  # Monday to Friday 8h
            ],
        })
        self.env.company.resource_calendar_id = cal_40
        flex_calendar = self.env['resource.calendar'].create({
            'name': 'Flexible Part Time Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 38.0,
            'hours_per_day': 7.6,
        })
        resource = self.env['resource.resource'].create({
            'name': 'flexpt',
            'tz': 'UTC',
            'calendar_id': flex_calendar.id,
        })
        start_dt = datetime(2025, 7, 28).astimezone(UTC)
        end_dt = datetime(2025, 8, 3).astimezone(UTC)
        work_intervals, hours_per_day, hours_per_week = resource._get_flexible_resource_valid_work_intervals(start_dt, end_dt)
        hours = resource._get_flexible_resource_work_hours(work_intervals[resource.id], hours_per_day[resource.id], hours_per_week[resource.id])
        self.assertAlmostEqual(hours, 38.0, 2)
        self.assertAlmostEqual(hours_per_week[resource.id][2025, 31], 38.0, 2)

    def test_flexible_attendances_without_hours_per_day(self):
        """Without hours per day, a flexible calendar spreads its hours per week over the 7 days."""
        resource = self.env['resource.resource'].create({
            'name': 'No daily target',
            'tz': 'UTC',
            'calendar_id': self.env['resource.calendar'].create({
                'name': 'Flexible 38h/week',
                'calendar_type': 'undefined',
                'attendance_ids': [],
                'hours_per_week': 38,
                'hours_per_day': 0,
            }).id,
        })
        self.assertFalse(resource.calendar_id.hours_per_day)

        attendances = resource._attendance_intervals(datetime(2025, 7, 28, tzinfo=UTC), datetime(2025, 8, 4, tzinfo=UTC))[resource]
        self.assertEqual([start.date() for start, _stop, _attendance in attendances], [date(2025, 7, day) for day in range(28, 32)] + [date(2025, 8, day) for day in range(1, 4)])
        for start, stop, _attendance in attendances:
            self.assertAlmostEqual((stop - start).total_seconds() / 3600, 38 / 7, places=4)

    def test_flexible_resource_work_intervals(self):
        start_dt = datetime(2025, 7, 28).astimezone(UTC)
        end_dt = datetime(2025, 8, 3, 17, 0).astimezone(UTC)

        work_intervals, hours_per_day, hours_per_week = self.resources._get_flexible_resource_valid_work_intervals(start_dt, end_dt)

        self.maxDiff = None
        for resource in self.resources:
            self.assertEqual(work_intervals[resource.id]._items, [
                (datetime(2025, 7, 28, 0, 0, tzinfo=UTC), datetime(2025, 7, 28, 23, 59, 59, 999999, tzinfo=UTC), self.env['resource.calendar.attendance']),
                (datetime(2025, 7, 30, 0, 0, tzinfo=UTC), datetime(2025, 7, 30, 23, 59, 59, 999999, tzinfo=UTC), self.env['resource.calendar.attendance']),
                (datetime(2025, 8, 2, 0, 0, tzinfo=UTC), datetime(2025, 8, 2, 23, 59, 59, 999999, tzinfo=UTC), self.env['resource.calendar.attendance']),
                (datetime(2025, 8, 3, 0, 0, tzinfo=UTC), datetime(2025, 8, 3, 17, tzinfo=UTC), self.env['resource.calendar.attendance']),
            ], "resource not available on 29, 31 and 01, for other days, resource can do his hours at any moment of the day (from 00:00:00 to 23:59:59)")

        self.assertDictEqual(hours_per_day[self.flex_resource.id], {
            date(2025, 7, 28): 8.0,
            date(2025, 7, 29): 0.0,
            date(2025, 7, 30): 8.0,
            date(2025, 7, 31): 0.0,
            date(2025, 8, 1): 0.0,
            date(2025, 8, 2): 8.0,
            date(2025, 8, 3): 8.0,
        }, "0 hours when the resource is not available, hours_per_day from the calendar for working days")
        self.assertDictEqual(hours_per_week[self.flex_resource.id], {
            (2025, 31): 16.0,
            (2025, 32): 24.0,
        }, "3 days off (24 hours), remaining 16h, 2 days off (16 hours) for second week")

        self.assertTrue(self.fully_flex_resource.id not in hours_per_day and self.fully_flex_resource not in hours_per_week, "no daily and weekly limit")

        start_dt = datetime(2025, 8, 4).astimezone(UTC)
        end_dt = datetime(2025, 8, 5, 17, 0).astimezone(UTC)

        work_intervals, hours_per_day, hours_per_week = self.resources._get_flexible_resource_valid_work_intervals(start_dt, end_dt)

        self.assertEqual(work_intervals[self.flex_resource.id]._items, [], "there's a public holiday on day 4 and 5 for all calendars")

        self.assertEqual(work_intervals[self.fully_flex_resource.id]._items, [], "there's a public holiday on day 4 and 5 for all calendars")

    def test_flexible_resource_work_hours_first_week_day(self):
        """
        Check the case where the language's first day of the week is changed from
        the language's default.
        """
        self.env['res.lang']._activate_lang(code='en_GB')
        self.env['res.lang'].search([('code', '=', 'en_GB')]).week_start = "7"

        # Sunday to Saturday
        start_dt = datetime(2026, 4, 12, 0, 0, 0).astimezone(UTC)
        end_dt = datetime(2026, 4, 18, 23, 59, 59).astimezone(UTC)

        flex_resource = self.flex_resource.with_context(lang='en_GB')
        work_intervals, hours_per_day, hours_per_week = flex_resource._get_flexible_resource_valid_work_intervals(start_dt, end_dt)
        hours = flex_resource._get_flexible_resource_work_hours(
            work_intervals[self.flex_resource.id],
            hours_per_day[self.flex_resource.id],
            hours_per_week[self.flex_resource.id],
        )
        self.assertAlmostEqual(hours, 40.0, 2)

    def test_hours_per_week_for_different_years(self):
        start_dt = datetime(2025, 12, 26).astimezone(UTC)
        end_dt = datetime(2026, 1, 1, 17).astimezone(UTC)

        _, _, hours_per_week = self.resources._get_flexible_resource_valid_work_intervals(start_dt, end_dt)
        self.assertDictEqual(hours_per_week[self.flex_resource.id], {
            (2025, 52): 40.0,
            (2026, 1): 40.0,
        }, "weeks are well computed when ")

    def test_flexible_resource_unavailable_intervals(self):
        """Flexible resources are only unavailable during their leaves, returned as Intervals.
        Without leave, they have no entry in the batch result."""
        unavailable = self.flex_resource.calendar_id._unavailable_intervals(
            datetime(2025, 7, 14, tzinfo=UTC), datetime(2025, 7, 19, tzinfo=UTC), resource=self.flex_resource,
        )
        self.assertIsInstance(unavailable, Intervals)
        self.assertFalse(unavailable)
        unavailable_per_resource = self.resources._get_unavailable_intervals(datetime(2025, 7, 14), datetime(2025, 7, 19))
        self.assertNotIn(self.flex_resource.id, unavailable_per_resource)
        self.assertNotIn(self.fully_flex_resource.id, unavailable_per_resource)

        unavailable_per_resource = self.resources._get_unavailable_intervals(datetime(2025, 7, 28), datetime(2025, 8, 2))
        for resource in self.resources:
            unavailable = unavailable_per_resource[resource.id]
            self.assertIsInstance(unavailable, Intervals)
            self.assertEqual(
                [(start.date(), stop.date(), start.tzinfo) for start, stop, _leaves in unavailable],
                [(date(2025, 7, 29), date(2025, 7, 29), UTC), (date(2025, 7, 31), date(2025, 8, 1), UTC)],
            )

    def test_flexible_resource_working_time_leave(self):
        """A leave counted as working time does not make the flexible resource unavailable."""
        self.env['resource.calendar.leaves'].create({
            'name': 'Training',
            'resource_id': self.flex_resource.id,
            'date_from': datetime(2025, 7, 30, 8),
            'date_to': datetime(2025, 7, 30, 17),
            'count_as': 'working_time',
        })
        start_dt = datetime(2025, 7, 28, tzinfo=UTC)
        end_dt = datetime(2025, 8, 3, 17, tzinfo=UTC)
        work_intervals, hours_per_day, hours_per_week = self.flex_resource._get_flexible_resource_valid_work_intervals(start_dt, end_dt)
        self.assertIn(
            date(2025, 7, 30),
            {start.date() for start, _stop, _records in work_intervals[self.flex_resource.id]},
        )
        self.assertEqual(hours_per_day[self.flex_resource.id][date(2025, 7, 30)], 8.0)
        self.assertEqual(hours_per_week[self.flex_resource.id][2025, 31], 16.0)

        unusual_days = self.flex_resource.calendar_id._get_unusual_days(
            datetime(2025, 7, 28, tzinfo=UTC), datetime(2025, 7, 31, 12, tzinfo=UTC), resource=self.flex_resource,
        )
        self.assertEqual(unusual_days, {
            '2025-07-28': False,
            '2025-07-29': True,
            '2025-07-30': False,
            '2025-07-31': True,
        })
