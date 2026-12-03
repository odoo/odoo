import json
import socket

from datetime import datetime, timedelta

import odoo

from odoo.tools.misc import mute_logger
from odoo.addons.bus.tests.common import BusResult
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.addons.mail.tools.jwt import InvalidVapidError
from odoo.addons.mail.tools.web_push import ENCRYPTION_BLOCK_OVERHEAD, ENCRYPTION_HEADER_SIZE
from odoo.addons.sms.tests.common import SMSCommon
from odoo.addons.test_mail.data.test_mail_data import MAIL_TEMPLATE
from odoo.tests import tagged
from markupsafe import Markup
from unittest.mock import patch
from types import SimpleNamespace


@tagged('post_install', '-at_install', 'mail_push')
class TestWebPushNotification(SMSCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_email = cls.user_employee
        cls.user_email.notification_type = 'email'

        cls.user_inbox = mail_new_test_user(
            cls.env, login='user_inbox', groups='base.group_user', name='User Inbox',
            notification_type='inbox'
        )

        cls.record_simple = cls.env['mail.test.simple'].create({
            'name': 'Test',
            'email_from': 'ignasse@example.com'
        })
        cls.record_simple.message_subscribe(partner_ids=[
            cls.user_email.partner_id.id,
            cls.user_inbox.partner_id.id,
        ])
        cls.alias_gateway = cls.env['mail.alias'].create({
            'alias_contact': 'everyone',
            'alias_domain': cls.mail_alias_domain.id,
            'alias_model_id': cls.env['ir.model']._get_id('mail.test.gateway.company'),
            'alias_name': 'alias.gateway',
        })

        # generate keys and devices
        cls.vapid_public_key = cls.env['mail.push.device'].get_web_push_vapid_public_key()
        cls.env['mail.push.device'].sudo().create([
            {
                'endpoint': f'https://test.odoo.com/webpush/user{(idx + 1)}',
                'expiration_time': None,
                'keys': json.dumps({
                    'p256dh': 'BGbhnoP_91U7oR59BaaSx0JnDv2oEooYnJRV2AbY5TBeKGCRCf0HcIJ9bOKchUCDH4cHYWo9SYDz3U-8vSxPL_A',
                    'auth': 'DJFdtAgZwrT6yYkUMgUqow'
                }),
                'partner_id': user.partner_id.id,
            } for idx, user in enumerate(cls.user_email + cls.user_inbox)
        ])

    def _trigger_cron_job(self):
        self.env.ref('mail.ir_cron_web_push_notification').method_direct_trigger()

    def _assert_notification_count_for_cron(self, number_of_notification):
        notification_count = self.env['mail.push'].search_count([])
        self.assertEqual(notification_count, number_of_notification)

    @patch.object(odoo.addons.mail.models.mail_push_device, 'push_to_end_point')
    @mute_logger('odoo.tests')
    def test_notify_by_push(self, push_to_end_point):
        """ When posting a comment, notify both inbox and people outside of Odoo
        aka email """
        self.record_simple.with_user(self.user_admin).message_post(
            body=Markup('<p>Hello</p>'),
            message_type='comment',
            partner_ids=(self.user_email + self.user_inbox).partner_id.ids,
            subtype_xmlid='mail.mt_comment',
        )
        # not using cron, as max 1 push notif -> direct send
        self._assert_notification_count_for_cron(0)
        # two recipients, comment notifies both inbox and email people
        self.assertEqual(push_to_end_point.call_count, 2)

    @patch.object(odoo.addons.mail.models.mail_push_device, 'push_to_end_point')
    def test_notify_by_push_channel(self, push_to_end_point):
        """ Test various use case with discuss.channel. Chat and group channels
        sends push notifications, channel not. """
        chat_channel, channel_channel, group_channel = self.env['discuss.channel'].with_user(self.user_email).create([
            {
                'channel_partner_ids': [
                    (4, self.user_email.partner_id.id),
                    (4, self.user_inbox.partner_id.id),
                ],
                'channel_type': channel_type,
                'name': f'{channel_type} Message' if channel_type != 'group' else '',
            } for channel_type in ['chat', 'channel', 'group']
        ])
        group_channel._add_members(guests=self.guest)

        for channel, sender, notification_count in zip(
            (chat_channel + channel_channel + group_channel + group_channel),
            (self.user_email, self.user_email, self.user_email, self.guest),
            (1, 0, 1, 2),
        ):
            with self.subTest(channel_type=channel.channel_type):
                if sender == self.guest:
                    channel_as_sender = channel.with_user(self.env.ref('base.public_user')).with_context(guest=sender)
                else:
                    channel_as_sender = channel.with_user(self.user_email)
                # sudo: discuss.channel - guest can post as sudo in a test (simulating RPC without using network)
                message = channel_as_sender.sudo().message_post(
                        body='Test Push',
                        message_type='comment',
                        subtype_xmlid='mail.mt_comment',
                    )
                self.assertEqual(push_to_end_point.call_count, notification_count)
                if notification_count > 0:
                    payload_value = json.loads(push_to_end_point.call_args.kwargs['payload'])
                    if channel.channel_type == 'chat':
                        self.assertEqual(payload_value['title'], f'{self.user_email.name}')
                    elif channel.channel_type == 'group':
                        self.assertIn(self.user_email.name, payload_value['title'])
                        self.assertIn(self.user_inbox.name, payload_value['title'])
                        self.assertIn(self.guest.name, payload_value['title'])
                        self.assertNotIn("False", payload_value['title'])
                    else:
                        self.assertEqual(payload_value['title'], f'#{channel.name}')
                    author = self.guest if sender == self.guest else self.user_email.partner_id
                    icon_record = channel if channel.channel_type in ["channel", "group"] else author
                    icon = f"/web/image/{icon_record._name}/{icon_record.id}/avatar_128"
                    body = f"{author.name}: Test Push" if channel.channel_type != "chat" else "Test Push"
                    self.assertEqual(payload_value['options']['icon'], icon)
                    self.assertEqual(payload_value['options']['body'], body)
                    self.assertEqual(payload_value['options']['data']['res_id'], channel.id)
                    self.assertEqual(payload_value['options']['data']['model'], channel._name)
                    self.assertEqual(payload_value['options']['data']['message_id'], message.id)
                    self.assertEqual(push_to_end_point.call_args.kwargs['device']['endpoint'], 'https://test.odoo.com/webpush/user2')
                push_to_end_point.reset_mock()

        # Test Direct Message with channel muted -> should skip push notif
        now = datetime.now()
        self.env['discuss.channel.member'].search([
            ('partner_id', 'in', (self.user_email.partner_id + self.user_inbox.partner_id).ids),
            ('channel_id', 'in', (chat_channel + channel_channel + group_channel).ids),
        ]).write({
            'mute_until_dt': now + timedelta(days=5)
        })
        chat_channel.with_user(self.user_email).message_post(
            body='Test',
            message_type='comment',
            subtype_xmlid='mail.mt_comment',
        )
        push_to_end_point.assert_not_called()
        push_to_end_point.reset_mock()

        self.env["discuss.channel.member"].search([
            ("partner_id", "in", (self.user_email.partner_id + self.user_inbox.partner_id).ids),
            ("channel_id", "in", (chat_channel + channel_channel + group_channel).ids),
        ]).write({
            "mute_until_dt": False,
        })

        # Test Channel Message
        group_channel.with_user(self.user_email).message_post(
            body='Test',
            partner_ids=self.user_inbox.partner_id.ids,
            message_type='comment',
            subtype_xmlid='mail.mt_comment',
        )
        push_to_end_point.assert_called_once()

    @patch.object(odoo.addons.mail.models.mail_push_device, "push_to_end_point")
    def test_notify_by_push_channel_with_channel_notifications_settings(self, push_to_end_point):
        """ Test various use case with the channel notification settings."""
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
        all_test_user.res_users_settings_ids.write({"channel_notifications": "all"})
        nothing_test_user.res_users_settings_ids.write({"channel_notifications": "no_notif"})

        # generate devices
        self.env["mail.push.device"].sudo().create(
            [
                {
                    "endpoint": f"https://test.odoo.com/webpush/user{(idx + 20)}",
                    "expiration_time": None,
                    "keys": json.dumps(
                        {
                            "p256dh": "BGbhnoP_91U7oR59BaaSx0JnDv2oEooYnJRV2AbY5TBeKGCRCf0HcIJ9bOKchUCDH4cHYWo9SYDz3U-8vSxPL_A",
                            "auth": "DJFdtAgZwrT6yYkUMgUqow",
                        }
                    ),
                    "partner_id": user.partner_id.id,
                }
                for idx, user in enumerate(all_test_user + mentions_test_user + nothing_test_user)
            ]
        )

        channel_channel = self.env["discuss.channel"].with_user(self.user_email).create(
            [
                {
                    "channel_partner_ids": [
                        (4, self.user_email.partner_id.id),
                        (4, all_test_user.partner_id.id),
                        (4, mentions_test_user.partner_id.id),
                        (4, nothing_test_user.partner_id.id),
                    ],
                    "channel_type": "channel",
                    "name": "channel",
                }
            ]
        )
        # normal messages in channel
        channel_channel.with_user(self.user_email).message_post(
            body="Test Push",
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        push_to_end_point.assert_called_once()
        # all_test_user should be notified
        self.assertEqual(push_to_end_point.call_args.kwargs["device"]["endpoint"], "https://test.odoo.com/webpush/user20")
        push_to_end_point.reset_mock()

        # mention messages in channel
        channel_channel.with_user(self.user_email).message_post(
            body="Test Push @mentions",
            message_type="comment",
            partner_ids=(all_test_user + mentions_test_user + nothing_test_user).partner_id.ids,
            subtype_xmlid="mail.mt_comment",
        )
        self.assertEqual(push_to_end_point.call_count, 2)
        # all_test_user and mentions_test_user should be notified
        self.assertEqual(push_to_end_point.call_args_list[0].kwargs["device"]["endpoint"], "https://test.odoo.com/webpush/user20")
        self.assertEqual(push_to_end_point.call_args_list[1].kwargs["device"]["endpoint"], "https://test.odoo.com/webpush/user21")
        push_to_end_point.reset_mock()

        # muted channel
        now = datetime.now()
        self.env["discuss.channel.member"].search(
            [
                ("partner_id", "in", (all_test_user.partner_id + mentions_test_user.partner_id + nothing_test_user.partner_id).ids),
            ]
        ).write(
            {
                "mute_until_dt": now + timedelta(days=5),
            }
        )
        # normal messages in channel
        channel_channel.with_user(self.user_email).message_post(
            body="Test Push",
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        push_to_end_point.assert_not_called()
        # mention messages in channel
        channel_channel.with_user(self.user_email).message_post(
            body="Test Push",
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        push_to_end_point.assert_not_called()

    @mute_logger('odoo.addons.mail.models.mail_thread')
    def test_notify_by_push_mail_gateway(self):
        """ Check mail gateway push notifications """
        with self.mock_mail_gateway():
            test_record = self.format_and_process(
                MAIL_TEMPLATE, self.user_email.email_formatted,
                f'{self.alias_gateway.display_name}, {self.user_inbox.email_formatted}',
                subject='Test Record Creation',
                target_model='mail.test.gateway.company',
            )
        self.assertEqual(len(test_record.message_ids), 1)
        self.assertEqual(test_record.message_partner_ids, self.user_email.partner_id)
        test_record.message_subscribe(partner_ids=[self.user_inbox.partner_id.id])

        for include_as_external, has_notif in ((False, True), (True, False)):
            with self.mock_mail_gateway():
                to = f'{self.alias_gateway.display_name}'
                if include_as_external:
                    to += f', {self.user_inbox.email_formatted}'
                self.format_and_process(
                    MAIL_TEMPLATE, self.user_email.email_formatted, to,
                    subject='Repy By Email',
                    extra=f'In-Reply-To:\r\n\t{test_record.message_ids[-1].message_id}\n',
                )
            if has_notif:
                # user_inbox is notified by Odoo, hence receives a push notification
                self.assertPushNotification(
                    mail_push_count=0, title_content=test_record.display_name,
                    body_content='Please call me as soon as possible this afternoon!\n\n--\nSylvie',
                )
            else:
                self.assertNoPushNotification()

    @mute_logger('odoo.tests')
    def test_notify_by_push_message_notify(self):
        """ In case of notification, only inbox users are notified """
        for recipient, has_notification in [(self.user_email, False), (self.user_inbox, True)]:
            with self.subTest(recipient=recipient):
                with self.mock_mail_gateway():
                    message = self.record_simple.with_user(self.user_admin).message_notify(
                        body='Test Push Body',
                        partner_ids=recipient.partner_id.ids,
                        subject='Test Push Notification',
                    )
                # not using cron, as max 1 push notif -> direct send
                self._assert_notification_count_for_cron(0)
                if has_notification:
                    self.assertPushNotification(
                        mail_push_count=0,
                        endpoint='https://test.odoo.com/webpush/user2', keys=('vapid_private_key', 'vapid_public_key'),
                        title=self.record_simple.display_name,
                        body_content=f"{self.user_admin.name}: Test Push Body",
                        options={
                            'data': {
                                'message_id': message.id,
                                'model': self.record_simple._name,
                                'res_id': self.record_simple.id,
                            },
                        },
                    )
                else:
                    self.assertNoPushNotification()

        # record-less notification (e.g. hr_holidays time off): fall back on the subject
        with self.mock_mail_gateway():
            message = self.env['mail.thread'].with_user(self.user_admin).message_notify(
                body='Test Push Body',
                partner_ids=self.user_inbox.partner_id.ids,
                subject='Test Push Notification',
            )
        self.assertPushNotification(
            mail_push_count=0,
            endpoint='https://test.odoo.com/webpush/user2', keys=('vapid_private_key', 'vapid_public_key'),
            title='Test Push Notification',
            body_content=f"{self.user_admin.name}: Test Push Body",
            options={'data': {'message_id': message.id, 'model': '', 'res_id': ''}},
        )

    @patch.object(odoo.addons.mail.models.mail_push_device, 'push_to_end_point')
    @mute_logger('odoo.tests')
    def test_notify_call_invitation(self, push_to_end_point):
        """ Call invitations are titled after the caller in a DM and after the conversation
        otherwise, nameless groups being named after their members in the language of each recipient. """
        self.env['res.lang']._activate_lang('fr_FR')
        self.user_inbox.lang = 'fr_FR'
        inviting_user = self.env.ref('base.test_user')
        chat = self.env['discuss.channel'].with_user(inviting_user)._get_or_create_chat(
            partners_to=[self.user_email.partner_id.id])
        group = self.env['discuss.channel'].with_user(inviting_user)._create_group(
            users_to=self.user_email + self.user_inbox,
        )
        channel = self.env['discuss.channel'].with_user(inviting_user)._create_channel(name="General", group_id=None)
        channel._add_members(users=self.user_email + self.user_inbox)
        member_names = group.channel_name_member_ids.partner_id.mapped('name')
        self.assertEqual(len(member_names), 3)

        def get_payload_by_endpoint(notification_type):
            return {
                call.kwargs['device']['endpoint']: payload
                for call in push_to_end_point.call_args_list
                if (payload := json.loads(call.kwargs['payload']))['options']['data'].get('type') == notification_type
            }

        for conversation, icon, title_by_endpoint in [
            (
                chat,
                f"/web/image/res.partner/{inviting_user.partner_id.id}/avatar_128",
                {'https://test.odoo.com/webpush/user1': inviting_user.partner_id.name},
            ),
            (
                group,
                f"/web/image/discuss.channel/{group.id}/avatar_128",
                {
                    'https://test.odoo.com/webpush/user1': f"{member_names[0]}, {member_names[1]}, and {member_names[2]}",
                    'https://test.odoo.com/webpush/user2': f"{member_names[0]}, {member_names[1]} et {member_names[2]}",
                },
            ),
            (
                channel,
                f"/web/image/res.partner/{inviting_user.partner_id.id}/avatar_128",
                {
                    'https://test.odoo.com/webpush/user1': "#General",
                    'https://test.odoo.com/webpush/user2': "#General",
                },
            ),
        ]:
            with self.subTest(channel_type=conversation.channel_type):
                push_to_end_point.reset_mock()
                inviting_member = conversation.with_user(inviting_user).self_member_id.sudo()
                inviting_member._rtc_join_call()
                if conversation.channel_type == "channel":
                    # joining a call in a channel does not ring its members, they have to be invited
                    inviting_member._rtc_invite_members()
                payload_by_endpoint = get_payload_by_endpoint("CALL")
                self.assertEqual(payload_by_endpoint.keys(), title_by_endpoint.keys())
                for endpoint, title in title_by_endpoint.items():
                    body, decline, accept = (
                        ("Appel entrant", "Refuser", "Accepter")
                        if endpoint == 'https://test.odoo.com/webpush/user2'
                        else ("Incoming call", "Decline", "Accept")
                    )
                    payload_value = payload_by_endpoint[endpoint]
                    self.assertEqual(payload_value['title'], title)
                    options = payload_value['options']
                    self.assertEqual(options['icon'], icon)
                    self.assertTrue(options['requireInteraction'])
                    self.assertEqual(options['body'], body)
                    self.assertEqual(options['actions'], [
                        {
                            "action": "DECLINE",
                            "type": "button",
                            "title": decline,
                        },
                        {
                            "action": "ACCEPT",
                            "type": "button",
                            "title": accept,
                        },
                    ])
                    self.assertEqual(options['data']['res_id'], conversation.id)
                    self.assertEqual(options['data']['model'], "discuss.channel")
                push_to_end_point.reset_mock()
                inviting_member._rtc_leave_call()
                self.assertEqual(get_payload_by_endpoint("CANCEL").keys(), title_by_endpoint.keys())

    @patch.object(odoo.addons.mail.models.mail_push_device, 'push_to_end_point')
    def test_notify_by_push_tracking(self, push_to_end_point):
        """ Test tracking message included in push notifications """
        container_update_subtype = self.env.ref('test_mail.st_mail_test_ticket_container_upd')
        ticket = self.env['mail.test.ticket'].with_user(self.user_email).create({
            'name': 'Test',
        })
        ticket.message_subscribe(
            partner_ids=[self.user_email.partner_id.id],
            subtype_ids=[container_update_subtype.id],
        )

        container = self.env['mail.test.container'].create({'name': 'Container'})
        ticket.write({
            'name': 'Test2',
            'email_from': 'noone@example.com',
            'container_id': container.id,
        })
        self.flush_tracking()
        self._assert_notification_count_for_cron(0)
        push_to_end_point.assert_not_called()

        container2 = self.env['mail.test.container'].create({'name': 'Container Two'})
        ticket.message_subscribe(
            partner_ids=[self.user_inbox.partner_id.id],
            subtype_ids=[container_update_subtype.id],
        )
        ticket.write({
            'name': 'Test3',
            'email_from': 'noone@example.com',
            'container_id': container2.id,
        })
        self.flush_tracking()
        self._assert_notification_count_for_cron(0)
        push_to_end_point.assert_called_once()
        payload_value = json.loads(push_to_end_point.call_args.kwargs['payload'])
        self.assertEqual(
            f'{self.user_email.name}: {container_update_subtype.description}\n{container.name} → *{container2.name}* ({container.name})',
            payload_value['options']['body'],
            'Tracking changes should be included in push notif payload'
        )

    @mute_logger('odoo.tests')
    def test_notify_reaction_by_push(self):
        """ A new reaction is pushed to the author of the message. """
        chat, channel, group = self.env['discuss.channel'].with_user(self.user_inbox).create([
            {
                'channel_partner_ids': [
                    (4, self.user_email.partner_id.id),
                    (4, self.user_inbox.partner_id.id),
                ],
                'channel_type': channel_type,
                'name': f'{channel_type} Reactions' if channel_type != 'group' else '',
            } for channel_type in ['chat', 'channel', 'group']
        ])
        group._add_members(guests=self.guest)
        discuss_data = {'action': 'mail.action_discuss'}
        for thread, reactor, title, extra_data in [
            (chat, self.user_email.partner_id, self.user_email.name, discuss_data),
            (channel, self.user_email.partner_id, f'#{channel.name}', discuss_data),
            (group, self.guest, group.display_name, discuss_data),
            (self.record_simple, self.user_email.partner_id, self.record_simple.display_name, {}),
        ]:
            with self.subTest(thread=thread._name, channel_type=thread._name == 'discuss.channel' and thread.channel_type):
                with self.mock_push_to_end_point():
                    message = thread.with_user(self.user_inbox).message_post(
                        body='Lunch at noon?',
                        message_type='comment',
                        subtype_xmlid='mail.mt_comment',
                    )
                with self.mock_push_to_end_point():
                    message.sudo()._message_reaction(
                        '👍', 'add',
                        reactor if reactor._name == 'res.partner' else self.env['res.partner'],
                        reactor if reactor._name == 'mail.guest' else self.env['mail.guest'],
                    )
                self.assertPushNotification(
                    endpoint='https://test.odoo.com/webpush/user2',
                    title=title,
                    body=f'{reactor.name} reacted 👍 to: Lunch at noon?',
                    options={
                        'icon': f'/web/image/{reactor._name}/{reactor.id}/avatar_128',
                        'tag': f'mail.message.reaction_{message.id}',
                        'data': {
                            'type': 'REACTION',
                            'message_id': message.id,
                            'model': thread._name,
                            'res_id': thread.id,
                            **extra_data,
                        },
                    },
                )

    @mute_logger('odoo.tests')
    def test_notify_reaction_by_push_author_preferences(self):
        """ No push for the reactions of the author, removed reactions, nor when
        the author is busy or turned reaction notifications off. """
        settings = self.env['res.users.settings']._find_or_create_for_user(self.user_inbox)
        with self.mock_push_to_end_point():
            message = self.record_simple.with_user(self.user_inbox).message_post(
                body='Lunch at noon?',
                message_type='comment',
                subtype_xmlid='mail.mt_comment',
            )
        with self.mock_push_to_end_point():
            message.sudo()._message_reaction('👍', 'add', self.user_inbox.partner_id, self.env['mail.guest'])
        self.assertNoPushNotification()

        with self.mock_push_to_end_point():
            message.sudo()._message_reaction('👍', 'add', self.user_email.partner_id, self.env['mail.guest'])
        self.assertPushNotification(body=f'{self.user_email.name} reacted 👍 to: Lunch at noon?')
        with self.mock_push_to_end_point():
            message.sudo()._message_reaction('👍', 'remove', self.user_email.partner_id, self.env['mail.guest'])
        self.assertNoPushNotification()

        settings.reaction_notifications = False
        with self.mock_push_to_end_point():
            message.sudo()._message_reaction('🎉', 'add', self.user_email.partner_id, self.env['mail.guest'])
        self.assertNoPushNotification()

        settings.reaction_notifications = True
        self.user_inbox.manual_im_status = 'busy'
        with self.mock_push_to_end_point():
            message.sudo()._message_reaction('🚀', 'add', self.user_email.partner_id, self.env['mail.guest'])
        self.assertNoPushNotification()

        self.user_inbox.manual_im_status = False
        with self.mock_push_to_end_point():
            message.sudo()._message_reaction('👀', 'add', self.user_email.partner_id, self.env['mail.guest'])
        self.assertPushNotification(body=f'{self.user_email.name} reacted 👀 to: Lunch at noon?')

    @mute_logger('odoo.tests')
    def test_notify_reaction_by_push_lang(self):
        """ The label of a message without text is in the language of its author. """
        self.env['res.lang']._activate_lang('fr_FR')
        self.user_inbox.lang = 'fr_FR'
        self.user_email.lang = 'en_US'
        channel = self.env['discuss.channel'].with_user(self.user_inbox).create({
            'channel_partner_ids': [
                (4, self.user_email.partner_id.id),
                (4, self.user_inbox.partner_id.id),
            ],
            'channel_type': 'channel',
            'name': 'Reactions',
        })
        with self.mock_push_to_end_point():
            message = channel.with_user(self.user_inbox).message_post(
                attachments=[('voice.mp3', b'voice', {'voice': True})],
                message_type='comment',
                subtype_xmlid='mail.mt_comment',
            )
        with self.mock_push_to_end_point():
            message.with_user(self.user_email).with_context(lang='en_US').sudo()._message_reaction(
                '👍', 'add', self.user_email.partner_id, self.env['mail.guest'],
            )
        self.assertPushNotification(body_content='Message vocal')

    @mute_logger('odoo.tests')
    def test_notify_reaction_by_push_no_thread(self):
        """ Reactions to a message on a document without chatter are pushed too. """
        record = self.env['mail.test.nothread'].create({'name': 'No Thread'})
        with self.mock_push_to_end_point():
            message = self.env['mail.thread'].with_user(self.user_inbox).message_notify(
                body='Lunch at noon?',
                model=record._name,
                partner_ids=self.user_email.partner_id.ids,
                res_id=record.id,
            )
        with self.mock_push_to_end_point():
            message.sudo()._message_reaction('👍', 'add', self.user_email.partner_id, self.env['mail.guest'])
        self.assertPushNotification(body=f'{self.user_email.name} reacted 👍 to: Lunch at noon?')

    @mute_logger('odoo.tests')
    def test_reaction_on_record_updates_author(self):
        """ The author of a message in a chatter gets its reactions live. """
        with self.mock_push_to_end_point():
            message = self.record_simple.with_user(self.user_inbox).message_post(
                body='Lunch at noon?',
                message_type='comment',
                subtype_xmlid='mail.mt_comment',
            )
        for action in ['add', 'remove']:
            with self.subTest(action=action):
                with self.mock_push_to_end_point(), self.assertBus([
                    BusResult(self.user_email, 'mail.record/insert'),
                    BusResult(self.user_inbox, 'mail.record/insert'),
                ]):
                    message.with_user(self.user_email).sudo()._message_reaction(
                        '👍', action, self.user_email.partner_id, self.env['mail.guest'],
                    )

    @mute_logger('odoo.tests')
    def test_notify_reaction_by_push_channel_preferences(self):
        """ No push when the author muted the channel, turned its notifications
        off, or left it. """
        channel = self.env['discuss.channel'].with_user(self.user_inbox).create({
            'channel_partner_ids': [
                (4, self.user_email.partner_id.id),
                (4, self.user_inbox.partner_id.id),
            ],
            'channel_type': 'channel',
            'name': 'Reactions',
        })
        member = channel.channel_member_ids.filtered(lambda m: m.partner_id == self.user_inbox.partner_id)
        settings = self.env['res.users.settings']._find_or_create_for_user(self.user_inbox)
        with self.mock_push_to_end_point():
            message = channel.with_user(self.user_inbox).message_post(
                body='Lunch at noon?',
                message_type='comment',
                subtype_xmlid='mail.mt_comment',
            )
        member.mute_until_dt = datetime.now() + timedelta(days=1)
        with self.mock_push_to_end_point():
            message.sudo()._message_reaction('👍', 'add', self.user_email.partner_id, self.env['mail.guest'])
        self.assertNoPushNotification()

        member.mute_until_dt = False
        member.custom_notifications = 'no_notif'
        with self.mock_push_to_end_point():
            message.sudo()._message_reaction('🎉', 'add', self.user_email.partner_id, self.env['mail.guest'])
        self.assertNoPushNotification()

        member.custom_notifications = False
        settings.channel_notifications = 'no_notif'
        with self.mock_push_to_end_point():
            message.sudo()._message_reaction('🚀', 'add', self.user_email.partner_id, self.env['mail.guest'])
        self.assertNoPushNotification()

        member.custom_notifications = 'all'
        with self.mock_push_to_end_point():
            message.sudo()._message_reaction('👀', 'add', self.user_email.partner_id, self.env['mail.guest'])
        self.assertPushNotification(body=f'{self.user_email.name} reacted 👀 to: Lunch at noon?')

        member.unlink()
        with self.mock_push_to_end_point():
            message.sudo()._message_reaction('🙌', 'add', self.user_email.partner_id, self.env['mail.guest'])
        self.assertNoPushNotification()

    @patch.object(odoo.addons.mail.models.mail_push, 'push_to_end_point')
    def test_push_notifications_cron(self, push_to_end_point):
        # Add 4 more devices to force sending via cron queue
        for index in range(10, 14):
            self.env['mail.push.device'].sudo().create([{
                'endpoint': 'https://test.odoo.com/webpush/user%d' % index,
                'expiration_time': None,
                'keys': json.dumps({
                    'p256dh': 'BGbhnoP_91U7oR59BaaSx0JnDv2oEooYnJRV2AbY5TBeKGCRCf0HcIJ9bOKchUCDH4cHYWo9SYDz3U-8vSxPL_A',
                    'auth': 'DJFdtAgZwrT6yYkUMgUqow'
                }),
                'partner_id': self.user_inbox.partner_id.id,
            }])

        self.record_simple.with_user(self.user_email).message_notify(
            partner_ids=self.user_inbox.partner_id.ids,
            body='Test message send via Web Push',
            subject='Test Activity',
        )

        self._assert_notification_count_for_cron(5)
        # Force the execution of the cron
        self._trigger_cron_job()
        self.assertEqual(push_to_end_point.call_count, 5)

    @patch.object(odoo.addons.mail.models.mail_push_device.Session, 'post',
                  return_value=SimpleNamespace(**{'status_code': 404, 'text': 'Device Unreachable'}))
    def test_push_notifications_error_device_unreachable(self, post):
        with mute_logger('odoo.addons.mail.tools.web_push'):
            self.record_simple.with_user(self.user_email).message_notify(
                partner_ids=self.user_inbox.partner_id.ids,
                body='Test message send via Web Push',
                subject='Test Activity',
            )

        self._assert_notification_count_for_cron(0)
        post.assert_called_once()
        # Test that the unreachable device is deleted from the DB
        notification_count = self.env['mail.push.device'].search_count([('endpoint', '=', 'https://test.odoo.com/webpush/user2')])
        self.assertEqual(notification_count, 0)

    @patch.object(odoo.addons.mail.models.mail_push_device.Session, 'post',
                  return_value=SimpleNamespace(**{'status_code': 201, 'text': 'Ok'}))
    def test_push_notifications_error_encryption_simple(self, post):
        """ Test to see if all parameters sent to the endpoint are present.
        This test doesn't test if the cryptographic values are correct. """
        self.record_simple.with_user(self.user_email).message_notify(
            partner_ids=self.user_inbox.partner_id.ids,
            body='Test message send via Web Push',
            subject='Test Activity',
        )

        self._assert_notification_count_for_cron(0)
        post.assert_called_once()
        self.assertEqual(post.call_args.args[0], 'https://test.odoo.com/webpush/user2')
        self.assertIn('headers', post.call_args.kwargs)
        self.assertIn('vapid', post.call_args.kwargs['headers']['Authorization'])
        self.assertIn('t=', post.call_args.kwargs['headers']['Authorization'])
        self.assertIn('k=', post.call_args.kwargs['headers']['Authorization'])
        self.assertEqual('aes128gcm', post.call_args.kwargs['headers']['Content-Encoding'])
        self.assertEqual('60', post.call_args.kwargs['headers']['TTL'])
        self.assertIn('data', post.call_args.kwargs)
        self.assertIn('timeout', post.call_args.kwargs)

    @patch.object(odoo.addons.mail.models.mail_push_device.Session, 'post',
                  return_value=SimpleNamespace(status_code=201, text='Ok'))
    def test_push_notifications_device_invalid_tld_domain(self, post):
        self.env['mail.push.device'].sudo().create([{
            'endpoint': 'https://test.odoo.invalid/webpush/user',
            'expiration_time': None,
            'keys': json.dumps({
                'p256dh': 'BGbhnoP_91U7oR59BaaSx0JnDv2oEooYnJRV2AbY5TBeKGCRCf0HcIJ9bOKchUCDH4cHYWo9SYDz3U-8vSxPL_A',
                'auth': 'DJFdtAgZwrT6yYkUMgUqow'
            }),
            'partner_id': self.user_inbox.partner_id.id,
        }])

        device_count = self.env['mail.push.device'].search_count([('endpoint', '=', 'https://test.odoo.invalid/webpush/user')])
        self.assertEqual(device_count, 1)

        self.record_simple.with_user(self.user_email).message_notify(
            partner_ids=self.user_inbox.partner_id.ids,
            body='Test message send via Web Push',
            subject='Test Activity',
        )

        self._assert_notification_count_for_cron(0)
        post.assert_called_once()
        # Test that the device with the invalid TLD is deleted from the DB
        device_count = self.env['mail.push.device'].search_count([('endpoint', '=', 'https://test.odoo.invalid/webpush/user')])
        self.assertEqual(device_count, 0)

    @patch.object(odoo.addons.mail.models.mail_push_device.Session, 'post', side_effect=ConnectionError("Oops, network error"))
    def test_push_notifications_device_raise_exception(self, post):
        # Add 4 more devices to force sending via cron queue
        for index in range(10, 14):
            self.env['mail.push.device'].sudo().create([{
                'endpoint': 'https://test.odoo.com/webpush/user%d' % index,
                'expiration_time': None,
                'keys': json.dumps({
                    'p256dh': 'BGbhnoP_91U7oR59BaaSx0JnDv2oEooYnJRV2AbY5TBeKGCRCf0HcIJ9bOKchUCDH4cHYWo9SYDz3U-8vSxPL_A',
                    'auth': 'DJFdtAgZwrT6yYkUMgUqow'
                }),
                'partner_id': self.user_inbox.partner_id.id,
            }])

        self.record_simple.with_user(self.user_email).message_notify(
            partner_ids=self.user_inbox.partner_id.ids,
            body='Test message send via Web Push',
            subject='Test Activity',
        )

        with self.assertLogs('odoo.addons.mail.models.mail_push', level="ERROR") as capture:
            self._assert_notification_count_for_cron(5)
            self._trigger_cron_job()
            self.assertEqual(capture.output, [
                'ERROR:odoo.addons.mail.models.mail_push:An error occurred while trying to send web push: Oops, network error',
            ] * 5)

    def test_push_notification_regenerate_vapid_keys(self):
        ir_params_sudo = self.env['ir.config_parameter'].sudo()
        ir_params_sudo.search([('key', 'in', [
            'mail.web_push_vapid_private_key',
            'mail.web_push_vapid_public_key'
        ])]).unlink()
        new_vapid_public_key = self.env['mail.push.device'].get_web_push_vapid_public_key()
        self.assertNotEqual(self.vapid_public_key, new_vapid_public_key)
        with self.assertRaises(InvalidVapidError):
            self.env['mail.push.device'].register_devices(
                endpoint='https://test.odoo.com/webpush/user1',
                expiration_time=None,
                keys=json.dumps({
                    'p256dh': 'BGbhnoP_91U7oR59BaaSx0JnDv2oEooYnJRV2AbY5TBeKGCRCf0HcIJ9bOKchUCDH4cHYWo9SYDz3U-8vSxPL_A',
                    'auth': 'DJFdtAgZwrT6yYkUMgUqow'
                }),
                partner_id=self.user_email.partner_id.id,
                vapid_public_key=self.vapid_public_key,
            )

    @patch.object(
        odoo.addons.mail.models.mail_push_device.Session, 'post', return_value=SimpleNamespace(status_code=201, text='Ok')
    )
    @patch.object(
        odoo.addons.mail.models.mail_push_device, 'push_to_end_point',
        wraps=odoo.addons.mail.tools.web_push.push_to_end_point,
    )
    def test_push_notifications_truncate_payload(self, thread_push_mock, session_post_mock):
        """Ensure that when we send large bodies with various character types,
        the final encrypted data (post-encryption) never exceeds 4096 bytes.

        This test checks the behavior for the current size limits and encryption overhead.
        See below test for a more illustrative example.
        See MailPushDevice._web_push_truncate_payload for a more thorough explanation.

        Test scenarios include:
        - ASCII characters (X)
        - UTF-8 characters (Ø), at various offsets
        """
        # push notification bodies are prefixed with the author name, which is part of
        # the truncated text: sizes below are those of the message text on top of it
        author_prefix = f"{self.user_email.partner_id.name}: "
        # compute the size of a notification with an empty message body with these parameters
        # this could change based on the id of record_simple or of the message for example
        # but is otherwise constant for any notification of the same message
        message = self.record_simple.with_user(self.user_email).message_notify(
            partner_ids=self.user_inbox.partner_id.ids,
            body='',
            subject='Test Payload',
        )
        base_payload_size = len(thread_push_mock.call_args.kwargs['payload'].encode())
        effective_payload_size_limit = self.env['mail.push.device']._truncate_payload_get_max_payload_length()
        # this is just a sanity check that the value makes sense, feel free to update as needed
        self.assertEqual(effective_payload_size_limit, 3993, "Payload limit should come out to 3990.")
        body_size_limit = effective_payload_size_limit - base_payload_size
        encryption_overhead = ENCRYPTION_HEADER_SIZE + ENCRYPTION_BLOCK_OVERHEAD
        recipients_data = [{'active': True, 'id': self.user_inbox.partner_id.id, 'notif': 'inbox'}]

        test_cases = [
            # (description, body)
            ('empty string', '', 0, 0),
            ('1-byte ASCII characters (below limit)', 'X' * (body_size_limit - 1), body_size_limit - 1, body_size_limit - 1),
            ('1-byte ASCII characters (at limit)', 'X' * body_size_limit, body_size_limit, body_size_limit),
            ('1-byte ASCII characters (past limit)', 'X' * (body_size_limit + 1), body_size_limit, body_size_limit),
            ('1-byte ASCII characters (way past limit)', 'X' * 5000, body_size_limit, body_size_limit),
        ] + [  # \u00d8 check that it can be cut anywhere by offsetting the string by 1 byte each time
            (
                f'2-bytes UTF-8 characters (near limit + {offset}-byte offset)',
                ('+' * offset) + ('Ø' * (body_size_limit // 6)),
                offset + ((body_size_limit - offset) // 6),  # length truncated to nearest full character (\u00f8)
                offset * 1 + ((body_size_limit - offset) // 6) * 6,
            )
            for offset in range(0, 8)
        ]

        for description, body, expected_body_length, expected_body_size in test_cases:
            with self.subTest(description):
                message.body = body
                self.record_simple._notify_thread_by_web_push(message, recipients_data)

                encrypted_payload = session_post_mock.call_args.kwargs['data']
                payload_before_encryption = thread_push_mock.call_args.kwargs['payload']
                self.assertLessEqual(
                    len(encrypted_payload), 4096, 'Final encrypted payload should not exceed 4096 bytes'
                )
                self.assertEqual(
                    len(json.loads(payload_before_encryption)['options']['body']),
                    len(author_prefix) + expected_body_length,
                )
                self.assertEqual(
                    len(encrypted_payload),
                    base_payload_size + expected_body_size + encryption_overhead,
                    'Encrypted size should be exactly the base payload size + body size + encryption overhead.'
                )

    @patch.object(
        odoo.addons.mail.models.mail_push_device.Session, 'post', return_value=SimpleNamespace(status_code=201, text='Ok')
    )
    @patch.object(
        odoo.addons.mail.models.mail_push_device, 'push_to_end_point',
        wraps=odoo.addons.mail.tools.web_push.push_to_end_point,
    )
    @patch.object(
        odoo.addons.mail.tools.web_push, '_encrypt_payload',
        wraps=odoo.addons.mail.tools.web_push._encrypt_payload,
    )
    def test_push_notifications_truncate_payload_mocked_size_limit(self, web_push_encrypt_payload_mock, thread_push_mock, session_post_mock):
        """Illustrative test for text contents truncation.

        We want to ensure we truncate utf-8 values properly based on maximum payload size.
        Here max payload size is mocked, so that we can test on the same body each time to ease reading.

        See MailPushDevice._web_push_truncate_payload for a more thorough explanation.
        """
        # payload size depends on the message (e.g. its id), reuse the same one for every notification
        message = self.record_simple.with_user(self.user_email).message_notify(
            partner_ids=self.user_inbox.partner_id.ids,
            body="",
            subject='Test Payload',
        )
        base_payload = thread_push_mock.call_args.kwargs['payload'].encode()
        base_payload_size = len(base_payload)
        encryption_overhead = ENCRYPTION_HEADER_SIZE + ENCRYPTION_BLOCK_OVERHEAD
        recipients_data = [{'active': True, 'id': self.user_inbox.partner_id.id, 'notif': 'inbox'}]

        body = "BØDY"
        body_json = json.dumps(body)[1:-1]
        # push notification bodies are prefixed with the author name, which is part of the truncated text
        author_prefix = f"{self.user_email.partner_id.name}: "
        for size_limit, expected_body in [
            (base_payload_size + len(body_json), f"{author_prefix}BØDY"),
            (base_payload_size + len(body_json) - 1, f"{author_prefix}BØD"),
            (base_payload_size + len(body_json) - 2, f"{author_prefix}BØ"),
        ] + [  # truncating anywhere in \u00d8 (Ø) should truncate to the nearest full character (B)
            (base_payload_size + len(body_json) - n, f"{author_prefix}B")
            for n in range(3, 9)
        ] + [
            (base_payload_size + len(body_json) - 9, author_prefix),  # nothing left of the message text
            # the author prefix is truncated as well once the message text is gone
            (base_payload_size + len(body_json) - 10, author_prefix[:-1]),
            # should still work even if it would still be too big after truncate
            (base_payload_size - len(author_prefix) - 1, ""),
        ]:
            with self.subTest(size_limit=size_limit), patch.object(
                odoo.addons.mail.models.mail_push_device.MailPushDevice, '_truncate_payload_get_max_payload_length',
                return_value=size_limit,
            ):
                message.body = body
                self.record_simple._notify_thread_by_web_push(message, recipients_data)
                payload_at_push = thread_push_mock.call_args.kwargs['payload']
                payload_before_encrypt = web_push_encrypt_payload_mock.call_args.args[0]
                encrypted_payload = session_post_mock.call_args.kwargs['data']
                self.assertEqual(payload_before_encrypt.decode(), payload_at_push, "Payload should not change between encryption and push call.")
                self.assertEqual(len(payload_before_encrypt), len(payload_at_push), "Encoded body should be same size as decoded.")
                self.assertEqual(
                    len(encrypted_payload), len(payload_before_encrypt) + encryption_overhead,
                    'Final encrypted payload should just be the size of the unencrypted payload + the size of encryption overhead.'
                )
                self.assertEqual(
                    json.loads(payload_at_push)['options']['body'], expected_body
                )
                if expected_body == author_prefix:
                    self.assertEqual(
                        payload_before_encrypt, base_payload,
                        "Only the contents of the body should be truncated, not the rest of the payload."
                    )
