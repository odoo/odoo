# Part of Odoo. See LICENSE file for full copyright and licensing details.

from urllib.parse import urlencode

from odoo import Command
from odoo.tests.common import mute_logger

from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon


class TestVivaComCallback(TestPointOfSaleHttpCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # Create Viva.com payment method
        cls.viva_electronic_payment = cls.env["pos.electronic.payment"].create({
            "name": "Viva",
            "integration_type": "terminal",
            "payment_provider": "viva_com",
            "viva_com_merchant_id": "test-merchant-id",
            "viva_com_api_key": "test-api-key",
            "viva_com_client_id": "test-client-id",
            "viva_com_client_secret": "test-client-secret",
            "viva_com_terminal_id": "01234543210",
        })
        cls.viva_payment_method = cls.env["pos.payment.method"].create({
            "name": "Viva",
            "type": "bank",
            "journal_id": cls.bank_journal.id,
            "electronic_payment_id": cls.viva_electronic_payment.id,
        })
        payment_methods = cls.main_pos_config.payment_method_ids | cls.viva_payment_method
        cls.main_pos_config.write({"payment_method_ids": [Command.set(payment_methods.ids)]})

    def setUp(self):
        super().setUp()

        self.main_pos_config.open_ui()
        session = self.main_pos_config.current_session_id
        viva_pm = self.main_pos_config.payment_method_ids.filtered(lambda pm: pm.payment_provider == 'viva_com')
        product = self.desk_pad.product_variant_id
        viva_session_id = 'viva-session-1'

        # The order is synced as draft while the terminal still waits for the card
        self.env['pos.order'].sync_from_ui([{
            'amount_paid': 0,
            'amount_return': 0,
            'amount_tax': 0,
            'amount_total': 1.98,
            'pricelist_id': self.main_pos_config.pricelist_id.id,
            'session_id': session.id,
            'state': 'draft',
            'uuid': 'viva-order-uuid',
            'user_id': self.env.uid,
            'lines': [Command.create({
                'product_id': product.id,
                'price_unit': 1.98,
                'price_subtotal': 1.98,
                'price_subtotal_incl': 1.98,
                'qty': 1,
                'tax_ids': [],
            })],
            'payment_ids': [Command.create({
                'amount': 1.98,
                'payment_method_id': viva_pm.id,
                'payment_status': 'waitingCard',
                'transaction_id': viva_session_id,
            })],
        }])
        self.viva_order = self.env['pos.order'].search([('uuid', '=', 'viva-order-uuid')])
        self.viva_payment = self.viva_order.payment_ids[0]

    def test_app_to_app_callback_success(self):
        result = self.url_open(
            f"/pos_viva_com/1/order/{self.viva_order.uuid}/payment/{self.viva_payment.uuid}"
            f"?status=success&transactionId=tx-1&clientTransactionId=viva-session-1",
            allow_redirects=False,
        )

        expected_query = urlencode({
            "link": "http://127.0.0.1:8069/pos/ui/1/payment/viva-order-uuid",
        })

        self.assertEqual(result.status_code, 303)
        self.assertEqual(result.headers["location"], f"https://redirect-url.email/?{expected_query}")

        self.assertEqual(self.viva_payment.transaction_id, "app2app/tx-1")
        self.assertEqual(self.viva_payment.payment_status, "waitingCard")

    def test_app_to_app_callback_failure(self):
        self.url_open(
            f"/pos_viva_com/1/order/{self.viva_order.uuid}/payment/{self.viva_payment.uuid}"
            f"?status=failure&transactionId=tx-1&clientTransactionId=viva-session-1",
            allow_redirects=False,
        )

        self.assertEqual(self.viva_payment.transaction_id, "viva-session-1")
        self.assertEqual(self.viva_payment.payment_status, "retry")

    @mute_logger("odoo.addons.pos_viva_com.controllers.main")
    def test_app_to_app_bad_uuid_does_not_redirect(self):
        result = self.url_open(
            f"/pos_viva_com/1/order/{self.viva_order.uuid}/payment/BAD_UUID"
            f"?status=success&transactionId=tx-1&clientTransactionId=viva-session-1",
            allow_redirects=False,
        )

        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.viva_payment.transaction_id, "viva-session-1")
        self.assertEqual(self.viva_payment.payment_status, "waitingCard")

    @mute_logger("odoo.addons.pos_viva_com.controllers.main")
    def test_app_to_app_bad_payment_status_does_not_redirect(self):
        self.viva_payment.payment_status = "paid"
        result = self.url_open(
            f"/pos_viva_com/1/order/{self.viva_order.uuid}/payment/{self.viva_payment.uuid}"
            f"?status=success&transactionId=tx-1&clientTransactionId=viva-session-1",
            allow_redirects=False,
        )

        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.viva_payment.transaction_id, "viva-session-1")
        self.assertEqual(self.viva_payment.payment_status, "paid")

    @mute_logger("odoo.addons.pos_viva_com.controllers.main")
    def test_app_to_app_bad_payment_provider_does_not_redirect(self):
        self.viva_payment_method.electronic_payment_id = False
        result = self.url_open(
            f"/pos_viva_com/1/order/{self.viva_order.uuid}/payment/{self.viva_payment.uuid}"
            f"?status=success&transactionId=tx-1&clientTransactionId=viva-session-1",
            allow_redirects=False,
        )

        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.viva_payment.transaction_id, "viva-session-1")
        self.assertEqual(self.viva_payment.payment_status, "waitingCard")
