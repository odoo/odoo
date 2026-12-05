# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_mercado_pago import const
from odoo.addons.payment_mercado_pago.tests.common import MercadoPagoCommon


@tagged("post_install", "-at_install")
class TestProcessingFlows(MercadoPagoCommon, PaymentHttpCommon):
    @mute_logger("odoo.addons.payment_mercado_pago.controllers.main")
    def test_redirect_notification_triggers_processing(self):
        """Test that receiving a redirect notification triggers the processing of the notification
        data."""
        self._create_transaction(flow="redirect")
        url = self._build_url(const.PAYMENT_RETURN_ROUTE)
        with (
            patch(
                "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
                return_value=self.verification_data,
            ),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record"
            ) as record_mock,
        ):
            self._make_http_get_request(url, params=self.redirect_payment_data)
        self.assertEqual(record_mock.call_count, 1)

    @mute_logger("odoo.addons.payment_mercado_pago.controllers.main")
    def test_webhook_notification_triggers_processing(self):
        """Test that receiving a valid webhook notification triggers the processing of the
        payment data."""
        tx = self._create_transaction(flow="redirect")
        url = self._build_url(f"{const.WEBHOOK_ROUTE}/{tx.reference}")
        with (
            patch(
                "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
                return_value=self.verification_data,
            ),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record"
            ) as record_mock,
        ):
            self._make_json_request(url, data=self.webhook_payment_data)
        self.assertEqual(record_mock.call_count, 1)

    @mute_logger(
        "odoo.addons.payment_mercado_pago.controllers.payment",
        "odoo.addons.payment_mercado_pago.models.payment_transaction",
    )
    def test_webhook_notification_updates_pending_cash_payment(self):
        """Test that webhook notifications update the transactions of cash payments (e.g., OXXO)
        that were left pending when the customer was redirected back from the checkout."""
        self._disable_process_patcher()
        for payment_status, status_detail, expected_state in (
            ("approved", "accredited", "done"),
            ("rejected", "rejected_other_reason", "error"),
            ("cancelled", "expired", "cancel"),
        ):
            with self.subTest(payment_status=payment_status):
                tx = self._create_transaction(
                    flow="redirect", reference=f"{self.reference}-{payment_status}"
                )
                self._update_transaction(tx, state="pending")
                payment_data = {
                    "id": self.payment_id,
                    "external_reference": tx.reference,
                    "status": payment_status,
                    "status_detail": status_detail,
                    "payment_type_id": "ticket",
                    "payment_method_id": "oxxo",
                    "currency_id": tx.currency_id.name,
                    "additional_info": {"items": [{"unit_price": str(tx.amount)}]},
                }
                url = self._build_url(f"{const.WEBHOOK_ROUTE}/{tx.reference}")
                with patch(
                    "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
                    return_value=payment_data,
                ):
                    self._make_json_request(
                        url, data={"action": "payment.updated", "data": {"id": self.payment_id}}
                    )
                self._run_processing()
                self.assertEqual(tx.state, expected_state)
