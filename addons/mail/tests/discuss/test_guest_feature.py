# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from odoo.tests import tagged
from odoo.tools import mute_logger
from odoo.addons.bus.tests.common import WebsocketCase
from odoo.addons.mail.tests.common import MailCommon


@tagged("post_install", "-at_install")
class TestGuestFeature(WebsocketCase, MailCommon):
    def test_channel_seen_as_guest(self):
        guest = self.env["mail.guest"].create({"name": "Guest"})
        partner = self.env["res.partner"].create({"name": "John"})
        channel = self.env["discuss.channel"].channel_create(
            group_id=None, name="General"
        )
        channel.add_members(guest_ids=[guest.id], partner_ids=[partner.id])
        channel.message_post(
            body="Hello World!", message_type="comment", subtype_xmlid="mail.mt_comment"
        )
        guest_member = channel.channel_member_ids.filtered(
            lambda m: m.guest_id == guest
        )
        self.assertEqual(guest_member.seen_message_id, self.env["mail.message"])
        self.make_jsonrpc_request(
            "/discuss/channel/set_last_seen_message",
            {
                "channel_id": channel.id,
                "last_message_id": channel.message_ids[0].id,
            },
            headers={
                "Cookie": f"{guest._cookie_name}={guest._format_auth_cookie()};"
            },
        )
        self.assertEqual(guest_member.seen_message_id, channel.message_ids[0])

    @mute_logger("odoo.osv.expression")
    def test_load_attachments_as_guest(self):
        guest = self.env["mail.guest"].create({"name": "Guest"})
        channel = self.env["discuss.channel"].channel_create(group_id=None, name="General")
        channel.add_members(guest_ids=[guest.id])
        group = self.env["discuss.channel"].create({"name": "Group", "channel_type": "group"})
        attachments = self.env["ir.attachment"].create(
            [
                {"name": "a.txt", "res_id": channel.id, "res_model": "discuss.channel"},
                {"name": "b.txt", "res_id": group.id, "res_model": "discuss.channel"},
            ],
        )
        result = self.make_jsonrpc_request(
            "/discuss/channel/attachments",
            {"channel_id": (channel + group).ids},
            headers={"Cookie": f"{guest._cookie_name}={guest._format_auth_cookie()};"},
        )
        self.assertEqual([attachment["id"] for attachment in result], attachments[0].ids)

    def test_attachments_of_messages_hidden_from_non_employees(self):
        portal_user = self._create_portal_user()
        channel = self.env["discuss.channel"].channel_create(group_id=None, name="General")
        channel.add_members(partner_ids=self.partner_employee.ids, guest_ids=self.guest.ids)
        comment_attachment, note_attachment, pending_attachment = self.env["ir.attachment"].create([
            {"name": name, "raw": name.encode(), "res_id": channel.id, "res_model": "discuss.channel"}
            for name in ("comment.txt", "note.txt", "pending.txt")
        ])
        channel_bus = [self.cr.dbname, "discuss.channel", channel.id]
        for attachment, subtype_xmlid, bus_channel in (
            (comment_attachment, "mail.mt_comment", channel_bus),
            (note_attachment, "mail.mt_note", [*channel_bus, "internal_users"]),
        ):
            with self.mock_bus():
                message = channel.with_user(self.user_employee).message_post(
                    attachment_ids=attachment.ids,
                    body=attachment.name,
                    message_type="comment",
                    subtype_xmlid=subtype_xmlid,
                )
                channel.with_user(self.user_employee)._message_update_content(
                    message,
                    body=f"edited {attachment.name}",
                )
            content_notifs = self._new_bus_notifs.filtered(lambda notif: attachment.name in notif.message)
            self.assertEqual(
                [(json.loads(notif.message)["type"], json.loads(notif.channel)) for notif in content_notifs],
                [
                    ("discuss.channel/new_message", bus_channel),
                    ("mail.record/insert", bus_channel),
                ],
            )
        for name, login, headers, expected in (
            (
                "guest",
                None,
                {"Cookie": f"{self.guest._cookie_name}={self.guest._format_auth_cookie()};"},
                comment_attachment + pending_attachment,
            ),
            ("portal", portal_user.login, None, comment_attachment + pending_attachment),
            ("employee", self.user_employee.login, None, comment_attachment + note_attachment + pending_attachment),
        ):
            with self.subTest(user=name):
                self.authenticate(login, login)
                result = self.make_jsonrpc_request(
                    "/discuss/channel/attachments",
                    {"channel_id": channel.id},
                    headers=headers,
                )
                self.assertEqual({attachment["id"] for attachment in result}, set(expected.ids))
                for route in ("attachment", "image"):
                    response = self.url_open(
                        f"/discuss/channel/{channel.id}/{route}/{note_attachment.id}",
                        headers=headers,
                    )
                    self.assertEqual(response.status_code == 404, note_attachment not in expected)

    def test_subscribe_to_internal_users_subchannel(self):
        portal_user = self._create_portal_user()
        channel = self.env["discuss.channel"].channel_create(group_id=None, name="General")
        channel.add_members(partner_ids=(self.partner_employee + portal_user.partner_id).ids, guest_ids=self.guest.ids)
        for name, login, guest_channels, expected in (
            ("employee", self.user_employee.login, [], ["<p>internal note</p>", "<p>public comment</p>"]),
            ("portal", portal_user.login, [], ["<p>public comment</p>"]),
            ("guest", None, [f"mail.guest_{self.guest._format_auth_cookie()}"], ["<p>public comment</p>"]),
        ):
            with self.subTest(user=name):
                session = self.authenticate(login, login)
                websocket = self.websocket_connect(cookie=f"session_id={session.sid};")
                self.subscribe(websocket, guest_channels, self.env["bus.bus"]._bus_last_id())
                channel.message_post(body="internal note", message_type="comment", subtype_xmlid="mail.mt_note")
                channel.message_post(body="public comment", message_type="comment", subtype_xmlid="mail.mt_comment")
                self.trigger_notification_dispatching([channel, (channel, "internal_users")])
                self.assertEqual(
                    [
                        notif["message"]["payload"]["message"]["body"]
                        for notif in json.loads(websocket.recv())
                        if notif["message"]["type"] == "discuss.channel/new_message"
                    ],
                    expected,
                )

    def test_subscribe_to_guest_channel(self):
        self._reset_bus()
        guest = self.env["mail.guest"].create({"name": "Guest"})
        guest_websocket = self.websocket_connect()
        self.subscribe(guest_websocket, [f"mail.guest_{guest._format_auth_cookie()}"], guest.id)
        self.env["bus.bus"]._sendone(guest, "lambda", {"foo": "bar"})
        self.trigger_notification_dispatching([guest])
        notifications = json.loads(guest_websocket.recv())
        self.assertEqual(1, len(notifications))
        self.assertEqual(notifications[0]["message"]["type"], "lambda")
        self.assertEqual(notifications[0]["message"]["payload"], {"foo": "bar"})

    def test_subscribe_to_discuss_channel(self):
        guest = self.env["mail.guest"].create({"name": "Guest"})
        channel = self.env["discuss.channel"].channel_create(
            group_id=None, name="General"
        )
        channel.add_members(guest_ids=[guest.id])
        self._reset_bus()
        guest_websocket = self.websocket_connect()
        self.subscribe(guest_websocket, [f"mail.guest_{guest._format_auth_cookie()}"], guest.id)
        self.env["bus.bus"]._sendone(channel, "lambda", {"foo": "bar"})
        self.trigger_notification_dispatching([channel])
        notifications = json.loads(guest_websocket.recv())
        self.assertEqual(1, len(notifications))
        self.assertEqual(notifications[0]["message"]["type"], "lambda")
        self.assertEqual(notifications[0]["message"]["payload"], {"foo": "bar"})
