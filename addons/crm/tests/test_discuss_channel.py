# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, new_test_user


class TestDiscussChannel(TransactionCase):
    def test_access_channel_from_lead(self):
        other_user = new_test_user(
            self.env, login="other_user", groups="sales_team.group_sale_salesman",
        )
        other_company = self.env["res.company"].create({"name": "Other Company"})
        test_cases = [
            # user_grp - lead - expected_result
            ("base.group_public", None, False),
            ("base.group_public", "unassigned", False),
            ("base.group_portal", None, False),
            ("base.group_portal", "unassigned", False),
            ("base.group_user", None, False),
            ("base.group_user", "unassigned", False),
            ("sales_team.group_sale_salesman", None, False),
            ("sales_team.group_sale_salesman", "unassigned", True),
            ("sales_team.group_sale_salesman", "own", True),
            ("sales_team.group_sale_salesman", "own_lost", True),
            ("sales_team.group_sale_salesman", "other_user", False),
            ("sales_team.group_sale_salesman", "other_company", False),
            ("sales_team.group_sale_salesman_all_leads", "other_user", True),
            ("sales_team.group_sale_salesman_all_leads", "other_company", False),
        ]
        for idx, (user_grp, lead, expected_result) in enumerate(test_cases):
            user = new_test_user(self.env, login=f"user_{idx}_{user_grp}", groups=user_grp)
            channel = self.env["discuss.channel"].create(
                {
                    "name": f"channel_{idx}",
                    "channel_type": "group",
                    "channel_partner_ids": [Command.link(other_user.partner_id.id)],
                }
            )
            if lead:
                lead_vals = {
                    "unassigned": {"user_id": False},
                    "own": {"user_id": user.id},
                    "own_lost": {"user_id": user.id},
                    "other_user": {"user_id": other_user.id},
                    "other_company": {"user_id": False, "company_id": other_company.id},
                }[lead]
                crm_lead = self.env["crm.lead"].create(
                    {"name": f"lead_{idx}", "origin_channel_id": channel.id, **lead_vals}
                )
                if lead == "own_lost":
                    self.env.flush_all()  # leads are marked as lost after the creation transaction
                    crm_lead.action_set_lost()
            with self.subTest(user_grp=user_grp, lead=lead):
                # reading and searching do not evaluate the access domain in the same way
                channel_as_user = channel.with_user(user)
                self.assertEqual(channel_as_user.has_access("read"), expected_result)
                for domain in ([("id", "=", channel.id)], [("name", "=", channel.name)]):
                    self.assertEqual(bool(channel_as_user.search(domain)), expected_result)
                members = self.env["discuss.channel.member"].with_user(user)
                self.assertEqual(
                    bool(members.search([("channel_id", "=", channel.id)])), expected_result,
                )

    def test_cannot_link_lead_to_restricted_channel(self):
        user = new_test_user(self.env, login="bob_user", groups="sales_team.group_sale_salesman")
        channel = (
            self.env["discuss.channel"]
            .create(
                {
                    "name": "Private conversation",
                    "channel_type": "group",
                }
            )
            .with_user(user)
        )
        self.assertFalse(channel.has_access("read"))
        with self.assertRaises(
            AccessError,
            msg="You cannot create a lead linked to a channel you don't have access to.",
        ):
            self.env["crm.lead"].with_user(user).create(
                {"name": "lead", "origin_channel_id": channel.id}
            )

        with self.assertRaises(
            AccessError,
            msg="You cannot create a lead linked to a restricted channel through context defaults.",
        ):
            self.env["crm.lead"].with_user(user).with_context(
                default_origin_channel_id=channel.id,
            ).create({"name": "lead"})

        lead = self.env["crm.lead"].with_user(user).create({"name": "lead"})
        with self.assertRaises(
            AccessError,
            msg="You cannot update a lead and link it to a channel you don't have access to.",
        ):
            lead.write({"origin_channel_id": channel.id})

    def test_create_lead_when_channel_has_deleted_message(self):
        user = new_test_user(self.env, login="bob_user", groups="sales_team.group_sale_salesman")
        channel = self.env["discuss.channel"].create({
            "name": "Customer conversation",
            "channel_type": "group",
            "channel_partner_ids": [Command.link(user.partner_id.id)],
        })
        message = channel.message_post(
            author_id=user.partner_id.id, body="Hello, how can I help you?", message_type="comment",
        )
        channel._message_update_content(message, body="")
        self.env.invalidate_all()
        self.assertFalse(channel.lead_ids)
        channel.with_user(user).execute_command_lead(body="/lead BobLead")
        self.assertEqual(channel.lead_ids.name, "BobLead")
        self.assertFalse(channel.lead_ids.description)
