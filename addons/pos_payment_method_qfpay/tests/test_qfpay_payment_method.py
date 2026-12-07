import base64
import hashlib
import json
from unittest.mock import patch

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from freezegun import freeze_time

from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import HttpCase, mute_logger


class TestQfPayPaymentMethod(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.qfpay_payment_method = cls.env["pos.electronic.payment"].create({
            "name": "QFPay",
            "payment_provider": "qfpay",
            "qfpay_terminal_ip_address": "1.2.3.4",
            "qfpay_pos_key": "POS_KEY_12345678",
            "qfpay_payment_type": "card_payment",
            "qfpay_notification_key": "NOTIFICATION_KEY",
            "integration_type": "terminal",
        })
        cls.currency = cls.env.ref("base.HKD")

    def _decrypt_payload(self, payload: str):
        decoded_payload = base64.b64decode(payload)

        cipher = Cipher(algorithms.AES(b"POS_KEY_12345678"), modes.CBC(b"qfpay202306_hjsh"))
        decryptor = cipher.decryptor()
        padded_result = decryptor.update(decoded_payload) + decryptor.finalize()

        unpadder = padding.PKCS7(128).unpadder()
        bytes_result = unpadder.update(padded_result) + unpadder.finalize()
        return bytes_result.decode("utf-8")

    def _get_expected_digest(self, formatted_payload: str):
        md5 = hashlib.md5()
        md5.update((formatted_payload + "POS_KEY_12345678").encode("utf-8"))
        return md5.hexdigest().upper()

    def _get_expected_payload(self, formatted_payload: str):
        expected_digest = self._get_expected_digest(formatted_payload)
        return f"{{content:{formatted_payload}, digest:'{expected_digest}'}}"

    @freeze_time("2026-01-01")
    def test_payment(self):
        result = self.qfpay_payment_method.start_payment(5.00, self.currency.id, {"payment_uuid": "mockUuid"})
        decrypted_payload = self._decrypt_payload(result["qfpay_payload"])
        expected_request = f"{{amt=5.0,channel='card_payment',func_type=1001,out_trade_no='mockUuid--{self.qfpay_payment_method.id}'}}"
        expected_payload = self._get_expected_payload(expected_request)

        self.assertEqual(result["status"], "pending")
        self.assertEqual(result["transaction_id"], f"mockUuid--{self.qfpay_payment_method.id}")
        self.assertEqual(decrypted_payload, expected_payload)
        self.assertDictEqual(result["metadata"], {"qfpay_amount": 5.0, "qfpay_timestamp": 1767225600.0})

    def test_payment_wrong_currency(self):
        usd = self.env.ref("base.USD")
        with self.assertRaises(UserError) as exception_context:
            self.qfpay_payment_method.start_payment(5.00, usd.id)

        self.assertEqual(exception_context.exception.args[0], "QFPay is only valid for HKD Currency")

    def test_cancel(self):
        result = self.qfpay_payment_method.cancel_transaction("TEST")
        decrypted_payload = self._decrypt_payload(result["qfpay_payload"])
        expected_request = "{func_type=5001}"
        expected_payload = self._get_expected_payload(expected_request)

        self.assertEqual(decrypted_payload, expected_payload)

    @freeze_time("2026-01-01")
    def test_reversal(self):
        result = self.qfpay_payment_method.start_reversal(5.00, self.currency.id, "TEST", {"metadata": {"qfpay_amount": 5.00, "qfpay_timestamp": 1767225600.0}})
        decrypted_payload = self._decrypt_payload(result["qfpay_payload"])
        expected_request = "{func_type=1002,orderId='TEST',refund_amount=5.0}"
        expected_payload = self._get_expected_payload(expected_request)

        self.assertEqual(result["status"], "pending")
        self.assertEqual(result["transaction_id"], "TEST/refund")
        self.assertEqual(decrypted_payload, expected_payload)

    @freeze_time("2026-01-01")
    def test_reversal_no_partial_card_refund(self):
        with self.assertRaises(ValidationError) as exception_context:
            self.qfpay_payment_method.start_reversal(5.00, self.currency.id, "TEST", {"metadata": {"qfpay_amount": 10.00, "qfpay_timestamp": 1767225600.0}})

        self.assertEqual(exception_context.exception.args[0], "Credit card payments refund must be for the full amount.")

        self.qfpay_payment_method.qfpay_payment_type = "octopus"
        self.qfpay_payment_method.start_reversal(5.00, self.currency.id, "TEST", {"metadata": {"qfpay_amount": 10.00, "qfpay_timestamp": 1767225600.0}})
        # Doesn't raise

    @freeze_time("2026-01-01T23:30:00+08:00")
    def test_reversal_after_2300_not_possible(self):
        with self.assertRaises(ValidationError) as exception_context:
            self.qfpay_payment_method.start_reversal(5.00, self.currency.id, "TEST", {"metadata": {"qfpay_amount": 5.00, "qfpay_timestamp": 1767225600.0}})

        self.assertEqual(exception_context.exception.args[0], "Refunds can only be made on the same day before 23:00 HKT. Use the QFPay portal to perform this refund.")

    def test_webhook_notifies_success(self):
        payload = {
            "status": "1",
            "out_trade_no": f"mockUuid--{self.qfpay_payment_method.id}",
            "chnlsn": "CHNLSN",
            "syssn": "SYSSN",
            "notify_type": "payment",
        }
        sign_str = json.dumps(payload).encode("utf-8") + b"NOTIFICATION_KEY"
        header_value = hashlib.md5(sign_str).hexdigest().upper()

        with (
            patch("odoo.addons.pos_payment_method.models.pos_electronic_payment.PosElectronicPayment._notify") as mock_notify,
        ):
            response = self.url_open("/qfpay/notify", json=payload, headers={"X-QF-SIGN": header_value})

        mock_notify.assert_called_once_with(payload["out_trade_no"], {"status": "paid", "payment_ref_no": "CHNLSN", "final_transaction_id": "SYSSN"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.text, "SUCCESS")

    def test_webhook_notifies_failure(self):
        payload = {
            "status": "-1",
            "out_trade_no": f"mockUuid--{self.qfpay_payment_method.id}",
            "notify_type": "payment",
        }
        sign_str = json.dumps(payload).encode("utf-8") + b"NOTIFICATION_KEY"
        header_value = hashlib.md5(sign_str).hexdigest().upper()

        with (
            patch("odoo.addons.pos_payment_method.models.pos_electronic_payment.PosElectronicPayment._notify") as mock_notify,
        ):
            self.url_open("/qfpay/notify", json=payload, headers={"X-QF-SIGN": header_value})

        mock_notify.assert_called_once_with(payload["out_trade_no"], {"status": "failed", "error": "QFPay payment failed. Please try again or use a different payment method."})

    def test_webhook_notifies_refund(self):
        payload = {
            "status": "1",
            "orig_out_trade_no": f"mockUuid--{self.qfpay_payment_method.id}",
            "orig_syssn": "TEST",
            "chnlsn": "CHNLSN",
            "syssn": "SYSSN",
            "notify_type": "refund",
        }
        sign_str = json.dumps(payload).encode("utf-8") + b"NOTIFICATION_KEY"
        header_value = hashlib.md5(sign_str).hexdigest().upper()

        with (
            patch("odoo.addons.pos_payment_method.models.pos_electronic_payment.PosElectronicPayment._notify") as mock_notify,
        ):
            response = self.url_open("/qfpay/notify", json=payload, headers={"X-QF-SIGN": header_value})

        mock_notify.assert_called_once_with("TEST/refund", {"status": "paid", "payment_ref_no": "CHNLSN", "final_transaction_id": "SYSSN"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.text, "SUCCESS")

    @mute_logger("odoo.addons.pos_payment_method_qfpay.controllers.webhook")
    def test_webhook_with_bad_header_does_not_notify(self):
        payload = {
            "status": "1",
            "out_trade_no": f"mockUuid--{self.qfpay_payment_method.id}",
            "chnlsn": "CHNLSN",
            "syssn": "SYSSN",
            "notify_type": "payment",
        }

        with (
            patch("odoo.addons.pos_payment_method.models.pos_electronic_payment.PosElectronicPayment._notify") as mock_notify,
        ):
            self.url_open("/qfpay/notify", json=payload, headers={"X-QF-SIGN": "BAD_HEADER"})

        mock_notify.assert_not_called()
