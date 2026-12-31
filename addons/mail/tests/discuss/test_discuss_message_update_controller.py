from odoo.addons.mail.tests.common_controllers import MailControllerUpdateCommon
from odoo.tests import tagged


@tagged("mail_controller")
class TestDiscussMessageUpdateController(MailControllerUpdateCommon):

    def test_message_update_guest_as_owner(self):
        """Test only the message author can update the message content in a channel,
        administrators can only delete it."""
        channel = self.env["discuss.channel"].create(
            {"group_public_id": None, "name": "public channel"}
        )
        channel._add_members(guests=self.guest)
        # sudo: discuss.channel: posting a message as guest in a test is acceptable
        message = (
            channel.with_user(self.user_public)
            .with_context(guest=self.guest)
            .sudo()
            .message_post(body=self.message_body, message_type="comment")
        )
        self._execute_subtests(
            message,
            (
                (self.guest, True),
                (self.user_admin, False),
                (self.user_employee, False),
                (self.user_portal, False),
                (self.user_public, False),
            ),
        )
        self._execute_subtests_delete_message(
            message,
            (
                (self.user_employee, False),
                (self.user_portal, False),
                (self.user_public, False),
                (self.user_admin, True),
            ),
        )
        # a message deleted by an administrator cannot be restored by its author
        self._execute_subtests(message, ((self.guest, False),))
        # deleting it again from a stale chatter shows it as deleted, keeping the name of the administrator
        self._update_content(message.id, "", {})
        self.assertIn(f'data-o-deleted-by="{self.user_admin.name}"', message.body)

    def test_message_update_public_channel(self):
        """Test nobody can update the message content of other authors in a channel,
        administrators can only delete it."""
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
                (self.user_admin, False),
                (self.user_employee, False),
                (self.user_portal, False),
                (self.user_public, False),
            ),
        )
        self._execute_subtests_delete_message(
            message,
            (
                (self.guest, False),
                (self.user_employee, False),
                (self.user_admin, True),
            ),
        )
