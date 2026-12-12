from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import TestL10nEgEdiPosCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nEgEdiPosSendFlow(TestL10nEgEdiPosCommon):

    def test_send_with_invalid_data_yields_error_state_and_skips_http(self):
        """check_data failure short-circuits the send: state=error[_test],
        to_invoice=False, no http call."""
        self.eg_product_untaxed.taxes_id = [Command.set(self.eg_tax_uncoded.ids)]
        order = self._create_unpaid_order()
        with self._assert_no_eta_call():
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'error_test')
        self.assertFalse(order.to_invoice)

    def test_warning_blocking_level_keeps_state_to_send_and_clears_uuid(self):
        """A 'warning' blocking level (retryable transport error) parks the
        order in to_send with the uuid cleared for the next retry."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_response_warning()):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'to_send')
        self.assertEqual(order.l10n_eg_edi_pos_uuid, '')
        self.assertFalse(order.to_invoice)

    def test_error_blocking_level_yields_error_state_and_to_invoice_false(self):
        """A non-retryable 'error' blocking level lands the order in
        error[_test] with the uuid cleared."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_response_error()):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'error_test')
        self.assertEqual(order.l10n_eg_edi_pos_uuid, '')
        self.assertFalse(order.to_invoice)

    def test_accepted_document_yields_sent_state_with_qr_and_chatter_attachment(self):
        """Acceptance lands the order in sent[_test]: QR populated, submission
        uuid set, error cleared, envelope attached to a chatter message."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid(submission_id='SUB-A')):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'sent_test')
        self.assertTrue(order.l10n_eg_edi_pos_qr)
        self.assertEqual(order.l10n_eg_edi_pos_submission_uuid, 'SUB-A')
        self.assertEqual(order.l10n_eg_edi_pos_error, '')
        messages_with_attachment = order.message_ids.filtered(lambda m: m.attachment_ids)
        self.assertTrue(messages_with_attachment, "Expected a chatter message carrying the envelope")
        attached_envelope = messages_with_attachment.attachment_ids.filtered(
            lambda a: a.res_field == 'l10n_eg_edi_pos_json_doc_file'
        )
        self.assertTrue(attached_envelope, "Expected the envelope attachment to be linked to the chatter post")

    def test_rejected_document_yields_rejected_state_with_uuid_retained(self):
        """Rejection lands the order in rejected[_test] with the uuid retained
        so a resend can carry it as referenceOldUUID."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_rejects_any_uuid(message='Bad VAT')):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'rejected_test')
        self.assertTrue(order.l10n_eg_edi_pos_uuid)
        self.assertIn('Bad VAT', order.l10n_eg_edi_pos_error)
        self.assertFalse(order.to_invoice)

    def test_unknown_response_shape_yields_error_state(self):
        """Empty data with no accept/reject for the uuid falls through to the
        "Unexpected response from ETA." error branch."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_response_unknown()):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, 'error_test')
        self.assertIn('Unexpected response from ETA', order.l10n_eg_edi_pos_error)
        self.assertEqual(order.l10n_eg_edi_pos_uuid, '')

    def test_first_accepted_receipt_seeds_chain(self):
        """The first accepted receipt populates config.l10n_eg_edi_pos_last_uuid;
        that value becomes the previousUUID of the next receipt."""
        self.assertFalse(self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid)
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(order)
        self.assertEqual(self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid, order.l10n_eg_edi_pos_uuid)

    def test_rejected_receipt_does_not_advance_chain(self):
        """A rejected receipt does not update config.last_uuid — the chain
        head stays at the previous accepted receipt's uuid."""
        first = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(first)
        chain_head = self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid

        second = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_rejects_any_uuid(message='Nope')):
            self._pay(second)
        self.assertEqual(self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid, chain_head)

    def test_errored_receipt_does_not_advance_chain(self):
        """A transport-errored receipt does not update config.last_uuid."""
        first = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(first)
        chain_head = self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid

        second = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_response_error()):
            self._pay(second)
        self.assertEqual(self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid, chain_head)

    def test_accepted_refund_advances_chain(self):
        """An accepted refund advances config.last_uuid to the refund's uuid."""
        original = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(original)
        refund = self._refund_of(original)
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(refund)
        self.assertEqual(self.eg_pos_config.sudo().l10n_eg_edi_pos_last_uuid, refund.l10n_eg_edi_pos_uuid)

    def _create_sent_order(self):
        """An order accepted by ETA as an e-receipt, so it carries a QR."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_accepts_any_uuid()):
            self._pay(order)
        self.assertEqual(order.l10n_eg_edi_pos_state, "sent_test")
        self.assertTrue(order.l10n_eg_edi_pos_qr)
        return order

    def test_invoice_of_a_sent_receipt_is_signed_and_skips_e_invoicing(self):
        """The sale is already reported through the receipt, so the invoice is
        created without going through the ETA e-invoice flow."""
        order = self._create_sent_order()
        order.action_pos_order_invoice()
        pos_invoice = order.account_move
        self.assertTrue(pos_invoice.l10n_eg_is_signed)
        regular_invoice = self.init_invoice(
            "out_invoice",
            partner=self.eg_individual_customer,
            products=self.eg_product_untaxed.product_variant_id,
            post=True,
        )
        for mode in ("demo", "preproduction", "production"):
            with self.subTest(mode=mode):
                self.company.l10n_eg_edi_api_mode = mode
                self.assertTrue(regular_invoice._is_l10n_eg_edi_applicable(mode))
                self.assertFalse(pos_invoice._is_l10n_eg_edi_applicable(mode))

    def test_invoice_of_a_sent_receipt_carries_the_receipt_qr(self):
        """The QR printed on the receipt is the one printed on the invoice, and
        it is not gated by the e-invoice submission state."""
        order = self._create_sent_order()
        order.action_pos_order_invoice()
        pos_invoice = order.account_move
        self.assertEqual(pos_invoice.l10n_eg_qr_code, order.l10n_eg_edi_pos_qr)
        self.assertEqual(pos_invoice.l10n_eg_edi_submission_state, "to_send")
        self.assertTrue(pos_invoice._l10n_eg_eta_should_print_qr_code())

    def test_signing_an_invoice_of_a_sent_receipt_is_a_no_op(self):
        """The "Sign Invoice (ETA)" list action (action_l10n_eg_sign_invoices) must
        skip an invoice whose sale was already fiscalised as an e-receipt."""
        order = self._create_sent_order()
        order.action_pos_order_invoice()
        pos_invoice = order.account_move
        pos_invoice.action_post_sign_invoices()
        self.assertFalse(pos_invoice.l10n_eg_eta_json_doc_file)

    def test_sent_receipts_cannot_be_consolidated_on_one_invoice(self):
        """Each e-receipt is its own fiscal document, so several of them cannot
        share one invoice and one QR."""
        orders = self._create_sent_order() | self._create_sent_order()
        with self.assertRaisesRegex(UserError, "invoiced one by one"):
            orders._generate_pos_order_invoice()

    def _assert_invoice_goes_through_e_invoicing(self, invoice):
        """An invoice whose sale has no e-receipt is reported to ETA as an e-invoice."""
        self.assertFalse(invoice.l10n_eg_is_signed)
        self.assertFalse(invoice.l10n_eg_qr_code)
        self.assertTrue(invoice._is_l10n_eg_edi_applicable(invoice.company_id.l10n_eg_edi_api_mode))
        self.assertFalse(invoice._l10n_eg_eta_should_print_qr_code())

    def test_invoice_with_e_receipts_disabled_goes_through_e_invoicing(self):
        """With e-receipts disabled, a sale to a business is only reported to ETA
        through its invoice, so the invoice must stay in the e-invoice flow."""
        self.eg_pos_config.sudo().l10n_eg_edi_pos_enable = False
        order = self._create_unpaid_order(partner=self.eg_business_customer)
        with self._assert_no_eta_call():
            self._pay(order)
        self.assertFalse(order.l10n_eg_edi_pos_qr)
        order.action_pos_order_invoice()
        self._assert_invoice_goes_through_e_invoicing(order.account_move)

    def test_invoice_of_a_rejected_receipt_goes_through_e_invoicing(self):
        """A receipt rejected by ETA has no QR, so its sale is reported through the invoice."""
        order = self._create_unpaid_order()
        with self._mock_eta(send_response=self._eta_rejects_any_uuid()):
            self._pay(order)
        self.assertFalse(order.l10n_eg_edi_pos_qr)
        order.action_pos_order_invoice()
        self._assert_invoice_goes_through_e_invoicing(order.account_move)
