import base64
import json
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from werkzeug.urls import url_encode

from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_qicard import const
from odoo.addons.payment_qicard.tests.common import QiCardCommon


@tagged("post_install", "-at_install")
class TestProcessingFlows(QiCardCommon, PaymentHttpCommon):
    def _post_webhook(self, signed_data=None):
        headers = {"Content-Type": "application/json"}
        if signed_data:
            signature = self.private_key.sign(
                signed_data.encode(),
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
            headers["X-Signature"] = base64.b64encode(signature).decode()
        return self.url_open(
            self._build_url(const.WEBHOOK_ROUTE),
            data=json.dumps(self.payment_data),
            headers=headers,
            method="POST",
        )

    @mute_logger("odoo.addons.payment_qicard.controllers.main")
    def test_return_from_payment_fetches_status_and_triggers_processing(self):
        tx = self._create_transaction("redirect", provider_reference=self.payment_id)
        url = self._build_url(
            f"{const.PAYMENT_RETURN_ROUTE}?{url_encode({'tx_ref': tx.reference})}",
        )
        with (
            patch(
                "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
                return_value=self.payment_data,
            ) as api_mock,
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record",
            ) as record_mock,
        ):
            self._make_http_get_request(url)
        self.assertEqual(api_mock.call_args.args[1], f"payment/{self.payment_id}/status")
        record_mock.assert_called_once_with(self.payment_data)

    @mute_logger("odoo.addons.payment_qicard.controllers.main")
    def test_webhook_with_valid_signature_triggers_processing(self):
        self._create_transaction("redirect", provider_reference=self.payment_id)
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record",
        ) as record_mock:
            self._post_webhook(signed_data=f"{self.payment_id}|3000.000|IQD|2025-02-26T17:13:51|SUCCESS")
        record_mock.assert_called_once_with(self.payment_data)

    @mute_logger("odoo.addons.payment_qicard.controllers.main")
    def test_webhook_with_invalid_signature_is_rejected(self):
        self._create_transaction("redirect", provider_reference=self.payment_id)
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record",
        ) as record_mock:
            response = self._post_webhook(
                signed_data=f"{self.payment_id}|3000.000|IQD|2025-02-26T17:13:51|FAILED",
            )
        self.assertEqual(response.status_code, 403)
        record_mock.assert_not_called()

    @mute_logger("odoo.addons.payment_qicard.controllers.main")
    def test_webhook_without_public_key_processes_fetched_status(self):
        self.provider.qicard_webhook_public_key = False
        self._create_transaction("redirect", provider_reference=self.payment_id)
        fetched_data = dict(self.payment_data, status="FAILED")
        with (
            patch(
                "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
                return_value=fetched_data,
            ),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record",
            ) as record_mock,
        ):
            self._post_webhook()
        record_mock.assert_called_once_with(fetched_data)
