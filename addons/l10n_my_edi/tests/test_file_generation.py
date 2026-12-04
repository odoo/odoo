# Part of Odoo. See LICENSE file for full copyright and licensing details.
from freezegun import freeze_time
from lxml import etree

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import Form, tagged
from odoo.tools import BinaryBytes, file_open

from odoo.addons.l10n_my_edi.tests.test_file_generation_common import (
    NS_MAP,
    L10nMyEDITestFileGenerationCommon,
)


@tagged('post_install_l10n', 'post_install', '-at_install')
class L10nMyEDITestFileGeneration(L10nMyEDITestFileGenerationCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def get_default_groups(cls):
        return super().get_default_groups() | (cls.env.ref('sales_team.group_sale_salesman', False) or cls.env['res.groups'])

    @freeze_time("2024-07-15 10:00:00")
    def test_01_can_generate_file(self):
        """
        Simply test that with a valid configuration, we can generate the file.
        """
        invoice = self.init_invoice('out_invoice', taxes=self.company_data['default_tax_sale'], products=self.product_a, post=True)
        myinvois_document = invoice._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        # The file is working! Now we assert that the specificities needed for this EDI (what you can find in this module) are found in the file.
        root = etree.fromstring(file)

        # 1. Invoice level

        # Validate the invoice type. In this case, an invoice with version 1.1 at the time of writing.
        self._assert_node_values(
            root,
            'cbc:InvoiceTypeCode',
            '01',
            attributes={'listVersionID': '1.1'},
        )

        # Validate that the issue time is present, and correct
        self._assert_node_values(
            root,
            'cbc:IssueTime',
            '10:00:00Z',
        )

        # 2. Supplier party
        supplier_root = root.xpath('cac:AccountingSupplierParty/cac:Party', namespaces=NS_MAP)[0]

        # Industry classification
        self._assert_node_values(
            supplier_root,
            'cbc:IndustryClassificationCode',
            self.company_data['company'].l10n_my_edi_industrial_classification.code,
            attributes={'name': self.company_data['company'].l10n_my_edi_industrial_classification.name},
        )
        # Party Identifications - TIN and BRN (or other type of id) are required. SST & TTX are tested separately.
        self._assert_node_values(
            supplier_root,
            'cac:PartyIdentification/cbc:ID[@schemeID="TIN"]',
            self.company_data['company'].vat,
        )
        self._assert_node_values(
            supplier_root,
            'cac:PartyIdentification/cbc:ID[@schemeID="BRN"]',
            self.company_data['company'].l10n_my_identification_number,
        )

        # Address format
        self._assert_node_values(
            supplier_root,
            'cac:PostalAddress/cac:AddressLine/cbc:Line',
            self.company_data['company'].street,
        )

        # 3. Customer level
        customer_root = root.xpath('cac:AccountingCustomerParty/cac:Party', namespaces=NS_MAP)[0]

        # Party Identifications - TIN and BRN (or other type of id) are required. SST & TTX are tested separately.
        self._assert_node_values(
            customer_root,
            'cac:PartyIdentification/cbc:ID[@schemeID="TIN"]',
            self.partner_a.commercial_partner_id.vat,
        )
        self._assert_node_values(
            customer_root,
            'cac:PartyIdentification/cbc:ID[@schemeID="BRN"]',
            self.partner_a.commercial_partner_id.l10n_my_identification_number,
        )

        # Address format
        self._assert_node_values(
            customer_root,
            'cac:PostalAddress/cac:AddressLine/cbc:Line',
            self.partner_a.street,
        )

        with file_open('l10n_my_edi/tests/expected_xmls/invoice.xml', 'rb') as f:
            expected_xml = etree.fromstring(f.read())
        self.assertXmlTreeEqual(root, expected_xml)

    @freeze_time("2024-07-15 10:00:00")
    def test_02_multicurrency(self):
        """
        Simply ensure that in a multi currency environment, the rate is found in the file and is the expected one.
        """
        invoice = self.init_invoice(
            'out_invoice', currency=self.other_currency, taxes=self.company_data['default_tax_sale'], products=self.product_a, post=True
        )
        myinvois_document = invoice._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)
        # We should have a tax exchange rate set.
        # The rate is the rate from foreign currency to MYR
        self._assert_node_values(
            root,
            'cac:TaxExchangeRate/cbc:CalculationRate',
            '0.5',
        )
        # Target currency is always MYR
        self._assert_node_values(
            root,
            'cac:TaxExchangeRate/cbc:TargetCurrencyCode',
            'MYR',
        )
        self._assert_node_values(
            root,
            'cac:TaxExchangeRate/cbc:SourceCurrencyCode',
            'EUR',
        )
        # Check that the TaxAmount node has the correct currency too
        self._assert_node_values(
            root,
            'cac:TaxTotal/cbc:TaxAmount',
            text='200.00',
            attributes={'currencyID': 'EUR'},
        )

        with file_open('l10n_my_edi/tests/expected_xmls/invoice_multicurrency.xml', 'rb') as f:
            expected_xml = etree.fromstring(f.read())
        self.assertXmlTreeEqual(root, expected_xml)

    @freeze_time("2024-07-15 10:00:00")
    def test_03_optional_fields(self):
        """
        Set a few optional fields, and ensure that they appear as expecting in the file.
        """
        invoice = self.init_invoice(
            'out_invoice', currency=self.other_currency, taxes=self.company_data['default_tax_sale'], products=self.product_a
        )
        invoice.write({
            'invoice_incoterm_id': self.env.ref('account.incoterm_CFR').id,
            'l10n_my_edi_custom_form_reference': 'E12345678912',
        })

        self.company_data['company'].write({
            'sst_registration_number': 'A01-2345-67891012',
            'ttx_registration_number': '123-4567-89012345',
        })
        self.partner_a.commercial_partner_id.sst_registration_number = 'A01-2345-67891013'

        invoice.action_post()
        myinvois_document = invoice._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)

        # We test a few values that are optional, yet mandatory in some cases (we leave it up to the user)
        # AdditionalDocumentReference => incoterm and customs
        self._assert_node_values(
            root,
            'cac:AdditionalDocumentReference[not(descendant::*[local-name() = "DocumentType"])]/cbc:ID',
            invoice.invoice_incoterm_id.code,
        )
        self._assert_node_values(
            root,
            'cac:AdditionalDocumentReference[descendant::*[local-name() = "DocumentType"]]/cbc:DocumentType',
            'K2',
        )
        self._assert_node_values(
            root,
            'cac:AdditionalDocumentReference[descendant::*[local-name() = "DocumentType"]]/cbc:ID',
            invoice.l10n_my_edi_custom_form_reference,
        )
        # SST and TTX numbers (tax registrations). SST can be used in both cases, TTX only for supplier.
        # supplier
        self._assert_node_values(
            root,
            'cac:AccountingSupplierParty/cac:Party/cac:PartyIdentification/cbc:ID[@schemeID="SST"]',
            self.company_data['company'].sst_registration_number,
        )
        self._assert_node_values(
            root,
            'cac:AccountingSupplierParty/cac:Party/cac:PartyIdentification/cbc:ID[@schemeID="TTX"]',
            self.company_data['company'].ttx_registration_number,
        )
        # customer
        self._assert_node_values(
            root,
            'cac:AccountingCustomerParty/cac:Party/cac:PartyIdentification/cbc:ID[@schemeID="SST"]',
            self.partner_a.commercial_partner_id.sst_registration_number,
        )

        with file_open('l10n_my_edi/tests/expected_xmls/invoice_optional_fields.xml', 'rb') as f:
            expected_xml = etree.fromstring(f.read())
        self.assertXmlTreeEqual(root, expected_xml)

    @freeze_time("2024-07-15 10:00:00")
    def test_04_credit_note(self):
        """
        Ensure that the type is correctly set for another move type, as well as that the original
        uuid is present in an adjustment invoice.
        """
        invoice = self.init_invoice(
            'out_invoice', currency=self.other_currency, taxes=self.company_data['default_tax_sale'], products=self.product_a, post=True,
        )
        invoice_document = invoice._create_myinvois_document()
        # Simulate that the document was sent
        invoice_document.write({
            'myinvois_state': 'valid',
            'myinvois_external_uuid': '12345678912345678912345678',
        })

        action = invoice.action_reverse()
        reversal_wizard = self.env[action['res_model']].with_context(
            active_ids=invoice.ids,
            active_model='account.move',
            default_journal_id=invoice.journal_id.id,
        ).create({})
        action = reversal_wizard.reverse_moves()
        credit_note = self.env['account.move'].browse(action['res_id'])
        credit_note.action_post()
        myinvois_document = credit_note._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)
        # Check the invoice type to endure that it is marked as credit note.
        self._assert_node_values(
            root,
            'cbc:InvoiceTypeCode',
            '02',
            attributes={'listVersionID': '1.1'},
        )
        # Ensure that the UUID of the origin invoice is present
        self._assert_node_values(
            root,
            'cac:BillingReference/cac:InvoiceDocumentReference/cbc:ID',
            invoice_document.name,
        )
        self._assert_node_values(
            root,
            'cac:BillingReference/cac:InvoiceDocumentReference/cbc:UUID',
            invoice_document.myinvois_external_uuid,
        )

        with file_open('l10n_my_edi/tests/expected_xmls/credit_note.xml', 'rb') as f:
            expected_xml = etree.fromstring(f.read())
        self.assertXmlTreeEqual(root, expected_xml)

    @freeze_time("2024-07-15 10:00:00")
    def test_05_invoice_with_so(self):
        """
        Ensure that an invoice linked to an SO will not contain this information in the xml.
        """
        self.ensure_installed('sale')

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [(0, 0, {
                'product_id': self.product_a.id,
                'product_uom_qty': 1,
                'price_unit': 100,
                'currency_id': self.other_currency.id,
                'tax_ids': [Command.set(self.company_data['default_tax_sale'].ids)],
            })],
        }).sudo(False)
        sale_order.action_confirm()

        payment = self.env['sale.advance.payment.inv'].with_context({
            'active_model': 'sale.order',
            'active_ids': [sale_order.id],
            'active_id': sale_order.id,
            'default_journal_id': self.company_data['default_journal_sale'].id,
        }).sudo().create({
            'advance_payment_method': 'delivered'
        }).sudo(False)
        payment.create_invoices()
        invoice = sale_order.invoice_ids[0]
        invoice.action_post()
        myinvois_document = invoice._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)

        # Check the invoice type to endure that it is marked as credit note.
        node = root.xpath('cac:OrderReference', namespaces=NS_MAP)
        self.assertEqual(node, [])

        with file_open('l10n_my_edi/tests/expected_xmls/invoice_with_so.xml', 'rb') as f:
            expected_xml = etree.fromstring(f.read())
        self.assertXmlTreeEqual(root, expected_xml)

    @freeze_time("2024-07-15 10:00:00")
    def test_06_foreigner(self):
        """
        Check that the file is correct with a foreign customer.
        """
        invoice = self.init_invoice(
            'out_invoice', taxes=self.company_data['default_tax_sale'], partner=self.partner_b, products=self.product_a, post=True,
        )
        myinvois_document = invoice._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)
        customer_root = root.xpath('cac:AccountingCustomerParty/cac:Party', namespaces=NS_MAP)[0]

        # Party Identifications - TIN and BRN should be set.
        self._assert_node_values(
            customer_root,
            'cac:PartyIdentification/cbc:ID[@schemeID="TIN"]',
            self.partner_b.commercial_partner_id.vat,
        )
        self._assert_node_values(
            customer_root,
            'cac:PartyIdentification/cbc:ID[@schemeID="BRN"]',
            self.partner_b.commercial_partner_id.l10n_my_identification_number,
        )
        # The customer is not Malaysian, so the CountrySubentityCode should be fixed as '17'.
        self._assert_node_values(
            customer_root,
            'cac:PostalAddress/cbc:CountrySubentityCode',
            '17',
        )
        self._assert_node_values(
            root,
            'cac:Delivery/cac:DeliveryParty/cac:PostalAddress/cbc:CountrySubentityCode',
            '17',
        )

        with file_open('l10n_my_edi/tests/expected_xmls/invoice_foreigner.xml', 'rb') as f:
            expected_xml = etree.fromstring(f.read())
        self.assertXmlTreeEqual(root, expected_xml)

    @freeze_time("2024-07-15 10:00:00")
    def test_07_tax_exempt(self):
        """
        Check that the file is correct with an exempt tax.
        """
        exempt_tax = self.env['account.tax'].create({
            'name': 'Tax Exempt',
            'type_tax_use': 'sale',
            'amount_type': 'percent',
            'amount': 0,
            'l10n_my_tax_type': 'E',
        })
        invoice = self.init_invoice(
            'out_invoice', partner=self.partner_b, products=self.product_a, taxes=exempt_tax, post=True,
        )
        invoice.l10n_my_edi_exemption_reason = "Exempt Customer"
        myinvois_document = invoice._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)
        # The tax exemption info should be on the line.
        item_root = root.xpath('cac:InvoiceLine/cac:Item', namespaces=NS_MAP)[0]
        self._assert_node_values(
            item_root,
            'cac:ClassifiedTaxCategory/cbc:Name',
            invoice.l10n_my_edi_exemption_reason,
        )
        self._assert_node_values(
            item_root,
            'cac:ClassifiedTaxCategory/cbc:TaxExemptionReason',
            invoice.l10n_my_edi_exemption_reason,
        )
        # And also on the tax total
        tax_subtotal_root = root.xpath('cac:TaxTotal/cac:TaxSubtotal', namespaces=NS_MAP)[0]
        self._assert_node_values(
            tax_subtotal_root,
            'cac:TaxCategory/cbc:Name',
            invoice.l10n_my_edi_exemption_reason,
        )
        self._assert_node_values(
            tax_subtotal_root,
            'cac:TaxCategory/cbc:TaxExemptionReason',
            invoice.l10n_my_edi_exemption_reason,
        )
        self._assert_node_values(
            root,
            'cac:AccountingCustomerParty/cac:Party/cac:PostalAddress/cbc:CountrySubentityCode',
            '17',
        )
        self._assert_node_values(
            root,
            'cac:Delivery/cac:DeliveryParty/cac:PostalAddress/cbc:CountrySubentityCode',
            '17',
        )

        with file_open('l10n_my_edi/tests/expected_xmls/invoice_tax_exempt.xml', 'rb') as f:
            expected_xml = etree.fromstring(f.read())
        self.assertXmlTreeEqual(root, expected_xml)

    @freeze_time("2024-07-15 10:00:00")
    def test_08_self_billing(self):
        bill = self.init_invoice(
            'in_invoice', partner=self.partner_b, products=self.product_a, taxes=self.purchase_tax, post=True
        )
        myinvois_document = bill._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)
        # We assert that the supplier is the partner of the invoice, with all information present.
        supplier_root = root.xpath('cac:AccountingSupplierParty/cac:Party', namespaces=NS_MAP)[0]
        data_to_check = [
            ('cac:PartyIdentification/cbc:ID[@schemeID="TIN"]', 'EI00000000030'),  # The partner_b malaysian TIN is set to the customer one, and it will be transformed to supplier during submission
            ('cac:PartyIdentification/cbc:ID[@schemeID="BRN"]', self.partner_b.commercial_partner_id.l10n_my_identification_number),
            ('cbc:IndustryClassificationCode', self.partner_b.commercial_partner_id.l10n_my_edi_industrial_classification.code),  # It should use the code on the partner.
            ('cac:PartyName/cbc:Name', self.partner_b.name),
        ]
        for path, expected_value in data_to_check:
            self._assert_node_values(supplier_root, path, expected_value)
        # And that the customer is the company.
        customer_root = root.xpath('cac:AccountingCustomerParty/cac:Party', namespaces=NS_MAP)[0]
        data_to_check = [
            ('cac:PartyIdentification/cbc:ID[@schemeID="TIN"]', self.company_data['company'].vat),  # We didn't set the new field as the company is malaysian, the vat should be in use.
            ('cac:PartyIdentification/cbc:ID[@schemeID="BRN"]', self.company_data['company'].l10n_my_identification_number),
            ('cac:PartyName/cbc:Name', self.company_data['company'].name),
        ]
        for path, expected_value in data_to_check:
            self._assert_node_values(customer_root, path, expected_value)

        with file_open('l10n_my_edi/tests/expected_xmls/invoice_self_billing.xml', 'rb') as f:
            expected_xml = etree.fromstring(f.read())
        self.assertXmlTreeEqual(root, expected_xml)

    @freeze_time("2024-07-15 10:00:00")
    def test_09_refund_note(self):
        """ A refund note is issued when an invoice has received a credit note, and that credit note was paid to the customer. """
        # Create the original invoice, and receive the payment.
        invoice = self.init_invoice(
            'out_invoice', partner=self.partner_b, products=self.product_a, taxes=self.company_data['default_tax_sale'], post=True,
        )
        invoice_document = invoice._create_myinvois_document()
        # Simulate that the document was sent
        invoice_document.write({
            'myinvois_state': 'valid',
            'myinvois_external_uuid': '12345678912345678912345678',
        })
        self.env['account.payment.register'].with_context(active_model='account.move', active_ids=invoice.ids).create({
            'payment_date': '2019-01-02',
        })._create_payments()
        # Create the credit note, and pay it back.
        action = invoice.action_reverse()
        reversal_wizard = self.env[action['res_model']].with_context(
            active_ids=invoice.ids,
            active_model='account.move',
            default_journal_id=invoice.journal_id.id,
        ).create({})
        action = reversal_wizard.reverse_moves()
        credit_note = self.env['account.move'].browse(action['res_id'])
        credit_note.action_post()
        self.env['account.payment.register'].with_context(active_model='account.move', active_ids=credit_note.ids).create({
            'payment_date': '2019-01-02',
        })._create_payments()
        # Generate the file and assert the type, should be "refund" (04)
        myinvois_document = credit_note._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)
        self._assert_node_values(
            root,
            'cbc:InvoiceTypeCode',
            '04',
            attributes={'listVersionID': '1.1'},
        )

        with file_open('l10n_my_edi/tests/expected_xmls/refund_note_company_currency.xml', 'rb') as f:
            expected_xml = etree.fromstring(f.read())
        self.assertXmlTreeEqual(root, expected_xml)

    @freeze_time("2024-07-15 10:00:00")
    def test_10_credit_note(self):
        """ A credit note is issued when an invoice has received a credit note, and that credit note was not paid to the customer. """
        # Create the original invoice, don't receive a payment.
        invoice = self.init_invoice(
            'out_invoice', partner=self.partner_b, products=self.product_a, post=True, taxes=self.company_data['default_tax_sale'],
        )
        invoice_document = invoice._create_myinvois_document()
        # Simulate that the document was sent
        invoice_document.write({
            'myinvois_state': 'valid',
            'myinvois_external_uuid': '12345678912345678912345678',
        })
        # Create the credit note to reduce the amount due of the invoice
        action = invoice.action_reverse()
        reversal_wizard = self.env[action['res_model']].with_context(
            active_ids=invoice.ids,
            active_model='account.move',
            default_journal_id=invoice.journal_id.id,
        ).create({})
        action = reversal_wizard.reverse_moves()
        credit_note = self.env['account.move'].browse(action['res_id'])
        with Form(credit_note) as credit_note_form:
            with credit_note_form.invoice_line_ids.edit(0) as line:
                line.price_unit = 500
        credit_note.action_post()
        # Generate the file and assert the type, should be "credit note" (03)
        myinvois_document = credit_note._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)
        self._assert_node_values(
            root,
            'cbc:InvoiceTypeCode',
            '02',
            attributes={'listVersionID': '1.1'},
        )

        with file_open('l10n_my_edi/tests/expected_xmls/credit_note_company_currency.xml', 'rb') as f:
            expected_xml = etree.fromstring(f.read())
        self.assertXmlTreeEqual(root, expected_xml)

    @freeze_time("2024-07-15 10:00:00")
    def test_11_bill_imports_form(self):
        """
        Ensure that when a bill contains a customs number; it is treated as an importation and not exportation.
        """
        exempt_tax = self.env['account.tax'].create({
            'name': 'Tax Exempt',
            'type_tax_use': 'sale',
            'amount_type': 'percent',
            'amount': 0,
            'l10n_my_tax_type': 'E',
        })
        bill = self.init_invoice(
            'in_invoice', products=self.product_a, taxes=exempt_tax, post=True,
        )
        bill.write({
            'l10n_my_edi_exemption_reason': 'Exempt Customer',
            'l10n_my_edi_custom_form_reference': 'E12345678912',
        })
        myinvois_document = bill._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)

        self._assert_node_values(
            root,
            'cac:AdditionalDocumentReference[descendant::*[local-name() = "DocumentType"]]/cbc:DocumentType',
            'CustomsImportForm',
        )

        with file_open('l10n_my_edi/tests/expected_xmls/bill_import.xml', 'rb') as f:
            expected_xml = etree.fromstring(f.read())
        self.assertXmlTreeEqual(root, expected_xml)

    @freeze_time("2024-07-15 10:00:00")
    def test_12_partner_ref_not_in_party_id(self):
        """
        Ensure that when an invoice contains a customs number; it is treated as an importation and not exportation.
        """
        invoice = self.init_invoice(
            'out_invoice', taxes=self.company_data['default_tax_sale'], products=self.product_a, post=True
        )
        myinvois_document = invoice._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)

        # There should not be any ID without attribute
        customer_root = root.xpath('cac:AccountingCustomerParty/cac:Party', namespaces=NS_MAP)[0]
        node = customer_root.xpath('cac:PartyIdentification/cbc:ID[count(@*)=0]', namespaces=NS_MAP)
        self.assertEqual(node, [])

        with file_open('l10n_my_edi/tests/expected_xmls/invoice_import.xml', 'rb') as f:
            expected_xml = etree.fromstring(f.read())
        self.assertXmlTreeEqual(root, expected_xml)

    @freeze_time("2024-07-15 10:00:00")
    def test_13_prepaid_amount_present(self):
        """
        Ensure the prepaid amount is present in the UBL XML under <cac:PrepaidPayment>
        """
        # The payment must be strictly before the invoice date, and partial (a full advance payment is reported
        # as a regular payable amount instead, see test_24), to be reported as a genuine prepayment.
        invoice = self.init_invoice('out_invoice', invoice_date='2024-07-20', currency=self.other_currency, taxes=self.company_data['default_tax_sale'], products=self.product_a, post=True)
        myinvois_document = invoice._create_myinvois_document()

        self.env['account.payment.register'].with_context(active_model='account.move', active_ids=invoice.ids).create({
            'amount': 1100.00, 'payment_date': '2024-07-15'
        })._create_payments()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)
        root = etree.fromstring(file)
        self._assert_node_values(
            root,
            'cac:PrepaidPayment/cbc:PaidAmount',
            '1100.00',
            attributes={'currencyID': self.other_currency.name}
        )

    @freeze_time("2024-07-15 10:00:00")
    def test_14_prioritize_invoice_line_classification_code(self):
        """
        Check if the classification code of invoice line is prioritized over the classification code of product
        when the two codes differ.
        """
        invoice = self.init_invoice(
            'out_invoice', taxes=self.company_data['default_tax_sale'], products=self.product_a,
        )
        invoice.line_ids[0].write({
            'l10n_my_edi_classification_code': '002',
        })
        invoice.action_post()
        myinvois_document = invoice._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)
        class_root = root.xpath('cac:InvoiceLine/cac:Item/cac:CommodityClassification', namespaces=NS_MAP)[0]

        self._assert_node_values(
            class_root,
            'cbc:ItemClassificationCode[@listID="CLASS"]',
            invoice.line_ids[0].l10n_my_edi_classification_code,
        )

    @freeze_time("2024-07-15 10:00:00")
    def test_19_classification_code_004_requires_general_public(self):
        """
        Classification code '004' (Consolidated e-Invoice) is reserved for invoices issued to MyInvois'
        generic buyer TIN 'EI00000000010'. Using it for a regular customer must be caught here instead of
        round-tripping to MyInvois as a confusing raw validation error.
        """
        self.product_a.l10n_my_edi_classification_code = "004"
        invoice = self.init_invoice('out_invoice', products=self.product_a, partner=self.partner_a, post=True)
        myinvois_document = invoice._create_myinvois_document()

        _file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertTrue(any('EI00000000010' in error for error in errors))

        # Using the same code for the actual general public buyer should not raise this constraint.
        self.partner_a.write({'vat': 'EI00000000010', 'l10n_my_identification_number': 'NA'})
        _file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(any('EI00000000010' in error for error in errors))

    @freeze_time("2024-07-15 10:00:00")
    def test_20_general_public_requires_classification_code_004(self):
        """
        The inverse of test_19: TIN 'EI00000000010' (General Public / Consolidated e-Invoice) is reserved for
        code '004' - using it with any other classification code must also be caught here.
        """
        self.product_a.l10n_my_edi_classification_code = "001"
        self.partner_a.write({'vat': 'EI00000000010', 'l10n_my_identification_number': 'NA'})
        invoice = self.init_invoice('out_invoice', products=self.product_a, partner=self.partner_a, post=True)
        myinvois_document = invoice._create_myinvois_document()

        _file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertTrue(any('requires classification code' in error for error in errors))

        # Using code '004' for the actual general public buyer should not raise this constraint.
        invoice.invoice_line_ids.l10n_my_edi_classification_code = "004"
        _file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(any('requires classification code' in error for error in errors))

    @freeze_time("2024-07-15 10:00:00")
    def test_15_none_tax(self):
        invoice = self.init_invoice(
            'out_invoice',
            partner=self.partner_b,
            products=self.product_a,
            post=False,
        )
        invoice.invoice_line_ids.write({'tax_ids': [Command.clear()]})  # remove existing taxes
        invoice.action_post()
        myinvois_document = invoice._create_myinvois_document()
        with self.assertRaises(UserError):
            myinvois_document.action_generate_xml_file()

    def test_16_original_document_id(self):
        """
        Ensure the original document id is present in the reversed document.
        """
        bill = self.init_invoice('in_invoice', products=self.product_a, taxes=self.company_data['default_tax_purchase'], post=True)
        bill.ref = 'BILL-123'
        myinvois_document = bill._create_myinvois_document()
        bill_file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        myinvois_document.write({
            'myinvois_file': BinaryBytes(bill_file, filename='test myinvois'),
            'myinvois_state': 'valid',
        })
        bill.l10n_my_edi_document_ids |= myinvois_document

        action = bill.action_reverse()
        reversal_wizard = self.env[action['res_model']].with_context(
            active_ids=bill.ids,
            active_model='account.move',
            default_journal_id=bill.journal_id.id,
        ).create({})
        action = reversal_wizard.reverse_moves()
        credit_note = self.env['account.move'].browse(action['res_id'])
        credit_note.action_post()

        myinvois_document = credit_note._create_myinvois_document()
        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)
        self._assert_node_values(
            root,
            'cac:BillingReference/cac:InvoiceDocumentReference/cbc:ID',
            'BILL-123',
        )

    def test_17_original_document_id_from_xml(self):
        """
        Ensure the original document id is present in the reversed document even if bill reference has changed after
        sending.
        """
        bill = self.init_invoice('in_invoice', products=self.product_a, taxes=self.company_data['default_tax_purchase'], post=True)

        # Set reference before generating e-invoice
        bill.ref = 'Initial Reference'

        # Generate e-invoice and mock values
        myinvois_document = bill._create_myinvois_document()
        bill_file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        myinvois_document.write({
            'myinvois_file': BinaryBytes(bill_file, filename='test myinvois'),
            'myinvois_state': 'valid',
        })
        bill.l10n_my_edi_document_ids |= myinvois_document
        bill.ref = 'Some other reference'

        # Generate credit note
        action = bill.action_reverse()
        reversal_wizard = self.env[action['res_model']].with_context(
            active_ids=bill.ids,
            active_model='account.move',
            default_journal_id=bill.journal_id.id,
        ).create({})
        action = reversal_wizard.reverse_moves()
        credit_note = self.env['account.move'].browse(action['res_id'])
        credit_note.action_post()

        myinvois_document = credit_note._create_myinvois_document()
        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

        root = etree.fromstring(file)
        self._assert_node_values(
            root,
            'cac:BillingReference/cac:InvoiceDocumentReference/cbc:ID',
            'Initial Reference',
        )

    def test_18_downpayment(self):
        """Test that a downpayment line will have their classification code correctly set to 022 (other)"""
        self.ensure_installed('sale')
        so = self.env["sale.order"].sudo().create(
            {
                "partner_id": self.partner_b.id,
                "order_line": [Command.create({"product_id": self.product_a.id})],
            }
        )
        so.action_confirm()

        context = {
            "active_model": "sale.order",
            "active_ids": so.ids,
            "active_id": so.id,
        }
        downpayment_wizard = (
            self.env["sale.advance.payment.inv"]
            .sudo()
            .with_context(context)
            .create(
                {
                    "advance_payment_method": "downpayment",
                    "percentage": 0.50,
                }
            )
        )
        invoice = downpayment_wizard._create_invoices(sale_orders=so)
        invoice.action_post()
        myinvois_document = invoice._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)
        root = etree.fromstring(file)

        self._assert_node_values(
            root,
            "cac:InvoiceLine/cac:Item/cac:CommodityClassification/cbc:ItemClassificationCode",
            "022",
            attributes={"listID": "CLASS"},
        )

    def test_14_prepaid_amount_on_debit_credit_refund_notes(self):
        """
        Ensure that the prepaid amount node is omitted and payable_amount is invoice.amount_total
        """
        basic_invoice = self.init_invoice('out_invoice', currency=self.other_currency,
            taxes=self.company_data['default_tax_sale'], products=self.product_a, post=True)

        action = basic_invoice.action_reverse()
        reversal_wizard = self.env[action['res_model']].with_context(
            active_ids=basic_invoice.ids,
            active_model='account.move',
            default_journal_id=basic_invoice.journal_id.id,
        ).create({})
        action = reversal_wizard.reverse_moves()
        credit_note = self.env['account.move'].browse(action['res_id'])
        credit_note.action_post()
        myinvois_document = credit_note._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)
        root = etree.fromstring(file)

        # Check that the prepaid amount node is not present, since there is no prepaid amount
        self.assertFalse(root.xpath('cac:PrepaidPayment', namespaces=NS_MAP))

        # Check that the payable amount is the total amount of the invoice
        self._assert_node_values(
            root,
            'cac:LegalMonetaryTotal/cbc:PayableAmount',
            '2200.00',
        )

    def _reconcile_invoice_with_payment(self, invoice, amount, date, currency=None):
        payment = self.init_payment(amount, post=True, date=date, partner=invoice.partner_id, currency=currency)
        (invoice + payment.move_id).line_ids.filtered_domain([
            ('account_type', 'in', ('asset_receivable', 'liability_payable')),
        ]).reconcile()
        return payment

    def _reconcile_invoice_with_credit_note(self, invoice, amount, date):
        credit_note = self.init_invoice(
            'out_refund', invoice_date=date, amounts=[amount], partner=invoice.partner_id, post=True,
        )
        (invoice + credit_note).line_ids.filtered_domain([
            ('account_type', 'in', ('asset_receivable', 'liability_payable')),
        ]).reconcile()
        return credit_note

    def _get_prepaid_and_payable_amounts(self, invoice):
        myinvois_document = invoice._create_myinvois_document()
        file, _errors = myinvois_document._myinvois_generate_xml_file()
        root = etree.fromstring(file)
        prepaid_node = root.xpath('cac:PrepaidPayment/cbc:PaidAmount', namespaces=NS_MAP)
        prepaid_amount = float(prepaid_node[0].text) if prepaid_node else 0.0
        payable_amount = float(root.xpath('cac:LegalMonetaryTotal/cbc:PayableAmount', namespaces=NS_MAP)[0].text)
        return prepaid_amount, payable_amount

    def _init_invoice_with_amount(self, move_type, invoice_date, amount, **kwargs):
        """ Same as init_invoice with a single line built from `amount`, but with a valid classification code
        set on it, since the CommodityClassification node is mandatory for MyInvois. """
        invoice = self.init_invoice(move_type, invoice_date=invoice_date, amounts=[amount], **kwargs)
        invoice.invoice_line_ids.l10n_my_edi_classification_code = '001'
        invoice.action_post()
        return invoice

    def test_21_prepaid_amount_same_day_payment(self):
        """ A payment made on the invoice date is a regular settlement, not a prepayment. """
        invoice = self._init_invoice_with_amount('out_invoice', invoice_date='2024-10-10', amount=500)
        self._reconcile_invoice_with_payment(invoice, 500, '2024-10-10')

        prepaid_amount, payable_amount = self._get_prepaid_and_payable_amounts(invoice)
        self.assertEqual(prepaid_amount, 0.0)
        self.assertEqual(payable_amount, 500.0)

    def test_22_prepaid_amount_late_payment(self):
        """ A payment made after the invoice date is a regular settlement, not a prepayment. """
        invoice = self._init_invoice_with_amount('out_invoice', invoice_date='2024-10-10', amount=500)
        self._reconcile_invoice_with_payment(invoice, 500, '2024-10-15')

        prepaid_amount, payable_amount = self._get_prepaid_and_payable_amounts(invoice)
        self.assertEqual(prepaid_amount, 0.0)
        self.assertEqual(payable_amount, 500.0)

    def test_23_prepaid_amount_true_partial_deposit(self):
        """ Only the portion paid before the invoice date counts as a prepayment. """
        invoice = self._init_invoice_with_amount('out_invoice', invoice_date='2024-10-10', amount=1000)
        self._reconcile_invoice_with_payment(invoice, 200, '2024-10-05')
        self._reconcile_invoice_with_payment(invoice, 800, '2024-10-10')

        prepaid_amount, payable_amount = self._get_prepaid_and_payable_amounts(invoice)
        self.assertEqual(prepaid_amount, 200.0)
        self.assertEqual(payable_amount, 800.0)

    def test_24_prepaid_amount_full_advance_payment_override(self):
        """ A full advanced payment should not be considered as prepayment. """
        invoice = self._init_invoice_with_amount('out_invoice', invoice_date='2024-10-10', amount=1000)
        self._reconcile_invoice_with_payment(invoice, 1000, '2024-10-01')

        prepaid_amount, payable_amount = self._get_prepaid_and_payable_amounts(invoice)
        self.assertEqual(prepaid_amount, 0.0)
        self.assertEqual(payable_amount, 1000.0)

    def test_25_prepaid_amount_foreign_currency_true_partial_deposit(self):
        """ Same as test_23, but the invoice is in a foreign currency; the prepaid amount must stay expressed
        in the invoice currency. """
        foreign_currency = self.other_currency
        invoice = self._init_invoice_with_amount(
            'out_invoice', invoice_date='2017-10-10', amount=1000, currency=foreign_currency,
        )
        self._reconcile_invoice_with_payment(invoice, 200, '2017-10-05', currency=foreign_currency)
        self._reconcile_invoice_with_payment(invoice, 800, '2017-10-10', currency=foreign_currency)

        prepaid_amount, payable_amount = self._get_prepaid_and_payable_amounts(invoice)
        self.assertEqual(prepaid_amount, 200.0)
        self.assertEqual(payable_amount, 800.0)

    def test_26_prepaid_amount_foreign_currency_full_advance_payment_override(self):
        """ Same as test_24, but the invoice is in a foreign currency. """
        foreign_currency = self.other_currency
        invoice = self._init_invoice_with_amount(
            'out_invoice', invoice_date='2017-10-10', amount=1000, currency=foreign_currency,
        )
        self._reconcile_invoice_with_payment(invoice, 1000, '2017-10-01', currency=foreign_currency)

        prepaid_amount, payable_amount = self._get_prepaid_and_payable_amounts(invoice)
        self.assertEqual(prepaid_amount, 0.0)
        self.assertEqual(payable_amount, 1000.0)

    def test_27_prepaid_amount_excludes_exchange_difference(self):
        """ A prepayment reconciled at a different exchange rate than the invoice generates a separate
        exchange difference entry. That entry must not be counted as part of the prepaid amount, which
        should only reflect the actual amount paid in advance, expressed in invoice currency. """
        foreign_currency = self.other_currency
        # invoice_date falls under the 2017 rate (2.0), the payment under the 2016 rate (3.0):
        # same amount in foreign currency, different amount once converted to company currency.
        invoice = self._init_invoice_with_amount(
            'out_invoice', invoice_date='2017-10-10', amount=1000, currency=foreign_currency,
        )
        self._reconcile_invoice_with_payment(invoice, 200, '2016-10-05', currency=foreign_currency)

        prepaid_amount, payable_amount = self._get_prepaid_and_payable_amounts(invoice)
        self.assertEqual(prepaid_amount, 200.0)
        self.assertEqual(payable_amount, 800.0)

    def test_28_prepaid_amount_excludes_cash_basis_moves(self):
        """ When the invoice has a cash basis (tax on payment) tax, reconciling it with a payment also
        generates a separate cash basis journal entry. That entry must not be counted as part of the
        prepaid amount. """
        self.company_data['company'].tax_exigibility = True
        cash_basis_transition_account = self.safe_copy(self.company_data['default_account_tax_sale'])
        cash_basis_transition_account.reconcile = True
        cash_basis_tax = self.env['account.tax'].create({
            'name': 'cash basis 15%',
            'type_tax_use': 'sale',
            'amount': 15,
            'tax_exigibility': 'on_payment',
            'cash_basis_transition_account_id': cash_basis_transition_account.id,
        })
        invoice = self._init_invoice_with_amount(
            'out_invoice', invoice_date='2024-10-10', amount=1000, taxes=cash_basis_tax,
        )
        self._reconcile_invoice_with_payment(invoice, 200, '2024-10-05')
        self._reconcile_invoice_with_payment(invoice, 950, '2024-10-10')

        prepaid_amount, payable_amount = self._get_prepaid_and_payable_amounts(invoice)
        self.assertEqual(prepaid_amount, 200.0)
        self.assertEqual(payable_amount, 950.0)

    def test_29_prepaid_amount_excludes_credit_note(self):
        """ A credit note reconciled against the invoice is not a prepayment: it is reported to LHDN as its
        own separate document, and must not also be counted as a prepaid amount on the invoice. """
        invoice = self._init_invoice_with_amount('out_invoice', invoice_date='2024-10-10', amount=1000)
        self._reconcile_invoice_with_credit_note(invoice, 200, '2024-10-05')

        prepaid_amount, payable_amount = self._get_prepaid_and_payable_amounts(invoice)
        self.assertEqual(prepaid_amount, 0.0)
        self.assertEqual(payable_amount, 1000.0)

    @freeze_time("2024-07-15 10:00:00")
    def test_30_bill_reference_length(self):
        """
        On self billed documents, the bill reference is used as the InternalID (cbc:ID), which MyInvois
        limits to 50 characters. A longer reference must be caught here instead of failing at submission.
        """
        bill = self.init_invoice(
            'in_invoice', partner=self.partner_b, products=self.product_a, taxes=self.purchase_tax, post=True
        )
        bill.ref = 'B' * 51
        myinvois_document = bill._create_myinvois_document()

        _file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertTrue(any('50 characters' in error for error in errors))

        # A reference of exactly 50 characters is within the limit.
        bill.ref = 'B' * 50
        _file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)

    @freeze_time("2024-07-15 10:00:00")
    def test_31_delivery_party_is_shipping_address(self):
        """ The shipping recipient (Delivery/DeliveryParty) is the delivery address of the invoice. """
        delivery_address = self.env['res.partner'].create({
            'name': 'Warehouse',
            'type': 'delivery',
            'parent_id': self.partner_a.id,
            'street': 'that warehouse street, 7',
            'city': 'Other city',
            'state_id': self.env.ref('base.state_my_jhr').id,
            'country_id': self.env.ref('base.my').id,
        })
        invoice = self.init_invoice('out_invoice', taxes=self.company_data['default_tax_sale'], products=self.product_a)
        invoice.partner_shipping_id = delivery_address
        invoice.action_post()
        myinvois_document = invoice._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)
        root = etree.fromstring(file)
        self._assert_node_values(root, 'cac:Delivery/cac:DeliveryParty/cac:PostalAddress/cac:AddressLine/cbc:Line', 'that warehouse street, 7')
        self._assert_node_values(root, 'cac:Delivery/cac:DeliveryParty/cac:PartyIdentification/cbc:ID[@schemeID="TIN"]', 'C2584563201')

    @freeze_time("2024-07-15 10:00:00")
    def test_32_payable_amount_with_cash_rounding(self):
        """ Total Payable Amount = Total Including Tax - Pre-Payment Amount + Rounding Amount. """
        cash_rounding = self.env['account.cash.rounding'].create({
            'name': 'Round to 1.00',
            'rounding': 1.0,
            'strategy': 'add_invoice_line',
            'rounding_method': 'HALF-UP',
            'profit_account_id': self.company_data['default_account_revenue'].id,
            'loss_account_id': self.company_data['default_account_expense'].id,
        })
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'invoice_date': '2024-07-15',
            'invoice_cash_rounding_id': cash_rounding.id,
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
                'price_unit': 100.30,
                'tax_ids': [Command.set(self.company_data['default_tax_sale'].ids)],
            })],
        })
        invoice.action_post()
        myinvois_document = invoice._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)
        root = etree.fromstring(file)
        self._assert_node_values(root, 'cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount', '110.33')
        self._assert_node_values(root, 'cac:LegalMonetaryTotal/cbc:PayableRoundingAmount', '-0.33')
        self._assert_node_values(root, 'cac:LegalMonetaryTotal/cbc:PayableAmount', '110.00')

    @freeze_time("2024-07-15 10:00:00")
    def test_33_line_subtotal_before_discount(self):
        """ The Subtotal of a line (ItemPriceExtension) is Unit Price * Quantity, before its discount. """
        invoice = self.init_invoice('out_invoice', taxes=self.company_data['default_tax_sale'], products=self.product_a)
        invoice.invoice_line_ids.write({'quantity': 2, 'discount': 10})
        invoice.action_post()
        myinvois_document = invoice._create_myinvois_document()

        file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertFalse(errors)
        root = etree.fromstring(file)
        self._assert_node_values(root, 'cac:InvoiceLine/cac:Price/cbc:PriceAmount', '1000.0')
        self._assert_node_values(root, 'cac:InvoiceLine/cac:ItemPriceExtension/cbc:Amount', '2000.00')
        self._assert_node_values(root, 'cac:InvoiceLine/cac:AllowanceCharge/cbc:Amount', '200.00')
        self._assert_node_values(root, 'cac:InvoiceLine/cbc:LineExtensionAmount', '1800.00')

    @freeze_time("2024-07-15 10:00:00")
    def test_34_missing_phone_number(self):
        """ A partner without phone number is reported as such, not as a badly formatted one. """
        self.partner_a.phone = False
        invoice = self.init_invoice('out_invoice', taxes=self.company_data['default_tax_sale'], products=self.product_a, post=True)
        myinvois_document = invoice._create_myinvois_document()

        _file, errors = myinvois_document._myinvois_generate_xml_file()
        self.assertTrue(any("phone number is missing" in error for error in errors))
        self.assertFalse(any("E.164" in error for error in errors))

    def _assert_node_values(self, root, node_path, text, attributes=None):
        node = root.xpath(node_path, namespaces=NS_MAP)

        assert node, f'The requested node has not been found: {node_path}'

        # Ensure that we don't have duplicated nodes. As of writing, all tested nodes are expected to exist only once in the result.
        node = root.xpath(node_path, namespaces=NS_MAP)
        self.assertEqual(len(node), 1, f"The node {node[0].tag} has been found {len(node)} time in the file")

        self.assertEqual(
            node[0].text,
            text,
        )
        if attributes:
            for attribute, value in attributes.items():
                self.assertEqual(
                    node[0].attrib[attribute],
                    value,
                )
