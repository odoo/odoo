# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import timedelta
from lxml import html
from uuid import uuid4

from odoo.addons.mail.tests.common import MailCommon
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, JsonRpcException, new_test_user, users
from odoo.tools import mute_logger
from odoo.tools.misc import hash_sign


class TestDiscussChannelInvite(HttpCase, MailCommon):
    def _join_from_invitation(
        self,
        channel,
        guest_name,
        email_token,
        cookies=None,
        invitation_token=None,
    ):
        self.make_jsonrpc_request(
            "/mail/store",
            {
                "fetch_params": [
                    [
                        "/discuss/channel/join_from_invitation",
                        {
                            "channel_id": channel.id,
                            "email_token": email_token,
                            "guest_name": guest_name,
                            "invitation_token": invitation_token or channel.uuid,
                        },
                    ],
                ],
            },
            cookies=cookies,
        )

    def test_01_invite_by_email_flow(self):
        bob = new_test_user(self.env, "bob", groups="base.group_user", email="bob@test.com")
        john = new_test_user(self.env, "john", groups="base.group_user", email="john@test.com")
        group_chat = (
            self.env["discuss.channel"].with_user(bob)._create_group(users_to=bob)
        )
        with self.mock_mail_gateway():
            self.start_tour(
                f"/odoo/discuss?active_id={group_chat.id}", "discuss.invite_by_email", login="bob"
            )
        self.assertIn(john.partner_id, group_chat.channel_member_ids.partner_id)
        self.assertNoMail(self.env["res.partner"], "john@test.com")
        self.assertMailMail(
            self.env["res.partner"],
            status=None,
            email_to_all=["unknown_email@test.com"],
            author=bob.partner_id,
            email_values={
                "subject": f"{bob.name} has invited you to a channel",
            },
        )
        mail = self.env["mail.mail"].search(
            [("model", "=", "discuss.channel"), ("res_id", "=", group_chat.id)]
        )
        body_html = html.fromstring(mail.body_html)
        join_link = body_html.xpath('//a[normalize-space(text())="Join Channel"]')
        self.assertTrue(join_link)
        self.assertEqual(
            join_link[0].get("href"),
            f"{self.env['ir.config_parameter'].get_base_url()}{group_chat.invitation_url}?email_token={hash_sign(self.env, 'mail.invite_email', 'unknown_email@test.com')}",
        )

    def test_02_invite_by_email_excludes_member_emails(self):
        bob = new_test_user(self.env, "bob", groups="base.group_user", email="bob@test.com")
        group_chat = (
            self.env["discuss.channel"].with_user(bob)._create_group(users_to=bob)
        )
        alfred_guest = self.env["mail.guest"].create({"email": "alfred@test.com", "name": "Alfred"})
        group_chat._add_members(guests=alfred_guest)
        with self.mock_mail_gateway():
            group_chat.invite_by_email(["alfred@test.com", "bob@test.com", "other@test.com"])
        self.assertMailMail(
            self.env["res.partner"],
            status=None,
            email_to_all=["other@test.com"],
            author=bob.partner_id,
        )
        self.assertNoMail(self.env["res.partner"], "bob@test.com")
        self.assertNoMail(self.env["res.partner"], "alfred@test.com")

    def test_03_only_invite_by_email_on_allowed_channel_types(self):
        bob = new_test_user(self.env, "bob", groups="base.group_user")
        john = new_test_user(self.env, "john", groups="base.group_user")
        group_chat = (
            self.env["discuss.channel"]
            .with_user(bob)
            ._create_group(users_to=john)
        )
        public_channel = self.env["discuss.channel"].create(
            {"name": "public community", "group_public_id": False}
        )
        private_channel = self.env["discuss.channel"].create(
            {
                "name": "user restricted channel",
                "channel_type": "channel",
                "group_public_id": self.env.ref("base.group_user").id,
            }
        )
        for channel in private_channel:
            with self.assertRaises(UserError) as exc:
                channel.invite_by_email(["some@email.com"])
            self.assertEqual(
                exc.exception.args[0],
                f"Inviting by email is not allowed for this channel type ({channel.channel_type}).",
            )
        with self.mock_mail_gateway():
            # Inviting by email on chat will be allowed but will convert it to a group channel first to allow multiple members.
            for channel in [group_chat, public_channel]:
                channel.invite_by_email(["some@email.com"])
                self.assertMailMail(
                    self.env["res.partner"],
                    status=None,
                    email_to_all=["some@email.com"],
                    email_values={"model": "discuss.channel", "res_id": channel.id},
                )

    def test_04_guest_email_updated_when_invited_from_email(self):
        bob = new_test_user(self.env, "bob", groups="base.group_user", email="bob@test.com")
        group_chat = (
            self.env["discuss.channel"].with_user(bob)._create_group(users_to=bob)
        )
        # Guest email is filled at join
        email_token = hash_sign(self.env, "mail.invite_email", "alfred@test.com")
        self.url_open(f"{group_chat.invitation_url}?email_token={email_token}")
        self.assertEqual(group_chat.channel_member_ids.partner_id, bob.partner_id)
        self._join_from_invitation(group_chat, "Alfred", email_token)
        self.assertEqual(group_chat.channel_member_ids.guest_id.email, "alfred@test.com")
        self.assertEqual(group_chat.channel_member_ids.guest_id.name, "Alfred")
        # Guest email is updated if empty when invited from email
        guest = self.env["mail.guest"].create({"name": "Alice"})
        self.assertFalse(guest.email)
        email_token = hash_sign(self.env, "mail.invite_email", "alice@test.com")
        cookies = {guest._cookie_name: f"{guest.id}{guest._cookie_separator}{guest.access_token}"}
        self.url_open(f"{group_chat.invitation_url}?email_token={email_token}", cookies=cookies)
        self.assertFalse(guest.email)
        self._join_from_invitation(group_chat, "Alice Liddell", email_token, cookies=cookies)
        self.assertEqual(guest.email, "alice@test.com")
        self.assertEqual(guest.name, "Alice Liddell")
        # Guest email is not overwriten if already filled
        guest = self.env["mail.guest"].create({"name": "John", "email": "john@test.com"})
        email_token = hash_sign(self.env, "mail.invite_email", "john_other_email@test.com")
        cookies = {guest._cookie_name: f"{guest.id}{guest._cookie_separator}{guest.access_token}"}
        self._join_from_invitation(group_chat, "John", email_token, cookies=cookies)
        self.assertEqual(guest.email, "john@test.com")
        self.assertEqual(guest.name, "John")

    def test_05_search_for_channel_invite(self):
        bob, bob_two, john = (
            new_test_user(
                self.env, login, groups="base.group_user", name=name, email=email
            )
            for login, name, email in [
                ("bob", "Bob One", "Bob@Test.com"),
                ("bob_two", "Bob Two", "bob.two@test.com"),
                ("john", "Doe, John", "John@Test.com"),
            ]
        )
        alfred_guest = self.env["mail.guest"].create(
            {"email": "Alfred@Test.com", "name": "Alfred"}
        )
        group_chat = (
            self.env["discuss.channel"].with_user(bob)._create_group(users_to=john)
        )
        group_chat._add_members(guests=alfred_guest)
        public_channel = self.env["discuss.channel"].create(
            {"name": "public community", "group_public_id": False},
        )
        public_channel._add_members(guests=alfred_guest)
        private_channel = self.env["discuss.channel"].create(
            {
                "name": "user restricted channel",
                "channel_type": "channel",
                "group_public_id": self.env.ref("base.group_user").id,
            },
        )
        private_channel._add_members(users=john, guests=alfred_guest)
        bob, bob_two, john = (bob | bob_two | john).partner_id
        no_partner = self.env["res.partner"]
        # group_chat: bob, john and alfred; public_channel: alfred; private_channel: john and alfred
        # (channel, search term, partners, selectable emails, member emails)
        cases = [
            (public_channel, "Bob One", bob, [], []),
            (public_channel, "Bob", bob | bob_two, [], []),
            # without an email, a comma is part of the name rather than a list separator
            (public_channel, "Doe, John", john, [], []),
            (public_channel, "bob@te", bob, [], []),
            (public_channel, "BOB@test.com", bob, [], []),
            (public_channel, "bob@test.com,", bob, [], []),
            (public_channel, "Bob One <bob@test.com>", bob, [], []),
            # the email being typed is matched loosely, not the whole formatted entry
            (public_channel, '"Doe, John" <john@test.co', john, ["john@test.co"], []),
            (public_channel, "Not A Partner", no_partner, [], []),
            (public_channel, "bob@test.com, bob.two@test.com", bob | bob_two, [], []),
            (public_channel, "bob@test.com; bob.two@test.com", bob | bob_two, [], []),
            (
                public_channel,
                '"One, Bob" <bob@test.com>,"Two, Bob" <bob.two@test.com>',
                bob | bob_two,
                [],
                [],
            ),
            (public_channel, "Bob One, Bob Two", no_partner, [], []),
            (public_channel, "bob@test.com, Bob Two", bob, [], []),
            # more partners than the limit: a pasted list is not limited
            (
                public_channel,
                "bob@test.com, bob.two@test.com, john@test.com",
                bob | bob_two | john,
                [],
                [],
            ),
            (
                public_channel,
                "alice@test.com, carol@test.com, dave@test.com, alice@test.com",
                no_partner,
                ["alice@test.com", "carol@test.com", "dave@test.com"],
                [],
            ),
            (group_chat, "foo@bar", no_partner, [], []),
            (public_channel, "foo@bar", no_partner, [], []),
            (private_channel, "foo@bar", no_partner, [], []),
            (group_chat, "jane@test.com", no_partner, ["jane@test.com"], []),
            (public_channel, "jane@test.com", no_partner, ["jane@test.com"], []),
            (private_channel, "jane@test.com", no_partner, [], []),
            (
                group_chat,
                "new@test.com, john@test.com, bob@test.com, alfred@test.com",
                no_partner,
                ["new@test.com"],
                ["john@test.com", "bob@test.com", "alfred@test.com"],
            ),
            (
                public_channel,
                "new@test.com, john@test.com, bob@test.com, alfred@test.com",
                bob | john,
                ["new@test.com"],
                ["alfred@test.com"],
            ),
            (
                private_channel,
                "new@test.com, john@test.com, bob@test.com, alfred@test.com",
                bob,
                [],
                ["john@test.com", "alfred@test.com"],
            ),
        ]
        for channel, term, partners, selectable_emails, member_emails in cases:
            with self.subTest(channel=channel.name, term=term):
                result = self.env["res.partner"].search_for_channel_invite(
                    term, channel_id=channel.id, limit=2
                )
                self.assertEqual(result["partner_ids"], partners.ids)
                self.assertEqual(result["selectable_emails"], selectable_emails)
                self.assertCountEqual(result["member_emails"], member_emails)

    @users("employee")
    def test_06_invite_by_email_posts_user_notification(self):
        other_user = new_test_user(self.env, "other_user", groups="base.group_user")
        group_chat = self.env["discuss.channel"]._create_group(users_to=self.user_employee + other_user)
        group_chat.sudo()._add_members(guests=self.guest)
        previous_message = group_chat.message_post(
            body="Hello", message_type="comment", subtype_xmlid="mail.mt_comment",
        )
        with self.mock_mail_gateway(), self.mock_mail_app():
            group_chat.invite_by_email(["alfred@test.com"])
        last_message = group_chat._get_last_messages()
        self.assertEqual(last_message.message_type, "user_notification")
        # user notification is not visible to other members, last message ignores it,
        # even sudo-ed for share users
        for user, guest, su in [
            (other_user, self.env["mail.guest"], False),
            (self.user_public, self.guest, False),
            (self.user_public, self.guest, True),
        ]:
            with self.subTest(user=user.name, su=su):
                self.assertEqual(
                    group_chat.with_user(user).with_context(guest=guest).sudo(su)._get_last_messages(),
                    previous_message,
                )

    def test_07_invite_link_rotation_revokes_old_access(self):
        public_channel = self.env["discuss.channel"].create(
            {"name": "Rotation Test Channel", "group_public_id": False},
        )
        subchannel = public_channel._create_sub_channel(name="Subchannel")
        archived_subchannel = public_channel._create_sub_channel(name="Archived subchannel")
        archived_subchannel.active = False
        old_url = public_channel.invitation_url
        old_uuid = public_channel.uuid
        response = self.url_open(old_url)
        self.assertEqual(response.status_code, 200)
        old_subchannel_url = subchannel.invitation_url
        response = self.url_open(old_subchannel_url)
        self.assertEqual(response.status_code, 200)
        old_archived_subchannel_url = archived_subchannel.invitation_url
        response = self.url_open(old_archived_subchannel_url)
        self.assertEqual(response.status_code, 200)
        public_channel.action_reset_invitation_uuid()
        members = public_channel.channel_member_ids
        with self.assertRaises(JsonRpcException), mute_logger("odoo.http"):
            self._join_from_invitation(public_channel, "Alfred", None, invitation_token=old_uuid)
        self.assertEqual(public_channel.channel_member_ids, members)
        response = self.url_open(old_url)
        self.assertEqual(response.status_code, 404)
        response = self.url_open(old_subchannel_url)
        self.assertEqual(response.status_code, 404)
        response = self.url_open(old_archived_subchannel_url)
        self.assertEqual(response.status_code, 404)
        response = self.url_open(public_channel.invitation_url)
        self.assertEqual(response.status_code, 200)
        response = self.url_open(subchannel.invitation_url)
        self.assertEqual(response.status_code, 200)

    def test_08_invite_by_email_resent_while_invitation_is_pending(self):
        bob = new_test_user(self.env, "bob", groups="base.group_user", email="bob@test.com")
        group_chat = self.env["discuss.channel"].with_user(bob)._create_group(users_to=bob)
        with self.mock_mail_gateway():
            group_chat.invite_by_email(["alfred@test.com"])
            self.assertMailMail(
                self.env["res.partner"],
                status=None,
                email_to_all=["alfred@test.com"],
                author=bob.partner_id,
            )
        pending_member = group_chat.channel_member_ids.filtered(
            lambda member: member.guest_id.email == "alfred@test.com"
        )
        self.assertTrue(pending_member.invitation_sent_dt)
        # A pending address is still selectable, and flagged as already invited.
        result = self.env["res.partner"].search_for_channel_invite(
            "alfred@test.com", channel_id=group_chat.id
        )
        self.assertEqual(result["selectable_emails"], ["alfred@test.com"])
        self.assertTrue(result["emails_already_sent"])
        # Inviting again sends the link a second time, reusing the pending member.
        with self.mock_mail_gateway():
            group_chat.invite_by_email(["alfred@test.com"])
            self.assertMailMail(
                self.env["res.partner"],
                status=None,
                email_to_all=["alfred@test.com"],
                author=bob.partner_id,
            )
        self.assertEqual(
            group_chat.channel_member_ids.filtered(
                lambda member: member.guest_id.email == "alfred@test.com"
            ),
            pending_member,
        )
        # Once the invitation is accepted, the address is no longer invitable.
        email_token = hash_sign(self.env, "mail.invite_email", "alfred@test.com")
        self.url_open(f"{group_chat.invitation_url}?email_token={email_token}")
        self.assertTrue(pending_member.invitation_sent_dt)
        self._join_from_invitation(group_chat, "Alfred", email_token)
        self.assertFalse(pending_member.invitation_sent_dt)
        result = self.env["res.partner"].search_for_channel_invite(
            "alfred@test.com", channel_id=group_chat.id
        )
        self.assertFalse(result["selectable_emails"])
        with self.mock_mail_gateway():
            group_chat.invite_by_email(["alfred@test.com"])
            self.assertNoMail(self.env["res.partner"], email_to="alfred@test.com")

    def test_09_resend_invitation_from_the_member_list(self):
        bob = new_test_user(self.env, "bob", groups="base.group_user", email="bob@test.com")
        group_chat = self.env["discuss.channel"].with_user(bob)._create_group(users_to=bob)
        with self.mock_mail_gateway():
            group_chat.invite_by_email(["alfred@test.com"])
        pending_member = group_chat.channel_member_ids.filtered(
            lambda member: member.guest_id.email == "alfred@test.com"
        )
        self.assertTrue(pending_member.invitation_sent_dt)
        # Backdate the first invitation to tell both invitation dates apart.
        first_sent_dt = pending_member.invitation_sent_dt - timedelta(days=1)
        pending_member.sudo().invitation_sent_dt = first_sent_dt
        self.authenticate("bob", "bob")
        with self.mock_mail_gateway():
            self.make_jsonrpc_request(
                "/discuss/channel/member/resend_invitation", {"member_id": pending_member.id}
            )
            self.assertMailMail(
                self.env["res.partner"],
                status=None,
                email_to_all=["alfred@test.com"],
                author=bob.partner_id,
            )
        pending_member.invalidate_recordset(["invitation_sent_dt"])
        self.assertGreater(pending_member.invitation_sent_dt, first_sent_dt)
        # Members who already joined have no invitation left to resend.
        with self.assertRaises(JsonRpcException), self.mock_mail_gateway():
            self.make_jsonrpc_request(
                "/discuss/channel/member/resend_invitation",
                {"member_id": group_chat.self_member_id.id},
            )

    def test_10_inviting_a_portal_user_shows_them_once_as_pending(self):
        """A portal user is mailed the link and shown as a single pending member: a guest for
        their address on top of their own member would look like two different people."""
        bob = new_test_user(self.env, "bob", groups="base.group_user", email="bob@test.com")
        joel = new_test_user(
            self.env, "joel", groups="base.group_portal", email="joel@test.com", name="Joel Willis"
        )
        group_chat = self.env["discuss.channel"].with_user(bob)._create_group(users_to=bob)
        self.authenticate("bob", "bob")
        with self.mock_mail_gateway():
            self.make_jsonrpc_request(
                "/mail/store",
                {
                    "fetch_params": [
                        [
                            "/discuss/channel/add_members",
                            {"channel_id": group_chat.id, "user_ids": joel.ids},
                        ],
                    ],
                },
            )
            self.assertMailMail(
                self.env["res.partner"],
                status=None,
                email_to_all=["joel@test.com"],
                author=bob.partner_id,
            )
        group_chat.invalidate_recordset(["channel_member_ids"])
        self.assertEqual(
            group_chat.channel_member_ids.partner_id, bob.partner_id + joel.partner_id
        )
        self.assertFalse(group_chat.channel_member_ids.guest_id)
        # The invitation is tracked on Joel's own member, so it can be sent again from there.
        joel_member = group_chat.channel_member_ids.filtered(
            lambda member: member.partner_id == joel.partner_id
        )
        self.assertEqual(group_chat.channel_member_ids.filtered("invitation_sent_dt"), joel_member)
        # Joel is a member from the start: he stays pending until he shows up himself.
        self.url_open(
            f"{group_chat.invitation_url}?email_token={hash_sign(self.env, 'mail.invite_email', 'joel@test.com')}"
        )
        joel_member.invalidate_recordset(["invitation_sent_dt"])
        self.assertTrue(joel_member.invitation_sent_dt, "the link was opened by bob, not joel")
        self.authenticate("joel", "joel")
        self.make_jsonrpc_request(
            "/discuss/channel/mark_as_read",
            {"channel_id": group_chat.id, "last_message_id": group_chat.message_ids[:1].id},
        )
        joel_member.invalidate_recordset(["invitation_sent_dt"])
        self.assertFalse(joel_member.invitation_sent_dt)

    def test_11_only_members_can_send_the_invitation_link_again(self):
        bob = new_test_user(self.env, "bob", groups="base.group_user", email="bob@test.com")
        new_test_user(self.env, "john", groups="base.group_user", email="john@test.com")
        public_channel = self.env["discuss.channel"].create(
            {"name": "Public Channel", "group_public_id": False},
        )
        public_channel._add_members(users=bob)
        with self.mock_mail_gateway():
            public_channel.with_user(bob).invite_by_email(["alfred@test.com"])
        pending_member = public_channel.channel_member_ids.filtered(
            lambda member: member.guest_id.email == "alfred@test.com"
        )
        # John reaches the channel and its members, but did not join it.
        self.authenticate("john", "john")
        with (
            self.assertRaises(JsonRpcException, msg="odoo.exceptions.AccessError"),
            self.mock_mail_gateway(),
            mute_logger("odoo.http"),
        ):
            self.make_jsonrpc_request(
                "/discuss/channel/member/resend_invitation", {"member_id": pending_member.id}
            )
        with self.mock_mail_gateway():
            self.assertNoMail(self.env["res.partner"], email_to="alfred@test.com")

    def test_12_search_for_channel_invite_excludes_portal_users_unless_requested(self):
        bob = new_test_user(self.env, "bob", groups="base.group_user")
        name = f"Joel Willis {uuid4()}"  # the demo data has its own portal user "Joel Willis"
        joel = new_test_user(
            self.env, "joel", groups="base.group_portal", email="joel@test.com", name=name
        )
        group_chat = self.env["discuss.channel"].with_user(bob)._create_group(users_to=bob)
        result = self.env["res.partner"].search_for_channel_invite(name, channel_id=group_chat.id)
        self.assertFalse(result["partner_ids"])
        result = self.env["res.partner"].search_for_channel_invite(
            name, channel_id=group_chat.id, with_portal_users=True
        )
        self.assertEqual(result["partner_ids"], joel.partner_id.ids)

    def test_13_reset_invite_link_as_channel_owner_or_admin(self):
        owner, admin, member = (
            new_test_user(self.env, login, groups="base.group_user")
            for login in ("owner_user", "admin_user", "member_user")
        )
        channel = self.env["discuss.channel"].create({"name": "Reset link", "group_public_id": False})
        channel._add_members(users=owner | admin | member)
        member_by_partner = channel.channel_member_ids.grouped("partner_id")
        member_by_partner[owner.partner_id].channel_role = "owner"
        member_by_partner[admin.partner_id].channel_role = "admin"
        for user in owner | admin:
            old_uuid = channel.uuid
            channel.with_user(user).action_reset_invitation_uuid()
            self.assertNotEqual(channel.uuid, old_uuid)
        with self.assertRaisesRegex(AccessError, "Only channel owners or administrators"):
            channel.with_user(member).action_reset_invitation_uuid()

    def test_14_join_as_user_keeps_name_of_cookie_guest(self):
        bob = new_test_user(self.env, "bob", groups="base.group_user")
        guest = self.env["mail.guest"].create({"name": "Old Guest"})
        channel = self.env["discuss.channel"]._create_channel(name="Public Channel", group_id=None)
        self.authenticate("bob", "bob")
        cookies = {guest._cookie_name: f"{guest.id}{guest._cookie_separator}{guest.access_token}"}
        self._join_from_invitation(channel, "Bob", None, cookies=cookies)
        self.assertIn(bob.partner_id, channel.channel_member_ids.partner_id)
        self.assertEqual(guest.name, "Old Guest")

    def test_15_invite_by_email_queues_batches_at_the_send_limit(self):
        """As in mail.thread, a batch reaching mail.mail.force.send.limit is left to the mail
        queue instead of being sent right away, and the queue cron is triggered. Its guests are
        invited all the same."""
        bob = new_test_user(
            self.env, "bob", groups="base.group_user", email="bob@test.com"
        )
        group_chat = (
            self.env["discuss.channel"].with_user(bob)._create_group(users_to=bob)
        )
        self.env["ir.config_parameter"].sudo().set_int("mail.mail.force.send.limit", 3)
        with self.mock_mail_gateway():
            group_chat.invite_by_email(["a@test.com", "b@test.com", "c@test.com"])
        self.assertEqual(self._new_mails.mapped("state"), ["outgoing"] * 3)
        mail_cron = self.env.ref("mail.ir_cron_mail_scheduler_action")
        self.assertTrue(self.env["ir.cron.trigger"].search([("cron_id", "=", mail_cron.id)]))
        with self.mock_mail_gateway():
            group_chat.invite_by_email(["d@test.com", "e@test.com"])
        self.assertEqual(self._new_mails.mapped("state"), ["sent"] * 2)
        self.assertCountEqual(
            group_chat.channel_member_ids.guest_id.mapped("email"),
            ["a@test.com", "b@test.com", "c@test.com", "d@test.com", "e@test.com"],
        )

    def test_16_create_group_with_emails_fails_as_a_whole(self):
        """Creating a group from a chat with emails to invite is one request, so the group is
        not created when an invitation fails to be delivered."""
        bob = new_test_user(
            self.env, "bob", groups="base.group_user", email="bob@test.com"
        )
        groups_domain = [("channel_type", "=", "group"), ("create_uid", "=", bob.id)]
        self.authenticate("bob", "bob")

        def create_group(emails):
            self.make_jsonrpc_request(
                "/mail/store",
                {
                    "fetch_params": [
                        [
                            "/discuss/create_group",
                            {"users_to": bob.ids, "emails": emails},
                            1,
                        ],
                    ],
                },
            )

        with (
            self.assertRaises(JsonRpcException, msg="odoo.exceptions.UserError"),
            self.mock_mail_gateway(),
            self.mock_send_email_delivery_exception(["c@test.com"]),
            mute_logger("odoo.http", "odoo.addons.mail.models.mail_mail"),
        ):
            create_group(["a@test.com", "b@test.com", "c@test.com"])
        self.assertEqual(self.env["discuss.channel"].search_count(groups_domain), 0)
        with self.mock_mail_gateway():
            create_group(["a@test.com", "b@test.com"])
        group = self.env["discuss.channel"].search(groups_domain)
        self.assertCountEqual(
            group.channel_member_ids.guest_id.mapped("email"),
            ["a@test.com", "b@test.com"],
        )
