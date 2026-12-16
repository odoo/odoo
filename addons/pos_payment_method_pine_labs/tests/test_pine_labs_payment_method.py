import json

from odoo.exceptions import UserError
from odoo.tests.common import HttpCase, MockHTTPClient, mute_logger


class TestPineLabsPaymentMethod(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.pine_labs_payment_method = cls.env["pos.electronic.payment"].create({
            "name": "Pine Labs",
            "payment_provider": "pine_labs",
            "pine_labs_allowed_payment_mode": "all",
            "pine_labs_client": "CLIENT",
            "pine_labs_merchant": "MERCHANT",
            "pine_labs_security_token": "TOKEN",
            "pine_labs_store": "STORE",
            "integration_type": "terminal",
        })
        cls.currency = cls.env.ref("base.INR")

    @mute_logger("odoo.addons.pos_payment_method_pine_labs.models.pine_labs_pos_request")
    def test_payment(self):
        mock_response = {
            "ResponseCode": 0,
            "ResponseMessage": "APPROVED",
            "PlutusTransactionReferenceID": "TEST",
        }
        with MockHTTPClient(method="POST", url="https://www.plutuscloudservice.in:8201/API/CloudBasedIntegration/V1/UploadBilledTransaction", return_status=200, return_json=mock_response) as mock_request:
            result = self.pine_labs_payment_method.start_payment(5.00, self.currency.id, {"payment_uuid": "mockUuid"})
            mock_request.assert_called_once()
            request_body = json.loads(mock_request.calls[0].body)

        self.assertDictEqual(result, {"transaction_id": "TEST/500", "status": "pending"})
        self.assertDictEqual(request_body, {
            "Amount": 500,
            "AllowedPaymentMode": 0,
            "AutoCancelDurationInMinutes": 10,
            "ClientID": "CLIENT",
            "MerchantID": "MERCHANT",
            "SecurityToken": "TOKEN",
            "SequenceNumber": 1,
            "StoreID": "STORE",
            "TransactionNumber": "mockUuid",
        })

    @mute_logger("odoo.addons.pos_payment_method_pine_labs.models.pine_labs_pos_request")
    def test_payment_error(self):
        mock_response = {
            "ResponseCode": -1,
            "ResponseMessage": "ERROR",
        }
        with MockHTTPClient(method="POST", url="https://www.plutuscloudservice.in:8201/API/CloudBasedIntegration/V1/UploadBilledTransaction", return_status=200, return_json=mock_response) as mock_request:
            result = self.pine_labs_payment_method.start_payment(5.00, self.currency.id, {"payment_uuid": "mockUuid"})
            mock_request.assert_called_once()

        self.assertDictEqual(result, {"error": "ERROR", "status": "failed"})

    @mute_logger("odoo.addons.pos_payment_method_pine_labs.models.pine_labs_pos_request")
    def test_payment_modes(self):
        mock_response = {
            "ResponseCode": 0,
            "ResponseMessage": "APPROVED",
            "PlutusTransactionReferenceID": "TEST",
        }
        with MockHTTPClient(method="POST", url="https://www.plutuscloudservice.in:8201/API/CloudBasedIntegration/V1/UploadBilledTransaction", return_status=200, return_json=mock_response) as mock_request:
            self.pine_labs_payment_method.pine_labs_allowed_payment_mode = "card"
            self.pine_labs_payment_method.start_payment(5.00, self.currency.id)
            self.pine_labs_payment_method.pine_labs_allowed_payment_mode = "upi"
            self.pine_labs_payment_method.start_payment(5.00, self.currency.id)
            mock_request.assert_called(2)
            request_body_1 = json.loads(mock_request.calls[0].body)
            request_body_2 = json.loads(mock_request.calls[1].body)

        self.assertEqual(request_body_1["AllowedPaymentMode"], 1)
        self.assertEqual(request_body_2["AllowedPaymentMode"], 10)

    def test_payment_only_allows_inr_currency(self):
        usd = self.env.ref("base.USD")
        with self.assertRaises(UserError) as exception_context:
            self.pine_labs_payment_method.start_payment(5.00, usd.id)

        self.assertEqual(exception_context.exception.args[0], "Pine Labs terminals are only valid for INR currency.")

    @mute_logger("odoo.addons.pos_payment_method_pine_labs.models.pine_labs_pos_request")
    def test_get_success(self):
        mock_response = {
            "ResponseCode": 0,
            "TransactionData": [
                {"Tag": "Acquirer Name", "Value": "ACQUIRER"},
                {"Tag": "ApprovalCode", "Value": "APPROVAL"},
                {"Tag": "Card Holder Name", "Value": "Mitchell Admin"},
                {"Tag": "Card Number", "Value": "1234 5678"},
                {"Tag": "Card Type", "Value": "VISA"},
                {"Tag": "PaymentMode", "Value": "CARD"},
            ],
        }
        with MockHTTPClient(method="POST", url="https://www.plutuscloudservice.in:8201/API/CloudBasedIntegration/V1/GetCloudBasedTxnStatus", return_status=200, return_json=mock_response) as mock_request:
            result = self.pine_labs_payment_method.get_transaction_status("TEST/500")
            mock_request.assert_called_once()
            request_body = json.loads(mock_request.calls[0].body)

        self.assertDictEqual(result, {
            "status": "paid",
            "transaction_id": "TEST/500",
            "final_transaction_id": "TEST",
            "card_no": "5678",
            "card_brand": "VISA",
            "cardholder_name": "Mitchell Admin",
            "payment_method_authcode": "APPROVAL",
            "payment_method_issuer_bank": "ACQUIRER",
            "payment_method_payment_mode": "CARD",
        })
        self.assertDictEqual(request_body, {
            "ClientID": "CLIENT",
            "MerchantID": "MERCHANT",
            "SecurityToken": "TOKEN",
            "StoreID": "STORE",
            "PlutusTransactionReferenceID": "TEST",
        })

    @mute_logger("odoo.addons.pos_payment_method_pine_labs.models.pine_labs_pos_request")
    def test_get_failed(self):
        mock_response = {
            "ResponseCode": -1,
            "ResponseMessage": "ERROR",
        }
        with MockHTTPClient(method="POST", url="https://www.plutuscloudservice.in:8201/API/CloudBasedIntegration/V1/GetCloudBasedTxnStatus", return_status=200, return_json=mock_response) as mock_request:
            result = self.pine_labs_payment_method.get_transaction_status("TEST")
            mock_request.assert_called_once()

        self.assertDictEqual(result, {
            "status": "failed",
            "error": "ERROR",
            "transaction_id": "TEST",
        })

    @mute_logger("odoo.addons.pos_payment_method_pine_labs.models.pine_labs_pos_request")
    def test_get_pending(self):
        mock_response = {
            "ResponseCode": 1001,
        }
        with MockHTTPClient(method="POST", url="https://www.plutuscloudservice.in:8201/API/CloudBasedIntegration/V1/GetCloudBasedTxnStatus", return_status=200, return_json=mock_response) as mock_request:
            result = self.pine_labs_payment_method.get_transaction_status("TEST")
            mock_request.assert_called_once()

        self.assertDictEqual(result, {
            "status": "pending",
            "transaction_id": "TEST",
        })

    @mute_logger("odoo.addons.pos_payment_method_pine_labs.models.pine_labs_pos_request")
    def test_cancel(self):
        mock_response = {
            "ResponseCode": 0,
            "ResponseMessage": "APPROVED",
        }
        with MockHTTPClient(method="POST", url="https://www.plutuscloudservice.in:8201/API/CloudBasedIntegration/V1/CancelTransactionForced", return_status=200, return_json=mock_response) as mock_request:
            result = self.pine_labs_payment_method.cancel_transaction("TEST/500")
            mock_request.assert_called_once()
            request_body = json.loads(mock_request.calls[0].body)

        self.assertIsInstance(result, dict)
        self.assertDictEqual(request_body, {
            "Amount": "500",
            "ClientID": "CLIENT",
            "ConfirmationRequired": True,
            "MerchantID": "MERCHANT",
            "PlutusTransactionReferenceID": "TEST",
            "SecurityToken": "TOKEN",
            "StoreID": "STORE",
            "TakeToHomeScreen": True,
        })
