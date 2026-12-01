# Part of Odoo. See LICENSE file for full copyright and licensing details.

from freezegun import freeze_time
from markupsafe import Markup

from odoo import Command, fields
from odoo.exceptions import AccessError
<<<<<<< d5c971d21e15f24e4114e1db95ebb984efb0ccc1
from odoo.tests.common import users
from odoo.addons.mail.tests.common import MailCommon
||||||| b403e3dabb7b4abbf12aa4e6918410a9f0a8aebf
from odoo.tests.common import users, tagged
from odoo.addons.mail.tests.common import MailCommon
=======
from odoo.tools import mute_logger
from odoo.tests.common import JsonRpcException, users, tagged
from odoo.addons.mail.tests.common import MailCommon, mail_new_test_user
>>>>>>> c1e04e43e59505a17eb17e9c4f8f5ab6927945b0
from odoo.addons.mail.tools.discuss import Store
from odoo.addons.im_livechat.tests.chatbot_common import ChatbotCase


class TestImLivechatMessage(ChatbotCase, MailCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._create_portal_user()

    def setUp(self):
        super().setUp()
        self.password = 'Pl1bhD@2!kXZ'
        self.users = self.env['res.users'].create([
            {
                'email': 'e.e@example.com',
                'group_ids': [Command.link(self.env.ref('base.group_user').id)],
                'login': 'emp',
                'password': self.password,
                'name': 'Ernest Employee',
                'notification_type': 'inbox',
                'odoobot_state': 'disabled',
                'signature': '--\nErnest',
            },
            {
                "email": "test1@example.com",
                "login": "test1",
                "name": "test1",
                "password": self.password,
            },
        ])
        settings = self.env["res.users.settings"]._find_or_create_for_user(self.users[1])
        settings.livechat_username = "chuck"
        self.maxDiff = None

    def test_update_username(self):
        user = self.env['res.users'].create({
            'name': 'User',
            'login': 'User',
            'password': self.password,
            'email': 'user@example.com',
            'livechat_username': 'edit me'
        })
        with self.assertRaises(AccessError):
            user.with_user(user).login = 'updated name'
        user.with_user(user).livechat_username = 'New username'
        self.assertEqual(user.livechat_username, 'New username')

    def test_chatbot_message_format(self):
        self.authenticate(self.users[0].login, self.password)
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {
                "channel_id": self.livechat_channel.id,
                "chatbot_script_id": self.chatbot_script.id,
                "persisted": True,
            },
        )
        discuss_channel = self.env['discuss.channel'].browse(data["channel_id"])
        self._post_answer_and_trigger_next_step(
            discuss_channel,
            self.step_dispatch_buy_software.name,
            chatbot_script_answer=self.step_dispatch_buy_software
        )
        chatbot_message = discuss_channel.chatbot_message_ids.mail_message_id[:1]
        store = Store().add(chatbot_message, "_store_message_fields")
        self.assertEqual(
            store.get_result()["mail.message"],
            [
                {
                    "attachment_ids": [],
                    "author_guest_id": False,
                    "author_id": self.chatbot_script.operator_partner_id.id,
                    "body": ["markup", "<p>Can you give us your email please?</p>"],
                    "chatbotStep": {
                        "message": chatbot_message.id,
                        "scriptStep": self.step_email.id,
                    },
                    "create_date": fields.Datetime.to_string(chatbot_message.create_date),
                    "date": fields.Datetime.to_string(chatbot_message.date),
                    "default_subject": "Testing Bot",
                    "email_from": False,
                    "id": chatbot_message.id,
                    "incoming_email_cc": False,
                    "incoming_email_to": False,
                    "is_bookmarked": False,
                    "message_link_preview_ids": [],
                    "message_type": "comment",
                    "model": "discuss.channel",
                    "needaction": False,
                    "notification_ids": [],
                    "parent_id": False,
                    "partner_ids": [],
                    "pinned_at": False,
                    "rating_id": False,
                    "reactions": [],
                    "record_name": "Testing Bot",
                    "reply_to": '"Testing Bot" <catchall.test@test.mycompany.com>',
                    "res_id": discuss_channel.id,
                    "scheduledDatetime": False,
                    "thread": {
                        "id": discuss_channel.id,
                        "model": "discuss.channel",
                    },
                    "subject": False,
                    "subtype_id": self.env.ref("mail.mt_comment").id,
                    "trackingValues": [],
                    "write_date": fields.Datetime.to_string(chatbot_message.write_date),
                }
            ],
        )

    @users('emp')
    def test_store_add_message(self):
        im_livechat_channel = self.env['im_livechat.channel'].sudo().create({'name': 'support', 'user_ids': [Command.link(self.users[0].id)]})
        self.env["mail.presence"]._update_presence(self.users[0])
        self.authenticate(self.users[1].login, self.password)
        channel_livechat_1 = self.env["discuss.channel"].browse(
            self.make_jsonrpc_request(
                "/im_livechat/get_session",
                {
                    "previous_operator_id": self.users[0].partner_id.id,
                    "channel_id": im_livechat_channel.id,
                },
            )["channel_id"]
        )
        record_rating = self.env['rating.rating'].create({
            'res_model_id': self.env['ir.model']._get('discuss.channel').id,
            'res_id': channel_livechat_1.id,
            'parent_res_model_id': self.env['ir.model']._get('im_livechat.channel').id,
            'parent_res_id': im_livechat_channel.id,
            'rated_partner_id': self.users[0].partner_id.id,
            'partner_id': self.users[1].partner_id.id,
            'rating': 5,
            'consumed': True,
        })
        message = channel_livechat_1.message_post(
            author_id=record_rating.partner_id.id,
            body=Markup("<img src='%s' alt=':%s/5' style='width:18px;height:18px;float:left;margin-right: 5px;'/>%s")
            % (record_rating.rating_image_url, record_rating.rating, record_rating.feedback),
            rating_id=record_rating.id,
        )
        self.assertEqual(
            Store().add(message, "_store_message_fields").get_result(),
            {
                "mail.message": self._filter_messages_fields(
                    {
                        "attachment_ids": [],
                        "author_guest_id": False,
                        "author_id": self.users[1].partner_id.id,
                        "body": ["markup", message.body],
                        "date": fields.Datetime.to_string(message.date),
                        "write_date": fields.Datetime.to_string(message.write_date),
                        "create_date": fields.Datetime.to_string(message.create_date),
                        "id": message.id,
                        "default_subject": "test1 Ernest Employee",
                        "email_from": '"test1" <test1@example.com>',
                        "incoming_email_cc": False,
                        "incoming_email_to": False,
                        "is_bookmarked": False,
                        "message_link_preview_ids": [],
                        "message_type": "notification",
                        "reactions": [],
                        "model": "discuss.channel",
                        "needaction": False,
                        "notification_ids": [],
                        "thread": {"id": channel_livechat_1.id, "model": "discuss.channel"},
                        "parent_id": False,
                        "partner_ids": [],
                        "pinned_at": False,
                        "rating_id": record_rating.id,
                        "record_name": "test1 Ernest Employee",
                        "reply_to": '"test1" <catchall.test@test.mycompany.com>',
                        "res_id": channel_livechat_1.id,
                        "scheduledDatetime": False,
                        "subject": False,
                        "subtype_id": self.env.ref("mail.mt_note").id,
                        "trackingValues": [],
                    },
                ),
                "mail.message.subtype": [
                    {"description": False, "id": self.env.ref("mail.mt_note").id}
                ],
                "mail.thread": self._filter_threads_fields(
                    {
                        "display_name": "test1 Ernest Employee",
                        "has_mail_thread": True,
                        "id": channel_livechat_1.id,
                        "model": "discuss.channel",
                        "rating_avg": 5.0,
                        "rating_count": 1,
                    },
                ),
                "rating.rating": [
                    {
                        "id": record_rating.id,
                        "rating": 5.0,
                        "rating_image_url": record_rating.rating_image_url,
                        "rating_text": "top",
                    },
                ],
                "res.partner": self._filter_partners_fields(
                    {
                        "avatar_128_access_token": self.users[
                            1
                        ].partner_id._get_avatar_128_access_token(),
                        "id": self.users[1].partner_id.id,
                        "is_company": False,
                        "main_user_id": self.users[1].id,
                        "user_livechat_username": "chuck",
                        "write_date": fields.Datetime.to_string(self.users[1].write_date),
                    },
                ),
                "res.users": self._filter_users_fields(
                    {
                        "id": self.users[1].id,
                        "partner_id": self.users[1].partner_id.id,
                        "share": False,
                    },
                ),
            },
        )

    @users("portal_test")
    @freeze_time("2020-03-22 10:42:06")
    def test_feedback_message(self):
        """Test posting a feedback message as a portal user, and ensure the proper bus
        notifications are sent."""
        livechat_channel_vals = {"name": "support", "user_ids": [Command.link(self.users[0].id)]}
        im_livechat_channel = self.env["im_livechat.channel"].sudo().create(livechat_channel_vals)
        self.env["mail.presence"]._update_presence(self.users[0])
        self.authenticate(self.env.user.login, self.env.user.login)
        channel = self.env["discuss.channel"].browse(
            self.make_jsonrpc_request(
                "/im_livechat/get_session",
                {
                    "previous_operator_id": self.users[0].partner_id.id,
                    "channel_id": im_livechat_channel.id,
                },
            )["channel_id"]
        )

        def _get_feedback_bus():
            message = self.env["mail.message"].sudo().search([], order="id desc", limit=1)
            rating = self.env["rating.rating"].sudo().search([], order="id desc", limit=1)
            return (
                [
                    # unread counter/new message separator (not asserted below)
                    (self.env.cr.dbname, "res.partner", self.env.user.partner_id.id),
                    # new_message
                    (self.env.cr.dbname, "discuss.channel", channel.id),
                ],
                [
                    {
                        "type": "discuss.channel/new_message",
                        "payload": {
                            "data": {
                                "mail.message": self._filter_messages_fields(
                                    {
                                        "attachment_ids": [],
                                        "author_guest_id": False,
                                        "author_id": self.env.user.partner_id.id,
                                        "body": [
                                            "markup",
                                            '<div class="o_mail_notification o_hide_author">Rating: <img class="o_livechat_emoji_rating" src="/rating/static/src/img/rating_5.png" alt="rating"><br>\nGood service</div>',
                                        ],
                                        "create_date": fields.Datetime.to_string(
                                            message.create_date
                                        ),
                                        "date": fields.Datetime.to_string(message.date),
                                        "default_subject": "Chell Gladys Ernest Employee",
                                        "id": message.id,
                                        "incoming_email_cc": False,
                                        "incoming_email_to": False,
                                        "message_link_preview_ids": [],
                                        "message_type": "notification",
                                        "model": "discuss.channel",
                                        "parent_id": False,
                                        "partner_ids": [],
                                        "pinned_at": False,
                                        "rating_id": rating.id,
                                        "reactions": [],
                                        "record_name": "Chell Gladys Ernest Employee",
                                        "res_id": channel.id,
                                        "scheduledDatetime": False,
                                        "subject": False,
                                        "subtype_id": self.env.ref("mail.mt_comment").id,
                                        "thread": {"id": channel.id, "model": "discuss.channel"},
                                        "write_date": fields.Datetime.to_string(message.write_date),
                                    },
                                ),
                                "mail.message.subtype": [
                                    {"description": False, "id": self.env.ref("mail.mt_comment").id}
                                ],
                                "mail.thread": self._filter_threads_fields(
                                    {
                                        "display_name": "Chell Gladys Ernest Employee",
                                        "has_mail_thread": True,
                                        "id": channel.id,
                                        "model": "discuss.channel",
                                        "rating_avg": 5.0,
                                        "rating_count": 1,
                                    },
                                ),
                                "rating.rating": [
                                    {
                                        "id": rating.id,
                                        "rating": 5.0,
                                        "rating_image_url": rating.rating_image_url,
                                        "rating_text": "top",
                                    },
                                ],
                                "res.partner": self._filter_partners_fields(
                                    {
                                        "avatar_128_access_token": self.env.user.partner_id._get_avatar_128_access_token(),
                                        "id": self.env.user.partner_id.id,
                                        "is_company": False,
                                        "main_user_id": self.env.user.id,
                                        "name": "Chell Gladys",
                                        "user_livechat_username": False,
                                        "write_date": fields.Datetime.to_string(
                                            self.env.user.write_date
                                        ),
                                    },
                                ),
                                "res.users": self._filter_users_fields(
                                    {
                                        "id": self.env.user.id,
                                        "partner_id": self.env.user.partner_id.id,
                                        "share": True,
                                    },
                                ),
                            },
                            "id": channel.id,
                        },
                    },
                ],
            )

        with self.assertBus(get_params=_get_feedback_bus):
            self.make_jsonrpc_request(
                "/im_livechat/feedback",
                {
                    "channel_id": channel.id,
                    "rate": 5,
                    "reason": "Good service",
                },
            )

    def test_livechat_routes_only_on_own_livechat_conversation(self):
        channel = self.env["discuss.channel"].create({"name": "General", "group_public_id": False})
        self.assertEqual(channel.channel_type, "channel")
        self.assertFalse(
            self.make_jsonrpc_request(
                "/im_livechat/feedback",
                {"channel_id": channel.id, "rate": 5},
            ),
        )
        self.assertFalse(channel.rating_ids)
        self.make_jsonrpc_request(
            "/chatbot/restart",
            {"channel_id": channel.id, "chatbot_script_id": self.chatbot_script.id},
        )
        self.make_jsonrpc_request(
            "/chatbot/step/trigger",
            {"channel_id": channel.id, "chatbot_script_id": self.chatbot_script.id},
        )
        self.assertFalse(channel.message_ids)
        im_livechat_channel = self.env["im_livechat.channel"].create({
            "name": "support",
            "user_ids": [Command.link(self.users[0].id)],
        })
        self.env["mail.presence"]._update_presence(self.users[0])
        livechat = self.env["discuss.channel"].browse(
            self.make_jsonrpc_request(
                "/im_livechat/get_session",
                {"channel_id": im_livechat_channel.id},
            )["channel_id"],
        )
        self.assertEqual(
            self.make_jsonrpc_request(
                "/im_livechat/feedback",
                {"channel_id": livechat.id, "rate": 5},
            ),
            livechat.rating_ids.id,
        )
        with (
            self.mock_mail_gateway(),
            mute_logger("odoo.http"),
            self.assertRaisesRegex(JsonRpcException, "odoo.http.SessionExpiredException"),
        ):
            self.make_jsonrpc_request(
                "/im_livechat/email_livechat_transcript",
                {"channel_id": livechat.id, "email": "visitor@example.com"},
            )
        self.assertFalse(self._new_mails)
        self.assertTrue(self.user_portal.share)
        self.authenticate(self.user_portal.login, self.user_portal.login)
        portal_livechat_id = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {"channel_id": im_livechat_channel.id},
        )["channel_id"]
        with (
            self.mock_mail_gateway(),
            mute_logger("odoo.http"),
            self.assertRaisesRegex(JsonRpcException, "werkzeug.exceptions.NotFound"),
        ):
            self.make_jsonrpc_request(
                "/im_livechat/email_livechat_transcript",
                {"channel_id": portal_livechat_id, "email": "visitor@example.com"},
            )
        self.assertFalse(self._new_mails)
        channel._add_members(users=self.users[0])
        self.authenticate(self.users[0].login, self.password)
        self.assertFalse(
            self.make_jsonrpc_request(
                "/im_livechat/feedback",
                {"channel_id": channel.id, "rate": 5},
            ),
        )
        self.assertFalse(channel.rating_ids)
        with self.mock_mail_gateway():
            self.make_jsonrpc_request(
                "/im_livechat/email_livechat_transcript",
                {"channel_id": channel.id, "email": "visitor@example.com"},
            )
        self.assertFalse(self._new_mails)
        with self.mock_mail_gateway():
            self.make_jsonrpc_request(
                "/im_livechat/email_livechat_transcript",
                {"channel_id": livechat.id, "email": "visitor@example.com"},
            )
        self.assertEqual(len(self._new_mails), 1)
        agent_member = livechat.channel_member_ids.filtered(lambda m: m.partner_id == self.users[0].partner_id)
        self.assertEqual(agent_member.livechat_member_type, "agent")
        self.assertFalse(
            self.make_jsonrpc_request(
                "/im_livechat/feedback",
                {"channel_id": livechat.id, "rate": 1},
            ),
        )
        manager = mail_new_test_user(
            self.env,
            login="manager",
            groups="base.group_user,im_livechat.im_livechat_group_manager",
        )
        self.assertTrue(manager.has_group("im_livechat.im_livechat_group_manager"))
        self.authenticate(manager.login, manager.login)
        self.assertFalse(
            self.make_jsonrpc_request(
                "/im_livechat/feedback",
                {"channel_id": livechat.id, "rate": 1},
            ),
        )
        self.assertEqual(livechat.rating_ids.rating, 5)
        self.make_jsonrpc_request("/im_livechat/visitor_leave_session", {"channel_id": livechat.id})
        self.assertFalse(livechat.livechat_end_dt)
        messages = livechat.message_ids
        self.make_jsonrpc_request(
            "/chatbot/restart",
            {"channel_id": livechat.id, "chatbot_script_id": self.chatbot_script.id},
        )
        self.assertEqual(livechat.message_ids, messages)
        tag = self.env["im_livechat.conversation.tag"].create({"name": "Returning"})
        for route, params in [
            ("/im_livechat/session/update_note", {"note": "<p>Returning customer</p>"}),
            ("/im_livechat/session/update_status", {"livechat_status": "waiting"}),
            ("/im_livechat/conversation/update_tags", {"tag_ids": tag.ids}),
        ]:
            with mute_logger("odoo.http"), self.assertRaisesRegex(JsonRpcException, "werkzeug.exceptions.NotFound"):
                self.make_jsonrpc_request(route, {"channel_id": channel.id, **params})
            self.make_jsonrpc_request(route, {"channel_id": livechat.id, **params})
        self.assertEqual(self.url_open(f"/im_livechat/download_transcript/{channel.id}").status_code, 404)
        self.assertEqual(self.url_open(f"/im_livechat/download_transcript/{livechat.id}").status_code, 200)
        self.assertFalse(channel.livechat_note)
        self.assertFalse(channel.livechat_status)
        self.assertFalse(channel.livechat_conversation_tag_ids)
        self.assertEqual(livechat.livechat_note, Markup("<p>Returning customer</p>"))
        self.assertEqual(livechat.livechat_status, "waiting")
        self.assertEqual(livechat.livechat_conversation_tag_ids, tag)
