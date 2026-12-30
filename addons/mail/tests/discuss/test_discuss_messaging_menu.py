# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta

from odoo.addons.mail.tests.common import MailCommon
from odoo.tests import HttpCase, tagged, users


@tagged("discuss_messaging_menu")
class TestDiscussMessagingMenu(MailCommon, HttpCase):

    @users("employee")
    def test_messaging_menu_initialize_counters_channel(self):
        self.authenticate(self.env.user.login, self.env.user.login)
        group = self.env["discuss.channel"].with_user(self.user_admin)._create_group(
            users_to=self.env.user,
        )
        group.message_post(body="Hey", message_type="comment")
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [[
                "/mail/messaging_menu/initialize_counters",
                {"filter_id_by_tab_id_by_record_type": {
                    "discuss.channel": {"chat": "chat_unread"},
                }},
            ]]},
        )
        counter_ids_by_tab = {
            tab["id"]: tab["init_counter_ids"] for tab in data["MessagingMenuTab"]
        }
        self.assertEqual(counter_ids_by_tab["chat"], group.ids)

    @users("employee")
    def test_messaging_menu_chat_tab_null_last_interest_dt_last(self):
        self.authenticate(self.env.user.login, self.env.user.login)
        partners = self.env["res.partner"].create(
            [{"name": name} for name in ("Old 1", "Old 2", "Recent")],
        )
        old_1 = self.env["discuss.channel"]._get_or_create_chat(partners_to=partners[0].ids)
        old_2 = self.env["discuss.channel"]._get_or_create_chat(partners_to=partners[1].ids)
        recent = self.env["discuss.channel"]._get_or_create_chat(partners_to=partners[2].ids)
        (old_1 | old_2).last_interest_dt = False
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [
                ["/mail/messaging_menu/discuss.channel/load_more", {"tab_id": "chat", "limit": 1}],
            ]},
        )
        self.assertEqual([channel["id"] for channel in data["discuss.channel"]], recent.ids)

    @users("employee")
    def test_messaging_menu_channel_tab(self):
        self.authenticate(self.env.user.login, self.env.user.login)
        Channel = self.env["discuss.channel"].with_user(self.user_admin)
        pinned, needaction, other = Channel.create(
            [{"name": name, "channel_type": "channel"} for name in ("pinned", "needaction", "other")],
        )
        pinned._add_members(users=self.env.user)
        pinned.message_post(body="Hey", message_type="comment")
        self.env["mail.message"].sudo().create({
            "model": "discuss.channel",
            "res_id": needaction.id,
            "body": "Hey",
            "message_type": "comment",
            "notification_ids": [
                (0, 0, {"res_partner_id": self.env.user.partner_id.id, "notification_type": "inbox"}),
            ],
        })
        fetch_params = [
            ["/mail/messaging_menu/discuss.channel/load_more", {"tab_id": "channel", "limit": 30}],
            [
                "/mail/messaging_menu/initialize_counters",
                {"filter_id_by_tab_id_by_record_type": {"discuss.channel": {"channel": None}}},
            ],
        ]
        tab_channels = pinned | needaction
        data = self.make_jsonrpc_request("/mail/store", {"fetch_params": fetch_params})
        # only the channels of this test: the employee is also in the general channel
        test_ids = set((tab_channels | other).ids)
        loaded_ids = {channel["id"] for channel in data["discuss.channel"]}
        self.assertEqual(loaded_ids & test_ids, set(tab_channels.ids))
        counter_ids_by_tab = {
            tab["id"]: tab["init_counter_ids"] for tab in data["MessagingMenuTab"]
        }
        self.assertEqual(set(counter_ids_by_tab["channel"]) & test_ids, set(tab_channels.ids))

    @users("employee")
    def test_messaging_menu_load_more_drafts_first(self):
        self.authenticate(self.env.user.login, self.env.user.login)
        draft, recent = self.env["discuss.channel"].with_user(self.user_admin).create(
            [{"name": name, "channel_type": "channel"} for name in ("draft", "recent")],
        )
        (draft | recent)._add_members(users=self.env.user)
        draft.sudo().last_interest_dt = "2020-01-01 00:00:00"
        recent.message_post(body="Hey", message_type="comment")
        params = {"tab_id": "channel", "limit": 1}
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/mail/messaging_menu/discuss.channel/load_more", params]]},
        )
        self.assertEqual([channel["id"] for channel in data["discuss.channel"]], recent.ids)
        params["draft_ids"] = draft.ids
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/mail/messaging_menu/discuss.channel/load_more", params]]},
        )
        self.assertEqual([channel["id"] for channel in data["discuss.channel"]], draft.ids)

    @users("employee")
    def test_messaging_menu_all_tab(self):
        self.authenticate(self.env.user.login, self.env.user.login)
        Channel = self.env["discuss.channel"].with_user(self.user_admin)
        pinned, unpinned, other = Channel.create(
            [{"name": name, "channel_type": "channel"} for name in ("pinned", "unpinned", "other")],
        )
        (pinned | unpinned)._add_members(users=self.env.user)
        member = unpinned.sudo().channel_member_ids.filtered(
            lambda m: m.partner_id == self.env.user.partner_id,
        )
        member.unpin_dt = member.last_interest_dt + timedelta(seconds=1)
        self.assertFalse(member.is_pinned)
        chat = Channel._get_or_create_chat(partners_to=self.env.user.partner_id.ids)
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [[
                "/mail/messaging_menu/discuss.channel/load_more",
                {"tab_id": "all", "filter_ids": ["all_hidden_types:chat,group"], "limit": 30},
            ]]},
        )
        test_ids = set((pinned | unpinned | other | chat).ids)
        loaded_ids = {channel["id"] for channel in data["discuss.channel"]}
        self.assertEqual(loaded_ids & test_ids, set(pinned.ids))

    @users("employee")
    def test_messaging_menu_bookmark_tab_chat(self):
        """The bookmark tab shows the name and avatar of a chat, that come from its members."""
        self.authenticate(self.env.user.login, self.env.user.login)
        chat = self.env["discuss.channel"]._get_or_create_chat(partners_to=self.partner_admin.ids)
        message = chat.message_post(body="Hey", message_type="comment")
        for fetch_params in (
            [["add_bookmark", {"message_id": message.id}]],
            [["/mail/messaging_menu/mail.message/load_more", {"tab_id": "bookmark", "limit": 30}]],
        ):
            with self.subTest(fetch_params=fetch_params[0][0]):
                data = self.make_jsonrpc_request("/mail/store", {"fetch_params": fetch_params})
                channel_data = next(c for c in data["discuss.channel"] if c["id"] == chat.id)
                self.assertEqual(channel_data["channel_type"], "chat")
                member_partner_ids = {
                    member["partner_id"] for member in data["discuss.channel.member"]
                    if member["channel_id"] == chat.id
                }
                self.assertIn(self.partner_admin.id, member_partner_ids)
