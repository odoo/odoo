from odoo.addons.mail.tests.common_controllers import MailControllerBinaryCommon
from odoo.tests import tagged


@tagged("mail_controller")
class TestDiscussBinaryController(MailControllerBinaryCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.private_channel = cls.env["discuss.channel"].create(
            {"name": "Private Channel", "channel_type": "group"}
        )
        cls.public_channel = cls.env["discuss.channel"]._create_channel(
            name="Public Channel", group_id=None
        )
        cls.users = (
            cls.user_public + cls.user_portal + cls.user_employee + cls.user_admin
        )

    def _assert_only_internal_users_open_avatar(self, record):
        self._execute_subtests(
            record,
            (
                (self.user_public, False),
                (self.guest, False),
                (self.user_portal, False),
                (self.user_employee, True),
                (self.user_admin, True),
            ),
        )

    def test_open_guest_avatar(self):
        """Test access to open the avatar of a guest.
        There is no common channel or any interaction from the guest."""
        self._assert_only_internal_users_open_avatar(self.guest_2)

    def test_01_guest_avatar_private_channel(self):
        """Test access to open the avatar:
        - target type: guest
        - channel type: group
        - target joins the channel: True
        - other users join the channel: True
        - target sends a message: False"""
        self.private_channel._add_members(users=self.users, guests=self.guest | self.guest_2)
        self._assert_only_internal_users_open_avatar(self.guest_2)

    def test_01_partner_avatar_private_channel(self):
        """Test access to open the avatar:
        - target type: partner
        - channel type: group
        - target joins the channel: True
        - other users join the channel: True
        - target sends a message: False"""
        self.private_channel._add_members(
            users=self.users | self.user_employee_nopartner, guests=self.guest
        )
        self._assert_only_internal_users_open_avatar(self.user_employee_nopartner.partner_id)

    def test_02_guest_avatar_private_channel(self):
        """Test access to open the avatar:
        - target type: guest
        - channel type: group
        - target joins the channel: True
        - other users join the channel: True
        - target sends a message: True"""
        self.private_channel._add_members(users=self.users, guests=self.guest | self.guest_2)
        self._post_message(self.private_channel, self.guest_2)
        self._assert_only_internal_users_open_avatar(self.guest_2)

    def test_02_partner_avatar_private_channel(self):
        """Test access to open the avatar:
        - target type: partner
        - channel type: group
        - target joins the channel: True
        - other users join the channel: True
        - target sends a message: True"""
        self.private_channel._add_members(
            users=self.users | self.user_employee_nopartner, guests=self.guest
        )
        self._post_message(self.private_channel, self.user_employee_nopartner)
        self._assert_only_internal_users_open_avatar(self.user_employee_nopartner.partner_id)

    def test_03_guest_avatar_private_channel(self):
        """Test access to open the avatar:
        - target type: guest
        - channel type: group
        - target joins the channel: True
        - other users join the channel: True
        - target sends a message: False
        - target leaves the channel: True"""
        self.private_channel._add_members(users=self.users, guests=self.guest | self.guest_2)
        self.env["discuss.channel.member"].search(
            [("guest_id", "=", self.guest_2.id), ("channel_id", "=", self.private_channel.id)]
        ).unlink()
        self._assert_only_internal_users_open_avatar(self.guest_2)

    def test_03_partner_avatar_private_channel(self):
        """Test access to open the avatar:
        - target type: partner
        - channel type: group
        - target joins the channel: True
        - other users join the channel: True
        - target sends a message: False
        - target leaves the channel: True"""
        self.private_channel._add_members(
            users=self.users | self.user_employee_nopartner, guests=self.guest
        )
        self.env["discuss.channel.member"].search(
            [
                ("partner_id", "=", self.user_employee_nopartner.partner_id.id),
                ("channel_id", "=", self.private_channel.id),
            ]
        ).unlink()
        self._assert_only_internal_users_open_avatar(self.user_employee_nopartner.partner_id)

    def test_04_guest_avatar_private_channel(self):
        """Test access to open the avatar:
        - target type: guest
        - channel type: group
        - target joins the channel: True
        - other users join the channel: True
        - target sends a message: True
        - target leaves the channel: True"""
        self.private_channel._add_members(users=self.users, guests=self.guest | self.guest_2)
        self._post_message(self.private_channel, self.guest_2)
        self.env["discuss.channel.member"].search(
            [("guest_id", "=", self.guest_2.id), ("channel_id", "=", self.private_channel.id)]
        ).unlink()
        self._assert_only_internal_users_open_avatar(self.guest_2)

    def test_04_partner_avatar_private_channel(self):
        """Test access to open the avatar:
        - target type: partner
        - channel type: group
        - target joins the channel: True
        - other users join the channel: True
        - target sends a message: True
        - target leaves the channel: True"""
        self.private_channel._add_members(
            users=self.users | self.user_employee_nopartner, guests=self.guest
        )
        self._post_message(self.private_channel, self.user_employee_nopartner)
        self.env["discuss.channel.member"].search(
            [
                ("partner_id", "=", self.user_employee_nopartner.partner_id.id),
                ("channel_id", "=", self.private_channel.id),
            ]
        ).unlink()
        self._assert_only_internal_users_open_avatar(self.user_employee_nopartner.partner_id)

    def test_05_guest_avatar_private_channel(self):
        """Test access to open the avatar:
        - target type: guest
        - channel type: group
        - target joins the channel: False
        - other users join the channel: False
        - target sends a message: True"""
        self.private_channel.with_user(self.user_public).with_context(
            guest=self.guest_2
        ).sudo().message_post(body="Test", subtype_xmlid="mail.mt_comment", message_type="comment")
        self._assert_only_internal_users_open_avatar(self.guest_2)

    def test_05_partner_avatar_private_channel(self):
        """Test access to open the avatar:
        - target type: partner
        - channel type: group
        - target joins the channel: False
        - other users join the channel: False
        - target sends a message: True"""
        self.private_channel.message_post(
            body="Test",
            subtype_xmlid="mail.mt_comment",
            message_type="comment",
            author_id=self.user_employee_nopartner.partner_id.id,
        )
        self._assert_only_internal_users_open_avatar(self.user_employee_nopartner.partner_id)

    def test_01_guest_avatar_public_channel(self):
        """Test access to open the avatar:
        - target type: guest
        - channel type: public
        - target joins the channel: False
        - other users join the channel: False
        - target sends a message: True"""
        self.public_channel.with_user(self.user_public).with_context(
            guest=self.guest_2
        ).sudo().message_post(body="Test", subtype_xmlid="mail.mt_comment", message_type="comment")
        self._assert_only_internal_users_open_avatar(self.guest_2)

    def test_01_partner_avatar_public_channel(self):
        """Test access to open the avatar:
        - target type: partner
        - channel type: public
        - target joins the channel: False
        - other users join the channel: False
        - target sends a message: True"""
        self._post_message(self.public_channel, self.user_employee_nopartner)
        self._assert_only_internal_users_open_avatar(self.user_employee_nopartner.partner_id)

    def test_02_guest_avatar_public_channel(self):
        """Test access to open the avatar:
        - target type: guest
        - channel type: public
        - target joins the channel: True
        - other users join the channel: False
        - target sends a message: False
        - target leaves the channel: True"""
        target_member = self.public_channel._add_members(guests=self.guest_2)
        target_member.unlink()
        self._assert_only_internal_users_open_avatar(self.guest_2)

    def test_02_partner_avatar_public_channel(self):
        """Test access to open the avatar:
        - target type: partner
        - channel type: public
        - target joins the channel: True
        - other users join the channel: False
        - target sends a message: False
        - target leaves the channel: True"""
        target_member = self.public_channel._add_members(users=self.user_employee_nopartner)
        target_member.unlink()
        self._assert_only_internal_users_open_avatar(self.user_employee_nopartner.partner_id)

    def test_03_guest_avatar_public_channel(self):
        """Test access to open the avatar:
        - target type: guest
        - channel type: public
        - target joins the channel: True
        - other users join the channel: False
        - target sends a message: True
        - target leaves the channel: True"""
        target_member = self.public_channel._add_members(guests=self.guest_2)
        self._post_message(self.public_channel, self.guest_2)
        target_member.unlink()
        self._assert_only_internal_users_open_avatar(self.guest_2)

    def test_03_partner_avatar_public_channel(self):
        """Test access to open the avatar:
        - target type: partner
        - channel type: public
        - target joins the channel: True
        - other users join the channel: False
        - target sends a message: True
        - target leaves the channel: True"""
        target_member = self.public_channel._add_members(users=self.user_employee_nopartner)
        self._post_message(self.public_channel, self.user_employee_nopartner)
        target_member.unlink()
        self._assert_only_internal_users_open_avatar(self.user_employee_nopartner.partner_id)
