# Part of Odoo. See LICENSE file for full copyright and licensing details.

from markupsafe import Markup

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.addons.mail.tools.discuss import Store
from odoo.tests.common import HttpCase, JsonRpcException
from odoo.tools.misc import mute_logger


class TestDiscussMessageForward(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_alice = mail_new_test_user(cls.env, "alice", groups="base.group_user", name="Alice")
        cls.user_bob = mail_new_test_user(cls.env, "bob", groups="base.group_user", name="Bob")
        cls.user_carol = mail_new_test_user(cls.env, "carol", groups="base.group_user", name="Carol")

    def _forward(self, message, channel_ids=(), partner_ids=(), body=None):
        return self.make_jsonrpc_request(
            "/mail/store",
            {
                "fetch_params": [
                    [
                        "/discuss/message/forward",
                        {
                            "message_id": message.id,
                            "channel_ids": list(channel_ids),
                            "partner_ids": list(partner_ids),
                            "body": body,
                        },
                    ],
                ],
            },
        )

    def _fetch_messages(self, channel):
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/discuss/channel/messages", {"channel_id": channel.id}]]},
        )
        return {message["id"]: message for message in data["mail.message"]}

    def test_forward_to_channels_and_chats(self):
        """The copy of the message is posted by the forwarding user, after their optional message,
        with the content and attachments of the original message but not its author, and it does
        not follow later edits of the original message."""
        group = self.env["discuss.channel"]._create_group(users_to=self.user_alice | self.user_carol)
        attachment = self.env["ir.attachment"].create(
            {"name": "report.txt", "raw": b"Q4 report", "res_model": "discuss.channel", "res_id": group.id},
        )
        original = group.with_user(self.user_carol).message_post(
            attachment_ids=attachment.ids,
            body=Markup("<p>The report is ready</p>"),
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        channel = self.env["discuss.channel"]._create_channel(name="Sales", group_id=None)
        channel._add_members(users=self.user_alice)
        self.authenticate("alice", "alice")
        self._forward(
            original,
            channel_ids=[channel.id],
            partner_ids=[self.user_bob.partner_id.id],
            body="FYI <b>",
        )
        chat = self.env["discuss.channel"].search([
            ("channel_type", "=", "chat"),
            ("channel_member_ids.partner_id", "=", self.user_bob.partner_id.id),
            ("channel_member_ids.partner_id", "=", self.user_alice.partner_id.id),
        ])
        self.assertEqual(len(chat), 1)
        for target in channel | chat:
            optional, copy = target.message_ids.sorted("id")[-2:]
            self.assertEqual(str(optional.body), "<p>FYI &lt;b&gt;</p>")
            self.assertFalse(optional.is_forwarded)
            self.assertEqual(copy.author_id, self.user_alice.partner_id)
            self.assertEqual(str(copy.body), "<p>The report is ready</p>")
            self.assertEqual(copy.forwarded_from_id, original)
            self.assertTrue(copy.is_forwarded)
            self.assertEqual(copy.message_type, "comment")
            self.assertNotEqual(copy.attachment_ids, attachment)
            self.assertEqual(copy.attachment_ids.checksum, attachment.checksum)
            self.assertEqual(copy.attachment_ids.name, "report.txt")
            self.assertEqual(copy.attachment_ids.res_id, target.id)
        group._message_update_content(original, body=Markup("<p>The report is outdated</p>"))
        self.assertEqual(str(copy.body), "<p>The report is ready</p>")
        original.unlink()
        self.assertFalse(copy.forwarded_from_id)
        self.assertTrue(copy.is_forwarded)

    def test_recent_conversations(self):
        """The most recent conversations the user shows, for those Discuss did not load yet."""
        self.env["discuss.channel.member"].search(
            [("partner_id", "=", self.user_alice.partner_id.id)],
        ).unlink()
        sales, support, archive = self.env["discuss.channel"].create([
            {"name": "Sales", "last_interest_dt": "2026-01-03 10:00:00"},
            {"name": "Support", "last_interest_dt": "2026-01-02 10:00:00"},
            {"name": "Archive", "last_interest_dt": "2026-01-04 10:00:00"},
        ])
        (sales | support | archive)._add_members(users=self.user_alice)
        chat = self.env["discuss.channel"].with_user(self.user_alice)._get_or_create_chat(
            partners_to=self.user_bob.partner_id.ids,
        )
        chat.sudo().last_interest_dt = "2026-01-01 10:00:00"
        archive.channel_member_ids.filtered(
            lambda member: member.partner_id == self.user_alice.partner_id,
        ).write({"last_interest_dt": "2026-01-04 10:00:00", "unpin_dt": "2026-01-05 10:00:00"})
        self.authenticate("alice", "alice")
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/discuss/message/forward/recent_conversations", {"limit": 2}, 1]]},
        )
        self.assertEqual(data["DataResponse"][0]["channels"], [sales.id, support.id])

    def test_forward_without_optional_message(self):
        channel = self.env["discuss.channel"]._create_channel(name="Sales", group_id=None)
        channel._add_members(users=self.user_alice)
        original = channel.with_user(self.user_bob).message_post(
            body=Markup("<p>Hello</p>"), message_type="comment", subtype_xmlid="mail.mt_comment",
        )
        target = self.env["discuss.channel"]._create_channel(name="Support", group_id=None)
        target._add_members(users=self.user_alice)
        previous_messages = target.message_ids
        self.authenticate("alice", "alice")
        self._forward(original, channel_ids=[target.id])
        new_messages = target.message_ids - previous_messages
        self.assertEqual(len(new_messages), 1)
        self.assertTrue(new_messages.is_forwarded)

    def test_forward_to_channel_of_other_members_only(self):
        """Channels the user is not a member of are not forwarded to."""
        channel = self.env["discuss.channel"]._create_channel(name="Sales", group_id=None)
        channel._add_members(users=self.user_alice)
        original = channel.with_user(self.user_alice).message_post(
            body=Markup("<p>Hello</p>"), message_type="comment", subtype_xmlid="mail.mt_comment",
        )
        other = self.env["discuss.channel"]._create_channel(name="Support", group_id=None)
        other._add_members(users=self.user_bob)
        self.authenticate("alice", "alice")
        self._forward(original, channel_ids=[other.id])
        self.assertFalse(other.message_ids.filtered("is_forwarded"))
        self.assertNotIn(self.user_alice.partner_id, other.channel_member_ids.partner_id)

    @mute_logger("odoo.http")
    def test_forward_record_message(self):
        """Only channel messages are forwarded to conversations: the messages of records are
        forwarded by email, from their chatter."""
        partner = self.env["res.partner"].create({"name": "Deco Addict"})
        attachment = self.env["ir.attachment"].create(
            {"name": "quote.txt", "raw": b"Quote", "res_model": "res.partner", "res_id": partner.id},
        )
        original = partner.message_post(
            attachment_ids=attachment.ids,
            body=Markup("<p>Here is our quote</p>"),
            message_type="email",
            subtype_xmlid="mail.mt_comment",
        )
        channel = self.env["discuss.channel"]._create_channel(name="Sales", group_id=None)
        channel._add_members(users=self.user_alice)
        self.assertTrue(original.with_user(self.user_alice).has_access("read"))
        self.authenticate("alice", "alice")
        with self.assertRaises(JsonRpcException, msg="werkzeug.exceptions.NotFound"):
            self._forward(original, channel_ids=[channel.id])
        self.assertFalse(self.env["mail.message"].search([("forwarded_from_id", "=", original.id)]))

    @mute_logger("odoo.http")
    def test_forward_limit(self):
        channel = self.env["discuss.channel"]._create_channel(name="Sales", group_id=None)
        channel._add_members(users=self.user_alice)
        original = channel.with_user(self.user_alice).message_post(
            body=Markup("<p>Hello</p>"), message_type="comment", subtype_xmlid="mail.mt_comment",
        )
        partners = self.env["res.partner"]
        for index in range(6):
            partners += mail_new_test_user(
                self.env, f"forward_limit_{index}", groups="base.group_user",
            ).partner_id
        self.authenticate("alice", "alice")
        with self.assertRaises(JsonRpcException, msg="odoo.exceptions.UserError"):
            self._forward(original, partner_ids=partners.ids)
        self.assertFalse(self.env["discuss.channel"].search([
            ("channel_type", "=", "chat"),
            ("channel_member_ids.partner_id", "in", partners.ids),
        ]))
        self._forward(original, partner_ids=partners[:5].ids)
        self.assertEqual(
            len(self.env["mail.message"].search([("forwarded_from_id", "=", original.id)])), 5,
        )

    @mute_logger("odoo.http")
    def test_forward_readonly_channel(self):
        channel = self.env["discuss.channel"]._create_channel(name="Sales", group_id=None)
        channel._add_members(users=self.user_alice)
        original = channel.with_user(self.user_alice).message_post(
            body=Markup("<p>Hello</p>"), message_type="comment", subtype_xmlid="mail.mt_comment",
        )
        announcements = self.env["discuss.channel"]._create_channel(
            name="Announcements", group_id=None, is_readonly=True,
        )
        announcements._add_members(users=self.user_alice)
        self.authenticate("alice", "alice")
        with self.assertRaises(JsonRpcException, msg="odoo.exceptions.UserError"):
            self._forward(original, channel_ids=[announcements.id])
        self.assertFalse(announcements.message_ids.filtered("is_forwarded"))

    def test_forwarded_from_link_only_for_readers_of_original(self):
        """The link to the original message is only given to those who can read it: the members
        of a channel only get its id when the forwarded message is posted, and fetch it then."""
        group = self.env["discuss.channel"]._create_group(users_to=self.user_alice | self.user_carol)
        original = group.with_user(self.user_carol).message_post(
            body=Markup("<p>Secret plans</p>"), message_type="comment", subtype_xmlid="mail.mt_comment",
        )
        channel = self.env["discuss.channel"]._create_channel(name="Sales", group_id=None)
        channel._add_members(users=self.user_alice | self.user_bob | self.user_carol)
        self.env.invalidate_all()
        copy = original.with_user(self.user_alice)._forward(channel, self.env["res.partner"])
        self.assertEqual(copy.author_id, self.user_alice.partner_id)
        self.assertEqual(
            Store(bus_channel=channel).add(copy, "_store_message_fields")._build_result()[
                "mail.message"
            ][0]["forwarded_from_id"],
            original.id,
        )
        self.authenticate("bob", "bob")
        copy_data = self._fetch_messages(channel)[copy.id]
        self.assertTrue(copy_data["is_forwarded"])
        self.assertNotIn("forwarded_from_id", copy_data)
        self.assertNotIn("Carol", str(copy_data))
        data = self.make_jsonrpc_request(
            "/mail/store", {"fetch_params": [["mail.message", {"ids": [original.id]}]]},
        )
        self.assertFalse(data.get("mail.message"))
        self.authenticate("carol", "carol")
        messages = self._fetch_messages(channel)
        self.assertTrue(messages[copy.id]["is_forwarded"])
        self.assertEqual(messages[copy.id]["forwarded_from_id"], original.id)
        self.assertEqual(messages[original.id]["model"], "discuss.channel")
        self.assertEqual(messages[original.id]["res_id"], group.id)
        self.assertNotIn("body", messages[original.id])
