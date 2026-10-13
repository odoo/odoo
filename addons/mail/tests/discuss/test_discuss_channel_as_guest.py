# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import re

from lxml import html

from odoo import release
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.tests.common import JsonRpcException, tagged
from odoo.tools import mute_logger
from odoo.addons.base.tests.common import HttpCaseWithUserPortal


@tagged("is_tour")
class TestMailPublicPage(HttpCaseWithUserPortal):
    """Checks that the invite page redirects to the channel and that all
    modules load correctly on the welcome and channel page when authenticated as various users"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        portal_user = mail_new_test_user(
            cls.env,
            name='Portal Bowser',
            login='portal_bowser',
            email='portal_bowser@example.com',
            groups='base.group_portal',
        )
        internal_user = mail_new_test_user(
            cls.env,
            name='Internal Luigi',
            login='internal_luigi',
            email='internal_luigi@example.com',
            groups='base.group_user',
        )
        guest = cls.env['mail.guest'].create({'name': 'Guest Mario'})

        cls.channel = cls.env['discuss.channel']._create_channel(group_id=None, name='Test channel')
        cls.channel._add_members(users=portal_user + cls.user_portal)
        cls.channel._add_members(users=internal_user)
        cls.channel._add_members(guests=guest)
        internal_member = cls.channel.channel_member_ids.filtered(lambda m: internal_user.partner_id == m.partner_id)
        internal_member._rtc_join_call()

        cls.channel.message_post(
            body="Hello @Internal Luigi",
            message_type="comment",
            partner_ids=[internal_user.partner_id.id],
            subtype_xmlid="mail.mt_comment",
        )
        cls.group = cls.env['discuss.channel']._create_group(
            users_to=internal_user + portal_user + cls.user_portal, name="Test group",
        )
        cls.group._add_members(guests=guest)
        cls.tour = "discuss_channel_public_tour.js"

    def _open_channel_page_as_user(self, login):
        user = self.env["res.users"].search([("login", "=", login)])
        url = (
            f"/discuss/channel/{self.channel.id}"
            if user._is_internal()
            else self.channel.invitation_url
        )
        self.start_tour(url, self.tour, login=login)
        # Update the body to a unique value to ensure the second run does not confuse the 2 messages.
        self.channel._get_last_messages().body = "a-very-unique-body-in-channel"
        # Second run of the tour as the first call has side effects, like creating user settings or adding members to
        # the channel, so we need to run it again to test different parts of the code.
        self.start_tour(url, self.tour, login=login)

    def _open_group_page_as_user(self, login):
        user = self.env["res.users"].search([("login", "=", login)])
        url = (
            f"/discuss/channel/{self.channel.id}?debug=tests"
            if user._is_internal()
            else self.group.invitation_url
        )
        self.start_tour(url, self.tour, login=login)
        # Update the body to a unique value to ensure the second run does not confuse the 2 messages.
        self.group._get_last_messages().body = "a-very-unique-body-in-group"
        # Second run of the tour as the first call has side effects, like creating user settings or adding members to
        # the channel, so we need to run it again to test different parts of the code.
        self.start_tour(url, self.tour, login=login)

    def test_discuss_channel_public_page_as_admin(self):
        self._open_channel_page_as_user('admin')

    def test_mail_group_public_page_as_admin(self):
        self._open_group_page_as_user('admin')

    def test_discuss_channel_public_page_as_guest(self):
        self.start_tour(self.channel.invitation_url, "discuss_channel_as_guest_tour.js")
        guest = self.env['mail.guest'].search([('channel_ids', 'in', self.channel.id)], limit=1, order='id desc')
        self.assertEqual(guest.name, "Guest Luigi")
        self.start_tour(self.channel.invitation_url, self.tour, cookies={guest._cookie_name: guest._format_auth_cookie()})

    def test_discuss_channel_public_page_call_public(self):
        self.channel.default_display_mode = 'video_full_screen'
        self.start_tour(self.channel.invitation_url, "discuss_channel_call_public_tour.js")

    def test_discuss_channel_public_page_self_menu_as_portal(self):
        # Portal users only have the color scheme in the menu, which only enterprise has.
        self.patch(release, "version_info", release.version_info[:5] + ("e",))
        self.start_tour(
            self.channel.invitation_url,
            "discuss_public_self_menu_portal_tour.js",
            login="portal_bowser",
        )

    def test_discuss_channel_public_page_without_self_menu_as_portal(self):
        # Community, where portal users have nothing to change in the menu.
        self.patch(release, "version_info", release.version_info[:5] + ("",))
        self.start_tour(
            self.channel.invitation_url,
            "discuss_public_self_menu_portal_without_menu_tour",
            login="portal_bowser",
        )

    def test_discuss_channel_public_page_self_menu_as_guest_mobile(self):
        self.browser_size = "375x667"
        self.touch_enabled = True
        guest = self.channel.channel_member_ids.guest_id
        self.start_tour(
            self.channel.invitation_url,
            "discuss_public_self_menu_mobile_tour.js",
            cookies={guest._cookie_name: guest._format_auth_cookie()},
        )
        self.assertEqual(guest.name, "Guest Luigi")

    def test_mail_group_public_page_as_guest(self):
        self.start_tour(self.group.invitation_url, "discuss_channel_as_guest_tour.js")
        guest = self.env['mail.guest'].search([('channel_ids', 'in', self.channel.id)], limit=1, order='id desc')
        self.start_tour(self.group.invitation_url, self.tour, cookies={guest._cookie_name: guest._format_auth_cookie()})

    def test_mail_group_public_page_inviter(self):
        inviter = mail_new_test_user(
            self.env,
            name='Inviter Peach',
            login='inviter_peach',
            email='inviter_peach@example.com',
            groups='base.group_user',
        )
        internal_user = self.env['res.users'].search([('login', '=', 'internal_luigi')])
        # The creator joins last, so they are not among the first members naming the group.
        attendees = self.env.ref('base.user_admin') + internal_user + self.user_portal
        group = self.env['discuss.channel'].with_user(inviter)._create_group(users_to=attendees)
        self.start_tour(group.invitation_url, "discuss_channel_welcome_page_inviter_tour.js")

    def test_mail_group_public_page_no_inviter(self):
        public_user = self.env.ref('base.public_user')
        internal_user = self.env['res.users'].search([('login', '=', 'internal_luigi')])
        group = self.env['discuss.channel'].with_user(public_user).sudo()._create_group(users_to=internal_user)
        self.start_tour(group.invitation_url, "discuss_channel_welcome_page_no_inviter_tour.js")

    def test_discuss_channel_public_page_as_internal(self):
        self._open_channel_page_as_user("internal_luigi")

    def test_mail_group_public_page_as_internal(self):
        self._open_group_page_as_user("internal_luigi")

    def test_discuss_channel_public_page_as_portal(self):
        self._open_channel_page_as_user('portal')

    def test_mail_group_public_page_as_portal(self):
        self._open_group_page_as_user('portal')

    def test_discuss_channel_join_as_portal_non_member(self):
        peach = mail_new_test_user(self.env, "portal_peach", groups="base.group_portal")
        self.start_tour(
            self.channel.invitation_url,
            "discuss_channel_as_guest_tour.js",
            login=peach.login,
        )
        self.assertIn(peach.partner_id, self.channel.channel_member_ids.partner_id)

    def test_discuss_channel_join_as_internal_non_member(self):
        daisy = mail_new_test_user(self.env, "internal_daisy", groups="base.group_user")
        self.start_tour(
            self.channel.invitation_url,
            "discuss_channel_as_guest_tour.js",
            login=daisy.login,
        )
        self.assertIn(daisy.partner_id, self.channel.channel_member_ids.partner_id)

    def test_chat_from_token_as_guest(self):
        self.env['ir.config_parameter'].set_bool('mail.chat_from_token', True)
        self.url_open('/chat/xyz')
        channel = self.env['discuss.channel'].search([('uuid', '=', 'xyz')])
        self.assertEqual(len(channel), 1)

    def test_channel_invitation_from_token(self):
        public_channel = self.env["discuss.channel"]._create_channel(name="Public Channel", group_id=None)
        internal_channel = self.env["discuss.channel"]._create_channel(name="Internal Channel", group_id=self.env.ref("base.group_user").id)

        public_response = self.url_open(public_channel.invitation_url)
        self.assertEqual(public_response.status_code, 200)

        internal_response = self.url_open(internal_channel.invitation_url)
        self.assertEqual(internal_response.status_code, 404)
        with self.assertRaisesRegex(JsonRpcException, "NotFound"), mute_logger("odoo.http"):
            self.make_jsonrpc_request(
                "/mail/store",
                {
                    "fetch_params": [
                        [
                            "/discuss/channel/join_from_invitation",
                            {
                                "channel_id": internal_channel.id,
                                "guest_name": "Alfred",
                                "invitation_token": internal_channel.uuid,
                            },
                        ],
                    ],
                },
            )
        self.assertFalse(internal_channel.channel_member_ids.guest_id)

    def test_invitation_link_does_not_join_before_welcome_page(self):
        channel = self.env["discuss.channel"]._create_group(
            name="Group 1",
            users_to=self.env.ref("base.user_admin"),
        )
        guest_count = self.env["mail.guest"].search_count([])
        members = channel.channel_member_ids
        message = channel._get_last_messages()
        response = self.url_open(channel.invitation_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.env["mail.guest"].search_count([]), guest_count)
        self.assertEqual(channel.channel_member_ids, members)
        self.assertEqual(channel._get_last_messages(), message)

        def join(guest_name):
            self.make_jsonrpc_request(
                "/mail/store",
                {
                    "fetch_params": [
                        [
                            "/discuss/channel/join_from_invitation",
                            {
                                "channel_id": channel.id,
                                "guest_name": guest_name,
                                "invitation_token": channel.uuid,
                            },
                        ],
                    ],
                },
            )

        with self.assertRaises(JsonRpcException), mute_logger("odoo.http"):
            join("  ")
        self.assertEqual(self.env["mail.guest"].search_count([]), guest_count)
        join("Alfred")
        self.assertEqual(self.env["mail.guest"].search_count([]), guest_count + 1)
        self.assertEqual((channel.channel_member_ids - members).guest_id.name, "Alfred")
        self.assertIn('data-oe-type="channel-joined"', channel._get_last_messages().body)

    def test_welcome_page_sends_only_what_it_shows(self):
        bob = mail_new_test_user(self.env, "bob", groups="base.group_user")
        self.group._add_members(users=bob)
        members = self.group.channel_member_ids.sorted("id")
        self.assertEqual(len(members), 6)
        members[-1]._rtc_join_call()
        response = self.url_open(self.group.invitation_url)
        script = html.fromstring(response.content).xpath("//script[contains(text(), 'discuss_data')]")[0]
        store = json.loads(re.search(r"discuss_data: (.*)\n", script.text).group(1))
        self.assertNotIn("discuss.channel.rtc.session", store)
        self.assertEqual([m["id"] for m in store["discuss.channel.member"]], members[:3].ids)
        self.assertNotIn("last_seen_dt", store["discuss.channel.member"][0])
        self.assertTrue(store["res.partner"])
        self.assertFalse([partner for partner in store["res.partner"] if "mention_token" in partner])
        self.assertEqual(store["discuss.channel"][0]["member_count"], 6)

    def test_sidebar_in_public_page(self):
        guest = self.env['mail.guest'].create({'name': 'Guest'})
        channel_1 = self.env["discuss.channel"]._create_channel(name="Channel 1", group_id=None)
        channel_2 = self.env["discuss.channel"]._create_channel(name="Channel 2", group_id=None)
        channel_1._add_members(guests=guest)
        channel_2._add_members(guests=guest)
        self.start_tour(f"/discuss/channel/{channel_1.id}", "sidebar_in_public_page_tour", cookies={guest._cookie_name: guest._format_auth_cookie()})

    def test_public_page_as_non_member(self):
        guest = self.env["mail.guest"].create({"name": "Guest"})
        channel_1 = self.env["discuss.channel"]._create_channel(name="Channel 1", group_id=None)
        channel_2 = self.env["discuss.channel"]._create_channel(name="Channel 2", group_id=None)
        channel_1._add_members(guests=guest)
        self.start_tour(
            f"/discuss/channel/{channel_2.id}",
            "public_page_as_non_member_tour",
            cookies={guest._cookie_name: guest._format_auth_cookie()},
        )
        self.assertIn(guest, channel_2.channel_member_ids.guest_id)

    def test_public_page_as_anonymous(self):
        channel = self.env["discuss.channel"]._create_channel(name="Channel 1", group_id=None)
        self.start_tour(f"/discuss/channel/{channel.id}", "public_page_as_anonymous_tour")

    def test_invitation_link_as_internal_user(self):
        bob = mail_new_test_user(self.env, "bob", groups="base.group_user")
        self.authenticate(bob.login, bob.login)
        channel = self.env["discuss.channel"]._create_channel(name="Channel 1", group_id=None)
        response = self.url_open(channel.invitation_url)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("/odoo/action-mail.action_discuss", response.url)
        self.assertNotIn(bob.partner_id, channel.channel_member_ids.partner_id)
        group = self.env["discuss.channel"]._create_group(name="Group 1", users_to=bob)
        response = self.url_open(group.invitation_url)
        self.assertIn(f"/odoo/action-mail.action_discuss?active_id={group.id}", response.url)
