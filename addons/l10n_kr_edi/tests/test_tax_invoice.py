# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import freeze_time, tagged

from .common import BAROBILL_NOT_FOUND, TestL10nKrEdiCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nKrEdiTaxInvoice(TestL10nKrEdiCommon):

    def test_prepare_tax_invoice_values(self):
        invoice = self._create_kr_invoice(lines=[
            {'name': 'Goods', 'l10n_kr_edi_supply_date': '2026-11-03'},
            {'name': 'Service', 'quantity': 3, 'price_unit': 333},
        ])
        document = self._create_kr_document(invoice, state=False)

        values = self.env['l10n_kr_edi.document']._prepare_tax_invoice_values(invoice)

        self.assertDictEqual(
            {key: values[key] for key in ('IssueDirection', 'TaxInvoiceType', 'TaxType', 'PurposeType', 'ModifyCode', 'WriteDate', 'AmountTotal', 'TaxTotal', 'TotalAmount', 'Remark1', 'SerialNum')},
            {
                'IssueDirection': 1,
                'TaxInvoiceType': 1,
                'TaxType': 1,
                'PurposeType': 2,
                'ModifyCode': '',
                'WriteDate': '20261124',
                'AmountTotal': '2999',
                'TaxTotal': '300',
                'TotalAmount': '3299',
                'Remark1': '',
                'SerialNum': invoice.name,
            },
        )
        self.assertDictEqual(
            {key: values['InvoicerParty'][key] for key in ('MgtNum', 'CorpNum', 'CEOName', 'BizType', 'ContactID', 'Email')},
            {
                'MgtNum': document.mgt_num,
                'CorpNum': '2208105670',
                'CEOName': 'Kim Daepyo',
                'BizType': '',
                'ContactID': 'barobill_user',
                'Email': 'company@example.kr',
            },
        )
        self.assertDictEqual(
            {key: values['InvoiceeParty'][key] for key in ('CorpNum', 'CorpName', 'CEOName', 'BizType')},
            {'CorpNum': '1238102348', 'CorpName': '(주)Partner A', 'CEOName': 'Lee Daepyo', 'BizType': 'Wholesale'},
        )
        self.assertEqual(
            [
                {key: line[key] for key in ('PurchaseExpiry', 'Name', 'ChargeableUnit', 'UnitPrice', 'Amount', 'Tax')}
                for line in values['TaxInvoiceTradeLineItems']['TaxInvoiceTradeLineItem']
            ],
            [
                {'PurchaseExpiry': '20261103', 'Name': 'Goods', 'ChargeableUnit': '2.00', 'UnitPrice': '1000.00', 'Amount': '2000', 'Tax': '200'},
                {'PurchaseExpiry': '', 'Name': 'Service', 'ChargeableUnit': '3.00', 'UnitPrice': '333.00', 'Amount': '999', 'Tax': '100'},
            ],
        )

    def test_prepare_tax_exempt_invoice_values(self):
        invoice = self._create_kr_invoice(taxes=self.tax_exempt, l10n_kr_issuance_type='tax_exempt_invoice')

        values = self.env['l10n_kr_edi.document']._prepare_tax_invoice_values(invoice)

        self.assertEqual((values['TaxInvoiceType'], values['TaxType'], values['TaxTotal']), (2, 3, '0'))
        self.assertFalse(self.env['l10n_kr_edi.document']._get_tax_invoice_errors(invoice))

    def test_prepare_foreign_currency_tax_invoice_values(self):
        currency = self.setup_other_currency('USD', rates=[('2026-01-01', 0.001)])
        invoice = self._create_kr_invoice(currency_id=currency.id)

        values = self.env['l10n_kr_edi.document']._prepare_tax_invoice_values(invoice)

        self.assertEqual((values['AmountTotal'], values['TaxTotal'], values['TotalAmount']), ('2000000', '200000', '2200000'))
        line = values['TaxInvoiceTradeLineItems']['TaxInvoiceTradeLineItem'][0]
        self.assertEqual((line['UnitPrice'], line['Amount'], line['Tax']), ('1000000.00', '2000000', '200000'))
        self.assertFalse(self.env['l10n_kr_edi.document']._get_tax_invoice_errors(invoice))

    def test_send_tax_invoice(self):
        invoice = self._create_kr_invoice()
        responses = {
            'RegistAndIssueTaxInvoice': (1, None),
            'GetTaxInvoiceStatesEX': ([self._tax_invoice_state()], None),
        }

        with self._patch_barobill(responses):
            self._send(invoice, ['kr_edi_tax_invoice'])

        self.assertRecordValues(invoice, [{'l10n_kr_edi_state': 'issued', 'l10n_kr_issuance_type': 'tax_invoice', 'show_reset_to_draft_button': False}])

    def test_send_tax_invoice_with_errors(self):
        self.partner_a.street = False
        invoice = self._create_kr_invoice()

        with self._patch_barobill({}), self.assertRaisesRegex(UserError, "The customer must have an address."):
            self._send(invoice, ['kr_edi_tax_invoice'])

        self.assertFalse(invoice.l10n_kr_edi_state)

    def test_resend_tax_invoice_after_failed_call(self):
        invoice = self._create_kr_invoice()

        with self._patch_barobill({'RegistAndIssueTaxInvoice': (None, "Barobill error -10001")}):
            errors = self.env['l10n_kr_edi.document']._issue_tax_invoice(invoice)

        self.assertEqual(errors, ["Barobill error -10001"])
        document = invoice.l10n_kr_edi_document_ids
        self.assertRecordValues(document, [{'state': False}])
        self.assertFalse(invoice.l10n_kr_edi_state)

        responses = {
            'GetTaxInvoiceStatesEX': [
                ([self._tax_invoice_state(BAROBILL_NOT_FOUND)], None),
                ([self._tax_invoice_state()], None),
            ],
            'RegistAndIssueTaxInvoice': (1, None),
        }
        with self._patch_barobill(responses) as calls:
            self.env['l10n_kr_edi.document']._issue_tax_invoice(invoice)

        self.assertEqual(calls[1][1]['Invoice']['InvoicerParty']['MgtNum'], document.mgt_num)
        self.assertRecordValues(invoice.l10n_kr_edi_document_ids, [{'id': document.id, 'state': 'issued'}])

    def test_send_tax_invoice_already_issued(self):
        invoice = self._create_kr_invoice()
        document = self._create_kr_document(invoice, state=False)
        responses = {'GetTaxInvoiceStatesEX': ([self._tax_invoice_state()], None)}

        with self._patch_barobill(responses):
            errors = self.env['l10n_kr_edi.document']._issue_tax_invoice(invoice)

        self.assertEqual(errors, ["This invoice was already issued on Barobill. Its status has been updated."])
        self.assertRecordValues(invoice.l10n_kr_edi_document_ids, [{'id': document.id, 'state': 'issued'}])

    def test_resend_rejected_tax_invoice(self):
        invoice = self._create_kr_invoice()
        old_document = self._create_kr_document(invoice, 'error')
        self.assertTrue(invoice.show_reset_to_draft_button)
        invoice.button_draft()
        invoice.action_post()
        responses = {
            'RegistAndIssueTaxInvoice': (1, None),
            'GetTaxInvoiceStatesEX': ([self._tax_invoice_state()], None),
        }

        with self._patch_barobill(responses) as calls:
            self._send(invoice, ['kr_edi_tax_invoice'])

        new_document = invoice.l10n_kr_edi_document_ids - old_document
        self.assertEqual(calls[0][1]['Invoice']['InvoicerParty']['MgtNum'], new_document.mgt_num)
        self.assertNotEqual(new_document.mgt_num, old_document.mgt_num)
        self.assertEqual(invoice.l10n_kr_edi_state, 'issued')
        self.assertRecordValues(invoice.l10n_kr_edi_document_ids.sorted('id'), [
            {'id': old_document.id, 'state': 'error'},
            {'id': new_document.id, 'state': 'issued'},
        ])

    def test_late_issuance_warning(self):
        invoice = self._create_kr_invoice(invoice_date='2026-10-31')

        with freeze_time('2026-11-10 14:00:00'):
            self.assertNotIn('l10n_kr_edi_late_issuance', self.create_send_and_print(invoice).alerts or {})
        with freeze_time('2026-11-10 15:00:00'):
            self.assertIn('l10n_kr_edi_late_issuance', self.create_send_and_print(invoice).alerts)

    def test_update_tax_invoice_document_state(self):
        invoice = self._create_kr_invoice()
        document = self._create_kr_document(invoice)
        responses = {'GetTaxInvoiceStatesEX': [
            ([self._tax_invoice_state(nts_send_state=3, NTSSendKey='20261124-41000000-00000001', NTSSendDT='20261124093000')], None),
            ([self._tax_invoice_state(nts_send_state=4, NTSSendKey='20261124-41000000-00000001', NTSSendDT='20261124093000', NTSResultDT='20261124100000')], None),
        ]}

        with self._patch_barobill(responses):
            invoice.action_l10n_kr_edi_refresh_state()
            self.assertRecordValues(document, [{'state': 'sent', 'nts_send_date': datetime(2026, 11, 24, 0, 30)}])
            self.assertEqual(invoice.l10n_kr_edocument_number, '20261124-41000000-00000001')
            invoice.action_l10n_kr_edi_refresh_state()

        self.assertRecordValues(invoice, [{'l10n_kr_edi_state': 'success', 'l10n_kr_edocument_number': '20261124-41000000-00000001'}])
        self.assertRecordValues(document, [{'state': 'success', 'nts_send_date': datetime(2026, 11, 24, 0, 30)}])

    def test_fully_paid_with_unreconciled_payments(self):
        self.company_data['default_journal_bank'].inbound_payment_method_line_ids.payment_account_id = False
        invoice = self._create_kr_invoice()
        cash_receipt = self._create_kr_invoice(partner=self.partner_b)
        unpaid_error = "A cash receipt can only be issued once the invoice is fully paid."

        self.assertIn(unpaid_error, self.env['l10n_kr_edi.document']._get_cash_receipt_errors(cash_receipt))
        self.assertEqual(self.create_send_and_print(cash_receipt).extra_edis, ['kr_edi_cash_receipt'])

        with patch.object(self.env.registry['account.move'], '_get_invoice_in_payment_state', return_value='in_payment'):
            for move in invoice + cash_receipt:
                self._register_payment(move, amount=1000)
            self.assertEqual((invoice + cash_receipt).mapped('payment_state'), ['in_payment', 'in_payment'])
            self.assertFalse(invoice._l10n_kr_edi_is_fully_paid())
            self.assertEqual(self.env['l10n_kr_edi.document']._prepare_tax_invoice_values(invoice)['PurposeType'], 2)
            self.assertIn(unpaid_error, self.env['l10n_kr_edi.document']._get_cash_receipt_errors(cash_receipt))

            for move in invoice + cash_receipt:
                self._register_payment(move, amount=1200)
            self.assertTrue(invoice._l10n_kr_edi_is_fully_paid())
            self.assertEqual(self.env['l10n_kr_edi.document']._prepare_tax_invoice_values(invoice)['PurposeType'], 1)
            self.assertNotIn(unpaid_error, self.env['l10n_kr_edi.document']._get_cash_receipt_errors(cash_receipt))

    def test_cron_refresh_state_in_bulk(self):
        invoices = self._create_kr_invoice() + self._create_kr_invoice()
        cash_receipt = self._create_kr_invoice(partner=self.partner_b)
        for move in invoices + cash_receipt:
            self._create_kr_document(move)
        responses = {
            'GetTaxInvoiceStatesEX': ([self._tax_invoice_state(nts_send_state=4, NTSSendKey='20261124-41000000-00000001'), self._tax_invoice_state(BAROBILL_NOT_FOUND)], None),
            'GetCashBillStates': ([self._cash_receipt_state(3000, NTSConfirmNum='TX0000001')], None),
        }

        with self._patch_barobill(responses) as calls, self.registry_test_mode():
            self.env.ref('l10n_kr_edi.ir_cron_l10n_kr_edi_refresh_state').method_direct_trigger()

        self.assertEqual(
            sorted((operation, kwargs['MgtKeyList']['string']) for operation, kwargs in calls),
            [('GetCashBillStates', cash_receipt.l10n_kr_edi_document_ids.mapped('mgt_num')), ('GetTaxInvoiceStatesEX', invoices[::-1].l10n_kr_edi_document_ids.mapped('mgt_num'))],
        )
        self.assertEqual((invoices + cash_receipt).mapped('l10n_kr_edi_state'), ['issued', 'success', 'success'])

    def test_update_tax_invoice_state_rejected(self):
        invoice = self._create_kr_invoice()
        self._create_kr_document(invoice)
        responses = {'GetTaxInvoiceStatesEX': ([self._tax_invoice_state(nts_send_state=5, NTSSendResult="ERR002")], None)}

        with self._patch_barobill(responses), self.registry_test_mode():
            self.env.ref('l10n_kr_edi.ir_cron_l10n_kr_edi_refresh_state').method_direct_trigger()

        self.assertEqual(invoice.l10n_kr_edi_state, 'error')
        self.assertTrue(invoice.message_ids.filtered(lambda message: "The NTS rejected this document: ERR002: The customer" in message.body))

    def test_cancel_tax_invoice_already_sent(self):
        invoice = self._create_kr_invoice()
        self._create_kr_document(invoice)
        responses = {'GetTaxInvoiceStatesEX': ([self._tax_invoice_state(nts_send_state=4, NTSSendKey='20261124-41000000-00000001')], None)}

        with self._patch_barobill(responses):
            invoice.action_l10n_kr_edi_cancel()

        self.assertEqual(invoice.l10n_kr_edi_state, 'success')
