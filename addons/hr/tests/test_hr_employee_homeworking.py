# Part of Odoo. See LICENSE file for full copyright and licensing details.
from freezegun import freeze_time

from odoo.exceptions import UserError
from odoo.tests import common, new_test_user


class TestHrEmployeeHomeworking(common.TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        main_partner_id = cls.env.ref('base.main_partner')

        cls.work_office_1, cls.work_office_2, cls.work_home = cls.env['hr.work.location'].create([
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

        cls.employee_1 = cls.env['hr.employee'].create([{
            'name': 'Employee Test',
            'monday_location_id': cls.work_home.id,
            'tuesday_location_id': cls.work_office_1.id,
            'wednesday_location_id': cls.work_home.id,
            'thursday_location_id': cls.work_office_2.id,
            'friday_location_id': cls.work_office_2.id,
            'work_location_id': cls.work_office_2.id,
        }])

    @freeze_time("2025-07-13")
    def test_standard_work_location(self):
        "2025-07-13 ==> Sunday"
        self.assertEqual(self.employee_1.work_location_name, False)
        self.assertEqual(self.employee_1.work_location_type, False)

    @freeze_time("2025-07-08")
    def test_day_work_location(self):
        "2025-07-08 ==> Tuesday"
        self.assertEqual(self.employee_1.work_location_name, "Office 1")
        self.assertEqual(self.employee_1.work_location_type, "office")

    @freeze_time("2025-07-09")
    def test_exceptional_work_location(self):
        "2025-07-09 ==> Wednesday"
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

    @freeze_time("2025-07-09")
    def test_change_current_work_location(self):
        "2025-07-09 ==> Wednesday"
        self.assertEqual(self.employee_1.work_location_name, "Home")
        self.assertEqual(self.employee_1.work_location_type, "home")
        self.employee_1.wednesday_location_id = self.work_office_1.id
        self.assertEqual(self.employee_1.work_location_name, "Office 1")
        self.assertEqual(self.employee_1.work_location_type, "office")

    def test_user_can_change_own_location(self):
        """Check user without HR rights and linked to an employee can change its own location."""
        test_user = new_test_user(self.env, login='test_user', groups='base.group_user', name='testuser')
        test_user.action_create_employee()
        test_user.with_user(test_user).monday_location_id = self.work_office_1

    @freeze_time('2025-07-09')
    def test_presence_icon_follows_work_location_type(self):
        """The presence icon follows the location type of the day, or the presence state without location."""
        for location_type in ('home', 'office', 'other'):
            with self.subTest(location_type=location_type):
                self.work_home.location_type = location_type
                self.assertEqual(self.employee_1.work_location_type, location_type)
                self.assertEqual(self.employee_1.hr_icon_display, f'presence_{location_type}')

        self.employee_1.wednesday_location_id = False
        self.assertFalse(self.employee_1.work_location_type)
        self.assertEqual(self.employee_1.hr_icon_display, f'presence_{self.employee_1.hr_presence_state}')

    def test_cannot_delete_location_used_by_employee(self):
        """A work location used by an employee on some days only can't be deleted."""
        with self.assertRaises(UserError):
            self.work_office_1.unlink()
        self.assertEqual(self.employee_1.tuesday_location_id, self.work_office_1)

        unused_location = self.env['hr.work.location'].create({
            'name': "Unused Office",
            'address_id': self.env.ref('base.main_partner').id,
        })
        unused_location.unlink()
        self.assertFalse(unused_location.exists())
