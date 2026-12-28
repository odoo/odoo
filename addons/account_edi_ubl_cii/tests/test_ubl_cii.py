# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64
from io import BytesIO
from lxml import etree
from zipfile import ZipFile
from odoo import fields, Command
from odoo.tests import HttpCase, tagged
from odoo.tools.safe_eval import datetime

from odoo.addons.account_edi_ubl_cii.tests.common import TestUblCiiCommon


@tagged('post_install', '-at_install')
class TestAccountEdiUblCii(TestUblCiiCommon, HttpCase):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_data_2 = cls.setup_other_company()

        cls.uom_units = cls.env.ref('uom.product_uom_unit')
        cls.uom_dozens = cls.env.ref('uom.product_uom_dozen')

        cls.displace_prdct = cls.env['product.product'].create({
            'name': 'Displacement',
            'uom_id': cls.uom_units.id,
            'standard_price': 90.0,
        })

        cls.place_prdct = cls.env['product.product'].create({
            'name': 'Placement',
            'uom_id': cls.uom_units.id,
            'standard_price': 80.0,
        })

        cls.namespaces = {
            'rsm': "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
            'ram': "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
            'udt': "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
            'qdt': "urn:un:unece:uncefact:data:standard:QualifiedDataType:100",
            'xsi': "http://www.w3.org/2001/XMLSchema-instance",
        }

        cls.ubl_namespaces = {
            'cbc': "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
            'cac': "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
        }

        cls.reverse_charge_tax = cls.company_data['default_tax_sale'].copy({
            'name': 'Reverse charge tax',
            'ubl_cii_tax_category_code': 'AE',
            'ubl_cii_tax_exemption_reason_code': 'VATEX-EU-AE'
        })
        cls.zero_rated_tax = cls.company_data['default_tax_sale'].copy({
            'name': 'Zero rated tax',
            'ubl_cii_tax_category_code': 'Z'
        })
        cls.prod_tax = cls.company_data['default_tax_sale'].copy({
            'name': 'Production tax',
            'ubl_cii_tax_category_code': 'M'
        })
        cls.free_export_tax = cls.company_data['default_tax_sale'].copy({
            'name': 'Free export tax',
            'ubl_cii_tax_category_code': 'G',
            'ubl_cii_tax_exemption_reason_code': 'VATEX-EU-132-1G'
        })

    def test_export_import_product(self):
        products = self.env['product.product'].create([{
            'name': 'XYZ',
            'default_code': '1234',
        }, {
            'name': 'XYZ',
            'default_code': '5678',
        }, {
            'name': 'XXX',
            'default_code': '1111',
            'barcode': '00001',
        }, {
            'name': 'YYY',
            'default_code': '1111',
            'barcode': '00002',
        }])
        line_vals = [
            {
                'product_id': self.place_prdct.id,
                'label': 'Placement',
                'product_uom_id': self.uom_units.id,
                'tax_ids': [self.company_data_2['default_tax_sale'].id]
            }, {
                'product_id': self.displace_prdct.id,
                'label': 'Displacement',
                'product_uom_id': False,
                'tax_ids': [self.company_data_2['default_tax_sale'].id]
            }, {
                'product_id': self.displace_prdct.id,
                'label': 'Displacement',
                'product_uom_id': self.uom_units.id,
                'tax_ids': [self.company_data_2['default_tax_sale'].id]
            }, {
                'product_id': self.displace_prdct.id,
                'label': 'Displacement',
                'product_uom_id': self.uom_dozens.id,
                'tax_ids': [self.company_data_2['default_tax_sale'].id]
            }, {
                'product_id': products[0].id,
                'label': '[1234] XYZ\nAwesome Product',
                'product_uom_id': self.uom_units.id,
                'tax_ids': [self.company_data_2['default_tax_sale'].id],
            }, {
                'product_id': products[1].id,
                'label': '[5678] XYZ',
                'product_uom_id': self.uom_units.id,
                'tax_ids': [self.company_data_2['default_tax_sale'].id],
            }, {
                'product_id': products[2].id,
                'label': '[1111] XXX',
                'product_uom_id': self.uom_units.id,
                'tax_ids': [self.company_data_2['default_tax_sale'].id],
            }, {
                'product_id': products[3].id,
                'label': '[1111] YYY',
                'product_uom_id': self.uom_units.id,
                'tax_ids': [self.company_data_2['default_tax_sale'].id],
            },
        ]
        company = self.company_data_2['company']
        company.country_id = self.env['res.country'].search([('code', '=', 'FR')])
        company.vat = 'FR23334175221'
        company.email = 'company@site.ext'
        company.phone = '+33499999999'
        company.zip = '78440'
        company.partner_id.bank_ids = [Command.create({
            'account_number': '999999',
            'partner_id': company.partner_id.id,
            'holder_name': 'The Chosen One',
            'allow_out_payment': True,
        })]

        company.partner_id.with_company(company).invoice_edi_format = 'facturx'
        if "predict_bill_product" in company._fields:
            company.predict_bill_product = True

        invoice = self.env['account.move'].create({
            'company_id': company.id,
            'partner_id': company.partner_id.id,
            'move_type': 'out_invoice',
            'journal_id': self.company_data_2['default_journal_sale'].id,
            'invoice_line_ids': [Command.create(vals) for vals in line_vals],
        })
        invoice.action_post()

        print_wiz = self.env['account.move.send.wizard'].create({
            'move_id': invoice.id,
            'sending_methods': ['manual'],
        })
        self.assertEqual(print_wiz.invoice_edi_format, 'facturx')
        print_wiz.action_send_and_print()

        attachment = invoice.ubl_cii_xml_id
        xml_tree = etree.fromstring(attachment.raw.content)

        # Testing the case where a product on the invoice has a UoM with a different category than the one in the DB
        wrong_uom_line = xml_tree.findall('./{*}SupplyChainTradeTransaction/{*}IncludedSupplyChainTradeLineItem')[1]
        wrong_uom_line.find('./{*}SpecifiedLineTradeDelivery/{*}BilledQuantity').attrib['unitCode'] = 'HUR'
        last_line_product = xml_tree.find('./{*}SupplyChainTradeTransaction/{*}IncludedSupplyChainTradeLineItem[8]/{*}SpecifiedTradeProduct')
        self.assertEqual(last_line_product.find('./{*}GlobalID').text, '00002')
        self.assertEqual(last_line_product.find('./{*}SellerAssignedID').text, '1111')
        self.assertEqual(last_line_product.find('./{*}Name').text, 'YYY')

        attachment.raw = etree.tostring(xml_tree)
        new_invoice = invoice.journal_id._create_document_from_attachment(attachment.ids)
        self.assertRecordValues(new_invoice.invoice_line_ids, line_vals)

    def _configure_seller_for_cii_export(self):
        """ Factur-X/ZUGFeRD/CII exports require a fully configured seller (VAT, phone, email,
        bank account with a sanitized account number) or the export raises validation errors. """
        company = self.env.company
        company.write({
            'country_id': self.env.ref('base.fr').id,
            'vat': 'FR23334175221',
            'phone': '+33499999999',
            'email': 'company@test.example',
        })
        # set explicitly instead of relying on the routing_scheme/routing_endpoint auto-compute from
        # vat + country_id, since its result depends on the order fields are written in `write()`
        company.partner_id.write({
            'routing_scheme': '9957',
            'routing_endpoint': 'FR23334175221',
        })
        company.partner_id.bank_ids = [Command.create({
            'account_number': '999999',
            'partner_id': company.partner_id.id,
            'allow_out_payment': True,
        })]
        return company

    def test_facturx_zugferd_no_duplicate_xml_attachment(self):
        """ Factur-X/ZUGFeRD embed the XML inside the PDF (hybrid invoice). The XML must not
        also be attached as a separate file, or some recipient systems detect two invoices. """
        company = self._configure_seller_for_cii_export()
        for edi_format in ('facturx', 'zugferd'):
            with self.subTest(edi_format=edi_format):
                self.partner_be.invoice_edi_format = edi_format
                invoice = self._create_invoice_one_line(
                    partner_id=self.partner_be,
                    price_unit=100.0,
                    tax_ids=self.company_data['default_tax_sale'],
                    partner_bank_id=company.partner_id.bank_ids[:1].id,
                    post=True,
                )

                wizard = self._create_account_move_send_wizard_single(invoice, sending_methods=['manual'])
                self.assertEqual(wizard.invoice_edi_format, edi_format)
                wizard.action_send_and_print()

                # no wkhtmltopdf in tests: the hook doesn't embed the XML, so put it in the PDF here
                xml_content = invoice.ubl_cii_xml_id.raw.content
                pdf_bytes = self._get_pdf_bytes(xml_content, filename='factur-x.xml')
                invoice.invoice_pdf_report_file = base64.b64encode(pdf_bytes).decode()

                # the XML was generated and embedded in the PDF...
                self.assertTrue(invoice.ubl_cii_xml_id)
                # ...but must not be listed as an extra attachment (it would duplicate the email attachment)
                extra_attachments = self.env['account.move.send']._get_invoice_extra_attachments(invoice)
                self.assertEqual(extra_attachments, invoice.invoice_pdf_report_id)
                self.assertNotIn(invoice.ubl_cii_xml_id, extra_attachments)

    def test_facturx_zugferd_keeps_xml_attachment_if_pdf_not_hybrid(self):
        """ The PDF is not regenerated when it already exists, so it can be a plain PDF without the
        XML inside. In that case the XML must still be sent as a separate attachment. """
        company = self._configure_seller_for_cii_export()
        self.partner_be.invoice_edi_format = 'zugferd'
        invoice = self._create_invoice_one_line(
            partner_id=self.partner_be,
            price_unit=100.0,
            tax_ids=self.company_data['default_tax_sale'],
            partner_bank_id=company.partner_id.bank_ids[:1].id,
            post=True,
        )
        # plain PDF generated before, without any XML embedded
        invoice.invoice_pdf_report_file = base64.b64encode(self._get_pdf_bytes()).decode()

        wizard = self._create_account_move_send_wizard_single(invoice, sending_methods=['manual'])
        wizard.action_send_and_print()

        self.assertTrue(invoice.ubl_cii_xml_id)
        extra_attachments = self.env['account.move.send']._get_invoice_extra_attachments(invoice)
        self.assertIn(invoice.ubl_cii_xml_id, extra_attachments)

    def test_ubl_bis3_keeps_xml_attachment(self):
        """ Unlike Factur-X/ZUGFeRD, Peppol UBL formats don't embed an identical XML in the PDF,
        so the standalone XML attachment must still be sent alongside the PDF. """
        company = self._configure_seller_for_cii_export()
        self.partner_be.invoice_edi_format = 'ubl_bis3'
        invoice = self._create_invoice_one_line(
            partner_id=self.partner_be,
            price_unit=100.0,
            name='test line',
            tax_ids=self.company_data['default_tax_sale'],
            partner_bank_id=company.partner_id.bank_ids[:1].id,
            post=True,
        )

        wizard = self._create_account_move_send_wizard_single(invoice, sending_methods=['manual'])
        wizard.action_send_and_print()

        extra_attachments = self.env['account.move.send']._get_invoice_extra_attachments(invoice)
        self.assertIn(invoice.ubl_cii_xml_id, extra_attachments)
        self.assertIn(invoice.invoice_pdf_report_id, extra_attachments)

    def test_get_invoice_extra_attachments_no_partner(self):
        """ `_get_invoice_extra_attachments` is called for any account.move opened in the chatter
        (see `_get_mail_thread_data_attachments`), not just from the Send & Print wizard, so it
        must not crash on a move without a `partner_id` (lik a plain journal entry). """
        move = self.env['account.move'].create({
            'move_type': 'entry',
            'journal_id': self.company_data['default_journal_misc'].id,
        })
        self.assertFalse(move.partner_id)
        extra_attachments = self.env['account.move.send']._get_invoice_extra_attachments(move)
        self.assertFalse(extra_attachments)

        # even if a ubl_cii_xml_file ends up set on a partner-less move, it must not crash either
        move.ubl_cii_xml_file = base64.b64encode(b"<test/>").decode()
        extra_attachments = self.env['account.move.send']._get_invoice_extra_attachments(move)
        self.assertIn(move.ubl_cii_xml_id, extra_attachments)

    def test_import_document_allowance_without_percentage(self):
        # A document-level allowance/charge may carry a base amount without a
        # percentage: the percentage is optional in EN16931. The actual amount
        # must then be used instead of defaulting to the whole base amount.
        tree = etree.fromstring(
            b'<Invoice xmlns="urn:x">'
            b'<AllowanceCharge>'
            b'<ChargeIndicator>false</ChargeIndicator>'
            b'<Amount>100</Amount>'
            b'<BaseAmount>1000</BaseAmount>'
            b'<AllowanceChargeReason>Global discount</AllowanceChargeReason>'
            b'</AllowanceCharge>'
            b'</Invoice>'
        )
        move = self.env['account.move'].create({'move_type': 'in_invoice'})
        vals, _logs = self.env['account.edi.xml.ubl_bis3']._import_document_allowance_charges(
            tree, move, 'purchase',
        )
        self.assertEqual(len(vals), 1)
        self.assertAlmostEqual(vals[0]['quantity'] * vals[0]['price_unit'], -100.0, places=2)

    def test_import_partner_peppol_fields(self):
        """ Check that the peppol fields are used to retrieve the partner when importing a Bis 3 xml. """
        invoice = self.env['account.move'].create({
            'partner_id': self.partner_be.id,
            'move_type': 'out_invoice',
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id})]
        })
        invoice.action_post()
        xml_attachment = self.env['ir.attachment'].create({
            'raw': self.env['account.edi.xml.ubl_bis3']._export_invoice(invoice)[0],
            'name': 'test_invoice.xml',
        })

        # There is a duplicated partner (with the same name and email)
        self.env['res.partner'].create({
            'name': "My Belgian Partner",
            'email': "mypartner@email.com",
        })
        # Change the fields of the partner, keep the peppol fields
        self.partner_be.update({
            'name': "Turlututu",
            'email': False,
            'vat': False,
        })
        # The partner should be retrieved based on the peppol fields
        imported_invoice = self._import_invoice_as_attachment_on(attachment=xml_attachment, journal=self.company_data["default_journal_sale"])
        self.assertEqual(imported_invoice.partner_id, self.partner_be)

    def test_import_partner_peppol_fields_2(self):
        """ Test that UBL files missing the <cac:Contact> wrapper still correctly map partner info """
        xml_content = b'''<?xml version="1.0" encoding="UTF-8"?>
            <Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2 http://docs.oasis-open.org/ubl/os-UBL-2.1/xsd/maindoc/UBL-Invoice-2.1.xsd">
                <cbc:UBLVersionID>2.1</cbc:UBLVersionID>
                <cbc:CustomizationID>urn:www.cenbii.eu:transaction:biitrns010:ver2.0:extended:urn:www.peppol.eu:bis:peppol4a:ver2.0</cbc:CustomizationID>
                <cbc:ProfileID>urn:www.cenbii.eu:profile:bii04:ver2.0</cbc:ProfileID>
                <cbc:ID>INV-1234</cbc:ID>
                <cbc:IssueDate>2023-01-01</cbc:IssueDate>
                <cac:AccountingCustomerParty>
                    <cac:Party>
                        <cac:PartyName>
                            <cbc:Name>My Test Partner</cbc:Name>
                        </cac:PartyName>
                    </cac:Party>
                </cac:AccountingCustomerParty>
                <cac:LegalMonetaryTotal>
                    <cbc:PayableAmount currencyID="USD">100.00</cbc:PayableAmount>
                </cac:LegalMonetaryTotal>
            </Invoice>
        '''

        xml_attachment = self.env['ir.attachment'].create({
            'mimetype': 'application/xml',
            'raw': xml_content,
            'name': 'test_invoice.xml',
        })
        partner = self.env['res.partner'].create({
            'name': "My Test Partner",
            'email': "test@example.com",
        })
        # The partner should be retrieved based on the peppol fields
        imported_invoice = self._import_invoice_as_attachment_on(attachment=xml_attachment, journal=self.company_data["default_journal_sale"])
        self.assertEqual(imported_invoice.partner_id, partner)

    def test_import_partner_retrieval_bank_account_number(self):
        """ On a vendor bill the payee (PayeeFinancialAccount) is the vendor, so its bank
        account number can be used to retrieve the partner when importing a non-BIS3 UBL XML.
        """
        vendor_company = self.company_data_2['company']
        vendor_partner = vendor_company.partner_id
        vendor_bank = self.env['res.partner.bank'].create({
            'account_number': 'BE43200112345678',
            'partner_id': vendor_partner.id,
            'allow_out_payment': True,
        })
        vendor_partner.write({
            'name': "Test Partner Bank Retrieval",
            'street': "42 Maze street",
            'city': "Berlin",
            'zip': "6534",
            'vat': 'BE0727720427',
            'country_id': self.env.ref('base.be').id,
        })

        # The vendor issues an invoice to us (self.env.company), with its own bank account as payee.
        vendor_invoice = self.env['account.move'].create({
            'company_id': vendor_company.id,
            'journal_id': self.company_data_2['default_journal_sale'].id,
            'partner_id': self.env.company.partner_id.id,
            'move_type': 'out_invoice',
            'partner_bank_id': vendor_bank.id,
            'invoice_line_ids': [Command.create({
                'name': "Test line",
                'quantity': 1,
                'price_unit': 100.0,
                'tax_ids': [Command.set(self.company_data_2['default_tax_sale'].ids)],
            })],
        })
        vendor_invoice.action_post()
        xml_content = self.env['account.edi.xml.ubl_21']._export_invoice(vendor_invoice)[0]

        # Change the vendor details so it can only be retrieved through the bank account
        vendor_partner.write({
            'name': "Different Partner",
            'vat': False,
            'email': False,
            'phone': False,
        })
        # The vendor should be matched through the bank account number and its VAT filled in from the XML
        xml_attachment = self.env['ir.attachment'].create({
            'raw': xml_content,
            'name': 'test_invoice.xml',
        })
        bill = self._import_invoice_as_attachment_on(attachment=xml_attachment, journal=self.company_data['default_journal_purchase'])
        self.assertEqual(bill.move_type, 'in_invoice')
        self.assertEqual(bill.partner_id, vendor_partner)
        self.assertEqual(bill.partner_id.vat, 'BE0727720427')

        # Change the VAT to trigger the VAT mismatch logic
        vendor_partner.vat = 'BE0403170701'
        # A new partner should be created
        xml_attachment = self.env['ir.attachment'].create({
            'raw': xml_content,
            'name': 'test_invoice.xml',
        })
        bill = self._import_invoice_as_attachment_on(attachment=xml_attachment, journal=self.company_data['default_journal_purchase'])
        self.assertNotEqual(bill.partner_id, vendor_partner)
        self.assertRecordValues(bill.partner_id, [{
            'name': "Test Partner Bank Retrieval",
            'street': "42 Maze street",
            'city': "Berlin",
            'zip': "6534",
            'vat': 'BE0727720427',
            'country_id': self.env.ref('base.be').id,
        }])

    def test_import_customer_invoice_payee_bank_not_used_for_partner(self):
        """ On a customer invoice the payee (PayeeFinancialAccount) is our own company.
        Its bank account must not be used to retrieve the customer, otherwise the company's
        own partner is set as the customer (and may get the customer's VAT written on it).
        """
        company = self.env.company
        company_bank = self.env['res.partner.bank'].create({
            'account_number': 'BE68539007547034',
            'partner_id': company.partner_id.id,
            'allow_out_payment': True,
        })
        company_vat_before = company.partner_id.vat

        # Customer without VAT / email / phone: only retrievable by name.
        self.partner_a.write({
            'name': "Customer Without VAT",
            'vat': False,
            'email': False,
            'phone': False,
        })
        invoice = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_invoice',
            'partner_bank_id': company_bank.id,
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id})],
        })
        invoice.action_post()
        xml_content = self.env['account.edi.xml.ubl_21']._export_invoice(invoice)[0]

        xml_attachment = self.env['ir.attachment'].create({
            'raw': xml_content,
            'name': 'test_invoice.xml',
        })
        imported_invoice = self._import_invoice_as_attachment_on(attachment=xml_attachment, journal=self.company_data['default_journal_sale'])
        self.assertEqual(imported_invoice.move_type, 'out_invoice')
        self.assertNotEqual(imported_invoice.partner_id, company.partner_id)
        self.assertEqual(imported_invoice.partner_id, self.partner_a)
        self.assertEqual(company.partner_id.vat, company_vat_before)
        # The company's bank account is still set as the recipient bank of the invoice
        self.assertEqual(imported_invoice.partner_bank_id, company_bank)

    def test_actual_delivery_date_in_cii_xml(self):

        invoice = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_invoice',
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id})],
            'delivery_date': "2024-12-31",
        })
        invoice.action_post()

        xml_attachment = self.env['ir.attachment'].create({
            'raw': self.env['account.edi.xml.cii']._export_invoice(invoice)[0],
            'name': 'test_invoice.xml',
        })
        xml_tree = etree.fromstring(xml_attachment.raw.content)
        actual_delivery_date = xml_tree.find('.//ram:ActualDeliverySupplyChainEvent/ram:OccurrenceDateTime/udt:DateTimeString', self.namespaces)
        self.assertEqual(actual_delivery_date.text, '20241231')

    def test_get_invoice_legal_documents_fallback(self):
        company = self.company_data['company']
        company.phone = '11111111111'
        company.email = 'test@test.odoo.com'
        german_partner = self.env['res.partner'].create({
            'name': 'German partner',
            'country_id': self.env.ref('base.de').id,
        })
        us_partner = self.env['res.partner'].create({
            'name': 'US partner',
            'country_id': self.env.ref('base.us').id,
        })
        belgian_partner = self.env['res.partner'].create({
            'name': 'Belgian partner',
            'country_id': self.env.ref('base.be').id,
        })
        invoice_de = self.init_invoice('out_invoice', partner=german_partner, amounts=[100], taxes=[self.tax_sale_a], post=True)
        invoice_be = self.init_invoice('out_invoice', partner=belgian_partner, amounts=[100], taxes=[self.tax_sale_a], post=True)
        invoice_us = self.init_invoice('out_invoice', partner=us_partner, amounts=[100], taxes=[self.tax_sale_a], post=True)
        res = [document for invoice in (invoice_de + invoice_be + invoice_us) for document in invoice._get_invoice_legal_documents('ubl', allow_fallback=True)]
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0].get('filename'), 'INV_2019_00001_zugferd.xml')
        self.assertEqual(res[1].get('filename'), 'INV_2019_00002_ubl_bis3.xml')
        invoice_be_failing = self.init_invoice('out_invoice', partner=belgian_partner, amounts=[100], post=True)
        legal_documents = invoice_be_failing._get_invoice_legal_documents('ubl', allow_fallback=True)
        self.assertEqual(len(legal_documents), 1)
        res_errors = legal_documents[0]
        self.assertIn("Each invoice line should have at least one tax.", res_errors.get('errors'))

    def test_billing_date_in_cii_xml(self):
        invoice = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_invoice',
            'invoice_date': "2024-12-01",
            'invoice_date_due': "2024-12-31",
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id})],
        })
        invoice.action_post()
        invoice.invoice_date_due = fields.Date.from_string('2024-12-31')

        xml_attachment = self.env['ir.attachment'].create({
            'raw': self.env['account.edi.xml.cii']._export_invoice(invoice)[0],
            'name': 'test_invoice.xml',
        })
        xml_tree = etree.fromstring(xml_attachment.raw.content)
        # The line has no dates: no invoicing period, the invoice date is exported as delivery date instead.
        self.assertIsNone(xml_tree.find('.//ram:ApplicableHeaderTradeSettlement/ram:BillingSpecifiedPeriod', self.namespaces))
        actual_delivery_date = xml_tree.find('.//ram:ActualDeliverySupplyChainEvent/ram:OccurrenceDateTime/udt:DateTimeString', self.namespaces)
        self.assertEqual(actual_delivery_date.text, '20241201')

    def test_export_import_billing_dates(self):
        self.ensure_installed('accountant')

        invoice = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_invoice',
            'invoice_date': "2024-12-01",
            'invoice_date_due': "2024-12-31",
            'invoice_line_ids': [
                Command.create({
                    'product_id': self.product_a.id,
                    'deferred_start_date': "2024-11-19",
                    'deferred_end_date': "2024-12-11",
                }),
                Command.create({
                    'product_id': self.product_a.id,
                    'deferred_end_date': "2024-12-26",
                }),
                Command.create({
                    'product_id': self.product_a.id,
                }),
                Command.create({
                    'product_id': self.product_a.id,
                    'deferred_start_date': "2024-11-29",
                    'deferred_end_date': "2024-12-15",
                }),
            ],
        })
        invoice.action_post()

        xml_attachment = self.env['ir.attachment'].create({
            'raw': self.env['account.edi.xml.cii']._export_invoice(invoice)[0],
            'name': 'test_invoice.xml',
        })
        xml_tree = etree.fromstring(xml_attachment.raw.content)

        line_start_dates = xml_tree.findall('.//ram:SpecifiedLineTradeSettlement/ram:BillingSpecifiedPeriod/ram:StartDateTime/udt:DateTimeString', self.namespaces)
        self.assertEqual([date.text for date in line_start_dates], ['20241119', '20241201', '20241129'])

        line_end_dates = xml_tree.findall('.//ram:SpecifiedLineTradeSettlement/ram:BillingSpecifiedPeriod/ram:EndDateTime/udt:DateTimeString', self.namespaces)
        self.assertEqual([value.text for value in line_end_dates], ['20241211', '20241226', '20241215'])

        # One line has no dates: no invoicing period in the header.
        self.assertIsNone(xml_tree.find('.//ram:ApplicableHeaderTradeSettlement/ram:BillingSpecifiedPeriod', self.namespaces))
        line_vals = [
            {
                'product_id': self.product_a.id,
                'deferred_start_date': datetime.date(2024, 11, 19),
                'deferred_end_date': datetime.date(2024, 12, 11),
            },
            {
                'product_id': self.product_a.id,
                'deferred_start_date': datetime.date(2024, 12, 1),
                'deferred_end_date': datetime.date(2024, 12, 26),
            },
            {
                'product_id': self.product_a.id,
                'deferred_start_date': False,
                'deferred_end_date': False,
            },
            {
                'product_id': self.product_a.id,
                'deferred_start_date': datetime.date(2024, 11, 29),
                'deferred_end_date': datetime.date(2024, 12, 15),
            },
        ]
        new_invoice = invoice.journal_id._create_document_from_attachment(xml_attachment.ids)
        self.assertRecordValues(new_invoice.invoice_line_ids, line_vals)

    def test_import_bill(self):
        self.env['res.partner.bank'].sudo().create({
            'account_number': 'Test account',
            'partner_id': self.company_data['company'].partner_id.id,
            'allow_out_payment': True,
        })
        partner = self.env['res.partner'].create({
            'name': "My Belgian Partner",
            'vat': "BE0477472701",
            'email': "mypartner@email.com",
        })
        invoice = self.env['account.move'].create({
            'partner_id': partner.id,
            'move_type': 'out_invoice',
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id})]
        })
        invoice.action_post()
        my_invoice_raw = self.env['account.edi.xml.ubl_bis3']._export_invoice(invoice)[0]
        my_invoice_root = etree.fromstring(my_invoice_raw)
        modifying_xpath = """<xpath expr="(//*[local-name()='LegalMonetaryTotal']/*[local-name()='TaxExclusiveAmount'])" position="replace">
        <TaxExclusiveAmount currencyID="EUR"><!--Some valid XML
comment-->1000.0</TaxExclusiveAmount></xpath>"""
        xml_attachment = self.env['ir.attachment'].create({
            'raw': etree.tostring(self.with_applied_xpath(my_invoice_root, modifying_xpath)),
            'name': 'test_invoice.xml',
        })
        imported_invoice = self._import_invoice_as_attachment_on(attachment=xml_attachment, journal=self.company_data["default_journal_purchase"])
        self.assertRecordValues(imported_invoice.invoice_line_ids, [{
            'amount_currency': 1000.00,
            'quantity': 1.0}])

    def test_importing_bill_shouldnt_set_current_company_bank_account(self):
        partner = self.env['res.partner'].create({
            'name': "My Belgian Partner",
        })
        invoice = self.env['account.move'].create({
            'partner_id': partner.id,
            'move_type': 'out_invoice',
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id})]
        })
        invoice.action_post()
        my_invoice_raw = self.env['account.edi.xml.ubl_bis3']._export_invoice(invoice)[0]
        my_invoice_root = etree.fromstring(my_invoice_raw)
        modifying_xpath = """
            <xpath expr="(//*[local-name()='PaymentMeans']/*[local-name()='PaymentID'])" position="after">
                <PayeeFinancialAccount><ID>Test account</ID></PayeeFinancialAccount>
            </xpath>"""
        xml_attachment = self.env['ir.attachment'].create({
            'raw': etree.tostring(self.with_applied_xpath(my_invoice_root, modifying_xpath)),
            'name': 'test_invoice.xml',
        })
        move = self.env['account.journal']\
            .with_context(default_journal_id=self.company_data['default_journal_sale'].id)\
            ._create_document_from_attachment(xml_attachment.id)
        self.assertTrue(any('add your own bank account manually' in message.body for message in move.message_ids))

    def test_export_zip_includes_ubl_xml(self):
        partner = self._create_partner_be(invoice_edi_format='ubl_bis3')
        self.company_data['company'].partner_id.write({
            'routing_identifier': '0230:C2584563200',
        })
        invoices = self.env['account.move'].create([
            {
                'partner_id': partner.id,
                'move_type': 'out_invoice',
                'invoice_line_ids': [
                    Command.create({
                        'product_id': self.product_a.id,
                        'quantity': qty,
                        'price_unit': price,
                    }),
                ],
            }
            for qty, price in [(1, 100), (2, 200), (3, 300)]
        ])
        invoices[:2].action_post()
        invoices[:2]._generate_and_send()
        self.assertEqual(len(invoices), 3, "Setup precondition")
        self.authenticate(self.env.user.login, self.env.user.login)
        url = f'/account/download_move_attachments/{",".join(map(str, invoices.ids))}'
        res = self.url_open(url)
        self.assertEqual(res.status_code, 200)
        with ZipFile(BytesIO(res.content)) as zip_file:
            files = zip_file.namelist()
            xml_files = [f for f in files if f.endswith('.xml')]
            pdf_files = [f for f in files if f.endswith('.pdf')]
            self.assertEqual(
                len(xml_files), len(invoices[:2]),
                "Each posted invoice with UBL XML must contribute its XML to the ZIP",
            )
            self.assertEqual(
                len(pdf_files), len(invoices[:2]),
                "Each posted invoice must contribute its PDF to the ZIP",
            )

    def test_partner_edi_format_detection(self):
        partners = self.env['res.partner'].create([{
            'name': 'Partner',
            'country_id': country_id,
            'invoice_edi_format': edi_format,
        } for edi_format, country_id in [
            ('ubl_bis3', self.env.ref('base.hu').id),
            (False, self.env.ref('base.hu').id),  # HU has no default format
            (False, self.env.ref('base.nl').id),  # NL should have 'nlcius' as suggested format
        ]])
        formats = [p.with_company(self.env.company)._get_ubl_cii_edi_format() for p in partners]
        self.assertListEqual(formats, ['ubl_bis3', False, 'nlcius'])

        invoice = self.env['account.move'].create({
            'partner_id': partners[0].id,
            'move_type': 'out_invoice',
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
                'price_unit': 100,
            })],
        })
        invoice.action_post()
        xml_content = invoice._get_invoice_legal_documents('ubl', allow_fallback=True)[0]
        xml_etree = self.get_xml_tree_from_string(xml_content['content'].decode()[39:])
        self.assertEqual(
            xml_etree.find('{*}CustomizationID').text,
            'urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0',
        )

    def test_payment_means_code_in_facturx_xml(self):
        partner_bank = self.env['res.partner.bank'].create({
                'account_number': 'BE15001559627230',
                'partner_id': self.partner_a.id,
                'bank_name': 'ING',
                'bank_bic': 'BBRUBEBB',
                'company_id': self.env.company.id,
                'allow_out_payment': True,
            })
        invoice = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_invoice',
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id})],
            'delivery_date': "2024-12-31",
            'partner_bank_id': partner_bank.id,
        })
        invoice.action_post()

        xml_attachment = self.env['ir.attachment'].create({
            'raw': self.env['account.edi.xml.cii']._export_invoice(invoice)[0],
            'name': 'test_invoice.xml',
        })
        xml_tree = etree.fromstring(xml_attachment.raw.content)
        code = xml_tree.find('.//ram:SpecifiedTradeSettlementPaymentMeans/ram:TypeCode', self.namespaces)
        self.assertEqual(code.text, '42')

        if self.env['ir.module.module']._get('account_sepa_direct_debit').state == 'installed':
            company = self.env.company
            company.sdd_creditor_identifier = 'BE30ZZZ300D000000042'
            company_bank_journal = self.company_data['default_journal_bank']
            company_bank_journal.bank_account_number = 'CH9300762011623852957'
            self.partner_a.country_id = self.env.ref('base.nl').id
            company_bank_journal.bank_account_id.allow_out_payment = True

            mandate = self.env['account.direct.debit.mandate'].create({  # noqa: OLS03001
                'mandate_type': 'sepa',
                'name': 'mandate ' + (self.partner_a.name or ''),
                'partner_bank_id': partner_bank.id,
                'one_off': True,
                'start_date': fields.Date.today(),
                'partner_id': self.partner_a.id,
                'company_id': company.id,
            })
            mandate.action_validate_mandate()
            invoice = self.env['account.move'].create({
                'partner_id': self.partner_a.id,
                'move_type': 'out_invoice',
                'invoice_line_ids': [Command.create({'product_id': self.product_a.id})],
                'delivery_date': "2024-12-31",
            })
            invoice.action_post()
            sdd_method_line = company_bank_journal.inbound_payment_method_line_ids.filtered(lambda l: l.code == 'sdd')
            sdd_method_line.payment_account_id = self.inbound_payment_method_line.payment_account_id
            self.env['account.payment.register'].with_context(active_model='account.move', active_ids=invoice.ids).create({
                'payment_date': invoice.invoice_date,
                'journal_id': company_bank_journal.id,
                'payment_method_line_id': sdd_method_line.id,
            })._create_payments()

            xml_attachment = self.env['ir.attachment'].create({
                'raw': self.env['account.edi.xml.cii']._export_invoice(invoice)[0],
                'name': 'test_invoice.xml',
            })
            xml_tree = etree.fromstring(xml_attachment.raw.content)
            code = xml_tree.find('.//ram:SpecifiedTradeSettlementPaymentMeans/ram:TypeCode', self.namespaces)
            self.assertEqual(code.text, '59')

    def test_tax_subtotal(self):
        ubl_taxes = (self.reverse_charge_tax + self.zero_rated_tax + self.prod_tax + self.free_export_tax)
        # test tax by tax then with multiple taxes
        tax_list = list(ubl_taxes) + [ubl_taxes]
        for taxes in tax_list:
            invoice = self.env["account.move"].create({
                "partner_id": self.partner_a.id,
                "move_type": "out_invoice",
                "invoice_line_ids": [Command.create({"name": "Test product", "price_unit": 100, "tax_ids": [Command.set(taxes.ids)]})],
            })
            invoice.action_post()
            xml = self.env['account.edi.xml.ubl_bis3']._export_invoice(invoice)[0]
            root = etree.fromstring(xml)
            for tax, node in zip(taxes, root.findall('.//{*}TaxTotal/{*}TaxSubtotal/{*}TaxCategory')):
                self.assertEqual(node.findtext('.//{*}ID') or False, tax.ubl_cii_tax_category_code)
                self.assertEqual(node.findtext('.//{*}TaxExemptionReasonCode') or False, tax.ubl_cii_tax_exemption_reason_code)

    def test_custom_tax_exemption_reason(self):
        taxes = self.company_data['default_tax_sale'].copy({
            'name': 'Custom Exemtion Reason Tax',
            'ubl_cii_tax_category_code': 'AE',
            'ubl_cii_tax_exemption_reason': 'Just because',
            'ubl_cii_tax_exemption_reason_code': 'VATEX-EU-AE',
        })
        invoice = self.env["account.move"].create({
            "partner_id": self.partner_a.id,
            "move_type": "out_invoice",
            "invoice_line_ids": [Command.create({"name": "Test product", "price_unit": 10, "tax_ids": [Command.set(taxes.ids)]})],
        })
        invoice.action_post()
        xml = self.env['account.edi.xml.ubl_bis3']._export_invoice(invoice)[0]
        root = etree.fromstring(xml)
        for tax, node in zip(taxes, root.findall('.//{*}TaxTotal/{*}TaxSubtotal/{*}TaxCategory')):
            self.assertEqual(node.findtext('.//{*}ID') or False, tax.ubl_cii_tax_category_code)
            self.assertEqual(node.findtext('.//{*}TaxExemptionReason') or False, tax.ubl_cii_tax_exemption_reason)
            self.assertEqual(node.findtext('.//{*}TaxExemptionReasonCode') or False, tax.ubl_cii_tax_exemption_reason_code)

    def test_oin_code(self):
        partner = self.partner_a
        partner.country_id = self.env.ref('base.nl').id
        partner.additional_identifiers = {'NL_OIN': '00000000001020304050'}
        partner.bank_ids = [Command.create({'account_number': "0123456789", 'allow_out_payment': True})]
        invoice = self.env['account.move'].create({
            'partner_id': partner.id,
            'move_type': 'out_invoice',
            'invoice_date': "2024-12-01",
            'invoice_date_due': "2024-12-31",
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id})],
        })

        invoice.partner_id.commercial_partner_id.invoice_edi_format = 'ubl_bis3'
        invoice.action_post()
        invoice.invoice_date_due = fields.Date.from_string('2024-12-31')
        builder = invoice.partner_id.commercial_partner_id._get_edi_builder('ubl_bis3')
        xml_content = builder._export_invoice(invoice)[0]
        xml_tree = etree.fromstring(xml_content)
        scheme_ID = xml_tree.find('.//cac:PartyLegalEntity/cbc:CompanyID[@schemeID]', self.ubl_namespaces)
        self.assertEqual(scheme_ID.attrib.get("schemeID"), "0190")

    def test_facturx_use_correct_vat(self):
        """Test that Factur-X uses the foreign VAT when available, else the company VAT."""
        germany = self.env.ref("base.de")

        self.company.vat = '931736581'
        self.partner_a.country_id = germany.id
        self.partner_a.invoice_edi_format = 'facturx'
        self.partner_b.country_id = self.company.country_id.id
        self.partner_b.invoice_edi_format = 'facturx'

        tax_group = self.env['account.tax.group'].create({
            'name': 'German Taxes',
            'company_id': self.company.id,
            'country_id': germany.id,
        })
        tax = self.env['account.tax'].create({
            'name': 'DE VAT 19%',
            'amount': 19,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
            'country_id': germany.id,
            'tax_group_id': tax_group.id,
        })

        fiscal_position = self.env['account.fiscal.position'].create({
            'name': 'German FP',
            'vat_required': True,
            'foreign_vat': 'DE123456788',
            'country_id': germany.id,
        })

        invoice_with_fp = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_invoice',
            'fiscal_position_id': fiscal_position.id,
            'invoice_date': fields.Date.from_string('2025-12-22'),
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
                'tax_ids': [Command.set(tax.ids)],
            })],
        })
        local_invoice = self.env['account.move'].create({
            'partner_id': self.partner_b.id,
            'move_type': 'out_invoice',
            'invoice_date': fields.Date.from_string('2025-12-22'),
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
            })],
        })
        invoice_with_fp.action_post()
        local_invoice.action_post()

        # Check XML for foreign VAT
        xml_bytes = self.env["account.edi.xml.cii"]._export_invoice(invoice_with_fp)[0]
        xml_tree = etree.fromstring(xml_bytes)
        node = xml_tree.xpath("//ram:ID[@schemeID='VA']", namespaces={
            "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
            "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
        })
        self.assertEqual(node[0].text, fiscal_position.foreign_vat, "Foreign Fiscal Position VAT")

        # Check XML for company VAT fallback
        xml_bytes = self.env["account.edi.xml.cii"]._export_invoice(local_invoice)[0]
        xml_tree = etree.fromstring(xml_bytes)
        node = xml_tree.xpath("//ram:ID[@schemeID='VA']", namespaces={
            "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
            "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
        })
        self.assertEqual(node[0].text, self.company.vat, "Company VAT fallback")

    def test_facturx_omits_schemeid_va_when_vat_is_slash(self):
        """Test that Factur-X never outputs '/' as a VAT id.

        '/' is the conventional value Odoo uses to mark a partner as not subject to VAT (as
        opposed to one who simply hasn't had a VAT number entered yet): it must never be emitted
        as a real VAT id, be it the seller's (the company's own VAT) or the buyer's. A VAT id
        without its ISO country-code prefix (e.g. 'DE', 'FR') would otherwise violate EN16931
        rule BR-CO-09.

        (The fiscal position's foreign VAT isn't tested here: base_vat's format validation
        already rejects '/' at creation, so that branch can never actually see it.)
        """
        namespaces = {
            "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
            "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
        }

        # Company VAT and buyer VAT are both '/' at once: 2 independent t-if conditions evaluated
        # on the same invoice, so one export already exercises both; a bug in either would
        # surface a VA tag on its side.
        self.company.vat = '/'
        self.partner_a.write({'invoice_edi_format': 'facturx', 'vat': '/'})
        invoice = self._create_invoice_one_line(price_unit=1)
        invoice.action_post()

        # The fix was applied to both the legacy QWeb template and the new dict-based builder:
        # exercise both so neither regresses on its own. set_param(key, False) would unlink the
        # parameter instead of storing it (see ir.config_parameter.set_param), silently falling
        # back to its own True default, hence the str() conversion.
        for use_new_dict_to_xml_helpers in (False, True):
            self.env['ir.config_parameter'].sudo().set_bool(
                'account_edi_ubl_cii.use_new_dict_to_xml_helpers', use_new_dict_to_xml_helpers)
            with self.subTest(use_new_dict_to_xml_helpers=use_new_dict_to_xml_helpers):
                xml_bytes = self.env["account.edi.xml.cii"]._export_invoice(invoice)[0]

                self.assertFalse(
                    etree.fromstring(xml_bytes).xpath("//ram:SellerTradeParty//ram:ID[@schemeID='VA']", namespaces=namespaces),
                    "'/' company / seller VAT must not be output as a VA tag",
                )
                self.assertFalse(
                    etree.fromstring(xml_bytes).xpath("//ram:BuyerTradeParty//ram:ID[@schemeID='VA']", namespaces=namespaces),
                    "'/' buyer VAT must not be output as a VA tag",
                )

    def test_facturx_line_without_product_has_name(self):
        """A line with no product_id (e.g. a sale order down payment invoice line) must still
        expose a ram:Name in the Factur-X/CII export, falling back to the line's free-text name,
        without also emitting a redundant ram:Description."""
        invoice = self.env["account.move"].create({
            "partner_id": self.partner_a.id,
            "move_type": "out_invoice",
            "invoice_line_ids": [Command.create({
                "name": "Down payment of 40.00%",
                "price_unit": 100.0,
            })],
        })
        invoice.action_post()

        xml_bytes = self.env["account.edi.xml.cii"]._export_invoice(invoice)[0]
        xml_tree = etree.fromstring(xml_bytes)
        name_node = xml_tree.find(".//ram:SpecifiedTradeProduct/ram:Name", self.namespaces)
        description_node = xml_tree.find(".//ram:SpecifiedTradeProduct/ram:Description", self.namespaces)
        self.assertIsNotNone(name_node, "ram:Name must be present even when the line has no product")
        self.assertEqual(name_node.text, "Down payment of 40.00%")
        self.assertIsNone(description_node)

    def test_bank_details_import(self):
        acc_number = '1234567890'
        partner_bank = self.env['res.partner.bank'].create({
            'active': False,
            'account_number': acc_number,
            'partner_id': self.partner_a.id
        })
        invoice = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'in_invoice',
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id})],
        })
        # will not raise sql constraint because the sql is not commited yet
        self.env['account.edi.common']._import_partner_bank(invoice, [acc_number])
        self.assertFalse(invoice.partner_bank_id)

        partner_bank.active = True
        self.env['account.edi.common']._import_partner_bank(invoice, [acc_number])
        self.assertEqual(invoice.partner_bank_id, partner_bank)

    def test_invoice_optional_fields(self):
        """Test that optional invoice and invoice lines custom fields added by the user are exported correctly"""
        model_id = self.env["ir.model"]._get_id("account.move")
        invoice_fields = [
            ("x_studio_peppol_tax_point_date", "date"),
            ("x_studio_peppol_contract_document_reference_id", "char"),
            ("x_studio_peppol_despatch_document_reference_id", "char"),
            ("x_studio_peppol_accounting_cost", "char"),
            ("x_studio_peppol_project_reference_id", "char"),
            ("x_studio_peppol_order_reference_id", "char"),
        ]

        self.env["ir.model.fields"].create([{
                "name": name,
                "model": "account.move",
                "model_id": model_id,
                "ttype": ttype,
                "state": "manual",
            }
            for name, ttype in invoice_fields
        ])

        model_id = self.env["ir.model"]._get_id("account.move.line")
        invoice_line_fields = [
            ("x_studio_peppol_order_line_reference_id", "char"),
            ("x_studio_peppol_buyers_item_id", "char"),
        ]

        self.env["ir.model.fields"].create([{
                "name": name,
                "model": "account.move.line",
                "model_id": model_id,
                "ttype": ttype,
                "state": "manual",
            }
            for name, ttype in invoice_line_fields
        ])

        invoice = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_invoice',
            'invoice_line_ids': [
                Command.create({
                    'product_id': self.product_a.id,
                    'x_studio_peppol_order_line_reference_id': "order_line1-1234",
                    'x_studio_peppol_buyers_item_id': "item1-1234",
                }),
                Command.create({
                    'product_id': self.product_a.id,
                    'x_studio_peppol_order_line_reference_id': "order_line2-1234",
                    'x_studio_peppol_buyers_item_id': "item2-1234",
                })
            ],
            'x_studio_peppol_tax_point_date': "2028-01-01",
            'x_studio_peppol_contract_document_reference_id': "contract-1234",
            'x_studio_peppol_despatch_document_reference_id': "despatch-1234",
            'x_studio_peppol_accounting_cost': "88.5",
            'x_studio_peppol_project_reference_id': "project-1234",
            'x_studio_peppol_order_reference_id': "order-1234",
        })

        invoice.action_post()

        xml_content = self.env['account.edi.xml.ubl_bis3']._export_invoice(invoice)[0]
        xml_tree = etree.fromstring(xml_content)

        tax_point_date = xml_tree.find('.//cbc:TaxPointDate', self.ubl_namespaces)
        self.assertEqual(tax_point_date.text, '2028-01-01')

        contract_document_reference_id = xml_tree.find('.//cac:ContractDocumentReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(contract_document_reference_id.text, 'contract-1234')

        despatch_document_reference_id = xml_tree.find('.//cac:DespatchDocumentReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(despatch_document_reference_id.text, 'despatch-1234')

        accounting_cost = xml_tree.find('.//cbc:AccountingCost', self.ubl_namespaces)
        self.assertEqual(accounting_cost.text, '88.5')

        project_reference_id = xml_tree.find('.//cac:ProjectReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(project_reference_id.text, 'project-1234')

        order_reference_id = xml_tree.find('.//cac:OrderReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(order_reference_id.text, 'order-1234')

        order_line_reference_id = xml_tree.findall('.//cac:InvoiceLine/cac:OrderLineReference/cbc:LineID', self.ubl_namespaces)
        self.assertEqual(order_line_reference_id[0].text, 'order_line1-1234')
        self.assertEqual(order_line_reference_id[1].text, 'order_line2-1234')

        buyers_item_id = xml_tree.findall('.//cac:InvoiceLine/cac:Item/cac:BuyersItemIdentification/cbc:ID', self.ubl_namespaces)
        self.assertEqual(buyers_item_id[0].text, 'item1-1234')
        self.assertEqual(buyers_item_id[1].text, 'item2-1234')

    def test_credit_note_optional_fields(self):
        """Test that optional credit note and credit note lines custom fields added by the user are exported correctly"""
        model_id = self.env["ir.model"]._get_id("account.move")

        credit_note_fields = [
            ("x_studio_peppol_tax_point_date", "date"),
            ("x_studio_peppol_contract_document_reference_id", "char"),
            ("x_studio_peppol_despatch_document_reference_id", "char"),
            ("x_studio_peppol_accounting_cost", "char"),
            ("x_studio_peppol_order_reference_id", "char"),
        ]

        self.env["ir.model.fields"].create([{
                "name": name,
                "model": "account.move",
                "model_id": model_id,
                "ttype": ttype,
                "state": "manual",
            }
            for name, ttype in credit_note_fields
        ])

        model_id = self.env["ir.model"]._get_id("account.move.line")
        credit_note_line_fields = [
            ("x_studio_peppol_order_line_reference_id", "char"),
            ("x_studio_peppol_buyers_item_id", "char"),
        ]

        self.env["ir.model.fields"].create([{
                "name": name,
                "model": "account.move.line",
                "model_id": model_id,
                "ttype": ttype,
                "state": "manual",
            }
            for name, ttype in credit_note_line_fields
        ])

        credit_note = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_refund',
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
                'x_studio_peppol_order_line_reference_id': "order_line1-1234",
                'x_studio_peppol_buyers_item_id': "item1-1234",
            }),
                Command.create({
                    'product_id': self.product_a.id,
                    'x_studio_peppol_order_line_reference_id': "order_line2-1234",
                    'x_studio_peppol_buyers_item_id': "item2-1234",
                })
            ],
            'x_studio_peppol_tax_point_date': "2028-01-01",
            'x_studio_peppol_contract_document_reference_id': "contract-1234",
            'x_studio_peppol_despatch_document_reference_id': "despatch-1234",
            'x_studio_peppol_accounting_cost': "88.5",
            'x_studio_peppol_order_reference_id': "order-1234",
        })

        credit_note.action_post()

        xml_content = self.env['account.edi.xml.ubl_bis3']._export_invoice(credit_note)[0]
        xml_tree = etree.fromstring(xml_content)

        tax_point_date = xml_tree.find('.//cbc:TaxPointDate', self.ubl_namespaces)
        self.assertEqual(tax_point_date.text, '2028-01-01')

        contract_document_reference_id = xml_tree.find('.//cac:ContractDocumentReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(contract_document_reference_id.text, 'contract-1234')

        despatch_document_reference_id = xml_tree.find('.//cac:DespatchDocumentReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(despatch_document_reference_id.text, 'despatch-1234')

        accounting_cost = xml_tree.find('.//cbc:AccountingCost', self.ubl_namespaces)
        self.assertEqual(accounting_cost.text, '88.5')

        order_reference_id = xml_tree.find('.//cac:OrderReference/cbc:ID', self.ubl_namespaces)
        self.assertEqual(order_reference_id.text, 'order-1234')

        order_line_reference_id = xml_tree.findall('.//cac:CreditNoteLine/cac:OrderLineReference/cbc:LineID', self.ubl_namespaces)
        self.assertEqual(order_line_reference_id[0].text, 'order_line1-1234')
        self.assertEqual(order_line_reference_id[1].text, 'order_line2-1234')

        buyers_item_id = xml_tree.findall('.//cac:CreditNoteLine/cac:Item/cac:BuyersItemIdentification/cbc:ID', self.ubl_namespaces)
        self.assertEqual(buyers_item_id[0].text, 'item1-1234')
        self.assertEqual(buyers_item_id[1].text, 'item2-1234')

    def test_payment_terms_immediate_in_cii_xml(self):
        self.partner_a.invoice_edi_format = 'facturx'
        invoice = self._create_invoice_one_line(
            product_id=self.product_a,
            partner_id=self.partner_a,
            invoice_date="2025-12-01",
            post=True,
        )

        xml_tree = etree.fromstring(self.env['account.edi.xml.cii']._export_invoice(invoice)[0])
        description = xml_tree.find('.//ram:SpecifiedTradePaymentTerms/ram:Description', self.namespaces)
        due_date = xml_tree.find('.//ram:SpecifiedTradePaymentTerms/ram:DueDateDateTime/udt:DateTimeString',
                                 self.namespaces)
        self.assertEqual(description.text, 'Immediate Payment')
        self.assertEqual(due_date.text, '20251201')

    def test_payment_terms_early_payment_discount_in_cii_xml(self):
        pay_terms = self.env['account.payment.term'].create({
            'name': '3% Before 15 Days',
            'note': 'Payment terms: 3% Before 15 Days',
            'early_discount': True,
            'discount_days': 15,
            'discount_percentage': 3.0,
            'early_pay_discount_computation': 'mixed',
            'line_ids': [Command.create({
                'value': 'percent',
                'value_amount': 100.0,
                'nb_days': 30,
            })],
        })
        partner = self.partner_a
        partner.invoice_edi_format = 'facturx'
        partner.property_payment_term_id = pay_terms.id
        partner.property_supplier_payment_term_id = pay_terms.id

        invoice = self._create_invoice_one_line(
            product_id=self.product_a,
            partner_id=self.partner_a,
            invoice_date="2025-12-01",
            post=True,
        )

        xml_tree = etree.fromstring(self.env['account.edi.xml.cii']._export_invoice(invoice)[0])
        description = xml_tree.find('.//ram:SpecifiedTradePaymentTerms/ram:Description', self.namespaces)
        due_date = xml_tree.find('.//ram:SpecifiedTradePaymentTerms/ram:DueDateDateTime/udt:DateTimeString',
                                 self.namespaces)
        days = xml_tree.find(
            './/ram:SpecifiedTradePaymentTerms/ram:ApplicableTradePaymentDiscountTerms/ram:BasisPeriodMeasure',
            self.namespaces)
        percent = xml_tree.find(
            './/ram:SpecifiedTradePaymentTerms/ram:ApplicableTradePaymentDiscountTerms/ram:CalculationPercent',
            self.namespaces)

        self.assertEqual(description.text, '3% Before 15 Days')
        self.assertEqual(due_date.text, '20251231')
        self.assertEqual(days.text, '15')
        self.assertEqual(percent.text, '3.0')

    def test_facturx_export_non_eu_supplier_to_eu_customer(self):
        """Test that a non-EU/EEA supplier (e.g. Switzerland) exporting goods to an EU customer
        is classified as 'G' / VATEX-EU-G (export outside the EU).
        """
        switzerland = self.env.ref("base.ch")
        germany = self.env.ref("base.de")

        company = self.env.company
        company.country_id = switzerland.id
        company.vat = 'CHE-123.456.788 MWST'

        self.partner_a.country_id = germany.id
        self.partner_a.invoice_edi_format = 'facturx'

        tax_0_export = self.env['account.tax'].create({
            'name': 'CH Export 0%',
            'amount': 0.0,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
        })

        invoice = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_invoice',
            'invoice_date': fields.Date.from_string('2025-12-22'),
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
                'tax_ids': [Command.set(tax_0_export.ids)],
            })],
        })
        invoice.action_post()

        xml_bytes = self.env["account.edi.xml.cii"]._export_invoice(invoice)[0]
        xml_tree = etree.fromstring(xml_bytes)

        category_code = xml_tree.find('.//ram:ApplicableTradeTax/ram:CategoryCode', self.namespaces)
        exemption_reason_code = xml_tree.find('.//ram:ApplicableTradeTax/ram:ExemptionReasonCode', self.namespaces)
        self.assertEqual(category_code.text, 'G')
        self.assertEqual(exemption_reason_code.text, 'VATEX-EU-G')

    def test_import_ubl_21_line_description(self):
        self.place_prdct.write({'default_code': 'PLC', 'description_purchase': "Purchase description"})
        line_template = '''
            <cac:InvoiceLine>
                <cbc:ID>{id}</cbc:ID>
                <cbc:InvoicedQuantity unitCode="C62">1</cbc:InvoicedQuantity>
                <cbc:LineExtensionAmount currencyID="USD">100.00</cbc:LineExtensionAmount>
                <cac:Item>
                    {description}
                    <cbc:Name>Placement</cbc:Name>
                    <cac:SellersItemIdentification>
                        <cbc:ID>PLC</cbc:ID>
                    </cac:SellersItemIdentification>
                    <cac:ClassifiedTaxCategory>
                        <cbc:ID>S</cbc:ID>
                        <cbc:Percent>17.3</cbc:Percent>
                        <cac:TaxScheme>
                            <cbc:ID>VAT</cbc:ID>
                        </cac:TaxScheme>
                    </cac:ClassifiedTaxCategory>
                </cac:Item>
                <cac:Price>
                    <cbc:PriceAmount currencyID="USD">100.00</cbc:PriceAmount>
                </cac:Price>
            </cac:InvoiceLine>
        '''
        lines = ''.join(
            line_template.format(id=index, description=description)
            for index, description in enumerate([
                '',
                '<cbc:Description>Custom description</cbc:Description>',
                '<cbc:Description>Placement\nExtra description</cbc:Description>',
            ], start=1)
        )
        xml_content = f'''<?xml version="1.0" encoding="UTF-8"?>
            <Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
                <cbc:UBLVersionID>2.1</cbc:UBLVersionID>
                <cbc:ID>INV-1234</cbc:ID>
                <cbc:IssueDate>2023-01-01</cbc:IssueDate>
                <cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode>
                <cbc:DocumentCurrencyCode>USD</cbc:DocumentCurrencyCode>
                <cac:AccountingSupplierParty>
                    <cac:Party>
                        <cac:PartyName>
                            <cbc:Name>My Test Partner</cbc:Name>
                        </cac:PartyName>
                    </cac:Party>
                </cac:AccountingSupplierParty>
                <cac:LegalMonetaryTotal>
                    <cbc:LineExtensionAmount currencyID="USD">300.00</cbc:LineExtensionAmount>
                    <cbc:PayableAmount currencyID="USD">300.00</cbc:PayableAmount>
                </cac:LegalMonetaryTotal>
                {lines}
            </Invoice>
        '''
        xml_attachment = self.env['ir.attachment'].create({
            'mimetype': 'application/xml',
            'raw': xml_content.encode(),
            'name': 'test_invoice.xml',
        })

        bill = self._import_invoice_as_attachment_on(attachment=xml_attachment)
        self.assertRecordValues(bill.invoice_line_ids, [
            {'product_id': self.place_prdct.id, 'name': "Purchase description", 'tax_ids': []},
            {'product_id': self.place_prdct.id, 'name': "Custom description", 'tax_ids': []},
            {'product_id': self.place_prdct.id, 'name': "Extra description", 'tax_ids': []},
        ])

    def test_facturx_export_import_discount_rounding(self):
        """ An invoice generated by Odoo and imported back as a vendor bill must keep the same line amounts. """
        tax_sale = self.company_data['default_tax_sale']
        tax_sale_included = tax_sale.copy({'name': 'Tax included', 'price_include_override': 'tax_included'})
        invoice = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_invoice',
            'invoice_line_ids': [
                # 103.00 * 9.75% = 10.0425 of discount per unit: the net price unit (92.9575) is exported rounded to 2 decimals.
                # The line total is 31 * 92.9575 = 2881.68, not 31 * 92.96 = 2881.76.
                Command.create({
                    'product_id': self.product_a.id,
                    'quantity': 31,
                    'price_unit': 103.0,
                    'discount': 9.75,
                    'tax_ids': [Command.set(tax_sale.ids)],
                }),
                # No discount: the net price unit (86.956522) is exported rounded to 2 decimals.
                # The line total is 3 * 86.956522 = 260.87, not 3 * 86.96 = 260.88. As there is no discount on the line,
                # the difference is managed by a rounding line.
                Command.create({
                    'product_id': self.product_a.id,
                    'quantity': 3,
                    'price_unit': 100.0,
                    'tax_ids': [Command.set(tax_sale_included.ids)],
                }),
            ],
        })
        invoice.action_post()
        self.assertRecordValues(invoice.invoice_line_ids, [{'price_subtotal': 2881.68}, {'price_subtotal': 260.87}])

        xml_attachment = self.env['ir.attachment'].create({
            'raw': self.env['account.edi.xml.cii']._export_invoice(invoice)[0],
            'name': 'test_invoice.xml',
        })
        bill = self._import_invoice_as_attachment_on(attachment=xml_attachment, journal=self.company_data['default_journal_purchase'])
        self.assertRecordValues(bill.invoice_line_ids, [
            {'quantity': 31.0, 'price_unit': 103.0, 'discount': 9.750078296273102, 'price_subtotal': 2881.68},
            {'quantity': 3.0, 'price_unit': 86.95666666666666, 'discount': 0.0, 'price_subtotal': 260.87},
        ])
        self.assertRecordValues(bill, [{'amount_untaxed': invoice.amount_untaxed, 'amount_total': invoice.amount_total}])

    def test_ubl_parse_attached_document_without_binary_data(self):
        """Test parsing an AttachedDocument without binary data."""
        move = self.env['account.move']
        xml = etree.fromstring('''
            <AttachedDocument xmlns="urn:oasis:names:specification:ubl:schema:xsd:AttachedDocument-2">
                <Attachment/>
            </AttachedDocument>
        ''')
        self.assertEqual(move._ubl_parse_attached_document(xml), ('', None))

    def test_ubl_parse_attached_document_with_whitespace_in_description(self):
        """Test parsing an embedded XML document with leading whitespace."""
        move = self.env['account.move']
        expected_content = b'<?xml version="1.0"?><Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"/>'
        xml = etree.fromstring('''
            <AttachedDocument xmlns="urn:oasis:names:specification:ubl:schema:xsd:AttachedDocument-2">
                <Attachment>
                    <ExternalReference>
                        <MimeCode>text/xml</MimeCode>
                        <Description><![CDATA[
                            <?xml version="1.0"?><Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"/>
                        ]]></Description>
                    </ExternalReference>
                </Attachment>
            </AttachedDocument>
        ''')
        content, tree = move._ubl_parse_attached_document(xml)

        self.assertEqual(content, expected_content)
        self.assertIsNotNone(tree)
        self.assertEqual(etree.QName(tree).localname, 'Invoice')
