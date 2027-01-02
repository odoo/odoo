from unittest.mock import patch

from odoo.tests import tagged

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_flitt import const
from odoo.addons.payment_flitt.tests.common import FlittCommon


@tagged("post_install", "-at_install")
class TestPaymentTransaction(FlittCommon, PaymentHttpCommon):
    def test_signature_skips_empty_values_and_signature_fields(self):
        signature = self.provider._flitt_calculate_signature({
            "order_id": "TestOrder2",
            "order_desc": "Test payment",
            "amount": 1000,
            "currency": "GEL",
            "merchant_id": 1549901,
            "server_callback_url": "http://myshop/callback/",
            "lang": "",
            "merchant_data": None,
            "signature": "mock-signature",
            "response_signature_string": "mock-string",
        })
        self.assertEqual(signature, "cd0edb710cbbdb6c2a4d965cdb91fdfabc343215")

    def test_order_data(self):
        tx = self._create_transaction("redirect")
        self.assertDictEqual(
            tx._flitt_prepare_order_data(),
            {
                "order_id": tx.reference,
                "order_desc": tx.reference,
                "amount": 1020,
                "currency": "GEL",
                "payment_systems": "card",
                "response_url": self._build_url(const.PAYMENT_RETURN_ROUTE),
                "server_callback_url": self._build_url(const.WEBHOOK_ROUTE),
                "delayed": "N",
                "lang": "en",
                "sender_email": tx.partner_email,
            },
        )

    def test_rendering_values_redirect_to_checkout(self):
        tx = self._create_transaction("redirect")
        checkout_url = "https://pay.flitt.com/merchants/mock/default/index.html?token=mock-token"
        with patch(
            "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
            return_value={"checkout_url": checkout_url, "payment_id": "1041125701"},
        ):
            processing_values = tx._get_processing_values()
        form_info = self._extract_values_from_html_form(processing_values["redirect_form_html"])
        self.assertEqual(form_info["action"], checkout_url)
        self.assertEqual(form_info["inputs"], {"token": "mock-token"})
        self.assertEqual(tx.provider_reference, "1041125701")

    def test_error_response_sets_transaction_in_error(self):
        tx = self._create_transaction("redirect")
        with patch("odoo.addons.payment.models.payment_provider.requests.request") as request_mock:
            request_mock.return_value.json.return_value = {
                "response": {"response_status": "failure", "error_message": "Invalid signature"},
            }
            tx._get_processing_values()
        self.assertEqual(tx.state, "error")
        self.assertIn("Invalid signature", tx.state_message)

    def test_processing_sets_state_from_status(self):
        self._disable_process_patcher()
        for status, expected_state in (
            ("created", "pending"),
            ("processing", "pending"),
            ("approved", "done"),
            ("expired", "cancel"),
            ("reversed", "cancel"),
            ("declined", "error"),
        ):
            with self.subTest(status=status):
                tx = self._create_transaction("redirect", reference=status)
                tx.with_context(payment_safe_write=True)._process(
                    dict(self.payment_data, order_status=status),
                )
                self.assertEqual(tx.state, expected_state)

    def test_reversed_notification_keeps_paid_transaction_done(self):
        self._disable_process_patcher()
        tx = self._create_transaction("redirect", state="done")
        tx.with_context(payment_safe_write=True)._process(
            dict(self.payment_data, order_status="reversed", reversal_amount="1020"),
        )
        self.assertEqual(tx.state, "done")

    def test_apply_updates_sets_card_brand(self):
        for card_type, expected_code in (
            ("VISA", "visa"),
            ("MasterCard", "mastercard"),
            ("AMERICAN EXPRESS", "amex"),
            ("", "card"),
        ):
            with self.subTest(card_type=card_type):
                tx = self._create_transaction("redirect", reference=f"brand-{expected_code}")
                tx.with_context(payment_safe_write=True)._apply_updates(
                    dict(self.payment_data, card_type=card_type),
                )
                self.assertEqual(tx.payment_method_id.code, expected_code)

    def test_partial_refund(self):
        self._disable_process_patcher()
        source_tx = self._create_transaction("redirect", state="done")
        refund_data = dict(self.refund_data, reversal_amount="320")
        with patch(
            "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
            return_value=refund_data,
        ) as api_mock:
            refund_tx = source_tx._refund(amount_to_refund=3.2)
            refund_tx._send_refund_request()
        first_request, replayed_request = (call.kwargs["json"]["request"] for call in api_mock.call_args_list)
        self.assertEqual(first_request["order_id"], source_tx.reference)
        self.assertEqual(first_request["amount"], 320)
        self.assertTrue(first_request["reverse_id"])
        self.assertEqual(first_request["reverse_id"], replayed_request["reverse_id"])

        refund_tx.with_context(payment_safe_write=True)._process(refund_data)
        self.assertRecordValues(refund_tx, [{"state": "done", "provider_reference": "2314896553"}])
