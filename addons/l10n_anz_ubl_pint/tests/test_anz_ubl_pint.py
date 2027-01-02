# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime

from freezegun import freeze_time

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tools import file_open
from odoo.tests import tagged


class TestAnzUBLPintCommon(AccountTestInvoicingCommon):

    _test_user_groups = (
        'account.group_account_manager',
        'base.group_partner_manager',
    )

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.fakenow = datetime(2024, 7, 15, 10, 00, 00)
        cls.startClassPatcher(freeze_time(cls.fakenow))

    def _create_posted_invoice(self, partner, lines, move_type='out_invoice', **invoice_values):
        """ Create and post an invoice. 'lines' is a list of (taxes, price_unit), one per invoice line. """
        return self._create_invoice(
            move_type=move_type,
            partner_id=partner,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=price_unit,
                    tax_ids=taxes,
                )
                for taxes, price_unit in lines
            ],
            post=True,
            **invoice_values,
        )


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestAnzUBLPint(TestAnzUBLPintCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('au')
    def setUpClass(cls):
        super().setUpClass()

        cls.other_currency = cls.setup_other_currency('NZD')

        # TIN number is required
        cls.company_data['company'].write({
            'vat': '11225459588',
            'l10n_au_is_gst_registered': True,
            'street': 'Henry Lawson Drive',
            'zip': '2850',
            'city': 'Home Rule',
            'state_id': cls.env.ref('base.state_au_8').id,
            'phone': '+61 412 345 678',
        })
        cls.env['res.partner.bank'].create({
            'partner_id': cls.company_data['company'].partner_id.id,
            'account_number': '324875423',
            'clearing_number': '205-536',  # BSB
            'holder_name': 'ABC Ltd.',
            'allow_out_payment': True,
        })
        cls.partner_a.write({
            'vat': '49098576',
            'additional_identifiers': {'NZ_EN': '9429047488083'},
            'street': 'Victoria Street',
            'zip': '3247',
            'city': 'Hamilton',
            'state_id': cls.env.ref('base.state_nz_wtc').id,
            'country_id': cls.env.ref('base.nz').id,
            'phone': '+64 21 123 4567',
        })
        cls.partner_au = cls.env['res.partner'].create({
            'name': 'partner_au',
            'vat': '83914571673',
            'street': 'George Street',
            'zip': '2000',
            'city': 'Sydney',
            'country_id': cls.env.ref('base.au').id,
        })

        ChartTemplate = cls.env['account.chart.template']
        cls.tax_gst_10 = ChartTemplate.ref('au_tax_sale_10')
        cls.tax_export = ChartTemplate.ref('au_tax_sale_0')
        cls.tax_wet = ChartTemplate.ref('au_tax_sale_wet')
        cls.tax_lct = ChartTemplate.ref('au_tax_sale_lct')

    def test_invoice(self):
        """ The whole document: the XML we send, its references, and the import of such a file. """
        invoice = self.init_invoice('out_invoice', currency=self.other_currency, products=self.product_a)
        invoice.action_post()

        actual_xml, errors = self.env['account.edi.xml.pint_anz']._export_invoice(invoice)
        self.assertFalse(errors)

        with file_open('l10n_anz_ubl_pint/tests/expected_xmls/invoice.xml', 'rb') as f:
            expected_xml = f.read()

        self.assertXmlTreeEqual(
            self.get_xml_tree_from_string(actual_xml),
            self.get_xml_tree_from_string(expected_xml),
        )

        # The customer reference is the buyer's purchase order number, or NA when empty. Our own reference for
        # the customer is never sent as buyer reference.
        self.partner_a.ref = 'OUR-INTERNAL-REF'
        for move_type, ref, expected_order_reference in (
            ('out_invoice', 'PO-1234', 'PO-1234'),
            ('out_refund', 'PO-1234', 'PO-1234'),
            ('out_refund', False, 'NA'),
        ):
            with self.subTest(move_type=move_type, ref=ref):
                invoice = self._create_posted_invoice(self.partner_a, [(self.tax_gst_10, None)], move_type=move_type, ref=ref)

                xml_content, errors = self.env['account.edi.xml.pint_anz']._export_invoice(invoice)
                self.assertFalse(errors)
                tree = self.get_xml_tree_from_string(xml_content)
                self.assertEqual(tree.findtext('{*}OrderReference/{*}ID'), expected_order_reference)
                self.assertIsNone(tree.find('{*}BuyerReference'))

        # Import the expected file back. A suffix added to our format id is still recognised as A-NZ PINT.
        for customization_id in (
            b'urn:peppol:pint:billing-1@aunz-1',
            b'urn:peppol:pint:billing-1@aunz-1#conformant#urn:example:extension',
        ):
            with self.subTest(customization_id=customization_id):
                xml_attachment = self.env['ir.attachment'].create({
                    'mimetype': 'application/xml',
                    'name': 'test_invoice.xml',
                    'raw': expected_xml.replace(b'urn:peppol:pint:billing-1@aunz-1<', customization_id + b'<'),
                })

                imported_invoice = self.env['account.move'] \
                    .with_context(default_move_type='out_invoice') \
                    ._create_records_from_attachments(xml_attachment)

                self.assertRecordValues(imported_invoice, [{
                    'move_type': 'out_invoice',
                    'currency_id': self.other_currency.id,
                    'amount_untaxed': 2000.0,
                    'amount_tax': 200.0,
                    'amount_total': 2200.0,
                }])
                self.assertEqual(imported_invoice.invoice_date.strftime("%Y-%m-%d"), "2019-01-01")

    def test_invoice_taxes(self):
        """ How each tax is sent. A line carries only GST, so:
        - WET (GST is charged on it) is a charge on its line;
        - LCT (GST is not charged on it) is a separate line, exempt (E) at 0%;
        - an export (G) has no European exemption reason, only the one written on the tax.
        A seller not registered for GST sends everything as O, without tax number.
        """
        tax_export_with_reason = self.tax_export.copy({'name': 'Export', 'ubl_cii_tax_exemption_reason': 'Export of goods'})
        invoice = self._create_posted_invoice(self.partner_a, [
            (self.tax_wet + self.tax_gst_10, 1000.0),
            (self.tax_gst_10 + self.tax_lct, 100000.0),
            (tax_export_with_reason, 500.0),
        ])

        xml_content, errors = self.env['account.edi.xml.pint_anz']._export_invoice(invoice)
        self.assertFalse(errors)
        tree = self.get_xml_tree_from_string(xml_content)
        wine_line, car_line, export_line, lct_line = tree.findall('{*}InvoiceLine')

        # WET = 1000 * 29%, then GST on 1290.
        self.assertEqual(wine_line.findtext('{*}AllowanceCharge/{*}ChargeIndicator'), 'true')
        self.assertEqual(wine_line.findtext('{*}AllowanceCharge/{*}AllowanceChargeReasonCode'), 'ZZZ')
        self.assertEqual(wine_line.findtext('{*}AllowanceCharge/{*}AllowanceChargeReason'), 'WET')
        self.assertEqual(wine_line.findtext('{*}AllowanceCharge/{*}Amount'), '290.00')
        self.assertEqual(wine_line.findtext('{*}LineExtensionAmount'), '1290.00')
        self.assertEqual(wine_line.findtext('{*}Item/{*}ClassifiedTaxCategory/{*}ID'), 'S')

        self.assertEqual(car_line.findtext('{*}LineExtensionAmount'), '100000.00')
        self.assertEqual(car_line.findtext('{*}Item/{*}ClassifiedTaxCategory/{*}ID'), 'S')
        self.assertIsNone(car_line.find('{*}Note'))

        # LCT = (100000 * 1.1 - 80809) * 0.3
        self.assertEqual(lct_line.findtext('{*}Note'), 'LCT')
        self.assertEqual(lct_line.findtext('{*}LineExtensionAmount'), '8757.30')
        self.assertEqual(lct_line.findtext('{*}Item/{*}ClassifiedTaxCategory/{*}ID'), 'E')
        self.assertEqual(lct_line.findtext('{*}Item/{*}ClassifiedTaxCategory/{*}Percent'), '0.0')
        self.assertEqual(lct_line.findtext('{*}Item/{*}ClassifiedTaxCategory/{*}TaxScheme/{*}ID'), 'GST')
        classification_code = lct_line.find('{*}Item/{*}CommodityClassification/{*}ItemClassificationCode')
        self.assertEqual((classification_code.text, classification_code.get('listID')), ('LCT', 'ZZZ'))

        self.assertEqual(export_line.findtext('{*}Item/{*}ClassifiedTaxCategory/{*}ID'), 'G')

        # Tax summary: one entry per category, GST computed on the wine with its WET.
        tax_summary = {
            subtotal.findtext('{*}TaxCategory/{*}ID'): (
                subtotal.findtext('{*}TaxableAmount'),
                subtotal.findtext('{*}TaxAmount'),
                subtotal.findtext('{*}TaxCategory/{*}TaxExemptionReason'),
            )
            for subtotal in tree.findall('{*}TaxTotal/{*}TaxSubtotal')
        }
        self.assertEqual(tax_summary, {
            'S': ('101290.00', '10129.00', None),
            'E': ('8757.30', '0.00', 'Exempt from tax'),
            'G': ('500.00', '0.00', 'Export of goods'),
        })
        self.assertIsNone(tree.find('.//{*}TaxExemptionReasonCode'))
        self.assertEqual(tree.findtext('{*}LegalMonetaryTotal/{*}PayableAmount'), '120676.30')

        # Seller not registered for GST: O everywhere (no rate, no European reason), and its ABN is only sent as
        # company number.
        self.company_data['company'].l10n_au_is_gst_registered = False
        tax_free = self.tax_gst_10.copy({'name': 'GST Free', 'amount': 0.0, 'ubl_cii_tax_category_code': 'E'})
        invoice = self._create_posted_invoice(self.partner_a, [
            (tax_free, 1000.0),
            (self.tax_export, 500.0),
        ])

        xml_content, errors = self.env['account.edi.xml.pint_anz']._export_invoice(invoice)
        self.assertFalse(errors)
        tree = self.get_xml_tree_from_string(xml_content)
        supplier = tree.find('{*}AccountingSupplierParty/{*}Party')
        self.assertIsNone(supplier.find('{*}PartyTaxScheme'))
        self.assertEqual(supplier.findtext('{*}PartyLegalEntity/{*}CompanyID'), '11225459588')
        tax_categories = tree.findall('.//{*}TaxSubtotal/{*}TaxCategory')
        self.assertEqual([category.findtext('{*}ID') for category in tax_categories], ['O'])
        self.assertFalse([category for category in tax_categories if category.find('{*}Percent') is not None])
        self.assertIsNone(tree.find('.//{*}TaxExemptionReasonCode'))
        self.assertNotIn('Export outside the EU', [node.text for node in tree.findall('.//{*}TaxExemptionReason')])

    def test_invoice_legal_identifier(self):
        """ The company number is the ABN or the NZBN, taken from the partner's identifiers or its Peppol
        address. Without one, the sending is blocked.
        """
        country_au = self.env.ref('base.au')
        country_nz = self.env.ref('base.nz')
        Partner = self.env['res.partner']
        partner_au_acn = Partner.create({'name': 'partner_au_acn', 'country_id': country_au.id})
        partner_au_acn._set_additional_identifier('AU_ACN', '004085616')  # gives the ABN 53004085616
        partner_nz_peppol = Partner.create({
            'name': 'partner_nz_peppol',
            'country_id': country_nz.id,
            'routing_identifier_override': '0088:9429041564486',
        })
        partner_au_empty = Partner.create({'name': 'partner_au_empty', 'country_id': country_au.id})
        partner_nz_empty = Partner.create({'name': 'partner_nz_empty', 'country_id': country_nz.id})

        for partner, expected_identifier in (
            (partner_au_acn, ('53004085616', '0151')),
            (partner_nz_peppol, ('9429041564486', '0088')),
        ):
            with self.subTest(partner=partner.name):
                invoice = self._create_posted_invoice(partner, [(self.tax_gst_10, None)])

                xml_content, errors = self.env['account.edi.xml.pint_anz']._export_invoice(invoice)
                self.assertFalse(errors)
                tree = self.get_xml_tree_from_string(xml_content)
                company_id = tree.find('{*}AccountingCustomerParty/{*}Party/{*}PartyLegalEntity/{*}CompanyID')
                self.assertEqual((company_id.text, company_id.get('schemeID')), expected_identifier)

        for partner, expected_error in (
            (partner_au_empty, "The ABN of partner_au_empty is missing. Set it as its Tax ID."),
            (partner_nz_empty, "The NZBN of partner_nz_empty is missing. Set it in its identifiers."),
        ):
            with self.subTest(partner=partner.name):
                invoice = self._create_posted_invoice(partner, [(self.tax_gst_10, None)])

                _xml_content, errors = self.env['account.edi.xml.pint_anz']._export_invoice(invoice)
                self.assertIn(expected_error, errors)


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestAnzUBLPintNZ(TestAnzUBLPintCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('nz')
    def setUpClass(cls):
        super().setUpClass()

        cls.company_data['company'].write({
            'vat': '49098576',
            'additional_identifiers': {'NZ_EN': '9429047488083'},
            'street': 'Victoria Street',
            'zip': '3247',
            'city': 'Hamilton',
            'country_id': cls.env.ref('base.nz').id,
        })
        cls.env['res.partner.bank'].create({
            'partner_id': cls.company_data['company'].partner_id.id,
            'account_number': '0205000632487000',
            'allow_out_payment': True,
        })
        cls.partner_a.write({
            'vat': '83914571673',
            'street': 'George Street',
            'zip': '2000',
            'city': 'Sydney',
            'country_id': cls.env.ref('base.au').id,
        })
        cls.tax_gst_15 = cls.env['account.chart.template'].ref('nz_tax_sale_15')

    def test_invoice_nz_supplier(self):
        """ A NZ seller is registered for GST when it has a GST number: there is no checkbox in New Zealand. """
        invoice = self._create_posted_invoice(self.partner_a, [(self.tax_gst_15, None)])

        xml_content, errors = self.env['account.edi.xml.pint_anz']._export_invoice(invoice)
        self.assertFalse(errors)
        tree = self.get_xml_tree_from_string(xml_content)
        supplier = tree.find('{*}AccountingSupplierParty/{*}Party')
        self.assertEqual(supplier.findtext('{*}PartyTaxScheme/{*}CompanyID'), '049098576')
        company_id = supplier.find('{*}PartyLegalEntity/{*}CompanyID')
        self.assertEqual((company_id.text, company_id.get('schemeID')), ('9429047488083', '0088'))
        self.assertEqual([node.text for node in tree.findall('.//{*}TaxSubtotal/{*}TaxCategory/{*}ID')], ['S'])
        self.assertEqual(tree.findtext('{*}TaxTotal/{*}TaxSubtotal/{*}TaxAmount'), '150.00')

        # The NZ account number already holds the bank and branch: no branch is sent.
        bank_account = tree.find('{*}PaymentMeans/{*}PayeeFinancialAccount')
        self.assertEqual(bank_account.findtext('{*}ID'), '0205000632487000')
        self.assertEqual(bank_account.findtext('{*}Name'), self.company_data['company'].name)
        self.assertIsNone(bank_account.find('{*}FinancialInstitutionBranch'))

        # Without GST number: category O, no tax number, the NZBN stays.
        self.company_data['company'].vat = False
        tax_free = self.tax_gst_15.copy({'name': 'Not GST', 'amount': 0.0})
        invoice = self._create_posted_invoice(self.partner_a, [(tax_free, None)])

        xml_content, errors = self.env['account.edi.xml.pint_anz']._export_invoice(invoice)
        self.assertFalse(errors)
        tree = self.get_xml_tree_from_string(xml_content)
        supplier = tree.find('{*}AccountingSupplierParty/{*}Party')
        self.assertIsNone(supplier.find('{*}PartyTaxScheme'))
        self.assertEqual(supplier.findtext('{*}PartyLegalEntity/{*}CompanyID'), '9429047488083')
        self.assertEqual([node.text for node in tree.findall('.//{*}TaxSubtotal/{*}TaxCategory/{*}ID')], ['O'])
