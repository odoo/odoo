# Part of Odoo. See LICENSE file for full copyright and licensing details.

from freezegun import freeze_time
from odoo.tests import tagged, TransactionCase
from odoo import Command


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestSandwichLeave(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.indian_company = cls.add_class_company('base.test_company_template', {
            'name': 'Test Indian Company',
            'country_id': cls.env.ref('base.in').id,
            'tz': 'UTC',
        })
        cls.test_calendar = cls.env["resource.calendar"].create({
            "name": "Test 8-17 Calendar",
            "company_id": cls.indian_company.id,
            "attendance_ids": [
                Command.create({
                    "dayofweek": str(day),
                    "hour_from": hour_from,
                    "hour_to": hour_to,
                })
                for day in range(5)
                for hour_from, hour_to in (
                    (8, 12),
                    (13, 17),
                )
            ]},
        )
        cls.indian_company.resource_calendar_id = cls.test_calendar
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=cls.indian_company.ids))
        cls.demo_user = cls.env["res.users"].with_company(cls.indian_company).create({
            "login": "piyush",
            "name": "piyush_demo",
            "group_ids": [Command.link(cls.env.ref("base.group_user").id), Command.link(cls.env.ref("hr_holidays.group_hr_holidays_employee").id)],
        })

        cls.demo_employee = cls.env['hr.employee'].with_company(cls.indian_company).create({
            'name': 'Piyush',
            'user_id': cls.demo_user.id,
        })

        cls.work_entry_type_day, cls.work_entry_type_half_day, cls.work_entry_type_hours, cls.work_entry_type_day_without_sl = cls.env['hr.work.entry.type'].create([{
            'name': 'Test Leave Type',
            'code': 'Test Leave Type',
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'requires_allocation': False,
            'l10n_in_is_sandwich_leave': True,
            'count_as': 'absence',
        }, {
            'name': 'Test Leave Type 2',
            'code': 'Test Leave Type 2',
            'request_unit': 'half_day',
            'unit_of_measure': 'day',
            'requires_allocation': False,
            'l10n_in_is_sandwich_leave': True,
            'count_as': 'absence',
        }, {
            'name': 'Test Leave Type 3',
            'code': 'Test Leave Type 3',
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
            'requires_allocation': False,
            'l10n_in_is_sandwich_leave': True,
            'count_as': 'absence',
        }, {
            'name': 'Test leave type without sandwich leave',
            'code': 'Test leave type without sandwich leave',
            'request_unit': 'day',
            'requires_allocation': False,
            'count_as': 'absence',
        }])
        cls.rahul_emp = cls.env['hr.employee'].create({
            'name': 'Rahul',
            'country_id': cls.env.ref('base.in').id,
            'company_id': cls.indian_company.id,
            'resource_calendar_id': cls.test_calendar.id,
        })
        cls.wednesday_public_holiday = cls.env['resource.calendar.leaves'].create({
            'name': 'test public holiday',
            'date_from': '2025-01-29 00:00:00',
            'date_to': '2025-01-29 23:59:59',
            'resource_id': False,
            'company_id': cls.indian_company.id,
        })

    def test_approved_leave_does_not_raise_access_error(self):
        """
        Ensure opening a validated time off as a normal user
        does not raise a UserError or AccessError
        """
        approved_leave = self.env['hr.leave'].create({
            'name': 'Approved Sandwich Leave',
            'employee_id': self.demo_employee.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': '2025-08-14',
            'request_date_to': '2025-08-18',
            'state': 'confirm',
        })
        self.assertIsNotNone(approved_leave.with_user(self.demo_user).work_entry_type_increases_duration)

        approved_leave_without_sl = self.env['hr.leave'].create({
            'name': 'Without sandwich leave',
            'employee_id': self.demo_employee.id,
            'work_entry_type_id': self.work_entry_type_day_without_sl.id,
            'request_date_from': '2025-12-15',
            'request_date_to': '2025-12-15',
            'state': 'confirm',
        })
        self.assertEqual(
            approved_leave_without_sl.with_user(self.demo_user)._get_durations()[approved_leave_without_sl.id][0],
            1
        )


    def test_half_day_leave(self):
        half_leave = self.env['hr.leave'].create({
            'name': "Half Day Leave",
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_half_day.id,
            'request_date_from': "2025-08-29",
            'request_date_to': "2025-08-29",
            'request_duration': 'am',
        })

        leave = half_leave._get_durations()
        self.assertEqual(leave[half_leave.id][0], 0.5, "The total leaves should be 0.5")


    @freeze_time('2025-01-15')
    def test_sandwich_leave_saturday(self):
        holiday_leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2025-01-18",
            'request_date_to': "2025-01-18",
        })
        self.assertFalse(holiday_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(holiday_leave.number_of_days, 0)


    @freeze_time('2025-01-15')
    def test_sandwich_in_two_weeks(self):
        holiday_leave = self.env['hr.leave'].create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2025-01-18",
            'request_date_to': "2025-02-01",
        })
        self.assertTrue(holiday_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(holiday_leave.number_of_days, 12)


    @freeze_time('2025-01-15')
    def test_sandwich_for_work_entry_type_hours(self):
        """
            --working days: 24th and 27th January
            --non-working days: 25th, 26th January
        """
        before_holiday_leave = self.env['hr.leave'].create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_hours.id,
            'request_date_from': "2025-01-24",
            'request_date_to': "2025-01-24",
        })
        after_holiday_leave = self.env['hr.leave'].create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_hours.id,
            'request_date_from': "2025-01-27",
            'request_date_to': "2025-01-27",
        })
        self.assertFalse(before_holiday_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(before_holiday_leave.number_of_hours, 8)
        self.assertTrue(after_holiday_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(after_holiday_leave.number_of_hours, 24)

    @freeze_time('2025-12-10')
    def test_sandwich_for_half_day_spanning_weekend_without_fullday(self):
        """
            --working days: 12th and 15th December
            --non-working days: 13th, 14th December
        """
        before_holiday_leave, after_holiday_leave = self.env['hr.leave'].create([{
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_half_day.id,
            'request_date_from': "2025-12-12",
            'request_date_to': "2025-12-12",
            'request_duration': 'pm',
        }, {
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_half_day.id,
            'request_date_from': "2025-12-15",
            'request_date_to': "2025-12-15",
            'request_duration': 'am',
        }])
        self.assertFalse(before_holiday_leave.l10n_in_contains_sandwich_leaves)
        self.assertFalse(after_holiday_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(before_holiday_leave.number_of_days + after_holiday_leave.number_of_days, 1)


    @freeze_time('2025-07-15')
    def test_sandwich_when_linked_leave_delete(self):
        before_leave = self.env['hr.leave'].create({
            'name': 'Monday Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2025-07-11",
            'request_date_to': "2025-07-11",
        })
        self.assertEqual(before_leave.number_of_days, 1)

        after_leave = self.env['hr.leave'].create({
            'name': 'Friday',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2025-07-14",
            'request_date_to': "2025-07-14",
        })
        self.assertTrue(after_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(after_leave.number_of_days, 3)

        before_leave.unlink()
        self.assertEqual(after_leave.number_of_days, 1)

    @freeze_time('2025-07-15')
    def test_sandwich_when_linked_leave_refuse(self):
        before_leave = self.env['hr.leave'].create({
            'name': 'Mon',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2025-07-11",
            'request_date_to': "2025-07-11",
        })
        self.assertEqual(before_leave.number_of_days, 1)

        after_leave = self.env['hr.leave'].create({
            'name': 'Fri',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2025-07-14",
            'request_date_to': "2025-07-14",
        })
        self.assertTrue(after_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(after_leave.number_of_days, 3)

        # Refuse the linked Monday leave -> Friday should drop back to 1 day
        before_leave.action_refuse()
        self.assertEqual(after_leave.number_of_days, 1)

    def test_sandwich_leave_weekend_only_policy(self):
        """
        Verify that only weekend days are counted as sandwich days
        when the sandwich policy is set to weekend-only.
        """
        self.work_entry_type_day.l10n_in_sandwich_policy = 'weekend'

        # Create a public holiday on a working day
        # This should be ignored for weekend-only policy
        self.env['resource.calendar.leaves'].create({
            'name': 'test public holiday',
            'date_from': '2026-01-16 00:00:00',  # Friday
            'date_to': '2026-01-16 23:59:59',
            'resource_id': False,
        })

        weekend_sandwich_leave = self.env['hr.leave'].create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2026-01-15",  # Thursday
            'request_date_to': "2026-01-19",    # Monday
        })

        self.assertTrue(weekend_sandwich_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(weekend_sandwich_leave.number_of_days, 4)

        self.env['resource.calendar.leaves'].create({
            'name': 'test public holiday',
            'date_from': '2026-02-13 00:00:00',  # Friday
            'date_to': '2026-02-13 23:59:59',
            'resource_id': False,
            'company_id': self.indian_company.id,
        })

        # A leave starting on a public holiday must not sandwich the weekend that
        # follows: the public holiday is not a working day, so only Monday counts.
        leave_from_public_holiday = self.env['hr.leave'].create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2026-02-13",  # Friday
            'request_date_to': "2026-02-16",    # Monday
        })
        self.assertFalse(leave_from_public_holiday.l10n_in_contains_sandwich_leaves)
        self.assertEqual(leave_from_public_holiday.number_of_days, 1)

        # A public holiday between two leaves does not break the link, but only the
        # weekend days of the gap are charged: Monday plus Saturday and Sunday.
        self.env['hr.leave'].create({
            'name': 'Thursday Leave',
            'employee_id': self.demo_employee.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2026-02-12",  # Thursday
            'request_date_to': "2026-02-12",
        })
        monday_leave = self.env['hr.leave'].create({
            'name': 'Monday Leave',
            'employee_id': self.demo_employee.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2026-02-16",  # Monday
            'request_date_to': "2026-02-16",
        })
        self.assertTrue(monday_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(monday_leave.number_of_days, 3)

    def test_sandwich_leave_public_holiday_only_policy(self):
        """
        Verify that only public holiday days are counted as sandwich days
        when the sandwich policy is set to public-holiday-only.
        """
        self.work_entry_type_day.l10n_in_sandwich_policy = 'public_holiday'

        self.env['resource.calendar.leaves'].create({
            'name': 'test public holiday',
            'date_from': '2026-01-16 00:00:00',  # Friday
            'date_to': '2026-01-16 23:59:59',
            'resource_id': False,
        })

        # Leave from Thursday to Monday with public holiday in between
        public_holiday_sandwich_leave = self.env['hr.leave'].create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2026-01-15",  # Thursday
            'request_date_to': "2026-01-19",    # Monday
        })

        self.assertTrue(public_holiday_sandwich_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(public_holiday_sandwich_leave.number_of_days, 3)

        self.env['resource.calendar.leaves'].create({
            'name': 'test public holiday',
            'date_from': '2026-02-13 00:00:00',  # Friday
            'date_to': '2026-02-13 23:59:59',
            'resource_id': False,
            'company_id': self.indian_company.id,
        })

        # A leave ending on the weekend: walking back over it reaches the public
        # holiday, which is not charged at the edge, so only Thursday counts.
        leave_until_sunday = self.env['hr.leave'].create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2026-02-12",  # Thursday
            'request_date_to': "2026-02-15",    # Sunday
        })
        self.assertFalse(leave_until_sunday.l10n_in_contains_sandwich_leaves)
        self.assertEqual(leave_until_sunday.number_of_days, 1)


    @freeze_time('2026-05-01')
    def test_sandwich_leave_public_holiday_as_working_day(self):
        work_entry_type_ph_as_working = self.env['hr.work.entry.type'].create({
            'name': 'Leave Type With Public Holiday As Working Day',
            'code': 'Leave Type With Public Holiday As Working Day',
            'request_unit': 'day',
            'requires_allocation': False,
            'l10n_in_is_sandwich_leave': True,
            'include_public_holidays_in_duration': True,
            'count_as': 'absence',
        })
        self.env['resource.calendar.leaves'].create({
            'name': 'Friday Public Holiday',
            'date_from': '2026-05-15 00:00:00',
            'date_to': '2026-05-15 23:59:59',
            'resource_id': False,
            'company_id': self.indian_company.id,
        })
        # With include_public_holidays_in_duration = True → 4 days
        holiday_leave = self.env['hr.leave'].create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': work_entry_type_ph_as_working.id,
            'request_date_from': '2026-05-15',
            'request_date_to': '2026-05-18',
        })
        self.assertTrue(holiday_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(holiday_leave.number_of_days, 4)

        # With include_public_holidays_in_duration = False → 1 day
        holiday_leave_without_ph = self.env['hr.leave'].create({
            'name': 'Test Leave Without PH As Working',
            'employee_id': self.demo_employee.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': '2026-05-15',
            'request_date_to': '2026-05-18',
        })
        self.assertFalse(holiday_leave_without_ph.l10n_in_contains_sandwich_leaves)
        self.assertEqual(holiday_leave_without_ph.number_of_days, 1)

    @freeze_time('2025-01-15')
    def test_sandwich_leave_friday_sunday(self):
        holiday_leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2025-01-17",
            'request_date_to': "2025-01-19",
        })
        self.assertFalse(holiday_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(holiday_leave.number_of_days, 1)

    @freeze_time('2025-01-15')
    def test_sandwich_leave_saturday_sunday(self):
        holiday_leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2025-01-18",
            'request_date_to': "2025-01-19",
        })
        self.assertFalse(holiday_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(holiday_leave.number_of_days, 0)

    @freeze_time('2025-01-15')
    def test_sandwich_leave_sunday(self):
        holiday_leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2025-01-19",
            'request_date_to': "2025-01-19",
        })
        self.assertFalse(holiday_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(holiday_leave.number_of_days, 0)

    @freeze_time('2025-01-15')
    def test_sandwich_leave_2days_start_with_public_holidays(self):
        holiday_leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2025-01-29",
            'request_date_to': "2025-01-30",
        })
        self.assertFalse(holiday_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(holiday_leave.number_of_days, 1)

    @freeze_time('2025-01-15')
    def test_sandwich_leave_public_holidays(self):
        holiday_leave = self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Test Leave',
            'employee_id': self.rahul_emp.id,
            'work_entry_type_id': self.work_entry_type_day.id,
            'request_date_from': "2025-01-29",
            'request_date_to': "2025-01-29",
        })
        self.assertFalse(holiday_leave.l10n_in_contains_sandwich_leaves)
        self.assertEqual(holiday_leave.number_of_days, 0)
