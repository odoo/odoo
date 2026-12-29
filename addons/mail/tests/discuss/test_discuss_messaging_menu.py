# Part of Odoo. See LICENSE file for full copyright and licensing details.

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
    def test_messaging_menu_load_more_tab_of_channel(self):
        self.authenticate(self.env.user.login, self.env.user.login)
        opened, unread, read, not_joined = (
            self.env["discuss.channel"]
            .with_user(self.user_admin)
            .create(
                [{"name": name, "channel_type": "channel"} for name in ("opened", "unread", "read", "not joined")],
            )
        )
        (opened | unread | read)._add_members(users=self.env.user)
        unread.message_post(body="Hey", message_type="comment")
        params = {
            "channel_id": opened.id,
            "exclude_ids": opened.ids,
            "filter_ids_by_tab_id": {"chat": [], "channel": ["channel_unread"]},
            "limit": 20,
        }
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/mail/messaging_menu/discuss.channel/load_more", params, 1]]},
        )
        [response] = data["DataResponse"]
        self.assertEqual(response["tab_id"], "channel")
        test_ids = set((opened | unread | read | not_joined).ids)
        self.assertEqual(set(response["channels"]) & test_ids, set(unread.ids))
        # No given tab contains the channel: the client loads the tab itself.
        params["channel_id"] = not_joined.id
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/mail/messaging_menu/discuss.channel/load_more", params, 1]]},
        )
        self.assertEqual(data["DataResponse"], [{"_resolve": True, "id": 1}])
        # With a default tab, it is loaded instead, with its own filters.
        params["default_tab_id"] = "channel"
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/mail/messaging_menu/discuss.channel/load_more", params, 1]]},
        )
        [response] = data["DataResponse"]
        self.assertEqual(response["tab_id"], "channel")
        self.assertEqual(set(response["channels"]) & test_ids, set(unread.ids))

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
