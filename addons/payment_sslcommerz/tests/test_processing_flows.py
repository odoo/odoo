# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_sslcommerz import const
from odoo.addons.payment_sslcommerz.tests.common import SSLCommerzCommon


@tagged("post_install", "-at_install")
class TestProcessingFlows(SSLCommerzCommon, PaymentHttpCommon):
    @mute_logger("odoo.addons.payment_sslcommerz.controllers.main")
    def test_returning_from_payment_triggers_processing(self):
        self._create_transaction("redirect")
        url = self._build_url(const.PAYMENT_RETURN_ROUTE)
        with (
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction."
                "_send_api_request",
                return_value=self.payment_data,
            ),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record"
            ) as record_mock,
        ):
            self._make_http_post_request(url, data=self.payment_data)
        self.assertEqual(record_mock.call_count, 1)

    @mute_logger("odoo.addons.payment_sslcommerz.controllers.main")
    def test_ipn_notification_triggers_processing(self):
        self._create_transaction("redirect")
        url = self._build_url(const.IPN_ROUTE)
        with (
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction."
                "_send_api_request",
                return_value=self.payment_data,
            ),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record"
            ) as record_mock,
        ):
            self._make_http_post_request(url, data=self.payment_data)
        self.assertEqual(record_mock.call_count, 1)

    @mute_logger("odoo.addons.payment_sslcommerz.controllers.main")
    def test_failed_payment_data_are_processed_without_validation(self):
        self._create_transaction("redirect")
        url = self._build_url(const.IPN_ROUTE)
        failed_data = {
            "tran_id": self.reference,
            "status": "FAILED",
            "verify_key": "status,tran_id",
        }
        failed_data["verify_sign"] = self.sslcommerz._sslcommerz_calculate_signature(failed_data)
        with (
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction."
                "_send_api_request"
            ) as api_mock,
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._record"
            ) as record_mock,
        ):
            self._make_http_post_request(url, data=failed_data)
        self.assertEqual(api_mock.call_count, 0)
        record_mock.assert_called_once_with(failed_data)

    @mute_logger("odoo.addons.payment_sslcommerz.controllers.main", "odoo.addons.payment.utils")
    def test_reject_notification_with_invalid_signature(self):
        self._create_transaction("redirect")
        url = self._build_url(const.IPN_ROUTE)
        data = {**self.payment_data, "verify_sign": "invalid_signature"}
        response = self._make_http_post_request(url, data=data)
        self.assertEqual(response.status_code, 403)

    @mute_logger("odoo.addons.payment_sslcommerz.controllers.main", "odoo.addons.payment.utils")
    def test_reject_notification_with_unsigned_reference(self):
        self._create_transaction("redirect")
        url = self._build_url(const.IPN_ROUTE)
        other_data = {
            "status": "CANCELLED",
            "tran_date": "2026-12-24 10:00:00",
            "tran_id": "other_reference",
            "verify_key": "status,tran_date,tran_id",
        }
        # Move the signed reference into the signed date to replace it with an unsigned one.
        forged_data = {
            **other_data,
            "tran_date": "2026-12-24 10:00:00&tran_id=other_reference",
            "tran_id": self.reference,
            "verify_key": "status,tran_date",
            "verify_sign": self.sslcommerz._sslcommerz_calculate_signature(other_data),
        }
        response = self._make_http_post_request(url, data=forged_data)
        self.assertEqual(response.status_code, 403)

    @mute_logger("odoo.addons.payment_sslcommerz.controllers.main")
    def test_reject_notification_with_mismatching_reference(self):
        self._create_transaction("redirect")
        url = self._build_url(const.PAYMENT_RETURN_ROUTE)
        verified_data = {**self.payment_data, "tran_id": "other_reference"}
        with patch(
            "odoo.addons.payment.models.payment_transaction.PaymentTransaction._send_api_request",
            return_value=verified_data,
        ):
            response = self._make_http_post_request(url, data=self.payment_data)
        self.assertEqual(response.status_code, 403)
