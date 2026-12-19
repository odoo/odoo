# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime

from odoo.fields import Command
from odoo.tests import new_test_user
from odoo.tests.common import TransactionCase

from odoo.addons.bus.tests.common import BusResult
from odoo.addons.im_livechat.tests.common import TestImLivechatCommon
from odoo.addons.mail.tools.discuss import Store


class TestLiveChatResUsersSessionLogin(TestImLivechatCommon):
    def test_join_livechat_sessions_from_guest_keeps_chat_window_open(self):
        portal_user = new_test_user(
            self.env, login="portal_user", groups="base.group_portal",
        )
        guest = self.env["mail.guest"].create({"name": "Visitor"})
        channel_id = self.make_jsonrpc_request(
            "/im_livechat/get_session",
            {"channel_id": self.livechat_channel.id},
            cookies={guest._cookie_name: guest._format_auth_cookie()},
        )["channel_id"]
        channel = self.env["discuss.channel"].browse(channel_id)
        guest_member = channel.channel_member_ids.filtered(lambda m: m.guest_id == guest)
        with self.assertBus(
            [
                BusResult(channel),
                BusResult(portal_user, "discuss.channel/joined"),
                BusResult(channel),
                BusResult((channel, "internal_users")),
                BusResult(
                    channel,
                    "mail.record/insert",
                    {
                        "discuss.channel": [{"id": channel.id, "member_count": 2}],
                        "discuss.channel.member": [{"_DELETE": True, "id": guest_member.id}],
                    },
                ),
                BusResult(channel, "discuss.channel/new_message"),
            ],
        ):
            portal_user.with_context(guest=guest)._join_livechat_sessions_from_guest(guest)
        visitor_member = channel.channel_member_ids.filtered(
            lambda m: m.livechat_member_type == "visitor",
        )
        self.assertEqual(visitor_member.partner_id, portal_user.partner_id)


class TestLiveChatResUsers(TransactionCase):

    def test_livechat_create_res_users(self):
        access_user = new_test_user(
            self.env,
            login="admin_access",
            name="admin_access",
            groups="base.group_erp_manager,base.group_partner_manager",
        )
        access_user.with_user(access_user.id).create({
            "login": "test_can_be_created",
            "name": "test_can_be_created",
            "livechat_username": False,
            "livechat_lang_ids": [],
        })

    def test_livechat_lang_ids_accept_languages_not_installed(self):
        user = new_test_user(self.env, login="livechat_operator")
        fr_lang = self.env.ref("base.lang_fr")
        self.assertFalse(fr_lang.active)
        user.with_user(user).write({"livechat_lang_ids": [Command.link(fr_lang.id)]})
        self.env.invalidate_all()
        self.assertEqual(user.livechat_lang_ids, fr_lang)

    def test_livechat_expertise_ids_write_keeps_previous_tags(self):
        user = new_test_user(self.env, login="livechat_operator")
        expertise_1, expertise_2 = self.env["im_livechat.expertise"].create([
            {"name": "Expertise 1"},
            {"name": "Expertise 2"},
        ])

        user.with_user(user).write({"livechat_expertise_ids": [Command.link(expertise_1.id)]})
        self.env.invalidate_all()
        self.assertEqual(user.livechat_expertise_ids, expertise_1)

        user.with_user(user).write({"livechat_expertise_ids": [Command.link(expertise_2.id)]})
        self.env.invalidate_all()
        self.assertEqual(user.livechat_expertise_ids, expertise_1 + expertise_2)

    def _get_channel_types_with_tab(self, user):
        self.env.invalidate_all()
        store = Store().add_global_values(user.with_user(user)._store_init_global_fields)
        return store._build_result()["Store"]["channel_types_with_tab"]

    def test_channel_types_with_tab_livechat(self):
        operator = new_test_user(self.env, login="operator", groups="im_livechat.im_livechat_group_user")
        employee = new_test_user(self.env, login="employee", groups="base.group_user")
        portal_user = new_test_user(self.env, login="portal_user", groups="base.group_portal")
        self.assertEqual(self._get_channel_types_with_tab(operator), ["livechat"], "operators get it without session")
        self.assertEqual(self._get_channel_types_with_tab(employee), [])
        session = self.env["discuss.channel"].create({"name": "Visitor", "channel_type": "livechat"})
        session._add_members(users=employee + portal_user)
        self.assertEqual(self._get_channel_types_with_tab(employee), ["livechat"])
        self.assertEqual(self._get_channel_types_with_tab(portal_user), ["livechat"])

        session.active = False
        self.assertEqual(self._get_channel_types_with_tab(employee), [], "archived sessions do not count")
        session.active = True

        member = session.channel_member_ids.filtered(lambda m: m.partner_id == employee.partner_id)
        session.last_interest_dt = datetime(2020, 1, 1)
        member.write({"last_interest_dt": datetime(2020, 1, 1), "unpin_dt": datetime(2021, 1, 1)})
        self.assertEqual(self._get_channel_types_with_tab(employee), [], "unpinned sessions do not count")
