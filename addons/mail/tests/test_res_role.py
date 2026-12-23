# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.addons.bus.tests.common import pop_store_version
from odoo.addons.mail.tests.common import MailCommon, mail_new_test_user
from odoo.tests.common import HttpCase
from odoo.tools import mute_logger


class TestResRole(MailCommon, HttpCase):
    def test_store_res_role_internal_users_only(self):
        role = self.env["res.role"].create({"name": "rd-Discuss"})
        mail_new_test_user(self.env, login="user_d", role_ids=[Command.link(role.id)])
        fetch_params = {"fetch_params": [["res.role", {"id": role.id}]]}
        self.authenticate("employee", "employee")
        data = pop_store_version(self.make_jsonrpc_request("/mail/store", fetch_params))
        self.assertEqual(data["res.role"], [{"active": True, "id": role.id, "name": "rd-Discuss", "user_ids_count": 1}])
        portal_user = mail_new_test_user(self.env, login="portal_d", groups="base.group_portal")
        self.authenticate(portal_user.login, portal_user.login)
        with mute_logger("odoo.addons.mail.tools.store_handler"):
            data = self.make_jsonrpc_request("/mail/store", fetch_params)
        self.assertEqual(data, {})

    def test_store_activity_archived_role(self):
        role = self.env["res.role"].create({"name": "rd-Archived"})
        activity = self.env["mail.activity"].create({
            "res_id": self.partner_employee.id,
            "res_model_id": self.env["ir.model"]._get_id("res.partner"),
            "role_id": role.id,
            "user_id": False,
        })
        role.action_archive()
        self.authenticate("employee", "employee")
        fetch_params = {"fetch_params": [["mail.activity", {"ids": activity.ids}]]}
        data = pop_store_version(self.make_jsonrpc_request("/mail/store", fetch_params))
        # the suggestions leave it out
        self.assertEqual(data["res.role"], [{"active": False, "id": role.id, "name": "rd-Archived"}])

    def test_post_mention_role(self):
        """Test mention with role"""
        contact = self.env["res.partner"].create({"name": "A contact"})
        role_discuss = self.env["res.role"].create({"name": "rd-Discuss"})
        role_js = self.env["res.role"].create({"name": "rd-JS"})
        user_discuss = mail_new_test_user(
            self.env,
            login="user_d",
            name="Discuss User",
            notification_type="inbox",
            role_ids=[Command.link(role_discuss.id)],
        )
        user_js = mail_new_test_user(
            self.env,
            login="user_js",
            name="JS User",
            notification_type="inbox",
            role_ids=[Command.link(role_js.id)],
        )
        user_discuss_js = mail_new_test_user(
            self.env,
            login="user_djs",
            name="Discuss JS User",
            notification_type="inbox",
            role_ids=[Command.link(role_discuss.id), Command.link(role_js.id)],
        )
        role_archived = self.env["res.role"].create(
            {"name": "rd-Archived", "user_ids": [Command.link(user_js.id)], "active": False},
        )
        self.authenticate("employee", "employee")
        for [roles, expected_users] in [
            (self.env["res.role"], self.env["res.users"]),
            (role_archived, self.env["res.users"]),
            (role_discuss + role_archived, user_discuss + user_discuss_js),
            (role_discuss, user_discuss + user_discuss_js),
            (role_js, user_js + user_discuss_js),
            (role_discuss + role_js, user_discuss + user_js + user_discuss_js),
        ]:
            data = self.make_jsonrpc_request(
                "/mail/message/post",
                {
                    "thread_model": "res.partner",
                    "thread_id": contact.id,
                    "post_data": {
                        "body": "irrelevant",
                        "message_type": "comment",
                        "role_ids": roles.ids,
                        "subtype_xmlid": "mail.mt_note",
                    },
                },
            )
            message = next(filter(lambda m: m["id"] == data["message_id"], data["store_data"]["mail.message"]))
            self.assertEqual(
                message["partner_ids"],
                expected_users.partner_id.ids
            )
