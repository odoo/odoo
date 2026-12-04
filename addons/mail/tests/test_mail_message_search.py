from odoo.tests import tagged, users

from odoo.addons.mail.tests.common import MailCommon


@tagged("mail_message")
class TestMailMessageSearch(MailCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.message_body_to_search_term = {
            '"hello world"': '"hello world"',
            "it's a test": "it's",
            "java`script": "java`script",
        }
        cls.channel = cls.env["discuss.channel"].create(
            {
                "name": "Test Search Channel",
                "channel_type": "channel",
            },
        )
        cls.created_messages = [
            cls.channel.message_post(body=body)
            for body in cls.message_body_to_search_term
        ]

    def test_message_search_matches_html_encoded_quotes(self):
        for message, search_term in zip(
            self.created_messages,
            self.message_body_to_search_term.values(),
        ):
            with self.subTest(search_term=search_term):
                result = self.env["mail.message"]._message_fetch(
                    domain=[],
                    thread=self.channel,
                    search_term=search_term,
                )
                self.assertIn(message, result["messages"])

    @users("employee")
    def test_message_search_matches_author_name(self):
        partner = self.env["res.partner"].create(
            {"name": "Zebulon Archived", "active": False},
        )
        partner_message, guest_message = self.env["mail.message"].create(
            [
                {
                    "author_id": partner.id,
                    "body": "Hello",
                    "message_type": "comment",
                    "model": "discuss.channel",
                    "res_id": self.channel.id,
                },
                {
                    "author_guest_id": self.guest.id,
                    "body": "Hello",
                    "message_type": "comment",
                    "model": "discuss.channel",
                    "res_id": self.channel.id,
                },
            ],
        )
        for search_term, message in (
            ("zebulon", partner_message),
            ("guest", guest_message),
        ):
            with self.subTest(search_term=search_term):
                result = self.env["mail.message"]._message_fetch(
                    domain=[],
                    thread=self.channel,
                    search_term=search_term,
                )
                self.assertEqual(result["messages"], message)
