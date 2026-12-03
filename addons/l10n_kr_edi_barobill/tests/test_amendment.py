# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import TestL10nKrEdiCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nKrEdiAmendment(TestL10nKrEdiCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.invoice = cls._create_invoice_one_line(product_id=cls.product_a, quantity=2, invoice_date='2026-11-24', post=True)
        cls.invoice.write({
            'l10n_kr_issuance_type': 'tax_invoice',
            'l10n_kr_edocument_number': '20261124-41000000-00000001',
        })
        cls._create_kr_document(cls.invoice, 'success')

    def _issue_responses(self):
        return {
            'GetTaxInvoiceStatesEX': [self._tax_invoice_status()],
            'RegistAndIssueTaxInvoice': 1,
        }

    def test_send_credit_note(self):
        credit_note = self._reverse_invoice(self.invoice, l10n_kr_edi_amendment_code='3')
        credit_note.invoice_line_ids.quantity = 1
        credit_note.action_post()

        with self._patch_barobill(self._issue_responses()) as calls:
            self._send(credit_note, ['kr_edi_tax_invoice'])

        values = calls[0][1]['Invoice']
        self.assertEqual(
            (values['ModifyCode'], values['Remark1'], values['Remark2'], values['AmountTotal'], values['TaxTotal'], values['TotalAmount']),
            ('3', '20261124-41000000-00000001', 'Original invoice date: 2026-11-24', '-1000', '-100', '-1100'),
        )
        self.assertEqual(credit_note.l10n_kr_edi_status, 'issued')

    def test_reversal_wizard_flags(self):
        unissued_invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        cash_receipt = self._create_invoice_one_line(product_id=self.product_a, quantity=2, partner_id=self.partner_b, post=True)
        self._create_kr_document(cash_receipt, 'success')

        for moves, code, expected in (
            (self.invoice, False, (True, False, False)),
            (self.invoice, '1', (True, False, True)),
            (self.invoice + unissued_invoice, False, (False, True, False)),
            (unissued_invoice, False, (False, False, False)),
            (cash_receipt, False, (False, False, False)),
        ):
            with self.subTest(moves=moves.mapped('name'), code=code):
                wizard = self.env['account.move.reversal'].with_context(active_model='account.move', active_ids=moves.ids).create({
                    'journal_id': moves[0].journal_id.id,
                    'l10n_kr_edi_amendment_code': code,
                })
                self.assertEqual((wizard.l10n_kr_edi_is_amendment, wizard.l10n_kr_edi_is_mixed, wizard.l10n_kr_edi_is_replacement), expected)

    def test_reversal_date(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, invoice_date='2026-11-20', l10n_kr_issuance_type='tax_invoice', post=True)
        self._create_kr_document(invoice, 'success')
        wizard = self.env['account.move.reversal'].with_context(active_model='account.move', active_ids=invoice.ids).create({
            'journal_id': invoice.journal_id.id,
        })
        self.assertEqual(wizard.date, fields.Date.context_today(wizard))

        for code, expected_date in (('1', '2026-11-20'), ('2', fields.Date.context_today(wizard)), ('5', '2026-11-20'), ('6', '2026-11-20')):
            wizard.l10n_kr_edi_amendment_code = code
            self.assertEqual(wizard.date, fields.Date.to_date(expected_date))

    def test_replacement_invoice_date(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, invoice_date='2026-11-20', l10n_kr_issuance_type='tax_invoice', post=True)
        self._create_kr_document(invoice, 'success')

        new_invoice = self._reverse_invoice(invoice, is_modify=True, l10n_kr_edi_amendment_code='1', date=fields.Date.context_today(invoice))

        self.assertRecordValues(new_invoice, [{'invoice_date': fields.Date.to_date('2026-11-20'), 'date': fields.Date.to_date('2026-11-20')}])

    def test_send_replacement_invoice(self):
        new_invoice = self._reverse_invoice(self.invoice, is_modify=True, l10n_kr_edi_amendment_code='1')
        credit_note = new_invoice.l10n_kr_edi_reversal_move_id
        new_invoice.action_post()

        self.assertRecordValues(new_invoice, [{
            'l10n_kr_edi_amendment_code': '1',
            'l10n_kr_edi_origin_move_id': self.invoice.id,
        }])
        self.assertRecordValues(credit_note, [{
            'l10n_kr_edi_amendment_code': '1',
            'reversed_entry_id': self.invoice.id,
            'state': 'posted',
        }])
        self.assertIn('l10n_kr_edi_cancelling_credit_notes', self.create_send_and_print(new_invoice, extra_edis=['kr_edi_tax_invoice']).alerts)

        with self._patch_barobill(self._issue_responses()) as calls:
            self._send(new_invoice, ['kr_edi_tax_invoice'])

        issued_values = [kwargs['Invoice'] for operation, kwargs in calls if operation == 'RegistAndIssueTaxInvoice']
        self.assertEqual(
            [(values['InvoicerParty']['MgtNum'], values['ModifyCode'], values['TotalAmount']) for values in issued_values],
            [
                (credit_note.l10n_kr_edi_document_ids.mgt_num, '1', '-2200'),
                (new_invoice.l10n_kr_edi_document_ids.mgt_num, '1', '2200'),
            ],
        )
        self.assertEqual((credit_note + new_invoice).mapped('l10n_kr_edi_status'), ['issued', 'issued'])

    def test_replacement_credit_note_cannot_be_sent_alone(self):
        new_invoice = self._reverse_invoice(self.invoice, is_modify=True, l10n_kr_edi_amendment_code='1')
        credit_note = new_invoice.l10n_kr_edi_reversal_move_id

        wizard = self.create_send_and_print(credit_note, extra_edis=['kr_edi_tax_invoice'])

        self.assertIn('l10n_kr_edi_unsendable_moves', wizard.alerts)
        with self._patch_barobill({}), self.assertRaisesRegex(UserError, "Send the new invoice instead."):
            wizard.action_send_and_print()

    def test_debit_note(self):
        debit_note = self._create_debit_note(self.invoice, post=True)

        self.assertRecordValues(debit_note, [{
            'l10n_kr_edi_amendment_code': '2',
            'l10n_kr_edi_origin_move_id': self.invoice.id,
        }])
        self.assertFalse(self.env['l10n_kr_edi.document']._get_tax_invoice_errors(debit_note))

        debit_note.l10n_kr_edi_amendment_code = '3'
        self.assertEqual(self.env['l10n_kr_edi.document']._get_tax_invoice_errors(debit_note), ["A debit note can only be issued for a change in supply value."])

    def test_amendment_errors(self):
        unlinked_credit_note = self._create_invoice_one_line(product_id=self.product_a, quantity=2, move_type='out_refund', post=True)
        unissued_invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        credit_note_of_unissued = self._reverse_invoice(unissued_invoice, l10n_kr_edi_amendment_code='3', post=True)
        other_type_credit_note = self._reverse_invoice(self.invoice, l10n_kr_edi_amendment_code='3')
        other_type_credit_note.l10n_kr_issuance_type = 'tax_exempt_invoice'
        partial_cancellation = self._reverse_invoice(self.invoice, l10n_kr_edi_amendment_code='4')
        partial_cancellation.invoice_line_ids.quantity = 1
        partial_cancellation.action_post()
        invoice_without_reason = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        credit_note_without_reason = self._reverse_invoice(invoice_without_reason, post=True)
        self._create_kr_document(invoice_without_reason, 'success')
        replacement_invoice = self._reverse_invoice(self.invoice, is_modify=True, l10n_kr_edi_amendment_code='1')
        replacement_invoice.l10n_kr_edi_reversal_move_id.button_draft()
        replacement_invoice.action_post()

        for move, expected_errors in (
            (unlinked_credit_note, ["A credit note can only be issued through Barobill when it is linked to its original invoice."]),
            (credit_note_of_unissued, [f"The original invoice {unissued_invoice.name} must be issued through Barobill first."]),
            (other_type_credit_note, [f"The proof of issuance must be the same as on the original invoice {self.invoice.name}."]),
            (partial_cancellation, ["This amendment reason requires the credit note to cancel the full original invoice."]),
            (credit_note_without_reason, ["This credit note has no amendment reason, so it cannot be issued as an amended e-Tax Invoice. Cancel it and reverse the original invoice again with an amendment reason."]),
            (replacement_invoice, [
                f"The credit note {replacement_invoice.l10n_kr_edi_reversal_move_id.display_name} that cancels the original invoice must be confirmed first.",
            ]),
        ):
            with self.subTest(move=move.display_name):
                error = move._l10n_kr_edi_get_amendment_issuance_error()
                errors = [error] if error else self.env['l10n_kr_edi.document']._get_tax_invoice_errors(move)
                self.assertEqual(errors, expected_errors)
