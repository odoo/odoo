# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch
from uuid import UUID

from werkzeug.urls import url_encode

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_xendit.controllers.main import XenditController
from odoo.addons.payment_xendit.tests.common import XenditCommon


@tagged("post_install", "-at_install")
class TestPaymentTransaction(PaymentHttpCommon, XenditCommon):
    def test_no_item_missing_from_rendering_values(self):
        """Test that when the redirect flow is triggered, rendering_values contains the
        API_URL corresponding to the response of API request."""
        tx = self._create_transaction("redirect")
        url = "https://dummy.com"
        return_value = {"payment_link_url": url}
        with (
            patch.object(
                self.env.registry["payment.provider"],
                "_send_api_request",
                return_value=return_value,
            ),
            patch.object(payment_utils, "generate_access_token", self._generate_test_access_token),
        ):
            rendering_values = tx.with_context(
                payment_safe_write=True
            )._get_specific_rendering_values(None)
        self.assertDictEqual(rendering_values, {"api_url": url, "http_method": "get"})

    def test_rendering_values_save_session_id_as_provider_reference(self):
        """Test that the session id from the session creation response - returned as
        `payment_session_id`, not `id` - is saved as the provider reference immediately, so that
        a return before the webhook arrives can still be checked against it."""
        tx = self._create_transaction("redirect")
        with (
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction"
                "._send_api_request",
                return_value=dict(self.webhook_notification_data, status="ACTIVE"),
            ),
            patch.object(payment_utils, "generate_access_token", self._generate_test_access_token),
        ):
            tx.with_context(payment_safe_write=True)._get_specific_rendering_values(None)
        self.assertEqual(
            tx.provider_reference, self.webhook_notification_data["payment_session_id"]
        )

    @mute_logger("odoo.addons.payment.models.payment_transaction")
    def test_no_input_missing_from_redirect_form(self):
        """Test that the `api_url` key is not omitted from the rendering values."""
        tx = self._create_transaction("redirect")
        with (
            patch(
                "odoo.addons.payment_xendit.models.payment_transaction.PaymentTransaction"
                "._get_specific_rendering_values",
                return_value={"api_url": "https://dummy.com", "http_method": "get"},
            ),
            patch(
                "odoo.addons.payment.utils.generate_access_token",
                new=self._generate_test_access_token,
            ),
        ):
            processing_values = tx._get_processing_values()
        form_info = self._extract_values_from_html_form(processing_values["redirect_form_html"])
        self.assertEqual(form_info["action"], "https://dummy.com")
        self.assertEqual(form_info["method"], "get")
        self.assertDictEqual(form_info["inputs"], {})

    def test_no_item_missing_from_session_request_payload(self):
        """Test that the session request values are conform to the transaction fields."""
        self.maxDiff = 10000  # Allow comparing large dicts.
        self.reference = "tx1"
        tx = self._create_transaction(flow="redirect")
        return_url = self._build_url(XenditController._return_url)
        access_token = self._generate_test_access_token(tx.id, tx.amount)
        success_url_params = url_encode({
            "tx_ref": tx.reference,
            "access_token": access_token,
            "success": "true",
        })

        test_uuid = UUID("12345678-1234-5678-1234-567812345678")
        with (
            patch(
                "odoo.addons.payment.utils.generate_access_token",
                new=self._generate_test_access_token,
            ),
            patch(
                "odoo.addons.payment_xendit.models.payment_transaction.uuid4",
                return_value=test_uuid,
            ),
        ):
            request_payload = tx._xendit_prepare_invoice_request_payload()
        partner_first_name, partner_last_name = payment_utils.split_partner_name(tx.partner_name)
        self.assertDictEqual(
            request_payload,
            {
                "reference_id": tx.reference,
                "session_type": "PAY",
                "mode": "PAYMENT_LINK",
                "amount": tx.amount,
                "description": tx.reference,
                "customer": {
                    "reference_id": f"customer{tx.partner_id.id}{test_uuid.hex[:8]}",
                    "type": "INDIVIDUAL",
                    "individual_detail": {
                        "given_names": partner_first_name,
                        "surname": partner_last_name,
                    },
                    "email": tx.partner_email,
                    "mobile_number": "003212345678",
                },
                "success_return_url": f"{return_url}?{success_url_params}",
                "cancel_return_url": return_url,
                "allowed_payment_channels": [self.payment_method_code.upper()],
                "currency": tx.currency_id.name,
                "country": "ID",
            },
        )

    def test_card_session_payload_with_tokenization(self):
        """Test that card session payload includes tokenization settings when tokenize is set."""
        tx = self._create_transaction(
            "redirect", payment_method_id=self.payment_method_card.id, tokenize=True
        )
        with patch(
            "odoo.addons.payment.utils.generate_access_token", new=self._generate_test_access_token
        ):
            request_payload = tx._xendit_prepare_invoice_request_payload()
        self.assertEqual(request_payload["session_type"], "PAY")
        self.assertEqual(request_payload["allow_save_payment_method"], "FORCED")
        self.assertEqual(
            request_payload["channel_properties"],
            {"cards": {"card_on_file_type": "CUSTOMER_UNSCHEDULED"}},
        )
        self.assertEqual(request_payload["allowed_payment_channels"], ["CARDS"])

    def test_card_session_payload_without_tokenization(self):
        """Test that card session payload has no tokenization settings without tokenize."""
        tx = self._create_transaction("redirect", payment_method_id=self.payment_method_card.id)
        with patch(
            "odoo.addons.payment.utils.generate_access_token", new=self._generate_test_access_token
        ):
            request_payload = tx._xendit_prepare_invoice_request_payload()
        self.assertNotIn("allow_save_payment_method", request_payload)
        self.assertNotIn("channel_properties", request_payload)

    def test_validation_session_payload_is_save(self):
        """Test that validation operations create a SAVE session with zero amount."""
        tx = self._create_transaction(
            "redirect", operation="validation", payment_method_id=self.payment_method_card.id
        )
        with patch(
            "odoo.addons.payment.utils.generate_access_token", new=self._generate_test_access_token
        ):
            request_payload = tx._xendit_prepare_invoice_request_payload()
        self.assertEqual(request_payload["session_type"], "SAVE")
        self.assertEqual(request_payload["amount"], 0)

    def test_ewallet_session_payload_with_tokenization(self):
        """Test that a saved e-wallet is requested to be saved, without the card-only settings."""
        payment_method_maya = self.xendit._get_pm_from_code("maya")
        tx = self._create_transaction(
            "redirect", payment_method_id=payment_method_maya.id, tokenize=True
        )
        with patch(
            "odoo.addons.payment.utils.generate_access_token", new=self._generate_test_access_token
        ):
            request_payload = tx._xendit_prepare_invoice_request_payload()
        self.assertEqual(request_payload["allow_save_payment_method"], "FORCED")
        self.assertNotIn("channel_properties", request_payload)
        self.assertEqual(request_payload["allowed_payment_channels"], ["PAYMAYA"])

    def test_gcash_session_payload_uses_link_channel_with_tokenization(self):
        """Test that GCash is saved through its dedicated channel, as `GCASH` can't be saved."""
        payment_method_gcash = self.xendit._get_pm_from_code("gcash")
        for operation, tokenize, expected_channel in (
            ("online_redirect", False, "GCASH"),
            ("online_redirect", True, "GCASH_LINK_AND_PAY"),
            ("validation", True, "GCASH_LINK_AND_PAY"),
        ):
            with self.subTest(operation=operation, tokenize=tokenize):
                tx = self._create_transaction(
                    "redirect",
                    reference=f"{self.reference}-{operation}-{tokenize}",
                    operation=operation,
                    payment_method_id=payment_method_gcash.id,
                    tokenize=tokenize,
                )
                with patch(
                    "odoo.addons.payment.utils.generate_access_token",
                    new=self._generate_test_access_token,
                ):
                    request_payload = tx._xendit_prepare_invoice_request_payload()
                self.assertEqual(request_payload["allowed_payment_channels"], [expected_channel])

    def test_validation_builds_redirect_form(self):
        """Test that a validation operation still renders a redirect form: Xendit has no direct
        flow to save a card outside of a (zero-amount) session, unlike providers where `payment`
        skips the redirect form view for validation operations."""
        tx = self._create_transaction("redirect", operation="validation")
        with (
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction"
                "._send_api_request",
                return_value={"payment_link_url": "https://dummy.com"},
            ),
            patch.object(payment_utils, "generate_access_token", self._generate_test_access_token),
        ):
            processing_values = tx._get_processing_values()
        self.assertTrue(processing_values.get("redirect_form_html"))

    def test_rounded_amount_idr(self):
        """Test that for the IDR currency, the amount is rounded down to the nearest unit."""
        currency_idr = self.env.ref("base.IDR")
        tx = self._create_transaction("redirect", amount=1000.50, currency_id=currency_idr.id)
        self.assertEqual(tx._get_rounded_amount(), 1000)

    def test_get_pending_authentication_url_when_requires_action(self):
        """Test that the authentication URL is fetched for an already processed token payment
        stuck in REQUIRES_ACTION, as Xendit can challenge card-on-file charges with 3DS."""
        token = self._create_token(provider_ref="pt-abc123")
        tx = self._create_transaction("token", token_id=token.id)
        tx.with_context(payment_safe_write=True)._apply_updates(
            self.payment_request_requires_action_data
        )
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request",
            return_value=self.payment_request_requires_action_data,
        ) as mock_req:
            auth_url = tx._xendit_get_pending_authentication_url()
        self.assertEqual(auth_url, self.payment_request_requires_action_data["actions"][0]["value"])
        mock_req.assert_called_once_with(
            "GET",
            "v3/payment_requests/pr-64a8d9c614802d6c402cd82d",
            api_version="2024-11-11",
        )

    def test_get_pending_authentication_url_when_not_pending(self):
        """Test that no authentication URL is returned, and no API call made, for a
        transaction that isn't pending."""
        token = self._create_token(provider_ref="pt-abc123")
        tx = self._create_transaction("token", token_id=token.id)
        tx.with_context(payment_safe_write=True)._apply_updates(
            self.payment_request_notification_data
        )  # status SUCCEEDED
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request"
        ) as mock_req:
            auth_url = tx._xendit_get_pending_authentication_url()
        self.assertIsNone(auth_url)
        self.assertEqual(mock_req.call_count, 0)

    def test_get_pending_authentication_url_when_status_not_requires_action(self):
        """Test that no authentication URL is returned when the payment request isn't (or is
        no longer) awaiting customer action."""
        token = self._create_token(provider_ref="pt-abc123")
        tx = self._create_transaction("token", token_id=token.id)
        tx.with_context(payment_safe_write=True)._apply_updates(
            self.payment_request_requires_action_data
        )
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request",
            return_value=self.payment_request_notification_data,
        ):
            auth_url = tx._xendit_get_pending_authentication_url()
        self.assertIsNone(auth_url)

    @mute_logger("odoo.addons.payment_xendit.models.payment_transaction")
    def test_get_pending_authentication_url_returns_none_on_request_failure(self):
        """Test that a failure to fetch the payment request doesn't crash the checkout
        confirmation, since the charge itself was already sent before this point."""
        token = self._create_token(provider_ref="pt-abc123")
        tx = self._create_transaction("token", token_id=token.id)
        tx.with_context(payment_safe_write=True)._apply_updates(
            self.payment_request_requires_action_data
        )
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request",
            side_effect=ValidationError("Xendit: nope"),
        ):
            auth_url = tx._xendit_get_pending_authentication_url()
        self.assertIsNone(auth_url)

    def test_processing_values_include_authentication_url_after_token_charge(self):
        """Test that processing values for a token payment include the authentication URL when
        the charge requires 3DS authentication, taken from the charge response recorded earlier
        in the same request, as it isn't processed yet."""
        token = self._create_token(provider_ref="pt-abc123")
        tx = self._create_transaction("token", token_id=token.id)
        with (
            patch(
                "odoo.addons.payment.utils.generate_access_token",
                new=self._generate_test_access_token,
            ),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction"
                "._send_api_request",
                return_value=self.payment_request_requires_action_data,
            ) as mock_req,
        ):
            tx._charge_with_token()
            processing_values = tx._get_processing_values()
        self.assertEqual(mock_req.call_count, 1, "The response should be used without a GET")
        self.assertEqual(tx.state, "draft")
        self.assertEqual(
            processing_values["pending_authentication_url"],
            self.payment_request_requires_action_data["actions"][0]["value"],
        )

    def test_get_pending_authentication_url_fetches_actions_missing_from_response(self):
        """Test that the payment request is fetched when the recorded charge response doesn't
        include the actions to take."""
        token = self._create_token(provider_ref="pt-abc123")
        tx = self._create_transaction("token", token_id=token.id)
        requires_action_data = dict(self.payment_request_requires_action_data)
        del requires_action_data["actions"]
        tx._record(requires_action_data)
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request",
            return_value=self.payment_request_requires_action_data,
        ) as mock_req:
            auth_url = tx._xendit_get_pending_authentication_url()
        self.assertEqual(auth_url, self.payment_request_requires_action_data["actions"][0]["value"])
        mock_req.assert_called_once_with(
            "GET",
            "v3/payment_requests/pr-64a8d9c614802d6c402cd82d",
            api_version="2024-11-11",
        )

    def test_no_item_missing_from_token_charge_payload(self):
        """Test that the token charge is sent to the payment_requests endpoint with the expected
        payload: notably, no skip_three_ds (it requires a dashboard feature most merchants don't
        have activated and isn't needed for card-on-file charges), and the amount rounded down to
        the currency's supported precision."""
        currency_idr = self.env.ref("base.IDR")
        tx = self._create_transaction("redirect", amount=1000.50, currency_id=currency_idr.id)
        return_url = self._build_url(XenditController._return_url)
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request",
            return_value=self.payment_request_notification_data,
        ) as mock_req:
            tx._xendit_create_token_charge("pt-token123", "card")
        self.assertEqual(mock_req.call_args.args[0], "POST")
        self.assertEqual(mock_req.call_args.args[1], "v3/payment_requests")
        self.assertEqual(mock_req.call_args.kwargs.get("api_version"), "2024-11-11")
        self.assertDictEqual(
            mock_req.call_args.kwargs.get("json"),
            {
                "reference_id": tx.reference,
                "type": "PAY",
                "country": "ID",
                "currency": "IDR",
                "request_amount": 1000,
                "capture_method": "AUTOMATIC",
                "payment_token_id": "pt-token123",
                "channel_properties": {
                    "card_on_file_type": "CUSTOMER_UNSCHEDULED",
                    "success_return_url": return_url,
                    "failure_return_url": return_url,
                },
            },
        )

    def test_token_charge_return_url_carries_return_params_in_request_context(self):
        """Test that, when initiated from a customer-facing request, the success return URL of
        a token charge carries the tx ref and access token, so that the customer can be checked
        against Xendit if the webhook doesn't arrive in time. The failure return URL is left as
        is, since a failed/cancelled return isn't acted upon."""
        tx = self._create_transaction("token")
        return_url = self._build_url(XenditController._return_url)
        with (
            patch("odoo.addons.payment_xendit.models.payment_transaction.request", new=object()),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction"
                "._send_api_request",
                return_value=self.payment_request_notification_data,
            ) as mock_req,
            patch.object(payment_utils, "generate_access_token", self._generate_test_access_token),
        ):
            tx._xendit_create_token_charge("pt-token123", "card")
        channel_properties = mock_req.call_args.kwargs["json"]["channel_properties"]
        self.assertEqual(channel_properties["failure_return_url"], return_url)
        token = self._generate_test_access_token(tx.id, tx.amount)
        self.assertEqual(
            channel_properties["success_return_url"],
            f"{return_url}?{url_encode({'tx_ref': tx.reference, 'access_token': token, 'success': 'true'})}",
        )

    def test_sync_from_provider_checks_payment_request_for_token_operation(self):
        """Test that syncing a token payment queries the payment request endpoint (with the API
        version it requires), not the session endpoint used for checkout redirects."""
        tx = self._create_transaction(
            "token", provider_reference="pr-64a8d9c614802d6c402cd82d", state="pending"
        )
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request",
            return_value=self.payment_request_notification_data,
        ) as mock_req:
            tx._xendit_sync_from_provider()
        mock_req.assert_called_once_with(
            "GET",
            "v3/payment_requests/pr-64a8d9c614802d6c402cd82d",
            api_version="2024-11-11",
        )

    def test_sync_from_provider_checks_session_for_redirect_operation(self):
        """Test that syncing a checkout redirect or validation queries the session endpoint."""
        tx = self._create_transaction("redirect", provider_reference="ps-64a8f9c614802d6c402cd82d")
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request",
            return_value=self.webhook_notification_data,
        ) as mock_req:
            tx._xendit_sync_from_provider()
        mock_req.assert_called_once_with("GET", "sessions/ps-64a8f9c614802d6c402cd82d")

    def test_token_charge_card_on_file_type_for_offline_operation(self):
        """Test that offline (unattended) token charges are flagged as merchant-initiated
        rather than customer-initiated, to reduce the odds of a 3DS challenge."""
        tx = self._create_transaction("token", operation="offline")
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request",
            return_value=self.payment_request_notification_data,
        ) as mock_req:
            tx._xendit_create_token_charge("dummytoken", "card")
            payload = mock_req.call_args.kwargs.get("json")
            self.assertEqual(
                payload["channel_properties"]["card_on_file_type"], "MERCHANT_UNSCHEDULED"
            )

    def test_send_payment_request_dispatches_v3_token_to_payment_requests(self):
        """Test that a payment request for a v3 token (prefixed 'pt-') is sent through the
        `v3/payment_requests` endpoint."""
        token = self._create_token(provider_ref="pt-abc123")
        tx = self._create_transaction("token", token_id=token.id)
        with (
            patch(
                "odoo.addons.payment_xendit.models.payment_transaction.PaymentTransaction"
                "._xendit_create_token_charge"
            ) as create_token_charge_mock,
            patch(
                "odoo.addons.payment_xendit.models.payment_transaction.PaymentTransaction"
                "._xendit_create_legacy_token_charge"
            ) as create_legacy_charge_mock,
        ):
            tx._send_payment_request()
        create_token_charge_mock.assert_called_once_with("pt-abc123", token.payment_method_id.code)
        self.assertEqual(create_legacy_charge_mock.call_count, 0)

    def test_send_payment_request_dispatches_legacy_token_to_credit_card_charges(self):
        """Test that a payment request for a legacy (v2) token, not prefixed 'pt-', is sent
        through the legacy `credit_card_charges` endpoint instead."""
        token = self._create_token(provider_ref="legacy-token-123")
        tx = self._create_transaction("token", token_id=token.id)
        with (
            patch(
                "odoo.addons.payment_xendit.models.payment_transaction.PaymentTransaction"
                "._xendit_create_token_charge"
            ) as create_token_charge_mock,
            patch(
                "odoo.addons.payment_xendit.models.payment_transaction.PaymentTransaction"
                "._xendit_create_legacy_token_charge"
            ) as create_legacy_charge_mock,
        ):
            tx._send_payment_request()
        create_legacy_charge_mock.assert_called_once_with("legacy-token-123")
        self.assertEqual(create_token_charge_mock.call_count, 0)

    def test_no_item_missing_from_legacy_token_charge_payload(self):
        """Test that a legacy (v2) token charge is sent to the `credit_card_charges` endpoint,
        without the `api-version` header the v3 endpoints require, and with `is_recurring` set
        to avoid a repeated 3DS challenge on every renewal."""
        currency_idr = self.env.ref("base.IDR")
        tx = self._create_transaction("redirect", amount=1000.50, currency_id=currency_idr.id)
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request",
            return_value=self.legacy_charge_notification_data,
        ) as mock_req:
            tx._xendit_create_legacy_token_charge("legacy-token-123")
        self.assertEqual(mock_req.call_args.args[0], "POST")
        self.assertEqual(mock_req.call_args.args[1], "credit_card_charges")
        self.assertNotIn("api_version", mock_req.call_args.kwargs)
        self.assertDictEqual(
            mock_req.call_args.kwargs.get("json"),
            {
                "token_id": "legacy-token-123",
                "external_id": tx.reference,
                "amount": 1000,
                "currency": "IDR",
                "is_recurring": True,
            },
        )

    def test_processing_legacy_charge_notification_confirms_transaction(self):
        """Test that processing a legacy (v2) `credit_card_charges` response confirms the
        transaction and stores the charge id as the provider reference."""
        tx = self._create_transaction("token")
        tx.with_context(payment_safe_write=True)._apply_updates(
            self.legacy_charge_notification_data
        )
        self.assertEqual(tx.state, "done")
        self.assertEqual(tx.provider_reference, self.legacy_charge_notification_data["id"])

    def test_get_pending_authentication_url_returns_none_for_legacy_token(self):
        """Test that no authentication URL is fetched for a legacy (v2) token charge, as it has
        no `v3/payment_requests` counterpart to look up."""
        token = self._create_token(provider_ref="legacy-token-123")
        tx = self._create_transaction(
            "token",
            token_id=token.id,
            provider_reference=self.legacy_charge_notification_data["id"],
            state="pending",
        )
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request"
        ) as mock_req:
            auth_url = tx._xendit_get_pending_authentication_url()
        self.assertIsNone(auth_url)
        self.assertEqual(mock_req.call_count, 0)

    def test_search_by_reference_returns_tx(self):
        """Test that the transaction is found based on the payment data."""
        tx = self._create_transaction("redirect")
        tx_found = self.env["payment.transaction"]._search_by_reference(
            "xendit", self.webhook_notification_data
        )
        self.assertEqual(tx, tx_found)

    def test_search_by_reference_falls_back_to_external_id(self):
        """Test that the transaction is found via `external_id`, sent by legacy (v2)
        `credit_card_charges` notifications, when `reference_id` (used by the sessions/v3 APIs)
        is absent."""
        tx = self._create_transaction("redirect")
        tx_found = self.env["payment.transaction"]._search_by_reference(
            "xendit", self.legacy_charge_notification_data
        )
        self.assertEqual(tx, tx_found)

    @mute_logger("odoo.addons.payment.models.payment_transaction")
    def test_search_by_reference_strips_suffixed_reference(self):
        """Test that the transaction is found when Xendit appends a random suffix to the
        reference of the payment request created from the session."""
        tx = self._create_transaction("redirect")
        notification_data = dict(self.webhook_notification_data)
        notification_data["reference_id"] = f"{self.reference}_a1b2c3d4e5"
        tx_found = self.env["payment.transaction"]._search_by_reference("xendit", notification_data)
        self.assertEqual(tx, tx_found)

    def test_apply_updates_confirms_transaction(self):
        """Test that the transaction state is set to 'done' when the payment data indicate a
        successful payment."""
        tx = self._create_transaction("redirect")
        tx.with_context(payment_safe_write=True)._apply_updates(self.webhook_notification_data)
        self.assertEqual(tx.state, "done")

    def test_apply_updates_pending_online_requires_action(self):
        """Test that an online token charge requiring 3DS authentication is set to pending, so
        the customer can be redirected to complete the authentication."""
        tx = self._create_transaction("token")
        tx.with_context(payment_safe_write=True)._apply_updates(
            self.payment_request_requires_action_data
        )
        self.assertEqual(tx.state, "pending")

    def test_apply_updates_fails_offline_requires_action(self):
        """Test that an offline token charge requiring 3DS authentication is set to error
        instead of being left pending indefinitely, since there is no cardholder to redirect."""
        tx = self._create_transaction("token", operation="offline")
        tx.with_context(payment_safe_write=True)._apply_updates(
            self.payment_request_requires_action_data
        )
        self.assertEqual(tx.state, "error")

    @mute_logger("odoo.addons.payment_xendit.controllers.main")
    def test_apply_updates_tokenizes_transaction(self):
        """Test that the transaction is tokenized when a token charge is successfully made on a
        transaction that saves payment details."""
        self._disable_process_patcher()
        tx = self._create_transaction("redirect", tokenize=True)
        with (
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction"
                "._send_api_request",
                return_value=self.payment_request_notification_data,
            ),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._tokenize"
            ) as tokenize_mock,
        ):
            tx._xendit_create_token_charge("dummytoken", "card")
            self._run_processing()
            self.assertEqual(tokenize_mock.call_count, 1)

    @mute_logger("odoo.addons.payment_xendit.controllers.main")
    def test_tokenization_flow_not_save_payment_details(self):
        """Test that `_tokenize` would not be triggered on a transaction that doesn't save the
        payment details."""
        self._disable_process_patcher()
        tx = self._create_transaction("redirect")
        with (
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction"
                "._send_api_request",
                return_value=self.payment_request_notification_data,
            ),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._tokenize"
            ) as tokenize_check_mock,
        ):
            tx._xendit_create_token_charge("dummytoken", "card")
            self._run_processing()
            self.assertEqual(tokenize_check_mock.call_count, 0)

    def test_tokenize_fetches_masked_card_number(self):
        """Test that tokenizing fetches the payment token to get the masked card number, since
        it is not included in payment or payment request data."""
        tx = self._create_transaction("redirect", tokenize=True)
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request",
            return_value=self.payment_token_data,
        ) as mock_req:
            tx.with_context(payment_safe_write=True)._tokenize(
                self.payment_request_notification_data
            )
        mock_req.assert_called_once_with(
            "GET",
            "v3/payment_tokens/pt-6275md8ac5f00da60017cdc669",
            api_version="2024-11-11",
        )
        self.assertEqual(tx.token_id.payment_details, "2151")

    def test_tokenize_skips_get_with_inline_card_details(self):
        """Test that tokenizing doesn't fetch the payment token when the masked card number is
        already included in the payment data (e.g. from a `payment_token.activation` webhook
        notification)."""
        tx = self._create_transaction("redirect", tokenize=True)
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request"
        ) as mock_req:
            tx.with_context(payment_safe_write=True)._tokenize(
                self.token_activation_notification_data
            )
        self.assertEqual(mock_req.call_count, 0)
        self.assertEqual(tx.token_id.payment_details, "1000")

    def test_apply_updates_maps_tokenization_channel_to_payment_method(self):
        """Test that a channel dedicated to saving a payment method is mapped back to it."""
        payment_method_gcash = self.xendit._get_pm_from_code("gcash")
        tx = self._create_transaction("redirect", tokenize=True)
        tx.with_context(payment_safe_write=True)._apply_updates(
            dict(self.payment_request_notification_data, channel_code="GCASH_LINK_AND_PAY")
        )
        self.assertEqual(tx.payment_method_id, payment_method_gcash)

    def test_tokenize_ewallet_saves_masked_account_number(self):
        """Test that a saved e-wallet shows its masked account number, given inline."""
        payment_method_maya = self.xendit._get_pm_from_code("maya")
        tx = self._create_transaction(
            "redirect", payment_method_id=payment_method_maya.id, tokenize=True
        )
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request"
        ) as mock_req:
            tx.with_context(payment_safe_write=True)._tokenize({
                "payment_token_id": "pt-maya",
                "channel_code": "PAYMAYA",
                "status": "ACTIVE",
                "token_details": {
                    "account_name": "John Doe",
                    "account_number": "+63(2)123456XXXX",
                },
            })
        self.assertEqual(mock_req.call_count, 0)
        self.assertEqual(tx.token_id.payment_details, "+63(2)123456XXXX")
        self.assertEqual(tx.token_id.provider_ref, "pt-maya")

    def test_tokenize_ewallet_without_account_number(self):
        """Test that a saved e-wallet with no account number to show is still saved, without
        payment details."""
        payment_method_gcash = self.xendit._get_pm_from_code("gcash")
        tx = self._create_transaction(
            "redirect", payment_method_id=payment_method_gcash.id, tokenize=True
        )
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request",
            return_value={
                "payment_token_id": "pt-gcash",
                "channel_code": "GCASH_LINK_AND_PAY",
                "status": "ACTIVE",
                "token_details": {"account_balance": 10000},
            },
        ):
            tx.with_context(payment_safe_write=True)._tokenize(
                dict(self.payment_request_notification_data, payment_token_id="pt-gcash")
            )
        self.assertEqual(tx.token_id.provider_ref, "pt-gcash")
        self.assertFalse(tx.token_id.payment_details)
