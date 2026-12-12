# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime
from unittest.mock import patch

from odoo import Command
from odoo.tests import freeze_time, tagged

from .common import TestL10nKrEdiCommon

CASH_RECEIPT_SENT = 3000


@freeze_time('2026-11-24 10:00:00')
@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nKrEdiCashReceipt(TestL10nKrEdiCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.early_discount_payment_term = cls.env['account.payment.term'].create({
            'name': '10% discount if paid within 10 days',
            'early_discount': True,
            'discount_percentage': 10,
            'discount_days': 10,
            'line_ids': [Command.create({'value': 'percent', 'value_amount': 100, 'nb_days': 30})],
        })

    def _issue_responses(self, **sent_values):
        return {
            'GetCashBillStates': [self._cash_receipt_state(CASH_RECEIPT_SENT, **sent_values)],
            'RegistAndIssueCashBill': 1,
        }

    def test_self_issued_cash_receipt(self):
        self.partner_b.phone = False
        invoice = self._create_kr_invoice(partner=self.partner_b)
        self._register_payment(invoice, amount=invoice.amount_residual)

        self.assertFalse(self.env['l10n_kr_edi.document']._get_cash_receipt_errors(invoice))
        self.assertEqual(self.env['l10n_kr_edi.document']._prepare_cash_receipt_values(invoice)['IdentityNum'], '0100001234')
        self.assertIn('l10n_kr_edi_self_issued_cash_receipts', self.create_send_and_print(invoice).alerts)

    def test_prepare_cash_receipt_values(self):
        invoice = self._create_kr_invoice(partner=self.partner_b, lines=[{'name': 'Coffee'}, {'name': 'Cake'}])
        self._register_payment(invoice, amount=invoice.amount_residual)
        document = self._create_kr_document(invoice, state=False)

        values = self.env['l10n_kr_edi.document']._prepare_cash_receipt_values(invoice, document.mgt_num)

        self.assertDictEqual(
            {key: values[key] for key in ('MgtKey', 'FranchiseCorpNum', 'FranchiseMemberID', 'IdentityNum', 'TradeDate', 'TradeType', 'TradeUsage', 'TradeMethod', 'ItemName', 'Amount', 'Tax')},
            {
                'MgtKey': document.mgt_num,
                'FranchiseCorpNum': '2208105670',
                'FranchiseMemberID': 'barobill_user',
                'IdentityNum': '01012345678',
                'TradeDate': '20261124',
                'TradeType': 'N',
                'TradeUsage': '1',
                'TradeMethod': '5',
                'ItemName': 'Coffee and 1 more',
                'Amount': '4000',
                'Tax': '400',
            },
        )

    def test_cash_receipt_date(self):
        invoice = self._create_kr_invoice(partner=self.partner_b, invoice_date='2026-11-20')
        old_invoice = self._create_kr_invoice(partner=self.partner_b, invoice_date='2026-11-20')
        self._register_payment(invoice, amount=1000, payment_date='2026-11-21')
        self._register_payment(invoice, amount=invoice.amount_residual, payment_date='2026-11-23')
        self._register_payment(old_invoice, amount=old_invoice.amount_residual, payment_date='2026-11-22')

        self.assertFalse(self.env['l10n_kr_edi.document']._get_cash_receipt_errors(invoice))
        self.assertEqual(self.env['l10n_kr_edi.document']._prepare_cash_receipt_values(invoice)['TradeDate'], '20261123')
        self.assertEqual(self.env['l10n_kr_edi.document']._get_cash_receipt_errors(old_invoice), ["A cash receipt can only be issued for payments made today or yesterday."])

    def test_cash_receipt_without_payment(self):
        invoice = self._create_kr_invoice(partner=self.partner_b)
        receivable_line = invoice.line_ids.filtered(lambda line: line.display_type == 'payment_term')
        entry = self.env['account.move'].create({
            'move_type': 'entry',
            'line_ids': [
                Command.create({'account_id': receivable_line.account_id.id, 'partner_id': invoice.commercial_partner_id.id, 'credit': invoice.amount_total}),
                Command.create({'account_id': self.company_data['default_account_revenue'].id, 'debit': invoice.amount_total}),
            ],
        })
        entry.action_post()
        (receivable_line + entry.line_ids.filtered(lambda line: line.account_id == receivable_line.account_id)).reconcile()

        self.assertEqual(invoice.payment_state, 'paid')
        self.assertEqual(
            self.env['l10n_kr_edi.document']._get_cash_receipt_errors(invoice),
            ["A cash receipt can only be issued for an invoice paid by a registered payment or a bank transaction."],
        )

    def test_cash_receipt_early_payment_discount(self):
        payment_term = self.early_discount_payment_term
        for computation, expected_amount, expected_tax in (
            ('included', '1800', '180'),
            ('excluded', '1800', '200'),
            ('mixed', '1800', '180'),
        ):
            with self.subTest(computation=computation):
                payment_term.early_pay_discount_computation = computation
                invoice = self._create_kr_invoice(partner=self.partner_b, invoice_payment_term_id=payment_term.id)
                self._register_payment(invoice)

                self.assertFalse(self.env['l10n_kr_edi.document']._get_cash_receipt_errors(invoice))
                values = self.env['l10n_kr_edi.document']._prepare_cash_receipt_values(invoice)
                self.assertEqual((values['Amount'], values['Tax']), (expected_amount, expected_tax))

        invoices = self._create_kr_invoice(partner=self.partner_b, invoice_payment_term_id=payment_term.id)
        invoices += self._create_kr_invoice(partner=self.partner_b, invoice_payment_term_id=payment_term.id)
        self._register_payment(invoices)
        self.assertIn(
            "The early payment discount was granted on a payment covering several invoices. Register a separate payment for this invoice to issue a cash receipt.",
            self.env['l10n_kr_edi.document']._get_cash_receipt_errors(invoices[0]),
        )

    def test_cash_receipt_early_payment_discount_without_outstanding_account(self):
        self.company_data['default_journal_bank'].inbound_payment_method_line_ids.payment_account_id = False
        discounted_invoice = self._create_kr_invoice(partner=self.partner_b, invoice_payment_term_id=self.early_discount_payment_term.id)
        partially_paid_invoice = self._create_kr_invoice(partner=self.partner_b, invoice_payment_term_id=self.early_discount_payment_term.id)
        discount_error = "This invoice was paid with an early payment discount, which is only booked once the payment is reconciled with its bank transaction. Reconcile it to issue a cash receipt."
        unpaid_error = "A cash receipt can only be issued once the invoice is fully paid."

        with patch.object(self.env.registry['account.move'], '_get_invoice_in_payment_state', return_value='in_payment'):
            self._register_payment(discounted_invoice)
            self._register_payment(partially_paid_invoice, amount=1000)

            errors = self.env['l10n_kr_edi.document']._get_cash_receipt_errors(discounted_invoice)
            self.assertIn(discount_error, errors)
            self.assertNotIn(unpaid_error, errors)
            errors = self.env['l10n_kr_edi.document']._get_cash_receipt_errors(partially_paid_invoice)
            self.assertIn(unpaid_error, errors)
            self.assertNotIn(discount_error, errors)

    def test_send_cash_receipt(self):
        invoice = self._create_kr_invoice(partner=self.partner_b)
        self._register_payment(invoice, amount=invoice.amount_residual)

        with self._patch_barobill(self._issue_responses(NTSConfirmNum='TX0000001', NTSSendDT='20261124190000', NTSConfirmDT='20261124200000')) as calls:
            self._send(invoice, ['kr_edi_cash_receipt'])

        self.assertEqual(calls[0][1]['UserID'], 'barobill_user')
        self.assertRecordValues(invoice, [{'l10n_kr_edi_state': 'success', 'l10n_kr_edocument_number': 'TX0000001'}])
        self.assertRecordValues(invoice.l10n_kr_edi_document_ids, [{
            'document_type': 'cash_receipt',
            'state': 'success',
            'nts_send_date': datetime(2026, 11, 24, 10, 0),
        }])

    def test_resend_rejected_cash_receipt(self):
        invoice = self._create_kr_invoice(partner=self.partner_b)
        self._register_payment(invoice, amount=invoice.amount_residual)
        old_document = self._create_kr_document(invoice, 'error')

        with self._patch_barobill(self._issue_responses()) as calls:
            self._send(invoice, ['kr_edi_cash_receipt'])

        new_document = invoice.l10n_kr_edi_document_ids - old_document
        self.assertEqual(calls[0][1]['Invoice']['MgtKey'], new_document.mgt_num)
        self.assertNotEqual(new_document.mgt_num, old_document.mgt_num)
        self.assertEqual(invoice.l10n_kr_edi_state, 'success')

    def test_cancel_cash_receipt(self):
        invoice = self._create_kr_invoice(partner=self.partner_b)
        self._create_kr_document(invoice, 'success')
        credit_note = self._reverse_invoice(invoice, post=True)

        self.assertFalse(credit_note._l10n_kr_edi_get_amendment_issuance_error())
        self.assertFalse(self.env['l10n_kr_edi.document']._get_cash_receipt_errors(credit_note))
        responses = self._issue_responses(NTSConfirmNum='TX0000002')
        responses['CancelCashBillEx'] = 1
        with self._patch_barobill(responses) as calls:
            self._send(credit_note, ['kr_edi_cash_receipt'])

        self.assertEqual(calls[0], ('CancelCashBillEx', {
            'CERTKEY': 'certificate_key',
            'CorpNum': '2208105670',
            'UserID': 'barobill_user',
            'MgtKey': invoice.l10n_kr_edi_document_ids.mgt_num,
            'CancelMgtKey': credit_note.l10n_kr_edi_document_ids.mgt_num,
            'SMSSendYN': False,
            'MailTitle': '',
        }))
        self.assertRecordValues(credit_note, [{'l10n_kr_edi_state': 'success', 'l10n_kr_edocument_number': 'TX0000002'}])

    def test_partially_cancel_cash_receipt(self):
        invoice = self._create_kr_invoice(partner=self.partner_b)
        self._create_kr_document(invoice, 'success')
        credit_note = self._reverse_invoice(invoice)
        credit_note.invoice_line_ids.quantity = 1
        credit_note.action_post()

        responses = self._issue_responses()
        responses['CancelCashBillPartialEx'] = 1
        with self._patch_barobill(responses) as calls:
            self._send(credit_note, ['kr_edi_cash_receipt'])

        self.assertEqual(calls[0][0], 'CancelCashBillPartialEx')
        self.assertDictEqual(
            {key: calls[0][1][key] for key in ('MgtKey', 'CancelMgtKey', 'CancelAmount', 'CancelTax', 'CancelServiceCharge')},
            {
                'MgtKey': invoice.l10n_kr_edi_document_ids.mgt_num,
                'CancelMgtKey': credit_note.l10n_kr_edi_document_ids.mgt_num,
                'CancelAmount': '1000',
                'CancelTax': '100',
                'CancelServiceCharge': '0',
            },
        )

    def test_print_cash_receipt(self):
        cash_receipts = self._create_kr_invoice(partner=self.partner_b) + self._create_kr_invoice(partner=self.partner_b)
        documents = self._create_kr_document(cash_receipts[0], 'success') + self._create_kr_document(cash_receipts[1], 'success')
        print_url = 'https://testws.baroservice.com/print/cash_receipts'

        with self._patch_barobill({'GetCashBillsPrintURL': print_url}) as calls:
            action = cash_receipts.action_l10n_kr_edi_print('cash_receipt')

        self.assertEqual(action, {'type': 'ir.actions.act_url', 'url': print_url, 'target': 'new'})
        self.assertEqual(calls, [('GetCashBillsPrintURL', {
            'CERTKEY': 'certificate_key',
            'CorpNum': '2208105670',
            'UserID': 'barobill_user',
            'MgtKeyList': {'string': documents.mapped('mgt_num')},
        })])
