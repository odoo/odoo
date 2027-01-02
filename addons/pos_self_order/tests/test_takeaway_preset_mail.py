from unittest.mock import patch
from uuid import uuid4

import odoo.tests
from odoo import Command
from odoo.addons.mail.tests.common import MailCase
from odoo.addons.pos_self_order.tests.test_self_order_preset import TestSelfOrderPreset


@odoo.tests.tagged('post_install', '-at_install')
class TestTakeawayMail(MailCase, TestSelfOrderPreset):

    def test_preset_takeaway_email_tour(self):
        self.preset_takeaway.mail_template_id = self.env.ref('pos_self_order.takeout_email_template')
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, "")
        self_route = self.pos_config._get_self_order_route()

        with self.mock_mail_gateway(), patch.object(
            self.env.registry['pos.order'], 'order_receipt_generate_image', return_value=b'Receipt',
        ):
            self.start_tour(self_route, "test_preset_takeaway_email_tour")
        order = self.pos_config.current_session_id.order_ids
        self.assertEqual(len(order), 1)
        self.assertTrue(bool("Public user" in self.pos_config.current_session_id.order_ids.floating_order_name))
        self.assertEqual(order.mobile, "+32000111222")

        # Message is posted and mail is sent on time
        self.assertEqual(len(self._new_mails), 1)
        self.assertEqual(self._new_mails.subject, "Your BarTest receipt")
        self.assertEqual(len(self._new_mails.attachment_ids), 1)

    def test_free_takeaway_order_sends_receipt(self):
        self.preset_takeaway.mail_template_id = self.env.ref("pos_self_order.takeout_email_template")
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, "")
        order_data = {
            "amount_paid": 0,
            "amount_return": 0,
            "amount_tax": 0,
            "amount_total": 0,
            "email": "customer@example.com",
            "lines": [Command.create({
                "price_subtotal": 0,
                "price_subtotal_incl": 0,
                "price_unit": 0,
                "product_id": self.free.id,
                "qty": 1,
                "uuid": str(uuid4()),
            })],
            "preset_id": self.preset_takeaway.id,
            "uuid": str(uuid4()),
        }
        with (
            self.mock_mail_gateway(),
            patch.object(self.env.registry["ir.actions.report"], "_run_wkhtmltoimage", return_value=[b"Receipt"]),
        ):
            self.make_jsonrpc_request("/pos-self-order/process-order/mobile/", {
                "access_token": self.pos_config.access_token,
                "order": order_data,
                "table_identifier": None,
            })
        self.assertEqual(self.pos_config.current_session_id.order_ids.state, "paid")
        self.assertEqual(len(self._new_mails), 1)
        self.assertEqual(self._new_mails.subject, "Your BarTest receipt")
        self.assertEqual(len(self._new_mails.attachment_ids), 1)
