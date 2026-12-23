# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta

from odoo.tests import new_test_user
from odoo.exceptions import AccessError, ValidationError
from odoo.addons.bus.tests.common import BusResult
from odoo.addons.im_livechat.tests.common import TestImLivechatCommon
from odoo.addons.im_livechat.tests.test_get_operator import TestGetOperator
from odoo.fields import Command, Datetime


class TestImLivechatChannel(TestImLivechatCommon, TestGetOperator):
    def test_user_cant_join_livechat_channel(self):
        bob_user = new_test_user(self.env, "bob_user", groups="base.group_user")
        with self.assertRaises(AccessError):
            self.livechat_channel.with_user(bob_user).action_join()

    def test_operator_join_leave_livechat_channel(self):
        bob_operator = new_test_user(
            self.env, "bob_user", groups="base.group_user,im_livechat.im_livechat_group_user"
        )
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)
        self.livechat_channel.with_user(bob_operator).action_join()
        self.assertIn(bob_operator, self.livechat_channel.user_ids)
        self.livechat_channel.with_user(bob_operator).action_quit()
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)

    def test_bus_notify_operators_on_create_write_unlink(self):
        bob = new_test_user(
            self.env, "bob_user", groups="base.group_user,im_livechat.im_livechat_group_user"
        )
        group_livechat_user = self.env.ref("im_livechat.im_livechat_group_user")
        with self.assertBus(lambda: [
            BusResult(group_livechat_user, "mail.record/insert", {
                "im_livechat.channel": [{"id": channel.id, "name": "HR"}],
            }),
            BusResult(bob, "mail.record/insert", {
                "im_livechat.channel": [{"id": channel.id, "are_you_inside": True, "name": "HR"}],
            }),
        ]):
            channel = self.env["im_livechat.channel"].create({"name": "HR", "user_ids": bob.ids})
        with self.assertBus(BusResult(bob, "mail.record/insert", {
            "im_livechat.channel": [{"id": channel.id, "are_you_inside": False, "name": "HR"}],
        })):
            channel.user_ids = [Command.unlink(bob.id)]
        joined_channel = self.env["im_livechat.channel"].create({"name": "IT", "user_ids": bob.ids})
        with self.assertBus(BusResult(bob, "mail.record/insert", {
            "im_livechat.channel": [{"id": channel.id, "are_you_inside": True, "name": "HR"}],
        })):
            (channel | joined_channel).user_ids = [Command.link(bob.id)]
        with self.assertBus([]):
            channel.write({"primary_color": "#000000", "user_ids": [Command.link(bob.id)]})
        with self.assertBus(BusResult(group_livechat_user, "mail.record/insert", {
            "im_livechat.channel": [{"id": channel.id, "name": "Sales"}],
        })):
            channel.name = "Sales"
        with self.assertBus(BusResult(group_livechat_user, "mail.record/insert", {
            "im_livechat.channel": [{"id": channel.id, "_DELETE": True}],
        })):
            channel.unlink()

    def test_leave_livechat_channels_when_operator_access_revoked(self):
        bob_operator = new_test_user(
            self.env, "bob_user", groups="im_livechat.im_livechat_group_user"
        )
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)
        self.livechat_channel.with_user(bob_operator).action_join()
        self.assertIn(bob_operator, self.livechat_channel.user_ids)
        livechat_operator_group = self.env.ref("im_livechat.im_livechat_group_user")
        bob_operator.write({
            "group_ids": [Command.unlink(livechat_operator_group.id)],
        })
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)
        bob_operator.write({
            "group_ids": [Command.link(livechat_operator_group.id)],
        })
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)

    def test_leave_livechat_channels_when_manager_access_revoked(self):
        bob_operator = new_test_user(
            self.env, "bob_user", groups="im_livechat.im_livechat_group_manager"
        )
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)
        self.livechat_channel.with_user(bob_operator).action_join()
        self.assertIn(bob_operator, self.livechat_channel.user_ids)
        livechat_manager_group = self.env.ref("im_livechat.im_livechat_group_manager")
        bob_operator.write({
            "group_ids": [Command.unlink(livechat_manager_group.id)],
        })
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)
        bob_operator.write({
            "group_ids": [Command.link(livechat_manager_group.id)],
        })
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)

    def test_leave_livechat_channels_when_operator_removed_from_group(self):
        bob_operator = new_test_user(
            self.env, "bob_user", groups="im_livechat.im_livechat_group_user"
        )
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)
        self.livechat_channel.with_user(bob_operator).action_join()
        self.assertIn(bob_operator, self.livechat_channel.user_ids)
        livechat_operator_group = self.env.ref("im_livechat.im_livechat_group_user")
        livechat_operator_group.write({
            "user_ids": [Command.unlink(bob_operator.id)],
        })
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)
        livechat_operator_group.write({
            "user_ids": [Command.link(bob_operator.id)],
        })
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)

    def test_leave_livechat_channels_when_manager_removed_from_group(self):
        bob_operator = new_test_user(
            self.env, "bob_user", groups="im_livechat.im_livechat_group_manager"
        )
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)
        self.livechat_channel.with_user(bob_operator).action_join()
        self.assertIn(bob_operator, self.livechat_channel.user_ids)
        livechat_manager_group = self.env.ref("im_livechat.im_livechat_group_manager")
        livechat_manager_group.write({
            "user_ids": [Command.unlink(bob_operator.id)],
        })
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)
        livechat_manager_group.write({
            "user_ids": [Command.link(bob_operator.id)],
        })
        self.assertNotIn(bob_operator, self.livechat_channel.user_ids)

    def test_review_link(self):
        with self.assertRaises(ValidationError):
            self.livechat_channel.review_link = "javascript:alert('hello')"
        with self.assertRaises(ValidationError):
            self.livechat_channel.review_link = "https://"
        self.livechat_channel.review_link = "https://www.odoo.com"
        self.assertEqual(self.livechat_channel.review_link, "https://www.odoo.com")

    def test_transcript_color(self):
        session = self.env["discuss.channel"].create({
            "name": "Visitor",
            "channel_type": "livechat",
            "livechat_channel_id": self.livechat_channel.id,
        })
        self.livechat_channel.primary_color = "#1a1a6e"
        self.assertEqual(session._get_livechat_transcript_color(), "#1a1a6e")
        # Under 4.5:1 on white: the names fall back to the default text color.
        self.livechat_channel.primary_color = "#ffd700"
        self.assertEqual(session._get_livechat_transcript_color(), "#212529")

    def test_ongoing_session_count(self):
        self.authenticate(None, None)
        john = self._create_operator("fr_FR")
        livechat_channel = self.env["im_livechat.channel"].create(
            {"name": "Livechat Channel", "user_ids": [john.id]},
        )
        data = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {"channel_id": livechat_channel.id},
        )
        channel = self.env["discuss.channel"].browse(data["channel_id"])
        self.assertEqual(livechat_channel.ongoing_session_count, 1)
        channel.livechat_end_dt = Datetime.now() - timedelta(minutes=2)
        self.assertEqual(livechat_channel.ongoing_session_count, 0)
