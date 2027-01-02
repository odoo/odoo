# Part of Odoo. See LICENSE file for full copyright and licensing details.

from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import ValidationError

from odoo.addons.im_livechat.tests import chatbot_common
from odoo.addons.bus.tests.common import BusResult
from odoo.tests.common import JsonRpcException, new_test_user
from odoo.tools import html2plaintext
from odoo.tools.misc import mute_logger
from odoo.addons.mail.tests.common import MailCommon
from odoo.addons.mail.tools.discuss import Store


class ChatbotCase(MailCommon, chatbot_common.ChatbotCase):

    def test_chatbot_duplicate(self):
        """ In this test we make sure that 'triggering_answer_ids' are correctly duplicated and
        reference the answers from the copied script steps.
        See chatbot.script#copy for more details. """

        chatbot_copy = self.chatbot_script.copy()

        step_pricing_contact_us_copy = chatbot_copy.script_step_ids.filtered(
            lambda step: 'For any pricing question, feel free ton contact us at pricing@mycompany.com' in step.message)

        self.assertNotEqual(step_pricing_contact_us_copy, self.step_pricing_contact_us)
        self.assertEqual(len(step_pricing_contact_us_copy.triggering_answer_ids), 1)
        self.assertEqual(step_pricing_contact_us_copy.triggering_answer_ids.name, 'Pricing Question')
        self.assertNotEqual(step_pricing_contact_us_copy.triggering_answer_ids, self.step_dispatch_pricing)

        step_email_copy = chatbot_copy.script_step_ids.filtered(
            lambda step: 'Can you give us your email please' in step.message)

        self.assertNotEqual(step_email_copy, self.step_email)
        self.assertEqual(len(step_email_copy.triggering_answer_ids), 1)
        self.assertEqual(step_email_copy.triggering_answer_ids.name, 'I\'d like to buy the software')
        self.assertNotEqual(step_email_copy.triggering_answer_ids, self.step_dispatch_buy_software)

    def test_chatbot_is_forward_operator_child(self):
        self.assertEqual([step.is_forward_operator_child for step in self.chatbot_script.script_step_ids],
                         [False, False, False, False, False, False, False, False, False, True, True, False, True, False, False, False, False],
                         "Steps 'step_no_one_available', 'step_no_operator_dispatch', 'step_just_leaving'"
                         "should be flagged as forward operator child.")

        self.step_no_operator_dispatch.write({'triggering_answer_ids': [(6, 0, [self.step_dispatch_pricing.id])]})
        self.chatbot_script.script_step_ids.invalidate_recordset(['is_forward_operator_child'])

        self.assertEqual([step.is_forward_operator_child for step in self.chatbot_script.script_step_ids],
                         [False, False, False, False, False, False, False, False, False, True, False, False, False, False, False, False, False],
                         "Only step 'step_no_one_available' should be flagged as forward operator child.")

    def test_chatbot_steps(self):
        data = self.make_jsonrpc_request("/im_livechat/get_session", {
            'chatbot_script_id': self.chatbot_script.id,
            'channel_id': self.livechat_channel.id,
        })
        discuss_channel = self.env["discuss.channel"].browse(data["channel_id"])

        self.assertEqual(discuss_channel.chatbot_current_step_id, self.step_dispatch)

        self._post_answer_and_trigger_next_step(
            discuss_channel, chatbot_script_answer=self.step_dispatch_buy_software
        )
        self.assertEqual(discuss_channel.chatbot_current_step_id, self.step_email)

        with self.assertRaises(JsonRpcException, msg='odoo.exceptions.ValidationError'), mute_logger("odoo.http"):
            self._post_answer_and_trigger_next_step(discuss_channel, email="test")

        self._post_answer_and_trigger_next_step(discuss_channel, email="test@example.com")
        self.assertEqual(discuss_channel.chatbot_current_step_id, self.step_email_validated)

        self.make_jsonrpc_request("/chatbot/step/trigger", {"channel_id": discuss_channel.id})
        self.assertEqual(discuss_channel.chatbot_current_step_id, self.step_phone)
        with self.assertRaises(JsonRpcException, msg="odoo.exceptions.ValidationError"), mute_logger("odoo.http"):
            self._post_answer_and_trigger_next_step(discuss_channel, phone="123")
        self._post_answer_and_trigger_next_step(discuss_channel, phone="+919876543210")
        self.assertEqual(discuss_channel.chatbot_current_step_id, self.step_phone_validated)

    def test_chatbot_steps_sequence(self):
        """ Ensure sequence is correct when creating chatbots and adding steps to an existing one.
        See chatbot.script.step#create for more details. """

        chatbot_1, chatbot_2 = self.env['chatbot.script'].create([{
            'title': 'Chatbot 1',
            'script_step_ids': [
                (0, 0, {'step_type': 'text', 'message': '1'}),
                (0, 0, {'step_type': 'text', 'message': '2'}),
                (0, 0, {'step_type': 'text', 'message': '3'}),
                (0, 0, {'step_type': 'text', 'message': '4'}),
                (0, 0, {'step_type': 'text', 'message': '5'}),
            ]
        }, {
            'title': 'Chatbot 2',
            'script_step_ids': [
                (0, 0, {'step_type': 'text', 'message': '1'}),
                (0, 0, {'step_type': 'text', 'message': '2'}),
                (0, 0, {'step_type': 'text', 'message': '3'}),
            ]
        }])

        self.assertEqual([0, 1, 2, 3, 4], chatbot_1.script_step_ids.mapped('sequence'))
        self.assertEqual([0, 1, 2], chatbot_2.script_step_ids.mapped('sequence'))

        chatbot_1.write({'script_step_ids': [
            (0, 0, {'step_type': 'text', 'message': '6'}),
            (0, 0, {'step_type': 'text', 'message': '7'}),
        ]})
        self.assertEqual([0, 1, 2, 3, 4, 5, 6], chatbot_1.script_step_ids.mapped('sequence'))

    def test_chatbot_welcome_steps(self):
        """ see '_get_welcome_steps' for more details. """

        welcome_steps = self.chatbot_script._get_welcome_steps()
        self.assertEqual(len(welcome_steps), 3)
        self.assertEqual(welcome_steps, self.chatbot_script.script_step_ids[:3])

        self.chatbot_script.script_step_ids[:2].unlink()
        welcome_steps = self.chatbot_script._get_welcome_steps()
        self.assertEqual(len(welcome_steps), 1)
        self.assertEqual(welcome_steps, self.chatbot_script.script_step_ids[0])

    def test_chatbot_not_invited_to_rtc_calls(self):
        with self.mock_datetime_and_now(self.env.cr.now()):
            data = self.make_jsonrpc_request(
                "/im_livechat/get_session",
                {
                    "channel_id": self.livechat_channel.id,
                    "chatbot_script_id": self.chatbot_script.id,
                },
            )
            discuss_channel = (
                self.env["discuss.channel"].sudo().browse(data["channel_id"])
            )
            self.assertEqual(
                discuss_channel.channel_member_ids.filtered(
                    lambda m: m.livechat_member_type == "bot"
                ).partner_id,
                self.chatbot_script.operator_partner_id,
            )
            discuss_channel._add_members(users=self.env.user)
            bot_member = discuss_channel.channel_member_ids.filtered(
                lambda m: m.partner_id == self.chatbot_script.operator_partner_id
            )
            guest_member = discuss_channel.channel_member_ids.filtered(lambda m: bool(m.guest_id))
            self.env["mail.presence"]._update_presence(guest_member.guest_id)
            discuss_channel.self_member_id._rtc_join_call()
            self.assertTrue(guest_member.rtc_inviting_session_id)
            self.assertFalse(bot_member.rtc_inviting_session_id)

    @freeze_time("2020-03-22 10:42:06")
    def test_forward_to_specific_operator(self):
        """Test _forward_operator takes into account the given users as candidates."""
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {
                "channel_id": self.livechat_channel.id,
                "chatbot_script_id": self.chatbot_script.id,
            },
        )
        discuss_channel = (
            self.env["discuss.channel"].sudo().browse(data["channel_id"])
        )
        discuss_channel._forward_human_operator(self.step_forward_operator)
        self.assertEqual(
            discuss_channel.channel_member_ids.filtered(
                lambda m: m.livechat_member_type == "bot"
            ).partner_id,
            self.chatbot_script.operator_partner_id,
        )
        self.assertEqual(discuss_channel.name, "Testing Bot")
        member_bot = discuss_channel.channel_member_ids.filtered(
            lambda m: m.partner_id == self.chatbot_script.operator_partner_id
        )

        def notifications():
            messages = self.env["mail.message"].search([], order="id desc", limit=3)
            # only data relevant to the test are asserted for simplicity
            store = Store(bus_channel=discuss_channel).add(messages[1], "_store_message_fields")
            transfer_message_data = store._build_result()
            transfer_message_data["mail.message"][0].update(
                {
                    "author_id": self.chatbot_script.operator_partner_id.id,
                    "body": ["markup", "<p>I will transfer you to a human.</p>"],
                }
            )
            store = Store(bus_channel=discuss_channel).add(messages[0], "_store_message_fields")
            joined_message_data = store._build_result()
            joined_message_data["mail.message"][0].update(
                {
                    "author_id": self.chatbot_script.operator_partner_id.id,
                    "body": [
                        "markup",
                        (
                            '<div class="o_mail_notification" data-oe-type="channel-joined">invited '
                            f'<a href="/mail/view?model=res.partner&amp;res_id={self.partner_employee.id}" data-oe-model="res.partner" data-oe-id="'
                            f'{self.partner_employee.id}" class="o_mail_redirect">@Ernest Employee</a> to the conversation</div>'
                        ),
                    ],
                }
            )
            member_emp = discuss_channel.channel_member_ids.filtered(
                lambda m: m.partner_id == self.partner_employee
            )
            store = Store(bus_channel=member_emp)
            store.add(discuss_channel, "_store_channel_fields")
            channel_data_join = store._build_result()
            channel_data_join["discuss.channel"][0]["livechat_outcome"] = "no_answer"
            channel_data_join["discuss.channel"][0]["chatbot"]["currentStep"]["message"] = messages[1].id
            channel_data_join["discuss.channel"][0]["chatbot"]["steps"][0]["message"] = messages[1].id
            channel_data_join["discuss.channel"][0]["member_count"] = 2
            channel_data_join["discuss.channel.member"][1]["unpin_dt"] = False
            store_1 = Store().add(discuss_channel, "_store_channel_fields")
            channel_data = store_1._build_result()
            channel_data["discuss.channel"][0]["message_needaction_counter_bus_id"] = 0
            channel_w_employee = discuss_channel.with_user(self.user_employee)
            store_2 = Store().add(channel_w_employee, "_store_channel_fields")
            channel_data_emp = store_2._build_result()
            channel_data_emp["discuss.channel"][0]["message_needaction_counter_bus_id"] = 0
            channel_data_emp["discuss.channel.member"][1]["message_unread_counter_bus_id"] = 0
            agent_history_id = discuss_channel.livechat_channel_member_history_ids.filtered(
                lambda h: h.livechat_member_type == "agent"
            ).id
            return [
                BusResult(
                    discuss_channel,
                    "discuss.channel/new_message",
                    {"store_data": transfer_message_data, "id": discuss_channel.id},
                ),
                BusResult(
                    (discuss_channel, "internal_users"),
                    "mail.record/insert",
                    {
                        "res.partner": [
                            {"id": self.chatbot_script.operator_partner_id.id, "user_ids": []}
                        ],
                    },
                ),
                BusResult(
                    discuss_channel,
                    "mail.record/insert",
                    {
                        "discuss.channel": [
                            {
                                "id": discuss_channel.id,
                                "livechat_channel_member_history_ids": [
                                    ["ADD", [agent_history_id]]
                                ],
                            },
                        ],
                        "im_livechat.channel.member.history": [
                            {
                                "channel_id": discuss_channel.id,
                                "id": agent_history_id,
                                "livechat_lang_codes": [],
                                "livechat_member_type": "agent",
                                "partner_id": self.partner_employee.id,
                                "member_id": member_emp.id,
                            }
                        ],
                        "res.partner": [
                            {
                                "avatar_128_access_token": self.partner_employee._get_avatar_128_access_token(),
                                "id": self.partner_employee.id,
                                "name": "Ernest Employee",
                                "user_livechat_username": False,
                                "write_date": fields.Datetime.to_string(
                                    self.partner_employee.write_date
                                ),
                            }
                        ],
                    },
                ),
                BusResult(
                    self.user_employee,
                    "discuss.channel/joined",
                    {
                        "channel_id": discuss_channel.id,
                        "invite_to_rtc_call": False,
                        "store_data": channel_data_join,
                        "invited_by_user_id": self.env.user.id,
                    },
                ),
                BusResult(
                    discuss_channel,
                    "mail.record/insert",
                    {
                        "discuss.channel": [{"id": discuss_channel.id, "member_count": 2}],
                        "discuss.channel.member": [
                            {
                                "channel_role": "owner",
                                "create_date": fields.Datetime.to_string(member_emp.create_date),
                                "id": member_emp.id,
                                "invitation_sent_dt": False,
                                "livechat_member_type": "agent",
                                "last_seen_dt": fields.Datetime.to_string(member_emp.last_seen_dt),
                                "partner_id": self.partner_employee.id,
                                "seen_message_id": False,
                                "channel_id": discuss_channel.id,
                            }
                        ],
                        "res.country": [
                            {"code": "BE", "id": self.env.ref("base.be").id, "name": "Belgium"}
                        ],
                        "res.partner": self._filter_partners_fields(
                            {
                                "active": True,
                                "avatar_128_access_token": self.partner_employee._get_avatar_128_access_token(),
                                "country_id": self.env.ref("base.be").id,
                                "id": self.partner_employee.id,
                                "is_public": False,
                                "mention_token": self.partner_employee._get_mention_token(),
                                "name": "Ernest Employee",
                                "user_livechat_username": False,
                                "write_date": fields.Datetime.to_string(
                                    self.partner_employee.write_date
                                ),
                            }
                        ),
                    },
                ),
                BusResult(
                    (discuss_channel, "internal_users"),
                    "mail.record/insert",
                    {
                        "res.partner": self._filter_partners_fields(
                            {
                                "agent_ids": [],
                                "email_normalized": "e.e@example.com",
                                "id": self.partner_employee.id,
                                "tz": False,
                                "upcoming_meeting_ids": [],
                                "user_ids": self.user_employee.ids,
                            },
                        ),
                        "res.users": self._filter_users_fields({
                            "all_employee_ids": [],
                            "should_display_in_call_im_status": False,
                            "id": self.user_employee.id,
                            "im_status": "offline",
                            "im_status_access_token": self.user_employee._get_im_status_access_token(),
                            "partner_id": self.partner_employee.id,
                        }),
                    },
                ),
                BusResult(
                    discuss_channel,
                    "discuss.channel/new_message",
                    {"store_data": joined_message_data, "id": discuss_channel.id},
                ),
                BusResult(
                    (discuss_channel, "internal_users"),
                    "mail.record/insert",
                    {
                        "res.partner": [
                            {"id": self.chatbot_script.operator_partner_id.id, "user_ids": []}
                        ],
                    },
                ),
                BusResult(
                    discuss_channel,
                    "mail.record/insert",
                    {
                        "discuss.channel": [{"id": discuss_channel.id, "member_count": 2}],
                        "discuss.channel.member": [{"_DELETE": True, "id": member_bot.id}],
                    },
                ),
                BusResult(
                    discuss_channel,
                    "mail.record/insert",
                    {
                        "discuss.channel": [
                            {
                                "id": discuss_channel.id,
                                "name": "OdooBot Ernest Employee",
                            },
                        ],
                    },
                ),
                BusResult(
                    discuss_channel,
                    "mail.record/insert",
                    {
                        "ChatbotStep": [
                            {
                                "id": [self.step_forward_operator.id, False],
                                "message": False,
                                "operatorFound": True,
                                "scriptStep": self.step_forward_operator.id,
                            }
                        ]
                    },
                ),
                BusResult(self.user_employee, "mail.record/insert", channel_data_emp),
            ]
        with self.assertBus(notifications):
            discuss_channel._forward_human_operator(self.step_forward_operator, users=self.user_employee)
        self.assertEqual(discuss_channel.name, "OdooBot Ernest Employee")
        self.assertEqual(discuss_channel.livechat_agent_partner_ids, self.partner_employee)
        self.assertEqual(discuss_channel.livechat_outcome, "no_answer")
        agent_member = discuss_channel.channel_member_ids.filtered(
            lambda m: m.partner_id == self.partner_employee and m.livechat_member_type == "agent",
        )
        self.assertTrue(agent_member)
        self.assertEqual(agent_member.message_unread_counter, 1, "the hand-over is unread for the agent")

    def test_forward_to_operator_posts_welcome_message(self):
        self.step_forward_operator.welcome_message = "<p>How can I help you?</p>"
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {
                "channel_id": self.livechat_channel.id,
                "chatbot_script_id": self.chatbot_script.id,
            },
        )
        discuss_channel = self.env["discuss.channel"].sudo().browse(data["channel_id"])
        with self.mock_datetime_and_now("2030-01-01 10:00:00"):
            discuss_channel._forward_human_operator(self.step_forward_operator, users=self.user_employee)
        welcome_message = discuss_channel.message_ids[0]
        self.assertEqual(welcome_message.author_id, self.partner_employee)
        self.assertEqual(welcome_message.body, "<p>How can I help you?</p>")
        agent_history = discuss_channel.livechat_channel_member_history_ids.filtered(
            lambda h: h.livechat_member_type == "agent",
        )
        self.assertEqual(agent_history.message_count, 0)
        self.assertFalse(agent_history.response_time_hour)
        with self.mock_datetime_and_now("2030-01-01 10:06:00"):
            discuss_channel.message_post(author_id=self.partner_employee.id, body="Hello", message_type="comment")
        self.assertEqual(discuss_channel.livechat_response_time_hour, 0.1)

    def test_chatbot_multiple_rules_on_same_url(self):
        bob_user = new_test_user(
            self.env, login="bob_user", groups="im_livechat.im_livechat_group_user,base.group_user"
        )
        chatbot_no_operator = self.env["chatbot.script"].create(
            {
                "title": "Chatbot operators not available",
                "script_step_ids": [
                    Command.create(
                        {
                            "step_type": "text",
                            "message": "I'm shown because there is no operator available",
                        }
                    )
                ],
            }
        )
        chatbot_operator = self.env["chatbot.script"].create(
            {
                "title": "Chatbot operators available",
                "script_step_ids": [
                    Command.create(
                        {
                            "step_type": "text",
                            "message": "I'm shown because there is an operator available",
                        }
                    )
                ],
            }
        )
        self.livechat_channel.user_ids += bob_user
        self.livechat_channel.rule_ids = self.env["im_livechat.channel.rule"].create(
            [
                {
                    "channel_id": self.livechat_channel.id,
                    "chatbot_script_id": chatbot_no_operator.id,
                    "chatbot_enabled_condition": "only_if_no_operator",
                    "regex_url": "/",
                    "sequence": 1,
                },
                {
                    "channel_id": self.livechat_channel.id,
                    "chatbot_script_id": chatbot_operator.id,
                    "regex_url": "/",
                    "sequence": 2,
                },
            ]
        )
        self.assertFalse(self.livechat_channel.available_operator_ids)
        self.assertEqual(
            self.env["im_livechat.channel.rule"]
            .match_rule(self.livechat_channel.id, "/")
            .chatbot_script_id,
            chatbot_no_operator,
        )
        self.env["mail.presence"]._update_presence(bob_user)
        # Force the recomputation of `available_operator_ids` after bob becomes online
        self.livechat_channel.invalidate_recordset(["available_operator_ids"])
        self.assertTrue(self.livechat_channel.available_operator_ids)
        self.assertEqual(
            self.env["im_livechat.channel.rule"]
            .match_rule(self.livechat_channel.id, "/")
            .chatbot_script_id,
            chatbot_operator,
        )

    def test_chatbot_enabled_condition(self):
        cases = [
            # condition - operator_available - expected_result
            ("only_if_no_operator", False, True),
            ("only_if_no_operator", True, False),
            ("only_if_operator", True, True),
            ("only_if_operator", False, False),
            ("always", False, True),
            ("always", True, True),
        ]
        for condition, operator_available, expected_result in cases:
            self.livechat_channel.user_ids.unlink()
            if operator_available:
                operator_user = new_test_user(
                    self.env,
                    login=f"operator_user_{condition}_{operator_available}_{expected_result}",
                    groups="im_livechat.im_livechat_group_user,base.group_user",
                )
                self.env["mail.presence"]._update_presence(operator_user)
                self.livechat_channel.user_ids = operator_user
            self.livechat_channel.rule_ids = self.env["im_livechat.channel.rule"].create(
                {
                    "channel_id": self.livechat_channel.id,
                    "chatbot_script_id": self.chatbot_script.id,
                    "chatbot_enabled_condition": condition,
                    "regex_url": "/",
                    "sequence": 1,
                }
            )
            matching_rule = (
                self.env["im_livechat.channel.rule"].match_rule(self.livechat_channel.id, "/")
                or self.env["im_livechat.channel.rule"]
            )
            self.assertEqual(
                matching_rule.chatbot_script_id,
                self.chatbot_script if expected_result else self.env["chatbot.script"],
                f"Condition: {condition}, Operator available: {operator_available}, Expected result: {expected_result}",
            )

    def test_chatbot_member_type(self):
        """Ensure livechat_member_type are correctly set when using chatbot with a logged in user."""
        self.authenticate(self.user_employee.login, self.user_employee.login)
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {
                "chatbot_script_id": self.chatbot_script.id,
                "channel_id": self.livechat_channel.id,
            },
        )
        discuss_channel = self.env["discuss.channel"].browse(data["channel_id"])
        self.assertEqual(
            discuss_channel.channel_member_ids.mapped("livechat_member_type"),
            ["bot", "visitor"],
        )

    def test_chatbot_clear_answers_on_step_type_change(self):
        chatbot = self.env['chatbot.script'].create({
            'title': 'Clear Answer Test Bot',
            'script_step_ids': [Command.create({
                'step_type': 'question_selection',
                'message': 'What do you want to do?',
                'answer_ids': [
                    Command.create({'name': 'Buy'}),
                    Command.create({'name': 'Support'}),
                ]
            })]
        })
        step = chatbot.script_step_ids[0]
        answers = {a.name: a for a in step.answer_ids}
        [step_2, step_3] = self.env['chatbot.script.step'].create([
            {
                'chatbot_script_id': chatbot.id,
                'step_type': 'text',
                'message': 'Great! Let me help you with buying.',
                'sequence': 2,
                'triggering_answer_ids': [Command.set(answers['Buy'].ids)],
            },
            {
                'chatbot_script_id': chatbot.id,
                'step_type': 'text',
                'message': 'Sure! I can assist you with support.',
                'sequence': 3,
                'triggering_answer_ids': [Command.set(answers['Support'].ids)],
            },
        ])
        action = self.env.ref('im_livechat.chatbot_script_action')
        self.start_tour(f"/odoo/action-{action.id}", 'change_chatbot_step_type', login='admin')
        self.assertFalse(step.answer_ids, "Answers were not cleared after step_type was changed.")
        self.assertFalse(step_2.triggering_answer_ids, "Step 2 still has stale triggering answers.")
        self.assertFalse(step_3.triggering_answer_ids, "Step 3 still has stale triggering answers.")

    def test_store_chatbot_answers_batched(self):
        channels = self.env["discuss.channel"].create([
            {"name": f"Livechat {i}", "channel_type": "livechat"}
            for i in range(4)
        ])
        selection_answer, raw_answer, *_ = self.env["chatbot.message"].create([
            {
                "discuss_channel_id": channels[0].id,
                "script_step_id": self.step_dispatch.id,
                "user_script_answer_id": self.step_dispatch_buy_software.id,
            },
            {
                "discuss_channel_id": channels[1].id,
                "script_step_id": self.step_email.id,
                "user_raw_answer": "<p>test@example.com</p>",
            },
            {
                "discuss_channel_id": channels[2].id,
                "script_step_id": self.step_email.id,
            },
            {
                "discuss_channel_id": channels[3].id,
                "script_step_id": self.step_email.id,
                "user_raw_answer": "<p>unrelated@example.com</p>",
            },
        ])
        # Warm related fields to isolate the answer lookup.
        Store().add(channels[:3], "_store_livechat_extra_fields")._build_result()
        with self.assertQueryCount(1):
            data = Store().add(channels[:3], "_store_livechat_extra_fields")._build_result()
        self.assertEqual(
            {channel["id"]: channel["chatbot_message_ids"] for channel in data["discuss.channel"]},
            {
                channels[0].id: [selection_answer.id],
                channels[1].id: [raw_answer.id],
                channels[2].id: [],
            },
        )
        self.assertEqual(
            {message["id"] for message in data["chatbot.message"]},
            {selection_answer.id, raw_answer.id},
        )

    def test_store_all_chatbot_answers_of_free_input_multi(self):
        chatbot_script = self.env["chatbot.script"].create({"title": "Feedback bot"})
        feedback_step = self.env["chatbot.script.step"].create({
            "chatbot_script_id": chatbot_script.id,
            "message": "Any feedback?",
            "step_type": "free_input_multi",
        })
        self.livechat_channel.rule_ids = self.env["im_livechat.channel.rule"].create({
            "channel_id": self.livechat_channel.id,
            "chatbot_script_id": chatbot_script.id,
        })
        data = self.make_jsonrpc_request("/im_livechat/get_session", {
            "channel_id": self.livechat_channel.id,
            "chatbot_script_id": chatbot_script.id,
        })
        discuss_channel = self.env["discuss.channel"].browse(data["channel_id"])
        self.assertEqual(discuss_channel.chatbot_current_step_id, feedback_step)
        self.make_jsonrpc_request("/mail/message/post", {
            "thread_model": "discuss.channel",
            "thread_id": discuss_channel.id,
            "post_data": {
                "body": "Great product",
                "message_type": "comment",
                "subtype_xmlid": "mail.mt_comment",
            },
        })
        self._post_answer_and_trigger_next_step(discuss_channel, body="Needs a dark mode")
        self.make_jsonrpc_request("/im_livechat/feedback", {
            "channel_id": discuss_channel.id,
            "rate": 5,
            "reason": "Nice bot",
        })
        data = Store().add(discuss_channel, "_store_livechat_extra_fields")._build_result()
        answers = self.env["chatbot.message"].browse(
            sorted(message["id"] for message in data["chatbot.message"])
        )
        self.assertEqual(
            [html2plaintext(answer) for answer in answers.mapped("user_raw_answer")],
            ["Great product", "Needs a dark mode"],
        )

    def test_chatbot_answers_shown_in_info_panel_even_when_messages_not_loaded(self):
        operator = new_test_user(
            self.env,
            login="operator_chatbot_test",
            groups="base.group_user,im_livechat.im_livechat_group_manager",
        )
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {
                "chatbot_script_id": self.chatbot_script.id,
                "channel_id": self.livechat_channel.id,
            },
        )
        discuss_channel = self.env["discuss.channel"].browse(data["channel_id"])
        self._post_answer_and_trigger_next_step(
            discuss_channel, chatbot_script_answer=self.step_dispatch_buy_software
        )
        self._post_answer_and_trigger_next_step(discuss_channel, email="test@example.com")
        # Fill the channel so the chatbot answer messages are not part of the initially
        # loaded messages.
        for i in range(100):
            discuss_channel.sudo().message_post(body=f"filler {i}", message_type="comment")
        self.start_tour(
            f"/odoo/discuss?active_id={discuss_channel.id}",
            "im_livechat_info_panel_tour",
            login=operator.login,
        )

    def test_chatbot_without_operator(self):
        chatbot_script = self.env["chatbot.script"].create({"title": "Question bot"})
        self.env["chatbot.script.step"].create([
            {
                "chatbot_script_id": chatbot_script.id,
                "message": "What is your question?",
                "step_type": "free_input_single",
            },
            {
                "chatbot_script_id": chatbot_script.id,
                "message": "Forwarding to operator",
                "step_type": "forward_operator",
            },
        ])
        self.livechat_channel.user_ids = False  # no operator
        self.livechat_channel.rule_ids = self.env["im_livechat.channel.rule"].create({
            "channel_id": self.livechat_channel.id,
            "chatbot_script_id": chatbot_script.id,
            "regex_url": "/",
        })
        data = self.make_jsonrpc_request("/im_livechat/get_session", {
            "anonymous_name": "Test Visitor",
            "channel_id": self.livechat_channel.id,
            "chatbot_script_id": chatbot_script.id,
        })
        discuss_channel = self.env["discuss.channel"].browse(data["channel_id"])
        self._post_answer_and_trigger_next_step(
            discuss_channel,
            "Connect to Operator",
        )
        self.make_jsonrpc_request("/chatbot/step/trigger", {
            "channel_id": discuss_channel.id,
            "chatbot_script_id": chatbot_script.id,
        })
        self.assertTrue(discuss_channel.livechat_end_dt, "The livechat session must be inactive since there is no operator available.")

    def test_chatbot_answer_read_from_visitor_channel(self):
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {
                "chatbot_script_id": self.chatbot_script.id,
                "channel_id": self.livechat_channel.id,
            },
        )
        discuss_channel = self.env["discuss.channel"].browse(data["channel_id"])
        self._post_answer_and_trigger_next_step(
            discuss_channel,
            chatbot_script_answer=self.step_dispatch_buy_software,
        )
        self.assertEqual(discuss_channel.chatbot_current_step_id, self.step_email)
        data = self.make_jsonrpc_request(
            "/mail/message/post",
            {
                "thread_model": "discuss.channel",
                "thread_id": discuss_channel.id,
                "post_data": {
                    "body": "visitor@example.com",
                    "message_type": "comment",
                    "subtype_xmlid": "mail.mt_comment",
                },
            },
        )
        other_channel = self.env["discuss.channel"]._create_group(
            users_to=self.user_employee,
        )
        other_message = other_channel.message_post(
            body="Other body",
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        self.assertGreater(other_message.id, data["message_id"])
        params = {"channel_id": (discuss_channel | other_channel).ids}
        with mute_logger("odoo.domains"):
            result = self.make_jsonrpc_request("/chatbot/step/validate_contact_info", params)
            self.assertTrue(result["success"])
            self.make_jsonrpc_request("/chatbot/step/trigger", params)
        self.assertEqual(discuss_channel.chatbot_current_step_id, self.step_email_validated)
        self.assertNotIn("Other body", "".join(discuss_channel.message_ids.mapped("body")))

    def test_invalid_regex_url_raises_validation_error(self):
        with self.assertRaisesRegex(ValidationError, "The URL Regex '\\[' is not valid."):
            self.env["im_livechat.channel.rule"].create({
                "channel_id": self.livechat_channel.id,
                "regex_url": "[",
            })
