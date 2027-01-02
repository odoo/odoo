import json
from unittest.mock import patch

from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_flitt import const
from odoo.addons.payment_flitt.tests.common import FlittCommon


@tagged("post_install", "-at_install")
class TestProcessingFlows(FlittCommon, PaymentHttpCommon):
    def _post_webhook(self, data):
        return self.url_open(
            self._build_url(const.WEBHOOK_ROUTE),
            data=json.dumps(data),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

    @mute_logger("odoo.addons.payment_flitt.controllers.main")
    def test_return_from_checkout_records_fetched_status(self):
        self._create_transaction("redirect")
        url = self._build_url(const.PAYMENT_RETURN_ROUTE)
        fetched_data = dict(self.payment_data, order_status="declined")
        for make_request in (self._make_http_get_request, self._make_http_post_request):
            with (
                self.subTest(method=make_request.__name__),
                patch(
                    "odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request",
                    return_value=fetched_data,
                ) as api_mock,
                patch(
                    "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record",
                ) as record_mock,
            ):
                make_request(url, self.payment_data)
                self.assertEqual(api_mock.call_args.args[1], "status/order_id")
                record_mock.assert_called_once_with(fetched_data)

    @mute_logger("odoo.addons.payment_flitt.controllers.main")
    def test_webhook_with_valid_signature_triggers_processing(self):
        self._create_transaction("redirect")
        data = dict(self.payment_data, signature=self.provider._flitt_calculate_signature(self.payment_data))
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record",
        ) as record_mock:
            response = self._post_webhook(data)
        self.assertEqual(response.status_code, 200)
        record_mock.assert_called_once_with(data)

    @mute_logger("odoo.addons.payment_flitt.controllers.main", "odoo.addons.payment.utils")
    def test_webhook_with_invalid_signature_is_rejected(self):
        self._create_transaction("redirect")
        signature = self.provider._flitt_calculate_signature(self.payment_data)
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record",
        ) as record_mock:
            for data in (self.payment_data, dict(self.payment_data, amount="1", signature=signature)):
                with self.subTest(signature=data.get("signature")):
                    self.assertEqual(self._post_webhook(data).status_code, 403)
        record_mock.assert_not_called()
