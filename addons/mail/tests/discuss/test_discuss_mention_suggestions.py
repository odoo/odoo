# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.tests.common import TransactionCase, new_test_user


class TestDiscussMentionSuggestions(TransactionCase):
    def test_mention_suggestions_group_restricted_channel(self):
        user_admin = self.env.ref("base.user_admin")
        user_group = self.env.ref("base.group_user")
        rd_group = self.env["res.groups"].create({"name": "R&D Group"})
        new_test_user(self.env, login="dev", name="Dev User", group_ids=[user_group.id, rd_group.id])
        # have a user that is not channel member and not in group -> should not be suggested as mention
        sales_user = new_test_user(self.env, login="sales", name="Sales User", groups="base.group_user")
        consultant_user = new_test_user(self.env, login="consultant", name="Consultant User", groups="base.group_user")
        rd_channel = self.env['discuss.channel'].with_user(user_admin).create({
            "name": "R&D Channel",
            "channel_type": "channel",
            "group_public_id": rd_group.id,
            "channel_member_ids": [
                Command.create({"partner_id": consultant_user.partner_id.id}),
                Command.create({"partner_id": user_admin.partner_id.id}),
            ],
        })
        # a channel that does suggest Sales User, as the R&D check is a negative assert
        sales_channel = self.env["discuss.channel"].with_user(user_admin).create({
            "name": "Sales Channel",
            "channel_type": "channel",
            "channel_member_ids": [
                Command.create({"partner_id": sales_user.partner_id.id}),
                Command.create({"partner_id": user_admin.partner_id.id}),
            ],
        })

        def suggested_names(channel, search):
            store = self.env["res.partner"].with_user(user_admin).get_mention_suggestions_from_channel(
                channel.id, search,
            )._build_result()
            return [partner["name"] for partner in store.get("res.partner", [])]

        # channel member not in R&D group
        self.assertIn("Consultant User", suggested_names(rd_channel, "Consultant User"))
        # non-channel member in R&D group
        self.assertIn("Dev User", suggested_names(rd_channel, "Dev User"))
        # neither a member nor in R&D group
        self.assertNotIn("Sales User", suggested_names(rd_channel, "Sales User"))
        # no group restricts the channel
        self.assertIn("Sales User", suggested_names(sales_channel, "Sales User"))
