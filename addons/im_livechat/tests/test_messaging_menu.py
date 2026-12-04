# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime

from odoo.tests import HttpCase, new_test_user


class TestLivechatMessagingMenu(HttpCase):

    def test_livechat_tab_has_records(self):
        employee = new_test_user(self.env, login="employee", groups="base.group_user")
        self.authenticate(employee.login, employee.login)

        def livechat_tab_has_records():
            params = {
                "filter_id_by_tab_id_by_record_type": {"discuss.channel": {"livechat": None}},
                "has_records_tab_ids_by_record_type": {"discuss.channel": ["livechat"]},
            }
            data = self.make_jsonrpc_request(
                "/mail/store",
                {"fetch_params": [["/mail/messaging_menu/initialize_counters", params]]},
            )
            return next(tab["has_records"] for tab in data["MessagingMenuTab"] if tab["id"] == "livechat")

        self.assertFalse(livechat_tab_has_records())
        session = self.env["discuss.channel"].create({"name": "Visitor", "channel_type": "livechat"})
        session._add_members(users=employee)
        self.assertTrue(livechat_tab_has_records())
        session.last_interest_dt = datetime(2020, 1, 1)
        session.channel_member_ids.write({"last_interest_dt": datetime(2020, 1, 1), "unpin_dt": datetime(2021, 1, 1)})
        self.assertFalse(livechat_tab_has_records(), "unpinned sessions do not count")
