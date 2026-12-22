# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64
import io
import zipfile
from datetime import datetime
from unittest import mock
from unittest.mock import patch

from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service import SInvoiceService
from odoo.tests import new_test_user, tagged
from odoo.tools import file_open


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestVNEDI(AccountTestInvoicingCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    @AccountTestInvoicingCommon.setup_country('vn')
    def setUpClass(cls):
        super().setUpClass()

        # Setup the default symbol and template.
        cls.template = '1/001'
        cls.symbol = cls.env['l10n_vn.symbol'].create({
            'name': 'K24TUT',
            'invoice_template_code': cls.template,
        })
        cls.c_symbol = cls.env['l10n_vn.symbol'].create({
            'name': 'C24TUT',
            'invoice_template_code': cls.template,
        })
        cls.env.company.write({
            'l10n_vn_symbol_id': cls.symbol.id,
        })
        # Setup a vietnamese address on the partner and company.
        cls.partner_a.write({
            'street': '121 Hang Bac Street',
            'state_id': cls.env.ref('base.state_vn_VN-HN').id,
            'city': 'Hà Nội',
            'country_id': cls.env.ref('base.vn').id,
            'vat': '0100109106-505',
            'phone': '3825 7670',
            'email': 'partner_a@gmail.com',
        })

        cls.env.company.write({
            'street': '3 Alley 45 Phan Dinh Phung, Quan Thanh Ward',
            'state_id': cls.env.ref('base.state_vn_VN-HN').id,
            'country_id': cls.env.ref('base.vn').id,
            'vat': '0100109106-506',
            'phone': '6266 1275',
            'email': 'test_company@gmail.com',
            'website': 'test_company.com',
            'l10n_vn_edi_password': 'a',
            'l10n_vn_edi_username': 'b',
        })

        cls.product_a.default_code = 'BN/1035'
        cls.other_currency = cls.setup_other_currency('EUR')

    @freeze_time('2024-01-01')
    def test_invoice_creation(self):
        """ Create an invoice, and post it. Ensure that the status and symbol is set correctly during this flow. """
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
        )
        self.assertFalse(invoice.l10n_vn_edi_invoice_state)  # State should be False before posting.
        self.assertEqual(invoice.l10n_vn_symbol_id.id, self.symbol.id)
        invoice.action_post()
        self.assertEqual(invoice.l10n_vn_edi_invoice_state, 'ready_to_send')

    @freeze_time('2024-01-01')
    def test_json_data_generation(self):
        """ Test the data dict generated to ensure consistency with the data we set in the system. """
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
        )
        self.assertDictEqual(
            invoice._l10n_vn_edi_generate_invoice_json(),
            {
                'generalInvoiceInfo': {
                    'transactionUuid': mock.ANY,  # Random, not important.
                    'templateCode': '1/001',
                    'invoiceSeries': 'K24TUT',
                    'invoiceIssuedDate': 1704067200000,
                    'currencyCode': 'VND',
                    'adjustmentType': '1',
                    'paymentStatus': False,
                    'cusGetInvoiceRight': True,
                    'validation': 1,
                },
                'buyerInfo': {
                    'buyerName': 'partner_a',
                    'buyerLegalName': 'partner_a',
                    'buyerTaxCode': '0100109106-505',
                    'buyerAddressLine': '121 Hang Bac Street, Hà Nội, Hà Nội, Vietnam',
                    'buyerPhoneNumber': '38257670',
                    'buyerEmail': 'partner_a@gmail.com',
                    'buyerCityName': 'Hà Nội',
                    'buyerCountryCode': 'VN',
                    'buyerNotGetInvoice': 0,
                },
                'sellerInfo': {
                    'sellerLegalName': 'company_1_data',
                    'sellerTaxCode': '0100109106-506',
                    'sellerAddressLine': '3 Alley 45 Phan Dinh Phung, Quan Thanh Ward, Hà Nội, Vietnam',
                    'sellerPhoneNumber': '62661275',
                    'sellerEmail': 'test_company@gmail.com',
                    'sellerDistrictName': 'Hà Nội',
                    'sellerCountryCode': 'VN',
                    'sellerWebsite': 'http://test_company.com',
                },
                'payments': [{'paymentMethodName': 'TM/CK'}],
                'itemInfo': [{
                    'itemCode': 'BN/1035',
                    'itemName': 'product_a',
                    'unitName': 'Units',
                    'unitPrice': 1000.0,
                    'quantity': 1.0,
                    'itemTotalAmountWithoutTax': 1000.0,
                    'taxPercentage': 10.0,
                    'taxAmount': 100.0,
                    'discount': 0.0,
                    'itemTotalAmountAfterDiscount': 1000.0,
                    'itemTotalAmountWithTax': 1100.0,
                    'selection': 1,
                }],
                'taxBreakdowns': [{
                    'taxPercentage': 10.0,
                    'taxableAmount': 1000.0,
                    'taxAmount': 100.0,
                    'taxableAmountPos': True,
                    'taxAmountPos': True
                }]
            }
        )

    @freeze_time('2024-01-01')
    def test_json_data_generation_no_product(self):
        """ Test the data dict generated to ensure consistency with the data we set in the system. """
        invoice = self.init_invoice(
            move_type='out_invoice',
            amounts=[250],
            taxes=self.tax_sale_a,
            post=True,
        )
        self.assertDictEqual(
            invoice._l10n_vn_edi_generate_invoice_json(),
            {
                'generalInvoiceInfo': {
                    'transactionUuid': mock.ANY,  # Random, not important.
                    'templateCode': '1/001',
                    'invoiceSeries': 'K24TUT',
                    'invoiceIssuedDate': 1704067200000,
                    'currencyCode': 'VND',
                    'adjustmentType': '1',
                    'paymentStatus': False,
                    'cusGetInvoiceRight': True,
                    'validation': 1,
                },
                'buyerInfo': {
                    'buyerName': 'partner_a',
                    'buyerLegalName': 'partner_a',
                    'buyerTaxCode': '0100109106-505',
                    'buyerAddressLine': '121 Hang Bac Street, Hà Nội, Hà Nội, Vietnam',
                    'buyerPhoneNumber': '38257670',
                    'buyerEmail': 'partner_a@gmail.com',
                    'buyerCityName': 'Hà Nội',
                    'buyerCountryCode': 'VN',
                    'buyerNotGetInvoice': 0,
                },
                'sellerInfo': {
                    'sellerLegalName': 'company_1_data',
                    'sellerTaxCode': '0100109106-506',
                    'sellerAddressLine': '3 Alley 45 Phan Dinh Phung, Quan Thanh Ward, Hà Nội, Vietnam',
                    'sellerPhoneNumber': '62661275',
                    'sellerEmail': 'test_company@gmail.com',
                    'sellerDistrictName': 'Hà Nội',
                    'sellerCountryCode': 'VN',
                    'sellerWebsite': 'http://test_company.com',
                },
                'payments': [{'paymentMethodName': 'TM/CK'}],
                'itemInfo': [{
                    'itemCode': '',
                    'itemName': 'test line',
                    'unitName': 'Units',
                    'unitPrice': 250.0,
                    'quantity': 1.0,
                    'itemTotalAmountWithoutTax': 250.0,
                    'taxPercentage': 10.0,
                    'taxAmount': 25.0,
                    'discount': 0.0,
                    'itemTotalAmountAfterDiscount': 250.0,
                    'itemTotalAmountWithTax': 275.0,
                    'selection': 1,
                }],
                'taxBreakdowns': [{
                    'taxPercentage': 10.0,
                    'taxableAmount': 250.0,
                    'taxAmount': 25.0,
                    'taxableAmountPos': True,
                    'taxAmountPos': True
                }]
            }
        )

    @freeze_time('2024-01-01')
    def test_json_data_company_without_email(self):
        """ SInvoice rejects False as seller email, even though the email is optional. """
        self.env.company.email = False
        invoice = self.init_invoice('out_invoice', products=self.product_a, taxes=self.tax_sale_a, post=True)
        self.assertEqual(invoice._l10n_vn_edi_generate_invoice_json()['sellerInfo']['sellerEmail'], '')

    @freeze_time('2024-01-01')
    def test_json_data_studio_fields(self):
        """ The buyer identifiers and the SInvoice fields added with Studio are sent in their block, overriding the defaults. """
        studio_fields = {
            'account.move': ['x_studio_sinvoice_payment_method_name'],
            'account.move.line': ['x_studio_sinvoice_batch_no', 'x_studio_sinvoice_exp_date'],
        }
        self.env['ir.model.fields'].create([
            {
                'name': name,
                'model': model,
                'model_id': self.env['ir.model']._get_id(model),
                'ttype': 'date' if name == 'x_studio_sinvoice_exp_date' else 'char',
                'state': 'manual',
            }
            for model, names in studio_fields.items()
            for name in names
        ])

        self.partner_a.additional_identifiers = {'VN_BUDGET_CODE': '1234567', 'OTHER': '0100109106'}
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'x_studio_sinvoice_payment_method_name': 'CK',
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
                'x_studio_sinvoice_batch_no': 'LOT-001',
                'x_studio_sinvoice_exp_date': '2025-12-31',
            })],
        })
        invoice.action_post()
        json_data = invoice._l10n_vn_edi_generate_invoice_json()

        actual = json_data['buyerInfo']
        self.assertDictEqual(actual, actual | {'buyerBudgetCode': '1234567'})
        self.assertNotIn('buyerForeignOrganizationId', actual)
        self.assertEqual(json_data['payments'], [{'paymentMethodName': 'CK'}])
        expected = {
            'batchNo': 'LOT-001',
            'expDate': '31/12/2025',
        }
        actual = json_data['itemInfo'][0]
        self.assertDictEqual(actual, actual | expected)

    @freeze_time('2024-01-01')
    def test_json_data_buyer_id(self):
        """ A foreign buyer is identified by their passport, or by their company ID for an organization. """
        for country, identifiers, expected in (
            ('base.fr', {'PASSPORT': 'B1234567'}, {'buyerIdType': '3', 'buyerIdNo': 'B1234567'}),
            ('base.fr', {'FR_SIRET': '33417522101010'}, {'buyerForeignOrganizationId': '33417522101010'}),
            ('base.us', {'OTHER': 'US-12345'}, {'buyerForeignOrganizationId': 'US-12345'}),
        ):
            buyer = self.env['res.partner'].create({
                'name': 'Foreign buyer',
                'country_id': self.env.ref(country).id,
                'additional_identifiers': identifiers,
            })
            invoice = self.init_invoice(move_type='out_invoice', partner=buyer, products=self.product_a, post=True)
            actual = invoice._l10n_vn_edi_generate_invoice_json()['buyerInfo']
            self.assertDictEqual(actual, actual | expected)

    @freeze_time('2024-01-01')
    def test_adjustment_invoice(self):
        """
        Create an invoice, then create an adjustment invoice from it. Ensure that when generating the data dict,
        the related fields are set correctly.
        """
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
        )
        invoice.write({  # Would be set by sending it to the edi
            'l10n_vn_invoice_number': 'K24TUT01',
            'l10n_vn_edi_issue_date': fields.Datetime.now(),
            'l10n_vn_edi_invoice_state': 'sent',
        })
        move_reversal = self.env['account.move.reversal'].with_context(active_model="account.move", active_ids=invoice.ids).create({
            'reason': 'Correcting price',
            'journal_id': invoice.journal_id.id,
            'l10n_vn_edi_adjustment_type': '1',
            'l10n_vn_edi_agreement_document_name': 'N/A',
            'l10n_vn_edi_agreement_document_date': fields.Datetime.now(),
        })
        reversal = move_reversal.reverse_moves()
        reverse_move = self.env['account.move'].browse(reversal['res_id'])
        reverse_move.invoice_line_ids[0].price_unit = 100  # We invoiced 100 too much
        json_data = reverse_move._l10n_vn_edi_generate_invoice_json()
        # 1. Check the general info values, ensure correct adjustment type, and that the data were correctly fetched from the original invoice.
        expected = {
            'adjustmentType': '5',
            'adjustmentInvoiceType': '1',
            'originalInvoiceId': 'K24TUT01',
            'originalInvoiceIssueDate': 1704067200000,
            'originalTemplateCode': '1/001',
            'additionalReferenceDesc': 'N/A',
            'additionalReferenceDate': 1704067200000,
        }
        actual = json_data['generalInvoiceInfo']
        self.assertDictEqual(actual, actual | expected)
        # 2. Check the itemInfo to ensure that the values make sense
        expected = {
            'unitPrice': -100.0,
            'itemTotalAmountWithoutTax': 100.0,
            'taxAmount': 10.0,
            'itemTotalAmountWithTax': 110.0,
            'adjustmentTaxAmount': 10.0,
            'isIncreaseItem': False,
        }
        actual = json_data['itemInfo'][0]
        self.assertDictEqual(actual, actual | expected)

    @freeze_time('2024-01-01')
    def test_replacement_invoice(self):
        """
        Create an invoice, then create a replacement invoice from it. Ensure that when generating the data dict,
        the related fields are set correctly.
        """
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
        )
        invoice.write({  # Would be set by sending it to the edi
            'l10n_vn_invoice_number': 'K24TUT01',
            'l10n_vn_edi_issue_date': fields.Datetime.now(),
            'l10n_vn_edi_invoice_state': 'sent',
        })
        move_reversal = self.env['account.move.reversal'].with_context(active_model="account.move", active_ids=invoice.ids).create({
            'reason': 'Correcting price',
            'journal_id': invoice.journal_id.id,
            'l10n_vn_edi_adjustment_type': '1',
            'l10n_vn_edi_agreement_document_name': 'N/A',
            'l10n_vn_edi_agreement_document_date': fields.Datetime.now(),
        })
        reversal = move_reversal.reverse_moves(is_modify=True)
        reverse_move = self.env['account.move'].browse(reversal['res_id'])
        reverse_move.invoice_line_ids[0].price_unit = 900  # New price is 900 and not 1000
        json_data = reverse_move._l10n_vn_edi_generate_invoice_json()
        # 1. Check the general info values, ensure correct adjustment type, and that the data were correctly fetched from the original invoice.
        expected = {
            'adjustmentType': '3',
            'adjustmentInvoiceType': '1',
            'originalInvoiceId': 'K24TUT01',
            'originalInvoiceIssueDate': 1704067200000,
            'originalTemplateCode': '1/001',
            'additionalReferenceDesc': 'N/A',
            'additionalReferenceDate': 1704067200000,
        }
        actual = reverse_move._l10n_vn_edi_generate_invoice_json()['generalInvoiceInfo']
        self.assertDictEqual(actual, actual | expected)
        # 2. Check the itemInfo to ensure that the values make sense
        expected = {
            'unitPrice': 900.0,
            'itemTotalAmountWithoutTax': 900.0,
            'taxAmount': 90.0,
            'itemTotalAmountWithTax': 990.0,
        }
        actual = json_data['itemInfo'][0]
        self.assertDictEqual(actual, actual | expected)

    @freeze_time('2024-01-01')
    def test_invoice_foreign_currency(self):
        """ When invoicing in a foreign currency, we are required to include the rate at the time of the invoice. """
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
            currency=self.other_currency,
        )
        json_data = invoice._l10n_vn_edi_generate_invoice_json()
        self.assertEqual(json_data['generalInvoiceInfo']['exchangeRate'], "0.50")

    @freeze_time('2024-01-01')
    def test_invoice_foreign_currency_manual_rate(self):
        """ The rate sent to SInvoice must be the one of the invoice, even if it differs from the currency rates """
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            currency=self.other_currency,
        )
        invoice.invoice_currency_rate = 0.4  # 1 EUR = 2.50 VND, instead of 0.50 VND from the currency rates
        invoice.action_post()
        json_data = invoice._l10n_vn_edi_generate_invoice_json()
        self.assertEqual(json_data['generalInvoiceInfo']['exchangeRate'], "2.50")

    @freeze_time('2024-01-01')
    def test_send_and_print(self):
        """ Test the send & print settings and flows.

        Note: we are not trying to test the API, thus the few api call will be mocked to not happen.
        """
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
            currency=self.other_currency,
        )
        self.assertEqual(invoice.l10n_vn_edi_invoice_state, 'ready_to_send')
        self._send_invoice(invoice)

        # Check a few things that should be set by the send & print: invoice number, attachments, state, reservation code.
        self.assertRecordValues(
            invoice,
            [{
                'l10n_vn_invoice_number': 'K24TUT01',
                'l10n_vn_edi_reservation_code': '123456',
                'l10n_vn_edi_invoice_state': 'sent',
            }]
        )
        self.assertNotEqual(invoice.l10n_vn_edi_sinvoice_xml_file, False)
        self.assertNotEqual(invoice.l10n_vn_edi_sinvoice_pdf_file, False)
        self.assertNotEqual(invoice.l10n_vn_edi_sinvoice_file, False)

    def test_preview_draft(self):
        """ A billing user previews an invoice: the PDF is posted in the chatter and the invoice is not issued. """
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
        )
        billing_user = new_test_user(self.env, login='vn_billing', groups='account.group_account_invoice')
        token_response = {'access_token': '123', 'expires_in': '600'}
        # A real PDF, as modules such as `documents` read the attachments posted on invoices.
        with file_open('base/tests/files/file.pdf', 'rb') as file:
            pdf = file.read()
        response = mock.Mock(ok=True, status_code=200)
        response.json.return_value = {'fileName': 'draft.pdf', 'fileToBytes': base64.b64encode(pdf).decode()}

        with patch('odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService.get_access_token', return_value=(token_response, None)), \
             patch('odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.requests.Session.request', return_value=response) as request:
            invoice.with_user(billing_user).action_l10n_vn_edi_preview_draft()

        self.assertIn('createInvoiceDraftPreview', request.call_args.args[1])
        self.assertRecordValues(invoice.message_ids.attachment_ids, [{
            'name': f'{invoice.name.replace("/", "_")}_hoa_don_nhap.pdf',
            'raw': pdf,
        }])
        self.assertEqual(invoice.l10n_vn_edi_invoice_state, 'ready_to_send')
        self.assertFalse(invoice.l10n_vn_edi_issue_date)

        # An invoice which was already sent cannot be previewed.
        invoice.l10n_vn_edi_invoice_state = 'sent'
        with self.assertRaises(UserError):
            invoice.action_l10n_vn_edi_preview_draft()

    def test_access_token(self):
        """ Ensure that we can fetch access tokens as you would expect. """
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
            currency=self.other_currency,
        )
        request_response = {
            'access_token': '123',  # In reality, it wouldn't be set here, but for convenience in the tests we'll "cheat"
            'expires_in': '600',  # 10m
        }

        # Do a few tests to ensure that the access token is handled correctly.
        with patch('odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService.get_access_token', return_value=(request_response, None)):
            # First ensure that fetching the token will set the value correctly on the company.
            with freeze_time('2024-01-01 02:00:00'):
                invoice.company_id._l10n_vn_edi_get_access_token()
                self.assertEqual(invoice.company_id.l10n_vn_edi_token, '123')
                self.assertEqual(invoice.company_id.l10n_vn_edi_token_expiry, datetime.strptime('2024-01-01 02:10:00', '%Y-%m-%d %H:%M:%S'))
            # Second fetch should not set anything as the token isn't expired.
            with freeze_time('2024-01-01 02:05:00'):
                invoice.company_id._l10n_vn_edi_get_access_token()
                self.assertEqual(invoice.company_id.l10n_vn_edi_token, '123')
                self.assertEqual(invoice.company_id.l10n_vn_edi_token_expiry, datetime.strptime('2024-01-01 02:10:00', '%Y-%m-%d %H:%M:%S'))
            # Third fetch will get a new token due as it expired
            with freeze_time('2024-01-01 02:15:00'):
                invoice.company_id._l10n_vn_edi_get_access_token()
                self.assertEqual(invoice.company_id.l10n_vn_edi_token, '123')
                self.assertEqual(invoice.company_id.l10n_vn_edi_token_expiry, datetime.strptime('2024-01-01 02:25:00', '%Y-%m-%d %H:%M:%S'))

    def test_access_token_login_failure(self):
        """ Ensure that the reason given by SInvoice is reported when the login fails. """
        # On wrong credentials, the reason is a JSON string nested in the `detail` key.
        response = mock.Mock(ok=False, status_code=401)
        response.json.return_value = {
            'title': 'Unauthorized',
            'detail': '{"error_description": "Invalid User Name and Password"}',
        }

        with patch('odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.requests.Session.post', return_value=response):
            access_token, error = self.env.company._l10n_vn_edi_get_access_token()

        self.assertFalse(access_token)
        self.assertEqual(error, 'Error when contacting SInvoice: Invalid User Name and Password.')

    def test_request_gateway_error(self):
        """ Ensure that an error answer of the gateway, without `code` nor `error`, is reported. """
        response = mock.Mock(ok=False, status_code=401)
        response.json.return_value = {'title': 'Unauthorized', 'detail': 'Access token expired'}

        with patch('odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.requests.Session.request', return_value=response), \
             SInvoiceService('token', self.env.company.vat, self.env) as service:
            _result, error = service.lookup_invoice('uuid')

        self.assertEqual(error, 'Error when contacting SInvoice: Access token expired.')

    def _send_invoice(self, invoice):
        pdf_response = {
            'name': 'sinvoice.pdf',
            'mimetype': 'application/pdf',
            'raw': b'pdf file',
            'res_field': 'l10n_vn_edi_sinvoice_pdf_file',
        }, ""
        xml_response = {
            'name': 'sinvoice.xml',
            'mimetype': 'application/xml',
            'raw': b'xml file',
            'res_field': 'l10n_vn_edi_sinvoice_xml_file',
        }, ""
        request_response = {
            'result': {
                'reservationCode': '123456',
                'invoiceNo': 'K24TUT01',
                'codeOfTax': '1234567890'
            },
            'access_token': '123',  # In reality, it wouldn't be set here, but for convenience in the tests we'll "cheat"
            'expires_in': '60',
        }

        with patch('odoo.addons.l10n_vn_edi_viettel.models.account_move.AccountMove._l10n_vn_edi_fetch_invoice_pdf_file_data', return_value=pdf_response), \
             patch('odoo.addons.l10n_vn_edi_viettel.models.account_move.AccountMove._l10n_vn_edi_fetch_invoice_xml_file_data', return_value=xml_response), \
             patch('odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService.create_invoice', return_value=({'invoiceNo': 'K24TUT01', 'reservationCode': '123456', 'codeOfTax': '1234567890'}, None)), \
             patch('odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService.get_access_token', return_value=(request_response, None)):
            self.env['account.move.send.wizard'].with_context(active_model=invoice._name, active_ids=invoice.ids).create({}).action_send_and_print()

    @freeze_time('2024-01-01')
    def test_line_note_in_json(self):
        """
        Test that a line_note display_type line generates a stripped-down itemInfo entry
        containing only 'selection' (=2) and 'itemName', with no price/quantity fields.
        """
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=False,
        )
        invoice.write({
            'invoice_line_ids': [Command.create({
                'display_type': 'line_note',
                'name': 'This is a note line',
            })]
        })
        invoice.action_post()
        json_data = invoice._l10n_vn_edi_generate_invoice_json()

        note_items = [item for item in json_data['itemInfo'] if item.get('selection') == 2]
        self.assertEqual(len(note_items), 1, "Expected exactly one note line in itemInfo.")
        note_item = note_items[0]
        # Should only have 'selection' and 'itemName' — all price/quantity fields must be stripped
        self.assertEqual(set(note_item.keys()), {'selection', 'itemName'})
        self.assertEqual(note_item['itemName'], 'This is a note line')

    @freeze_time('2024-01-01')
    def test_sale_discount_product_in_json(self):
        """
        When a line's product matches the company's sale_discount_product_id, it should be
        treated as a discount line: selection=3, isIncreaseItem=False, all amounts absolute.
        Requires the 'sale' module to be installed.
        """
        self.ensure_installed('sale')
        discount_product = self.env['product.product'].create({
            'name': 'Test Discount Product',
            'type': 'service',
        })
        self.env.company.sale_discount_product_id = discount_product

        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=False,
        )
        invoice.write({
            'invoice_line_ids': [Command.create({
                'product_id': discount_product.id,
                'name': 'Discount',
                'price_unit': -200.0,
                'quantity': 1.0,
                'tax_ids': [],
            })]
        })
        invoice.action_post()
        json_data = invoice._l10n_vn_edi_generate_invoice_json()

        discount_items = [item for item in json_data['itemInfo'] if item.get('selection') == 3]
        self.assertEqual(len(discount_items), 1, "Expected exactly one discount item in itemInfo.")
        discount_item = discount_items[0]
        self.assertFalse(discount_item['isIncreaseItem'])
        self.assertGreaterEqual(discount_item['unitPrice'], 0, "unitPrice must be non-negative (abs value).")
        self.assertGreaterEqual(discount_item['quantity'], 0, "quantity must be non-negative (abs value).")
        self.assertGreaterEqual(discount_item['itemTotalAmountWithoutTax'], 0)
        self.assertGreaterEqual(discount_item['itemTotalAmountAfterDiscount'], 0)
        self.assertGreaterEqual(discount_item['itemTotalAmountWithTax'], 0)

    @freeze_time('2024-01-01')
    def test_pos_discount_product_in_json(self):
        """
        When a line's product matches the POS config's discount_product_id, it should be
        treated as a discount line: selection=3, isIncreaseItem=False, all amounts absolute.
        Requires the 'point_of_sale' module to be installed.
        """
        self.ensure_installed('pos_discount')
        self.env.user.group_ids += self.env.ref('point_of_sale.group_pos_manager')
        discount_product = self.env['product.product'].create({
            'name': 'POS Discount Product',
            'type': 'service',
        })
        pos_config = self.env['pos.config'].create({
            'name': 'Test POS',
            'discount_product_id': discount_product.id,
        })

        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=False,
        )
        invoice.write({
            'invoice_line_ids': [Command.create({
                'product_id': discount_product.id,
                'name': 'POS Discount',
                'price_unit': -100.0,
                'quantity': 1.0,
                'tax_ids': [],
            })]
        })
        pos_session = self.env['pos.session'].create({'config_id': pos_config.id})
        self.env['pos.order'].create({
            'session_id': pos_session.id,
            'account_move': invoice.id,
            'lines': [],
            'amount_tax': 0,
            'amount_total': 0,
            'amount_paid': 0,
            'amount_return': 0,
        })
        invoice.action_post()
        json_data = invoice._l10n_vn_edi_generate_invoice_json()

        discount_items = [item for item in json_data['itemInfo'] if item.get('selection') == 3]
        self.assertEqual(len(discount_items), 1, "Expected exactly one POS discount item in itemInfo.")
        discount_item = discount_items[0]
        self.assertFalse(discount_item['isIncreaseItem'])
        self.assertGreaterEqual(discount_item['unitPrice'], 0, "unitPrice must be non-negative (abs value).")
        self.assertGreaterEqual(discount_item['quantity'], 0, "quantity must be non-negative (abs value).")
        self.assertGreaterEqual(discount_item['itemTotalAmountWithoutTax'], 0)
        self.assertGreaterEqual(discount_item['itemTotalAmountAfterDiscount'], 0)
        self.assertGreaterEqual(discount_item['itemTotalAmountWithTax'], 0)

    @freeze_time('2024-01-01')
    def test_downpayment_line_in_json(self):
        """
        A downpayment line (is_downpayment=True) should be treated as a discount line:
        selection=3, isIncreaseItem=False, all amounts absolute.
        Requires the 'sale' module to be installed.
        """
        self.ensure_installed('sale')
        self.env.user.group_ids += self.env.ref('sales_team.group_sale_salesman')
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'product_uom_qty': 1,
                'price_unit': 1000.0,
            })],
        })
        sale_order.action_confirm()

        downpayment_wizard = self.env['sale.advance.payment.inv'].with_context(
            active_ids=sale_order.ids,
            active_model='sale.order',
        ).create({
            'advance_payment_method': 'downpayment',
            'amount': 150.0,
        })
        downpayment_wizard.create_invoices()

        invoice = sale_order.invoice_ids
        self.assertEqual(len(invoice), 1)
        invoice.action_post()
        json_data = invoice._l10n_vn_edi_generate_invoice_json()

        downpayment_items = [item for item in json_data['itemInfo'] if item.get('selection') == 3]
        self.assertEqual(len(downpayment_items), 1, "Expected exactly one downpayment item treated as discount.")
        dp_item = downpayment_items[0]
        self.assertFalse(dp_item['isIncreaseItem'])
        self.assertGreaterEqual(dp_item['unitPrice'], 0, "unitPrice must be non-negative (abs value).")
        self.assertGreaterEqual(dp_item['quantity'], 0, "quantity must be non-negative (abs value).")
        self.assertGreaterEqual(dp_item['itemTotalAmountWithoutTax'], 0)
        self.assertGreaterEqual(dp_item['itemTotalAmountAfterDiscount'], 0)
        self.assertGreaterEqual(dp_item['itemTotalAmountWithTax'], 0)

    @freeze_time('2024-01-01')
    def test_loyalty_discount_in_json(self):
        """
        When a loyalty program applies a discount reward to a sale order, the
        reward line on the invoice should be treated as a discount line:
        selection=3, isIncreaseItem=False, all amounts absolute.
        Requires the 'sale_loyalty' module.
        """
        self.ensure_installed('sale_loyalty')
        self.env.user.group_ids += self.env.ref('sales_team.group_sale_manager')
        program = self.env['loyalty.program'].create({
            'name': '10% Discount',
            'program_type': 'coupons',
            'applies_on': 'current',
            'trigger': 'auto',
            'rule_ids': [Command.create({})],
            'reward_ids': [Command.create({
                'reward_type': 'discount',
                'discount': 10,
                'discount_mode': 'percent',
                'discount_applicability': 'order',
            })],
        })

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'product_uom_qty': 1,
                'price_unit': 1000.0,
                'tax_ids': [Command.set(self.tax_sale_a.ids)],
            })],
        })

        sale_order._update_programs_and_rewards()
        coupon = sale_order.coupon_point_ids.coupon_id
        sale_order._apply_program_reward(program.reward_ids, coupon)

        sale_order.action_confirm()
        invoice = sale_order._create_invoices()
        invoice.action_post()

        json_data = invoice._l10n_vn_edi_generate_invoice_json()

        discount_items = [item for item in json_data['itemInfo'] if item.get('selection') == 3]
        self.assertEqual(len(discount_items), 1, "Expected exactly one loyalty discount item in itemInfo.")
        discount_item = discount_items[0]
        self.assertFalse(discount_item['isIncreaseItem'])
        self.assertGreaterEqual(discount_item['unitPrice'], 0, "unitPrice must be non-negative (abs value).")
        self.assertGreaterEqual(discount_item['quantity'], 0, "quantity must be non-negative (abs value).")
        self.assertGreaterEqual(discount_item['itemTotalAmountWithoutTax'], 0)
        self.assertGreaterEqual(discount_item['itemTotalAmountAfterDiscount'], 0)
        self.assertGreaterEqual(discount_item['itemTotalAmountWithTax'], 0)

    @freeze_time('2024-01-01')
    def test_decimal_rounding(self):
        """ Test that taxAmount are correctly rounded in the JSON data. """
        invoice = self.init_invoice(
            move_type='out_invoice',
            amounts=[1000.25],
            taxes=self.tax_sale_a,
            currency=self.other_currency,
            post=True,
        )
        json_values = invoice._l10n_vn_edi_generate_invoice_json()
        itemInfo = json_values['itemInfo'][0]
        self.assertEqual(itemInfo['taxAmount'], 100.03, "Tax amount should be correctly rounded to 2 decimals.")

    @freeze_time('2024-01-01')
    def test_tax_percentage_from_tax_group(self):
        """ A 0% tax is sent as 0; the VAT exemption, KKKTT, KTGTT and KTPVDC taxes are sent with the SInvoice
        code of their tax group, each in its own tax breakdown. """
        ChartTemplate = self.env['account.chart.template']
        taxes = (
            ChartTemplate.ref('tax_sale_vat0')
            + ChartTemplate.ref('tax_sale_vat_exemption')
            + ChartTemplate.ref('tax_unsaled_goods_and_services')
            + ChartTemplate.ref('tax_sale_ktgtt')
            + ChartTemplate.ref('tax_sale_ktpvdc')
        )
        invoice = self.init_invoice('out_invoice', amounts=[100.0, 200.0, 300.0, 400.0, 500.0], post=False)
        for line, tax in zip(invoice.invoice_line_ids, taxes):
            line.tax_ids = tax
        invoice.action_post()
        json_values = invoice._l10n_vn_edi_generate_invoice_json()
        self.assertEqual([item['taxPercentage'] for item in json_values['itemInfo']], [0.0, -2, -1, -4, -5])
        self.assertEqual(
            sorted(breakdown['taxPercentage'] for breakdown in json_values['taxBreakdowns']),
            [-5, -4, -2, -1, 0.0],
        )

    def test_check_invoice_configuration_taxes(self):
        """ Sending is blocked when an invoice line has no tax or more than one tax. """
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'invoice_date': '2024-01-01',
            'invoice_line_ids': [
                Command.create({'name': name, 'product_id': self.product_a.id, 'price_unit': 100.0, 'tax_ids': [Command.set(taxes.ids)]})
                for name, taxes in (
                    ('Line with one tax', self.tax_sale_a),
                    ('Line without tax', self.env['account.tax']),
                    ('Line with two taxes', self.tax_sale_a + self.tax_sale_b),
                )
            ],
        })
        self.assertIn(
            'Each invoice line must have exactly one tax. Please check the following lines: Line without tax, Line with two taxes',
            invoice._l10n_vn_edi_check_invoice_configuration(),
        )

    def test_unzip_single_zip_response(self):
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
            currency=self.other_currency,
        )
        self._send_invoice(invoice)

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('sinvoice.xml', b'<invoice>test xml content</invoice>')
        zip_bytes = zip_buffer.getvalue()

        zip_response = {
            'fileToBytes': base64.b64encode(zip_bytes).decode('utf-8'),
            'fileName': 'sinvoice.zip',
        }, ""

        with patch(
            'odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService.get_invoice_file',
            return_value=zip_response,
        ):
            result, error = invoice._l10n_vn_edi_fetch_invoice_xml_file_data()

        self.assertFalse(error, f"Expected no error, got: {error}")
        self.assertEqual(result['name'], 'sinvoice.xml')
        self.assertEqual(result['mimetype'], 'application/xml')
        self.assertEqual(result['raw'], b'<invoice>test xml content</invoice>')
        self.assertEqual(result['res_field'], 'l10n_vn_edi_sinvoice_xml_file')

    def test_unzip_double_zip_response(self):
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
            currency=self.other_currency,
        )
        self._send_invoice(invoice)

        inner_buffer = io.BytesIO()
        with zipfile.ZipFile(inner_buffer, 'w', zipfile.ZIP_DEFLATED) as inner_zf:
            inner_zf.writestr('sinvoice.xml', b'<invoice>nested xml content</invoice>')
        inner_zip_bytes = inner_buffer.getvalue()

        outer_buffer = io.BytesIO()
        with zipfile.ZipFile(outer_buffer, 'w', zipfile.ZIP_DEFLATED) as outer_zf:
            outer_zf.writestr('sinvoice.zip', inner_zip_bytes)
        outer_zip_bytes = outer_buffer.getvalue()

        zip_response = {
            'fileToBytes': base64.b64encode(outer_zip_bytes).decode('utf-8'),
            'fileName': 'sinvoice.zip',
        }, ""

        with patch(
            'odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService.get_invoice_file',
            return_value=zip_response,
        ):
            result, error = invoice._l10n_vn_edi_fetch_invoice_xml_file_data()

        self.assertFalse(error, f"Expected no error, got: {error}")
        self.assertEqual(result['name'], 'sinvoice.xml')
        self.assertEqual(result['mimetype'], 'application/xml')
        self.assertEqual(result['raw'], b'<invoice>nested xml content</invoice>')
        self.assertEqual(result['res_field'], 'l10n_vn_edi_sinvoice_xml_file')

    def test_unzip_no_xml_in_zip(self):
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
            currency=self.other_currency,
        )
        self._send_invoice(invoice)

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('readme.txt', b'no xml here')
        zip_bytes = zip_buffer.getvalue()

        zip_response = {
            'fileToBytes': base64.b64encode(zip_bytes).decode('utf-8'),
            'fileName': 'sinvoice.zip',
        }, ""

        with patch(
            'odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService.get_invoice_file',
            return_value=zip_response,
        ):
            result, error = invoice._l10n_vn_edi_fetch_invoice_xml_file_data()

        self.assertTrue(error, "Expected an error when no XML file is present in the ZIP.")
        self.assertFalse(result, "Expected no result when no XML file is found.")

    def test_reverse_moves_with_c_symbol_approved(self):
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
            currency=self.other_currency,
        )

        invoice.l10n_vn_symbol_id = self.c_symbol
        self._send_invoice(invoice)

        move_reversal = self.env['account.move.reversal'].with_context(active_model="account.move", active_ids=invoice.ids).create({
            'journal_id': invoice.journal_id.id,
        })

        request_response = {
            'access_token': '123',
            'expires_in': '600',
        }
        lookup_response = {
            'result': [{
                'exchangeStatus': 'INVOICE_HAS_CODE_APPROVED',
            }]
        }

        with patch('odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService.get_access_token', return_value=(request_response, None)), \
             patch('odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService.lookup_invoice', return_value=(lookup_response, None)):
            reversal = move_reversal.reverse_moves()

        self.assertEqual(invoice.l10n_vn_edi_invoice_state, 'adjusted')
        reverse_move = self.env['account.move'].browse(reversal['res_id'])
        self.assertTrue(reverse_move.exists())

    def test_reverse_moves_with_c_symbol_not_approved(self):
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
            currency=self.other_currency,
        )
        invoice.l10n_vn_symbol_id = self.c_symbol
        self._send_invoice(invoice)

        move_reversal = self.env['account.move.reversal'].with_context(active_model="account.move", active_ids=invoice.ids).create({
            'journal_id': invoice.journal_id.id,
        })

        request_response = {
            'access_token': '123',
            'expires_in': '600',
        }
        lookup_response = {
            'result': [{
                'exchangeStatus': 'INVOICE_HAS_CODE_NOT_APPROVED',
            }]
        }

        with patch('odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService.get_access_token', return_value=(request_response, None)), \
             patch('odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService.lookup_invoice', return_value=(lookup_response, None)):
            with self.assertRaises(UserError) as error:
                move_reversal.reverse_moves()
            self.assertIn('has not been approved by the tax authorities', str(error.exception))

        self.assertEqual(invoice.l10n_vn_edi_invoice_state, 'sent')

    def _get_sinvoice_file_attachments(self, invoice):
        field_names = ('l10n_vn_edi_sinvoice_xml_file', 'l10n_vn_edi_sinvoice_pdf_file')
        return tuple(
            self.env['ir.attachment'].search([
                ('res_model', '=', invoice._name),
                ('res_id', '=', invoice.id),
                ('res_field', '=', field_name),
            ])
            for field_name in field_names
        )

    def _send_and_print_again(self, invoice):
        """Send & Print the invoice again with the SInvoice file fetches mocked.

        Returns the two mocks, in the order (XML fetch, PDF fetch)."""
        xml_file_data = {
            'name': 'sinvoice.xml',
            'raw': b'<invoice>test xml content</invoice>',
            'mimetype': 'application/xml',
            'res_field': 'l10n_vn_edi_sinvoice_xml_file',
        }
        pdf_file_data = {
            'name': 'sinvoice.pdf',
            'raw': b'%PDF-1.4 test pdf content',
            'mimetype': 'application/pdf',
            'res_field': 'l10n_vn_edi_sinvoice_pdf_file',
        }
        with patch(
            'odoo.addons.l10n_vn_edi_viettel.models.account_move.AccountMove'
            '._l10n_vn_edi_fetch_invoice_xml_file_data',
            return_value=(xml_file_data, ''),
        ) as fetch_xml, patch(
            'odoo.addons.l10n_vn_edi_viettel.models.account_move.AccountMove'
            '._l10n_vn_edi_fetch_invoice_pdf_file_data',
            return_value=(pdf_file_data, ''),
        ) as fetch_pdf:
            wizard = self.env['account.move.send.wizard'].with_context(
                active_model=invoice._name,
                active_ids=invoice.ids,
            ).create({})
            wizard.action_send_and_print()
        return fetch_xml, fetch_pdf

    @freeze_time('2024-01-01')
    def test_resend_does_not_fetch_stored_sinvoice_files(self):
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
        )
        self._send_invoice(invoice)
        messages_before = invoice.message_ids

        fetch_xml, fetch_pdf = self._send_and_print_again(invoice)

        fetch_xml.assert_not_called()
        fetch_pdf.assert_not_called()
        xml_attachments, pdf_attachments = self._get_sinvoice_file_attachments(invoice)
        self.assertEqual(len(xml_attachments), 1)
        self.assertEqual(len(pdf_attachments), 1)
        json_attachment = invoice.l10n_vn_edi_sinvoice_file
        new_messages = invoice.message_ids - messages_before
        fetch_notes = new_messages.filtered(lambda msg: json_attachment in msg.attachment_ids)
        self.assertFalse(fetch_notes)

    @freeze_time('2024-01-01')
    def test_resend_fetches_only_missing_sinvoice_file(self):
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
        )
        self._send_invoice(invoice)
        invoice.l10n_vn_edi_sinvoice_xml_file = None

        fetch_xml, fetch_pdf = self._send_and_print_again(invoice)

        fetch_xml.assert_called_once()
        fetch_pdf.assert_not_called()
        xml_attachments, pdf_attachments = self._get_sinvoice_file_attachments(invoice)
        self.assertEqual(len(xml_attachments), 1)
        self.assertEqual(xml_attachments.raw.content, b'<invoice>test xml content</invoice>')
        self.assertEqual(len(pdf_attachments), 1)

    @freeze_time('2024-01-01')
    def test_empty_sinvoice_file_is_an_error(self):
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
        )
        self._send_invoice(invoice)
        invoice.l10n_vn_edi_sinvoice_xml_file = None
        invoice.l10n_vn_edi_sinvoice_pdf_file = None

        with patch(
            'odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService._send_request',
            return_value=({'fileToBytes': '', 'fileName': 'sinvoice.pdf'}, None),
        ), patch('odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.time.sleep'):
            error = invoice._l10n_vn_edi_fetch_invoice_files()

        self.assertEqual(len(error['errors']), 2)
        xml_attachments, pdf_attachments = self._get_sinvoice_file_attachments(invoice)
        self.assertFalse(xml_attachments)
        self.assertFalse(pdf_attachments)

    def test_sinvoice_reply_without_file_is_an_error(self):
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
        )
        self._send_invoice(invoice)

        with patch(
            'odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService._send_request',
            return_value=({}, None),
        ), patch('odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.time.sleep'):
            xml_data, xml_error = invoice._l10n_vn_edi_fetch_invoice_xml_file_data()
            pdf_data, pdf_error = invoice._l10n_vn_edi_fetch_invoice_pdf_file_data()

        self.assertTrue(xml_error)
        self.assertFalse(xml_data)
        self.assertTrue(pdf_error)
        self.assertFalse(pdf_data)

    def test_non_zip_sinvoice_file_is_an_error(self):
        invoice = self.init_invoice(
            move_type='out_invoice',
            products=self.product_a,
            taxes=self.tax_sale_a,
            post=True,
        )
        self._send_invoice(invoice)

        html_bytes = b'<html>Service unavailable</html>'
        html_response = {
            'fileToBytes': base64.b64encode(html_bytes).decode('utf-8'),
            'fileName': 'sinvoice.zip',
        }, ""

        with patch(
            'odoo.addons.l10n_vn_edi_viettel.models.sinvoice_service.SInvoiceService.get_invoice_file',
            return_value=html_response,
        ):
            result, error = invoice._l10n_vn_edi_fetch_invoice_xml_file_data()

        self.assertTrue(error)
        self.assertFalse(result)
