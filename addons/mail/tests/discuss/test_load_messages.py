# Part of Odoo. See LICENSE file for full copyright and licensing details.

import odoo.tests

from odoo.tests import HttpCase


class TestLoadMessages(HttpCase):
    def test_01_mail_message_load_order_tour(self):
        admin = self.env.ref("base.user_admin")
        channel = self.env["discuss.channel"].with_user(admin).create({"name": "MyTestChannel"})
        self.env["mail.message"].create([{
            "body": str(n),
            "model": "discuss.channel",
            "pinned_at": odoo.fields.Datetime.now() if n == 1 else None,
            "res_id": channel.id,
            "author_id": admin.partner_id.id,
            "message_type": "comment",
        } for n in range(1, 61)])
        channel.self_member_id._mark_as_read(channel.message_ids[0].id)
        self.start_tour("/odoo/action-mail.action_discuss", "mail_message_load_order_tour", login="admin")

    def test_02_load_messages_around_unread(self):
        admin = self.env.ref("base.user_admin")
        channel = self.env["discuss.channel"].with_user(admin).create({"name": "MyTestChannel"})
        messages = (
            self.env["mail.message"]
            .create(
                [
                    {
                        "body": str(n),
                        "model": "discuss.channel",
                        "res_id": channel.id,
                        "author_id": admin.partner_id.id,
                        "message_type": "comment",
                    }
                    for n in range(100)
                ]
            )
            .sorted("id")
        )
        self.authenticate("admin", "admin")
        self.make_jsonrpc_request(
            "/discuss/channel/mark_as_read",
            {"channel_id": channel.id, "last_message_id": messages[69].id},
        )

        def fetch_message_ids(params):
            data = self.make_jsonrpc_request(
                "/mail/store",
                {"fetch_params": [["/discuss/channel/messages", {"channel_id": channel.id, **params}]]},
            )
            return {vals["id"] for vals in data["mail.message"]}

        self.env.invalidate_all()
        separator = channel.self_member_id.new_message_separator
        self.assertEqual(separator, messages[69].id + 1)
        around_unread_ids = fetch_message_ids({"around_unread": True, "fetch_params": {"limit": 20}})
        self.assertIn(messages[70].id, around_unread_ids)
        self.assertEqual(
            around_unread_ids,
            fetch_message_ids({"fetch_params": {"limit": 20, "around": separator}}),
        )
