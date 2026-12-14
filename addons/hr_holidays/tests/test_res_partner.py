# Part of Odoo. See LICENSE file for full copyright and licensing details.

from freezegun import freeze_time

from odoo import Command, fields
from odoo.tests.common import new_test_user, tagged, TransactionCase, users
from odoo.addons.bus.tests.common import pop_store_version
from odoo.addons.mail.tools.discuss import Store


@tagged('post_install', '-at_install')
class TestPartner(TransactionCase):

    @classmethod
    @freeze_time('2024-06-04')
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.country_id = cls.env.ref('base.us')
        # use a single value for today throughout the tests to avoid weird scenarios around midnight
        cls.today = fields.Date.today()
        baseUser = cls.env['res.users'].create({
            'email': 'e.e@example.com',
            'group_ids': [Command.link(cls.env.ref('base.group_user').id)],
            'login': 'emp',
            'name': 'Ernest Employee',
            'notification_type': 'inbox',
            'signature': '--\nErnest',
        })
        cls.partner = baseUser.partner_id
        cls.users = baseUser + cls.env['res.users'].create({
            'name': 'test1',
            'login': 'test1',
            'email': 'test1@example.com',
            'partner_id': cls.partner.id,
        })
        cls.employees = cls.env['hr.employee'].create([{
            'user_id': user.id,
        } for user in cls.users])
        cls.work_entry_type = cls.env['hr.work.entry.type'].create({
            'requires_allocation': False,
            'name': 'Legal Leaves',
            'code': 'Legal Leaves',
            'count_as': 'absence',
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'country_id': cls.env.company.country_id.id,
        })
        cls.leaves = cls.env['hr.leave'].create([{
            'request_date_from': "2024-06-03",
            'request_date_to': "2024-06-06",
            'employee_id': cls.employees[0].id,
            'work_entry_type_id': cls.work_entry_type.id,
        }, {
            'request_date_from': "2024-06-02",
            'request_date_to': "2024-06-05",
            'employee_id': cls.employees[1].id,
            'work_entry_type_id': cls.work_entry_type.id,
        }])
        cls.user_no_hr_access = new_test_user(
            cls.env, login="user_no_hr_access",
        )

    @freeze_time('2024-06-04')
    def test_store_add_res_partner(self):
        self.leaves.write({'state': 'validate'})
        store_1 = Store().add(self.partner, "_store_partner_fields")
        data_1 = store_1._build_result()
        pop_store_version(data_1)
        self.assertEqual(
            data_1["hr.employee"],
            [
                {
                    "active": True,
                    "company_id": self.env.company.id,
                    "id": self.employees[0].id,
                    "is_absent": True,
                    "is_off_hours": True,
                    "is_on_public_holiday": False,
                    "leave_date_to": "2024-06-07",
                    "user_id": self.users[0].id,
                    "work_location_type": False,
                },
                {
                    "active": True,
                    "company_id": self.env.company.id,
                    "id": self.employees[1].id,
                    "is_absent": True,
                    "is_off_hours": True,
                    "is_on_public_holiday": False,
                    "leave_date_to": "2024-06-06",
                    "user_id": self.users[1].id,
                    "work_location_type": False,
                },
            ],
            "Each user of the partner gets the return date of its own employee",
        )
        self.leaves[0].action_refuse()
        self.env.invalidate_all()  # No depends on _compute_leave_status/_compute_leave_date_to
        store_2 = Store().add(self.partner, "_store_partner_fields")
        data_2 = store_2._build_result()
        pop_store_version(data_2)
        self.assertEqual(
            data_2["hr.employee"],
            [
                {
                    "active": True,
                    "company_id": self.env.company.id,
                    "id": self.employees[0].id,
                    "is_absent": False,
                    "is_off_hours": True,
                    "is_on_public_holiday": False,
                    "leave_date_to": False,
                    "user_id": self.users[0].id,
                    "work_location_type": False,
                },
                {
                    "active": True,
                    "company_id": self.env.company.id,
                    "id": self.employees[1].id,
                    "is_absent": True,
                    "is_off_hours": True,
                    "is_on_public_holiday": False,
                    "leave_date_to": "2024-06-06",
                    "user_id": self.users[1].id,
                    "work_location_type": False,
                },
            ],
            "A refused leave clears the return date of its own employee",
        )

    @freeze_time("2024-06-04")
    @users("user_no_hr_access")
    def test_store_add_res_partner_no_hr_access(self):
        self.leaves.write({"state": "validate"})
        partner = self.partner.with_user(self.user_no_hr_access)
        store = Store().add(partner, "_store_partner_fields")
        data = store._build_result()
        pop_store_version(data)
        self.assertEqual(
            data["hr.employee"],
            [
                {
                    "active": True,
                    "company_id": self.env.company.id,
                    "id": self.employees[0].id,
                    "is_absent": True,
                    "is_off_hours": True,
                    "is_on_public_holiday": False,
                    "leave_date_to": "2024-06-07",
                    "user_id": self.users[0].id,
                    "work_location_type": False,
                },
                {
                    "active": True,
                    "company_id": self.env.company.id,
                    "id": self.employees[1].id,
                    "is_absent": True,
                    "is_off_hours": True,
                    "is_on_public_holiday": False,
                    "leave_date_to": "2024-06-06",
                    "user_id": self.users[1].id,
                    "work_location_type": False,
                },
            ],
            "Return dates are sent even to a user with no access to the company",
        )

    @freeze_time("2024-06-04 10:00:00")
    def test_store_add_res_partner_public_holiday(self):
        self.leaves.action_refuse()
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Public Holiday",
                "date_from": "2024-06-04 00:00:00",
                "date_to": "2024-06-04 23:59:59",
            }
        )
        data = Store().add(self.partner, "_store_partner_fields")._build_result()
        self.assertEqual(
            [
                (employee["is_absent"], employee["is_on_public_holiday"], employee["leave_date_to"])
                for employee in data["hr.employee"]
            ],
            [(False, True, "2024-06-05"), (False, True, "2024-06-05")],
        )

    @freeze_time("2024-06-06 10:00:00")
    def test_store_add_res_partner_public_holiday_during_worked_time_off(self):
        self.leaves.action_refuse()
        self.work_entry_type.count_as = 'working_time'
        leave = self.env["hr.leave"].create({
            "request_date_from": "2024-06-03",
            "request_date_to": "2024-06-07",
            "employee_id": self.employees[0].id,
            "work_entry_type_id": self.work_entry_type.id,
        })
        leave.state = 'validate'
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Public Holiday",
                "date_from": "2024-06-06 00:00:00",
                "date_to": "2024-06-06 23:59:59",
            }
        )
        self.employees[0].invalidate_recordset()
        self.assertEqual(
            (self.employees[0].is_absent, self.employees[0].is_on_public_holiday),
            (False, True),
        )
