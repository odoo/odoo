# Part of Odoo. See LICENSE file for full copyright and licensing details.

from functools import wraps
from markupsafe import Markup
from unittest.mock import patch

from odoo import Command, fields, tests
from odoo.addons.im_livechat.controllers.chatbot import (
    LivechatChatbotScriptController as LivechatChatbotController,
)
from odoo.addons.im_livechat.tests.chatbot_common import ChatbotCase
from odoo.addons.website_livechat.tests.common import TestLivechatCommon as TestWebsiteLivechatCommon
from odoo.addons.im_livechat.tests.common import TestGetOperatorCommon
from odoo.tools import html2plaintext
from odoo.tools.misc import mute_logger


@tests.tagged("is_tour")
class TestLivechatChatbotUICommon(TestGetOperatorCommon, TestWebsiteLivechatCommon, ChatbotCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['im_livechat.channel'].search([
            ('id', '!=', cls.livechat_channel.id)
        ]).unlink()  # delete other channels to avoid them messing with the URL rules

        cls.livechat_channel.write({
            'rule_ids': [(5, 0), (0, 0, {
                'action': 'auto_popup',
                'regex_url': '/',
                'chatbot_script_id': cls.chatbot_script.id,
            })]
        })

        cls.env.ref('base.default_website').channel_id = cls.livechat_channel.id

    def chatbot_redirect_tour(self):
        chatbot_redirect_script = self.env["chatbot.script"].create(
            {"title": "Redirection Bot"}
        )
        question_step, _ = tuple(
            self.env["chatbot.script.step"].create([
                {
                    "chatbot_script_id": chatbot_redirect_script.id,
                    "message": "Hello, were do you want to go?",
                    "step_type": "question_selection",
                },
                {
                    "chatbot_script_id": chatbot_redirect_script.id,
                    "message": "Tadam, we are on the page you asked for!",
                    "step_type": "text",
                }
            ])
        )
        self.env["chatbot.script.answer"].create([
            {
                "name": "Go to the #chatbot-redirect anchor",
                "redirect_link": "#chatbot-redirect",
                "script_step_id": question_step.id,
            },
            {
                "name": "Go to the /chatbot-redirect page",
                "redirect_link": "/chatbot-redirect",
                "script_step_id": question_step.id,
            },
        ])
        livechat_channel = self.env["im_livechat.channel"].create({
            'name': 'Redirection Channel',
            'rule_ids': [Command.create({
                'regex_url': '/contactus',
                'chatbot_script_id': chatbot_redirect_script.id,
            })]
        })
        default_website = self.env.ref("base.default_website")
        default_website.channel_id = livechat_channel.id
        self.env.ref("base.default_website").channel_id = livechat_channel.id
        self.start_tour("/contactus", "website_livechat.chatbot_redirect")


class TestLivechatChatbotUI(TestLivechatChatbotUICommon):

    def _check_complete_chatbot_flow_result(self):
        operator = self.chatbot_script.operator_partner_id
        livechat_discuss_channel = self.env['discuss.channel'].search([
            ('livechat_channel_id', '=', self.livechat_channel.id),
            ('chatbot_current_step_id.chatbot_script_id', '=', self.chatbot_script.id),
            ('message_ids', '!=', False),
        ])
        self.assertTrue(bool(livechat_discuss_channel))
        self.assertEqual(len(livechat_discuss_channel), 1)
        conversation_messages = livechat_discuss_channel.message_ids.sorted('id')
        operator_member = livechat_discuss_channel.with_user(self.operator).self_member_id
        expected_messages = [
            ("Hello! I'm a bot!", operator, False),
            ("I help lost visitors find their way.", operator, False),
            # next message would normally have 'self.step_dispatch_buy_software' as answer
            # but it's wiped when restarting the script
            ("How can I help you?", operator, False),
            ("I\'d like to buy the software", False, False),
            ("Can you give us your email please?", operator, False),
            ("No, you won't get my email!", False, False),
            ("'No, you won't get my email!' does not look like a valid email. Can you please try again?", operator, False),
            ("okfine@fakeemail.com", False, False),
            ("Your email is validated, thank you!", operator, False),
            ("Can you give us your phone number please?", operator, False),
            ("123456", False, False),
            ("'123456' does not look like a valid phone number. Can you please try again?", operator, False),
            ("+919876543210", False, False),
            ("Your phone number is validated. thank you!", operator, False),
            ("Would you mind providing your website address?", operator, False),
            ("https://www.fakeaddress.com", False, False),
            ("Great, do you want to leave any feedback for us to improve?", operator, False),
            ("Yes, actually, I'm glad you asked!", False, False),
            ("I think it's outrageous that you ask for all my personal information!", False, False),
            ("I will be sure to take this to your manager!", False, False),
            ("Ok bye!", operator, False),
            ("Restarting conversation...", operator, False),
            ("Hello! I'm a bot!", operator, False),
            ("I help lost visitors find their way.", operator, False),
            ("How can I help you?", operator, False),
            ("Pricing Question", False, False),
            ("For any pricing question, feel free ton contact us at pricing@mycompany.com", operator, False),
            ("We will reach back to you as soon as we can!", operator, False),
            ("Would you mind providing your website address?", operator, False),
            ("no", False, False),
            ("Great, do you want to leave any feedback for us to improve?", operator, False),
            ("no, nothing so say", False, False),
            ("Ok bye!", operator, False),
            ("Restarting conversation...", operator, False),
            ("Hello! I'm a bot!", operator, False),
            ("I help lost visitors find their way.", operator, False),
            ("How can I help you?", operator, self.step_dispatch_operator),
            ("I want to speak with an operator", False, False),
            ("I will transfer you to a human.", operator, False),
            (
                (
                    'invited <a href="/mail/view?model=res.partner&amp;res_id='
                    f'{operator_member.partner_id.id}"'
                    f' data-oe-model="res.partner" data-oe-id="{operator_member.partner_id.id}"'
                    ' class="o_mail_redirect">@El Deboulonnator</a> to the conversation'
                ),
                self.chatbot_script.operator_partner_id,
                False,
            ),
        ]

        self.assertEqual(len(conversation_messages), len(expected_messages))
        # The "invited" notification is important, so it is unread for the operator.
        self.assertEqual(operator_member.message_unread_counter, 1)

        # check that the whole conversation is correctly saved
        # including welcome steps: see chatbot.script#_post_welcome_steps
        for conversation_message, expected_message in zip(conversation_messages, expected_messages):
            [body, operator, user_script_answer_id] = expected_message

            self.assertIn(body, conversation_message.body)

            if operator:
                self.assertEqual(conversation_message.author_id, operator)
            else:
                self.assertNotEqual(conversation_message.author_id, operator)

            if user_script_answer_id:
                self.assertEqual(
                    user_script_answer_id,
                    self.env['chatbot.message'].search([
                        ('mail_message_id', '=', conversation_message.id)
                    ], limit=1).user_script_answer_id
                )
        # History should only include messages after the conversation restart.
        history = livechat_discuss_channel._get_channel_history()
        parts = []
        previous_message_author = None
        visitor_partner = (
            conversation_messages.author_id.filtered(lambda p: p != operator)
            or conversation_messages.author_guest_id
        )
        for body, operator, _ in expected_messages[-6:-1]:
            message_author = operator or visitor_partner
            if previous_message_author != message_author:
                if parts:
                    parts.append("")
                parts.append(
                    Markup("<strong>%s:</strong>")
                    % (
                        (message_author.user_livechat_username if message_author._name == "res.partner" else None)
                        or message_author.name
                    ),
                )
            parts.append(Markup("%s") % html2plaintext(body))
            previous_message_author = message_author
        expected_history = Markup("<br/>").join(parts)
        self.assertEqual(history, expected_history)

    def test_complete_chatbot_flow_ui(self):
        tests.new_test_user(self.env, login="portal_user", groups="base.group_portal")
        self.start_tour('/', 'website_livechat_chatbot_flow_tour')
        self._check_complete_chatbot_flow_result()
        self.env['discuss.channel'].search([
            ('livechat_channel_id', '=', self.livechat_channel.id),
            ('chatbot_current_step_id.chatbot_script_id', '=', self.chatbot_script.id),
        ]).unlink()
        self.start_tour('/', 'website_livechat_chatbot_flow_tour', login="portal_user")
        self._check_complete_chatbot_flow_result()

    def test_chatbot_available_after_reload(self):
        self.start_tour("/", "website_livechat_chatbot_after_reload_tour")

    def test_chatbot_test_page_tour(self):
        bob_manager = tests.new_test_user(self.env, login="bob_user", groups="im_livechat.im_livechat_group_manager,base.group_user")
        self.livechat_channel.user_ids += bob_manager
        test_page_url = f"/chatbot/{'-'.join(self.chatbot_script.title.split(' '))}-{self.chatbot_script.id}/test"
        self.start_tour(test_page_url, "website_livechat_chatbot_test_page_tour", login="bob_user")

    def test_chatbot_redirect(self):
        self.chatbot_redirect_tour()

    def test_chatbot_trigger_selection(self):
        chatbot_trigger_selection = self.env["chatbot.script"].create(
            {"title": "Trigger question selection bot"}
        )
        question_1, question_2 = tuple(
            self.env["chatbot.script.step"].create([
                {
                    "chatbot_script_id": chatbot_trigger_selection.id,
                    "message": "Hello, here is a first question?",
                    "step_type": "question_selection",
                },
                {
                    "chatbot_script_id": chatbot_trigger_selection.id,
                    "message": "Hello, here is a second question?",
                    "step_type": "question_selection",
                },
            ])
        )
        self.env["chatbot.script.answer"].create([
            {
                "name": "Yes to first question",
                "script_step_id": question_1.id,
            },
            {
                "name": "No to second question",
                "script_step_id": question_2.id,
            },
        ])
        livechat_channel = self.env["im_livechat.channel"].create({
            'name': 'Redirection Channel',
            'rule_ids': [Command.create({
                'regex_url': '/contactus',
                'chatbot_script_id': chatbot_trigger_selection.id,
            })]
        })
        default_website = self.env.ref("base.default_website")
        default_website.channel_id = livechat_channel.id
        self.env.ref("base.default_website").channel_id = livechat_channel.id
        self.start_tour("/contactus", "website_livechat.chatbot_trigger_selection")

    def test_chatbot_fw_operator_matching_lang(self):
        fr_op = self._create_operator(lang_code="fr_FR")
        en_op = self._create_operator(lang_code="en_US")
        self.env.ref("base.default_website").language_ids = self.env["res.lang"].search(
            [("code", "in", ("fr_FR", "en_US"))]
        )
        self.livechat_channel.user_ids = fr_op + en_op
        self.env["discuss.channel"].search([("livechat_channel_id", "=", self.livechat_channel.id)]).unlink()
        self.start_tour("/fr", "chatbot_fw_operator_matching_lang")
        channel = self.livechat_channel.channel_ids[0]
        self.assertIn(channel.channel_member_ids.partner_id.user_ids, fr_op)
        self.assertNotIn(channel.channel_member_ids.partner_id.user_ids, en_op)
        self.env["discuss.channel"].search([("livechat_channel_id", "=", self.livechat_channel.id)]).unlink()
        self.start_tour("/en", "chatbot_fw_operator_matching_lang")
        channel = self.livechat_channel.channel_ids[0]
        self.assertIn(channel.channel_member_ids.partner_id.user_ids, en_op)
        self.assertNotIn(channel.channel_member_ids.partner_id.user_ids, fr_op)

    def test_question_selection_overlapping_answers(self):
        chatbot_script = self.env["chatbot.script"].create({"title": "Question selection bot"})
        question_1 = self.env["chatbot.script.step"].create(
            [
                {
                    "chatbot_script_id": chatbot_script.id,
                    "message": "Choose an option",
                    "step_type": "question_selection",
                },
            ]
        )
        not_x_answer = self.env["chatbot.script.answer"].create({
            "name": "not X",
            "script_step_id": question_1.id,
        })
        x_answer = self.env["chatbot.script.answer"].create({
            "name": "X",
            "script_step_id": question_1.id,
        })
        maybe_x_answer = self.env["chatbot.script.answer"].create({
            "name": "Maybe X",
            "script_step_id": question_1.id,
        })
        self.env["chatbot.script.step"].create(
            [
                {
                    "chatbot_script_id": chatbot_script.id,
                    "step_type": "text",
                    "triggering_answer_ids": [not_x_answer.id],
                    "message": "You selected not X",
                },
                {
                    "chatbot_script_id": chatbot_script.id,
                    "step_type": "text",
                    "triggering_answer_ids": [x_answer.id],
                    "message": "You selected X",
                },
                {
                    "chatbot_script_id": chatbot_script.id,
                    "step_type": "text",
                    "triggering_answer_ids": [maybe_x_answer.id],
                    "message": "You selected maybe X",
                },
            ]
        )
        self.livechat_channel.rule_ids = self.env["im_livechat.channel.rule"].create(
            [
                {
                    "channel_id": self.livechat_channel.id,
                    "chatbot_script_id": chatbot_script.id,
                    "regex_url": "/",
                },
            ]
        )
        self.start_tour("/", "website_livechat.question_selection_overlapping_answers")

    def test_chatbot_continue_after_completion(self):
        chatbot_script = self.env["chatbot.script"].create({"title": "Continue Bot"})
        question_step = self.env["chatbot.script.step"].create(
            {
                "chatbot_script_id": chatbot_script.id,
                "message": "Hello, what can I do for you?",
                "step_type": "question_selection",
            },
        )
        self.env["chatbot.script.answer"].create(
            {
                "name": "No, thank you for your time.",
                "script_step_id": question_step.id,
            }
        )
        livechat_channel = self.env["im_livechat.channel"].create(
            {
                "name": "Continue after completion channel",
                "rule_ids": [
                    Command.create(
                        {
                            "regex_url": "/",
                            "chatbot_script_id": chatbot_script.id,
                            "action": "auto_popup",
                        }
                    )
                ],
            }
        )
        self.env.ref("base.default_website").channel_id = livechat_channel.id
        self.start_tour("/", "website_livechat.chatbot_continue_tour")

    def test_chatbot_user_input_saved_on_last_step(self):
        chatbot_script = self.env["chatbot.script"].create({"title": "Test User Input Bot"})
        _, email_step = self.env["chatbot.script.step"].create([
            {
                "step_type": "question_phone",
                "chatbot_script_id": chatbot_script.id,
                "message": "Enter your phone number",
            },
            {
                "step_type": "question_email",
                "chatbot_script_id": chatbot_script.id,
                "message": "Enter your email address",
            },
        ])
        self.livechat_channel.rule_ids = self.env["im_livechat.channel.rule"].create({"chatbot_script_id": chatbot_script.id})
        self.start_tour("/", "website_livechat.chatbot_user_input_saved_on_last_step")
        user_answer_message = self.env["chatbot.message"].search([
            ("script_step_id", "=", email_step.id),
            ("discuss_channel_id.livechat_channel_id", "=", self.livechat_channel.id),
        ], limit=1)
        self.assertIn("test@example.com", user_answer_message.user_raw_answer, "Email was saved on last step")
        self.assertTrue(user_answer_message.discuss_channel_id.livechat_end_dt, "Livechat ended after last step")

    def test_chatbot_restart_on_feedback(self):
        chatbot_script = self.env["chatbot.script"].create({"title": "Restart on feedback Bot"})
        _, restart_step = self.env["chatbot.script.step"].create([
            {
                "step_type": "question_email",
                "chatbot_script_id": chatbot_script.id,
                "message": "Enter your email address",
            },
            {
                "step_type": "question_selection",
                "chatbot_script_id": chatbot_script.id,
                "message": "Do you want to restart the conversation?",
            },
        ])
        self.env["chatbot.script.answer"].create({
            "name": "Yes, restart please.",
            "script_step_id": restart_step.id,
        })
        self.livechat_channel.rule_ids = self.env["im_livechat.channel.rule"].create(
            {"chatbot_script_id": chatbot_script.id},
        )
        tests.new_test_user(self.env, login="portal_user", groups="base.group_portal")
        self.start_tour("/", "website_livechat.chatbot_restart_on_feedback_tour", login="portal_user")

    @mute_logger("odoo.http")
    def test_chatbot_stop_when_agent_joins(self):
        chatbot_script = self.env["chatbot.script"].create({"title": "Test User Input Bot"})
        _, email_step, _ = self.env["chatbot.script.step"].create([
            {
                "step_type": "question_phone",
                "chatbot_script_id": chatbot_script.id,
                "message": "Enter your phone number",
            },
            {
                "step_type": "question_email",
                "chatbot_script_id": chatbot_script.id,
                "message": "Enter your email address",
            },
            {
                "step_type": "text",
                "chatbot_script_id": chatbot_script.id,
                "message": "This step should not be reached",
            },
        ])
        self.livechat_channel.rule_ids = self.env["im_livechat.channel.rule"].create(
            {"chatbot_script_id": chatbot_script.id},
        )
        step_trigger = LivechatChatbotController.chatbot_trigger_step
        count = 0
        new_channel_id = None

        def _patched_step_trigger(_self, channel_id, chatbot_script_id=None, data_id=None):
            nonlocal count, new_channel_id
            channel = _self.env["discuss.channel"].sudo().search([("id", "=", channel_id)])
            new_channel_id = channel_id
            if channel and channel.sudo().chatbot_current_step_id == email_step:
                count += 1
                match count:
                    case 1:
                        raise ValueError(
                            "Test exception during trigger, should update the UI with retry button",
                        )
                    case 2:
                        channel.with_user(self.operator.partner_id.main_user_id)._add_members(
                            partners=self.operator.partner_id,
                            create_member_params={"livechat_member_type": "agent"},
                        )
            return step_trigger(_self, channel_id, chatbot_script_id, data_id)

        with patch.object(
            LivechatChatbotController,
            "chatbot_trigger_step",
            wraps(step_trigger)(_patched_step_trigger),
        ):
            # The routing map is cached (the "routing" ormcache) with the controller endpoints
            # baked in. When it was already built with the original method, the monkeypatch above
            # is ignored and the retry button never appears.
            self.env.transaction.invalidate_ormcache("routing")
            self.start_tour("/", "website_livechat.chatbot_stop_when_agent_joins_tour")

        channel = self.env["discuss.channel"].search([("id", "=", new_channel_id)])

        self.assertFalse(
            channel.message_ids.filtered(lambda m: "This step should not be reached" in m.body),
        )
        self.assertEqual(count, 2, "Email step should be triggered twice (1 failure + 1 retry)")

    def test_chatbot_continue_after_login(self):
        portal_user = tests.new_test_user(
            self.env,
            name="Batman",
            login="portal_user",
            password="portal_user",
            groups="base.group_portal",
        )
        guest = self.env["mail.guest"].create({"name": "Albert"})
        closed_channel_id = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {"channel_id": self.livechat_channel.id},
            cookies={guest._cookie_name: guest._format_auth_cookie()},
        )["channel_id"]
        closed_channel = self.env["discuss.channel"].browse(closed_channel_id)
        closed_channel.livechat_end_dt = fields.Datetime.now()
        guest_member = closed_channel.channel_member_ids.filtered(lambda m: m.guest_id == guest)
        self.start_tour(
            "/",
            "website_livechat.chatbot_continue_after_login_tour",
            cookies={guest._cookie_name: guest._format_auth_cookie()},
        )
        self.assertFalse(guest_member.exists())
        self.assertEqual(
            closed_channel.channel_member_ids.filtered(lambda m: m.livechat_member_type == "visitor").partner_id,
            portal_user.partner_id,
        )
        self.assertCountEqual(
            [history.partner_id or history.guest_id for history in closed_channel.livechat_customer_history_ids],
            [guest, portal_user.partner_id],
        )
        self.assertFalse(closed_channel.message_ids)
        active_channel = self.env["discuss.channel"].search([
            ("id", "!=", closed_channel.id),
            ("livechat_channel_id", "=", self.livechat_channel.id),
            ("channel_member_ids.partner_id", "=", portal_user.partner_id.id),
        ])
        visitor_members = active_channel.channel_member_ids.filtered(lambda m: m.livechat_member_type == "visitor")
        self.assertEqual(len(visitor_members), 1)
        self.assertEqual(visitor_members.partner_id, portal_user.partner_id)
        self.assertCountEqual(
            [history.partner_id or history.guest_id for history in active_channel.livechat_customer_history_ids],
            [guest, portal_user.partner_id],
        )


class TestLivechatChatbotUIMoblie(TestLivechatChatbotUICommon):
    browser_size = '375x667'

    def test_chatbot_redirect_mobile(self):
        self.chatbot_redirect_tour()
