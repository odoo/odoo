import json
from datetime import timedelta
from freezegun import freeze_time
from markupsafe import Markup
from unittest.mock import patch

from odoo import Command, fields
from odoo.tests import JsonRpcException, new_test_user, users
from odoo.addons.im_livechat.tests.common import TestImLivechatCommon, TestGetOperatorCommon
from odoo.addons.bus.tests.common import BusResult
from odoo.addons.mail.tests.common import MailCase
from odoo.addons.mail.tools.discuss import Store


class TestDiscussChannel(TestImLivechatCommon, TestGetOperatorCommon, MailCase):
    def test_unfollow_from_non_member_does_not_close_livechat(self):
        bob_user = new_test_user(
            self.env, "bob_user", groups="base.group_user,im_livechat.im_livechat_group_manager"
        )
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session", {"channel_id": self.livechat_channel.id}
        )
        chat = self.env["discuss.channel"].browse(data["channel_id"])
        self.assertFalse(chat.livechat_end_dt)
        chat.with_user(bob_user).action_unfollow()
        self.assertFalse(chat.livechat_end_dt)
        agent_user = chat.livechat_agent_partner_ids.mapped("main_user_id")
        chat.with_user(agent_user).action_unfollow()
        self.assertTrue(chat.livechat_end_dt)

    def test_human_operator_failure_states(self):
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session", {"channel_id": self.livechat_channel.id}
        )
        chat = self.env["discuss.channel"].browse(data["channel_id"])
        self.assertFalse(chat.chatbot_current_step_id)  # assert there is no chatbot
        self.assertEqual(chat.livechat_failure, "no_answer")
        agent_user = chat.livechat_agent_partner_ids.mapped("main_user_id")
        chat.with_user(agent_user).message_post(
            body="I am here to help!",
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        self.assertEqual(chat.livechat_failure, "no_failure")

    def test_agent_message_does_not_rewrite_unchanged_livechat_failure(self):
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session", {"channel_id": self.livechat_channel.id}
        )
        chat = self.env["discuss.channel"].browse(data["channel_id"])
        agent_user = chat.livechat_agent_partner_ids.mapped("main_user_id")
        self.assertEqual(chat.livechat_failure, "no_answer")
        # First agent message moves the failure to "no_failure".
        chat.with_user(agent_user).message_post(
            body="I am here to help!",
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        self.assertEqual(chat.livechat_failure, "no_failure")
        # A second agent message must not write livechat_failure again.
        DiscussChannel = self.env.registry["discuss.channel"]
        original_write = DiscussChannel.write
        failure_writes = []

        def tracking_write(records, vals):
            if "livechat_failure" in vals:
                failure_writes.append(vals["livechat_failure"])
            return original_write(records, vals)

        with patch.object(DiscussChannel, "write", tracking_write):
            chat.with_user(agent_user).message_post(
                body="Anything else?",
                message_type="comment",
                subtype_xmlid="mail.mt_comment",
            )
        self.assertEqual(
            failure_writes,
            [],
            "a redundant agent message should not re-write livechat_failure",
        )
        self.assertEqual(chat.livechat_failure, "no_failure")

    def test_chatbot_failure_states(self):
        chatbot_script = self.env["chatbot.script"].create({"title": "Testing Bot"})
        self.livechat_channel.rule_ids = [(0, 0, {"chatbot_script_id": chatbot_script.id})]
        self.env["chatbot.script.step"].create({
            "step_type": "forward_operator",
            "message": "I will transfer you to a human.",
            "chatbot_script_id": chatbot_script.id,
        })
        bob_operator = new_test_user(
            self.env, "bob_user", groups="im_livechat.im_livechat_group_user"
        )
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {"chatbot_script_id": chatbot_script.id, "channel_id": self.livechat_channel.id},
        )
        chat = self.env["discuss.channel"].browse(data["channel_id"])
        self.assertTrue(chat.chatbot_current_step_id)  # assert there is a chatbot
        self.assertEqual(chat.livechat_failure, "no_failure")
        self.livechat_channel.user_ids = False  # remove operators so forwarding will fail
        chat._forward_human_operator(chat.chatbot_current_step_id)
        self.assertEqual(chat.livechat_failure, "no_agent")
        self.livechat_channel.user_ids += bob_operator
        self.assertTrue(self.livechat_channel.available_operator_ids)
        chat._forward_human_operator(chat.chatbot_current_step_id)
        self.assertEqual(chat.livechat_agent_partner_ids, bob_operator.partner_id)
        self.assertEqual(chat.livechat_failure, "no_answer")
        chat.with_user(bob_operator).message_post(
            body="I am here to help!",
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        self.assertEqual(chat.livechat_failure, "no_failure")

    def test_livechat_description_sync_to_internal_user_bus(self):
        """Test the description of a livechat conversation is sent to the internal user bus."""
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {"channel_id": self.livechat_channel.id},
        )
        channel = self.env["discuss.channel"].browse(data["channel_id"])
        with self.assertBus(
            [
                BusResult(
                    (channel, "internal_users"),
                    "mail.record/insert",
                    {
                        "discuss.channel": [
                            {
                                "id": channel.id,
                                "description": "Description of the conversation",
                            }
                        ]
                    },
                ),
            ],
        ):
            channel.description = "Description of the conversation"

    def test_livechat_description_editable_by_non_member_operator(self):
        operator = new_test_user(
            self.env,
            "operator_non_member",
            groups="base.group_user,im_livechat.im_livechat_group_user",
        )
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {"channel_id": self.livechat_channel.id},
        )
        self.livechat_channel.user_ids |= operator
        channel = self.env["discuss.channel"].browse(data["channel_id"])
        self.assertNotIn(operator.partner_id, channel.livechat_agent_partner_ids)
        self.assertTrue(operator.has_access_livechat)
        channel.with_user(operator).channel_change_description("Updated by non-member operator")
        self.assertEqual(channel.description, "Updated by non-member operator")

    def test_livechat_note_sync_to_internal_user_bus(self):
        """Test that a livechat note is sent to the internal user bus."""
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {"channel_id": self.livechat_channel.id},
        )
        channel = self.env["discuss.channel"].browse(data["channel_id"])
        with self.assertBus(
            [
                BusResult(
                    (channel, "internal_users"),
                    "mail.record/insert",
                    {
                        "discuss.channel": [
                            {
                                "id": channel.id,
                                "livechat_note": [
                                    "markup",
                                    "<p>This is a note for the internal user.</p>",
                                ],
                            }
                        ]
                    },
                ),
            ],
        ):
            channel.livechat_note = "This is a note for the internal user."

    def test_livechat_status_sync_to_internal_user_bus(self):
        """Test that a livechat status is sent to the internal user bus."""
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {"channel_id": self.livechat_channel.id},
        )
        channel = self.env["discuss.channel"].browse(data["channel_id"])
        message = channel.message_post(body="I need help", message_type="comment")
        group = self.env.ref("im_livechat.im_livechat_group_user")

        with self.assertBus(
            lambda: [
                BusResult(
                    (channel, "internal_users"),
                    "mail.record/insert",
                    Store(bus_channel=channel, bus_subchannel="internal_users").add(
                        channel,
                        ["livechat_status", "livechat_looking_for_help_since_dt"],
                    )._build_result(),
                ),
                BusResult(
                    (group, "LOOKING_FOR_HELP"),
                    "mail.record/insert",
                    Store(bus_channel=group, bus_subchannel="LOOKING_FOR_HELP")
                    .add(channel, "_store_channel_fields")
                    .add(message, "_store_message_fields")
                    .add(channel, lambda res: res.attr("last_message_fetched", True, version=False))
                    ._build_result(),
                ),
            ],
        ):
            channel.livechat_status = "need_help"

    def test_livechat_status_switch_on_operator_joined_batch(self):
        """Test that the livechat status switches to 'in_progress' when an operator joins multiple channels in a batch,
        and ensure re-adding the same member does not change the status."""
        channel_1 = self.env["discuss.channel"].create({
            "name": "Livechat Channel 1",
            "channel_type": "livechat",
        })
        channel_1._add_members(users=self.operators[0])
        channel_2 = self.env["discuss.channel"].create({
            "name": "Livechat Channel 2",
            "channel_type": "livechat",
        })
        channel_2._add_members(users=self.operators[0])
        bob_operator = new_test_user(self.env, "bob_user", groups="im_livechat.im_livechat_group_user")
        channel_1.livechat_status = "need_help"
        channel_2.livechat_status = "need_help"
        self.assertEqual(channel_1.livechat_status, "need_help")
        self.assertEqual(channel_2.livechat_status, "need_help")
        self.assertFalse(channel_1.livechat_end_dt)
        self.assertFalse(channel_2.livechat_end_dt)

        # Add the operator to both channels in a batch, which should switch their status to 'in_progress'
        self.assertEqual(channel_1.livechat_agent_partner_ids, self.operators[0].partner_id)
        agent_user = channel_1.livechat_agent_partner_ids.mapped("main_user_id")
        (channel_1 | channel_2).with_user(agent_user)._add_members(users=bob_operator)
        self.assertEqual(channel_1.livechat_status, "in_progress")
        self.assertEqual(channel_2.livechat_status, "in_progress")

        # Re-add the same operator and ensure the status does not change
        channel_1.livechat_status = "need_help"
        self.assertEqual(channel_1.livechat_status, "need_help")
        self.assertEqual(channel_1.livechat_agent_partner_ids, bob_operator.partner_id | self.operators[0].partner_id)
        channel_1.with_user(agent_user)._add_members(users=bob_operator)
        self.assertEqual(channel_1.livechat_status, "need_help")

    def test_join_livechat_needing_help(self):
        bob = self._create_operator()
        john = self._create_operator()
        jane = self._create_operator()
        livechat_channel = self.env["im_livechat.channel"].create(
            {"name": "Livechat Channel", "user_ids": (bob + jane + john).ids},
        )
        chat = self._create_conversation(livechat_channel, bob)
        chat.livechat_status = "need_help"
        has_joined = chat.with_user(john).livechat_join_channel_needing_help()
        self.assertTrue(has_joined)
        self.assertIn(john.partner_id, chat.channel_member_ids.partner_id)
        self.assertEqual(chat.livechat_status, "in_progress")
        has_joined = chat.with_user(jane).livechat_join_channel_needing_help()
        self.assertFalse(has_joined)
        self.assertNotIn(jane.partner_id, chat.channel_member_ids.partner_id)

    @users("michel")
    def test_livechat_conversation_history(self):
        """Test livechat conversation history formatting"""
        def _convert_attachment_to_html(attachment):
            attachment_data = {
                "id": attachment.id,
                "access_token": attachment.access_token,
                "checksum": attachment.checksum,
                "extension": "txt",
                "mimetype": attachment.mimetype,
                "filename": attachment.display_name,
                "url": attachment.url,
            }
            return Markup(
                "<div data-embedded='file' data-oe-protected='true' contenteditable='false' data-embedded-props='%s'/>",
            ) % json.dumps({"fileData": attachment_data})

        channel = self.env["discuss.channel"].create(
            {
                "name": "test",
                "channel_type": "livechat",
                "channel_member_ids": [
                    Command.create({"partner_id": self.operators[0].partner_id.id}),
                    Command.create({"partner_id": self.visitor_user.partner_id.id}),
                ],
            }
        )
        attachment1 = self.env["ir.attachment"].create({"name": "test.txt"})
        attachment2 = self.env["ir.attachment"].with_user(self.visitor_user).create({"name": "test2.txt"})
        channel.message_post(body="Operator Here", message_type="comment")
        channel.message_post(body="", message_type="comment", attachment_ids=[attachment1.id])
        channel.with_user(self.visitor_user).message_post(body="Visitor Here", message_type="comment")
        channel.with_user(self.visitor_user).message_post(body="", message_type="comment", attachment_ids=[attachment2.id])
        channel.message_post(body="Some notification", message_type="notification")
        channel_history = channel.with_user(self.visitor_user)._get_channel_history()
        self.assertEqual(
            channel_history,
            "<strong>Michel Operator:</strong><br/>Operator Here<br/>%(attachment_1)s<br/>"
            "<br/><strong>Rajesh:</strong><br/>Visitor Here<br/>%(attachment_2)s"
            % {
                "attachment_1": _convert_attachment_to_html(attachment1),
                "attachment_2": _convert_attachment_to_html(attachment2),
            },
        )

    def test_gc_bot_sessions_after_one_day_inactivity(self):
        chatbot_script = self.env["chatbot.script"].create({"title": "Testing Bot"})
        self.livechat_channel.rule_ids = [Command.create({"chatbot_script_id": chatbot_script.id})]
        self.env["chatbot.script.step"].create({
            "chatbot_script_id": chatbot_script.id,
            "message": "Hello joey, how you doing?",
            "step_type": "text",
        })
        # Simulate a day of inactivity over the end of DST in Europe/Brussels.
        with freeze_time("2026-10-24 21:00:00"):
            data = self.make_jsonrpc_request(
                "/im_livechat/get_session",
                {
                    "anonymous_name": "Thomas",
                    "chatbot_script_id": chatbot_script.id,
                    "channel_id": self.livechat_channel.id,
                },
            )
        channel = self.env["discuss.channel"].browse(data["channel_id"])
        with freeze_time("2026-10-25 20:00:00"):
            channel.with_context(tz="Europe/Brussels")._gc_bot_only_ongoing_sessions()
            self.assertFalse(channel.livechat_end_dt)
        with freeze_time("2026-10-25 21:00:00"):
            channel.with_context(tz="Europe/Brussels")._gc_bot_only_ongoing_sessions()
        self.assertTrue(channel.livechat_end_dt)

    def test_gc_empty_livechat_sessions(self):
        with self.mock_datetime_and_now(self.env.cr.now() - timedelta(hours=2)):
            empty_session, session = self.env["discuss.channel"].create([
                {
                    "channel_type": "livechat",
                    "livechat_channel_id": self.livechat_channel.id,
                    "name": "Empty",
                },
                {
                    "channel_type": "livechat",
                    "livechat_channel_id": self.livechat_channel.id,
                    "name": "Not empty",
                },
            ])
            session.message_post(body="Hello", message_type="comment")
            self.env.flush_all()
        self.env["discuss.channel"]._gc_empty_livechat_sessions()
        self.assertFalse(empty_session.exists())
        self.assertTrue(session.exists())

    def test_expertises_added_from_discuss_are_kept(self):
        bob = self._create_operator()
        jane = self._create_operator()
        dog_expertise = self.env["im_livechat.expertise"].create({"name": "Dog"})
        operator_expertise_ids = dog_expertise
        chatbot_script = self.env["chatbot.script"].create({"title": "Testing Bot"})
        self.env["chatbot.script.step"].create(
            [
                {
                    "chatbot_script_id": chatbot_script.id,
                    "message": "Hello, how can I help you?",
                    "step_type": "free_input_single",
                },
                {
                    "chatbot_script_id": chatbot_script.id,
                    "operator_expertise_ids": operator_expertise_ids,
                    "step_type": "forward_operator",
                },
            ]
        )
        self.livechat_channel.user_ids = jane
        self.livechat_channel.rule_ids = [Command.create({"chatbot_script_id": chatbot_script.id})]
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {
                "chatbot_script_id": chatbot_script.id,
                "channel_id": self.livechat_channel.id,
            },
        )
        channel = self.env["discuss.channel"].browse(data["channel_id"])
        self.make_jsonrpc_request(
            "/chatbot/step/trigger",
            {"channel_id": channel.id, "chatbot_script_id": chatbot_script.id},
        )
        self.assertIn(jane.partner_id, channel.livechat_agent_history_ids.partner_id)
        self.assertEqual(channel.livechat_expertise_ids, operator_expertise_ids)
        cat_expertise = self.env["im_livechat.expertise"].create({"name": "Cat"})
        self.authenticate(jane.login, jane.login)
        self.make_jsonrpc_request(
            "/im_livechat/conversation/write_expertises",
            {
                "channel_id": channel.id,
                "orm_commands": [Command.link(cat_expertise.id)],
            },
        )
        self.assertEqual(channel.livechat_expertise_ids, operator_expertise_ids | cat_expertise)
        channel._add_members(users=bob)
        self.assertEqual(channel.livechat_expertise_ids, operator_expertise_ids | cat_expertise)

    def test_update_session_status_and_lang(self):
        bob = self._create_operator()
        self.livechat_channel.user_ids = bob
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {"channel_id": self.livechat_channel.id},
        )
        self.authenticate(bob.login, bob.login)
        channel = self.env["discuss.channel"].browse(data["channel_id"])
        self.assertFalse(channel.livechat_looking_for_help_since_dt)
        self.make_jsonrpc_request(
            "/im_livechat/session/update_status",
            {"channel_id": channel.id, "livechat_status": "need_help"},
        )
        self.assertTrue(channel.livechat_looking_for_help_since_dt)
        self.make_jsonrpc_request(
            "/im_livechat/session/update_status",
            {"channel_id": channel.id, "livechat_status": "in_progress"},
        )
        self.assertFalse(channel.livechat_looking_for_help_since_dt)
        self.make_jsonrpc_request(
            "/im_livechat/session/update_status",
            {"channel_id": channel.id, "livechat_status": "need_help"},
        )
        self.assertTrue(channel.livechat_looking_for_help_since_dt)
        channel.livechat_end_dt = fields.Datetime.now()
        self.assertFalse(channel.livechat_looking_for_help_since_dt)
        fr_lang = self.env.ref("base.lang_fr")
        self.assertFalse(fr_lang.active)
        self.make_jsonrpc_request(
            "/im_livechat/session/update_lang",
            {"channel_id": channel.id, "lang_code": "fr_FR"},
        )
        self.assertEqual(channel.livechat_lang_id, fr_lang)
        bob.group_ids -= self.env.ref("im_livechat.im_livechat_group_user")
        with self.assertRaises(JsonRpcException) as error_catcher:
            self.make_jsonrpc_request(
                "/im_livechat/session/update_lang",
                {"channel_id": channel.id, "lang_code": "en_US"},
            )
        self.assertEqual(error_catcher.exception.args[0], "werkzeug.exceptions.NotFound")
        self.assertEqual(channel.livechat_lang_id, fr_lang)

    def test_search_returns_livechat_last_message(self):
        channel = self._create_conversation(self.livechat_channel, self.operators[0])
        self.authenticate(self.operators[0].login, self.password)
        data = self.make_jsonrpc_request("/discuss/search", {"term": channel.name})
        found_message_ids = [m["id"] for m in data.get("mail.message", [])]
        self.assertEqual(found_message_ids, [channel.message_ids[0].id])

    @freeze_time("2026-07-06 06:07:00")
    def test_store_recent_channels(self):
        now = fields.Datetime.now()
        (
            ongoing_older_interest,
            ongoing_same_interest_older_id,
            ongoing_same_interest_newer_id,
            closed_newer_end,
            closed_older_end,
            _outside_window,
            partner_source,
        ) = self.env["discuss.channel"].create([
            {
                "name": "Partner Conversation",
                "channel_type": "livechat",
                "last_interest_dt": last_interest_dt,
                "livechat_end_dt": livechat_end_dt,
                "livechat_channel_member_history_ids": [
                    Command.create({"livechat_member_type": "visitor", "partner_id": self.visitor_user.partner_id.id}),
                ],
            }
            for last_interest_dt, livechat_end_dt in [
                (now - timedelta(hours=2), False),
                (now - timedelta(hours=1), False),
                (now - timedelta(hours=1), False),
                (now - timedelta(hours=3), now - timedelta(hours=1)),
                (now - timedelta(hours=2), now - timedelta(hours=1, minutes=30)),
                (now - timedelta(days=8), False),
                (now, False),
            ]
        ])
        guest = self.env["mail.guest"].create({"name": "Guest Visitor"})
        guest_channels = self.env["discuss.channel"].create([
            {
                "name": f"Guest Conversation {index}",
                "channel_type": "livechat",
                "livechat_channel_member_history_ids": [
                    Command.create({"guest_id": guest.id, "livechat_member_type": "visitor"}),
                ],
            }
            for index in range(7)
        ])
        guest_source = guest_channels[0]
        self.authenticate(self.operators[0].login, self.password)
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/im_livechat/recent_channels", {"channel_id": partner_source.id}]]},
        )
        partner_source_data = next(channel for channel in data["discuss.channel"] if channel["id"] == partner_source.id)
        self.assertEqual(
            partner_source_data["recent_channel_ids"],
            [
                ongoing_same_interest_newer_id.id,
                ongoing_same_interest_older_id.id,
                ongoing_older_interest.id,
                closed_newer_end.id,
                closed_older_end.id,
            ],
        )
        self.assertFalse(partner_source_data["has_more_recent_channels"])
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/im_livechat/recent_channels", {"channel_id": guest_source.id}]]},
        )
        guest_source_data = next(channel for channel in data["discuss.channel"] if channel["id"] == guest_source.id)
        self.assertEqual(guest_source_data["recent_channel_ids"], list(reversed(guest_channels[-5:].ids)))
        self.assertTrue(guest_source_data["has_more_recent_channels"])
        self.assertEqual(
            self.env["discuss.channel"].search(guest_source.action_recent_channels()["domain"]),
            guest_channels[1:],
        )

    def test_store_recent_channels_non_livechat_user(self):
        partner = self.env["res.partner"].create({"name": "Partner Visitor"})
        guest = self.env["mail.guest"].create({"name": "Guest Visitor"})
        source, partner_channel, guest_channel, unreadable_channel = self.env["discuss.channel"].create([
            {
                "name": name,
                "channel_type": "livechat",
                "livechat_channel_member_history_ids": [
                    Command.create({"livechat_member_type": "visitor", **visitor_vals})
                    for visitor_vals in visitors
                ],
            }
            for name, visitors in [
                ("Source", [{"partner_id": partner.id}, {"guest_id": guest.id}]),
                ("Partner Conversation", [{"partner_id": partner.id}]),
                ("Guest Conversation", [{"guest_id": guest.id}]),
                ("Unreadable Conversation", [{"guest_id": guest.id}]),
            ]
        ])
        user = new_test_user(self.env, "internal_not_livechat", groups="base.group_user")
        (source | partner_channel | guest_channel)._add_members(users=user)
        self.authenticate(user.login, user.login)
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/im_livechat/recent_channels", {"channel_id": source.id}]]},
        )
        source_data = next(channel for channel in data["discuss.channel"] if channel["id"] == source.id)
        self.assertEqual(source_data["recent_channel_ids"], (guest_channel | partner_channel).ids)
        source = source.with_user(user)
        self.assertEqual(
            source.env["discuss.channel"].search(source.action_recent_channels()["domain"]),
            partner_channel | guest_channel,
        )
        self.assertFalse(unreadable_channel.with_user(user).has_access("read"))

    def test_request_browsing_history(self):
        self.authenticate(None, None)
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session", {"channel_id": self.livechat_channel.id},
        )
        channel = self.env["discuss.channel"].browse(data["channel_id"])
        agent = channel.livechat_agent_partner_ids.user_ids
        guest = channel.channel_member_ids.guest_id
        with self.assertBus(BusResult(guest, "im_livechat.history/request", {
            "id": channel.id,
            "partner_id": agent.partner_id.id,
            "request_id": "history-request",
        })):
            channel.with_user(agent).request_browsing_history("history-request")
        other_agent = (self.operators - agent)[0]
        other_agent.group_ids |= self.env.ref("im_livechat.im_livechat_group_user")
        with self.assertBus([]):
            channel.with_user(other_agent).request_browsing_history("non-member-request")

    def test_history_filters_unsafe_pages(self):
        self.authenticate(None, None)
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session", {"channel_id": self.livechat_channel.id},
        )
        channel = self.env["discuss.channel"].browse(data["channel_id"])
        agent = channel.livechat_agent_partner_ids.user_ids
        page = {
            "url": "https://example.com/contactus",
            "title": "Contact us",
            "visit_datetime": "2026-11-04T10:00:00.000Z",
        }
        invalid_pages = [
            {**page, "url": "javascript:alert(1)"},
            {"url": page["url"], "title": page["title"]},
            {**page, "visit_datetime": "not-a-date"},
            {**page, "visit_datetime": "2026-02-30T10:00:00.000Z"},
        ]
        with self.assertBus(BusResult(agent, "im_livechat.history/response", {
            "channel_id": channel.id,
            "request_id": "history-request",
            "page_history": [page] * 3,
        })):
            self.make_jsonrpc_request("/im_livechat/history", {
                "channel_id": channel.id,
                "pid": agent.partner_id.id,
                "request_id": "history-request",
                "page_history": invalid_pages + [page] * 4,
            })
        other_agent = (self.operators - agent)[0]
        other_agent.group_ids |= self.env.ref("im_livechat.im_livechat_group_user")
        with self.assertBus([]):
            self.make_jsonrpc_request("/im_livechat/history", {
                "channel_id": channel.id,
                "pid": other_agent.partner_id.id,
                "request_id": "history-request",
                "page_history": [page],
            })
