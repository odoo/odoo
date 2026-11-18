# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_worldline import const
from odoo.addons.payment_worldline.controllers.main import WorldlineController
from odoo.addons.payment_worldline.tests.common import WorldlineCommon


@tagged("post_install", "-at_install")
class WorldlineTest(WorldlineCommon, PaymentHttpCommon):
    @mute_logger("odoo.addons.payment_worldline.controllers.main")
    def _webhook_notification_flow(self, payload):
        """Send a notification to the webhook, ignore the signature, and check the response."""
        url = self._build_url(WorldlineController._webhook_url)
        with patch("odoo.addons.payment.utils.verify_signature"):
            response = self._make_json_request(url, data=payload)
        self.assertEqual(response.json(), "", msg="The webhook should always respond ''.")
        self._run_processing()

    @mute_logger("odoo.addons.payment_worldline.controllers.main")
    def test_webhook_notification_confirms_transaction(self):
        """Test the processing of a webhook notification."""
        self._disable_process_patcher()
        tx = self._create_transaction("redirect")
        self.assertFalse(tx.tokenize, "No token should be asked.")
        self._webhook_notification_flow(self.payment_data)
        self.assertFalse(tx.token_id, "No token should be created.")
        self.assertEqual(tx.state, "done")
        self.assertEqual(tx.provider_reference, "1234567890")

    @mute_logger("odoo.addons.payment_worldline.controllers.main")
    def test_webhook_notification_creates_token(self):
        """Test the processing of a webhook notification when creating a token."""
        self._disable_process_patcher()
        tx = self._create_transaction("redirect", tokenize=True)
        self.assertTrue(tx.tokenize, "A token should be asked.")
        self._webhook_notification_flow(self.payment_data)
        self.assertEqual(tx.state, "done")
        self.assertFalse(tx.tokenize, "No token should be asked any more.")
        self.assertTrue(tx.token_id, "A token should have been created and linked to the tx.")
        self.assertEqual(tx.token_id.provider_ref, "whateverToken")
        self.assertEqual(tx.token_id.payment_details, "4242")

    @mute_logger("odoo.addons.payment_worldline.controllers.main")
    def test_failed_webhook_notification_set_tx_as_error_1(self):
        """Test the processing of a webhook notification for a failed transaction."""
        self._disable_process_patcher()
        tx = self._create_transaction("redirect")
        test = self.payment_data_insufficient_funds
        self._webhook_notification_flow(test)
        self.assertEqual(tx.state, "error")
        self.assertEqual(tx.state_message, "Transaction declined with error code 30511001.")

    @mute_logger("odoo.addons.payment_worldline.controllers.main")
    def test_failed_webhook_notification_set_tx_as_error_2(self):
        """Test the processing of a webhook notification for a failed transaction."""
        self._disable_process_patcher()
        tx = self._create_transaction("redirect")
        test = self.payment_data_expired_card
        self._webhook_notification_flow(test)
        self.assertEqual(tx.state, "error")
        self.assertEqual(tx.state_message, "Transaction declined with error code 30331001.")

    @mute_logger("odoo.addons.payment_worldline.controllers.main")
    def test_failed_webhook_notification_set_tx_as_cancel(self):
        """Test the processing of a webhook notification for a cancelled transaction."""
        self._disable_process_patcher()
        tx = self._create_transaction("redirect")
        test = {
            "payment": {
                "paymentOutput": self.payment_data["payment"]["paymentOutput"],
                "hostedCheckoutSpecificOutput": {"hostedCheckoutId": "123456789"},
                "status": "CANCELLED",
                "statusOutput": {"errors": [{"errorCode": "30171001"}]},
            }
        }
        self._webhook_notification_flow(test)
        self.assertEqual(tx.state, "cancel")
        self.assertEqual(tx.state_message, "Transaction cancelled with error code 30171001.")

    def test_shopping_cart_payload_with_taxes_included_unit_prices(self):
        """Test that the items are sent with their taxes included unit prices in minor units."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="redirect", amount=23.0)
        line_items = {
            "line": {
                "name": "Chair",
                "description": "",
                "sku": "CHAIR",
                "quantity": 2,
                "total": 23.0,
            }
        }
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            payload = tx._worldline_prepare_shopping_cart_payload()
        self.assertDictEqual(
            payload,
            {
                "shoppingCart": {
                    "items": [
                        {
                            "amountOfMoney": {"amount": 2300, "currencyCode": tx.currency_id.name},
                            "invoiceData": {"description": "Chair"},
                            "orderLineDetails": {
                                "productName": "Chair",
                                "productPrice": 1150,
                                "quantity": 2,
                                "productCode": "CHAIR",
                            },
                        }
                    ]
                }
            },
        )

    def test_shopping_cart_payload_falls_back_to_single_quantity(self):
        """Test that an item with an unsupported quantity is sent with a quantity of 1."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="redirect", amount=20.0)
        line_items = {
            "decimal": {"name": "Fabric", "description": "", "quantity": 1.5, "total": 10.0},
            "too_many": {
                "name": "Screw",
                "description": "",
                "quantity": const.MAX_ITEM_QUANTITY + 1,
                "total": 10.0,
            },
        }
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            items = tx._worldline_prepare_shopping_cart_payload()["shoppingCart"]["items"]
        self.assertListEqual(
            [
                (item["orderLineDetails"]["quantity"], item["orderLineDetails"]["productPrice"])
                for item in items
            ],
            [(1, 1000), (1, 1000)],
        )

    def test_no_shopping_cart_with_negative_line(self):
        """Test that no items are sent when a line item is negative."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="redirect", amount=15.0)
        line_items = {
            "line": {"name": "Desk", "description": "", "quantity": 1, "total": 20.0},
            "discount": {"name": "Promo", "description": "", "quantity": 1, "total": -5.0},
        }
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            self.assertDictEqual(tx._worldline_prepare_shopping_cart_payload(), {})

    def test_no_shopping_cart_with_nameless_line(self):
        """Test that no items are sent when a line item has no name."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="redirect", amount=15.0)
        line_items = {"line": {"name": "", "description": "", "quantity": 1, "total": 15.0}}
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            self.assertDictEqual(tx._worldline_prepare_shopping_cart_payload(), {})

    def test_no_shopping_cart_for_partial_payment(self):
        """Test that no items are sent when they do not add up to the transaction amount."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="redirect", amount=15.0)
        line_items = {"line": {"name": "Desk", "description": "", "quantity": 1, "total": 20.0}}
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            self.assertDictEqual(tx._worldline_prepare_shopping_cart_payload(), {})
