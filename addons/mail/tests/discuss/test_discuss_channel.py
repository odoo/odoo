# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, timedelta
from freezegun import freeze_time
from io import BytesIO
from PIL import Image
from markupsafe import Markup
from psycopg2 import errors

from odoo import Command, fields
from odoo.addons.base.models.avatar_mixin import get_random_ui_color_from_seed
from odoo.addons.bus.tests.common import BusResult, pop_store_version
from odoo.addons.mail.models.discuss.discuss_channel import group_avatar
from odoo.addons.mail.tests.common import MailCommon, mail_new_test_user
from odoo.addons.mail.tools.discuss import Store
from odoo.exceptions import AccessError, ConcurrencyError, UserError, ValidationError
from odoo.tests import HttpCase, JsonRpcException, users
from odoo.tools import BinaryBytes, convert_file, html_escape, mute_logger


class TestChannelInternals(MailCommon, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.maxDiff = None
        cls.test_channel = cls.env['discuss.channel']._create_channel(name='Channel', group_id=None)
        cls.test_user = (
            cls.env["res.users"]
            .with_context(cls._test_context)
            .create({"name": "Test Partner", "email": "test_customer@example.com", "login": "fndz"})
        )
        cls.test_partner = cls.test_user.partner_id
        cls.user_employee_nomail = mail_new_test_user(
            cls.env, login='employee_nomail',
            email=False,
            groups='base.group_user',
            company_id=cls.company_admin.id,
            name='Evita Employee NoEmail',
            notification_type='email',
            signature='--\nEvite'
        )
        cls.partner_employee_nomail = cls.user_employee_nomail.partner_id

    def _new_chat_notifications(self, correspondent_user):
        # the author is notified twice, by discuss.channel.create and by _broadcast
        return [
            BusResult(self.user_employee, "mail.record/insert"),
            BusResult(correspondent_user, "mail.record/insert"),
            BusResult(self.user_employee, "mail.record/insert"),
        ]

    def _new_partner_with_an_archived_user(self, suffix, archived_user_group="base.group_portal"):
        partner = self.env["res.partner"].sudo().create({"name": f"Two Logins {suffix}"})
        archived_user_group_ids = self.env.ref(archived_user_group).ids if archived_user_group else []
        archived_user, active_user = (
            self.env["res.users"]
            .sudo()
            .with_context(self._test_context)
            .create([
                {
                    "group_ids": [Command.set(archived_user_group_ids)],
                    "login": f"two_logins_old_{suffix}",
                    "partner_id": partner.id,
                },
                {
                    "group_ids": [Command.set([self.env.ref("base.group_user").id])],
                    "login": f"two_logins_new_{suffix}",
                    "partner_id": partner.id,
                },
            ])
        )
        archived_user.active = False
        return partner, active_user

    @users("employee")
    def test_channel_creator_is_owner(self):
        create_vals = [
            {"name": "Channel Owner Test Channel default"},
            {"name": "Channel Owner Test Group", "channel_type": "group"},
            {"name": "Channel Owner Test Channel", "channel_type": "channel"},
        ]
        channels = self.env["discuss.channel"].create(create_vals)
        self.assertEqual(
            len(channels.filtered(lambda c: c.self_member_id.sudo().channel_role == "owner")), 3
        )

    @users("employee")
    def test_channel_archive_as_employee(self):
        channel = self.env["discuss.channel"].create({"name": "Archive Access Test"})
        channel.write({"active": False})
        self.assertFalse(channel.active)

    def test_builtin_channel_recreated_on_upgrade(self):
        """A deleted built-in channel recreated on upgrade should get its default name."""
        self.env.ref("mail.channel_admin").unlink()
        convert_file(self.env, "mail", "data/discuss_channel_data.xml", idref={}, mode="update")
        channel_admin = self.env.ref("mail.channel_admin")
        self.assertEqual(channel_admin.name, "Administrators")
        self.assertEqual(channel_admin.description, "General channel for administrators.")

    @users('employee')
    @freeze_time("2020-03-22 10:42:06")
    def test_channel_members(self):
        test_group = self.env["discuss.channel"].create({"name": "Group", "channel_type": "group"})
        self.assertEqual(test_group.channel_partner_ids, self.partner_employee)

        emp_partner_write_date = fields.Datetime.to_string(self.env.user.partner_id.write_date)
        test_partner_write_date = fields.Datetime.to_string(self.test_partner.write_date)

        def notifications():
            message = self.env["mail.message"].sudo().search([], order="id desc", limit=1)
            member = self.env["discuss.channel.member"].search([], order="id desc", limit=1)
            return [
                BusResult(test_group),
                BusResult((test_group, "internal_users")),
                BusResult(self.test_user),
                BusResult(self.user_employee),
                BusResult(
                    test_group,
                    "discuss.channel/new_message",
                    {
                        "store_data": {
                            "mail.message": self._filter_messages_fields(
                                {
                                    "attachment_ids": [],
                                    "author_id": self.env.user.partner_id.id,
                                    "author_guest_id": False,
                                    "body": [
                                        "markup",
                                        f'<div class="o_mail_notification" data-oe-type="channel-joined">invited <a href="/mail/view?model=res.partner&amp;res_id={self.test_partner.id}" data-oe-model="res.partner" data-oe-id="{self.test_partner.id}" class="o_mail_redirect">@Test Partner</a> to the channel</div>',
                                    ],
                                    "create_date": fields.Datetime.to_string(
                                        message.create_date,
                                    ),
                                    "date": "2020-03-22 10:42:06",
                                    "default_subject": "Group",
                                    "id": message.id,
                                    "incoming_email_cc": False,
                                    "incoming_email_to": False,
                                    "linkedSubChannel": False,
                                    "message_link_preview_ids": [],
                                    "message_type": "notification",
                                    "model": "discuss.channel",
                                    "parent_id": False,
                                    "partner_ids": [],
                                    "pinned_at": False,
                                    "rating_id": False,
                                    "reactions": [],
                                    "record_name": "Group",
                                    "res_id": test_group.id,
                                    "scheduledDatetime": False,
                                    "subject": False,
                                    "subtype_id": self.env.ref("mail.mt_comment").id,
                                    "thread": {"id": test_group.id, "model": "discuss.channel"},
                                    "write_date": fields.Datetime.to_string(message.write_date),
                                },
                            ),
                            "mail.message.subtype": [
                                {
                                    "description": False,
                                    "id": self.env.ref("mail.mt_comment").id,
                                },
                            ],
                            "mail.thread": self._filter_threads_fields(
                                {
                                    "display_name": "Group",
                                    "has_mail_thread": False,
                                    "id": test_group.id,
                                    "model": "discuss.channel",
                                    "rating_avg": 0.0,
                                    "rating_count": 0,
                                },
                            ),
                            "res.partner": self._filter_partners_fields(
                                {
                                    "avatar_128_access_token": self.env.user.partner_id._get_avatar_128_access_token(),
                                    "id": self.env.user.partner_id.id,
                                    "is_company": False,
                                    "main_user_id": self.env.user.id,
                                    "name": "Ernest Employee",
                                    "write_date": emp_partner_write_date,
                                },
                            ),
                            "res.users": self._filter_users_fields(
                                {
                                    "id": self.env.user.id,
                                    "partner_id": self.env.user.partner_id.id,
                                    "share": False,
                                },
                            ),
                        },
                        "id": test_group.id,
                    },
                ),
                BusResult(
                    (test_group, "internal_users"),
                    "mail.record/insert",
                    {
                        "res.partner": self._filter_partners_fields(
                            {
                                "id": self.env.user.partner_id.id,
                                "user_ids": [self.env.user.id],
                            },
                        ),
                        "res.users": self._filter_users_fields(
                            {
                                "id": self.env.user.id,
                                "role_ids": [],
                            },
                        ),
                    },
                ),
                BusResult(
                    test_group,
                    "mail.record/insert",
                    {
                        "discuss.channel": [{"id": test_group.id, "member_count": 2}],
                        "discuss.channel.member": [
                            {
                                "channel_id": test_group.id,
                                "channel_role": False,
                                "create_date": fields.Datetime.to_string(member.create_date),
                                "id": member.id,
                                "invitation_sent_dt": False,
                                "last_seen_dt": False,
                                "partner_id": self.test_partner.id,
                                "seen_message_id": False,
                            },
                        ],
                        "res.partner": self._filter_partners_fields(
                            {
                                "active": True,
                                "avatar_128_access_token": self.test_partner._get_avatar_128_access_token(),
                                "id": self.test_partner.id,
                                "is_company": False,
                                "main_user_id": self.test_user.id,
                                "mention_token": self.test_partner._get_mention_token(),
                                "name": "Test Partner",
                                "partner_share": False,
                                "write_date": test_partner_write_date,
                            },
                        ),
                        "res.users": self._filter_users_fields(
                            {
                                "active": True,
                                "id": self.test_user.id,
                                "partner_id": self.test_partner.id,
                                "share": False,
                            },
                        ),
                    },
                ),
                BusResult(
                    (test_group, "internal_users"),
                    "mail.record/insert",
                    {
                        "res.partner": self._filter_partners_fields(
                            {
                                "agent_ids": [],
                                "email_normalized": "test_customer@example.com",
                                "id": self.test_partner.id,
                                "tz": False,
                                "upcoming_meeting_ids": [],
                                "user_ids": self.test_user.ids,
                            },
                        ),
                        "res.users": self._filter_users_fields(
                            {
                                "all_employee_ids": [],
                                "should_display_in_call_im_status": False,
                                "id": self.test_user.id,
                                "im_status": "offline",
                                "im_status_access_token": self.test_user._get_im_status_access_token(),
                                "partner_id": self.test_partner.id,
                                "status_message": False,
                            },
                        ),
                    },
                ),
            ]

        with self.assertBus(notifications):
            test_group._add_members(partners=self.test_partner)

        def notifications_again():
            member = self.env["discuss.channel.member"].search([], order="id desc", limit=1)
            return [
                BusResult(
                    self.env.user,
                    "mail.record/insert",
                    {
                        "discuss.channel": [{"id": test_group.id, "member_count": 2}],
                        "discuss.channel.member": [
                            {
                                "channel_role": False,
                                "create_date": fields.Datetime.to_string(member.create_date),
                                "id": member.id,
                                "invitation_sent_dt": False,
                                "last_seen_dt": False,
                                "partner_id": self.test_partner.id,
                                "seen_message_id": False,
                                "channel_id": test_group.id,
                            },
                        ],
                        "res.partner": self._filter_partners_fields(
                            {
                                "active": True,
                                "agent_ids": [],
                                "avatar_128_access_token": self.test_partner._get_avatar_128_access_token(),
                                "email_normalized": "test_customer@example.com",
                                "id": self.test_partner.id,
                                "is_company": False,
                                "main_user_id": self.test_user.id,
                                "mention_token": self.test_partner._get_mention_token(),
                                "name": "Test Partner",
                                "partner_share": False,
                                "tz": False,
                                "upcoming_meeting_ids": [],
                                "user_ids": self.test_user.ids,
                                "write_date": test_partner_write_date,
                            },
                        ),
                        "res.users": self._filter_users_fields(
                            {
                                "active": True,
                                "all_employee_ids": [],
                                "should_display_in_call_im_status": False,
                                "id": self.test_user.id,
                                "im_status": "offline",
                                "im_status_access_token": self.test_user._get_im_status_access_token(),
                                "partner_id": self.test_partner.id,
                                "share": False,
                                "status_message": False,
                            },
                        ),
                    },
                ),
            ]
        with self.assertBus(notifications_again):
            test_group._add_members(partners=self.test_partner)
        self.assertEqual(test_group.channel_partner_ids, self.test_partner + self.partner_employee)

        self.env["discuss.channel.member"].sudo().search([("partner_id", "in", self.test_partner.ids), ("channel_id", "in", test_group.ids)]).unlink()
        self.assertEqual(test_group.channel_partner_ids, self.partner_employee)

        test_group.message_post(body="Test", message_type="comment", subtype_xmlid="mail.mt_comment")
        self.assertEqual(test_group.channel_partner_ids, self.partner_employee)

    @users('employee')
    @mute_logger('odoo.addons.mail.models.mail_mail', 'odoo.models.unlink')
    def test_channel_chat_message_post_should_update_last_interest_dt(self):
        chat = self.env['discuss.channel'].with_user(self.user_admin)._get_or_create_chat((self.partner_employee | self.user_admin.partner_id).ids)
        post_time = fields.Datetime.now()
        # Mocks the return value of field.Datetime.now(),
        # so we can see if the `last_interest_dt` is updated correctly
        with self.mock_datetime_and_now(post_time):
            chat.message_post(body="Test", message_type='comment', subtype_xmlid='mail.mt_comment')
        self.assertEqual(chat.last_interest_dt, post_time)

    @users("employee")
    def test_channel_message_count(self):
        channel_1 = self.env["discuss.channel"]._create_channel(name="Channel 1", group_id=None)
        channel_2 = self.env["discuss.channel"]._create_channel(name="Channel 2", group_id=None)
        channel_1.message_post(body="Hello", message_type="comment")
        channel_1.message_post(body="Some notification", message_type="notification")
        channel_2.message_post(body="Hello", message_type="comment")
        channel_2.message_post(body="Hello again", message_type="comment")
        self.assertEqual((channel_1 + channel_2).mapped("message_count"), [1, 2])

    @users('employee')
    @mute_logger('odoo.addons.mail.models.mail_mail', 'odoo.models.unlink')
    def test_channel_recipients_channel(self):
        """ Posting a message on a channel should not send emails """
        channel = self.env['discuss.channel'].browse(self.test_channel.ids)
        # sudo: discuss.channel.member - adding members in non-accessible channel in a test file
        channel.sudo()._add_members(users=self.user_employee | self.user_admin, partners=self.test_partner)
        with self.mock_mail_gateway():
            new_msg = channel.message_post(body="Test", message_type='comment', subtype_xmlid='mail.mt_comment')
        self.assertNotSentEmail()
        self.assertEqual(new_msg.model, self.test_channel._name)
        self.assertEqual(new_msg.res_id, self.test_channel.id)
        self.assertEqual(new_msg.partner_ids, self.env['res.partner'])
        self.assertEqual(new_msg.notified_partner_ids, self.env['res.partner'])

    @users('employee')
    @mute_logger('odoo.addons.mail.models.mail_mail', 'odoo.models.unlink')
    def test_channel_recipients_chat(self):
        """ Posting a message on a chat should not send emails """
        chat = self.env['discuss.channel'].with_user(self.user_admin)._get_or_create_chat((self.partner_employee | self.user_admin.partner_id).ids)
        with self.mock_mail_gateway():
            with self.with_user('employee'):
                new_msg = chat.message_post(body="Test", message_type='comment', subtype_xmlid='mail.mt_comment')
        self.assertNotSentEmail()
        self.assertEqual(new_msg.model, chat._name)
        self.assertEqual(new_msg.res_id, chat.id)
        self.assertEqual(new_msg.partner_ids, self.env['res.partner'])
        self.assertEqual(new_msg.notified_partner_ids, self.env['res.partner'])

    @mute_logger('odoo.addons.mail.models.mail_mail', 'odoo.models.unlink')
    def test_channel_recipients_mention(self):
        """Posting a message on a channel notifies a mentioned internal user in their inbox,
        whatever their notification type, and sends no email, not even to a mentioned partner
        without user."""
        no_user_partner = self.env["res.partner"].create({"name": "No User", "email": "nouser@example.com"})
        message = None
        with self.mock_mail_gateway():
            message = self.test_channel.message_post(
                body="Test", partner_ids=[self.test_partner.id, no_user_partner.id],
                message_type='comment', subtype_xmlid='mail.mt_comment')
        mentions_notif = self.env["mail.notification"].search([
            ("mail_message_id", "=", message.id),
            ("res_partner_id", "=", self.test_partner.id),
        ])
        self.assertEqual(len(mentions_notif), 1, "Shoule have Inbox notification for the mentioned internal user")
        self.assertNoMail(no_user_partner)

    @mute_logger('odoo.addons.mail.models.mail_mail', 'odoo.models.unlink')
    def test_channel_recipients_user_of_partner_with_archived_user(self):
        """The user picked for a recipient partner is one of its active users, and a
        partner without any is a share partner, not a recipient."""
        archived_only, two_logins = self.env["res.partner"].with_context(self._test_context).create([
            {"email": "archived.only@example.com", "name": "Archived Only"},
            {"email": "two.logins@example.com", "name": "Two Logins"},
        ])
        group_ids = [Command.set([self.env.ref("base.group_user").id])]
        old_alone, old_login, new_login = (
            self.env["res.users"].with_context(self._test_context).create([
                {"group_ids": group_ids, "login": "old_alone", "partner_id": archived_only.id},
                {"group_ids": group_ids, "login": "old_login", "partner_id": two_logins.id},
                {"group_ids": group_ids, "login": "new_login", "partner_id": two_logins.id},
            ])
        )
        (old_alone | old_login).active = False
        recipients = self.test_channel._notify_get_recipients(
            self.env["mail.message"].new({
                "author_id": self.partner_employee.id,
                "message_type": "comment",
                "partner_ids": (archived_only | two_logins).ids,
            }),
        )
        self.assertEqual(
            {r["id"]: (r["uid"], r["uids"]) for r in recipients if r["notif"] != "push"},
            {two_logins.id: (new_login.id, [new_login.id])},
        )

    @mute_logger("odoo.models.unlink")
    def test_channel_special_mention(self):
        """ Posting a message on a channel should support special mention """
        self.test_channel._add_members(users=self.user_employee | self.user_employee_nomail)
        self.user_employee.im_status = "online"
        with self.mock_mail_gateway():
            new_msg = self.test_channel.message_post(
                body="Test", special_mentions=["everyone"],
                message_type="comment", subtype_xmlid="mail.mt_comment")
        self.assertEqual(new_msg.partner_ids, self.test_channel.channel_member_ids.partner_id)
        with self.mock_mail_gateway():
            new_msg = self.test_channel.message_post(
                body="Test", special_mentions=["here"],
                message_type="comment", subtype_xmlid="mail.mt_comment")
        self.assertEqual(new_msg.partner_ids, self.user_employee.partner_id)

    @mute_logger("odoo.models.unlink")
    def test_channel_user_synchronize_partner_with_several_users(self):
        """A partner stays in a group restricted channel as long as one of its users has access"""
        group_restricted_channel = self.env["discuss.channel"]._create_channel(
            name="Sic Mundus",
            group_id=self.env.ref("base.group_user").id,
        )
        second_user = (
            self.env["res.users"]
            .with_context(self._test_context)
            .create(
                {
                    "group_ids": [Command.set([self.env.ref("base.group_user").id])],
                    "login": "employee_second_login",
                    "partner_id": self.partner_employee.id,
                },
            )
        )
        group_restricted_channel._add_members(partners=self.partner_employee)
        self.assertIn(self.partner_employee, group_restricted_channel.channel_partner_ids)
        self.user_employee.active = False
        self.assertIn(self.partner_employee, group_restricted_channel.channel_partner_ids)
        second_user.active = False
        self.assertNotIn(self.partner_employee, group_restricted_channel.channel_partner_ids)

    @users('employee_nomail')
    def test_channel_info_get(self):
        # `channel_get` should return a new channel the first time a partner is given
        channel = self.env["discuss.channel"]._get_or_create_chat(partners_to=self.test_partner.ids)
        init_data = Store().add(channel, "_store_channel_fields")._build_result()
        initial_channel_info = init_data["discuss.channel"][0]
        self.assertEqual(
            {persona["id"] for persona in init_data["res.partner"]},
            {self.partner_employee_nomail.id, self.test_partner.id}
        )

        # `channel_get` should return the existing channel every time the same partner is given
        same_channel = self.env['discuss.channel']._get_or_create_chat(partners_to=self.test_partner.ids)
        store_1 = Store().add(same_channel, "_store_channel_fields")
        same_channel_info = store_1._build_result()["discuss.channel"][0]
        self.assertEqual(same_channel_info['id'], initial_channel_info['id'])

        # `channel_get` should return the existing channel when the current partner is given together with the other partner
        together_pids = (self.partner_employee_nomail + self.test_partner).ids
        together_channel = self.env['discuss.channel']._get_or_create_chat(partners_to=together_pids)
        store_2 = Store().add(together_channel, "_store_channel_fields")
        together_channel_info = store_2._build_result()["discuss.channel"][0]
        self.assertEqual(together_channel_info['id'], initial_channel_info['id'])

        # `channel_get` should return a new channel the first time just the current partner is given,
        # even if a channel containing the current partner together with other partners already exists
        solo_pids = self.partner_employee_nomail.ids
        solo_channel = self.env['discuss.channel']._get_or_create_chat(partners_to=solo_pids)
        solo_channel_data = Store().add(solo_channel, "_store_channel_fields")._build_result()
        solo_channel_info = solo_channel_data["discuss.channel"][0]
        self.assertNotEqual(solo_channel_info['id'], initial_channel_info['id'])
        self.assertEqual(
            {persona["id"] for persona in solo_channel_data["res.partner"]},
            {self.partner_employee_nomail.id},
        )

        # `channel_get` should return the existing channel every time the current partner is given
        same_solo_pids = self.partner_employee_nomail.ids
        same_solo_channel = self.env['discuss.channel']._get_or_create_chat(partners_to=same_solo_pids)
        store_3 = Store().add(same_solo_channel, "_store_channel_fields")
        same_solo_channel_info = store_3._build_result()["discuss.channel"][0]
        self.assertEqual(same_solo_channel_info['id'], solo_channel_info['id'])

    @users("employee")
    def test_chat_with_partner_having_a_user_without_access(self):
        """A correspondent user that cannot read the chat does not break its creation."""
        partner = self.env["res.partner"].sudo().create({"name": "No Access"})
        no_access_user, active_user = (
            self.env["res.users"]
            .sudo()
            .with_context(self._test_context)
            .create([
                {
                    "group_ids": [Command.set([])],
                    "login": "chat_no_access",
                    "partner_id": partner.id,
                },
                {
                    "group_ids": [Command.set([self.env.ref("base.group_user").id])],
                    "login": "chat_with_access",
                    "partner_id": partner.id,
                },
            ])
        )
        self.assertFalse(no_access_user.group_ids)
        with self.assertBus(self._new_chat_notifications(active_user)):
            self.env["discuss.channel"]._get_or_create_chat(partners_to=partner.ids)

    @users("employee")
    def test_chat_with_partner_having_an_archived_user(self):
        """A new chat is not broadcast to the archived users of the correspondent."""
        partner, active_user = self._new_partner_with_an_archived_user("chat")
        with self.assertBus(self._new_chat_notifications(active_user)):
            self.env["discuss.channel"]._get_or_create_chat(partners_to=partner.ids)

    @users("employee")
    def test_chat_with_partner_having_an_archived_user_without_access(self):
        """The chat is created even when an archived user of the correspondent has no access."""
        partner, active_user = self._new_partner_with_an_archived_user("acl", archived_user_group=None)
        with self.assertBus(self._new_chat_notifications(active_user)):
            self.env["discuss.channel"]._get_or_create_chat(partners_to=partner.ids)

    @users("employee")
    def test_chat_with_partner_having_an_archived_user_without_active_test(self):
        """The correspondent is resolved to its active users whatever the caller context."""
        partner, active_user = self._new_partner_with_an_archived_user("no_active_test")
        with self.assertBus(self._new_chat_notifications(active_user)):
            self.env["discuss.channel"].with_context(active_test=False)._get_or_create_chat(
                partners_to=partner.ids,
            )

    # `channel_get` will pin the channel by default and thus last interest will be updated.
    @users('employee')
    def test_get_or_create_chat_should_update_last_interest_dt(self):
        """Ensure last_interest_dt of the current user is updated when calling _get_or_create_chat.
        The last_interest_dt of the channel is only updated when creating the chat initially."""
        with freeze_time("2025-06-18 10:40:22"):
            channel = self.env["discuss.channel"]._get_or_create_chat(self.partner_admin.ids)
        self.assertEqual(fields.Datetime.to_string(channel.last_interest_dt), "2025-06-18 10:40:21")
        self.assertEqual(
            fields.Datetime.to_string(channel.self_member_id.last_interest_dt),
            "2025-06-18 10:40:21",
        )
        with freeze_time("2025-06-18 10:40:58"):
            self.env["discuss.channel"]._get_or_create_chat(self.partner_admin.ids)
        self.assertEqual(fields.Datetime.to_string(channel.last_interest_dt), "2025-06-18 10:40:21")
        self.assertEqual(
            fields.Datetime.to_string(channel.self_member_id.last_interest_dt),
            "2025-06-18 10:40:57",
        )

    @users('employee')
    def test_channel_info_mark_as_read(self):
        """ In case of concurrent channel_seen RPC, ensure the oldest call has no effect. """
        pids = (self.partner_employee | self.user_admin.partner_id).ids
        chat = self.env['discuss.channel'].with_user(self.user_admin)._get_or_create_chat(pids)
        msg_1 = self._add_messages(chat, 'Body1', author=self.user_employee.partner_id)
        msg_2 = self._add_messages(chat, 'Body2', author=self.user_employee.partner_id)
        chat.self_member_id._mark_as_read(msg_2.id)
        init_data = Store().add(chat, "_store_channel_fields")._build_result()
        self_member_info = next(
            filter(lambda d: d["id"] == chat.self_member_id.id, init_data["discuss.channel.member"])
        )
        self.assertEqual(
            self_member_info["seen_message_id"],
            msg_2.id,
            "Last message id should have been updated",
        )
        chat.self_member_id._mark_as_read(msg_1.id)
        final_data = Store().add(chat, "_store_channel_fields")._build_result()
        self_member_info = next(
            filter(lambda d: d["id"] == chat.self_member_id.id, final_data["discuss.channel.member"])
        )
        self.assertEqual(
            self_member_info["seen_message_id"],
            msg_2.id,
            "Last message id should stay the same after mark channel as seen with an older message",
        )

    @users('employee')
    def test_set_last_seen_message_should_always_send_notification(self):
        chat = self.env['discuss.channel'].sudo()._get_or_create_chat(self.test_partner.ids)
        # avoid testing behavior when member has no seen_message_id
        read_message = self._add_messages(chat, "Read message", author=self.user_employee.partner_id)
        msg_1 = self._add_messages(chat, 'Body1', author=self.user_employee.partner_id)
        member = chat.channel_member_ids.filtered(lambda m: m.partner_id == self.test_user.partner_id)
        member.seen_message_id = read_message

        with self.assertBus(
            [
                BusResult(
                    chat,
                    "mail.record/insert",
                    {
                        "discuss.channel.member": [
                            {
                                "id": member.id,
                                "partner_id": self.test_partner.id,
                                "seen_message_id": msg_1.id,
                                "channel_id": chat.id,
                            },
                        ],
                        "res.partner": self._filter_partners_fields(
                            {
                                "avatar_128_access_token": self.test_partner._get_avatar_128_access_token(),
                                "id": self.test_partner.id,
                                "mention_token": self.test_partner._get_mention_token(),
                                "name": self.test_partner.name,
                                "write_date": fields.Datetime.to_string(self.test_partner.write_date),
                            },
                        ),
                    },
                ),
                BusResult(
                    (chat, "internal_users"),
                    "mail.record/insert",
                    {
                        "res.partner": self._filter_partners_fields(
                            {
                                "agent_ids": [],
                                "id": self.test_partner.id,
                                "user_ids": self.test_user.ids,
                            },
                        ),
                        "res.users": self._filter_users_fields(
                            {
                                "all_employee_ids": [],
                                "should_display_in_call_im_status": False,
                                "id": self.test_user.id,
                                "im_status": self.test_user.im_status,
                                "im_status_access_token": self.test_user._get_im_status_access_token(),
                                "partner_id": self.test_partner.id,
                            },
                        ),
                    },
                ),
                BusResult(
                    self.test_user,
                    "mail.record/insert",
                    {
                        "discuss.channel.member": [
                            {
                                "channel_id": chat.id,
                                "id": member.id,
                                "message_unread_counter": 0,
                                "message_unread_counter_bus_id": 0,
                                "new_message_separator": msg_1.id + 1,
                                "partner_id": self.test_partner.id,
                            },
                        ],
                    },
                ),
            ],
        ):
            member._mark_as_read(msg_1.id)
        with self.assertBus(
            [
                BusResult(
                    self.test_user,
                    "mail.record/insert",
                    {
                        "discuss.channel.member": [
                            {
                                "id": member.id,
                                "partner_id": self.test_partner.id,
                                "seen_message_id": msg_1.id,
                                "channel_id": chat.id,
                            },
                        ],
                        "res.partner": self._filter_partners_fields(
                            {
                                "agent_ids": [],
                                "avatar_128_access_token": self.test_partner._get_avatar_128_access_token(),
                                "id": self.test_partner.id,
                                "mention_token": self.test_partner._get_mention_token(),
                                "name": self.test_partner.name,
                                "user_ids": self.test_user.ids,
                                "write_date": fields.Datetime.to_string(self.test_partner.write_date),
                            },
                        ),
                        "res.users": self._filter_users_fields(
                            {
                                "all_employee_ids": [],
                                "should_display_in_call_im_status": False,
                                "id": self.test_user.id,
                                "im_status": self.test_user.im_status,
                                "im_status_access_token": self.test_user._get_im_status_access_token(),
                                "partner_id": self.test_partner.id,
                            },
                        ),
                    },
                ),
                BusResult(
                    self.test_user,
                    "mail.record/insert",
                    {
                        "discuss.channel.member": [
                            {
                                "channel_id": chat.id,
                                "id": member.id,
                                "message_unread_counter": 0,
                                "message_unread_counter_bus_id": 0,
                                "new_message_separator": msg_1.id + 1,
                                "partner_id": self.test_partner.id,
                            },
                        ],
                    },
                ),
            ],
        ):
            member._mark_as_read(msg_1.id)

    def test_channel_message_post_should_not_allow_adding_wrong_parent(self):
        channels = self.env['discuss.channel'].create([{'name': '1'}, {'name': '2'}])
        message = self._add_messages(channels[0], 'Body1')
        message_2 = channels[1].message_post(body='Body2', parent_id=message.id)
        self.assertFalse(message_2.parent_id, "should not allow parent from wrong thread")
        message_3 = channels[1].message_post(body='Body3', parent_id=message.id + 100)
        self.assertFalse(message_3.parent_id, "should not allow non-existing parent")

    def test_channel_message_post_with_voice_attachment(self):
        """ Test 'voice' info being supported to create voice metadata. """
        channel = self.env['discuss.channel'].create({'name': 'channel_1'})
        channel.message_post(attachments=[('audio', b'OggS\x00\x02', {'voice': True})])
        self.assertTrue(channel.message_ids.attachment_ids.voice_ids, "message's attachment should have voice metadata")

    @mute_logger('odoo.models.unlink')
    def test_channel_unsubscribe_auto(self):
        """ Archiving / deleting a user should automatically unsubscribe related
        partner from private channels """
        test_user = self.env['res.users'].create({
            "login": "adam",
            "name": "Jonas",
        })
        test_partner = test_user.partner_id
        group_restricted_channel = self.env['discuss.channel'].create({
            'name': 'Sic Mundus',
            'group_public_id': self.env.ref('base.group_user').id,
            'channel_partner_ids': [Command.link(self.user_employee.partner_id.id), Command.link(test_partner.id)],
        })
        self.test_channel.write({
            'channel_partner_ids': [Command.link(self.user_employee.partner_id.id), Command.link(test_partner.id)],
        })
        private_group = self.env['discuss.channel'].with_user(self.user_employee).create({
            'name': 'test',
            'channel_type': 'group',
            'channel_partner_ids': [Command.link(self.user_employee.partner_id.id), Command.link(test_partner.id)],
        })

        # Unsubscribe archived user from the private channels, but not from public channels and not from group
        self.user_employee.active = False
        (private_group | self.test_channel).invalidate_recordset(['channel_partner_ids'])
        self.assertEqual(group_restricted_channel.channel_partner_ids, test_partner)
        self.assertEqual(self.test_channel.channel_partner_ids, self.user_employee.partner_id | test_partner)
        self.assertEqual(private_group.channel_partner_ids, self.user_employee.partner_id | test_partner)

        # Unsubscribe deleted user from the private channels, but not from public channels and not from group
        test_user.unlink()
        self.assertEqual(group_restricted_channel.channel_partner_ids, self.env['res.partner'])
        self.assertEqual(self.test_channel.channel_partner_ids, self.user_employee.partner_id | test_partner)
        self.assertEqual(private_group.channel_partner_ids, self.user_employee.partner_id | test_partner)

    def test_channel_subscribe_auto_sends_member_create_date(self):
        group = self.env["res.groups"].create({"name": "Group", "user_ids": self.test_user.ids})

        def notifications():
            member = self.test_channel.channel_member_ids.filtered(
                lambda m: m.partner_id == self.test_partner,
            )
            self.assertTrue(member)
            return [
                BusResult(
                    self.test_channel,
                    "mail.record/insert",
                    {"discuss.channel": [{"group_ids": group.ids, "id": self.test_channel.id}]},
                ),
                BusResult(
                    self.test_user,
                    "mail.record/insert",
                    Store(bus_channel=self.test_user)
                    .add(self.test_channel, "_store_channel_fields")
                    .add(member, "_store_member_fields")
                    .add(member, ["unpin_dt"])
                    .add(
                        member,
                        lambda res: res.attr(
                            "create_date",
                            fields.Datetime.to_string(member.create_date),
                            version=False,
                        ),
                    )
                    ._build_result(),
                ),
            ]

        with self.assertBus(notifications):
            self.test_channel.group_ids = group

    @users('employee')
    @mute_logger('odoo.models.unlink')
    def test_channel_private_unfollow(self):
        """ Test that a partner can leave a channel/group but not a chat."""
        group_restricted_channel = self.env['discuss.channel']._create_channel(name='Channel for Groups', group_id=self.env.ref('base.group_user').id)
        public_channel = self.env['discuss.channel']._create_channel(name='Channel for Everyone', group_id=None)
        private_group = self.env['discuss.channel']._create_group(users_to=self.user_employee, name="Group")
        chat_user_current = self.env['discuss.channel']._get_or_create_chat(self.env.user.partner_id.ids)
        self.assertEqual(len(group_restricted_channel.channel_member_ids), 1)
        self.assertEqual(len(public_channel.channel_member_ids), 1)
        self.assertEqual(len(private_group.sudo().channel_member_ids), 1)
        self.assertEqual(len(chat_user_current.sudo().channel_member_ids), 1)
        self.assertTrue(chat_user_current.self_member_id.is_pinned)
        group_restricted_channel.action_unfollow()
        public_channel.action_unfollow()
        private_group.action_unfollow()
        chat_user_current.action_unfollow()
        self.assertEqual(len(group_restricted_channel.channel_member_ids), 0)
        self.assertEqual(len(public_channel.channel_member_ids), 0)
        # sudo: discuss.channel - reading members of non-accessible channel for testing purposes
        self.assertEqual(len(private_group.sudo().channel_member_ids), 0)
        self.assertEqual(len(chat_user_current.channel_member_ids), 1)
        self.assertFalse(chat_user_current.self_member_id.is_pinned)

    def test_unfollow_non_member_sends_locally_pinned_notification(self):
        channel = self.env["discuss.channel"]._create_channel(name="Public Channel", group_id=None)
        self.assertFalse(channel.with_user(self.user_employee).self_member_id)
        with self.assertBus(
            [
                BusResult(
                    self.user_employee,
                    "mail.record/insert",
                    {
                        "discuss.channel": [
                            {
                                "close_chat_window": True,
                                "id": channel.id,
                                "isLocallyPinned": False,
                            },
                        ],
                    },
                ),
            ],
        ):
            channel.with_user(self.user_employee).action_unfollow()

    def test_group_unfollow_should_not_post_message_if_the_partner_has_been_removed(self):
        '''
        When a partner leaves a group, the system will help post a message under
        that partner's name in the group to notify others if `email_sent` is set `False`.
        The message should only be posted when the partner is still a member of the group
        before `action_unfollow()` is called.
        If the partner has been removed earlier, no more messages will be posted
        even if `action_unfollow()` is called again.
        '''
        test_group = self.env['discuss.channel'].create({
            'name': 'Private Channel',
            'channel_type': 'group',
        })
        test_group._add_members(partners=self.test_partner)

        # no message should be posted under test_partner's name
        messages_0 = self.env['mail.message'].search([
            ('model', '=', 'discuss.channel'),
            ('res_id', '=', test_group.id),
            ('author_id', '=', self.test_partner.id)
        ])
        self.assertFalse(messages_0)

        # a message should be posted to notify others when a partner is about to leave
        test_group.with_user(self.test_user).action_unfollow()
        messages_1 = self.env['mail.message'].search([
            ('model', '=', 'discuss.channel'),
            ('res_id', '=', test_group.id),
            ('author_id', '=', self.test_partner.id)
        ])
        self.assertEqual(len(messages_1), 1)

        # no more messages should be posted if the partner has been removed before.
        test_group.with_user(self.test_user).action_unfollow()
        messages_2 = self.env['mail.message'].search([
            ('model', '=', 'discuss.channel'),
            ('res_id', '=', test_group.id),
            ('author_id', '=', self.test_partner.id)
        ])
        self.assertEqual(len(messages_2), 1)
        self.assertEqual(messages_1, messages_2)

    def test_channel_join_unfollow_should_not_post_message(self):
        channel = self.env['discuss.channel'].browse(self.test_channel.id)
        channel.with_user(self.test_user)._add_members(partners=self.test_partner)

        # no message should be posted to notify others when a partner is joined and left
        channel.with_user(self.test_user).action_unfollow()
        messages = self.env['mail.message'].search([
            ('model', '=', 'discuss.channel'),
            ('res_id', '=', channel.id),
            ('author_id', '=', self.test_partner.id)
        ])
        self.assertFalse(messages)

    def _expected_default_avatar(self, text, seed):
        """Rebuild the SVG produced by ``generate_text_avatar_svg`` for a given text/seed.

        :param str text: the initials or number drawn on the avatar.
        :param str seed: value the background color is derived from.
        :return: the expected avatar bytes.
        :rtype: bytes
        """
        bgcolor = get_random_ui_color_from_seed(seed)
        font_size = 104 if len(text) <= 1 else 86
        return (
            "<?xml version='1.0' encoding='UTF-8' ?>"
            "<svg height='180' width='180' xmlns='http://www.w3.org/2000/svg'>"
            f"<rect fill='{bgcolor}' height='180' width='180'/>"
            f"<text fill='#ffffff' font-size='{font_size}' font-weight='bold' text-anchor='middle' x='90' y='124' font-family='sans-serif'>{html_escape(text)}</text>"
            "</svg>"
        ).encode()

    def test_channel_should_generate_correct_default_avatar(self):
        test_channel = self.env['discuss.channel']._create_channel(name='Channel', group_id=self.env.ref('base.group_user').id)
        private_group = self.env['discuss.channel']._create_group(users_to=self.user_employee, name="Sales Team")
        meeting = self.env['discuss.channel']._create_group(users_to=self.user_employee, default_display_mode="video_full_screen")
        image = BytesIO()
        Image.new("RGB", (1, 1)).save(image, format="PNG")
        photoless_partner = self.env['res.partner'].create({"name": "John Doe"})
        photo_partner = self.env['res.partner'].create({"name": "Jane Roe", "image_1920": BinaryBytes(image.getvalue())})
        chat_initials = self.env['discuss.channel']._get_or_create_chat(partners_to=[photoless_partner.id])
        chat_photo = self.env['discuss.channel']._get_or_create_chat(partners_to=[photo_partner.id])

        # channel: first initial of the name
        self.assertEqual(test_channel.avatar_128.content, self._expected_default_avatar("C", str(test_channel.id)))
        # regular group: the group glyph recolored with the UI palette
        bgcolor_group = get_random_ui_color_from_seed(str(private_group.id))
        expected_group = group_avatar.replace('fill="#875a7b"', f'fill="{bgcolor_group}"').encode()
        self.assertEqual(private_group.avatar_128.content, expected_group)
        # meeting: day of month of the creation date
        self.assertEqual(meeting.avatar_128.content, self._expected_default_avatar(str(meeting.create_date.day), str(meeting.id)))
        # chat: always defer to the correspondent's avatar
        self.assertFalse(chat_initials.avatar_128)
        self.assertEqual(chat_initials.avatar_cache_key, "no-avatar")
        self.assertFalse(chat_photo.avatar_128)
        self.assertEqual(chat_photo.avatar_cache_key, "no-avatar")

        # an uploaded channel image always wins over the generated avatar
        test_channel.image_128 = BinaryBytes(b"<svg/>")
        self.assertEqual(test_channel.avatar_128.content, test_channel.image_128.content)

    def test_channel_write_should_send_notification(self):
        channel = self.env['discuss.channel'].create({"name": "test", "description": "test"})
        with self.assertBus(
            [
                BusResult(
                    channel,
                    "mail.record/insert",
                    {"discuss.channel": [{"id": channel.id, "name": "test test"}]},
                ),
                BusResult(channel, "discuss.channel/new_message"),
            ],
        ):
            channel.name = "test test"
        self.assertEqual(
            channel._get_last_messages().body,
            '<div data-oe-type="channel_rename" class="o_mail_notification">test test</div>',
        )

    def test_group_chat_name_reset_posts_rename_message_with_display_name(self):
        group_chat = self.env["discuss.channel"]._create_group(
            users_to=self.user_employee, name="Test Group"
        )
        group_chat.name = ""
        self.assertEqual(
            group_chat._get_last_messages().body,
            '<div data-oe-type="channel_rename" class="o_mail_notification">Ernest Employee and OdooBot</div>',
        )

    def test_channel_write_should_send_notification_if_image_128_changed(self):
        channel = self.env['discuss.channel'].create({'name': '', 'uuid': 'test-uuid'})
        # do the operation once before the assert to grab the value to expect
        channel.image_128 = BinaryBytes(b"<svg/>")
        avatar_cache_key = channel.avatar_cache_key
        channel.image_128 = False
        with self.assertBus(
            BusResult(
                channel,
                "mail.record/insert",
                {
                    "discuss.channel": [{"avatar_cache_key": avatar_cache_key, "id": channel.id}],
                },
            ),
        ):
            channel.image_128 = BinaryBytes(b"<svg/>")

    def test_group_write_empty_name(self):
        group = self.env["discuss.channel"]._create_group(
            users_to=self.user_employee,
            name="Group",
        )
        group.write({"name": False})
        self.assertEqual(group.name, "")

    @freeze_time("2025-04-08 10:00:00")
    def test_channel_notification(self):
        all_test_user = mail_new_test_user(
            self.env,
            login="all",
            name="all",
            email="all@example.com",
            notification_type="inbox",
            groups="base.group_user",
        )
        mentions_test_user = mail_new_test_user(
            self.env,
            login="mentions",
            name="mentions",
            email="mentions@example.com",
            notification_type="inbox",
            groups="base.group_user",
        )
        nothing_test_user = mail_new_test_user(
            self.env,
            login="nothing",
            name="nothing",
            email="nothing@example.com",
            notification_type="inbox",
            groups="base.group_user",
        )
        all_test_user.res_users_settings_id.write({"channel_notifications": "all"})
        nothing_test_user.res_users_settings_id.write({"channel_notifications": "no_notif"})

        channel = self.env["discuss.channel"]._create_channel(name="Channel", group_id=None)
        channel._add_members(users=self.user_employee | all_test_user | mentions_test_user | nothing_test_user)

        # sending normal message
        with self.with_user("employee"):
            channel_msg = channel.message_post(body="Test", message_type="comment", subtype_xmlid="mail.mt_comment")
        all_notif = self.env["mail.notification"].search([
            ("mail_message_id", "=", channel_msg.id),
            ("res_partner_id", "=", all_test_user.partner_id.id)
        ])
        mentions_notif = self.env["mail.notification"].search([
            ("mail_message_id", "=", channel_msg.id),
            ("res_partner_id", "=", mentions_test_user.partner_id.id)
        ])
        nothing_notif = self.env["mail.notification"].search([
            ("mail_message_id", "=", channel_msg.id),
            ("res_partner_id", "=", nothing_test_user.partner_id.id)
        ])
        self.assertEqual(len(all_notif), 0, "all + normal message = no needaction")
        self.assertEqual(len(mentions_notif), 0, "mentions + normal message = no needaction")
        self.assertEqual(len(nothing_notif), 0, "nothing + normal message = no needaction")

        all_users = all_test_user + mentions_test_user + nothing_test_user
        notifications = [BusResult(user, "mail.message/notification") for user in all_users]
        notifications.append(BusResult(channel, "discuss.channel/new_message"))
        notifications.append(BusResult((channel, "internal_users"), "mail.record/insert"))
        with self.assertBus(notifications):
            # sending mention message
            with self.with_user("employee"):
                channel_msg = channel.message_post(
                    body="Test @mentions",
                    partner_ids=all_users.partner_id.ids,
                    message_type="comment",
                    subtype_xmlid="mail.mt_comment",
                )
        all_notif = self.env["mail.notification"].search([
            ("mail_message_id", "=", channel_msg.id),
            ("res_partner_id", "=", all_test_user.partner_id.id)
        ])
        mentions_notif = self.env["mail.notification"].search([
            ("mail_message_id", "=", channel_msg.id),
            ("res_partner_id", "=", mentions_test_user.partner_id.id)
        ])
        nothing_notif = self.env["mail.notification"].search([
            ("mail_message_id", "=", channel_msg.id),
            ("res_partner_id", "=", nothing_test_user.partner_id.id)
        ])
        self.assertEqual(len(all_notif), 1, "all + mention message = needaction")
        self.assertEqual(len(mentions_notif), 1, "mentions + mention message = needaction")
        self.assertEqual(len(nothing_notif), 1, "nothing + mention message = needaction")

        # mute the channel
        now = datetime.now()
        self.env["discuss.channel.member"].search([
            ("partner_id", "in", (all_test_user.partner_id + mentions_test_user.partner_id + nothing_test_user.partner_id).ids),
        ]).write({
            "mute_until_dt": now + timedelta(days=5),
        })

        # sending normal message
        with self.with_user("employee"):
            channel_msg = channel.message_post(body="Test", message_type="comment", subtype_xmlid="mail.mt_comment")
        all_notif = self.env["mail.notification"].search([
            ("mail_message_id", "=", channel_msg.id),
            ("res_partner_id", "=", all_test_user.partner_id.id)
        ])
        mentions_notif = self.env["mail.notification"].search([
            ("mail_message_id", "=", channel_msg.id),
            ("res_partner_id", "=", mentions_test_user.partner_id.id)
        ])
        nothing_notif = self.env["mail.notification"].search([
            ("mail_message_id", "=", channel_msg.id),
            ("res_partner_id", "=", nothing_test_user.partner_id.id)
        ])
        self.assertEqual(len(all_notif), 0, "mute + all + normal message = no needaction")
        self.assertEqual(len(mentions_notif), 0, "mute + mentions + normal message = no needaction")
        self.assertEqual(len(nothing_notif), 0, "mute + nothing + normal message = no needaction")

        # sending mention message
        with self.with_user("employee"):
            channel_msg = channel.message_post(body="Test @mentions", partner_ids=(all_test_user.partner_id + mentions_test_user.partner_id + nothing_test_user.partner_id).ids, message_type="comment", subtype_xmlid="mail.mt_comment")
        all_notif = self.env["mail.notification"].search([
            ("mail_message_id", "=", channel_msg.id),
            ("res_partner_id", "=", all_test_user.partner_id.id)
        ])
        mentions_notif = self.env["mail.notification"].search([
            ("mail_message_id", "=", channel_msg.id),
            ("res_partner_id", "=", mentions_test_user.partner_id.id)
        ])
        nothing_notif = self.env["mail.notification"].search([
            ("mail_message_id", "=", channel_msg.id),
            ("res_partner_id", "=", nothing_test_user.partner_id.id)
        ])
        self.assertEqual(len(all_notif), 1, "mute + all + mention message = needaction")
        self.assertEqual(len(mentions_notif), 1, "mute + mentions + mention message = needaction")
        self.assertEqual(len(nothing_notif), 1, "mute + nothing + mention message = needaction")

    def test_multi_company_chat(self):
        self.assertEqual(self.env.user.company_id, self.company_admin)

        with self.with_user('employee'):
            chat = self.env['discuss.channel'].with_context(
                allowed_company_ids=self.company_admin.ids
            )._get_or_create_chat(self.partner_employee_c2.ids)
            self.assertTrue(chat, 'should be able to chat with multi company user')

    @users('employee')
    def test_create_chat_channel_should_only_pin_the_channel_for_the_current_user(self):
        chat = self.env["discuss.channel"]._get_or_create_chat(self.test_partner.ids)
        member_of_correspondent = chat.channel_member_ids - chat.self_member_id
        self.assertTrue(chat.self_member_id.is_pinned)
        self.assertFalse(member_of_correspondent.is_pinned)

    @users("employee")
    def test_create_chat_ignores_provided_member_indices(self):
        guests = self.env["mail.guest"]
        partners = self.partner_employee + self.test_partner
        chat = self.env["discuss.channel"].create(
            {
                "channel_member_ids": [
                    Command.create({"partner_id": partner.id}) for partner in partners
                ],
                "channel_type": "chat",
                "member_indices": self.env["discuss.channel"]._member_indices(
                    self.partner_admin + self.partner_employee_nomail, guests
                ),
                "name": "Chat",
            },
        )
        self.assertEqual(chat.member_indices, chat._member_indices(partners, guests))

    @users("employee")
    def test_create_chat_with_more_than_two_members(self):
        partner_ids = (self.partner_employee + self.test_partner).ids
        chat = self.env["discuss.channel"].create(
            {
                "channel_member_ids": [Command.create({"partner_id": pid}) for pid in partner_ids],
                "channel_type": "chat",
                "name": "Chat",
            },
        )
        self.assertEqual(chat.channel_member_ids.partner_id.ids, partner_ids)
        with self.assertRaises(ValidationError):
            self.env["discuss.channel"].create(
                {
                    "channel_member_ids": [
                        Command.create({"partner_id": pid})
                        for pid in partner_ids + self.partner_employee_nomail.ids
                    ],
                    "channel_type": "chat",
                    "name": "Chat",
                },
            )

    @users("employee")
    def test_channel_command_help_in_channel(self):
        """Ensures the command '/help' works in a channel"""
        channel = self.env["discuss.channel"].browse(self.test_channel.ids)
        channel.sudo().name = "<strong>R&D</strong>"

        def notifications():
            self.env.cr.execute("SELECT currval('mail_message_id_seq')")
            message_id = self.env.cr.fetchone()[0]
            return [
                BusResult(
                    self.env.user,
                    "mail.record/insert",
                    {
                        "mail.message": [
                            {
                                "author_id": self.partner_root.id,
                                "body": [
                                    "markup",
                                    (
                                        "<span class='o_mail_notification'>"
                                        "You are in <b>#&lt;strong&gt;R&amp;D&lt;/strong&gt;</b>."
                                        "<br><br><b>@username</b> to mention someone"
                                        "<br><b>@role</b> to notify multiple people"
                                        "<br><b>/command</b> to run a command"
                                        "<br><b>::shortcut</b> to insert a canned response"
                                        "<br><b>:emoji:</b> to insert an emoji"
                                        "</span>"
                                    ),
                                ],
                                "id": message_id,
                                "is_transient": True,
                                "subtype_id": self.env.ref("mail.mt_note").id,
                                "thread": {"id": channel.id, "model": "discuss.channel"},
                            },
                        ],
                        "mail.thread": [
                            {
                                "id": channel.id,
                                "messages": [["ADD", [message_id]]],
                                "model": "discuss.channel",
                                "transientMessages": [["ADD", [message_id]]],
                            },
                        ],
                    },
                ),
            ]

        with self.assertBus(notifications):
            channel.execute_command_help()

    def test_channel_command_help_in_group(self):
        """Ensures the command '/help' works in a group"""
        test_user = self.env['res.users'].create({
            "login": "mario",
            "name": "Mario",
        })
        self.partner_employee_nomail.name = f"<strong>{self.partner_employee_nomail.name}</strong>"
        # Guarantee that the channel member ids in the group are in order.
        test_group = self.env['discuss.channel'].create({
            'name': 'Private Channel',
            'channel_type': 'group',
            'channel_partner_ids': [Command.set(test_user.partner_id.ids)],
        })
        test_group._add_members(users=self.user_employee_nomail)

        def notifications():
            self.env.cr.execute("SELECT currval('mail_message_id_seq')")
            message_id = self.env.cr.fetchone()[0]
            return [
                BusResult(
                    self.env.user,
                    "mail.record/insert",
                    {
                        "mail.message": [
                            {
                                "author_id": self.partner_root.id,
                                "body": [
                                    "markup",
                                    (
                                        "<span class='o_mail_notification'>"
                                        "You are in a private conversation with "
                                        f"<a href='/mail/view?model=res.partner&amp;res_id={test_user.partner_id.id}' data-oe-model='res.partner' data-oe-id='{test_user.partner_id.id}' class='o_mail_redirect'>@Mario</a> "
                                        f"and <a href='/mail/view?model=res.partner&amp;res_id={self.partner_employee_nomail.id}' data-oe-model='res.partner' data-oe-id='{self.partner_employee_nomail.id}' class='o_mail_redirect'>@&lt;strong&gt;Evita Employee NoEmail&lt;/strong&gt;</a>."
                                        "<br><br><b>@username</b> to mention someone"
                                        "<br><b>@role</b> to notify multiple people"
                                        "<br><b>/command</b> to run a command"
                                        "<br><b>::shortcut</b> to insert a canned response"
                                        "<br><b>:emoji:</b> to insert an emoji"
                                        "</span>"
                                    ),
                                ],
                                "id": message_id,
                                "is_transient": True,
                                "subtype_id": self.env.ref("mail.mt_note").id,
                                "thread": {"id": test_group.id, "model": "discuss.channel"},
                            },
                        ],
                        "mail.thread": [
                            {
                                "id": test_group.id,
                                "messages": [["ADD", [message_id]]],
                                "model": "discuss.channel",
                                "transientMessages": [["ADD", [message_id]]],
                            },
                        ],
                    },
                ),
            ]

        with self.assertBus(notifications):
            test_group.execute_command_help()

    @users("employee")
    def test_message_pin(self):
        channel = self.env["discuss.channel"].create({"name": "Pin channel"})
        message_1, message_2 = (
            channel.message_post(body=body, message_type="comment", subtype_xmlid="mail.mt_comment")
            for body in ("Message 1", "Message 2")
        )
        self.assertTrue(channel.set_message_pin(message_1.id, True))
        self.assertTrue(channel.set_message_pin(message_2.id, True))
        self.assertTrue(channel.set_message_pin(message_2.id, False))
        self.authenticate(self.user_employee.login, self.user_employee.password)
        data = pop_store_version(
            self.make_jsonrpc_request(
                "/mail/store",
                {
                    "fetch_params": [
                        [
                            "mail.thread",
                            {
                                "thread_model": "discuss.channel",
                                "thread_id": channel.id,
                                "request_list": ["pinned_message_count", "pinnedMessages"],
                            },
                        ],
                    ],
                },
            ),
        )
        self.assertEqual(
            data["mail.thread"],
            [
                {
                    "canPostOnReadonly": True,
                    "display_name": "Pin channel",
                    "hasReadAccess": True,
                    "hasWriteAccess": True,
                    "has_mail_thread": False,
                    "id": channel.id,
                    "model": "discuss.channel",
                    "pinnedMessageIds": message_1.ids,
                    "pinned_message_count": 1,
                },
            ],
        )

    @users('employee')
    def test_message_update_content_bus(self):
        self.maxDiff = None
        channel = self.env["discuss.channel"].create({"name": "MyTestChannel"})
        message = self.env['mail.message'].create({
            "body": "Test",
            "model": "discuss.channel",
            "res_id": channel.id,
        })
        with self.mock_datetime_and_now('2025-04-08 10:00:00'), \
            self.assertBus(
            [
                BusResult(
                    channel,
                    "mail.record/insert",
                    {
                        "mail.message": [
                            {
                                "attachment_ids": [],
                                "body": ['markup', '<p>Test update <span class="o-mail-Message-edited" data-o-datetime="2025-04-08 10:00:00"></span></p>'],
                                "id": message.id,
                                "parent_id": False,
                                "partner_ids": message.partner_ids.ids,
                                "pinned_at": message.pinned_at,
                                "subject": message.subject,
                                "translationValue": False,
                                "write_date": '2025-04-08 10:00:00',
                            },
                        ],
                    },
                ),
            ],
        ):
            channel._message_update_content(
                message,
                body=Markup("<p>Test update</p>"),
                attachment_ids=[],
            )

    def test_member_based_channel_naming(self):
        john = mail_new_test_user(self.env, groups="base.group_user", login="john")
        bob = mail_new_test_user(self.env, groups="base.group_user", login="bob")
        alice = mail_new_test_user(self.env, groups="base.group_user", login="alice")
        eve = mail_new_test_user(self.env, groups="base.group_user", login="eve")
        group = self.env["discuss.channel"].create({"name": "", "channel_type": "group"})
        channel = self.env["discuss.channel"].create({"name": "General"})

        def name_update(channel, users):
            members = channel.channel_member_ids.filtered(
                lambda m: m.partner_id.main_user_id in users,
            )
            return (
                Store(bus_channel=channel)
                .add(members, "_store_member_fields")
                .add(
                    channel,
                    lambda res: res.attr("channel_name_member_ids", members.ids, version=False),
                )
            )

        def join(channel, user):
            member = channel.channel_member_ids.filtered(lambda m: m.partner_id == user.partner_id)
            return (
                Store(bus_channel=channel)
                .add(channel, lambda res: res.attr("member_count", version=False))
                .add(member, "_store_member_fields")
            )

        def leave(channel, member):
            return Store(bus_channel=channel).add(channel, lambda res: res.attr("member_count", version=False)).delete(member)

        def close_window(user, channel):
            return BusResult(
                user,
                "mail.record/insert",
                Store().add(
                    channel,
                    lambda res: (
                        res.attr("close_chat_window", True, version=False),
                        res.attr("isLocallyPinned", False, version=False),
                    ),
                ),
            )

        def store_notifications(channel, store):
            notifications = [BusResult(channel, "mail.record/insert", store._build_result())]
            if internal_data := store._internal_store._build_result():
                notifications.append(
                    BusResult((channel, "internal_users"), "mail.record/insert", internal_data),
                )
            return notifications

        # Each test case represents a flow of member changes on a given channel.
        # The format is: (channel, flow) where `flow` is a list of tuples
        # (user, operation, notifications), `notifications` being given the
        # member of the user before the operation.
        #
        # Those cases ensure that we only send `channel_name_member_ids` updates
        # for channels listed in `_member_based_naming_channel_types`, and only
        # when relevant members (those contributing to the computed name) are affected.
        cases = [
            # Channel does not use member-based naming (not in `_member_based_naming_channel_types`).
            (
                channel,
                [
                    (
                        john,
                        "add",
                        lambda member: [
                            BusResult(john, "discuss.channel/joined"),
                            *store_notifications(channel, join(channel, john)),
                        ],
                    ),
                    (
                        john,
                        "remove",
                        lambda member: [
                            close_window(john, channel),
                            *store_notifications(channel, leave(channel, member)),
                        ],
                    ),
                ],
            ),
            # Group uses member-based naming (in `_member_based_naming_channel_types`).
            # Name is computed from the first 3 members. Updates are only sent when those change.
            (
                group,
                [
                    (
                        john,
                        "add",
                        lambda member: [
                            *store_notifications(group, name_update(group, [self.env.user, john])),
                            BusResult(john, "discuss.channel/joined"),
                            *store_notifications(group, join(group, john)),
                        ],
                    ),
                    (
                        bob,
                        "add",
                        lambda member: [
                            *store_notifications(
                                group,
                                name_update(group, [self.env.user, john, bob]),
                            ),
                            BusResult(bob, "discuss.channel/joined"),
                            *store_notifications(group, join(group, bob)),
                        ],
                    ),
                    # Alice is added: we already have 3 members to compute the name, no update.
                    (
                        alice,
                        "add",
                        lambda member: [
                            BusResult(alice, "discuss.channel/joined"),
                            *store_notifications(group, join(group, alice)),
                        ],
                    ),
                    (
                        eve,
                        "add",
                        lambda member: [
                            BusResult(eve, "discuss.channel/joined"),
                            *store_notifications(group, join(group, eve)),
                        ],
                    ),
                    # Eve is removed: not taken into account for name computation, no update.
                    (
                        eve,
                        "remove",
                        lambda member: [
                            close_window(eve, group),
                            BusResult(group, "discuss.channel/new_message"),
                            BusResult((group, "internal_users"), "mail.record/insert"),
                            *store_notifications(group, leave(group, member)),
                        ],
                    ),
                    # John is removed: was used in naming, update.
                    (
                        john,
                        "remove",
                        lambda member: [
                            close_window(john, group),
                            BusResult(group, "discuss.channel/new_message"),
                            BusResult((group, "internal_users"), "mail.record/insert"),
                            *store_notifications(
                                group,
                                name_update(group, [self.env.user, bob, alice])
                                .add(group, lambda res: res.attr("member_count", version=False))
                                .delete(member),
                            ),
                        ],
                    ),
                ],
            ),
        ]

        for channel, flow in cases:
            with self.subTest(
                f"Test member-based channel name: channel_type={channel.channel_type}, channel_name={channel.name}"
            ):
                for user, operation, notifications in flow:
                    member = channel.channel_member_ids.filtered(
                        lambda m: m.partner_id == user.partner_id,
                    )
                    with self.assertBus(lambda: notifications(member)):
                        if operation == "add":
                            channel._add_members(users=user, post_joined_message=False)
                        else:
                            channel.with_user(user).action_unfollow()

    def test_create_channel_with_partners_and_guests(self):
        channel = self.env['discuss.channel'].create({
            'name': 'test channel',
            'channel_member_ids': [
                (0, 0, {'guest_id': self.guest.id}),
                (0, 0, {'partner_id': self.partner_employee.id})
            ]
        })
        actual_member_ids = [m.partner_id.id if m.partner_id else m.guest_id.id for m in channel.channel_member_ids]
        expected_member_ids = [self.partner_employee.id, self.guest.id, self.env.user.partner_id.id]
        self.assertCountEqual(actual_member_ids, expected_member_ids)

    @users("employee")
    def test_create_channel_with_partner_ids_set_command(self):
        partners = self.partner_employee | self.test_partner
        channel = self.env["discuss.channel"].create({
            "name": "test channel",
            "channel_partner_ids": [Command.set(partners.ids)],
        })
        self.assertEqual(channel.channel_partner_ids, partners)

    def test_channel_add_members_push_notification(self):
        invited_user = mail_new_test_user(self.env, login="invitee_push_lang", groups="base.group_user")
        invited_user.partner_id.lang = False
        channel = self.env["discuss.channel"].create({"name": "Push Invite", "channel_type": "channel"})
        push_device = self._setup_push_devices_for_partners(invited_user.partner_id)
        self.authenticate(self.user_employee.login, self.user_employee.login)
        with self.mock_push_to_end_point():
            self.make_jsonrpc_request(
                "/mail/store",
                {
                    "fetch_params": [
                        [
                            "/discuss/channel/add_members",
                            {
                                "channel_id": channel.id,
                                "user_ids": invited_user.ids,
                                "post_joined_message": False,
                            },
                        ],
                    ],
                },
            )
        self.assertPushNotification(
            endpoint=push_device.endpoint,
            title=channel.name,
            body=self.env._(
                "%(user)s has invited you to this channel",
                user=self.user_employee.partner_id.display_name,
            ),
            options={
                "icon": f"/web/image/discuss.channel/{channel.id}/avatar_128",
                "data": {
                    "action": "mail.action_discuss",
                    "model": "discuss.channel",
                    "res_id": channel.id,
                },
            },
        )

    def test_search_nameless_group_by_member_name(self):
        john = mail_new_test_user(self.env, groups="base.group_user", login="john")
        bob = mail_new_test_user(self.env, groups="base.group_user", login="bob")
        group_chat = self.env["discuss.channel"].create({"name": "", "channel_type": "group"})
        group_chat._add_members(users=john | bob, post_joined_message=False)
        self.authenticate(john.login, john.login)
        result_john = self.make_jsonrpc_request("/discuss/search", {"term": "John"})
        result_bob = self.make_jsonrpc_request("/discuss/search", {"term": "Bob"})
        result_other = self.make_jsonrpc_request("/discuss/search", {"term": "Unrelated"})
        found_ids_john = [c["id"] for c in result_john.get("discuss.channel", [])]
        found_ids_bob = [c["id"] for c in result_bob.get("discuss.channel", [])]
        found_ids_other = [c["id"] for c in result_other.get("discuss.channel", [])]
        self.assertIn(group_chat.id, found_ids_john)
        self.assertIn(group_chat.id, found_ids_bob)
        self.assertNotIn(group_chat.id, found_ids_other)

    def test_search_favorite_first(self):
        john = mail_new_test_user(self.env, groups="base.group_user", login="john")
        regular = self.env["discuss.channel"].create({"name": "test_regular"})
        favorite = self.env["discuss.channel"].create({"name": "test_favorite"})
        regular._add_members(users=john, post_joined_message=False)
        favorite._add_members(users=john, post_joined_message=False)
        favorite.channel_member_ids.filtered(
            lambda m: m.partner_id == john.partner_id
        ).is_favorite = True
        self.authenticate(john.login, john.login)
        result = self.make_jsonrpc_request("/discuss/search", {"term": "test"})
        channel_ids = [c["id"] for c in result.get("discuss.channel", [])]
        self.assertEqual(channel_ids[0], favorite.id, "Favorite channel should come first")

    def test_search_skips_own_channel_of_other_group(self):
        john = mail_new_test_user(self.env, groups="base.group_user", login="john")
        allowed = self.env["discuss.channel"].create({"name": "test_allowed"})
        restricted = self.env["discuss.channel"].create({"name": "test_restricted"})
        (allowed | restricted)._add_members(users=john, post_joined_message=False)
        restricted.channel_member_ids.filtered(lambda m: m.partner_id == john.partner_id).is_favorite = True
        restricted.group_public_id = self.env.ref("base.group_system")
        self.authenticate(john.login, john.login)
        result = self.make_jsonrpc_request("/discuss/search", {"term": "test"})
        channel_ids = [c["id"] for c in result.get("discuss.channel", [])]
        self.assertIn(allowed.id, channel_ids)
        self.assertNotIn(restricted.id, channel_ids)

    def test_channel_self_join_no_push_notification(self):
        """When a user joins a channel via the Join button themselves, they
        should NOT receive push notification"""
        self._setup_push_devices_for_partners(self.partner_employee)
        with self.mock_push_to_end_point():
            self.test_channel.with_user(self.user_employee).channel_join()
        self.assertNoPushNotification()

    def test_notify_typing_channel_not_found_should_not_crash(self):
        """channel can be deleted while someone is still typing in it.
        When that happens, notify_typing must not crash for the missing channel.
        """
        self.authenticate(self.user_employee.login, self.user_employee.login)
        self.make_jsonrpc_request(
            "/discuss/channel/notify_typing",
            {"channel_id": 999999999, "is_typing": False},
        )
        self.make_jsonrpc_request(
            "/discuss/channel/notify_typing",
            {"channel_id": 999999999, "is_typing": True},
        )

    @users("employee")
    def test_only_admin_can_update_default_display_mode(self):
        meeting = self.env["discuss.channel"]._create_group(
            users_to=self.user_employee | self.test_user,
            default_display_mode="video_full_screen",
        )
        self.assertEqual(meeting.self_member_id.sudo().channel_role, "owner")
        self.assertFalse(meeting.with_user(self.test_user).self_member_id.sudo().channel_role)
        with self.assertRaises(AccessError):
            meeting.with_user(self.test_user).write({"default_display_mode": False})
        meeting.with_user(self.user_employee).write({"default_display_mode": False})
        self.assertFalse(meeting.default_display_mode)

    def test_channel_message_failure_is_loaded_with_its_channel(self):
        message = self.test_channel.message_post(
            author_id=self.partner_employee.id,
            body="Test",
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        # Simulate a failed email notification.
        self.env["mail.notification"].create(
            {
                "author_id": self.partner_employee.id,
                "failure_type": "mail_email_invalid",
                "mail_message_id": message.id,
                "notification_status": "exception",
                "notification_type": "email",
                "res_partner_id": self.test_partner.id,
            },
        )
        self.authenticate(self.user_employee.login, self.user_employee.password)
        data = pop_store_version(
            self.make_jsonrpc_request("/mail/store", {"fetch_params": ["failures"]}),
        )
        self.assertEqual(
            data["mail.thread"],
            [
                {
                    "display_name": "Channel",
                    "id": self.test_channel.id,
                    "model": "discuss.channel",
                    "modelName": "Discussion Channel",
                },
            ],
        )

    def test_channel_unlink_deletes_its_messages(self):
        other_channel = self.env["discuss.channel"]._create_channel(name="Other", group_id=None)
        other_message = other_channel.message_post(body="Kept", message_type="comment", subtype_xmlid="mail.mt_comment")
        message = self.test_channel.message_post(body="Deleted", message_type="comment", subtype_xmlid="mail.mt_comment")
        self.test_channel.unlink()
        self.assertTrue(other_message.exists())
        self.assertFalse(message.exists())

    @users("employee")
    def test_convert_meeting_to_group_chat(self):
        meeting = self.env["discuss.channel"]._create_group(
            users_to=self.user_employee,
            default_display_mode="video_full_screen",
        )
        self.authenticate(self.env.user.login, self.env.user.login)
        with self.assertNoLogs("odoo.http", "WARNING"):  # no read-only retry
            self.make_jsonrpc_request(
                "/mail/store",
                {
                    "fetch_params": [
                        [
                            "/discuss/channel/meeting_to_group_chat",
                            {"channel_id": meeting.id},
                        ],
                    ],
                },
            )
        self.assertFalse(meeting.default_display_mode)
        self.assertIn(
            'data-oe-type="meeting_to_group_chat"',
            meeting.message_ids[0].body,
        )

    @users("employee")
    def test_only_owner_or_admin_can_update_info(self):
        group = self.env["discuss.channel"]._create_group(users_to=self.user_employee | self.test_user)
        channel = self.env["discuss.channel"]._create_channel(name="Channel", group_id=None)
        channel._add_members(users=self.test_user)
        for conversation in (group, channel):
            with self.subTest(channel_type=conversation.channel_type):
                self.assertEqual(conversation.self_member_id.sudo().channel_role, "owner")
                as_member = conversation.with_user(self.test_user)
                self.assertFalse(as_member.self_member_id.sudo().channel_role)
                for vals in (
                    {"name": "Member Name"},
                    {"description": "Member Description"},
                    {"image_128": BinaryBytes(b"<svg/>")},
                ):
                    with self.assertRaises(AccessError):
                        as_member.write(vals)
                with self.assertRaises(AccessError):
                    as_member.channel_rename("Member Name")
                with self.assertRaises(AccessError):
                    as_member.channel_change_description("Member Description")
                conversation.write({"image_128": BinaryBytes(b"<svg/>")})
                self.assertEqual(conversation.image_128.content, b"<svg/>")
                as_member.self_member_id.sudo().channel_role = "admin"
                as_member.write(
                    {"name": "Admin Name", "description": "Admin Description", "image_128": False},
                )
                self.assertEqual(conversation.name, "Admin Name")
                self.assertEqual(conversation.description, "Admin Description")
                self.assertFalse(conversation.image_128)
                # a database admin can change the info without having a role in the conversation
                as_db_admin = conversation.with_user(self.user_admin)
                as_db_admin.write({"name": "DB Admin Name", "image_128": BinaryBytes(b"<svg/>")})
                self.assertEqual(conversation.name, "DB Admin Name")
                self.assertEqual(conversation.image_128.content, b"<svg/>")
        # chats have no roles: both correspondents can change the info
        chat = self.env["discuss.channel"]._get_or_create_chat(self.test_user.partner_id.ids)
        chat.with_user(self.test_user).write({"description": "Chat Description"})
        self.assertEqual(chat.description, "Chat Description")

    @users("employee")
    def test_parent_owner_or_admin_can_update_sub_channel_info(self):
        group = self.env["discuss.channel"]._create_group(users_to=self.user_employee | self.test_user)
        channel = self.env["discuss.channel"]._create_channel(name="Channel", group_id=None)
        channel._add_members(users=self.test_user)
        for conversation in (group, channel):
            with self.subTest(channel_type=conversation.channel_type):
                sub_channel = conversation.with_user(self.test_user)._create_sub_channel()
                self.assertEqual(sub_channel.self_member_id.sudo().channel_role, "owner")
                # owner of the parent but not a member of the sub-channel
                as_employee = sub_channel.with_user(self.user_employee)
                self.assertFalse(as_employee.self_member_id)
                as_employee.channel_rename("Parent Owner Name")
                self.assertEqual(sub_channel.name, "Parent Owner Name")
                # regular member of both the parent and the sub-channel
                sub_channel._add_members(users=self.user_employee)
                conversation.self_member_id.sudo().channel_role = False
                self.assertFalse(as_employee.self_member_id.sudo().channel_role)
                with self.assertRaises(AccessError):
                    as_employee.channel_rename("Member Name")
                conversation.self_member_id.sudo().channel_role = "admin"
                as_employee.channel_rename("Parent Admin Name")
                self.assertEqual(sub_channel.name, "Parent Admin Name")

    def test_last_owner_leaving_promotes_admin_or_internal_member(self):
        portal_user = mail_new_test_user(self.env, groups="base.group_portal", login="portal_member")
        group = self.env["discuss.channel"].with_user(self.user_employee)._create_group(
            users_to=self.user_employee,
        )
        channel = self.env["discuss.channel"].with_user(self.user_employee)._create_channel(
            name="Channel", group_id=None,
        )
        for conversation in (group, channel):
            with self.subTest(channel_type=conversation.channel_type):
                for user in (portal_user, self.test_user, self.user_employee_nomail, self.user_admin):
                    conversation._add_members(users=user)
                # the longest-standing internal member becomes owner, never a portal user
                conversation.action_unfollow()
                promoted = conversation.sudo().channel_member_ids.filtered("channel_role")
                self.assertEqual(promoted.partner_id, self.test_user.partner_id)
                self.assertEqual(promoted.channel_role, "owner")
                # an admin is preferred over longer-standing members
                conversation.sudo().channel_member_ids.filtered(
                    lambda m: m.partner_id == self.partner_admin,
                ).channel_role = "admin"
                conversation.with_user(self.test_user).action_unfollow()
                promoted = conversation.sudo().channel_member_ids.filtered("channel_role")
                self.assertEqual(promoted.partner_id, self.partner_admin)
                self.assertEqual(promoted.channel_role, "owner")

    def test_archived_owner_promotes_internal_member(self):
        channel = self.env["discuss.channel"].with_user(self.test_user)._create_channel(
            name="Channel", group_id=None,
        )
        channel._add_members(users=self.user_employee)
        ownerless_channel = self.env["discuss.channel"]._create_channel(name="Ownerless", group_id=None)
        ownerless_channel._add_members(users=self.test_user | self.user_employee)
        ownerless_channel.channel_member_ids.channel_role = False
        self.test_user.action_archive()
        promoted = channel.sudo().channel_member_ids.filtered("channel_role")
        self.assertEqual(promoted.partner_id, self.partner_employee)
        self.assertEqual(promoted.channel_role, "owner")
        # nobody is promoted in channels where the archived user was not the owner
        self.assertFalse(ownerless_channel.channel_member_ids.filtered("channel_role"))

    def test_deleted_owner_promotes_internal_member(self):
        channel = self.env["discuss.channel"].with_user(self.test_user)._create_channel(
            name="Channel", group_id=None,
        )
        channel._add_members(users=self.user_employee)
        self.test_user.unlink()
        # the member of the deleted user stays in the channel, but is not promoted again
        members = channel.with_env(self.env).channel_member_ids
        self.assertIn(self.test_partner, members.partner_id)
        promoted = members.filtered("channel_role")
        self.assertEqual(promoted.partner_id, self.partner_employee)
        self.assertEqual(promoted.channel_role, "owner")

    def test_roles_without_internal_user_are_ignored_when_owner_leaves(self):
        portal_user = mail_new_test_user(self.env, groups="base.group_portal", login="portal_member")
        deleted_user = mail_new_test_user(self.env, groups="base.group_user", login="deleted_member")
        deleted_partner = deleted_user.partner_id
        deleted_user.unlink()
        for owner, admin in (
            (deleted_partner, portal_user.partner_id),
            (portal_user.partner_id, deleted_partner),
        ):
            with self.subTest(owner=owner.name):
                channel = self.env["discuss.channel"].with_user(self.user_employee)._create_channel(
                    name="Channel", group_id=None,
                )
                channel._add_members(partners=owner | admin, users=self.test_user)
                # roles kept from before deleting a user reset them, or since switching to portal
                members = channel.sudo().channel_member_ids
                members.filtered(lambda m: m.partner_id == owner).channel_role = "owner"
                members.filtered(lambda m: m.partner_id == admin).channel_role = "admin"
                channel.action_unfollow()
                member = channel.sudo().channel_member_ids.filtered(
                    lambda m: m.partner_id == self.test_user.partner_id,
                )
                self.assertEqual(member.channel_role, "owner")

    @mute_logger("odoo.http")
    def test_owner_cannot_remove_own_ownership(self):
        channel = self.env["discuss.channel"].with_user(self.user_employee)._create_channel(
            name="Channel", group_id=None,
        )
        channel._add_members(users=self.test_user)
        owner_member = channel.sudo().self_member_id
        other_member = channel.sudo().channel_member_ids - owner_member

        def set_role(member, role):
            self.make_jsonrpc_request(
                "/discuss/channel/member/set_role", {"member_id": member.id, "channel_role": role},
            )
            self.env.invalidate_all()

        self.authenticate(self.user_employee.login, self.user_employee.login)
        for role in (False, "admin"):
            with self.assertRaisesRegex(JsonRpcException, "odoo.exceptions.AccessError"):
                set_role(owner_member, role)
        self.assertEqual(owner_member.channel_role, "owner")
        # making another member owner does not allow giving up one's own ownership either
        set_role(other_member, "owner")
        self.assertEqual(other_member.channel_role, "owner")
        with self.assertRaisesRegex(JsonRpcException, "odoo.exceptions.AccessError"):
            set_role(owner_member, False)
        self.assertEqual(owner_member.channel_role, "owner")
        self.authenticate(self.user_admin.login, self.user_admin.login)
        set_role(owner_member, False)
        self.assertFalse(owner_member.channel_role)

    def test_db_admin_demoting_last_owner_promotes_another_member(self):
        channel = self.env["discuss.channel"].with_user(self.user_employee)._create_channel(
            name="Channel", group_id=None,
        )
        channel._add_members(users=self.test_user)
        owner_member = channel.sudo().self_member_id
        other_member = channel.sudo().channel_member_ids - owner_member
        self.authenticate(self.user_admin.login, self.user_admin.login)
        self.make_jsonrpc_request(
            "/discuss/channel/member/set_role", {"member_id": owner_member.id, "channel_role": "admin"},
        )
        self.env.invalidate_all()
        # the demoted owner is not promoted again, even as the longest-standing admin
        self.assertEqual(owner_member.channel_role, "admin")
        self.assertEqual(other_member.channel_role, "owner")

    @users("employee")
    def test_chat_is_kept_when_its_correspondent_is_deleted(self):
        partner = self.env["res.partner"].sudo().create({"name": "Gone Correspondent"})
        chat = self.env["discuss.channel"]._get_or_create_chat(partner.ids)
        member_indices = chat.member_indices
        partner.sudo().unlink()
        self.assertTrue(chat.exists())
        self.assertEqual(chat.channel_member_ids.partner_id, self.partner_employee)
        self.assertEqual(chat.member_indices, member_indices)

    @mute_logger("odoo.sql_db")
    @users("employee")
    def test_chat_is_rejoined_when_its_member_was_removed(self):
        chat = self.env["discuss.channel"]._get_or_create_chat(self.test_partner.ids)
        chat.channel_member_ids.sudo().unlink()
        same_chat = self.env["discuss.channel"]._get_or_create_chat(self.test_partner.ids)
        self.assertEqual(same_chat, chat)
        self.assertEqual(
            same_chat.channel_member_ids.partner_id,
            self.partner_employee | self.test_partner,
        )

    @users("employee")
    def test_chat_cannot_get_a_third_member(self):
        chat = self.env["discuss.channel"]._get_or_create_chat(self.test_partner.ids)
        with self.assertRaises(UserError):
            chat._add_members(partners=self.partner_employee_nomail)
        self.assertEqual(
            chat.channel_member_ids.partner_id,
            self.partner_employee | self.test_partner,
        )

    @mute_logger("odoo.sql_db")
    @users("employee")
    def test_chat_is_joined_when_created_concurrently(self):
        chat = self.env["discuss.channel"]._get_or_create_chat(self.test_partner.ids)
        Channel = self.registry["discuss.channel"]
        search_fetch = Channel.search_fetch
        searches = []

        def search_fetch_missing_the_chat(records, *args, **kwargs):
            # Simulate a concurrent request committing the chat right after this search.
            searches.append(records)
            if len(searches) == 1:
                return records.browse()
            return search_fetch(records, *args, **kwargs)

        self.patch(Channel, "search_fetch", search_fetch_missing_the_chat)
        with self.assertRaises(ConcurrencyError), self.env.cr.savepoint():
            self.env["discuss.channel"]._get_or_create_chat(self.test_partner.ids)
        # the request is retried: the chat is now found and joined
        same_chat = self.env["discuss.channel"]._get_or_create_chat(self.test_partner.ids)
        self.assertEqual(same_chat, chat)
        self.assertEqual(
            same_chat.channel_member_ids.partner_id,
            self.partner_employee | self.test_partner,
        )

    @users("employee")
    def test_join_archived_chat(self):
        chat = self.env["discuss.channel"]._get_or_create_chat(self.test_partner.ids)
        chat.sudo().action_archive()
        self.assertFalse(chat.active)
        chat_bis = self.env["discuss.channel"]._get_or_create_chat(self.test_partner.ids)
        self.assertTrue(chat_bis.active)
        self.assertEqual(chat_bis, chat)

    @mute_logger("odoo.sql_db")
    def test_chat_cannot_be_duplicated_with_same_partners(self):
        self.env["discuss.channel"]._get_or_create_chat(self.partner_employee.ids)
        with self.assertRaises(errors.UniqueViolation):
            self.env["discuss.channel"].create(
                {
                    "name": "Chat",
                    "channel_type": "chat",
                    "channel_member_ids": [
                        Command.create({"partner_id": self.partner_employee.id}),
                        Command.create({"partner_id": self.env.user.partner_id.id}),
                    ],
                }
            )

    def test_mute_forever_does_not_schedule_unmute(self):
        self.authenticate("employee", "employee")
        cron = self.env.ref("mail.ir_cron_discuss_channel_member_unmute")
        trigger_domain = [("cron_id", "=", cron.id)]
        self.env["ir.cron.trigger"].search(trigger_domain).unlink()
        self.make_jsonrpc_request(
            "/discuss/settings/mute",
            {"channel_id": self.test_channel.id, "minutes": -1},
        )
        self.assertFalse(self.env["ir.cron.trigger"].search(trigger_domain))
        self.make_jsonrpc_request(
            "/discuss/settings/mute",
            {"channel_id": self.test_channel.id, "minutes": 60},
        )
        self.assertEqual(len(self.env["ir.cron.trigger"].search(trigger_domain)), 1)
