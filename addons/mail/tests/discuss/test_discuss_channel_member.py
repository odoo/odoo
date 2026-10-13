# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.mail.tests.common import MailCommon
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import new_test_user
from odoo.tools import file_open, mute_logger
from odoo.tools.convert import convert_xml_import


class TestDiscussChannelMember(MailCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.secret_group = cls.env['res.groups'].create({
            'name': 'Secret User Group',
        })
        cls.env['ir.model.data'].create({
            'name': 'secret_group',
            'module': 'mail',
            'model': cls.secret_group._name,
            'res_id': cls.secret_group.id,
        })
        cls.user_1 = new_test_user(
            cls.env, login="user_1", name="User 1", groups="base.group_user,mail.secret_group"
        )
        cls.user_2 = new_test_user(
            cls.env, login="user_2", name="User 2", groups="base.group_user,mail.secret_group"
        )
        cls.user_3 = new_test_user(
            cls.env, login="user_3", name="User 3", groups="base.group_user,mail.secret_group"
        )
        cls._create_portal_user()
        cls.group = cls.env["discuss.channel"].create({"name": "Group", "channel_type": "group"})
        cls.group.channel_member_ids.unlink()

    def test_cannot_change_member_immutable_fields(self):
        channel = self.env["discuss.channel"]._create_channel(group_id=None, name="General")
        bob = new_test_user(self.env, "bob", groups="base.group_user")
        another_channel = self.env["discuss.channel"]._create_channel(group_id=None, name="Another channel")
        another_partner = self.env["res.partner"].create({"name": "John"})
        guest = self.env["mail.guest"].create({"name": "Jane"})
        member = channel._add_members(users=bob)
        with self.assertRaises(AccessError):
            member.channel_id = another_channel
        with self.assertRaises(AccessError):
            member.partner_id = another_partner
        with self.assertRaises(AccessError):
            member.guest_id = guest

    def test_user_public_cannot_join_channel(self):
        channel = self.env["discuss.channel"]._create_channel(group_id=None, name="Public")
        public = new_test_user(self.env, "public_user", groups="base.group_public")
        with self.assertRaises(ValidationError):
            channel._add_members(users=public)

    # ------------------------------------------------------------
    # GROUP
    # ------------------------------------------------------------

    def test_group_subchannel_join(self):
        """Test join subchannel."""
        self.group._add_members(users=self.user_1 | self.user_2)
        group_subchannel = self.group.with_user(self.user_1)._create_sub_channel()
        group_subchannel.with_user(self.user_2)._add_members(users=self.user_2)
        self.assertEqual(group_subchannel.channel_member_ids.partner_id, (self.user_1 | self.user_2).partner_id)

    def test_group_portal_owner_or_admin_can_remove_member(self):
        """Portal users with owner/admin role can remove members even without write access on the channel."""
        self.group._add_members(users=self.user_portal | self.user_1 | self.user_2)
        portal_member = self.group.channel_member_ids.filtered(lambda m: m.partner_id == self.partner_portal)
        self.assertFalse(self.group.with_user(self.user_portal).has_access("write"))
        for role, user in (("owner", self.user_1), ("admin", self.user_2)):
            with self.subTest(role=role):
                portal_member.channel_role = role
                member = self.group.channel_member_ids.filtered(lambda m, user=user: m.partner_id == user.partner_id)
                member.with_user(self.user_portal).unlink()
                self.assertFalse(member.exists())
        self.assertEqual(self.group.channel_member_ids, portal_member)

    def test_group_portal_admin_cannot_remove_owner_or_admin(self):
        """Portal users with admin role cannot remove owner or admin members."""
        self.group._add_members(users=self.user_portal | self.user_1 | self.user_2)
        portal_member, member_1, member_2 = (
            self.group.channel_member_ids.filtered(lambda m, user=user: m.partner_id == user.partner_id)
            for user in (self.user_portal, self.user_1, self.user_2)
        )
        portal_member.channel_role = "admin"
        member_1.channel_role = "owner"
        member_2.channel_role = "admin"
        for member in member_1 | member_2:
            with self.subTest(channel_role=member.channel_role), self.assertRaises(AccessError):
                member.with_user(self.user_portal).unlink()
        self.assertEqual(self.group.channel_member_ids, portal_member | member_1 | member_2)

    # ------------------------------------------------------------
    # PUBLIC CHANNELS
    # ------------------------------------------------------------

    def test_channel_member_invite_with_guest(self):
        public_channel = self.env["discuss.channel"]._create_channel(group_id=None, name="Public")
        guest = self.env['mail.guest'].create({'name': 'Guest'})
        partner = self.env['res.partner'].create({
            'name': 'ToInvite',
            'active': True,
            'type': 'contact',
            'user_ids': self.user_1,
        })
        public_channel._add_members(guests=guest)
        data = self.env["res.partner"].search_for_channel_invite(
            partner.name,
            channel_id=public_channel.id,
        )["store_data"]._build_result()
        self.assertEqual(len(data["res.partner"]), 1)
        self.assertEqual(data["res.partner"][0]["id"], partner.id)

    # ------------------------------------------------------------
    # UNREAD COUNTER TESTS
    # ------------------------------------------------------------

    def test_unread_counter_with_message_post(self):
        channel_as_user_1 = self.env['discuss.channel'].with_user(self.user_1)._create_channel(group_id=None, name='Public channel')
        channel_as_user_1.with_user(self.user_1)._add_members(users=self.user_1)
        channel_as_user_1.with_user(self.user_1)._add_members(users=self.user_2)
        channel_1_rel_user_2 = self.env['discuss.channel.member'].search([
            ('channel_id', '=', channel_as_user_1.id),
            ('partner_id', '=', self.user_2.partner_id.id)
        ])
        self.assertEqual(channel_1_rel_user_2.message_unread_counter, 0, "should not have unread message initially as notification type is ignored")

        channel_as_user_1.message_post(body='Test', message_type='comment', subtype_xmlid='mail.mt_comment')
        channel_1_rel_user_2 = self.env['discuss.channel.member'].search([
            ('channel_id', '=', channel_as_user_1.id),
            ('partner_id', '=', self.user_2.partner_id.id)
        ])
        self.assertEqual(channel_1_rel_user_2.message_unread_counter, 1, "should have 1 unread message after someone else posted a message")

    def test_unread_counter_with_outdated_mark_as_read(self):
        channel = self.env["discuss.channel"].create({"name": "Channel"})
        member = channel.self_member_id
        message = channel.message_post(body="Test", message_type="comment")
        channel.message_post(body="Test 2", message_type="comment")
        member._mark_as_read(message.id)
        self.assertEqual(member.message_unread_counter, 0)

    def test_unread_counter_with_message_post_keeping_unread(self):
        channel = self.env["discuss.channel"].create({"name": "Channel"})
        channel._add_members(users=self.user_1)
        member = channel.with_user(self.user_1).self_member_id
        received = channel.message_post(body="Received", message_type="comment")
        channel_as_user_1 = channel.with_user(self.user_1)
        channel_as_user_1.with_context(mail_keep_unread=True).message_post(body="Late", message_type="comment")
        self.assertLessEqual(member.new_message_separator, received.id)
        self.assertLess(member.seen_message_id.id, received.id)
        self.assertEqual(member.message_unread_counter, 2)
        channel_as_user_1.message_post(body="Reply", message_type="comment")
        self.assertEqual(member.message_unread_counter, 0)

    def test_unread_counter_with_message_post_multi_channel(self):
        channel_1_as_user_1 = self.env['discuss.channel'].with_user(self.user_1)._create_channel(group_id=None, name='wololo channel')
        channel_2_as_user_2 = self.env['discuss.channel'].with_user(self.user_2)._create_channel(group_id=None, name='walala channel')
        channel_1_as_user_1._add_members(users=self.user_2)
        channel_2_as_user_2._add_members(users=self.user_1)
        channel_2_as_user_2._add_members(users=self.user_3)
        channel_1_as_user_1.message_post(body='Test', message_type='comment', subtype_xmlid='mail.mt_comment')
        channel_1_as_user_1.message_post(body='Test 2', message_type='comment', subtype_xmlid='mail.mt_comment')
        channel_2_as_user_2.message_post(body='Test', message_type='comment', subtype_xmlid='mail.mt_comment')
        members = self.env['discuss.channel.member'].search([('channel_id', 'in', (channel_1_as_user_1 + channel_2_as_user_2).ids)], order="id")
        self.assertEqual(members.mapped('message_unread_counter'), [
            0,  # channel 1 user 1: posted last message
            0,  # channel 2 user 2: posted last message
            2,  # channel 1 user 2: received 2 messages (from message post)
            1,  # channel 2 user 1: received 1 message (from message post)
            1,  # channel 2 user 3: received 1 message (from message post)
        ])
        self.assertEqual(
            self.env["discuss.channel.member"].search(
                [("id", "in", members.ids), ("is_unread", "=", True)],
            ),
            members[2:],
        )

    def test_new_member_lands_at_latest_message(self):
        channel = self.env['discuss.channel'].with_user(self.user_1)._create_channel(group_id=None, name='wololo channel')
        last_message_id = channel.message_ids[0].id
        new_members = channel.with_user(self.user_1)._add_members(users=self.user_2)
        self.assertEqual(new_members.new_message_separator, last_message_id + 1)

    def _update_discuss_channel_data(self):
        with file_open("mail/data/discuss_channel_data.xml", "rb") as xml_file:
            convert_xml_import(self.env, "mail", xml_file, {}, mode="update", noupdate=True)

    def test_data_update_after_admin_left_and_rejoined_channels(self):
        """Leaving a channel deletes the member record created by the data file
        (and its xmlid); joining again creates a new one. Updating the module
        must reuse it instead of creating the data member again (unique
        partner/channel)."""
        admin = self.env.ref("base.user_admin")
        for xmlid in ("mail.channel_all_employees", "mail.channel_admin"):
            channel = self.env.ref(xmlid)
            channel.with_user(admin).action_unfollow()
            channel._add_members(users=admin)
        self._update_discuss_channel_data()
        for channel_xmlid, member_xmlid in (
            ("mail.channel_all_employees", "mail.channel_member_general_channel_for_admin"),
            ("mail.channel_admin", "mail.channel_member_channel_admin_partner_admin"),
        ):
            members = self.env.ref(channel_xmlid).channel_member_ids.filtered(lambda m: m.partner_id == admin.partner_id)
            self.assertEqual(len(members), 1)
            self.assertEqual(self.env.ref(member_xmlid), members)

    @mute_logger("odoo.sql_db")
    def test_import_duplicate_member_still_fails(self):
        """Reusing members is only for module data: importing a member that
        already exists keeps failing instead of silently dropping values."""
        admin = self.env.ref("base.user_admin")
        channel = self.env.ref("mail.channel_all_employees")
        member = channel.channel_member_ids.filtered(lambda m: m.partner_id == admin.partner_id)
        self.assertEqual(len(member), 1)
        notifications = member.custom_notifications
        result = self.env["discuss.channel.member"].load(
            ["channel_id/.id", "partner_id/.id", "custom_notifications"],
            [[str(channel.id), str(admin.partner_id.id), "no_notif"]],
        )
        self.assertFalse(result["ids"])
        self.assertTrue(result["messages"])
        self.assertEqual(member.custom_notifications, notifications)

    def test_data_update_recreates_deleted_admin_member(self):
        """A data member deleted without joining again is still recreated, with
        its xmlid, when updating the module."""
        admin = self.env.ref("base.user_admin")
        channel = self.env.ref("mail.channel_all_employees")
        self.env.ref("mail.channel_member_general_channel_for_admin").unlink()
        self._update_discuss_channel_data()
        members = channel.channel_member_ids.filtered(lambda m: m.partner_id == admin.partner_id)
        self.assertEqual(len(members), 1)
        self.assertEqual(self.env.ref("mail.channel_member_general_channel_for_admin"), members)
