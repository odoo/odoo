# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
from unittest.mock import patch

import requests
from werkzeug.urls import url_encode

from odoo.tests import tagged
from odoo.tools import file_open, mute_logger
from odoo.tools.urls import urljoin as url_join

from odoo.addons.payment.const import SENSITIVE_KEYS as PAYMENT_SENSITIVE_KEYS
from odoo.addons.payment.controllers.apple_pay import ApplePayController
from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_stripe import const
from odoo.addons.payment_stripe.controllers.main import StripeController
from odoo.addons.payment_stripe.tests.common import StripeCommon


@tagged("post_install", "-at_install")
class StripeTest(StripeCommon, PaymentHttpCommon):
    def test_processing_values(self):
        dummy_client_secret = "pi_123456789_secret_dummy_123456789"
        tx = self._create_transaction(flow="direct")  # We don't really care what the flow is here.

        with (
            patch.object(
                type(self.env["payment.transaction"]),
                "_stripe_create_intent",
                return_value={"client_secret": dummy_client_secret},
            ),
            mute_logger("odoo.addons.payment.models.payment_transaction"),
        ):
            processing_values = tx._get_processing_values()

        self.assertEqual(processing_values["client_secret"], dummy_client_secret)

        base_url = self.provider.get_base_url()
        return_url = url_join(
            base_url, f"{StripeController._return_url}?{url_encode({'reference': tx.reference})}"
        )
        self.assertEqual(processing_values["return_url"], return_url)

    @mute_logger("odoo.addons.payment_stripe.models.payment_transaction")
    def test_tx_state_after_send_capture_request(self):
        self._disable_process_patcher()
        self.provider.payment_method_ids.active = False  # TODO VCHU: remove in master
        self.provider.capture_manually = True
        tx = self._create_transaction("direct", state="authorized")

        with patch(
            "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
            return_value={
                "id": "pi_3KTk9zAlCFm536g81Wy7RCPH",
                "status": "succeeded",
                **self.notification_amount_and_currency,
            },
        ):
            tx._capture()
        self._run_processing()
        self.assertEqual(
            tx.state, "done", msg="The state should be 'done' after a successful capture."
        )

    @mute_logger("odoo.addons.payment_stripe.models.payment_transaction")
    def test_tx_state_after_send_void_request(self):
        self._disable_process_patcher()
        self.provider.payment_method_ids.active = False  # TODO VCHU: remove in master
        self.provider.capture_manually = True
        tx = self._create_transaction("redirect", state="authorized")

        with patch(
            "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
            return_value={
                "id": "pi_3KTk9zAlCFm536g81Wy7RCPH",
                "status": "canceled",
                **self.notification_amount_and_currency,
            },
        ):
            child_tx = tx._void()
        self._run_processing()
        self.assertEqual(
            child_tx.state,
            "cancel",
            msg="The state should be 'cancel' after voiding the transaction.",
        )

    @mute_logger("odoo.addons.payment_stripe.controllers.main")
    def test_webhook_notification_confirms_transaction(self):
        """Test the processing of a webhook notification."""
        self._disable_process_patcher()
        tx = self._create_transaction("redirect")
        url = self._build_url(StripeController._webhook_url)
        with patch(
            "odoo.addons.payment_stripe.controllers.main.StripeController._verify_signature"
        ):
            self._make_json_request(url, data=self.payment_data)
        self._run_processing()
        self.assertEqual(tx.state, "done")

    def test_validate_amount_succeeds_for_special_currencies(self):
        for currency_code in const.CURRENCY_DECIMALS:
            currency = self._enable_currency(currency_code)
            tx = self._create_transaction(
                "dummy",
                operation="online_direct",
                amount=15,
                currency_id=currency.id,
                reference=f"test_{currency_code}",
            )
            data = self.payment_data["data"]
            with patch(
                "odoo.addons.payment_stripe.models.payment_transaction.PaymentTransaction"
                "._stripe_create_customer",
                return_value={"id": "cus_1234567890ABCDE"},
            ):
                data["payment_intent"] = tx._stripe_prepare_payment_intent_payload()
            tx._validate_amount(data)
            self.assertNotEqual(tx.state, "error")

    def test_extract_token_values_maps_fields_correctly(self):
        tx = self._create_transaction("direct")
        payment_data = {
            "payment_intent": {"charges": {"data": [{}]}, "customer": "test_customer"},
            "payment_method": {
                "card": {"brand": "visa", "last4": "1111"},
                "id": "pm_test",
                "object": "payment_method",
                "type": "card",
            },
        }
        token_values = tx._extract_token_values(payment_data)
        self.assertDictEqual(
            token_values,
            {
                "payment_details": "1111",
                "provider_ref": "test_customer",
                "stripe_mandate": None,
                "stripe_payment_method": "pm_test",
            },
        )

    @mute_logger("odoo.addons.payment_stripe.controllers.main")
    def test_webhook_notification_tokenizes_payment_method(self):
        """Test the processing of a webhook notification."""
        self._disable_process_patcher()
        self.amount = 0.0
        self._create_transaction("dummy", operation="validation", tokenize=True)
        url = self._build_url(StripeController._webhook_url)
        data = self.payment_data["data"]
        payment_method_response = data["object"] = self._mock_setup_intent_request()
        with (
            patch("odoo.addons.payment_stripe.controllers.main.StripeController._verify_signature"),
            patch(
                "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
                return_value=payment_method_response,
            ),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._tokenize"
            ) as tokenize_check_mock,
        ):
            self._make_json_request(
                url, data=dict(self.payment_data, type="setup_intent.succeeded")
            )
            self._run_processing()
        self.assertEqual(tokenize_check_mock.call_count, 1)

    @mute_logger("odoo.addons.payment_stripe.controllers.main")
    def test_return_from_tokenization_request(self):
        tx = self._create_transaction("direct", amount=0, operation="validation", tokenize=True)
        url = self._build_url(StripeController._return_url)
        PaymentProvider = self.env.registry["payment.provider"]
        with (
            patch.object(StripeController, "_verify_signature"),
            patch.object(PaymentProvider, "_send_api_request", self._mock_setup_intent_request),
        ):
            res = self._make_http_get_request(url, params={"reference": tx.reference})
            self.assertTrue(res.ok, msg=res.content.decode())

    def test_onboarding_action_redirect_to_url(self):
        """Test that the action generate and return an URL when the provider is disabled."""
        if country := self.env["res.country"].search(
            [("code", "in", list(const.SUPPORTED_COUNTRIES))], limit=1
        ):
            self.env.company.country_id = country
        else:
            self.skipTest("Unable to find a country supported by both odoo and stripe")

        with (
            patch.object(
                type(self.env["payment.provider"]),
                "_stripe_fetch_or_create_connected_account",
                return_value={"id": "dummy"},
            ),
            patch.object(
                type(self.env["payment.provider"]),
                "_stripe_create_account_link",
                return_value="https://dummy.url",
            ),
        ):
            onboarding_url = self.stripe.action_start_onboarding()
        self.assertEqual(onboarding_url["url"], "https://dummy.url")

    def test_country_mapping_stripe_connect(self):
        """Test that La Réunion (and other french territories) is supported by Stripe Connect."""
        mapped_country_company = self.add_company("base.test_company", {"name": "Mapped Company"})
        with (
            patch.object(
                self.env.registry["payment.provider"],
                "_send_api_request",
                return_value={"url": "https://dummy.url"},
            ) as mock,
            patch.object(
                self.env.registry["payment.provider"],
                "_stripe_fetch_or_create_connected_account",
                return_value={"id": "dummy"},
            ),
        ):
            for country_code in const.COUNTRY_MAPPING:
                country = self.env["res.country"].search([("code", "=", country_code)], limit=1)
                mapped_country_company.country_id = country
                self.stripe.with_company(mapped_country_company).action_start_onboarding("dummy")
            self.assertEqual(mock.call_count, len(const.COUNTRY_MAPPING))

    def test_only_create_webhook_if_not_already_done(self):
        """Test that a webhook is created only if the webhook secret is not already set."""
        self.stripe.stripe_webhook_secret = False
        with patch.object(self.env.registry["payment.provider"], "_send_api_request") as mock:
            self.stripe.action_stripe_create_webhook()
            self.assertEqual(mock.call_count, 1)

    def test_do_not_create_webhook_if_already_done(self):
        """Test that no webhook is created if the webhook secret is already set."""
        self.stripe.stripe_webhook_secret = "dummy"
        with patch.object(self.env.registry["payment.provider"], "_send_api_request") as mock:
            self.stripe.action_stripe_create_webhook()
            self.assertEqual(mock.call_count, 0)

    def test_sensitive_values_are_redacted_from_logs(self):
        """Test that all Stripe sensitive values are redacted from the logged API requests and
        responses."""
        # Only rely on Stripe's sensitive keys, not on those added by other installed providers.
        original_sensitive_keys = set(PAYMENT_SENSITIVE_KEYS)
        PAYMENT_SENSITIVE_KEYS.clear()
        PAYMENT_SENSITIVE_KEYS.update(const.SENSITIVE_KEYS)

        def restore_sensitive_keys():
            PAYMENT_SENSITIVE_KEYS.clear()
            PAYMENT_SENSITIVE_KEYS.update(original_sensitive_keys)

        self.addCleanup(restore_sensitive_keys)

        sensitive_values = {key: f"dummy_{key}_KJtHgNwt2KS3" for key in ("client_secret", "secret")}
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(sensitive_values).encode()

        with self.assertLogs(
            "odoo.addons.payment.models.payment_provider", level="INFO"
        ) as log_catcher:
            self.stripe._log_request("POST", "https://dummy.url", sensitive_values)
            self.stripe._log_response(response)

        request_log, response_log = log_catcher.output
        for key, value in sensitive_values.items():
            self.assertNotIn(value, request_log)
            self.assertIn(f"'{key}': '[REDACTED]'", request_log)
            self.assertNotIn(value, response_log)
            self.assertIn(f'"{key}": "[REDACTED]"', response_log)

    def test_create_account_link_pass_required_parameters(self):
        """Test that the generation of an account link includes all the required parameters."""
        with patch.object(
            self.env.registry["payment.provider"],
            "_send_api_request",
            return_value={"url": "https://dummy.url"},
        ) as mock:
            self.stripe._stripe_create_account_link("dummy", "dummy")
            mock.assert_called_once()
            call_args = mock.call_args.kwargs["json"]["payload"].keys()
            for payload_param in ("account", "return_url", "refresh_url", "type"):
                self.assertIn(payload_param, call_args)

    def test_apple_pay_domain_association_file_is_served_when_express_checkout_is_allowed(self):
        """Test that Stripe's domain association file is served when express checkout is
        allowed."""
        self.stripe.allow_express_checkout = True
        response = self._make_http_get_request(
            self._build_url(ApplePayController._domain_association_url)
        )
        with file_open(
            "payment_stripe/static/files/apple-developer-merchantid-domain-association"
        ) as f:
            self.assertEqual(response.text, f.read())

    def test_apple_pay_domain_association_file_is_not_served_when_express_checkout_is_disallowed(
        self,
    ):
        """Test that no domain association file is served when express checkout is disallowed."""
        self.stripe.allow_express_checkout = False
        response = self._make_http_get_request(
            self._build_url(ApplePayController._domain_association_url)
        )
        self.assertEqual(response.status_code, 404)

    def test_line_items_payload_with_taxes_included_unit_costs(self):
        """Test that line items are sent with their taxes included unit costs in minor units."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="direct", amount=23.0)
        line_items = {
            "line": {"name": "Chair", "description": "Oak chair", "quantity": 2, "total": 23.0}
        }
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            payload = tx._stripe_prepare_line_items_payload()
        prefix = "amount_details[line_items][0]"
        self.assertDictEqual(
            payload,
            {
                f"{prefix}[product_name]": "Chair",
                f"{prefix}[quantity]": 2,
                f"{prefix}[unit_cost]": 1150,
                f"{prefix}[payment_method_options][paypal][description]": "Oak chair",
            },
        )

    def test_line_items_payload_falls_back_to_single_quantity(self):
        """Test that a line item with a fractional quantity is sent with a quantity of 1."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="direct", amount=10.0)
        line_items = {"line": {"name": "Desk", "description": "", "quantity": 1.5, "total": 10.0}}
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            payload = tx._stripe_prepare_line_items_payload()
        prefix = "amount_details[line_items][0]"
        self.assertEqual(
            (payload[f"{prefix}[quantity]"], payload[f"{prefix}[unit_cost]"]), (1, 1000)
        )

    def test_line_items_payload_skips_too_long_product_code(self):
        """Test that the SKU is only sent as product code if Stripe accepts its length, but always
        as Klarna reference."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="direct", amount=20.0)
        line_items = {
            "short": {"name": "A", "description": "", "sku": "SHORT", "quantity": 1, "total": 10.0},
            "long": {"name": "B", "description": "", "sku": "A" * 13, "quantity": 1, "total": 10.0},
        }
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            payload = tx._stripe_prepare_line_items_payload()
        prefix = "amount_details[line_items]"
        self.assertEqual(payload[f"{prefix}[0][product_code]"], "SHORT")
        self.assertNotIn(f"{prefix}[1][product_code]", payload)
        self.assertEqual(
            payload[f"{prefix}[1][payment_method_options][klarna][reference]"], "A" * 13
        )

    def test_payment_intent_payload_includes_order_reference(self):
        """Test that the transaction reference is sent as order reference."""
        tx = self._create_transaction(flow="direct")
        with patch.object(
            self.env.registry["payment.transaction"],
            "_stripe_create_customer",
            return_value={"id": "cus_1234567890ABCDE"},
        ):
            payload = tx._stripe_prepare_payment_intent_payload()
        self.assertEqual(payload["payment_details[order_reference]"], tx.reference)

    def test_no_line_items_with_negative_line(self):
        """Test that no line items are sent when a line item is negative."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="direct", amount=15.0)
        line_items = {
            "line": {"name": "Desk", "description": "", "quantity": 1, "total": 20.0},
            "discount": {"name": "Promo", "description": "", "quantity": 1, "total": -5.0},
        }
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            self.assertDictEqual(tx._stripe_prepare_line_items_payload(), {})

    def test_no_line_items_with_nameless_line(self):
        """Test that no line items are sent when a line item has no name."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="direct", amount=10.0)
        line_items = {"line": {"name": "", "description": "", "quantity": 1, "total": 10.0}}
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            self.assertDictEqual(tx._stripe_prepare_line_items_payload(), {})

    def test_no_line_items_for_partial_payment(self):
        """Test that no line items are sent when they do not add up to the transaction amount."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="direct", amount=10.0)
        line_items = {"line": {"name": "Desk", "description": "", "quantity": 1, "total": 20.0}}
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            self.assertDictEqual(tx._stripe_prepare_line_items_payload(), {})

    def test_no_line_items_above_maximum(self):
        """Test that no line items are sent when there are more than Stripe accepts."""
        PaymentTransaction = self.env.registry["payment.transaction"]
        tx = self._create_transaction(flow="direct", amount=const.MAX_LINE_ITEMS + 1)
        line_items = {
            i: {"name": "Pen", "description": "", "quantity": 1, "total": 1.0}
            for i in range(const.MAX_LINE_ITEMS + 1)
        }
        with patch.object(PaymentTransaction, "_get_line_items", return_value=line_items):
            self.assertDictEqual(tx._stripe_prepare_line_items_payload(), {})
