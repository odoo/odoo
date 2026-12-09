from odoo.addons.mail.tests.common_controllers import MailControllerUpdateCommon
from odoo.tests import tagged


@tagged("mail_controller")
class TestDiscussMessageUpdateController(MailControllerUpdateCommon):

    def test_message_update_guest_as_owner(self):
        """Test only admin user and message author (guest or portal member) can
        update the message content in a channel."""
        channel = self.env["discuss.channel"].create(
            {"group_public_id": None, "name": "public channel"}
        )
        channel._add_members(guests=self.guest, users=self.user_portal | self.user_employee)
        # sudo: discuss.channel: posting a message as guest in a test is acceptable
        message_guest = (
            channel.with_user(self.user_public)
            .with_context(guest=self.guest)
            .sudo()
            .message_post(body=self.message_body, message_type="comment", subtype_xmlid="mail.mt_comment")
        )
        # sudo: discuss.channel: posting a message as portal in a test is acceptable
        message_portal = (
            channel.with_user(self.user_portal)
            .sudo()
            .message_post(body=self.message_body, message_type="comment", subtype_xmlid="mail.mt_comment")
        )
        for message, subtests in (
            (message_guest, (
                (self.guest, True),
                (self.user_admin, True),
                (self.user_employee, False),
                (self.user_portal, False),
                (self.user_public, False),
            )),
            (message_portal, (
                (self.guest, False),
                (self.user_admin, True),
                (self.user_employee, False),
                (self.user_portal, True),
                (self.user_public, False),
            )),
        ):
            self._execute_subtests(message, subtests)

    def test_message_update_public_channel(self):
        """Test only admin user can update the message content of other authors in a channel."""
        channel = self.env["discuss.channel"].create(
            {"group_public_id": None, "name": "public channel"}
        )
        message = channel.message_post(
            body=self.message_body,
            message_type="comment",
        )
        self._execute_subtests(
            message,
            (
                (self.guest, False),
                (self.user_admin, True),
                (self.user_employee, False),
                (self.user_portal, False),
                (self.user_public, False),
            ),
        )
