# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tests import Form, HttpCase, tagged
from odoo.addons.mail.tests.common import MailCommon, mail_new_test_user


@tagged("discuss_action")
class TestDiscussAction(HttpCase, MailCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.alice_user = mail_new_test_user(cls.env, "alice_user")
        cls.group = cls.env["discuss.channel"].with_user(cls.alice_user)._create_group(
            users_to=cls.alice_user + cls.user_employee,
        )

    def test_go_back_to_thread_from_breadcrumbs(self):
        bob_user = mail_new_test_user(self.env, "bob_user")
        channel_a = self.env["discuss.channel"].with_user(bob_user).create({"name": "Channel A"})
        self.env["discuss.channel"].with_user(bob_user).create({"name": "Channel B"})
        self.start_tour(
            f"/odoo/discuss?active_id=discuss.channel_{channel_a.id}",
            "discuss_go_back_to_thread_from_breadcrumbs.js",
            login="bob_user",
        )

    def test_group_form_save_without_name(self):
        with Form(self.group.with_user(self.alice_user)) as group_form:
            # Form only refuses False, while the web client also refuses the "" of the group name.
            self.assertFalse(group_form._get_modifier("name", "required"))
            group_form.description = "Holiday plans"
        self.assertEqual(self.group.description, "Holiday plans")
        self.assertFalse(self.group.name)

    def test_join_call_with_client_action(self):
        inviting_user = self.env['res.users'].sudo().create({'name': "Inviting User", 'login': 'inviting'})
        invited_user = self.env['res.users'].sudo().create({'name': "Invited User", 'login': 'invited'})
        channel = self.env['discuss.channel'].with_user(inviting_user)._get_or_create_chat(partners_to=invited_user.partner_id.ids)
        channel_member = channel.sudo().channel_member_ids.filtered(
            lambda channel_member: channel_member.partner_id == inviting_user.partner_id)
        self._reset_bus()
        channel_member._rtc_join_call()
        self.start_tour(
            f"/odoo/{channel.id}/action-mail.action_discuss?call=accept",
            "discuss_channel_call_action.js",
            login=invited_user.login,
        )
