# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment_authorize.tests.common import AuthorizeCommon


@tagged("post_install", "-at_install")
class TestRefundFlows(AuthorizeCommon):
    def test_refunding_voided_tx_cancels_it(self):
        """Test that refunding a transaction that has been voided from Authorize.net side cancels
        it on Odoo."""
        source_tx = self._create_transaction("direct", state="done")
        with patch(
            "odoo.addons.payment_authorize.models.authorize_request.AuthorizeAPI"
            ".get_transaction_details",
            return_value={"transaction": {"transactionStatus": "voided"}},
        ):
            child_tx = source_tx._refund(amount_to_refund=source_tx.amount)
        self.assertEqual(child_tx.state, "cancel")

    def test_refunding_refunded_tx_creates_refund_tx(self):
        """Test that refunding a transaction that has been refunded from Authorize.net side creates
        a refund transaction on Odoo."""
        source_tx = self._create_transaction("direct", state="done")
        with patch(
            "odoo.addons.payment_authorize.models.authorize_request.AuthorizeAPI"
            ".get_transaction_details",
            return_value={"transaction": {"transactionStatus": "refundSettledSuccessfully"}},
        ):
            source_tx._refund(amount_to_refund=source_tx.amount)
        refund_tx = self.env["payment.transaction"].search([
            ("source_transaction_id", "=", source_tx.id)
        ])
        self.assertTrue(refund_tx)

    @mute_logger("odoo.addons.payment_authorize.models.payment_transaction")
    def test_refunding_authorized_tx_voids_it(self):
        """Test that refunding a transaction that is still authorized on Authorize.net side voids
        it on Authorize.net instead of refunding it."""
        source_tx = self._create_transaction("direct", state="done")
        with (
            patch(
                "odoo.addons.payment_authorize.models.authorize_request.AuthorizeAPI"
                ".get_transaction_details",
                return_value={"transaction": {"transactionStatus": "authorizedPendingCapture"}},
            ),
            patch(
                "odoo.addons.payment_authorize.models.authorize_request.AuthorizeAPI.void",
                return_value={"dummy": True},
            ) as void_mock,
        ):
            source_tx._refund(amount_to_refund=source_tx.amount)
        self.assertEqual(void_mock.call_count, 1)

    @mute_logger("odoo.addons.payment_authorize.models.payment_transaction")
    def test_refunding_captured_tx_refunds_it_and_creates_refund_tx(self):
        """Test that refunding a transaction that is captured on Authorize.net side captures it and
        create a refund transaction on Odoo."""
        source_tx = self._create_transaction("direct", state="done")
        with (
            patch(
                "odoo.addons.payment_authorize.models.authorize_request.AuthorizeAPI"
                ".get_transaction_details",
                return_value={"transaction": {"transactionStatus": "settledSuccessfully"}},
            ),
            patch(
                "odoo.addons.payment_authorize.models.authorize_request.AuthorizeAPI.refund",
                return_value={"dummy": True},
            ) as refund_mock,
        ):
            source_tx._refund(amount_to_refund=source_tx.amount)
        self.assertEqual(refund_mock.call_count, 1)
        refund_tx = self.env["payment.transaction"].search([
            ("source_transaction_id", "=", source_tx.id)
        ])
        self.assertTrue(refund_tx)

    def test_voided_refund_tx_is_done(self):
        """Test that voided refund transactions due to the payment not being settled yet are
        correctly marked as done."""
        self._disable_process_patcher()
        source_tx = self._create_transaction("direct", state="done")
        with (
            patch(
                "odoo.addons.payment_authorize.models.authorize_request.AuthorizeAPI"
                ".get_transaction_details",
                return_value={"transaction": {"transactionStatus": "authorizedPendingCapture"}},
            ),
            patch(
                "odoo.addons.payment_authorize.models.authorize_request.AuthorizeAPI.void",
                return_value={"x_response_code": "1", "x_type": "void"},
            ),
            patch(
                "odoo.addons.payment.models.payment_transaction.PaymentTransaction._validate_amount"
            ),
        ):
            refund_tx = source_tx._refund(amount_to_refund=source_tx.amount)
            self._run_processing()
        self.assertEqual(refund_tx.state, "done")

    def test_partial_refund_raises_on_unsettled_tx(self):
        """Partially refunding a transaction that is not settled yet should raise a UserError."""
        source_tx = self._create_transaction("direct", state="done")
        with (
            patch(
                "odoo.addons.payment_authorize.models.authorize_request.AuthorizeAPI"
                ".get_transaction_details",
                return_value={"transaction": {"transactionStatus": "capturedPendingSettlement"}},
            ),
            self.assertRaises(UserError),
        ):
            source_tx._refund(amount_to_refund=source_tx.amount - 1)
