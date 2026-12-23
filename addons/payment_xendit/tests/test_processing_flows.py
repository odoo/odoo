# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from werkzeug.urls import url_encode

from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_xendit.controllers.main import XenditController
from odoo.addons.payment_xendit.tests.common import XenditCommon


@tagged("post_install", "-at_install")
class TestProcessingFlows(XenditCommon, PaymentHttpCommon):
    @mute_logger("odoo.addons.payment_xendit.controllers.main")
    def test_webhook_notification_triggers_processing(self):
        """Test that receiving a valid webhook notification and signature verified triggers the
        processing of the payment data."""
        self._create_transaction("redirect")
        url = self._build_url(XenditController._webhook_url)
        with (
            patch("odoo.addons.payment.utils.verify_signature"),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record"
            ) as record_mock,
        ):
            self._make_json_request(url, data=self.webhook_notification_data)
        self.assertEqual(record_mock.call_count, 1)

    @mute_logger("odoo.addons.payment_xendit.controllers.main")
    def test_webhook_notification_unwraps_envelope(self):
        """Test that webhook notifications wrapped in an `event` envelope are unwrapped before
        being recorded for processing."""
        self._create_transaction("redirect")
        url = self._build_url(XenditController._webhook_url)
        envelope = {"event": "payment_session.completed", "data": self.webhook_notification_data}
        with (
            patch("odoo.addons.payment.utils.verify_signature"),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record"
            ) as record_mock,
        ):
            self._make_json_request(url, data=envelope)
        self.assertEqual(record_mock.call_count, 1)
        self.assertEqual(record_mock.call_args.args[0], self.webhook_notification_data)

    @mute_logger("odoo.addons.payment_xendit.controllers.main")
    def test_webhook_notification_tokenizes_on_activation_event(self):
        """Test that a `payment_token.activation` webhook notification tokenizes the
        transaction directly, bypassing the generic payment data processing."""
        self._disable_process_patcher()
        tx = self._create_transaction("redirect", tokenize=True)
        url = self._build_url(XenditController._webhook_url)
        envelope = {
            "event": "payment_token.activation",
            "data": self.token_activation_notification_data,
        }
        with (
            patch("odoo.addons.payment.utils.verify_signature"),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._tokenize"
            ) as tokenize_mock,
        ):
            self._make_json_request(url, data=envelope)
            self._run_processing()
        self.assertEqual(tokenize_mock.call_count, 1)
        self.assertEqual(tokenize_mock.call_args.args[0], self.token_activation_notification_data)
        self.assertEqual(tx.state, "draft", "The token status shouldn't update the tx state")
        self.assertFalse(tx.payment_data_ids, "The activation event should have been processed")

    @mute_logger("odoo.addons.payment_xendit.controllers.main")
    def test_webhook_notification_confirms_validation_on_activation_event(self):
        """Test that a `payment_token.activation` webhook notification confirms a validation
        transaction, as the payment session notification may never be received."""
        self._disable_process_patcher()
        tx = self._create_transaction("redirect", operation="validation", amount=0, tokenize=True)
        url = self._build_url(XenditController._webhook_url)
        envelope = {
            "event": "payment_token.activation",
            "data": self.token_activation_notification_data,
        }
        with patch("odoo.addons.payment.utils.verify_signature"):
            self._make_json_request(url, data=envelope)
            self._run_processing()
        self.assertEqual(tx.state, "done")
        self.assertEqual(
            tx.token_id.provider_ref, self.token_activation_notification_data["payment_token_id"]
        )

    @mute_logger("odoo.addons.payment_xendit.controllers.main")
    def test_webhook_notification_skips_activation_event_without_tokenize(self):
        """Test that a `payment_token.activation` webhook notification is ignored for a
        transaction that doesn't request tokenization."""
        self._disable_process_patcher()
        tx = self._create_transaction("redirect")  # tokenize defaults to False
        url = self._build_url(XenditController._webhook_url)
        envelope = {
            "event": "payment_token.activation",
            "data": self.token_activation_notification_data,
        }
        with (
            patch("odoo.addons.payment.utils.verify_signature"),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._tokenize"
            ) as tokenize_mock,
        ):
            self._make_json_request(url, data=envelope)
            self._run_processing()
        self.assertEqual(tokenize_mock.call_count, 0)
        self.assertEqual(tx.state, "draft")

    @mute_logger("odoo.addons.payment_xendit.controllers.main")
    def test_webhook_notification_triggers_signature_check(self):
        """Test that receiving a webhook notification triggers a signature check."""
        self._create_transaction("redirect")
        url = self._build_url(XenditController._webhook_url)
        with patch("odoo.addons.payment.utils.verify_signature") as signature_check_mock:
            self.opener.headers["x-callback-token"] = self.provider.xendit_webhook_token
            self._make_json_request(url, data=self.webhook_notification_data)
            self.opener.headers.pop("x-callback-token")

            self.assertEqual(
                signature_check_mock.call_args[0][0], self.provider.xendit_webhook_token
            )

    def test_set_xendit_transactions_to_pending_on_return(self):
        self._disable_process_patcher()

        def build_return_url(**kwargs):
            url_params = url_encode(dict(kwargs, tx_ref=self.reference))
            return self._build_url(f"{XenditController._return_url}?{url_params}")

        self.reference = "xendit_tx1"
        tx = self._create_transaction("redirect")

        with patch.object(payment_utils, "generate_access_token", self._generate_test_access_token):
            token = payment_utils.generate_access_token(
                tx.id, tx.amount, scope="payment_xendit-return"
            )

            self._make_http_get_request(build_return_url(success="true", access_token="coincoin"))
            self._run_processing()
            self.assertEqual(tx.state, "draft", "Random GET requests shouldn't affect tx state")

            self._make_http_get_request(build_return_url(success="false", access_token=token))
            self._run_processing()
            self.assertEqual(tx.state, "draft", "Failure returns shouldn't change tx state")

            self._make_http_get_request(build_return_url(success="true", access_token=token))
            self._run_processing()
            self.assertEqual(tx.state, "pending", "Successful returns should set state to pending")
