import base64
import json
from datetime import timedelta
from unittest.mock import patch

import freezegun

from odoo.tests.common import HttpCase, MockHTTPClient
from odoo.tools import hash_sign


class TestSafaricomPaymentMethod(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.safaricom_payment_method = cls.env["pos.electronic.payment"].create({
            "name": "Safaricom",
            "payment_provider": "safaricom",
            "safaricom_business_short_code": "SHORT",
            "safaricom_consumer_key": "KEY",
            "safaricom_consumer_secret": "SECRET",
            "safaricom_passkey": "PASSKEY",
            "safaricom_paybill_number": "BILL",
            "safaricom_till_number": "TILL",
            "safaricom_payment_type": "mpesa_express",
            "safaricom_identifier_type": "till",
            "integration_type": "terminal",
        })
        cls.currency = cls.env.company.currency_id

    def _check_basic_auth(self, req):
        expected = base64.b64encode(b"KEY:SECRET").decode()
        self.assertEqual(req.headers["Authorization"], f"Basic {expected}")

    def _check_token_auth(self, req):
        self.assertEqual(req.headers["Authorization"], "Bearer TOKEN")

    @freezegun.freeze_time("2020-01-01")
    def test_mpesa_till_payment(self):
        with (
            MockHTTPClient("https://api.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials", method="GET", return_json={"access_token": "TOKEN"}, side_effect=self._check_basic_auth),
            MockHTTPClient("https://api.safaricom.co.ke/mpesa/stkpush/v1/processrequest", method="POST", return_json={"ResponseCode": "0", "CheckoutRequestID": "ABC", "MerchantRequestID": "123"}, side_effect=self._check_token_auth) as mock_request,
        ):
            result = self.safaricom_payment_method.start_payment(5.00, self.currency.id, {"phone_number": "254"})
            request_body = json.loads(mock_request.calls[0].body)

        expected_password = base64.b64encode(b"SHORTPASSKEY20200101000000").decode()
        expected_payload = hash_sign(self.safaricom_payment_method.sudo().env, "pos_safaricom", {"payment_method_id": self.safaricom_payment_method.id}, expiration_hours=6)
        expected_body = {
            "AccountReference": "POS Payment",
            "Amount": 5,
            "BusinessShortCode": "SHORT",
            "CallBackURL": f"{self.base_url()}/pos_safaricom/callback?payload={expected_payload}",
            "PartyA": "254",
            "PartyB": "TILL",
            "Password": expected_password,
            "PhoneNumber": "254",
            "Timestamp": "20200101000000",
            "TransactionDesc": "POS Payment",
            "TransactionType": "CustomerBuyGoodsOnline",
        }

        self.assertDictEqual(request_body, expected_body)
        self.assertEqual(result["status"], "pending")
        self.assertEqual(result["transaction_id"], "ABC/123")

    def test_mpesa_bill_payment(self):
        self.safaricom_payment_method.safaricom_identifier_type = "paybill"
        with (
            MockHTTPClient("https://api.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials", method="GET", return_json={"access_token": "TOKEN"}, side_effect=self._check_basic_auth),
            MockHTTPClient("https://api.safaricom.co.ke/mpesa/stkpush/v1/processrequest", method="POST", return_json={"ResponseCode": "0", "CheckoutRequestID": "ABC", "MerchantRequestID": "123"}, side_effect=self._check_token_auth) as mock_request,
        ):
            self.safaricom_payment_method.start_payment(5.00, self.currency.id, {"phone_number": "254"})
            request_body = json.loads(mock_request.calls[0].body)

        self.assertEqual(request_body["TransactionType"], "CustomerPayBillOnline")
        self.assertEqual(request_body["PartyB"], "BILL")

    def test_lipa_till_payment(self):
        self.safaricom_payment_method.safaricom_payment_type = "lipa_na_mpesa"
        with (
            MockHTTPClient("https://api.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials", method="GET", return_json={"access_token": "TOKEN"}, side_effect=self._check_basic_auth),
            MockHTTPClient("https://api.safaricom.co.ke/mpesa/qrcode/v1/generate", method="POST", return_json={"QRCode": "mockQr"}, side_effect=self._check_token_auth) as mock_request,
        ):
            result = self.safaricom_payment_method.start_payment(5.00, self.currency.id, {"payment_uuid": "reallyLongMockUuidToTestTrimming"})
            request_body = json.loads(mock_request.calls[0].body)

        expected_body = {
            "MerchantName": self.env.company.name,
            "RefNo": "reallyLongMockUuidToTestT",
            "Amount": 5,
            "TrxCode": "BG",
            "CPI": "TILL",
            "Size": "300",
        }

        self.assertDictEqual(request_body, expected_body)
        self.assertEqual(result["status"], "pending")
        self.assertEqual(result["transaction_id"], "reallyLongMockUuidToTestT")
        self.assertEqual(result["qr_code_img"], "data:image/png;base64,mockQr")

    def test_lipa_bill_payment(self):
        self.safaricom_payment_method.safaricom_payment_type = "lipa_na_mpesa"
        self.safaricom_payment_method.safaricom_identifier_type = "paybill"
        with (
            MockHTTPClient("https://api.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials", method="GET", return_json={"access_token": "TOKEN"}, side_effect=self._check_basic_auth),
            MockHTTPClient("https://api.safaricom.co.ke/mpesa/qrcode/v1/generate", method="POST", return_json={"QRCode": "mockQr"}, side_effect=self._check_token_auth) as mock_request,
        ):
            self.safaricom_payment_method.start_payment(5.00, self.currency.id, {"payment_uuid": "mockUuid"})
            request_body = json.loads(mock_request.calls[0].body)

        self.assertEqual(request_body["CPI"], "BILL")

    def test_webhook_confirmation_notifies_bus(self):
        payload = hash_sign(self.safaricom_payment_method.sudo().env, "pos_safaricom", {"payment_method_id": self.safaricom_payment_method.id})
        body = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": "ABC",
                    "MerchantRequestID": "123",
                    "ResultCode": 0,
                    "CallbackMetadata": {"Item": [
                        {"Name": "MpesaReceiptNumber", "Value": "RECEIPT"},
                        {"Name": "PhoneNumber", "Value": "12345"},
                    ]},
                },
            },
        }
        with patch("odoo.addons.pos_payment_method.models.pos_electronic_payment.PosElectronicPayment._notify") as mock_notify:
            response = self.url_open(f"/pos_safaricom/callback?payload={payload}", json=body)
            response_body = response.json()

        mock_notify.assert_called_once_with("ABC/123", {"status": "paid", "final_transaction_id": "RECEIPT", "cardholder_name": "12345", "card_type": "M-Pesa"})
        self.assertDictEqual(response_body, {"ResultCode": "0", "ResultDesc": "Accepted"})

    def test_webhook_with_expired_payload_does_not_notify_bus(self):
        payload = hash_sign(self.safaricom_payment_method.sudo().env, "pos_safaricom", {"payment_method_id": self.safaricom_payment_method.id}, expiration=timedelta(hours=-1))
        body = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": "ABC",
                    "MerchantRequestID": "123",
                    "ResultCode": 0,
                    "CallbackMetadata": {"Item": [
                        {"Name": "MpesaReceiptNumber", "Value": "RECEIPT"},
                        {"Name": "PhoneNumber", "Value": "12345"},
                    ]},
                },
            },
        }
        with patch("odoo.addons.pos_payment_method.models.pos_electronic_payment.PosElectronicPayment._notify") as mock_notify:
            response = self.url_open(f"/pos_safaricom/callback?payload={payload}", json=body)
            response_body = response.json()

        mock_notify.assert_not_called()
        self.assertDictEqual(response_body, {"ResultCode": "1", "ResultDesc": "Error processing callback"})

    def test_webhook_c2b_validation(self):
        payload = hash_sign(self.safaricom_payment_method.sudo().env, "pos_safaricom", {"payment_method_id": self.safaricom_payment_method.id})
        response = self.url_open(f"/c2b/validation/callback?payload={payload}", json={"TransID": "123"})
        response_body = response.json()

        self.assertDictEqual(response_body, {"ResultCode": "0", "ResultDesc": "Accepted"})

    def test_webhook_c2b_confirmation_creates_lipa_record(self):
        payload = hash_sign(self.safaricom_payment_method.sudo().env, "pos_safaricom", {"payment_method_id": self.safaricom_payment_method.id})
        body = {
            "TransID": "123",
            "TransAmount": "5.00",
            "MSISDN": "mockMsisdn",
            "FirstName": "Mitchell",
            "MiddleName": "Odoo",
            "LastName": "Admin",
        }
        response = self.url_open(f"/c2b/confirmation/callback?payload={payload}", json=body)
        response_body = response.json()

        self.assertDictEqual(response_body, {"ResultCode": "0", "ResultDesc": "Accepted"})
        new_record = self.env["transaction.lipa.na.mpesa"].search([
            ("trans_id", "=", "123"),
            ("name", "=", "Mitchell Odoo Admin"),
            ("number", "=", "mockMsisdn"),
            ("amount", "=", 5),
        ]).exists()
        self.assertEqual(len(new_record), 1)

    def test_lipa_record_deleted_on_confirmation(self):
        transaction = self.env["transaction.lipa.na.mpesa"].create({
            "trans_id": "123",
            "name": "Mitchell Odoo Admin",
            "number": "mockMsisdn",
            "amount": 5,
        })

        self.safaricom_payment_method.safaricom_mark_transaction_used(transaction.id)

        deleted_record = self.env["transaction.lipa.na.mpesa"].browse(transaction.id).exists()
        self.assertEqual(len(deleted_record), 0)
