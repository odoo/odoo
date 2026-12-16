from odoo.tests.common import MockHTTPClient, TransactionCase


class TestVivaPaymentMethod(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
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

    def test_get_status_app2app_success(self):
        with (
            MockHTTPClient(method="GET", url="https://www.vivapayments.com/api/transactions/TEST", return_json={"Transactions": [{
                "StatusId": "F",
                "TipAmount": 1.5,
                "CreditCard": {
                    "Number": "1234",
                    "CardType": {
                        "Name": "VISA",
                    },
                },
            }]}) as mock_request
        ):
            result = self.viva_electronic_payment.get_transaction_status("app2app/TEST")
            mock_request.assert_called_once()

        self.assertDictEqual(result, {"status": "paid", "transaction_id": "app2app/TEST", "card_no": "1234", "card_brand": "VISA", "tip_amount": 1.5})

    def test_get_status_app2app_not_found(self):
        with (
            MockHTTPClient(method="GET", url="https://www.vivapayments.com/api/transactions/TEST", return_json={"Transactions": []}) as mock_request
        ):
            result = self.viva_electronic_payment.get_transaction_status("app2app/TEST")
            mock_request.assert_called_once()

        self.assertDictEqual(result, {"status": "failed", "transaction_id": "app2app/TEST", "error": "Viva.com transaction not found."})

    def test_get_status_app2app_failed(self):
        with (
            MockHTTPClient(method="GET", url="https://www.vivapayments.com/api/transactions/TEST", return_json={"Transactions": [{
                "StatusId": "X",
            }]}) as mock_request
        ):
            result = self.viva_electronic_payment.get_transaction_status("app2app/TEST")
            mock_request.assert_called_once()

        self.assertDictEqual(result, {"status": "failed", "transaction_id": "app2app/TEST", "error": "The payment failed or was cancelled."})
