# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime

from odoo.tests import HttpCase, new_test_user


class TestLivechatMessagingMenu(HttpCase):

    def _livechat_tab_has_records(self, user):
        self.authenticate(user.login, user.login)
        params = {
            "filter_id_by_tab_id_by_record_type": {"discuss.channel": {"livechat": None}},
            "has_records_tab_ids_by_record_type": {"discuss.channel": ["livechat"]},
        }
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/mail/messaging_menu/initialize_counters", params]]},
        )
        return next(tab["has_records"] for tab in data["MessagingMenuTab"] if tab["id"] == "livechat")

    def test_livechat_tab_has_records(self):
        employee = new_test_user(self.env, login="employee", groups="base.group_user")
        portal_user = new_test_user(self.env, login="portal_user", groups="base.group_portal")
        self.assertFalse(self._livechat_tab_has_records(employee))
        session = self.env["discuss.channel"].create({"name": "Visitor", "channel_type": "livechat"})
        session._add_members(users=employee + portal_user)
        self.assertTrue(self._livechat_tab_has_records(employee))
        self.assertTrue(self._livechat_tab_has_records(portal_user))

        session.active = False
        self.assertFalse(self._livechat_tab_has_records(employee), "archived sessions do not count")
        session.active = True

        member = session.channel_member_ids.filtered(lambda m: m.partner_id == employee.partner_id)
        session.last_interest_dt = datetime(2020, 1, 1)
        member.write({"last_interest_dt": datetime(2020, 1, 1), "unpin_dt": datetime(2021, 1, 1)})
        self.assertFalse(self._livechat_tab_has_records(employee), "unpinned sessions do not count")
