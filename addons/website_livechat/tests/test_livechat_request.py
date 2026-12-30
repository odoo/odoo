# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.base.tests.common import HttpCaseWithUserDemo
from odoo.addons.website_livechat.tests.common import TestLivechatCommon
from odoo.tests.common import new_test_user


class TestLivechatRequestHttpCase(HttpCaseWithUserDemo, TestLivechatCommon):
    def test_livechat_request_complete_flow(self):
        self._clean_livechat_sessions()

        # Send first chat request - Open chat from operator side
        channel_1 = self._common_chat_request_flow()
        guest = channel_1.channel_member_ids.guest_id
        self.opener.cookies[guest._cookie_name] = guest._format_auth_cookie()
        # Visitor Rates the conversation (Good)
        self._send_rating(channel_1, self.visitor, 5)

        # Operator Re-Send a chat request
        channel_2 = self._common_chat_request_flow()
        guest = channel_2.channel_member_ids.guest_id
        self.opener.cookies[guest._cookie_name] = guest._format_auth_cookie()
        # Visitor Rates the conversation (Bad)
        self._send_rating(channel_2, self.visitor, 1, "Stop bothering me! I hate you </3 !")

    def test_cancel_chat_request_on_visitor_demand(self):
        self._clean_livechat_sessions()

        self.operator_b = self.env['res.users'].create({
            'name': 'Operator Marc',
            'login': 'operator_b',
            'email': 'operatormarc@example.com',
            'password': "operatormarc",
            'livechat_username': "Marco'r El",
        })

        # Open Chat Request
        self.visitor.with_user(self.operator_b).sudo().action_send_chat_request()
        chat_request = self.env["discuss.channel"].search(
            [("livechat_visitor_id", "=", self.visitor.id), ("livechat_end_dt", "=", False)]
        )
        self.assertEqual(
            self.operator_b.partner_id,
            chat_request.livechat_agent_partner_ids,
        )
        self._send_message(chat_request, self.operator_b.email, "Hello !", author_id=self.operator_b.partner_id.id)

        # Click on livechatbutton at client side
        res = self.url_open(url=self.open_chat_url, json=self.open_chat_params)
        self.assertEqual(res.status_code, 200)
        channel = self.env["discuss.channel"].search(
            [("livechat_visitor_id", "=", self.visitor.id), ("livechat_end_dt", "=", False)]
        )

        # Check that the chat request has been canceled.
        self.assertTrue(chat_request.livechat_end_dt, "The livechat request must be inactive as the visitor started himself a livechat session.")
        self.assertIn(
            "Live chat conversation closed automatically: the visitor started a new conversation with another agent.",
            chat_request.message_ids[0].body,
        )
        self.assertEqual(len(channel), 1)
        self.assertEqual(
            self.operator.partner_id,
            channel.livechat_agent_partner_ids,
            "Operator for active livechat session must be Michel Operator"
        )

        self._clean_livechat_sessions()
        self.visitor.with_user(self.operator_b).sudo().action_send_chat_request()
        chat_request = self.env["discuss.channel"].search(
            [("livechat_visitor_id", "=", self.visitor.id), ("livechat_end_dt", "=", False)]
        )
        chat_request.is_pending_chat_request = False  # Customer already accessed the chat.
        self.url_open(url=self.open_chat_url, json=self.open_chat_params)
        self.assertFalse(chat_request.livechat_end_dt)

    def test_chat_request_to_several_visitors(self):
        visitors = self.visitor_demo + self.visitor
        visitors.with_user(self.operator).sudo().action_send_chat_request()
        self.assertEqual(len(visitors.discuss_channel_ids), 2)
        for channel in visitors.discuss_channel_ids:
            self.assertEqual(channel.livechat_agent_partner_ids, self.operator.partner_id)
            member_types = channel.channel_member_ids.mapped("livechat_member_type")
            self.assertEqual(member_types, ["agent", "visitor"])

    def _common_chat_request_flow(self):
        self.visitor.with_user(self.operator).sudo().action_send_chat_request()
        channel = self.env["discuss.channel"].search(
            [("livechat_visitor_id", "=", self.visitor.id), ("livechat_end_dt", "=", False)]
        )
        self.assertEqual(len(channel), 1)
        self.assertEqual(channel.livechat_agent_partner_ids, self.operator.partner_id, "Michel Operator should be the operator of this channel.")
        self.assertEqual(len(channel.message_ids), 0)
        self.assertEqual(channel.name, f"Visitor #{self.visitor.id} ({self.visitor.country_id.name}), {self.operator.livechat_username}")

        # Operator Sends message
        self._send_message(channel, self.operator.email, "Hello Again !", author_id=self.operator.partner_id.id)
        self.assertEqual(len(channel.message_ids), 1)

        # Visitor Answers
        self._send_message(channel, self.visitor.display_name, "Answer from Visitor")
        self.assertEqual(len(channel.message_ids), 2)

        # Visitor Leave the conversation
        channel._close_livechat_session(message=channel._get_visitor_leave_message())
        self.assertEqual(len(channel.message_ids), 3)
        self.assertEqual(channel.message_ids[0].author_id, self.env.ref('base.partner_root'), "Odoobot must be the sender of the 'left the conversation' message.")
        self.assertIn(f"Visitor #{channel.livechat_visitor_id.id}", channel.message_ids[0].body)
        self.assertTrue(channel.livechat_end_dt, "The livechat session must be inactive as the visitor sent his feedback.")

        return channel

    def _clean_livechat_sessions(self):
        # clean every possible mail channel linked to the visitor
        active_channels = self.env["discuss.channel"].search(
            [("livechat_visitor_id", "=", self.visitor.id), ("livechat_end_dt", "=", False)]
        )
        for active_channel in active_channels:
            active_channel._close_livechat_session(message=active_channel._get_visitor_leave_message())

    def test_update_guest_of_chat_request_if_outdated(self):
        self.visitor.with_user(self.operator).sudo().action_send_chat_request()
        chat_request = self.env["discuss.channel"].search(
            [("livechat_visitor_id", "=", self.visitor.id), ("livechat_end_dt", "=", False)]
        )
        chat_request.message_post(body="Hello", author_id=self.operator.partner_id.id)
        guest = self.env["mail.guest"].create({"name": "Guest"})
        self.assertNotEqual(chat_request.channel_member_ids.guest_id, guest)
        self.make_jsonrpc_request(
            "/mail/action",
            {"fetch_params": [["init_livechat", self.livechat_channel.id]]},
            cookies={guest._cookie_name: guest._format_auth_cookie()},
        )
        self.assertEqual(chat_request.channel_member_ids.guest_id, guest)
        guest_member = chat_request.channel_member_ids.filtered(lambda m: m.guest_id)
        self.assertEqual(guest_member.livechat_member_type, "visitor")

    def test_send_chat_request_does_not_join_channel(self):
        agent = new_test_user(self.env, login="outside_agent", groups="im_livechat.im_livechat_group_user")
        self.assertNotIn(agent, self.livechat_channel.user_ids)
        self.visitor.with_user(agent).action_send_chat_request()
        chat_request = self.env["discuss.channel"].search([("livechat_visitor_id", "=", self.visitor.id)])
        self.assertEqual(chat_request.livechat_agent_partner_ids, agent.partner_id)
        self.assertNotIn(agent, self.livechat_channel.user_ids)

    def test_chat_request_to_own_visitor(self):
        own_visitor = self.env["website.visitor"].create({
            "access_token": self.operator.partner_id.id,
            "partner_id": self.operator.partner_id.id,
            "website_id": self.env.ref("website.default_website").id,
        })
        for visitor in own_visitor + self.visitor_demo:
            visitor.with_user(self.operator).sudo().action_send_chat_request()
        own_member = own_visitor.discuss_channel_ids.channel_member_ids
        self.assertEqual(own_member.partner_id, self.operator.partner_id)
        self.assertEqual(own_member.mapped("livechat_member_type"), ["agent"])
        demo_members = self.visitor_demo.discuss_channel_ids.channel_member_ids
        self.assertEqual(
            {member.partner_id: member.livechat_member_type for member in demo_members},
            {self.operator.partner_id: "agent", self.partner_demo: "visitor"},
        )
