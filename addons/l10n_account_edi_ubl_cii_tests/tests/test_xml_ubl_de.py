# -*- coding: utf-8 -*-
from odoo import Command
from odoo.addons.l10n_account_edi_ubl_cii_tests.tests.common import TestUBLCommon
from odoo.tests import tagged
from odoo.exceptions import UserError
import base64


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestUBLDE(TestUBLCommon):

    @classmethod
    @TestUBLCommon.setup_country("de")
    def setUpClass(cls):
        super().setUpClass()

        cls.partner_1 = cls.env['res.partner'].create({
            'name': "partner_1",
            'street': "Legoland-Allee 3",
            'zip': "89312",
            'city': "Günzburg",
            'vat': 'DE257486969',
            'phone': '+49 180 6 225789',
            'email': 'info@legoland.de',
            'country_id': cls.env.ref('base.de').id,
            'bank_ids': [(0, 0, {'acc_number': 'DE48500105176424548921', 'allow_out_payment': True})],
            'ref': 'ref_partner_1',
            'invoice_edi_format': 'xrechnung',
        })

        cls.partner_2 = cls.env['res.partner'].create({
            'name': "partner_2",
            'street': "Europa-Park-Straße 2",
            'zip': "77977",
            'city': "Rust",
            'vat': 'DE186775212',
            'country_id': cls.env.ref('base.de').id,
            'bank_ids': [(0, 0, {'acc_number': 'DE50500105175653254743', 'allow_out_payment': True})],
            'ref': 'ref_partner_2',
            'invoice_edi_format': 'zugferd',
        })

        cls.tax_19 = cls.env['account.tax'].create({
            'name': 'tax_19',
            'amount_type': 'percent',
            'amount': 19,
            'type_tax_use': 'sale',
            'country_id': cls.env.ref('base.de').id,
        })

        cls.tax_7 = cls.env['account.tax'].create({
            'name': 'tax_7',
            'amount_type': 'percent',
            'amount': 7,
            'type_tax_use': 'sale',
            'country_id': cls.env.ref('base.de').id,
        })

    @classmethod
    def setup_independent_company(cls, **kwargs):
        return super().setup_independent_company(
            phone="+49(0) 30 227-0",
            email="test@xrechnung@com",
            **kwargs,
        )

    def _detach_attachment(self, attachment):
        # attachments are protected from being edited because of the audit trail
        # in the tests, we are reusing the ame attachment coming from another invoice, which would then switch invoice
        self.env.cr.execute("UPDATE ir_attachment SET res_id = NULL WHERE id = %s", (attachment.id,))
        attachment.invalidate_recordset()

    def _assert_imported_invoice_from_etree(self, invoice, attachment):
        self._detach_attachment(attachment)
        return super()._assert_imported_invoice_from_etree(invoice, attachment)

    ####################################################
    # Test export - import
    ####################################################

    def test_compute_peppol_eas_endpoint(self):
        partner = self.env['res.partner'].create({
            'name': 'German partner with a VAT number',
            'country_id': self.env.ref('base.de').id,
            'vat': 'DE123456788',
        })

        self.assertRecordValues(partner, [{
            'peppol_eas': '9930',
            'peppol_endpoint': 'DE123456788',
        }])

    def test_export_import_invoice(self):
        company = self.company_data['company']
        if "predict_bill_product" in company._fields:
            company.predict_bill_product = True

        invoice = self._generate_move(
            self.partner_1,
            self.partner_2,
            move_type='out_invoice',
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'quantity': 2.0,
                    'product_uom_id': self.env.ref('uom.product_uom_dozen').id,
                    'price_unit': 990.0,
                    'discount': 10.0,
                    'tax_ids': [(6, 0, self.tax_19.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'quantity': 10.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, self.tax_7.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'quantity': -1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, self.tax_7.ids)],
                },
            ],
        )
        attachment = self._assert_invoice_attachment(
            invoice.ubl_cii_xml_id,
            xpaths=None,
            expected_file_path='from_odoo/zugferd_out_invoice.xml',
        )
        self.assertEqual(attachment.name[-11:], "zugferd.xml")
        self._assert_imported_invoice_from_etree(invoice, attachment)

    def test_export_import_invoice_xrechnung(self):
        company = self.company_data['company']
        if "predict_bill_product" in company._fields:
            company.predict_bill_product = True

        self.partner_2.write({
            'peppol_eas': '0204',
            'peppol_endpoint': '123456789',
            'invoice_edi_format': 'xrechnung'
        })
        invoice = self._generate_move(
            self.partner_1,
            self.partner_2,
            move_type='out_invoice',
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'quantity': 2.0,
                    'product_uom_id': self.env.ref('uom.product_uom_dozen').id,
                    'price_unit': 990.0,
                    'discount': 10.0,
                    'tax_ids': [(6, 0, self.tax_19.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'quantity': 10.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, self.tax_7.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'quantity': -1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, self.tax_7.ids)],
                },
            ],
        )
        attachment = self._assert_invoice_attachment(
            invoice.ubl_cii_xml_id,
            xpaths=f'''
                <xpath expr="./*[local-name()='ID']" position="replace">
                    <cbc:ID xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">___ignore___</cbc:ID>
                </xpath>
                <xpath expr=".//*[local-name()='InvoiceLine'][1]/*[local-name()='ID']" position="replace">
                    <cbc:ID xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">___ignore___</cbc:ID>
                </xpath>
                <xpath expr=".//*[local-name()='InvoiceLine'][2]/*[local-name()='ID']" position="replace">
                    <cbc:ID xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">___ignore___</cbc:ID>
                </xpath>
                <xpath expr=".//*[local-name()='InvoiceLine'][3]/*[local-name()='ID']" position="replace">
                    <cbc:ID xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">___ignore___</cbc:ID>
                </xpath>
                <xpath expr=".//*[local-name()='PaymentMeans']/*[local-name()='PaymentID']" position="replace">
                    <cbc:PaymentID xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">___ignore___</cbc:PaymentID>
                </xpath>
                <xpath expr=".//*[local-name()='AdditionalDocumentReference']/*[local-name()='Attachment']/*[local-name()='EmbeddedDocumentBinaryObject']" position="attributes">
                    <attribute name="mimeCode">application/pdf</attribute>
                    <attribute name="filename">{invoice.invoice_pdf_report_id.name}</attribute>
                </xpath>
            ''',
            expected_file_path='from_odoo/xrechnung_ubl_out_invoice.xml',
        )
        self.assertEqual(attachment.name[-13:], "xrechnung.xml")
        self._assert_imported_invoice_from_etree(invoice, attachment)

    def test_export_import_invoice_without_vat_and_peppol_endpoint(self):
        company = self.company_data['company']
        if "predict_bill_product" in company._fields:
            company.predict_bill_product = True

        self.partner_2.write({
            'vat': False,
            'peppol_endpoint': False,
            'email': 'partner_2@test.test',
        })
        invoice = self._generate_move(
            self.partner_1,
            self.partner_2,
            move_type='out_invoice',
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'quantity': 1.0,
                    'price_unit': 100.0,
                    'tax_ids': [Command.set(self.tax_19.ids)],
                },
            ],
        )
        attachment = self._assert_invoice_attachment(
            invoice.ubl_cii_xml_id,
            xpaths=None,
            expected_file_path='from_odoo/zugferd_out_invoice_without_vat.xml',
        )
        self._assert_imported_invoice_from_etree(invoice, attachment)

    def test_export_import_refund(self):
        company = self.company_data['company']
        if "predict_bill_product" in company._fields:
            company.predict_bill_product = True

        refund = self._generate_move(
            self.partner_1,
            self.partner_2,
            move_type='out_refund',
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'quantity': 2.0,
                    'product_uom_id': self.env.ref('uom.product_uom_dozen').id,
                    'price_unit': 990.0,
                    'discount': 10.0,
                    'tax_ids': [(6, 0, self.tax_19.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'quantity': 10.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, self.tax_7.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'quantity': -1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, self.tax_7.ids)],
                },
            ],
        )
        attachment = self._assert_invoice_attachment(
            refund.ubl_cii_xml_id,
            xpaths=None,
            expected_file_path='from_odoo/zugferd_out_refund.xml',
        )
        self.assertEqual(attachment.name[-11:], "zugferd.xml")
        self._assert_imported_invoice_from_etree(refund, attachment)

    def test_export_import_invoice_global_location_number(self):
        """
        ram:GlobalID (schemeID 0088) is exported on:
        - SellerTradeParty/BuyerTradeParty when the partner's Peppol endpoint is a GLN (EAS 0088)
        - ShipToTradeParty when a GLN is set on the delivery address
        """
        self.env['ir.config_parameter'].sudo().set_param('account_edi_ubl_cii.use_new_dict_to_xml_helpers', True)
        company = self.company_data['company']
        if "predict_bill_product" in company._fields:
            company.predict_bill_product = True

        buyer_delivery = self.env['res.partner'].create({
            'name': 'Buyer Delivery',
            'parent_id': self.partner_2.id,
            'type': 'delivery',
            'country_id': self.env.ref('base.de').id,
            'global_location_number': '4098765000006',
        })

        invoice = self._generate_move(
            self.partner_1,
            self.partner_2,
            send=False,
            move_type='out_invoice',
            partner_shipping_id=buyer_delivery.id,
            invoice_line_ids=[{
                'product_id': self.product_a.id,
                'quantity': 1.0,
                'price_unit': 100.0,
                'tax_ids': [Command.set(self.tax_19.ids)],
            }],
        )
        # Set after _generate_move, which writes the seller's VAT on the company: like a user setting
        # the VAT first, as editing it resets the EAS (0088 isn't part of the DE EAS mapping).
        self.partner_1.write({'peppol_eas': '0088', 'peppol_endpoint': '4012345000009'})
        self.partner_2.write({'peppol_eas': '0088', 'peppol_endpoint': '4012345000016'})
        invoice._generate_and_send(sending_methods=['manual'])
        attachment = self._assert_invoice_attachment(
            invoice.ubl_cii_xml_id,
            xpaths=None,
            expected_file_path='from_odoo/zugferd_out_invoice_gln.xml',
        )
        self._assert_imported_invoice_from_etree(invoice, attachment)

    def test_export_vendor_bill_global_location_number_ship_to(self):
        """ On a vendor bill, ShipToTradeParty is our own delivery address: its GLN must be ours, not the vendor's. """
        self.env['ir.config_parameter'].sudo().set_param('account_edi_ubl_cii.use_new_dict_to_xml_helpers', True)
        our_delivery = self.env['res.partner'].create({
            'name': 'Our Delivery',
            'parent_id': self.partner_1.id,
            'type': 'delivery',
            'global_location_number': '4012345000009',
        })
        self.env['res.partner'].create({
            'name': 'Vendor Delivery',
            'parent_id': self.partner_2.id,
            'type': 'delivery',
            'global_location_number': '4098765000006',
        })

        bill = self._generate_move(
            self.partner_1,
            self.partner_2,
            send=False,
            move_type='in_invoice',
            invoice_line_ids=[{'product_id': self.product_a.id}],
        )
        xml_etree = self.get_xml_tree_from_string(self.env['account.edi.xml.cii']._export_invoice(bill)[0])
        ship_to = xml_etree.find('.//{*}ShipToTradeParty')
        self.assertEqual(ship_to.findtext('{*}Name'), our_delivery.display_name)
        self.assertEqual(ship_to.findtext('{*}GlobalID'), '4012345000009')

    def test_export_import_refund_xrehnung(self):
        company = self.company_data['company']
        if "predict_bill_product" in company._fields:
            company.predict_bill_product = True

        self.partner_2.write({
            'peppol_eas': '0204',
            'peppol_endpoint': '123456789',
            'invoice_edi_format': 'xrechnung'
        })

        refund = self._generate_move(
            self.partner_1,
            self.partner_2,
            move_type='out_refund',
            invoice_line_ids=[
                {
                    'product_id': self.product_a.id,
                    'quantity': 2.0,
                    'product_uom_id': self.env.ref('uom.product_uom_dozen').id,
                    'price_unit': 990.0,
                    'discount': 10.0,
                    'tax_ids': [(6, 0, self.tax_19.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'quantity': 10.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, self.tax_7.ids)],
                },
                {
                    'product_id': self.product_b.id,
                    'quantity': -1.0,
                    'product_uom_id': self.env.ref('uom.product_uom_unit').id,
                    'price_unit': 100.0,
                    'tax_ids': [(6, 0, self.tax_7.ids)],
                },
            ],
        )
        attachment = self._assert_invoice_attachment(
            refund.ubl_cii_xml_id,
            xpaths=f'''
                <xpath expr="./*[local-name()='ID']" position="replace">
                    <cbc:ID xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">___ignore___</cbc:ID>
                </xpath>
                <xpath expr=".//*[local-name()='CreditNoteLine'][1]/*[local-name()='ID']" position="replace">
                    <cbc:ID xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">___ignore___</cbc:ID>
                </xpath>
                <xpath expr=".//*[local-name()='CreditNoteLine'][2]/*[local-name()='ID']" position="replace">
                    <cbc:ID xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">___ignore___</cbc:ID>
                </xpath>
                <xpath expr=".//*[local-name()='CreditNoteLine'][3]/*[local-name()='ID']" position="replace">
                    <cbc:ID xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">___ignore___</cbc:ID>
                </xpath>
                <xpath expr=".//*[local-name()='PaymentMeans']/*[local-name()='PaymentID']" position="replace">
                    <cbc:PaymentID xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">___ignore___</cbc:PaymentID>
                </xpath>
                <xpath expr=".//*[local-name()='AdditionalDocumentReference']/*[local-name()='Attachment']/*[local-name()='EmbeddedDocumentBinaryObject']" position="attributes">
                    <attribute name="mimeCode">application/pdf</attribute>
                    <attribute name="filename">{refund.invoice_pdf_report_id.name}</attribute>
                </xpath>
            ''',
            expected_file_path='from_odoo/xrechnung_ubl_out_refund.xml',
        )
        self.assertEqual(attachment.name[-13:], "xrechnung.xml")
        self._assert_imported_invoice_from_etree(refund, attachment)

    ####################################################
    # Test import
    ####################################################

    def test_import_invoice_xml(self):
        self._assert_imported_invoice_from_file(
            subfolder='tests/test_files/from_odoo',
            filename='xrechnung_ubl_out_invoice.xml',
            invoice_vals={
                'currency_id': self.other_currency.id,
                'amount_total': 3083.58,
                'amount_tax': 401.58,
                'invoice_lines': [{'price_subtotal': x} for x in (1782, 1000, -100)],
            },
        )

    def test_import_export_invoice_xml(self):
        """
        Test whether the elements which are only specific to ubl_de are correctly exported
        and imported in the xml file
        """
        acc_bank = self.env['res.partner.bank'].create({
            'acc_number': 'BE15001559627232',
            'partner_id': self.company_data['company'].partner_id.id,
            'allow_out_payment': True,
        })

        invoice = self._generate_move(
            self.partner_1,
            self.partner_2,
            move_type='out_invoice',
            partner_id=self.partner_1.id,
            partner_bank_id=acc_bank.id,
            invoice_date='2017-01-01',
            date='2017-01-01',
            invoice_line_ids=[{
                'product_id': self.product_a.id,
                'product_uom_id': self.env.ref('uom.product_uom_dozen').id,
                'price_unit': 275.0,
                'quantity': 5,
                'discount': 20.0,
                'tax_ids': [(6, 0, self.tax_19.ids)],
            }],
        )

        partner = invoice.commercial_partner_id
        attachment = invoice.ubl_cii_xml_id

        self.assertTrue(attachment)

        xml_content = base64.b64decode(attachment.with_context(bin_size=False).datas)
        xml_etree = self.get_xml_tree_from_string(xml_content)

        # Export: BuyerReference is in the out_invoice xml
        self.assertEqual(xml_etree.find('{*}BuyerReference').text, partner.ref)
        self.assertEqual(
            xml_etree.find('{*}CustomizationID').text,
            'urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0'
        )

        created_bill = self.env['account.move'].create({'move_type': 'in_invoice'})
        self._detach_attachment(attachment)
        created_bill.message_post(attachment_ids=[attachment.id])
        self.assertTrue(created_bill)

    def test_export_invoice_sepa_direct_debit(self):
        """ [BR-DE-25-b] An invoice collected by SEPA Direct Debit (59) has the direct debit information (BG-19),
        but no PayeeFinancialAccount (BG-17).
        """
        self.ensure_installed('account_sepa_direct_debit')
        self.env['ir.config_parameter'].sudo().set_param('account_edi_ubl_cii.use_new_dict_to_xml_helpers', True)
        self.env.company.sdd_creditor_identifier = 'DE98ZZZ09999999999'
        bank_journal = self.company_data['default_journal_bank']
        bank_journal.bank_acc_number = 'DE89370400440532013000'
        bank_journal.bank_account_id.bank_id = self.env['res.bank'].create({'name': 'Commerzbank', 'bic': 'COBADEFFXXX'})
        sdd_method_line = bank_journal.inbound_payment_method_line_ids.filtered(lambda line: line.code == 'sdd')
        sdd_method_line.payment_account_id = self.inbound_payment_method_line.payment_account_id
        self.env['sdd.mandate'].create({  # noqa: OLS03001
            'name': 'MANDATE-001',
            'partner_id': self.partner_2.id,
            'partner_bank_id': self.partner_2.bank_ids[:1].id,
            'start_date': '2017-01-01',
            'company_id': self.env.company.id,
        }).action_validate_mandate()

        invoice = self._generate_move(
            self.partner_1,
            self.partner_2,
            send=False,
            move_type='out_invoice',
            currency_id=self.env.ref('base.EUR').id,
            invoice_line_ids=[{
                'product_id': self.product_a.id,
                'price_unit': 100.0,
                'tax_ids': [Command.set(self.tax_19.ids)],
            }],
        )
        self.env['account.payment.register'].with_context(active_model='account.move', active_ids=invoice.ids).create({
            'journal_id': bank_journal.id,
            'payment_method_line_id': sdd_method_line.id,
        })._create_payments()

        xml_etree = self.get_xml_tree_from_string(self.env['account.edi.xml.ubl_de']._export_invoice(invoice)[0])
        self.assertEqual(xml_etree.findtext('{*}PaymentMeans/{*}PaymentMeansCode'), '59')
        self.assertEqual(xml_etree.findtext('{*}PaymentMeans/{*}PaymentMandate/{*}ID'), 'MANDATE-001')
        self.assertIsNone(xml_etree.find('{*}PaymentMeans/{*}PayeeFinancialAccount'))

    def test_leitweg_id(self):
        partner = self.partner_2
        partner.write({
            'peppol_eas': '0204',
            'peppol_endpoint': '123456789',
            'invoice_edi_format': 'xrechnung',
        })

        acc_bank = self.env['res.partner.bank'].create({
            'acc_number': 'DE15001559627232',
            'partner_id': partner.id,
            'allow_out_payment': True,
        })

        invoice = self._generate_move(
            self.partner_1,
            partner,
            move_type='out_invoice',
            partner_id=partner.id,
            partner_bank_id=acc_bank.id,
            invoice_date='2025-12-01',
            invoice_line_ids=[{'product_id': self.product_a.id}],
        )
        attachment = invoice.ubl_cii_xml_id

        self.assertTrue(attachment)

        xml_content = base64.b64decode(attachment.with_context(bin_size=False).datas)
        xml_etree = self.get_xml_tree_from_string(xml_content)
        self.assertEqual(xml_etree.find('{*}BuyerReference').text, '123456789')

    def test_leitweg_id_for_child_contact(self):
        self.partner_2.write({
            'peppol_eas': '0204',
            'peppol_endpoint': '13075957-K000-52',
            'invoice_edi_format': 'xrechnung',
        })

        child_contact = self.env['res.partner'].create({
            'name': 'Child Contact',
            'parent_id': self.partner_2.id,
        })

        invoice = self._generate_move(
            self.partner_1,
            child_contact,
            move_type='out_invoice',
            partner_id=child_contact.id,
            invoice_line_ids=[{'product_id': self.product_a.id}],
        )

        attachment = invoice.ubl_cii_xml_id
        self.assertTrue(attachment)

        xml_content = base64.b64decode(attachment.with_context(bin_size=False).datas)
        xml_etree = self.get_xml_tree_from_string(xml_content)
        self.assertEqual(xml_etree.find('{*}BuyerReference').text, '13075957-K000-52')

    def test_export_invoice_period(self):
        """ The invoicing period goes from the earliest start date to the latest end date of the lines. """
        self.ensure_installed('account_accountant')
        invoice = self._generate_move(
            self.partner_1,
            self.partner_2,
            send=False,
            move_type='out_invoice',
            invoice_line_ids=[
                {'product_id': self.product_a.id, 'deferred_start_date': '2026-12-01', 'deferred_end_date': '2026-12-31'},
                {'product_id': self.product_a.id, 'deferred_start_date': '2027-01-01', 'deferred_end_date': '2027-01-31'},
            ],
        )
        xml_etree = self.get_xml_tree_from_string(self.env['account.edi.xml.ubl_de']._export_invoice(invoice)[0])
        self.assertEqual(xml_etree.findtext('{*}InvoicePeriod/{*}StartDate'), '2026-12-01')
        self.assertEqual(xml_etree.findtext('{*}InvoicePeriod/{*}EndDate'), '2027-01-31')

        # A line without dates: no invoicing period.
        invoice = self._generate_move(
            self.partner_1,
            self.partner_2,
            send=False,
            move_type='out_invoice',
            invoice_line_ids=[
                {'product_id': self.product_a.id, 'deferred_start_date': '2026-12-01', 'deferred_end_date': '2026-12-31'},
                {'product_id': self.product_a.id, 'deferred_start_date': '2027-01-01', 'deferred_end_date': '2027-01-31'},
                {'product_id': self.product_a.id},
            ],
        )
        xml_etree = self.get_xml_tree_from_string(self.env['account.edi.xml.ubl_de']._export_invoice(invoice)[0])
        self.assertIsNone(xml_etree.find('{*}InvoicePeriod'))
