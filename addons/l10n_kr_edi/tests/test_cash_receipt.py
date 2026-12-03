# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime

from odoo.tests import freeze_time, tagged

from .common import TestL10nKrEdiCommon

CASH_RECEIPT_SENT = 3000


@freeze_time('2026-11-24 10:00:00')
@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nKrEdiCashReceipt(TestL10nKrEdiCommon):

    def _issue_responses(self, **sent_values):
        return {
            'GetCashBillStates': ([self._cash_receipt_state(CASH_RECEIPT_SENT, **sent_values)], None),
            'RegistAndIssueCashBill': (1, None),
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

        values = self.env['l10n_kr_edi.document']._prepare_cash_receipt_values(invoice)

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
        responses['CancelCashBillEx'] = (1, None)
        with self._patch_barobill(responses) as calls:
            self._send(credit_note, ['kr_edi_cash_receipt'])

        self.assertEqual(calls[0], ('CancelCashBillEx', {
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
        responses['CancelCashBillPartialEx'] = (1, None)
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
