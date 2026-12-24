import json
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.account.tests.test_account_move_send import TestAccountMoveSendCommon
from .test_registration import IAP_PROXY_METHOD


@tagged('post_install_l10n', 'post_install', '-at_install')
class L10nIDTestPajakioEdi(TestAccountMoveSendCommon):
    """Tests in this class are to guarantee the actual invoice creation/sending/status update/cancellation flow with Pajak.io"""

    @classmethod
    @TestAccountMoveSendCommon.setup_country('id')
    def setUpClass(cls):
        super().setUpClass()
        cls.company_data['company'].sudo().update({
            "name": "Indonesian Company",
            'country_id': cls.env.ref('base.id').id,
            'city': 'Jakarta',
            'vat': '1234567890123456',
            # assumes that account has been successfully registered and activated
            'l10n_id_pajakio_mode': 'test',
            'l10n_id_pajakio_enabled': True,
            'l10n_id_pajakio_active': True,
            'l10n_id_pajakio_key_identifier': 'key_identifier',
            'l10n_id_pajakio_company_registered': True,
            'l10n_id_pajakio_email': 'test@email.com',
        })
        cls.partner_a.write({
            'l10n_id_kode_transaksi': '04',
            'vat': '1234567890123456',
            'country_id': cls.env.ref('base.id').id,
        })

    def _create_pajakio_document(self, invoice):
        """ Create the Pajak.io e-Faktur document backing an invoice, mirroring what the real
        send flow creates on-demand, so tests can set Pajak.io fields directly. """
        invoice.l10n_id_coretax_document = self.env['l10n_id_efaktur_coretax.document'].create({
            'invoice_ids': invoice.ids,
            'company_id': invoice.company_id.id,
            'document_type': 'pajakio',
        })
        return invoice.l10n_id_coretax_document

    # Pajak.io showing in the account.move.send wizard

    def test_pajakio_edi_shows(self):
        """ Test when the Pajak.io EDI option is shown in the invoice send wizard"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True)
        wizard = self.create_send_and_print(invoice)
        self.assertIn('id_pajakio', wizard.extra_edis)

    def test_pajakio_edi_not_shown(self):
        """ Test the conditions where even if module is installed, edi might not be shown yet"""
        # pajak.io connected, but the company has not opted in
        self.company_data['company'].l10n_id_pajakio_enabled = False

        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True)
        wizard = self.create_send_and_print(invoice)
        self.assertFalse(wizard.extra_edis)

        self.company_data['company'].l10n_id_pajakio_enabled = True

        # pajak.io not activated yet
        self.company_data['company'].l10n_id_pajakio_active = False

        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True)
        wizard = self.create_send_and_print(invoice)
        self.assertFalse(wizard.extra_edis)

        # The pajak.io status of invoice is already set which means it has been sent
        self.company_data['company'].l10n_id_pajakio_active = True

        document = self._create_pajakio_document(invoice)
        document.l10n_id_pajakio_status = 'draft'
        wizard = self.create_send_and_print(invoice)
        self.assertFalse(wizard.extra_edis)

        document.l10n_id_pajakio_status = 'waiting'
        wizard = self.create_send_and_print(invoice)
        self.assertFalse(wizard.extra_edis)

        document.l10n_id_pajakio_status = 'approved'
        wizard = self.create_send_and_print(invoice)
        self.assertFalse(wizard.extra_edis)

    def test_pajakio_edi_not_applicable_for_non_invoice(self):
        """Test that pajak.io EDI is not applicable for refunds."""
        invoice = self.init_invoice("out_refund", partner=self.partner_a, amounts=[1000], post=True)
        wizard = self.create_send_and_print(invoice)
        self.assertFalse(wizard.extra_edis)

    def test_pajakio_generate_json_attachment_data(self):
        """ Test that _l10n_id_pajakio_generate_json generates the expected attachment data"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        invoice.l10n_id_kode_transaksi = "04"

        invoice_data = {
            'extra_edis': {'id_pajakio'},
        }
        expected_payload = invoice._l10n_id_pajakio_prepare_invoice_payload()

        self.env['account.move.send']._l10n_id_pajakio_generate_json(invoice, invoice_data)

        self.assertIn('pajakio_attachments', invoice_data)
        attachment_data = invoice_data['pajakio_attachments']
        self.assertEqual(attachment_data['name'], f'{invoice.name}_pajakio_request.json')
        self.assertEqual(attachment_data['res_model'], 'l10n_id_efaktur_coretax.document')
        self.assertEqual(attachment_data['res_field'], 'l10n_id_pajakio_file')
        self.assertEqual(json.loads(attachment_data['raw']), expected_payload)

    def test_pajakio_generate_json_negative_line(self):
        """Test that a negative line sharing the taxes of the other lines is absorbed as a discount instead of being sent as is"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000, -200], post=True, taxes=self.tax_sale_a)
        invoice_data = {
            'extra_edis': {'id_pajakio'},
        }

        self.env['account.move.send']._l10n_id_pajakio_generate_json(invoice, invoice_data)

        # should not produce error unlike the previous versions
        self.assertNotIn('error', invoice_data)
        payload = json.loads(invoice_data['pajakio_attachments']['raw'])
        self.assertEqual(len(payload['barangJasa']), 1)
        line = payload['barangJasa'][0]
        self.assertDictEqual(
            {k: line[k] for k in ('harga', 'diskon', 'dpp', 'ppn', 'totalHarga')},
            {'harga': 1000, 'diskon': 200, 'dpp': 800, 'ppn': 88, 'totalHarga': 1000},
        )
        self.assertAlmostEqual(line['dppLain'], 733.33)
        self.assertEqual((payload['totalDpp'], payload['totalDppLain'], payload['totalPpn']), (800, 733.33, 88))

    def test_pajakio_payload_global_discount(self):
        """Test that global discount is distributed across all taxable lines and it should not produce any error unlike previous versions"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[100000, 100000], post=False, taxes=self.tax_sale_a)
        invoice.invoice_line_ids[0].discount = 10
        # Add global discount line
        invoice.invoice_line_ids = [Command.create({
            'name': 'Discount',
            'price_unit': -19000,
            'tax_ids': [Command.set(self.tax_sale_a.ids)],
            'extra_tax_data': {'computation_key': 'global_discount,1'},
        })]
        invoice.action_post()
        self.assertFalse(invoice._l10n_id_pajakio_check_eligibility())

        payload = invoice._l10n_id_pajakio_prepare_invoice_payload()

        # weights are 90,000 and 100,000, so the 19,000 splits into 9,000 and 10,000
        self.assertEqual([
            (line['harga'], line['diskon'], line['dpp'], line['dppLain'], line['ppn'])
            for line in payload['barangJasa']
        ], [
            (100000, 19000, 81000, 74250, 8910),
            (100000, 10000, 90000, 82500, 9900),
        ])
        self.assertEqual((payload['totalDpp'], payload['totalDppLain'], payload['totalPpn']), (171000, 156750, 18810))

    def test_pajakio_generate_json_global_discount_not_distributable(self):
        """Test that a global discount exceeding the total of the lines carrying its taxes stops the JSON generation,
        this error reported is consistent with the error reported when trying to generate the efaktur manually"""
        ChartTemplate = self.env['account.chart.template']
        luxury_tax = ChartTemplate.ref('tax_ST3')
        stlg_tax = ChartTemplate.ref('tax_luxury_sales')
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[5000, 1000], post=False)
        invoice.invoice_line_ids[0].tax_ids = luxury_tax | stlg_tax  # different taxes, so it cannot absorb the discount
        invoice.invoice_line_ids[1].tax_ids = luxury_tax
        invoice.invoice_line_ids = [Command.create({
            'name': 'Discount',
            'price_unit': -2000,
            'tax_ids': [Command.set(luxury_tax.ids)],
            'extra_tax_data': {'computation_key': 'global_discount,1'},
        })]
        invoice.action_post()
        send_and_print = self.create_send_and_print(invoice)

        with patch(IAP_PROXY_METHOD) as mock_iap, self.assertRaisesRegex(UserError, "could not be distributed over the other lines"):
            send_and_print.action_send_and_print()
        mock_iap.assert_not_called()
        self.assertFalse(invoice.l10n_id_coretax_document)

    def test_pajakio_generate_json_non_idr_currency(self):
        """Test that an invoice not in IDR is flagged and there is error reported"""
        usd = self.setup_other_currency('USD')
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a, currency=usd)
        invoice_data = {
            'extra_edis': {'id_pajakio'},
        }

        self.env['account.move.send']._l10n_id_pajakio_generate_json(invoice, invoice_data)

        self.assertRegex(invoice_data['error']['errors'][0], "must be in IDR to be sent")
        self.assertNotIn('pajakio_attachments', invoice_data)

    def test_pajakio_payload_dpp_lain_flag(self):
        """Test that the correct cekDppLain flag is set. It should be True if and only if TaxBase and OtherTaxBase is the same amount"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        # OtherTaxBase is reduced to 11/12 of the tax base for the non-luxury-goods tax
        # group, regardless of the transaction code
        for code in ("01", "04", "05", "09"):
            invoice.l10n_id_kode_transaksi = code
            payload = invoice._l10n_id_pajakio_prepare_invoice_payload()
            self.assertTrue(payload['barangJasa'][0]['cekDppLain'])
            self.assertEqual(payload['totalDpp'], 1000)
            self.assertEqual(payload['totalDppLain'], 916.67)

        # Luxury-goods tax: OtherTaxBase equals the tax base, so cekDppLain should be False
        luxury_tax = self.env['account.chart.template'].ref('tax_ST3')
        luxury_invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=luxury_tax)
        for code in ("01", "04", "05", "09"):
            luxury_invoice.l10n_id_kode_transaksi = code
            payload = luxury_invoice._l10n_id_pajakio_prepare_invoice_payload()
            self.assertFalse(payload['barangJasa'][0]['cekDppLain'])
            self.assertEqual(payload['totalDppLain'], payload['totalDpp'])

    def test_pajakio_payload_skips_section_lines(self):
        """Test that section and note lines are not included in the API call to Pajak.io"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], taxes=self.tax_sale_a)
        # add 2 non-product lines
        invoice.invoice_line_ids = [
            Command.create({'display_type': 'line_section', 'name': 'Section'}),
            Command.create({'display_type': 'line_note', 'name': 'Note'}),
        ]
        invoice.action_post()

        payload = invoice._l10n_id_pajakio_prepare_invoice_payload()

        # should only have 1 line which is the product line
        self.assertEqual(len(payload['barangJasa']), 1)

    def test_pajakio_payload_skips_untaxed_lines(self):
        """Test that untaxed lines, negative or not, are excluded from the generated JSON without raising errors"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], taxes=self.tax_sale_a)
        invoice.invoice_line_ids = [
            Command.create({'name': 'Untaxed discount', 'price_unit': -200, 'tax_ids': False}),
            Command.create({'name': 'Untaxed fee', 'price_unit': 300, 'tax_ids': False}),
        ]
        invoice.action_post()
        invoice_data = {'extra_edis': {'id_pajakio'}}

        self.env['account.move.send']._l10n_id_pajakio_generate_json(invoice, invoice_data)

        self.assertNotIn('error', invoice_data)
        self.assertEqual(len(json.loads(invoice_data['pajakio_attachments']['raw'])['barangJasa']), 1)

    def test_pajakio_payload_buyer_identity_type(self):
        """Test that each partner document type maps to the right Pajak.io identity type and value"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        # l10n_id_buyer_document_number only applicable for NIK, Passport and Other. For TIN it will take the company's VAT
        self.partner_a.l10n_id_buyer_document_number = 'DOC123'
        for doc_type, identity_type, identity_value in (
            ('TIN', 'NPWP', '1234567890123456'),
            ('NIK', 'NIK', 'DOC123'),
            ('Passport', 'PASPOR', 'DOC123'),
            ('Other', 'LAINNYA', 'DOC123'),
        ):
            self.partner_a.l10n_id_buyer_document_type = doc_type
            buyer = invoice._l10n_id_pajakio_prepare_invoice_payload()['lawanTransaksi']
            self.assertEqual(buyer['identityType'], identity_type)
            self.assertEqual(buyer['identityValue'], identity_value)

    def test_pajakio_payload_stlg(self):
        """Test that the STLG tax is sent as ppnbm, and lines without STLG will send 0, all summed into totalPpnbm"""
        ChartTemplate = self.env['account.chart.template']
        luxury_tax = ChartTemplate.ref('tax_ST3')
        stlg_tax = ChartTemplate.ref('tax_luxury_sales')
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000, 1000], post=False)
        invoice.invoice_line_ids[0].tax_ids = luxury_tax | stlg_tax
        invoice.invoice_line_ids[1].tax_ids = luxury_tax
        invoice.action_post()

        payload = invoice._l10n_id_pajakio_prepare_invoice_payload()
        stlg_line, plain_line = payload['barangJasa']
        self.assertEqual(stlg_line['tarifPpnbm'], 20.0)
        self.assertEqual(stlg_line['ppnbm'], 200)
        self.assertEqual(plain_line['tarifPpnbm'], 0.0)
        self.assertEqual(plain_line['ppnbm'], 0)
        self.assertEqual(payload['totalPpnbm'], 200)
        self.assertEqual(payload['totalDpp'], 2000)
        self.assertEqual(payload['totalDppLain'], 2000)  # luxury tax -> dppLain == dpp
        self.assertEqual(payload['totalPpn'], stlg_line['ppn'] + plain_line['ppn'])

    def test_pajakio_kode_07_08(self):
        """Test that when invoice's transaction code is 07 or 08, there is additional parameter filled in
        called `keteranganTambahan` that is built from AddInfo and CustomDoc"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)

        # for other than 07 or 08, argument is there but just empty arguments
        invoice.l10n_id_kode_transaksi = "04"
        payload = invoice._l10n_id_pajakio_prepare_invoice_payload()
        self.assertEqual(payload['keteranganTambahan'], {'kode': '', 'nomorDokumenPendukung': ''})

        # kode 07: kode comes from l10n_id_coretax_add_info_07, nomorDokumenPendukung from the custom doc
        invoice.l10n_id_kode_transaksi = "07"
        invoice.l10n_id_coretax_add_info_07 = "TD.00505"
        invoice.l10n_id_coretax_custom_doc = "custom doc 07"
        payload = invoice._l10n_id_pajakio_prepare_invoice_payload()
        self.assertEqual(payload['keteranganTambahan'], {'kode': 'TD.00505', 'nomorDokumenPendukung': 'custom doc 07'})

        # kode 08: same shape, sourced from l10n_id_coretax_add_info_08
        invoice.l10n_id_kode_transaksi = "08"
        invoice.l10n_id_coretax_add_info_08 = "TD.00502"
        invoice.l10n_id_coretax_custom_doc = "custom doc 08"
        payload = invoice._l10n_id_pajakio_prepare_invoice_payload()
        self.assertEqual(payload['keteranganTambahan'], {'kode': 'TD.00502', 'nomorDokumenPendukung': 'custom doc 08'})

    # Creating a single invoice

    def test_create_invoice_success(self):
        """Flow of creating a single invoice from via send&print wizard"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        send_and_print = self.create_send_and_print(invoice)

        mock_responses = [
            # when sending an invoice
            {
                'data': {'transactionId': 'TRX-12345'},
            },
            # when updating the status after sending
            {
                'data': {
                    'TRX-12345': {
                        'status': 'APPROVAL_SUKSES',
                        'data': {
                            'nofa': 'INV-001-DJP',
                            'urlPdf': 'testurlpdf.com',
                            'jenisFaktur': 'NORMAL',
                        },
                    },
                },
            },
        ]
        with patch(IAP_PROXY_METHOD, side_effect=mock_responses) as mock_iap:
            send_and_print.action_send_and_print()
            self.assertEqual(mock_iap.call_count, 2)

            # invoice should contain coretax document with type pajakio
            self.assertTrue(invoice.l10n_id_coretax_document and invoice.l10n_id_coretax_document.document_type == 'pajakio')
            self.assertEqual(invoice.l10n_id_coretax_document.l10n_id_pajakio_transaction_id, 'TRX-12345')
            self.assertEqual(invoice.l10n_id_coretax_document.l10n_id_pajakio_status, 'approved')
            self.assertEqual(invoice.l10n_id_coretax_document.l10n_id_pajakio_invoice_number, 'INV-001-DJP')

    def test_create_invoice_fail(self):
        """ Create invoice but Pajak.io responds with an erorr """

        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        send_and_print = self.create_send_and_print(invoice)

        mock_response = {
            'error': 'Failed to create invoice in Pajak.io. Input contains invalid NITKU format',
            'code': 'create_invoice_failed',
        }

        with patch(IAP_PROXY_METHOD, return_value=mock_response) as mock_iap:

            with self.assertRaises(UserError) as e:
                send_and_print.action_send_and_print()
            self.assertIn('Failed to create invoice in Pajak.io', str(e.exception))
            self.assertEqual(mock_iap.call_count, 1)  # once the first one fails, second one should not be called

    def test_create_invoices_all_success(self):
        """ Creating multiple invoices in 1 batch and it returns all successful responses"""

        invoices = self.env['account.move']
        for i in range(2):
            invoices |= self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)

        send_and_print = self._create_account_move_send_wizard_multi(invoices)
        mock_responses = [
            {
                'data': {
                    invoices[0].name: {
                        'transactionId': 'TRX-12345',
                    },
                    invoices[1].name: {
                        'transactionId': 'TRX-67890',
                    },
                },
            },
            {
                'data': {
                    'TRX-12345': {
                        'status': 'APPROVAL_SUKSES',
                        'data': {
                            'nofa': 'INV-001-DJP',
                            'urlPdf': 'testurlpdf.com',
                            'jenisFaktur': 'NORMAL',
                        },
                    },
                },
            },
            {
                'data': {
                    'TRX-67890': {
                        'status': 'APPROVAL_SUKSES',
                        'data': {
                            'nofa': 'INV-002-DJP',
                            'urlPdf': 'testurlpdf2.com',
                            'jenisFaktur': 'NORMAL',
                        },
                    },
                },
            },
        ]

        with patch(IAP_PROXY_METHOD, side_effect=mock_responses) as mock_iap:
            send_and_print.action_send_and_print(force_synchronous=True)
            self.assertEqual(mock_iap.call_count, 3)  # 1 batched create_invoices + 1 status update per transaction

        self.assertEqual(invoices[0].l10n_id_coretax_document.l10n_id_pajakio_transaction_id, 'TRX-12345')
        self.assertEqual(invoices[0].l10n_id_coretax_document.l10n_id_pajakio_status, 'approved')
        self.assertEqual(invoices[0].l10n_id_coretax_document.l10n_id_pajakio_invoice_number, 'INV-001-DJP')

        self.assertEqual(invoices[1].l10n_id_coretax_document.l10n_id_pajakio_transaction_id, 'TRX-67890')
        self.assertEqual(invoices[1].l10n_id_coretax_document.l10n_id_pajakio_status, 'approved')
        self.assertEqual(invoices[1].l10n_id_coretax_document.l10n_id_pajakio_invoice_number, 'INV-002-DJP')

    def test_create_invoices_partial_succes(self):
        """ Test the flow when the batch creation is partially successful, successful ones should hav ethe pajakio fields set, while
        the failed ones should have an error shown on the log message"""

        invoices = self.env['account.move']
        for i in range(2):
            invoices |= self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)

        send_and_print = self._create_account_move_send_wizard_multi(invoices)
        mock_responses = [
            {
                'data': {
                    invoices[0].name: {
                        'transactionId': 'TRX-12345',
                    },
                    invoices[1].name: {
                        'error': 'Input contains invalid NITKU format',
                        'transactionId': None,
                    },
                },
            },
            {
                'data': {
                    'TRX-12345': {
                        'status': 'APPROVAL_SUKSES',
                        'data': {
                            'nofa': 'INV-001-DJP',
                            'urlPdf': 'testurlpdf.com',
                            'jenisFaktur': 'NORMAL',
                        },
                    },
                },
            },
        ]

        with patch(IAP_PROXY_METHOD, side_effect=mock_responses) as mock_iap:
            send_and_print.action_send_and_print()
            self.env['account.move.send']._generate_and_send_invoices(invoices, from_cron=True)
            self.assertEqual(mock_iap.call_count, 2)

        # First invoice should have the pajakio fields set while second one should have error
        self.assertEqual(invoices[0].l10n_id_coretax_document.l10n_id_pajakio_transaction_id, 'TRX-12345')
        self.assertEqual(invoices[0].l10n_id_coretax_document.l10n_id_pajakio_status, 'approved')
        self.assertEqual(invoices[0].l10n_id_coretax_document.l10n_id_pajakio_invoice_number, 'INV-001-DJP')

        self.assertFalse(invoices[1].l10n_id_coretax_document.l10n_id_pajakio_transaction_id)
        self.assertFalse(invoices[1].l10n_id_coretax_document.l10n_id_pajakio_status)
        self.assertTrue(any('Input contains invalid NITKU format' in msg.body for msg in invoices[1].message_ids))

    def test_create_invoices_all_fail(self):
        """ Test when all invoices fail, it should raise errors in each invoice as a message"""

        invoices = self.env['account.move']
        for i in range(2):
            invoices |= self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)

        send_and_print = self._create_account_move_send_wizard_multi(invoices)
        mock_response = {
            'data': {
                invoices[0].name: {
                    'error': 'Input contains invalid NITKU format',
                    'transactionId': None,
                },
                invoices[1].name: {
                    'error': 'Input contains invalid NPWP format',
                    'transactionId': None,
                },
            },
        }

        with patch(IAP_PROXY_METHOD, return_value=mock_response) as mock_iap:
            send_and_print.action_send_and_print()
            self.env['account.move.send']._generate_and_send_invoices(invoices, from_cron=True)
            self.assertEqual(mock_iap.call_count, 1)  # only the batched create_invoices call, nothing succeeded to poll a status for

        self.assertFalse(invoices[0].l10n_id_coretax_document.l10n_id_pajakio_transaction_id)
        self.assertFalse(invoices[0].l10n_id_coretax_document.l10n_id_pajakio_status)
        self.assertTrue(any('Input contains invalid NITKU format' in msg.body for msg in invoices[0].message_ids))

        self.assertFalse(invoices[1].l10n_id_coretax_document.l10n_id_pajakio_transaction_id)
        self.assertFalse(invoices[1].l10n_id_coretax_document.l10n_id_pajakio_status)
        self.assertTrue(any('Input contains invalid NPWP format' in msg.body for msg in invoices[1].message_ids))

    def test_create_invoices_all_fail_non_api(self):
        """ Test when create invoices fail but nothing related to the API (e.g. connection timeout, network error),
        error message should be posted on each invoice and no pajakio fields should be set"""

        invoices = self.env['account.move']
        for i in range(2):
            invoices |= self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)

        send_and_print = self._create_account_move_send_wizard_multi(invoices)
        mock_response = {
            'error': 'Connection timeout',
            'code': 'create_invoices_failed',
        }

        with patch(IAP_PROXY_METHOD, return_value=mock_response) as mock_iap:
            send_and_print.action_send_and_print()
            self.env['account.move.send']._generate_and_send_invoices(invoices, from_cron=True)
            self.assertEqual(mock_iap.call_count, 1)  # only the batched create_invoices call, it failed outright so nothing to poll a status for

        for invoice in invoices:
            self.assertFalse(invoice.l10n_id_coretax_document.l10n_id_pajakio_transaction_id)
            self.assertFalse(invoice.l10n_id_coretax_document.l10n_id_pajakio_status)
            self.assertTrue(any('Connection timeout' in msg.body for msg in invoice.message_ids))

    # invoice update status

    def test_pajakio_update_status_approved(self):
        """Test that update_status sets approved status with invoice number and URL."""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        document = self._create_pajakio_document(invoice)
        document.l10n_id_pajakio_transaction_id = 'TRX-12345'

        mock_response = {
            'data': {
                'TRX-12345': {
                    'status': 'APPROVAL_SUKSES',
                    'data': {
                        'nofa': 'INV-001-DJP',
                        'urlPdf': 'testurlpdf.com',
                        'jenisFaktur': 'NORMAL',
                    },
                },
            },
        }
        with patch(IAP_PROXY_METHOD, return_value=mock_response):
            result = document._l10n_id_pajakio_update_status()
            self.assertFalse(result)
            self.assertEqual(document.l10n_id_pajakio_status, 'approved')
            self.assertEqual(document.l10n_id_pajakio_invoice_number, 'INV-001-DJP')
            self.assertEqual(document.l10n_id_pajakio_transaction_url, 'testurlpdf.com')

    def test_pajakio_update_status_waiting(self):
        """Test that status is updated to waiting when getting a 'MENUNGGU_VERIFIKASI_DJP' status from Pajak.io."""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        document = self._create_pajakio_document(invoice)
        document.l10n_id_pajakio_transaction_id = 'TRX-12345'

        mock_response = {
            'data': {
                'TRX-12345': {
                    'status': 'MENUNGGU_VERIFIKASI_DJP',
                    'data': {'jenisFaktur': 'NORMAL'},
                },
            },
        }
        with patch(IAP_PROXY_METHOD, return_value=mock_response):
            document._l10n_id_pajakio_update_status()
            self.assertEqual(document.l10n_id_pajakio_status, 'waiting')

    def test_pajakio_update_status_rejected(self):
        """Test that when status is updated with rejection, it should set the status to 'rejected' and record the reject reason."""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        document = self._create_pajakio_document(invoice)
        document.l10n_id_pajakio_transaction_id = 'TRX-12345'

        mock_response = {
            'data': {
                'TRX-12345': {
                    'status': 'DITOLAK',
                    'data': {
                        'alasan': 'Invalid NPWP format',
                        'jenisFaktur': 'NORMAL',
                    },
                },
            },
        }
        with patch(IAP_PROXY_METHOD, return_value=mock_response):
            document._l10n_id_pajakio_update_status()
            self.assertEqual(document.l10n_id_pajakio_status, 'rejected')
            self.assertEqual(document.l10n_id_pajakio_reject_reason, 'Invalid NPWP format')

    def test_pajakio_update_status_cancelled(self):
        """Test that update_status sets cancel status when jenisFaktur is BATAL."""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        document = self._create_pajakio_document(invoice)
        document.l10n_id_pajakio_transaction_id = 'TRX-12345'

        mock_response = {
            'data': {
                'TRX-12345': {
                    'status': 'APPROVAL_SUKSES',
                    'data': {'jenisFaktur': 'BATAL'},
                },
            },
        }
        with patch(IAP_PROXY_METHOD, return_value=mock_response):
            document._l10n_id_pajakio_update_status()
            self.assertEqual(document.l10n_id_pajakio_status, 'cancel')

    def test_cron_update_waiting_status(self):
        """Cron only refreshes documents still 'draft' or 'waiting', with one IAP call per transaction."""
        invoice_draft = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        document_draft = self._create_pajakio_document(invoice_draft)
        document_draft.l10n_id_pajakio_transaction_id = 'TRX-DRAFT'
        document_draft.l10n_id_pajakio_status = 'draft'

        invoice_waiting = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        document_waiting = self._create_pajakio_document(invoice_waiting)
        document_waiting.l10n_id_pajakio_transaction_id = 'TRX-WAITING'
        document_waiting.l10n_id_pajakio_status = 'waiting'

        invoice_approved = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        document_approved = self._create_pajakio_document(invoice_approved)
        document_approved.l10n_id_pajakio_transaction_id = 'TRX-APPROVED'
        document_approved.l10n_id_pajakio_status = 'approved'

        mock_response = {
            'data': {
                'TRX-DRAFT': {
                    'status': 'MENUNGGU_VERIFIKASI_DJP',
                    'data': {'jenisFaktur': 'NORMAL'},
                },
                'TRX-WAITING': {
                    'status': 'APPROVAL_SUKSES',
                    'data': {'nofa': 'INV-001-DJP', 'urlPdf': 'testurlpdf.com', 'jenisFaktur': 'NORMAL'},
                },
            },
        }
        with patch(IAP_PROXY_METHOD, return_value=mock_response) as mock_iap, self.enter_registry_test_mode():
            self.env.ref('l10n_id_pajakio.ir_cron_l10n_id_pajakio_update_status').method_direct_trigger()
            self.assertEqual(mock_iap.call_count, 2, "one IAP call per draft/waiting document")

        self.assertEqual(document_draft.l10n_id_pajakio_status, 'waiting')
        self.assertEqual(document_waiting.l10n_id_pajakio_status, 'approved')
        self.assertEqual(document_approved.l10n_id_pajakio_status, 'approved')

    def test_pajakio_rejected_invoice_can_be_resent(self):
        """Test that a rejected invoice is eligible for resending via pajak.io EDI."""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True)
        self._create_pajakio_document(invoice).l10n_id_pajakio_status = 'rejected'
        wizard = self.create_send_and_print(invoice)
        self.assertIn('id_pajakio', wizard.extra_edis)

    # Cancel flow

    def test_pajakio_button_request_cancel_opens_wizard_when_approved(self):
        """Test that a wizard is returned upon calling the button_request_cancel method instead of the standrad cancel request process"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        self._create_pajakio_document(invoice).l10n_id_pajakio_status = 'approved'

        action = invoice.button_request_cancel()
        self.assertEqual(action['res_model'], 'l10n_id_pajakio.invoice.cancel')
        self.assertEqual(action['context']['default_invoice_id'], invoice.id)

    def test_pajakio_reset_to_draft_blocked_when_sent(self):
        """Test that an invoice already sent to Pajak.io (draft/waiting) can't be reset to draft, to avoid duplicates,
        nor be requested for cancellation until it gets a final status"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        document = self._create_pajakio_document(invoice)
        for status in ('draft', 'waiting'):
            document.l10n_id_pajakio_status = status
            invoice.invalidate_recordset(['need_cancel_request'])
            self.assertTrue(invoice.need_cancel_request)
            with self.assertRaisesRegex(UserError, "You need to request a cancellation instead"):
                invoice.button_draft()
            with self.assertRaisesRegex(UserError, "is still being processed by DJP"):
                invoice.button_request_cancel()
        self.assertEqual(invoice.state, 'posted')

    def test_pajakio_wizard_request_cancel_success(self):
        """Test the full flow of successful request cancel and the effects"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        document = self._create_pajakio_document(invoice)
        document.l10n_id_pajakio_status = 'approved'
        document.l10n_id_pajakio_transaction_id = 'TRX-12345'
        wizard = self.env['l10n_id_pajakio.invoice.cancel'].create({
            'invoice_id': invoice.id,
            'reason': 'Customer requested cancellation',
        })

        mock_response = {
            'data': {'TRX-12345': {'success': True}},
        }
        with patch(IAP_PROXY_METHOD, return_value=mock_response) as mock_iap:
            wizard.button_request_cancel()

        self.assertEqual(document.l10n_id_pajakio_cancel_reason, 'Customer requested cancellation')
        self.assertEqual(document.l10n_id_pajakio_status, 'cancel')
        self.assertEqual(invoice.state, 'cancel')
        self.assertEqual(mock_iap.call_count, 1)

    def test_pajakio_wizard_request_cancel_requires_reason(self):
        """Test that if reason is not given or blank during cancellation request, error is raised"""
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1000], post=True, taxes=self.tax_sale_a)
        wizard = self.env['l10n_id_pajakio.invoice.cancel'].create({
            'invoice_id': invoice.id,
            'reason': '   ',
        })

        with self.assertRaisesRegex(UserError, "You must provide a reason"):
            wizard.button_request_cancel()
