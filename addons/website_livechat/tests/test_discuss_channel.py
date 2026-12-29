# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.tests import HttpCase

from odoo.addons.website_livechat.tests.common import TestLivechatCommon


class TestDiscussChannel(TestLivechatCommon, HttpCase):
    def test_store_recent_channels_match_livechat_visitor(self):
        source = self.env["discuss.channel"].create({
            "name": "Source Conversation",
            "channel_type": "livechat",
            "livechat_visitor_id": self.visitor.id,
            "livechat_channel_member_history_ids": [
                Command.create({"guest_id": self.guest.id, "livechat_member_type": "visitor"}),
            ],
        })
        visitor_channel = self.env["discuss.channel"].create({
            "name": "Visitor Conversation",
            "channel_type": "livechat",
            "livechat_visitor_id": self.visitor.id,
        })
        guest_channel = self.env["discuss.channel"].create({
            "name": "Guest Conversation",
            "channel_type": "livechat",
            "livechat_channel_member_history_ids": [
                Command.create({"guest_id": self.guest.id, "livechat_member_type": "visitor"}),
            ],
        })
        other_guest = self.env["mail.guest"].create({"name": "Other Guest"})
        no_visitor_channel = self.env["discuss.channel"].create({
            "name": "Other Conversation",
            "channel_type": "livechat",
            "livechat_channel_member_history_ids": [
                Command.create({"guest_id": other_guest.id, "livechat_member_type": "visitor"}),
            ],
        })
        self.authenticate(self.operator.login, "ideboulonate")
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/im_livechat/recent_channels", {"channel_id": source.id}]]},
        )
        source_data = next(channel for channel in data["discuss.channel"] if channel["id"] == source.id)
        self.assertEqual(source_data["recent_channel_ids"], (guest_channel | visitor_channel).ids)
        self.assertFalse(source_data["has_more_recent_channels"])
        # Without a website visitor, sessions are not matched on their absence of visitor.
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/im_livechat/recent_channels", {"channel_id": no_visitor_channel.id}]]},
        )
        no_visitor_channel_data = next(channel for channel in data["discuss.channel"] if channel["id"] == no_visitor_channel.id)
        self.assertFalse(no_visitor_channel_data["recent_channel_ids"])
        self.assertFalse(no_visitor_channel_data["has_more_recent_channels"])
