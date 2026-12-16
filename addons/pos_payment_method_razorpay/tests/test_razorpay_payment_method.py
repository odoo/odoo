import json

from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import HttpCase, MockHTTPClient


class TestRazorpayPaymentMethod(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.razorpay_payment_method = cls.env["pos.electronic.payment"].create({
            "name": "Razorpay",
            "payment_provider": "razorpay",
            "razorpay_allowed_payment_modes": "all",
            "razorpay_api_key": "KEY",
            "razorpay_tid": "TID",
            "razorpay_username": "USERNAME",
            "integration_type": "terminal",
        })
        cls.currency = cls.env.ref("base.INR")

    def test_payment(self):
        with MockHTTPClient(method="POST", url="https://www.ezetap.com/api/3.0/p2padapter/pay", return_status=200, return_json={"success": True, "p2pRequestId": "TEST"}) as mock_request:
            result = self.razorpay_payment_method.start_payment(5.00, self.currency.id, {"payment_uuid": "mockUuid"})
            mock_request.assert_called_once()
            request_body = json.loads(mock_request.calls[0].body)

        self.assertDictEqual(result, {"transaction_id": "TEST", "status": "pending"})
        self.assertDictEqual(request_body, {
            "amount": 5.0,
            "appKey": "KEY",
            "externalRefNumber": "mockUuid",
            "mode": "ALL",
            "pushTo": {"deviceId": "TID|ezetap_android"},
            "username": "USERNAME",
        })

    def test_payment_modes(self):
        with MockHTTPClient(method="POST", url="https://www.ezetap.com/api/3.0/p2padapter/pay", return_status=200, return_json={"success": True, "p2pRequestId": "TEST"}) as mock_request:
            self.razorpay_payment_method.razorpay_allowed_payment_modes = "bharatqr"
            self.razorpay_payment_method.start_payment(5.00, self.currency.id)
            self.razorpay_payment_method.razorpay_allowed_payment_modes = "card"
            self.razorpay_payment_method.start_payment(5.00, self.currency.id)
            mock_request.assert_called(2)
            request_body_1 = json.loads(mock_request.calls[0].body)
            request_body_2 = json.loads(mock_request.calls[1].body)

        self.assertEqual(request_body_1["mode"], "BHARATQR")
        self.assertEqual(request_body_2["mode"], "CARD")

    def test_payment_only_allows_inr_currency(self):
        usd = self.env.ref("base.USD")
        with self.assertRaises(UserError) as exception_context:
            self.razorpay_payment_method.start_payment(5.00, usd.id)

        self.assertEqual(exception_context.exception.args[0], "Razorpay terminals are only valid for INR currency.")

    def test_get_success(self):
        mock_response = {
            "status": "AUTHORIZED",
            "messageCode": "P2P_DEVICE_TXN_DONE",
            "txnId": "TXNID",
            "authCode": "AUTHCODE",
            "cardLastFourDigit": "1234",
            "externalRefNumber": "REF",
            "paymentMode": "CARD",
            "paymentCardType": "DEBIT",
            "paymentCardBrand": "VISA",
            "nameOnCard": "Mitchell Admin/",
            "acquirerCode": "ACQUIRER",
            "success": True,
        }
        with MockHTTPClient(method="POST", url="https://www.ezetap.com/api/3.0/p2padapter/status", return_status=200, return_json=mock_response) as mock_request:
            result = self.razorpay_payment_method.get_transaction_status("TEST")
            mock_request.assert_called_once()
            request_body = json.loads(mock_request.calls[0].body)

        self.assertDictEqual(result, {
            "status": "paid",
            "transaction_id": "TEST",
            "card_brand": "VISA",
            "card_no": "1234",
            "card_type": "DEBIT",
            "cardholder_name": "Mitchell Admin",
            "payment_method_authcode": "AUTHCODE",
            "payment_method_issuer_bank": "ACQUIRER",
            "payment_method_payment_mode": "CARD",
            "payment_ref_no": "REF",
        })
        self.assertDictEqual(request_body, {
            "appKey": "KEY",
            "origP2pRequestId": "TEST",
            "username": "USERNAME",
        })

    def test_get_refunded(self):
        mock_response = {
            "status": "AUTHORIZED_REFUNDED",
            "messageCode": "P2P_DEVICE_TXN_DONE",
            "success": True,
        }
        with MockHTTPClient(method="POST", url="https://www.ezetap.com/api/3.0/p2padapter/status", return_status=200, return_json=mock_response) as mock_request:
            result = self.razorpay_payment_method.get_transaction_status("TEST")
            mock_request.assert_called_once()

        self.assertDictEqual(result, {
            "status": "paid",
            "transaction_id": "TEST",
        })

    def test_get_failed(self):
        mock_response = {
            "status": "FAILED",
            "message": "ERROR",
            "success": True,
        }
        with MockHTTPClient(method="POST", url="https://www.ezetap.com/api/3.0/p2padapter/status", return_status=200, return_json=mock_response) as mock_request:
            result = self.razorpay_payment_method.get_transaction_status("TEST")
            mock_request.assert_called_once()

        self.assertDictEqual(result, {
            "status": "failed",
            "error": "ERROR",
            "transaction_id": "TEST",
        })

    def test_get_pending(self):
        mock_response = {
            "messageCode": "P2P_DEVICE_RECEIVED",
            "success": True,
        }
        with MockHTTPClient(method="POST", url="https://www.ezetap.com/api/3.0/p2padapter/status", return_status=200, return_json=mock_response) as mock_request:
            result = self.razorpay_payment_method.get_transaction_status("TEST")
            mock_request.assert_called_once()

        self.assertDictEqual(result, {
            "status": "pending",
            "transaction_id": "TEST",
        })

    def test_cancel(self):
        with MockHTTPClient(method="POST", url="https://www.ezetap.com/api/3.0/p2padapter/cancel", return_status=200, return_json={"success": True}) as mock_request:
            result = self.razorpay_payment_method.cancel_transaction("TEST")
            mock_request.assert_called_once()
            request_body = json.loads(mock_request.calls[0].body)

        self.assertIsInstance(result, dict)
        self.assertDictEqual(request_body, {
            "appKey": "KEY",
            "origP2pRequestId": "TEST",
            "pushTo": {"deviceId": "TID|ezetap_android"},
            "username": "USERNAME",
        })

    def test_reversal_refund(self):
        mock_status_response = {
            "status": "AUTHORIZED",
            "settlementStatus": "SETTLED",
            "txnId": "TEST_TXNID",
            "success": True,
        }
        mock_refund_response = {
            "status": "AUTHORIZED",
            "txnId": "TXNID",
            "authCode": "AUTHCODE",
            "cardLastFourDigit": "1234",
            "externalRefNumber": "REF",
            "paymentMode": "CARD",
            "paymentCardType": "DEBIT",
            "paymentCardBrand": "VISA",
            "nameOnCard": "Mitchell Admin/",
            "acquirerCode": "ACQUIRER",
            "success": True,
        }
        with (
            MockHTTPClient(method="POST", url="https://www.ezetap.com/api/3.0/p2padapter/status", return_status=200, return_json=mock_status_response) as mock_status_request,
            MockHTTPClient(method="POST", url="https://www.ezetap.com/api/2.0/payment/unified/refund", return_status=200, return_json=mock_refund_response) as mock_refund_request,
        ):
            result = self.razorpay_payment_method.start_reversal(5.00, self.currency.id, "TEST", {"payment_uuid": "mockUuid"})
            mock_status_request.assert_called_once()
            mock_refund_request.assert_called_once()
            status_request_body = json.loads(mock_status_request.calls[0].body)
            refund_request_body = json.loads(mock_refund_request.calls[0].body)

        self.assertDictEqual(result, {
            "status": "paid",
            "transaction_id": "TXNID",
            "card_brand": "VISA",
            "card_no": "1234",
            "card_type": "DEBIT",
            "cardholder_name": "Mitchell Admin",
            "payment_method_authcode": "AUTHCODE",
            "payment_method_issuer_bank": "ACQUIRER",
            "payment_method_payment_mode": "CARD",
            "payment_ref_no": "REF",
        })
        self.assertDictEqual(status_request_body, {
            "appKey": "KEY",
            "origP2pRequestId": "TEST",
            "username": "USERNAME",
        })
        self.assertDictEqual(refund_request_body, {
            "appKey": "KEY",
            "amount": 5.0,
            "externalRefNumber": "mockUuid",
            "originalTransactionId": "TEST_TXNID",
            "username": "USERNAME",
        })

    def test_reversal_void(self):
        mock_status_response = {
            "status": "AUTHORIZED",
            "settlementStatus": "PENDING",
            "txnId": "TEST_TXNID",
            "success": True,
        }
        mock_refund_response = {
            "status": "AUTHORIZED",
            "txnId": "TXNID",
            "authCode": "AUTHCODE",
            "cardLastFourDigit": "1234",
            "externalRefNumber": "REF",
            "paymentMode": "CARD",
            "paymentCardType": "DEBIT",
            "paymentCardBrand": "VISA",
            "nameOnCard": "Mitchell Admin/",
            "acquirerCode": "ACQUIRER",
            "success": True,
        }
        with (
            MockHTTPClient(method="POST", url="https://www.ezetap.com/api/3.0/p2padapter/status", return_status=200, return_json=mock_status_response) as mock_status_request,
            MockHTTPClient(method="POST", url="https://www.ezetap.com/api/2.0/payment/void", return_status=200, return_json=mock_refund_response) as mock_refund_request,
        ):
            result = self.razorpay_payment_method.start_reversal(5.00, self.currency.id, "TEST", {"payment_uuid": "mockUuid"})
            mock_status_request.assert_called_once()
            mock_refund_request.assert_called_once()
            status_request_body = json.loads(mock_status_request.calls[0].body)
            refund_request_body = json.loads(mock_refund_request.calls[0].body)

        self.assertDictEqual(result, {
            "status": "paid",
            "transaction_id": "TXNID",
            "card_brand": "VISA",
            "card_no": "1234",
            "card_type": "DEBIT",
            "cardholder_name": "Mitchell Admin",
            "payment_method_authcode": "AUTHCODE",
            "payment_method_issuer_bank": "ACQUIRER",
            "payment_method_payment_mode": "CARD",
            "payment_ref_no": "REF",
        })
        self.assertDictEqual(status_request_body, {
            "appKey": "KEY",
            "origP2pRequestId": "TEST",
            "username": "USERNAME",
        })
        self.assertDictEqual(refund_request_body, {
            "appKey": "KEY",
            "txnId": "TEST_TXNID",
            "username": "USERNAME",
        })

    def test_reversal_partial_void_raises_error(self):
        mock_status_response = {
            "status": "AUTHORIZED",
            "amount": 5.0,
            "settlementStatus": "PENDING",
            "success": True,
        }
        with MockHTTPClient(method="POST", url="https://www.ezetap.com/api/3.0/p2padapter/status", return_status=200, return_json=mock_status_response) as mock_request:
            with self.assertRaises(ValidationError) as exception_context:
                self.razorpay_payment_method.start_reversal(1.00, self.currency.id, "TEST", {"payment_uuid": "mockUuid"})
            mock_request.assert_called_once()

        self.assertEqual(exception_context.exception.args[0], "A partial refund is not allowed because the transaction has not yet been settled.")
