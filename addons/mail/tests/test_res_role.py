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

    def _fetch_role_members(self, role, limit, exclude_ids=()):
        params = {"role_id": role.id, "limit": limit, "exclude_ids": exclude_ids}
        fetch_params = {"fetch_params": [["/mail/role/members", params, 1]]}
        return pop_store_version(self.make_jsonrpc_request("/mail/store", fetch_params))

    def test_store_role_members(self):
        role, empty_role, archived_role, deleted_role = self.env["res.role"].create(
            [{"name": "rd-Discuss"}, {"name": "rd-Empty"}, {"name": "rd-Archived"}, {"name": "rd-Deleted"}],
        )
        role_ids = [Command.set((role | archived_role | deleted_role).ids)]
        member_b = mail_new_test_user(self.env, login="member_b", name="Member B", role_ids=role_ids).partner_id
        member_c = mail_new_test_user(self.env, login="member_c", name="Member C", role_ids=role_ids).partner_id
        member_a = mail_new_test_user(self.env, login="member_a", name="Member A", role_ids=role_ids).partner_id
        mail_new_test_user(self.env, login="archived_member", role_ids=[Command.link(empty_role.id)]).action_archive()
        archived_role.action_archive()
        deleted_role.unlink()
        self.authenticate("employee", "employee")
        # first page: sorted by name, with the role for the title
        data = self._fetch_role_members(role, 2)
        self.assertEqual(
            data["DataResponse"],
            [{"_resolve": True, "id": 1, "partners": [member_a.id, member_b.id], "role": role.id}],
        )
        self.assertEqual(data["res.role"], [{"id": role.id, "name": "rd-Discuss"}])
        # next page, without the members already known
        data = self._fetch_role_members(role, 2, exclude_ids=[member_a.id, member_b.id])
        self.assertEqual(
            data["DataResponse"], [{"_resolve": True, "id": 1, "partners": [member_c.id], "role": role.id}],
        )
        # a role whose members are all archived exists, an archived or deleted one does not
        data = self._fetch_role_members(empty_role, 2)
        self.assertEqual(
            data["DataResponse"], [{"_resolve": True, "id": 1, "partners": [], "role": empty_role.id}],
        )
        for missing_role in [archived_role, deleted_role]:
            data = self._fetch_role_members(missing_role, 2)
            self.assertEqual(
                data["DataResponse"], [{"_resolve": True, "id": 1, "partners": [], "role": False}],
            )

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
