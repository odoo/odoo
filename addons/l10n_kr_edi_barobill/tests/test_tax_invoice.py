# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
from datetime import datetime
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import freeze_time, tagged

from odoo.addons.l10n_kr_edi_barobill.models.l10n_kr_edi_document import L10N_KR_EDI_BAROBILL_PRINT_MAX_DOCUMENTS

from .common import BAROBILL_NOT_FOUND, TestL10nKrEdiCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nKrEdiTaxInvoice(TestL10nKrEdiCommon):

    def test_prepare_tax_invoice_values(self):
        invoice = self._create_invoice(
            invoice_date='2026-11-24',
            invoice_line_ids=[
                self._prepare_invoice_line(name='Goods', price_unit=1000, quantity=2, tax_ids=self.tax_10, l10n_kr_edi_supply_date='2026-11-03'),
                self._prepare_invoice_line(name='Service', price_unit=333, quantity=3, tax_ids=self.tax_10),
            ],
            post=True,
        )
        document = self._create_kr_document(invoice, status=False)

        values = document._prepare_tax_invoice_values()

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

    def test_prepare_sub_business_number(self):
        site = self.env['res.partner'].create({'name': "Site", 'parent_id': self.partner_a.id, 'type': 'invoice'})
        site_contact = self.env['res.partner'].create({'name': "Site Contact", 'parent_id': site.id})
        for name, invoice_partner, company_number, parent_number, site_number, expected_numbers in (
            ("no number", site, False, False, False, ('', '')),
            ("company only", site, '0001', False, False, ('0001', '')),
            ("customer without site number", site, False, '0002', False, ('', '0002')),
            ("customer site only", site, False, False, '0003', ('', '0003')),
            ("site number over parent number", site, '0001', '0002', '0003', ('0001', '0003')),
            ("contact of a site", site_contact, False, False, '0003', ('', '0003')),
            ("contact of a site, site number over parent number", site_contact, False, '0002', '0003', ('', '0003')),
            ("parent invoiced directly", self.partner_a, False, False, '0003', ('', '')),
        ):
            with self.subTest(name=name):
                for partner, number in (
                    (self.company.partner_id, company_number),
                    (self.partner_a, parent_number),
                    (site, site_number),
                ):
                    partner.additional_identifiers = {'KR_SUB_BUSINESS_NUMBER': number} if number else {}
                invoice = self._create_invoice_one_line(product_id=self.product_a, partner_id=invoice_partner, tax_ids=self.tax_10, post=True)

                values = self.env['l10n_kr_edi.document']._prepare_tax_invoice_values(invoice)

                self.assertEqual((values['InvoicerParty']['TaxRegID'], values['InvoiceeParty']['TaxRegID']), expected_numbers)

    def test_prepare_tax_exempt_invoice_values(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, tax_ids=self.tax_exempt, l10n_kr_issuance_type='tax_exempt_invoice', post=True)

        values = self._create_kr_document(invoice, status=False)._prepare_tax_invoice_values()

        self.assertEqual((values['TaxInvoiceType'], values['TaxType'], values['TaxTotal']), (2, 3, '0'))
        self.assertFalse(self.env['l10n_kr_edi.document']._get_tax_invoice_errors(invoice))

    def test_prepare_foreign_currency_tax_invoice_values(self):
        currency = self.setup_other_currency('USD', rates=[('2026-01-01', 0.001)])
        invoice = self._create_invoice_one_line(product_id=self.product_a, price_unit=1000, quantity=2, currency_id=currency, post=True)

        values = self._create_kr_document(invoice, status=False)._prepare_tax_invoice_values()

        self.assertEqual((values['AmountTotal'], values['TaxTotal'], values['TotalAmount']), ('2000000', '200000', '2200000'))
        line = values['TaxInvoiceTradeLineItems']['TaxInvoiceTradeLineItem'][0]
        self.assertEqual((line['UnitPrice'], line['Amount'], line['Tax']), ('1000000.00', '2000000', '200000'))
        self.assertFalse(self.env['l10n_kr_edi.document']._get_tax_invoice_errors(invoice))

    def test_tax_type(self):
        other_tax_group = self.env['account.tax.group'].create({'name': "Other", 'country_id': self.env.ref('base.kr').id})
        other_tax = self.tax_10.copy({'name': "Other 10%", 'tax_group_id': other_tax_group.id})
        for name, issuance_type, line_taxes, expected_tax_type, expected_errors in (
            ("10%", 'tax_invoice', [self.tax_10], 1, []),
            ("0%", 'tax_invoice', [self.tax_0], 2, []),
            ("exempt", 'tax_exempt_invoice', [self.tax_exempt], 3, []),
            ("10% as tax-exempt invoice", 'tax_exempt_invoice', [self.tax_10], 1, ["A tax-exempt invoice can only contain exempt taxes."]),
            ("exempt as tax invoice", 'tax_invoice', [self.tax_exempt], 3, ["Exempt taxes must be issued as a tax-exempt invoice."]),
            ("10% and 0%", 'tax_invoice', [self.tax_10, self.tax_0], False, ["All lines must use taxes of the same type: either 10%, 0% or exempt."]),
            ("10% and exempt", 'tax_invoice', [self.tax_10, self.tax_exempt], False, ["All lines must use taxes of the same type: either 10%, 0% or exempt."]),
            ("unknown tax group", 'tax_invoice', [other_tax], False, ["All lines must use taxes of the same type: either 10%, 0% or exempt."]),
            ("line without tax", 'tax_invoice', [self.tax_10, self.env['account.tax']], 1, ["Every line must have a tax."]),
        ):
            with self.subTest(name=name):
                invoice = self._create_invoice(
                    l10n_kr_issuance_type=issuance_type,
                    invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=tax) for tax in line_taxes],
                    post=True,
                )
                self.assertEqual(self.env['l10n_kr_edi.document']._get_tax_type(invoice), expected_tax_type)
                self.assertEqual(self.env['l10n_kr_edi.document']._get_tax_invoice_errors(invoice), expected_errors)

    def test_send_tax_invoice(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        responses = {
            'RegistAndIssueTaxInvoice': 1,
            'GetTaxInvoiceStatesEX': [self._tax_invoice_status()],
        }

        with self._patch_barobill(responses):
            self._send(invoice, ['kr_edi_tax_invoice'])

        self.assertRecordValues(invoice, [{'l10n_kr_edi_status': 'issued', 'l10n_kr_issuance_type': 'tax_invoice', 'show_reset_to_draft_button': False}])
        sent_file = self.env['ir.attachment'].search([('res_model', '=', 'account.move'), ('res_id', '=', invoice.id), ('mimetype', '=', 'application/json')])
        self.assertEqual(len(sent_file), 1)
        self.assertEqual(json.loads(sent_file.raw.content)['Invoice']['SerialNum'], invoice.name)

    def test_send_tax_invoice_with_errors(self):
        self.partner_a.street = False
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)

        with self._patch_barobill({}), self.assertRaisesRegex(UserError, "The customer must have an address."):
            self._send(invoice, ['kr_edi_tax_invoice'])

        self.assertFalse(invoice.l10n_kr_edi_status)

    def test_resend_tax_invoice_after_failed_call(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)

        with self._patch_barobill({'RegistAndIssueTaxInvoice': -10001, 'GetErrString': "Invalid certificate key"}):
            errors = self.env['l10n_kr_edi.document']._issue_tax_invoice(invoice)

        self.assertEqual(errors, ["Barobill error -10001: Invalid certificate key"])
        document = invoice.l10n_kr_edi_document_ids
        self.assertRecordValues(document, [{'status': False}])
        self.assertFalse(invoice.l10n_kr_edi_status)

        responses = {
            'GetTaxInvoiceStatesEX': iter([
                [self._tax_invoice_status(BAROBILL_NOT_FOUND)],
                [self._tax_invoice_status()],
            ]),
            'RegistAndIssueTaxInvoice': 1,
        }
        with self._patch_barobill(responses) as calls:
            self.env['l10n_kr_edi.document']._issue_tax_invoice(invoice)

        self.assertEqual(calls[1][1]['Invoice']['InvoicerParty']['MgtNum'], document.mgt_num)
        self.assertRecordValues(invoice.l10n_kr_edi_document_ids, [{'id': document.id, 'status': 'issued'}])

    def test_send_tax_invoice_already_issued(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        document = self._create_kr_document(invoice, status=False)
        responses = {'GetTaxInvoiceStatesEX': [self._tax_invoice_status()]}

        with self._patch_barobill(responses):
            errors = self.env['l10n_kr_edi.document']._issue_tax_invoice(invoice)

        self.assertEqual(errors, ["This invoice was already issued on Barobill. Its status has been updated."])
        self.assertRecordValues(invoice.l10n_kr_edi_document_ids, [{'id': document.id, 'status': 'issued'}])

    def test_send_tax_invoice_with_active_document(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        document = self._create_kr_document(invoice, 'sent')

        with self._patch_barobill({}) as calls:
            errors = self.env['l10n_kr_edi.document']._issue_tax_invoice(invoice)

        self.assertEqual(errors, ["This invoice was already issued on Barobill."])
        self.assertFalse(calls)
        self.assertEqual(invoice.l10n_kr_edi_document_ids, document)

    def test_resend_rejected_tax_invoice(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        old_document = self._create_kr_document(invoice, 'error')
        self.assertTrue(invoice.show_reset_to_draft_button)
        invoice.button_draft()
        invoice.action_post()
        responses = {
            'RegistAndIssueTaxInvoice': 1,
            'GetTaxInvoiceStatesEX': [self._tax_invoice_status()],
        }

        with self._patch_barobill(responses) as calls:
            self._send(invoice, ['kr_edi_tax_invoice'])

        new_document = invoice.l10n_kr_edi_document_ids - old_document
        self.assertEqual(calls[0][1]['Invoice']['InvoicerParty']['MgtNum'], new_document.mgt_num)
        self.assertNotEqual(new_document.mgt_num, old_document.mgt_num)
        self.assertEqual(invoice.l10n_kr_edi_status, 'issued')
        self.assertRecordValues(invoice.l10n_kr_edi_document_ids.sorted('id'), [
            {'id': old_document.id, 'status': 'error'},
            {'id': new_document.id, 'status': 'issued'},
        ])

    def test_late_issuance_warning(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, invoice_date='2026-10-31', post=True)

        with freeze_time('2026-11-10 14:00:00'):
            self.assertNotIn('l10n_kr_edi_late_issuance', self.create_send_and_print(invoice).alerts or {})
        with freeze_time('2026-11-10 15:00:00'):
            self.assertIn('l10n_kr_edi_late_issuance', self.create_send_and_print(invoice).alerts)

    def test_missing_email_warning(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        cash_receipt_invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, partner_id=self.partner_b, post=True)
        (self.partner_a + self.partner_b).email = False

        for move in (invoice, cash_receipt_invoice):
            with self.subTest(move=move.l10n_kr_issuance_type):
                self.assertIn('l10n_kr_edi_missing_email', self.create_send_and_print(move).alerts)
                move.partner_id.email = 'customer@example.kr'
                self.assertNotIn('l10n_kr_edi_missing_email', self.create_send_and_print(move).alerts or {})

    def test_update_tax_invoice_document_status(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        document = self._create_kr_document(invoice)
        responses = {'GetTaxInvoiceStatesEX': iter([
            [self._tax_invoice_status(nts_send_state=3, NTSSendKey='20261124-41000000-00000001', NTSSendDT='20261124093000')],
            [self._tax_invoice_status(nts_send_state=4, NTSSendKey='20261124-41000000-00000001', NTSSendDT='20261124093000', NTSResultDT='20261124100000')],
        ])}

        with self._patch_barobill(responses):
            invoice.action_l10n_kr_edi_refresh_status()
            self.assertRecordValues(document, [{'status': 'sent', 'nts_send_date': datetime(2026, 11, 24, 0, 30)}])
            self.assertEqual(invoice.l10n_kr_edocument_number, '20261124-41000000-00000001')
            invoice.action_l10n_kr_edi_refresh_status()

        self.assertRecordValues(invoice, [{'l10n_kr_edi_status': 'success', 'l10n_kr_edocument_number': '20261124-41000000-00000001'}])
        self.assertRecordValues(document, [{'status': 'success', 'nts_send_date': datetime(2026, 11, 24, 0, 30)}])

    def test_fully_paid_with_unreconciled_payments(self):
        self.company_data['default_journal_bank'].inbound_payment_method_line_ids.payment_account_id = False
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        cash_receipt = self._create_invoice_one_line(product_id=self.product_a, quantity=2, partner_id=self.partner_b, post=True)
        unpaid_error = "A cash receipt can only be issued once the invoice is fully paid."

        self.assertIn(unpaid_error, self.env['l10n_kr_edi.document']._get_cash_receipt_errors(cash_receipt))
        self.assertEqual(self.create_send_and_print(cash_receipt).extra_edis, ['kr_edi_cash_receipt'])

        with patch.object(self.env.registry['account.move'], '_get_invoice_in_payment_state', return_value='in_payment'):
            for move in invoice + cash_receipt:
                self._register_payment(move, amount=1000)
            self.assertEqual((invoice + cash_receipt).mapped('payment_state'), ['in_payment', 'in_payment'])
            self.assertFalse(invoice._l10n_kr_edi_is_fully_paid())
            self.assertEqual(self._create_kr_document(invoice, status=False)._prepare_tax_invoice_values()['PurposeType'], 2)
            self.assertIn(unpaid_error, self.env['l10n_kr_edi.document']._get_cash_receipt_errors(cash_receipt))

            for move in invoice + cash_receipt:
                self._register_payment(move, amount=1200)
            self.assertTrue(invoice._l10n_kr_edi_is_fully_paid())
            self.assertEqual(self._create_kr_document(invoice, status=False)._prepare_tax_invoice_values()['PurposeType'], 1)
            self.assertNotIn(unpaid_error, self.env['l10n_kr_edi.document']._get_cash_receipt_errors(cash_receipt))

    def test_cancel_tax_invoice_already_sent(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        self._create_kr_document(invoice)
        responses = {'GetTaxInvoiceStatesEX': [self._tax_invoice_status(nts_send_state=4, NTSSendKey='20261124-41000000-00000001')]}

        with self._patch_barobill(responses), self.assertRaisesRegex(UserError, "Issue a credit note"):
            invoice.button_request_cancel()

    def test_cron_refresh_status_in_bulk(self):
        invoices = self.env['account.move'].concat(
            self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
            for _index in range(3)
        )
        cash_receipt = self._create_invoice_one_line(product_id=self.product_a, quantity=2, partner_id=self.partner_b, post=True)
        for move in invoices + cash_receipt:
            self._create_kr_document(move)
        responses = {
            'GetTaxInvoiceStatesEX': [
                self._tax_invoice_status(nts_send_state=5, NTSSendResult="ERR002"),
                self._tax_invoice_status(nts_send_state=4, NTSSendKey='20261124-41000000-00000001'),
                self._tax_invoice_status(BAROBILL_NOT_FOUND),
            ],
            'GetCashBillStates': [self._cash_receipt_status(3000, NTSConfirmNum='TX0000001')],
        }

        with self._patch_barobill(responses) as calls, self.registry_test_mode():
            self.env.ref('l10n_kr_edi_barobill.ir_cron_l10n_kr_edi_refresh_status').method_direct_trigger()

        self.assertEqual(
            sorted((operation, kwargs['MgtKeyList']['string']) for operation, kwargs in calls),
            [('GetCashBillStates', cash_receipt.l10n_kr_edi_document_ids.mapped('mgt_num')), ('GetTaxInvoiceStatesEX', invoices[::-1].l10n_kr_edi_document_ids.mapped('mgt_num'))],
        )
        self.assertEqual((invoices + cash_receipt).mapped('l10n_kr_edi_status'), ['issued', 'success', 'error', 'success'])
        self.assertTrue(invoices[2].message_ids.filtered(lambda message: "The NTS rejected this document: ERR002: The customer" in message.body))

    def test_cancel_tax_invoice(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        document = self._create_kr_document(invoice)
        responses = {
            'GetTaxInvoiceStatesEX': [self._tax_invoice_status()],
            'ProcTaxInvoice': 1,
        }

        with self._patch_barobill(responses) as calls:
            invoice.button_request_cancel()

        self.assertEqual(calls[1], ('ProcTaxInvoice', {
            'CERTKEY': 'certificate_key',
            'CorpNum': '2208105670',
            'MgtKey': document.mgt_num,
            'ProcType': 'ISSUE_CANCEL',
            'Memo': '',
        }))
        self.assertRecordValues(invoice, [{'l10n_kr_edi_status': 'canceled', 'show_reset_to_draft_button': True}])

    def test_print_tax_invoice(self):
        invoices = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True) + self._create_invoice_one_line(product_id=self.product_a, quantity=2, tax_ids=self.tax_exempt, l10n_kr_issuance_type='tax_exempt_invoice', post=True)
        documents = self._create_kr_document(invoices[0]) + self._create_kr_document(invoices[1], 'success')
        print_url = 'https://testws.baroservice.com/print/tax_invoices'

        with self._patch_barobill({'GetTaxInvoicesPrintURL': print_url}) as calls:
            action = invoices.action_l10n_kr_edi_print('tax_invoice')

        self.assertEqual(action, {'type': 'ir.actions.act_url', 'url': print_url, 'target': 'new'})
        self.assertEqual(calls, [('GetTaxInvoicesPrintURL', {
            'CERTKEY': 'certificate_key',
            'CorpNum': '2208105670',
            'MgtKeyList': {'string': documents.mapped('mgt_num')},
            'ID': 'barobill_user',
        })])

    def test_barobill_id(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        document = self._create_kr_document(invoice)
        other_company = self.env['res.company'].create({'name': "Other Company"})
        self.env.user.with_company(other_company).l10n_kr_edi_barobill_id = 'other_company_user'
        self.assertEqual(document._get_barobill_id(), 'barobill_user')

        self.env.user.with_company(self.company).l10n_kr_edi_barobill_id = 'own_user'
        self.assertEqual(document._get_barobill_id(), 'own_user')

        with self._patch_barobill({'GetTaxInvoicesPrintURL': 'https://testws.baroservice.com/print/tax_invoices'}) as calls:
            invoice.action_l10n_kr_edi_print('tax_invoice')
        self.assertEqual(calls[0][1]['ID'], 'barobill_user')

    def test_batch_send_uses_sender_barobill_id(self):
        salesperson = self.env['res.users'].create({'name': "Salesperson", 'login': 'kr_salesperson'})
        self.env.user.with_company(self.company).l10n_kr_edi_barobill_id = 'own_user'
        tax_invoice, other_tax_invoice = (
            self._create_invoice_one_line(product_id=self.product_a, quantity=2, invoice_user_id=salesperson, post=True)
            for _i in range(2)
        )
        cash_receipt = self._create_invoice_one_line(product_id=self.product_a, quantity=2, partner_id=self.partner_b, post=True)
        self._register_payment(cash_receipt, amount=cash_receipt.amount_residual)

        self.create_send_and_print(tax_invoice + other_tax_invoice + cash_receipt).action_send_and_print()
        with self._patch_barobill({
            'RegistAndIssueTaxInvoice': 1,
            'GetTaxInvoiceStatesEX': [self._tax_invoice_status()],
            'RegistAndIssueCashBill': 1,
            'GetCashBillStates': [self._cash_receipt_status(3000)],
        }) as calls, self.enter_registry_test_mode():
            self.env.ref('account.ir_cron_account_move_send').method_direct_trigger()

        invoicers = [kwargs['Invoice']['InvoicerParty'] for operation, kwargs in calls if operation == 'RegistAndIssueTaxInvoice']
        self.assertEqual(
            [(invoicer['ContactID'], invoicer['ContactName']) for invoicer in invoicers],
            [('own_user', self.env.user.name)] * 2,
        )
        self.assertEqual(
            [(kwargs['UserID'], kwargs['Invoice']['FranchiseMemberID']) for operation, kwargs in calls if operation == 'RegistAndIssueCashBill'],
            [('own_user', 'own_user')],
        )

    def test_print_errors(self):
        invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        unissued_invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        rejected_invoice = self._create_invoice_one_line(product_id=self.product_a, quantity=2, post=True)
        cash_receipt = self._create_invoice_one_line(product_id=self.product_a, quantity=2, partner_id=self.partner_b, post=True)
        self._create_kr_document(invoice)
        self._create_kr_document(rejected_invoice, 'error')
        self._create_kr_document(cash_receipt, 'success')

        for moves, print_type, expected_error in (
            (cash_receipt, 'tax_invoice', "This invoice cannot be printed as e-Tax Invoice."),
            (invoice + cash_receipt, 'tax_invoice', f"The selection includes invoices that are not e-Tax Invoice: {cash_receipt.name}"),
            (invoice, 'cash_receipt', "This invoice cannot be printed as Cash Receipt."),
            (unissued_invoice, 'tax_invoice', "This invoice is not reported to Barobill yet. Report it first."),
            (invoice + unissued_invoice + rejected_invoice, 'tax_invoice', f"The selection includes invoices that are not reported to Barobill yet. Report them first: {unissued_invoice.name}, {rejected_invoice.name}"),
        ):
            with self.subTest(moves=moves.mapped('name'), print_type=print_type), self._patch_barobill({}), self.assertRaisesRegex(UserError, expected_error):
                moves.action_l10n_kr_edi_print(print_type)

        documents = self.env['l10n_kr_edi.document'].concat(
            self._create_kr_document(unissued_invoice, status=False)
            for _index in range(L10N_KR_EDI_BAROBILL_PRINT_MAX_DOCUMENTS + 1)
        )
        with self._patch_barobill({}), self.assertRaisesRegex(UserError, "Barobill can print at most 50 documents at once."):
            documents.action_print()
