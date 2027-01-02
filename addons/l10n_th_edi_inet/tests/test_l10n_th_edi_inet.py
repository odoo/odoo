from contextlib import contextmanager
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

import requests
from lxml import etree

from odoo.exceptions import UserError
from odoo.tests import Form, freeze_time, tagged
from odoo.tools import file_open, hash_sign

from odoo.addons.account.tests.common import AccountTestInvoicingHttpCommon
from odoo.addons.l10n_th_edi_inet.utils import INET_PARTNER_ID

SIGNED = {'status': 'OK', 'transactionCode': 'TX1', 'xmlURL': 'https://inet/xml', 'pdfURL': 'https://inet/pdf'}


@freeze_time('2026-10-01')
@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nThEdiInet(AccountTestInvoicingHttpCommon):

    @classmethod
    @AccountTestInvoicingHttpCommon.setup_country('th')
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write({
            'l10n_th_is_vat_registered': True,
            'vat': '0105561072420',
            'street': '1768 New Phetchaburi Road',
            'street2': '10th Floor, Thai Summit Tower',
            'zip': '10310',
            'state_id': cls.env.ref('base.state_th_001').id,
            'l10n_th_edi_inet_authorization_code': 'token',
        })
        cls.env.company.partner_id.city_id = cls.env.ref('l10n_th_edi_inet.city_th_101702')
        cls.partner_a.write({
            'vat': '0105536094318',
            'street': '463/59 Sukhumvit Road',
            'zip': '10110',
            'country_id': cls.env.ref('base.th').id,
        })
        # Documents, if installed, reads the signed PDF.
        with file_open('base/tests/files/file.pdf', 'rb') as pdf_file:
            cls.signed_pdf = pdf_file.read()
        cls.tax_on_payment = cls.env['account.tax'].create({
            'name': 'VAT On Payment',
            'amount': 7.0,
            'type_tax_use': 'sale',
            'tax_exigibility': 'on_payment',
        })

    @contextmanager
    def _mock_inet(self, *responses, files=None):
        """ Answer INET's API calls with the given responses, in order, and collect the calls as (endpoint, fields).
        Files are downloaded from `files` by URL, else are their own URL. """
        responses = list(responses)
        files = {'https://inet/pdf': self.signed_pdf, **(files or {})}
        calls = []

        def post(url, headers, timeout, files=None, json=None):
            calls.append((url.removeprefix('https://service-etax.one.th'), json or {key: value[1] for key, value in files.items()}))
            response = responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return Mock(json=Mock(return_value=response))

        def get(url, timeout):
            content = files.get(url, f'signed {url}'.encode())
            if isinstance(content, Exception):
                raise content
            return Mock(content=content)

        with (
            patch('odoo.addons.l10n_th_edi_inet.utils.requests.post', side_effect=post),
            patch('odoo.addons.l10n_th_edi_inet.utils.requests.get', side_effect=get),
        ):
            yield calls
        self.assertFalse(responses, "Not all INET responses were used.")

    def _get_xml_values(self, xml_content, *paths):
        """ Return the texts at the given paths of tag names, ignoring the namespaces. """
        tree = etree.fromstring(xml_content)
        return [
            tree.xpath('//' + '/'.join(f"*[local-name()='{tag}']" for tag in path.split('/')) + '/text()')
            for path in paths
        ]

    def _create_tax_invoice(self, tax=None, **invoice_values):
        invoice = self._create_invoice(
            partner_id=self.partner_a.id,
            invoice_line_ids=[self._prepare_invoice_line(price_unit=1000.0, tax_ids=tax or self.tax_sale_a)],
            post=True,
            **invoice_values,
        )
        return invoice, invoice.l10n_th_tax_invoice_ids

    def test_send_tax_invoice(self):
        invoice, tax_invoice = self._create_tax_invoice()
        self.assertEqual(tax_invoice.l10n_th_edi_state, 'ready_to_send')

        with self._mock_inet(SIGNED) as calls:
            self.env['account.move.send.wizard'].with_context(active_model=invoice._name, active_ids=invoice.ids).create({}).action_send_and_print()

        self.assertRecordValues(tax_invoice, [{
            'l10n_th_edi_state': 'signed',
            'l10n_th_edi_inet_transaction_code': 'TX1',
            'l10n_th_edi_error': False,
            'l10n_th_edi_rd_state': 'waiting',
        }])
        self.assertEqual(tax_invoice.l10n_th_edi_pdf_file_id.raw.content, self.signed_pdf)
        self.assertEqual(tax_invoice.l10n_th_edi_pdf_file_id.res_id, invoice.id)
        self.assertFalse(invoice.show_reset_to_draft_button)

        [(endpoint, fields)] = calls
        self.assertEqual(endpoint, '/service/etaxsigndocument')
        self.assertEqual(
            (fields['SellerTaxId'], fields['SellerBranchId'], fields['ServiceCode'], fields['SourceSystem'], fields['PartnerID']),
            ('0105561072420', '00000', 'S04', 'Odoo', INET_PARTNER_ID),
        )
        self.assertEqual(self._get_xml_values(
            fields['XMLContent'],
            'ExchangedDocument/TypeCode', 'ID', 'CitySubDivisionName', 'CityName', 'CountrySubDivisionID', 'BuildingNumber',
            'TaxTotalAmount', 'GrandTotalAmount',
        ), [
            ['388'],
            ['ER3-2560', tax_invoice.tax_invoice_number, '010556107242000000', '010553609431800000'],
            ['101702'],
            ['1017'],
            ['10'],
            ['1768'],
            ['70.00', '70.00'],
            ['1070.00'],
        ])

    def test_send_tax_invoice_with_exempt_and_withholding_taxes(self):
        ChartTemplate = self.env['account.chart.template']
        invoice = self._create_invoice(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                self._prepare_invoice_line(price_unit=1000.0, tax_ids=self.tax_sale_a + ChartTemplate.ref('tax_wht_income_3')),
                self._prepare_invoice_line(price_unit=500.0, tax_ids=ChartTemplate.ref('tax_output_vat_exempted')),
            ],
            post=True,
        )

        with self._mock_inet(SIGNED) as calls:
            invoice.l10n_th_tax_invoice_ids.action_l10n_th_edi_send()

        # The customer withholds its tax when paying: it is not on the tax invoice.
        self.assertEqual(self._get_xml_values(
            calls[0][1]['XMLContent'],
            'ApplicableTradeTax/TypeCode', 'ApplicableTradeTax/BasisAmount', 'TaxTotalAmount', 'GrandTotalAmount',
        ), [
            ['VAT', 'FRE', 'VAT', 'FRE'],
            ['1000.00', '500.00', '1000.00', '500.00'],
            ['70.00', '70.00', '0.00'],
            ['1570.00'],
        ])

    def test_send_receipt_tax_invoice_of_partial_payment(self):
        invoice = self._create_invoice(
            partner_id=self.partner_a.id,
            invoice_line_ids=[self._prepare_invoice_line(price_unit=100.0, tax_ids=self.tax_on_payment)] * 3,
            post=True,
        )
        self._register_payment(invoice, amount=107.0)
        receipt = invoice.l10n_th_tax_invoice_ids
        self.assertRecordValues(receipt, [{'total_amount': 107.0, 'vat_amount': 7.0}])

        with self._mock_inet(SIGNED) as calls:
            receipt.action_l10n_th_edi_send()

        self.assertEqual(receipt.l10n_th_edi_state, 'signed')
        self.assertEqual(self._get_xml_values(
            calls[0][1]['XMLContent'],
            'ExchangedDocument/TypeCode', 'NetLineTotalAmount', 'TaxBasisTotalAmount', 'TaxTotalAmount', 'GrandTotalAmount',
        ), [
            ['T03'],
            ['33.34', '33.33', '33.33'],
            ['100.00'],
            ['7.00', '2.34', '2.33', '2.33'],
            ['107.00'],
        ])

    def test_send_tax_invoice_of_branch(self):
        branch = self.setup_other_company(name="TH Branch", parent_id=self.env.company.id, l10n_th_is_vat_registered=True)['company']
        branch.write({
            'vat': '0105561072420',
            'street': 'Sathorn Building Floor 5',
            'street2': '99/1 Rama IV Road',
            'zip': '10500',
            'state_id': self.env.ref('base.state_th_001').id,
        })
        branch.partner_id.city_id = self.env.ref('l10n_th_edi_inet.city_th_100401')
        branch.partner_id.additional_identifiers = {'TH_BRANCH_CODE': '00001'}
        _invoice, tax_invoice = self._create_tax_invoice(company_id=branch.id)

        with self._mock_inet(SIGNED) as calls:
            tax_invoice.action_l10n_th_edi_send()

        fields = calls[0][1]
        self.assertEqual(fields['SellerBranchId'], '00001')
        self.assertEqual(self._get_xml_values(
            fields['XMLContent'],
            'SellerTradeParty/SpecifiedTaxRegistration/ID', 'SellerTradeParty/PostalTradeAddress/PostcodeCode',
            'SellerTradeParty/PostalTradeAddress/CitySubDivisionName', 'SellerTradeParty/PostalTradeAddress/BuildingNumber',
        ), [
            ['010556107242000001'],
            ['10500'],
            ['100401'],
            ['99/1'],
        ])

    def test_send_tax_invoice_with_free_item(self):
        invoice = self._create_invoice(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                self._prepare_invoice_line(price_unit=1000.0, tax_ids=self.tax_sale_a),
                self._prepare_invoice_line(price_unit=0.0, tax_ids=self.tax_sale_a),
            ],
            post=True,
        )

        with self._mock_inet(SIGNED) as calls:
            invoice.l10n_th_tax_invoice_ids.action_l10n_th_edi_send()

        self.assertEqual(self._get_xml_values(
            calls[0][1]['XMLContent'], 'ChargeAmount', 'NetLineTotalAmount', 'GrandTotalAmount',
        ), [
            ['1000.00', '0.00'],
            ['1000.00', '0.00'],
            ['1070.00'],
        ])

    def test_send_tax_invoice_with_line_discount(self):
        invoice = self._create_invoice(
            partner_id=self.partner_a.id,
            invoice_line_ids=[self._prepare_invoice_line(price_unit=1000.0, tax_ids=self.tax_sale_a, discount=10.0)],
            post=True,
        )

        with self._mock_inet(SIGNED) as calls:
            invoice.l10n_th_tax_invoice_ids.action_l10n_th_edi_send()

        self.assertEqual(self._get_xml_values(
            calls[0][1]['XMLContent'],
            'ChargeAmount', 'SpecifiedTradeAllowanceCharge/ChargeIndicator', 'SpecifiedTradeAllowanceCharge/ActualAmount',
            'NetLineTotalAmount', 'GrandTotalAmount',
        ), [
            ['1000.00'],
            ['false'],
            ['100.00'],
            ['900.00'],
            ['963.00'],
        ])

    def test_send_tax_invoice_with_negative_lines(self):
        invoice = self._create_invoice(
            partner_id=self.partner_a.id,
            invoice_line_ids=[
                self._prepare_invoice_line(price_unit=1000.0, tax_ids=self.tax_sale_a),
                self._prepare_invoice_line(price_unit=500.0, tax_ids=self.env['account.chart.template'].ref('tax_output_vat_exempted')),
                # A global discount, and a deducted down payment.
                self._prepare_invoice_line(price_unit=-40.0, tax_ids=self.tax_sale_a),
                self._prepare_invoice_line(price_unit=60.0, quantity=-1.0, tax_ids=self.tax_sale_a),
            ],
            post=True,
        )

        with self._mock_inet(SIGNED) as calls:
            invoice.l10n_th_tax_invoice_ids.action_l10n_th_edi_send()

        # ETDA refuses negative amounts: they are a discount on the lines with the same taxes.
        self.assertEqual(self._get_xml_values(
            calls[0][1]['XMLContent'],
            'ChargeAmount', 'BilledQuantity', 'SpecifiedTradeAllowanceCharge/ActualAmount', 'NetLineTotalAmount',
            'TaxTotalAmount', 'GrandTotalAmount',
        ), [
            ['1000.00', '500.00'],
            ['1.00', '1.00'],
            ['100.00'],
            ['900.00', '500.00'],
            ['63.00', '63.00', '0.00'],
            ['1463.00'],
        ])

    def test_send_tax_invoice_with_tax_included_price(self):
        _invoice, tax_invoice = self._create_tax_invoice(tax=self.tax_sale_a.copy({'name': 'VAT 7% Included', 'price_include_override': 'tax_included'}))

        with self._mock_inet(SIGNED) as calls:
            tax_invoice.action_l10n_th_edi_send()

        # ETDA expects the prices without VAT.
        self.assertEqual(self._get_xml_values(
            calls[0][1]['XMLContent'], 'ChargeAmount', 'NetLineTotalAmount', 'TaxTotalAmount', 'GrandTotalAmount',
        ), [
            ['934.58'],
            ['934.58'],
            ['65.42', '65.42'],
            ['1000.00'],
        ])

    def test_send_credit_note(self):
        invoice, tax_invoice = self._create_tax_invoice()
        credit_note = self._create_invoice(
            move_type='out_refund',
            partner_id=self.partner_a.id,
            reversed_entry_id=invoice.id,
            invoice_line_ids=[self._prepare_invoice_line(price_unit=100.0, tax_ids=self.tax_sale_a)],
            l10n_th_edi_credit_note_reason='CDNG04',
            post=True,
        )
        self.assertEqual(credit_note.l10n_th_edi_state, 'ready_to_send')

        with self._mock_inet(SIGNED) as calls:
            credit_note.action_l10n_th_edi_send()

        self.assertEqual(credit_note.l10n_th_edi_state, 'signed')
        self.assertEqual(self._get_xml_values(
            calls[0][1]['XMLContent'],
            'ExchangedDocument/TypeCode', 'PurposeCode', 'IssuerAssignedID', 'ReferenceTypeCode', 'OriginalInformationAmount',
            'LineTotalAmount', 'DifferenceInformationAmount', 'GrandTotalAmount',
        ), [['81'], ['CDNG04'], [tax_invoice.tax_invoice_number], ['388'], ['1000.00'], ['900.00'], ['100.00'], ['107.00']])

    def test_credit_note_reason_from_reversal_wizard(self):
        service = self._create_product(name="Consulting", type='service')
        invoice = self._create_invoice(
            partner_id=self.partner_a.id,
            invoice_line_ids=[self._prepare_invoice_line(product_id=service)],
            post=True,
        )

        wizard_form = Form(self.env['account.move.reversal'].with_context(active_model='account.move', active_ids=invoice.ids))
        self.assertEqual(
            wizard_form.l10n_th_edi_available_reasons,
            ['CDNS01', 'CDNS02', 'CDNS03', 'CDNS04', 'CDNS99', 'DBNS01', 'DBNS02', 'DBNS99'],
        )
        wizard_form.l10n_th_edi_credit_note_reason = 'CDNS99'
        wizard_form.l10n_th_edi_other_reason = "Discount agreed after delivery"
        action = wizard_form.save().refund_moves()

        self.assertRecordValues(self.env['account.move'].browse(action['res_id']), [{
            'ref': f"Reversal of: {invoice.name}, Discount agreed after delivery",
            'l10n_th_edi_credit_note_reason': 'CDNS99',
            'l10n_th_edi_other_reason': "Discount agreed after delivery",
        }])

    def test_send_debit_note_from_debit_note_wizard(self):
        invoice, tax_invoice = self._create_tax_invoice()

        # As in l10n_it_edi, a line without a product is goods.
        wizard_form = Form(self.env['account.debit.note'].with_context(active_model='account.move', active_ids=invoice.ids))
        self.assertEqual(
            wizard_form.l10n_th_edi_available_reasons,
            ['CDNG01', 'CDNG02', 'CDNG03', 'CDNG04', 'CDNG05', 'CDNG99', 'DBNG01', 'DBNG02', 'DBNG99'],
        )
        wizard_form.l10n_th_edi_debit_note_reason = 'DBNG02'
        wizard_form.copy_lines = True
        debit_note = self.env['account.move'].browse(wizard_form.save().create_debit()['res_id'])
        self.assertRecordValues(debit_note, [{
            'ref': f"{invoice.name}, Miscalculated price of products lower than is the case",
            'l10n_th_edi_debit_note_reason': 'DBNG02',
        }])
        debit_note.action_post()
        # The debit note is sent as such, not through the tax invoice l10n_th creates for it.
        self.assertEqual(debit_note.l10n_th_edi_state, 'ready_to_send')
        self.assertFalse(debit_note.l10n_th_tax_invoice_ids.l10n_th_edi_state)

        with self._mock_inet(SIGNED) as calls:
            debit_note.action_l10n_th_edi_send()

        self.assertEqual(debit_note.l10n_th_edi_state, 'signed')
        self.assertEqual(self._get_xml_values(
            calls[0][1]['XMLContent'],
            'ExchangedDocument/TypeCode', 'PurposeCode', 'IssuerAssignedID', 'OriginalInformationAmount',
            'LineTotalAmount', 'DifferenceInformationAmount', 'GrandTotalAmount',
        ), [['80'], ['DBNG02'], [tax_invoice.tax_invoice_number], ['1000.00'], ['2000.00'], ['1000.00'], ['1070.00']])

    def test_checks_before_sending(self):
        _invoice, tax_invoice = self._create_tax_invoice()
        self.env.company.write({'street': 'New Phetchaburi Road', 'street2': False})
        self.env.company.partner_id.city_id = False
        self.partner_a.zip = False

        with self._mock_inet(), self.assertRaisesRegex(UserError, r'Start a street line(.|\n)*Set the sub-district on the contact of(.|\n)*street, postcode and country'):
            tax_invoice.action_l10n_th_edi_send()

    def test_checks_of_company_tax_id_and_inet_account(self):
        _invoice, tax_invoice = self._create_tax_invoice()
        self.env.company.sudo().write({'vat': False, 'l10n_th_edi_inet_authorization_code': False})

        with self._mock_inet(), self.assertRaisesRegex(UserError, r'must have 13 digits(.|\n)*INET authorization code'):
            tax_invoice.action_l10n_th_edi_send()

    def test_processing_document_is_not_signed_twice(self):
        _invoice, tax_invoice = self._create_tax_invoice()
        with self._mock_inet({'status': 'PC', 'transactionCode': 'TX1', 'errorCode': 'PC001', 'errorMessage': "Processing"}):
            tax_invoice.action_l10n_th_edi_send()
        self.assertRecordValues(tax_invoice, [{'l10n_th_edi_state': 'processing', 'l10n_th_edi_inet_transaction_code': 'TX1'}])

        # The status answer carries its own transaction code, not the document's.
        with self._mock_inet({**SIGNED, 'transactionCode': 'TX2'}) as calls:
            tax_invoice.action_l10n_th_edi_send()
        self.assertRecordValues(tax_invoice, [{'l10n_th_edi_state': 'signed', 'l10n_th_edi_inet_transaction_code': 'TX1'}])
        self.assertEqual(calls, [('/getdocument/getdocumentstatus', {
            'SellerTaxId': '0105561072420', 'SellerBranchId': '00000', 'SourceSystem': 'Odoo', 'PartnerID': INET_PARTNER_ID,
            'TransactionCode': 'TX1',
        })])

        with self._mock_inet() as calls, self.assertRaisesRegex(UserError, "already signed"):
            tax_invoice.action_l10n_th_edi_send()
        self.assertFalse(calls)

    def test_lost_answer_is_checked_before_sending_again(self):
        _invoice, tax_invoice = self._create_tax_invoice()
        with self._mock_inet(requests.Timeout()):
            tax_invoice.action_l10n_th_edi_send()
        self.assertEqual(tax_invoice.l10n_th_edi_state, 'unknown')

        found = {'status': 'OK', 'totalRecord': 1, 'xmlURL': ['https://inet/xml'], 'pdfURL': ['https://inet/pdf']}
        signed_xml = tax_invoice._l10n_th_edi_get_xml(tax_invoice._l10n_th_edi_get_document_values())

        # Another system issued a document with the same number.
        with self._mock_inet(found, files={'https://inet/xml': signed_xml.replace(b'1070.00', b'2140.00')}):
            tax_invoice.action_l10n_th_edi_send()
        self.assertRecordValues(tax_invoice, [{
            'l10n_th_edi_state': 'error',
            'l10n_th_edi_error': f"INET holds another document numbered {tax_invoice.tax_invoice_number}.",
        }])
        tax_invoice.l10n_th_edi_state = 'unknown'

        # INET signed it after all.
        with self._mock_inet(found, files={'https://inet/xml': signed_xml}) as calls:
            tax_invoice.action_l10n_th_edi_send()
        self.assertEqual(tax_invoice.l10n_th_edi_state, 'signed')
        self.assertEqual(tax_invoice.l10n_th_edi_pdf_file_id.raw.content, self.signed_pdf)
        self.assertEqual([endpoint for endpoint, _fields in calls], ['/getdocument/getdocumentparams'])

    def test_duplicate_is_checked_before_saving_its_signed_files(self):
        _invoice, tax_invoice = self._create_tax_invoice()
        duplicate = {
            'status': 'ER', 'errorCode': 'ER011', 'errorMessage': "Duplicate document", 'transactionCode': 'TX2',
            'xmlURL': 'https://inet/xml', 'pdfURL': 'https://inet/pdf',
        }
        signed_xml = tax_invoice._l10n_th_edi_get_xml(tax_invoice._l10n_th_edi_get_document_values())

        with self._mock_inet(duplicate, files={'https://inet/xml': signed_xml.replace(b'1070.00', b'2140.00')}):
            tax_invoice.action_l10n_th_edi_send()
        self.assertRecordValues(tax_invoice, [{
            'l10n_th_edi_state': 'error',
            'l10n_th_edi_error': f"INET holds another document numbered {tax_invoice.tax_invoice_number}.",
        }])

        # A copy of this database sent it.
        with self._mock_inet(duplicate, files={'https://inet/xml': signed_xml}):
            tax_invoice.action_l10n_th_edi_send()
        self.assertRecordValues(tax_invoice, [{'l10n_th_edi_state': 'signed', 'l10n_th_edi_inet_transaction_code': False}])

    def test_rd_status_from_webhook_and_daily_check(self):
        invoice, tax_invoice = self._create_tax_invoice()
        with self._mock_inet(SIGNED) as calls:
            tax_invoice.action_l10n_th_edi_send()
        callback_url = urlsplit(calls[0][1]['RdStatusCallbackURL'])

        rd_status_url = callback_url.path.rpartition('/')[0]
        for wrong_token in (hash_sign(self.env, 'another_scope', [tax_invoice._name, tax_invoice.id]), 'garbage'):
            response = self.url_open(f'{rd_status_url}/{wrong_token}', json={'rd_status_code': 'R'})
            self.assertEqual(response.status_code, 404)

        # The webhook of a status change did not reach Odoo.
        cron = self.env.ref('l10n_th_edi_inet.ir_cron_l10n_th_edi_inet_update_rd_states_tax_invoice')
        with freeze_time('2026-12-10 02:00:00'), self._mock_inet({'status': 'ER', 'errorCode': 'ER500', 'errorMessage': "Service unavailable"}):
            cron.method_direct_trigger()
        self.assertRecordValues(tax_invoice, [{'l10n_th_edi_rd_state': 'waiting', 'l10n_th_edi_error': "[ER500] Service unavailable"}])

        # Out of time, the cron runs again at once: it goes on with the documents it has not checked yet.
        with freeze_time('2026-12-10 02:01:00'), self._mock_inet() as calls:
            cron.method_direct_trigger()
        self.assertFalse(calls)

        with freeze_time('2026-12-11 02:00:00'), self._mock_inet({'status': 'OK', 'result': {'rd_status_code': 'W'}}) as calls:
            cron.method_direct_trigger()
        self.assertRecordValues(tax_invoice, [{'l10n_th_edi_rd_state': 'in_review', 'l10n_th_edi_error': False}])
        self.assertEqual(calls, [('/option-service/document-status-rd', {'taxid': '0105561072420', 'transaction_code': 'TX1'})])

        # A webhook can be delivered twice.
        for _delivery in range(2):
            response = self.url_open(callback_url.path, json={'rd_status_code': 'E', 'rd_error_message': "Invalid buyer tax ID"})
            self.assertEqual(response.status_code, 204)
        self.env.invalidate_all()
        self.assertRecordValues(tax_invoice, [{'l10n_th_edi_rd_state': 'failed', 'l10n_th_edi_error': "Invalid buyer tax ID"}])
        self.assertRecordValues(invoice.message_ids.filtered(lambda message: "to the RD failed" in message.preview), [{
            'preview': f"The submission of e-Tax document {tax_invoice.tax_invoice_number} to the RD failed: Invalid buyer tax ID",
            'author_id': self.env.ref('base.partner_root').id,
        }])

        with freeze_time('2026-12-12 02:00:00'), self._mock_inet() as calls:
            cron.method_direct_trigger()
        self.assertFalse(calls)

    def test_lost_answer_of_unknown_document_is_sent_again(self):
        _invoice, tax_invoice = self._create_tax_invoice()
        with self._mock_inet(requests.ConnectionError()):
            tax_invoice.action_l10n_th_edi_send()

        with self._mock_inet({'status': 'ER', 'errorCode': 'ER019', 'errorMessage': "Not found", 'totalRecord': 0}, SIGNED) as calls:
            tax_invoice.action_l10n_th_edi_send()
        self.assertEqual(tax_invoice.l10n_th_edi_state, 'signed')
        self.assertEqual([endpoint for endpoint, _fields in calls], ['/getdocument/getdocumentparams', '/service/etaxsigndocument'])

    def test_rejected_document_can_be_sent_again(self):
        invoice, tax_invoice = self._create_tax_invoice()
        with freeze_time('2026-12-10 02:00:00'), self._mock_inet({'status': 'ER', 'errorCode': 'FL004', 'errorMessage': "XML file failed for XSD check"}):
            tax_invoice.action_l10n_th_edi_send()
        self.assertRecordValues(tax_invoice, [{
            'l10n_th_edi_state': 'error',
            'l10n_th_edi_error': "[FL004] XML file failed for XSD check",
        }])
        self.assertEqual(invoice.attachment_ids.mapped('name'), [f"{tax_invoice.tax_invoice_number.replace('/', '_')}_etax_20261210020000.xml (refused)"])

        with self._mock_inet(SIGNED):
            self.env['account.move.send.wizard'].with_context(active_model=invoice._name, active_ids=invoice.ids).create({}).action_send_and_print()
        self.assertEqual(tax_invoice.l10n_th_edi_state, 'signed')

        # The RD rejected it: once fixed, it is submitted again with the same number, as a new transaction.
        tax_invoice._l10n_th_edi_inet_update_rd_state({'rd_status_code': 'E', 'rd_error_message': "Invalid buyer tax ID"})
        with self._mock_inet({'status': 'ER', 'errorCode': 'FL004', 'errorMessage': "XML file failed for XSD check"}):
            tax_invoice.action_l10n_th_edi_send()
        self.assertFalse(invoice.show_reset_to_draft_button)
        with self._mock_inet(requests.ConnectionError()):
            tax_invoice.action_l10n_th_edi_send()
        rejected = {'status': 'OK', 'totalRecord': 1, 'xmlURL': ['https://inet/xml'], 'pdfURL': ['https://inet/pdf']}
        with self._mock_inet(rejected, files={'https://inet/xml': requests.ConnectionError()}):
            tax_invoice.action_l10n_th_edi_send()
        self.assertEqual(tax_invoice.l10n_th_edi_state, 'unknown')
        with self._mock_inet(rejected, {**SIGNED, 'transactionCode': 'TX2'}) as calls:
            self.env['account.move.send.wizard'].with_context(active_model=invoice._name, active_ids=invoice.ids).create({}).action_send_and_print()
        self.assertRecordValues(tax_invoice, [{
            'l10n_th_edi_state': 'signed',
            'l10n_th_edi_rd_state': 'waiting',
            'l10n_th_edi_error': False,
            'l10n_th_edi_inet_transaction_code': 'TX2',
        }])
        self.assertEqual([endpoint for endpoint, _fields in calls], ['/getdocument/getdocumentparams', '/service/etaxsigndocument'])
