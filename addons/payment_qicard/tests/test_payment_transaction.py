from unittest.mock import patch

from werkzeug.urls import url_encode

from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_qicard import const
from odoo.addons.payment_qicard.tests.common import QiCardCommon


@tagged("post_install", "-at_install")
class TestPaymentTransaction(QiCardCommon, PaymentHttpCommon):
    def test_payment_request_payload(self):
        tx = self._create_transaction("redirect")
        with patch(
            "odoo.addons.payment_qicard.models.payment_transaction.uuid4",
            return_value="mock-uuid",
        ):
            payload = tx._qicard_prepare_payment_request_payload()
        return_url = self._build_url(
            f"{const.PAYMENT_RETURN_ROUTE}?{url_encode({'tx_ref': tx.reference})}",
        )
        self.assertDictEqual(
            payload,
            {
                "requestId": "mock-uuid",
                "amount": tx.amount,
                "currency": "IQD",
                "locale": tx.partner_lang,
                "finishPaymentUrl": return_url,
                "notificationUrl": self._build_url(const.WEBHOOK_ROUTE),
            },
        )

    def test_payment_request_payload_asks_for_auth_token_when_tokenizing(self):
        tx = self._create_transaction("redirect", tokenize=True)
        payload = tx._qicard_prepare_payment_request_payload()
        self.assertTrue(payload["needPaymentToken"])
        self.assertEqual(payload["tokenType"], "AUTH")
        self.assertNotIn("nonPaymentOperation", payload)

    def test_validation_request_saves_card_without_charge(self):
        tx = self._create_transaction("redirect", operation="validation", tokenize=True)
        payload = tx._qicard_prepare_payment_request_payload()
        self.assertTrue(payload["nonPaymentOperation"])
        self.assertTrue(payload["needPaymentToken"])
        self.assertNotIn("amount", payload)

    def test_token_payment_request_flags_offline_payments_as_recurrent(self):
        token = self._create_token(provider_ref="mock-token")
        for operation, is_recurrent in (("online_token", False), ("offline", True)):
            with self.subTest(operation=operation):
                tx = self._create_transaction(
                    "token",
                    reference=operation,
                    operation=operation,
                    token_id=token.id,
                )
                with patch(
                    "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
                    return_value=self.payment_data,
                ) as api_mock:
                    tx._send_payment_request()
                payload = api_mock.call_args.kwargs["json"]
                self.assertDictEqual(
                    payload["paymentData"],
                    {"paymentType": "PAYMENT_TOKEN", "paymentToken": "mock-token"},
                )
                self.assertEqual(payload.get("recurrent", False), is_recurrent)
                tx.with_context(payment_safe_write=True)._apply_updates(self.payment_data)
                self.assertEqual(tx.provider_reference, self.payment_id)

    def test_rendering_values_redirect_to_payment_form(self):
        tx = self._create_transaction("redirect")
        form_url = f"https://qi.test/api/v1/payment/{self.payment_id}"
        with patch(
            "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
            return_value={"paymentId": self.payment_id, "formUrl": form_url},
        ):
            processing_values = tx._get_processing_values()
        form_info = self._extract_values_from_html_form(processing_values["redirect_form_html"])
        self.assertEqual(form_info["action"], form_url)
        self.assertEqual(tx.provider_reference, self.payment_id)

    def test_search_by_reference_matches_payment_id(self):
        tx = self._create_transaction("redirect", provider_reference=self.payment_id)
        found_tx = self.env["payment.transaction"]._search_by_reference("qicard", self.payment_data)
        self.assertEqual(found_tx, tx)

    def test_processing_sets_state_from_status(self):
        self._disable_process_patcher()
        for status, canceled, expected_state in (
            ("SUCCESS", False, "done"),
            ("CREATED", False, "pending"),
            ("CREATED", True, "cancel"),
            ("EXPIRED", False, "cancel"),
            ("FAILED", False, "error"),
        ):
            with self.subTest(status=status, canceled=canceled):
                tx = self._create_transaction("redirect", reference=f"{status}-{canceled}")
                tx.with_context(payment_safe_write=True)._process(
                    dict(self.payment_data, status=status, canceled=canceled),
                )
                self.assertEqual(tx.state, expected_state)

    def test_apply_updates_sets_card_brand(self):
        tx = self._create_transaction("redirect")
        tx.with_context(payment_safe_write=True)._apply_updates(self.payment_data)
        self.assertEqual(tx.payment_method_id.code, "mastercard")

    @mute_logger("odoo.addons.payment_qicard.models.payment_transaction")
    def test_extract_token_values_keeps_auth_tokens_only(self):
        tx = self._create_transaction("redirect", tokenize=True)
        for token_type, expected_values in (
            ("AUTH", {"provider_ref": "mock-token", "payment_details": "8582"}),
            ("NON_RECUR", {}),
            ("UNAUTH", {}),
        ):
            with self.subTest(token_type=token_type):
                payment_data = dict(self.payment_data, paymentToken={"token": "mock-token", "type": token_type})
                self.assertDictEqual(tx._extract_token_values(payment_data), expected_values)

    def test_refund_saves_refund_id(self):
        self._disable_process_patcher()
        source_tx = self._create_transaction(
            "redirect",
            state="done",
            provider_reference=self.payment_id,
        )
        refund_data = dict(self.payment_data, refundId="mock-refund-id")
        with patch(
            "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
            return_value=refund_data,
        ) as api_mock:
            refund_tx = source_tx._refund()
        refund_tx.with_context(payment_safe_write=True)._process(refund_data)
        self.assertEqual(api_mock.call_args.args[1], f"payment/{self.payment_id}/refund")
        self.assertRecordValues(refund_tx, [{"state": "done", "provider_reference": "mock-refund-id"}])
