# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import file_open, mute_logger

from odoo.addons.payment.controllers.apple_pay import ApplePayController
from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_paypal import const
from odoo.addons.payment_paypal import utils as paypal_utils
from odoo.addons.payment_paypal.controllers.main import PaypalController
from odoo.addons.payment_paypal.tests.common import PaypalCommon


@tagged("post_install", "-at_install")
class PaypalTest(PaypalCommon, PaymentHttpCommon):
    def test_processing_values(self):
        tx = self._create_transaction(flow="direct")
        with (
            patch(
                "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
                return_value={"id": self.order_id},
            ),
            patch(
                "odoo.addons.payment.utils.generate_access_token",
                new=self._generate_test_access_token,
            ),
        ):
            processing_values = tx._get_processing_values()
        self.assertEqual(processing_values["order_id"], self.order_id)

    def test_apm_rendering_values(self):
        """Test that an alternative payment method redirects the customer to PayPal."""
        bancontact_pm = self.env.ref("payment_paypal.payment_method_bancontact").id
        tx = self._create_transaction(flow="redirect", payment_method_id=bancontact_pm)
        with (
            patch(
                "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
                return_value=self.apm_order_data,
            ),
            patch(
                "odoo.addons.payment.utils.generate_access_token",
                new=self._generate_test_access_token,
            ),
        ):
            processing_values = tx._get_processing_values()
        form_info = self._extract_values_from_html_form(processing_values["redirect_form_html"])
        self.assertEqual(form_info["action"], self.payer_action_url)
        self.assertEqual(form_info["method"], "get")
        self.assertEqual(tx.provider_reference, self.order_id)

    def test_order_payload_values_for_public_user(self):
        """If a payment is made with the public user we need to make sure that the email address is
        not sent to PayPal and that we provide the country code of the company instead."""
        paypal_pm = self.env.ref("payment_paypal.payment_method_paypal").id
        tx = self._create_transaction(
            flow="direct", partner_id=self.public_user.partner_id.id, payment_method_id=paypal_pm
        )
        with patch(
            "odoo.addons.payment.utils.generate_access_token", new=self._generate_test_access_token
        ):
            payload = tx._paypal_prepare_order_payload()
        customer_payload = payload["payment_source"]["paypal"]
        self.assertTrue("email_address" not in customer_payload)
        self.assertEqual(customer_payload["address"]["country_code"], self.company.country_id.code)

    @mute_logger("odoo.addons.payment_paypal.controllers.main")
    def test_complete_order_confirms_transaction(self):
        """Test the processing of a webhook notification."""
        self._disable_process_patcher()
        tx = self._create_transaction("direct")
        normalized_data = paypal_utils.normalize_payment_data(
            self.completed_order, has_capture_data=True
        )
        tx.with_context(payment_safe_write=True)._process(normalized_data)
        self.assertEqual(tx.state, "done")
        self.assertEqual(tx.provider_reference, normalized_data["id"])

    def test_feedback_processing(self):
        self._disable_process_patcher()
        normalized_data = paypal_utils.normalize_payment_data(self.payment_data.get("resource"))

        # Confirmed transaction
        tx = self._create_transaction("direct")
        tx.with_context(payment_safe_write=True)._process(normalized_data)
        self.assertEqual(tx.state, "done")
        self.assertEqual(tx.provider_reference, normalized_data["id"])

        # Pending transaction
        self.reference = "Test Transaction 2"
        tx = self._create_transaction("direct")
        payload = {
            **normalized_data,
            "reference_id": self.reference,
            "status": "PENDING",
            "pending_reason": "multi_currency",
        }
        tx.with_context(payment_safe_write=True)._process(payload)
        self.assertEqual(tx.state, "pending")
        self.assertEqual(tx.state_message, payload["pending_reason"])

    @mute_logger("odoo.addons.payment_paypal.controllers.main")
    def test_webhook_notification_confirms_transaction(self):
        """Test the processing of a webhook notification."""
        self._disable_process_patcher()
        tx = self._create_transaction("direct")
        url = self._build_url(const.WEBHOOK_ROUTE)
        with patch(
            "odoo.addons.payment_paypal.controllers.main.PaypalController"
            "._verify_notification_origin"
        ):
            self._make_json_request(url, data=self.payment_data)
        self._run_processing()
        self.assertEqual(tx.state, "done")

    @mute_logger("odoo.addons.payment_paypal.controllers.main")
    def test_order_declined_webhook_errors_transaction(self):
        """Test that a `CHECKOUT.ORDER.DECLINED` webhook notification errors the transaction."""
        self._disable_process_patcher()
        tx = self._create_transaction("redirect")
        url = self._build_url(const.WEBHOOK_ROUTE)
        with patch(
            "odoo.addons.payment_paypal.controllers.main.PaypalController"
            "._verify_notification_origin"
        ):
            self._make_json_request(url, data=self.declined_notification)
        self._run_processing()
        self.assertEqual(tx.state, "error")
        self.assertEqual(tx.state_message, "The provided payment source cannot be used.")

    @mute_logger("odoo.addons.payment_paypal.controllers.main")
    def test_capture_denied_webhook_updates_tx_error_status(self):
        """Test that a `PAYMENT.CAPTURE.DENIED` webhook notification cancels the transaction.

        The transaction is matched through the order id (`provider_reference`) as the denied capture
        resource does not echo back the shared reference_id.
        """
        self._disable_process_patcher()
        tx = self._create_transaction("redirect")
        self._update_transaction(tx, provider_reference=self.order_id)
        denied_notification = {
            "event_type": "PAYMENT.CAPTURE.DENIED",
            "resource": {
                "id": "8SS60826HT082593F",
                "status": "DECLINED",
                "amount": {"currency_code": self.currency.name, "value": str(self.amount)},
                "supplementary_data": {"related_ids": {"order_id": self.order_id}},
            },
        }
        url = self._build_url(const.WEBHOOK_ROUTE)
        with patch(
            "odoo.addons.payment_paypal.controllers.main.PaypalController"
            "._verify_notification_origin"
        ):
            self._make_json_request(url, data=denied_notification)
        self._run_processing()
        self.assertEqual(tx.state, "error")

    @mute_logger("odoo.addons.payment_paypal.controllers.main")
    def test_webhook_notification_triggers_origin_check(self):
        """Test that receiving a webhook notification triggers an origin check."""
        self._create_transaction("direct")
        url = self._build_url(const.WEBHOOK_ROUTE)
        with patch(
            "odoo.addons.payment_paypal.controllers.main.PaypalController"
            "._verify_notification_origin"
        ) as origin_check_mock:
            self._make_json_request(url, data=self.payment_data)
            self.assertEqual(origin_check_mock.call_count, 1)

    @mute_logger("odoo.addons.payment_paypal.controllers.main", "odoo.http")
    def test_webhook_notification_skips_processing_for_errored_txs(self):
        self._create_transaction("direct")
        PaymentTransaction = self.env.registry["payment.transaction"]
        PaymentProvider = self.env.registry["payment.provider"]
        url = self._build_url(const.WEBHOOK_ROUTE)
        with (
            patch.object(
                PaymentProvider, "_send_api_request", side_effect=ValidationError("Test error")
            ),
            patch.object(PaymentTransaction, "_record") as record_mock,
        ):
            self._make_json_request(url, data=self.payment_data)
            self.assertEqual(record_mock.call_count, 0)

    @mute_logger("odoo.addons.payment_paypal.controllers.main")
    def test_deferred_vaulting_creates_token_from_webhook(self):
        """A wallet vaulted asynchronously (vault.status APPROVED, no vault id) is tokenized from
        the VAULT.PAYMENT-TOKEN.CREATED webhook, correlated through the order id."""
        self._disable_process_patcher()
        paypal_pm = self.env.ref("payment_paypal.payment_method_paypal").id
        tx = self._create_transaction("direct", payment_method_id=paypal_pm, tokenize=True)
        vault_id = "VAULT456"
        approved_capture = {
            "status": "COMPLETED",
            "id": self.order_id,
            "reference_id": self.reference,
            "amount": {"currency_code": self.currency.name, "value": str(self.amount)},
            "payment_source": {"paypal": {"attributes": {"vault": {"status": "APPROVED"}}}},
        }
        tx.with_context(payment_safe_write=True)._process(approved_capture)
        self.assertEqual(tx.state, "done")
        self.assertFalse(tx.token_id, "No token should be created before the vault webhook.")

        notification = {
            "event_type": "VAULT.PAYMENT-TOKEN.CREATED",
            "resource": {
                "id": vault_id,
                "metadata": {"order_id": self.order_id},
                "payment_source": {"paypal": {"email_address": "buyer@example.com"}},
            },
        }
        url = self._build_url(PaypalController._webhook_url)
        with patch(
            "odoo.addons.payment_paypal.controllers.main.PaypalController"
            "._verify_notification_origin"
        ):
            self._make_json_request(url, data=notification)
        self._run_processing()
        tx.invalidate_recordset()
        self.assertTrue(tx.token_id, "The vault webhook should create the token.")
        self.assertEqual(tx.token_id.provider_ref, vault_id)
        self.assertEqual(tx.token_id.payment_details, "buyer@example.com")
        self.assertFalse(tx.tokenize)

    @mute_logger("odoo.addons.payment_paypal.controllers.main")
    def test_paypal_token_payment(self):
        """A customer-present token payment is charged through `_send_payment_request` and recorded
        without any payer action."""
        self._disable_process_patcher()
        paypal_pm = self.env.ref("payment_paypal.payment_method_paypal").id
        token = self._create_token(payment_method_id=paypal_pm, provider_ref="VAULT-TOKEN-1")
        tx = self._create_transaction("token", payment_method_id=paypal_pm, token_id=token.id)
        # PayPal returns a minimal representation of the completed order: the amount and the final
        # status live on the capture, not on the purchase unit.
        capture_id = "CAPTURE-1"
        completed_order = {
            "id": self.order_id,
            "status": "COMPLETED",
            "payment_source": {"paypal": {"account_id": "59XDVNACRAZZJ"}},
            "purchase_units": [
                {
                    "reference_id": self.reference,
                    "payments": {
                        "captures": [
                            {
                                "id": capture_id,
                                "status": "COMPLETED",
                                "amount": {
                                    "currency_code": self.currency.name,
                                    "value": str(self.amount),
                                },
                            }
                        ]
                    },
                }
            ],
        }
        with (
            patch(
                "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
                return_value=completed_order,
            ),
            patch(
                "odoo.addons.payment.utils.generate_access_token",
                new=self._generate_test_access_token,
            ),
        ):
            tx._charge_with_token()
        payment_data = self.env["payment.data"].search([("transaction_id", "=", tx.id)])
        self.assertTrue(payment_data)
        self.assertEqual(
            payment_data.payload["amount"],
            {"currency_code": self.currency.name, "value": str(self.amount)},
            "The amount should be normalized from the capture embedded in the order.",
        )

        tx.with_context(payment_safe_write=True)._process(payment_data.payload)
        self.assertEqual(tx.state, "done")
        self.assertEqual(tx.provider_reference, capture_id)
        with patch(
            "odoo.addons.payment.utils.generate_access_token", new=self._generate_test_access_token
        ):
            payment_source = tx._paypal_prepare_order_payload()["payment_source"]["paypal"]
        self.assertNotIn("stored_credential", payment_source)

    def test_access_token_is_fetched_when_expiry_is_unset(self):
        self.paypal.paypal_access_token_expiry = False
        self.paypal.paypal_access_token = "old_token"
        with patch.object(
            self.env.registry["payment.provider"],
            "_send_api_request",
            return_value={"access_token": "new_token", "expires_in": 3600},
        ):
            access_token = self.paypal._paypal_fetch_access_token()
        self.assertEqual(access_token, "new_token")

    def test_complete_delivery_address_is_provided(self):
        if "sale.order" not in self.env:
            self.skipTest("Skipping shipping address test because sale is not installed.")

        delivery_partner = self.env["res.partner"].create({
            "name": "Norbert Buyer",
            "type": "delivery",
            "parent_id": self.partner.id,
            "street": "Avenue Louise 54",
            "city": "Brussels",
            "zip": "1050",
            "country_id": self.country_belgium.id,
        })
        product = self.env["product.product"].create({"name": "$5", "list_price": 5.0})
        order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "partner_invoice_id": self.partner.id,
            "partner_shipping_id": delivery_partner.id,
            "order_line": [Command.create({"product_id": product.id})],
        })
        paypal_pm = self.env.ref("payment_paypal.payment_method_paypal").id
        tx = self._create_transaction(
            flow="direct", sale_order_ids=[Command.set(order.ids)], payment_method_id=paypal_pm
        )
        with patch(
            "odoo.addons.payment.utils.generate_access_token", new=self._generate_test_access_token
        ):
            payload = tx._paypal_prepare_order_payload()
        self.assertEqual(
            payload["payment_source"]["paypal"]["experience_context"]["shipping_preference"],
            "SET_PROVIDED_ADDRESS",
            "Address should be provided when possible",
        )
        self.assertDictEqual(
            payload["purchase_units"][0]["shipping"]["address"],
            {
                "address_line_1": delivery_partner.street,
                "postal_code": delivery_partner.zip,
                "admin_area_2": delivery_partner.city,
                "country_code": delivery_partner.country_code,
            },
        )

    def test_delivery_address_missing_required_state_is_not_provided(self):
        if "sale.order" not in self.env:
            self.skipTest("Skipping shipping address test because sale is not installed.")

        delivery_partner = self.env["res.partner"].create({
            "name": "Norbert Buyer",
            "type": "delivery",
            "parent_id": self.partner.id,
            "street": "40 Wall Street",
            "city": "New York City",
            "zip": "10005",
            "country_id": self.env.ref("base.us").id,
        })
        product = self.env["product.product"].create({"name": "$5", "list_price": 5.0})
        order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "partner_invoice_id": self.partner.id,
            "partner_shipping_id": delivery_partner.id,
            "order_line": [Command.create({"product_id": product.id})],
        })
        paypal_pm = self.env.ref("payment_paypal.payment_method_paypal").id
        tx = self._create_transaction(
            flow="direct", sale_order_ids=[Command.set(order.ids)], payment_method_id=paypal_pm
        )
        with patch(
            "odoo.addons.payment.utils.generate_access_token", new=self._generate_test_access_token
        ):
            payload = tx._paypal_prepare_order_payload()
        self.assertEqual(
            (
                payload["payment_source"]["paypal"]["experience_context"]["shipping_preference"],
                "shipping" in payload["purchase_units"][0],
            ),
            ("NO_SHIPPING", False),
        )

    def test_delivery_address_state_is_provided_as_admin_area(self):
        if "sale.order" not in self.env:
            self.skipTest("Skipping shipping address test because sale is not installed.")

        delivery_partner = self.env["res.partner"].create({
            "name": "Norbert Buyer",
            "type": "delivery",
            "parent_id": self.partner.id,
            "street": "40 Wall Street",
            "city": "New York City",
            "zip": "10005",
            "state_id": self.env.ref("base.state_us_27").id,
            "country_id": self.env.ref("base.us").id,
        })
        product = self.env["product.product"].create({"name": "$5", "list_price": 5.0})
        order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "partner_invoice_id": self.partner.id,
            "partner_shipping_id": delivery_partner.id,
            "order_line": [Command.create({"product_id": product.id})],
        })
        paypal_pm = self.env.ref("payment_paypal.payment_method_paypal").id
        tx = self._create_transaction(
            flow="direct", sale_order_ids=[Command.set(order.ids)], payment_method_id=paypal_pm
        )
        with patch(
            "odoo.addons.payment.utils.generate_access_token", new=self._generate_test_access_token
        ):
            payload = tx._paypal_prepare_order_payload()
        self.assertEqual(
            payload["purchase_units"][0]["shipping"]["address"]["admin_area_1"],
            delivery_partner.state_id.code,
        )

    def test_items_payload_with_taxes_included_amounts(self):
        """Test that items are sent with their taxes included unit amounts and the item total."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="direct", amount=23.0)
        line_items = {"line": {"name": "Chair", "description": "", "quantity": 2, "total": 23.0}}
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            payload = tx._paypal_prepare_line_items_payload()
        item = payload["items"][0]
        self.assertEqual((item["quantity"], item["unit_amount"]["value"]), ("2", "11.50"))
        self.assertEqual(payload["amount"]["breakdown"]["item_total"]["value"], "23.0")

    def test_items_payload_falls_back_to_single_quantity(self):
        """Test that an item with a fractional quantity is sent with a quantity of 1."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="direct", amount=10.0)
        line_items = {"line": {"name": "Desk", "description": "", "quantity": 1.5, "total": 10.0}}
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            item = tx._paypal_prepare_line_items_payload()["items"][0]
        self.assertEqual((item["quantity"], item["unit_amount"]["value"]), ("1", "10.00"))

    def test_no_items_with_negative_line(self):
        """Test that no items are sent when a line item is negative."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="direct", amount=15.0)
        line_items = {
            "line": {"name": "Desk", "description": "", "quantity": 1, "total": 20.0},
            "discount": {"name": "Promo", "description": "", "quantity": 1, "total": -5.0},
        }
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            payload = tx._paypal_prepare_line_items_payload()
        self.assertNotIn("items", payload)
        self.assertNotIn("breakdown", payload["amount"])

    def test_no_items_with_nameless_line(self):
        """Test that no items are sent when a line item has no name."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="direct", amount=10.0)
        line_items = {"line": {"name": "", "description": "", "quantity": 1, "total": 10.0}}
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            payload = tx._paypal_prepare_line_items_payload()
        self.assertNotIn("items", payload)
        self.assertNotIn("breakdown", payload["amount"])

    def test_no_items_for_partial_payment(self):
        """Test that no items are sent when they do not add up to the transaction amount."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="direct", amount=10.0)
        line_items = {"line": {"name": "Desk", "description": "", "quantity": 1, "total": 20.0}}
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            payload = tx._paypal_prepare_line_items_payload()
        self.assertNotIn("items", payload)
        self.assertNotIn("breakdown", payload["amount"])

    def test_apple_pay_domain_association_file_is_served_when_apple_pay_is_enabled(self):
        """Test that PayPal's domain association file is served when Apple Pay is enabled."""
        self.env.ref("payment_paypal.payment_method_apple_pay").active = True
        response = self._make_http_get_request(
            self._build_url(ApplePayController._domain_association_url)
        )
        with file_open(
            "payment_paypal/static/files/sandbox-apple-developer-merchantid-domain-association"
        ) as f:
            self.assertEqual(response.text, f.read())

    def test_apple_pay_domain_association_file_is_not_served_when_apple_pay_is_disabled(self):
        """Test that no domain association file is served when Apple Pay is disabled on PayPal."""
        self.env.ref("payment_paypal.payment_method_apple_pay").active = False
        response = self._make_http_get_request(
            self._build_url(ApplePayController._domain_association_url)
        )
        self.assertEqual(response.status_code, 404)
