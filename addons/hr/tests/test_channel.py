# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.fields import Command

from odoo.addons.hr.tests.common import TestHrCommon
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.tests.common import tagged


@tagged("post_install", "-at_install")
class TestChannel(TestHrCommon):

    @classmethod
    def setUpClass(cls):
        super(TestChannel, cls).setUpClass()

        cls.channel = cls.env['discuss.channel'].create({'name': 'Test'})
        cls.user1 = mail_new_test_user(
            cls.env,
            login="user1",
            groups="base.group_user,hr.group_hr_user",
            name="User 1",
            email="user1@example.com",
        )

        cls.emp0 = cls.env['hr.employee'].create({
            'user_id': cls.res_users_hr_officer.id,
        })
        cls.department = cls.env['hr.department'].create({
            'name': 'Test Department',
        })

    def test_auto_subscribe_department(self):
        self.assertEqual(self.channel.channel_partner_ids, self.env['res.partner'])
        self.emp0.write({'department_id': self.department.id})
        self.department.invalidate_recordset(['member_ids'])
        self.assertEqual(self.department.member_ids, self.emp0)

        self.channel.write({
            'subscription_department_ids': [(4, self.department.id)]
        })

        self.assertEqual(self.channel.channel_partner_ids, self.emp0.user_id.partner_id)

    def test_auto_subscribe_when_updating_employee_department(self):
        self.channel.write({
            'subscription_department_ids': [(4, self.department.id)],
        })
        self.assertEqual(self.channel.channel_partner_ids, self.env['res.partner'])
        self.department.invalidate_recordset(['member_ids'])

        self.emp0.write({'department_id': self.department.id})

        self.assertEqual(self.channel.channel_partner_ids, self.emp0.user_id.partner_id)

    def test_auto_subscribe_child_department_when_creating_employee(self):
        self.assertEqual(self.channel.channel_partner_ids, self.env["res.partner"])
        child_department = self.env["hr.department"].create(
            {
                "parent_id": self.department.id,
                "name": "Child Department",
            }
        )

        self.channel.write({"subscription_department_ids": [Command.link(self.department.id)]})
        child_channel = self.env["discuss.channel"].create(
            {
                "name": "Child Channel",
                "subscription_department_ids": [Command.link(child_department.id)],
            }
        )
        emp1 = self.env["hr.employee"].create(
            {
                "user_id": self.user1.id,
                "department_id": child_department.id,
            }
        )

        self.assertEqual(
            self.channel.channel_partner_ids,
            self.department.mapped("member_ids.user_id.partner_id") | emp1.user_id.partner_id,
        )
        self.assertEqual(child_channel.channel_partner_ids, emp1.user_id.partner_id)

    def test_auto_subscribe_department_when_changing_parent(self):
        self.assertEqual(self.channel.channel_partner_ids, self.env["res.partner"])
        previous_department = self.env["hr.department"].create(
            {
                "name": "Previous Department",
            }
        )
        child_department = self.env["hr.department"].create(
            {
                "parent_id": previous_department.id,
                "name": "Child Department",
            }
        )
        self.channel.write({"subscription_department_ids": [Command.link(self.department.id)]})
        emp1 = self.env["hr.employee"].create(
            {
                "user_id": self.user1.id,
                "department_id": child_department.id,
            }
        )
        self.assertEqual(
            self.channel.channel_partner_ids,
            self.department.mapped("member_ids.user_id.partner_id"),
        )
        child_department.parent_id = self.department.id
        self.assertEqual(
            self.channel.channel_partner_ids,
            self.department.mapped("member_ids.user_id.partner_id") | emp1.user_id.partner_id,
        )

    def test_auto_subscribe_department_when_setting_employee_department(self):
        emp1 = self.env["hr.employee"].create({"user_id": self.user1.id})
        child_department = self.env["hr.department"].create(
            {
                "parent_id": self.department.id,
                "name": "Child Department",
            }
        )
        self.channel.write({"subscription_department_ids": [Command.link(self.department.id)]})
        self.assertNotIn(self.user1.partner_id, self.channel.channel_partner_ids)

        emp1.department_id = child_department

        self.assertIn(self.user1.partner_id, self.channel.channel_partner_ids)

    def test_auto_subscribe_department_includes_child_department_members(self):
        user2 = mail_new_test_user(self.env, login="user2", groups="base.group_user")
        archived_department = self.env["hr.department"].create(
            {
                "parent_id": self.department.id,
                "name": "Archived Child Department",
                "member_ids": [Command.link(self.env["hr.employee"].create({"user_id": self.user1.id}).id)],
            }
        )
        self.env["hr.department"].create(
            {
                "parent_id": archived_department.id,
                "name": "Grandchild Department",
                "member_ids": [Command.link(self.env["hr.employee"].create({"user_id": user2.id}).id)],
            }
        )
        archived_department.action_archive()

        self.channel.write({"subscription_department_ids": [Command.link(self.department.id)]})

        self.assertEqual(
            self.channel.channel_partner_ids,
            self.department.member_ids.user_id.partner_id | user2.partner_id,
        )

    def test_auto_subscribe_department_through_unreadable_intermediate_department(self):
        company_a = self.env.company
        company_b = self.env["res.company"].create({"name": "Other Company"})
        other_company_department = self.env["hr.department"].create(
            {
                "parent_id": self.department.id,
                "name": "Other Company Department",
                "company_id": company_b.id,
            },
        )
        self.env["hr.department"].create(
            {
                "parent_id": other_company_department.id,
                "name": "Grandchild Department",
                "company_id": company_a.id,
                "member_ids": [
                    Command.link(
                        self.env["hr.employee"]
                        .create({"user_id": self.user1.id, "company_id": company_a.id})
                        .id
                    )
                ],
            },
        )
        self.res_users_hr_officer.write(
            {"company_ids": [Command.set(company_a.ids)], "company_id": company_a.id}
        )

        channel = (
            self.env["discuss.channel"]
            .with_user(self.res_users_hr_officer)
            .create(
                {
                    "name": "Officer Channel",
                    "subscription_department_ids": [Command.link(self.department.id)],
                },
            )
        )

        self.assertIn(self.user1.partner_id, channel.sudo().channel_partner_ids)
