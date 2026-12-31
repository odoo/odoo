from unittest.mock import patch

from odoo import Command
from odoo.tests.common import tagged

from odoo.addons.pos_bancontact_pay.tests.test_webhook import TestWebhook


@tagged("post_install", "-at_install")
class TestSelfOrderWebhook(TestWebhook):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.kiosk = cls.env["pos.config"].create(
            {
                "name": "Kiosk Test",
                "self_ordering_default_user_id": cls.pos_user.id,
                "self_ordering_mode": "kiosk",
                "self_ordering_pay_after": "each",
                "payment_method_ids": [
                    Command.link(cls.bank_payment_method.id),
                    Command.link(cls.payment_method_display.id),
                ],
            },
        )

    def test_bancontact_webhook_success(self):
        bancontact_id = "any_id"
        self._create_pending_payment(bancontact_id, config=self.kiosk)
        payload = self._make_payload(bancontact_id, "SUCCEEDED")

        with self.mock_verify_signature(), self._notify_self_order_patcher() as mock_notify:
            response = self._post_bancontact_webhook(self.kiosk.id, payload)
            self.assertEqual(response.status_code, 200)
            self._assert_notify_count(mock_notify, "FINALIZE_BANCONTACT_PAY_KIOSK_PAYMENT", 1)
            self._assert_notify_finalize_kiosk_payment(mock_notify, bancontact_id, "SUCCEEDED")

    def test_bancontact_webhook_error(self):
        for bancontact_status in ("AUTHORIZATION_FAILED", "FAILED", "EXPIRED", "CANCELLED"):
            bancontact_id = f"any_id_{bancontact_status}"
            self._create_pending_payment(bancontact_id, config=self.kiosk)
            payload = self._make_payload(bancontact_id, bancontact_status)

            with self.mock_verify_signature(), self._notify_self_order_patcher() as mock_notify:
                response = self._post_bancontact_webhook(self.kiosk.id, payload)
                self.assertEqual(response.status_code, 200)
                self._assert_notify_count(mock_notify, "FINALIZE_BANCONTACT_PAY_KIOSK_PAYMENT", 1)
                self._assert_notify_finalize_kiosk_payment(mock_notify, bancontact_id, bancontact_status)

    def _notify_self_order_patcher(self):
        return patch.object(self.env.registry["pos.config"], "_notify_self_order")

    def _assert_notify_finalize_kiosk_payment(self, mock_notify, bancontact_id, bancontact_status):
        error = None
        if bancontact_status == "CANCELLED":
            error = "Payment cancelled"
        elif bancontact_status == "EXPIRED":
            error = "Payment expired"

        expected_payload = {
            "status": "success" if bancontact_status == "SUCCEEDED" else "fail",
            "error": error,
            "bancontact_id": bancontact_id,
        }
        self._assert_notify_with(mock_notify, "FINALIZE_BANCONTACT_PAY_KIOSK_PAYMENT", expected_payload)
