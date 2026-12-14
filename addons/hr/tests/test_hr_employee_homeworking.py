# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, date, UTC
from freezegun import freeze_time

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import common, new_test_user, tagged


class TestHrEmployeeHomeworking(common.TransactionCase):

    def _setup_homeworking(self):
        main_partner_id = self.env.ref('base.main_partner')
        self.work_office_1, self.work_office_2, self.work_home = self.env['hr.work.location'].create([
            {
                'name': "Office 1",
                'location_type': "office",
                'address_id': main_partner_id.id,
            }, {
                'name': "Office 2",
                'location_type': "office",
                'address_id': main_partner_id.id,
            }, {
                'name': "Home",
                'location_type': "home",
                'address_id': main_partner_id.id,
            },
        ])
        self.employee_1 = self.env['hr.employee'].create([{
            'name': 'Employee Test',
            'monday_location_id': self.work_home.id,
            'tuesday_location_id': self.work_office_1.id,
            'wednesday_location_id': self.work_home.id,
            'thursday_location_id': self.work_office_2.id,
            'friday_location_id': self.work_office_2.id,
            'work_location_id': self.work_office_2.id,
        }])

    @freeze_time("2025-07-09")
    def test_exceptional_work_location(self):
        "2025-07-09 ==> Wednesday"
        self._setup_homeworking()
        self.assertEqual(self.employee_1.work_location_name, "Home")
        self.assertEqual(self.employee_1.work_location_type, "home")
        self.assertEqual(self.employee_1.hr_icon_display, 'presence_home')

        self.env['hr.employee.location'].create({
            'work_location_id': self.work_office_1.id,
            'employee_id': self.employee_1.id,
            'date': '2025-07-09'
        })
        self.employee_1._compute_exceptional_location_id()
        self.assertEqual(self.employee_1.work_location_name, "Office 1")
        self.assertEqual(self.employee_1.work_location_type, "office")
        self.assertEqual(self.employee_1.hr_icon_display, 'presence_office')

        self.work_office_1.location_type = 'other'
        self.assertEqual(self.employee_1.work_location_type, 'other')
        self.assertEqual(self.employee_1.hr_icon_display, 'presence_other')

    def test_user_can_change_own_location(self):
        """Check user without HR rights and linked to an employee can change its own location."""
        self._setup_homeworking()
        test_user = new_test_user(self.env, login='test_user', groups='base.group_user', name='testuser')
        test_user.action_create_employee()
        test_user.with_user(test_user).monday_location_id = self.work_office_1

    def test_cannot_delete_location_used_by_employee(self):
        """A work location used by an employee on some days only can't be deleted."""
        self._setup_homeworking()
        with self.assertRaises(UserError):
            self.work_office_1.unlink()
        self.assertEqual(self.employee_1.tuesday_location_id, self.work_office_1)

        unused_location = self.env['hr.work.location'].create({
            'name': "Unused Office",
            'address_id': self.env.ref('base.main_partner').id,
        })
        unused_location.unlink()
        self.assertFalse(unused_location.exists())

    def _setup_salary_distribution(self):
        self.employee = self.env['hr.employee'].create({'name': 'Johnny H.'})
        self.bank_accounts = self.env['res.partner.bank'].create([{
            'account_number': number,
            'partner_id': self.employee.work_contact_id.id,
        } for number in ('BE71096123456769', 'BE68539007547034')])

    def test_split_checked_on_save(self):
        self._setup_salary_distribution()
        self.employee.bank_account_ids = [Command.set(self.bank_accounts.ids)]
        wizard = self.env['hr.bank.account.allocation.wizard'].create({'employee_id': self.employee.id})
        line_x, line_y = wizard.allocation_ids
        line_y.write({'amount': 400, 'amount_type': 'fixed'})
        line_x.write({'amount': 300, 'amount_type': 'fixed'})
        with self.assertRaisesRegex(ValidationError, "At least one bank account must receive a percentage of the remaining salary."):
            wizard.action_save()
        line_y.amount = 0
        line_x.write({'amount': 100, 'amount_type': 'percentage'})
        with self.assertRaisesRegex(ValidationError, "Each fixed amount must be greater than 0."):
            wizard.action_save()

    def test_fixed_amounts_follow_the_allocation_order(self):
        # X is the first bank account, but Y comes first in the Salary Allocation.
        self._setup_salary_distribution()
        bank_x, bank_y = self.bank_accounts
        bank_z = self.env['res.partner.bank'].create({
            'account_number': 'BE62510007547061',
            'partner_id': self.employee.work_contact_id.id,
        })
        self.employee.bank_account_ids = [Command.set((self.bank_accounts + bank_z).ids)]
        wizard = self.env['hr.bank.account.allocation.wizard'].create({'employee_id': self.employee.id})
        lines = wizard.allocation_ids.grouped('bank_account_id')
        lines[bank_y].write({'sequence': 1, 'amount': 400, 'amount_type': 'fixed'})
        lines[bank_x].write({'sequence': 2, 'amount': 300, 'amount_type': 'fixed'})
        lines[bank_z].write({'sequence': 3, 'amount': 100, 'amount_type': 'percentage'})
        wizard.action_save()
        self.assertEqual(self.employee.get_accounts_with_fixed_allocations().ids, [bank_y.id, bank_x.id])

    def test_removing_the_percentage_account_keeps_a_valid_split(self):
        self._setup_salary_distribution()
        bank_x, bank_y = self.bank_accounts
        bank_z = self.env['res.partner.bank'].create({
            'account_number': 'BE62510007547061',
            'partner_id': self.employee.work_contact_id.id,
        })
        self.employee.bank_account_ids = [Command.set((self.bank_accounts + bank_z).ids)]
        self.employee.salary_distribution = {
            str(bank_y.id): {'sequence': 1, 'amount': 400.0, 'amount_is_percentage': False},
            str(bank_x.id): {'sequence': 2, 'amount': 300.0, 'amount_is_percentage': False},
            str(bank_z.id): {'sequence': 3, 'amount': 100.0, 'amount_is_percentage': True},
        }
        # Z is closed: X, the last account of the Salary Allocation, now gets the rest of the salary.
        bank_z.action_archive()
        self.assertEqual(self.employee.salary_distribution, {
            str(bank_y.id): {'sequence': 1, 'amount': 400.0, 'amount_is_percentage': False},
            str(bank_x.id): {'sequence': 2, 'amount': 100.0, 'amount_is_percentage': True},
        })

    def _setup_flexible_calendar(self):
        self.flex_calendar, self.fully_flex_calendar = self.env['resource.calendar'].create([{
            'name': 'Flex Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 40.0,
            'hours_per_day': 8.0,
        }, {
            'name': 'Fully Flex Calendar',
            'calendar_type': 'undefined',
            'attendance_ids': [],
            'hours_per_week': 0.0,
            'hours_per_day': 0.0,
        }])
        self.flex_resource, self.fully_flex_resource = self.env['resource.resource'].create([{
            'name': 'Flex',
            'tz': 'UTC',
            'calendar_id': self.flex_calendar.id,
        }, {
            'name': 'fully flex',
            'tz': 'UTC',
            'calendar_id': self.fully_flex_calendar.id,
        }])

    def test_flexible_resource_work_intervals_without_contracts(self):
        self._setup_flexible_calendar()
        start_dt = datetime(2025, 7, 28).astimezone(UTC)
        end_dt = datetime(2025, 8, 3, 17).astimezone(UTC)

        resources = self.flex_resource | self.fully_flex_resource
        work_intervals, hours_per_day, hours_per_week = resources._get_flexible_resource_valid_work_intervals(start_dt, end_dt)
        self.maxDiff = None
        for resource in resources:
            self.assertEqual(work_intervals[resource.id]._items, [
                (datetime(2025, 7, 28, 0, 0, tzinfo=UTC), datetime(2025, 7, 28, 23, 59, 59, 999999, tzinfo=UTC), self.env['resource.calendar.attendance']),
                (datetime(2025, 7, 29, 0, 0, tzinfo=UTC), datetime(2025, 7, 29, 23, 59, 59, 999999, tzinfo=UTC), self.env['resource.calendar.attendance']),
                (datetime(2025, 7, 30, 0, 0, tzinfo=UTC), datetime(2025, 7, 30, 23, 59, 59, 999999, tzinfo=UTC), self.env['resource.calendar.attendance']),
                (datetime(2025, 7, 31, 0, 0, tzinfo=UTC), datetime(2025, 7, 31, 23, 59, 59, 999999, tzinfo=UTC), self.env['resource.calendar.attendance']),
                (datetime(2025, 8, 1, 0, 0, tzinfo=UTC), datetime(2025, 8, 1, 23, 59, 59, 999999, tzinfo=UTC), self.env['resource.calendar.attendance']),
                (datetime(2025, 8, 2, 0, 0, tzinfo=UTC), datetime(2025, 8, 2, 23, 59, 59, 999999, tzinfo=UTC), self.env['resource.calendar.attendance']),
                (datetime(2025, 8, 3, 0, 0, tzinfo=UTC), datetime(2025, 8, 3, 17, 0, tzinfo=UTC), self.env['resource.calendar.attendance']),
            ], "when no contracts at all, we get the full period")

        self.assertDictEqual(hours_per_day[self.flex_resource.id], {
            date(2025, 7, 28): 8.0,
            date(2025, 7, 29): 8.0,
            date(2025, 7, 30): 8.0,
            date(2025, 7, 31): 8.0,
            date(2025, 8, 1): 8.0,
            date(2025, 8, 2): 8.0,
            date(2025, 8, 3): 8.0,
        }, "when no contracts at all, we get the full period")
        self.assertTrue(self.fully_flex_resource.id not in hours_per_day, "no date hours limit for fully flexible employees")

        self.assertDictEqual(hours_per_week[self.flex_resource.id], {
            (2025, 31): 40.0,
            (2025, 32): 40.0,
        })

    @freeze_time("2025-07-13")
    def test_standard_work_location(self):
        "2025-07-13 ==> Sunday"
        self._setup_homeworking()
        self.assertEqual(self.employee_1.work_location_name, False)
        self.assertEqual(self.employee_1.work_location_type, False)

    @freeze_time("2025-07-08")
    def test_day_work_location(self):
        "2025-07-08 ==> Tuesday"
        self._setup_homeworking()
        self.assertEqual(self.employee_1.work_location_name, "Office 1")
        self.assertEqual(self.employee_1.work_location_type, "office")

    @freeze_time("2025-07-09")
    def test_change_current_work_location(self):
        "2025-07-09 ==> Wednesday"
        self._setup_homeworking()
        self.assertEqual(self.employee_1.work_location_name, "Home")
        self.assertEqual(self.employee_1.work_location_type, "home")
        self.employee_1.wednesday_location_id = self.work_office_1.id
        self.assertEqual(self.employee_1.work_location_name, "Office 1")
        self.assertEqual(self.employee_1.work_location_type, "office")

    @freeze_time('2025-07-09')
    def test_presence_icon_follows_work_location_type(self):
        self._setup_homeworking()
        for location_type in ('home', 'office', 'other'):
            with self.subTest(location_type=location_type):
                self.work_home.location_type = location_type
                self.assertEqual(self.employee_1.work_location_type, location_type)
                self.assertEqual(self.employee_1.hr_icon_display, f'presence_{location_type}')

        self.employee_1.wednesday_location_id = False
        self.assertFalse(self.employee_1.work_location_type)
        self.assertEqual(self.employee_1.hr_icon_display, f'presence_{self.employee_1.hr_presence_state}')
