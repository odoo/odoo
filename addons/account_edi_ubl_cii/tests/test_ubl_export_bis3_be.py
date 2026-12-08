from unittest.mock import patch

from odoo import Command, fields
from lxml import etree
from odoo.addons.account_edi_ubl_cii.tests.common import TestUblBis3Common, TestUblCiiBECommon
from odoo.addons.base.tests.files import DOCX_RAW, XLSX_RAW

from odoo.exceptions import ValidationError
from odoo.tests import tagged

UBL_NS = {
    'cac': "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    'cbc': "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}


@tagged('post_install_l10n', 'post_install', '-at_install', *TestUblBis3Common.extra_tags)
class TestUblExportBis3BE(TestUblBis3Common, TestUblCiiBECommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def subfolders(cls):
        subfolder_format, _subfolder_document, subfolder_country = super().subfolders()
        return subfolder_format, 'invoice', subfolder_country

    def test_invoice_item_description_name(self):
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(
            lst_price=100.0,
            default_code='P123',
            barcode='1234567890123',
            taxes_id=tax_21,
        )
        invoice = self._create_invoice_one_line(
            product_id=product,
            name='Description of the product',
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_item_description_name')

    def test_ubl_line_without_product_name(self):
        """ Test that an invoice line with an empty name correctly generates an error instead of a traceback. """
        invoice = self._create_invoice_one_line(product_id=False)
        invoice.invoice_line_ids.name = ""
        invoice.action_post()
        _xml_content, errors = self.env['account.edi.xml.ubl_bis3']._export_invoice(invoice)
        self.assertTrue(
            any("Line 1: Item name is missing" in str(err) for err in errors),
            f"Expected constraint error for missing item name was not found. Actual errors: {errors}"
        )

    def test_invoice_en16931_length_caps(self):
        """ EN16931 caps the address lines to 255 characters, the postal code to 10 and the Item name (BT-153) to 255.
        The terms and conditions are exported as the Note (BT-22).
        """
        self.partner_be.write({'street': 'S' * 300, 'street2': 'A' * 300, 'city': 'C' * 300, 'zip': '1' * 15})
        invoice = self._create_invoice_one_line(
            product_id=False,
            name='L' * 300,
            price_unit=100.0,
            tax_ids=self.percent_tax(21.0),
            partner_id=self.partner_be,
            narration='N' * 1500,
            post=True,
        )
        xml_content, errors = self.env['account.edi.xml.ubl_bis3']._export_invoice(invoice)
        self.assertFalse(errors)
        xml_tree = etree.fromstring(xml_content)
        self.assertTrue(xml_tree.findtext('./cbc:Note', namespaces=UBL_NS).startswith('N' * 1024))
        self.assertEqual(xml_tree.findtext('./cac:InvoiceLine/cac:Item/cbc:Name', namespaces=UBL_NS), 'L' * 255)
        customer_address = xml_tree.find('./cac:AccountingCustomerParty/cac:Party/cac:PostalAddress', UBL_NS)
        self.assertEqual(customer_address.findtext('./cbc:StreetName', namespaces=UBL_NS), 'S' * 255)
        self.assertEqual(customer_address.findtext('./cbc:AdditionalStreetName', namespaces=UBL_NS), 'A' * 255)
        self.assertEqual(customer_address.findtext('./cbc:CityName', namespaces=UBL_NS), 'C' * 255)
        self.assertEqual(customer_address.findtext('./cbc:PostalZone', namespaces=UBL_NS), '1' * 10)

    def test_invoice_line_zero_quantity_not_missing(self):
        """
        [IBR-022] Generic PINT constraint (defined on account.edi.ubl_pint, inherited by BIS3
        for EU invoices as well as by non-EU PINT CIUS such as MY/SG/JP/ANZ): a quantity of 0.0 is
        a valid value and must not block the invoice export nor be dropped from the XML.
        """
        product = self._create_product(lst_price=100.0, taxes_id=self.tax_sale_a)
        invoice = self._create_invoice_one_line(
            product_id=product,
            quantity=0.0,
            partner_id=self.partner_be,
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self.assertTrue(
            invoice.ubl_cii_xml_file,
            "Invoice export should not be blocked by a line with quantity 0.0 [IBR-022]"
        )

        xml_tree = etree.fromstring(invoice.ubl_cii_xml_file.content)
        invoiced_quantity = xml_tree.find('.//{*}InvoicedQuantity')
        self.assertIsNotNone(invoiced_quantity)
        self.assertEqual(invoiced_quantity.text, '0.0')

    def test_invoice_buyer_reference_uses_partner_ref(self):
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=100.0, taxes_id=tax_21)

        customer_company = self.partner_be
        customer_contact = self._create_partner(name='Customer contact 1', parent_id=customer_company.id, country_code='BE', ref='CONTACT-REF')
        customer_contact_no_ref = self._create_partner(name='Customer contact 2', parent_id=customer_company.id, country_code='BE')
        customer_company.ref = 'PARENT-REF'

        # The contact's own reference wins; without one, the commercial partner's reference is used.
        for partner, expected_ref in ((customer_contact, 'CONTACT-REF'), (customer_contact_no_ref, 'PARENT-REF')):
            invoice = self._create_invoice_one_line(
                product_id=product,
                partner_id=partner,
                post=True,
            )
            xml = self.env['account.edi.xml.ubl_bis3']._export_invoice(invoice)[0]
            xml_tree = etree.fromstring(xml)
            self.assertEqual(xml_tree.findtext('.//{*}BuyerReference'), expected_ref)

    def test_invoice_payee_financial_account(self):
        self.env.company.bank_ids[0].write({
            'bank_name': 'KBC',
            'bank_bic': 'KREDBEBB',
        })

        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=100.0, taxes_id=tax_21)
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_payee_financial_account')

    def test_invoice_payment_mandate_active(self):
        self.ensure_installed('account_sepa_direct_debit')
        self.env.company.sdd_creditor_identifier = 'BE30ZZZ300D000000042'
        self._create_sdd_mandate(
            partner=self.partner_be,
            account_number='BE68539007547034',
            end_date=fields.Date.add(fields.Date.today(), days=5),
        )
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=100.0, taxes_id=tax_21)
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_payment_mandate_active')

    def test_invoice_payment_mandate_expired(self):
        self.ensure_installed('account_sepa_direct_debit')
        self.env.company.sdd_creditor_identifier = 'BE30ZZZ300D000000042'
        self._create_sdd_mandate(
            partner=self.partner_be,
            account_number='BE68539007547034',
            start_date=fields.Date.subtract(fields.Date.today(), days=3),
            end_date=fields.Date.subtract(fields.Date.today(), days=1),
        )
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=100.0, taxes_id=tax_21)
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_payment_mandate_expired')

    def test_invoice_negative_price_unit(self):
        """ Ensure the price_unit and the quantity sign are inversed during the generation of the
        xml because 'PriceAmount' cannot be negative.
        """
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(taxes_id=tax_21)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(product_id=product, price_unit=100.0),
                self._prepare_invoice_line(product_id=product, price_unit=-10.0),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_negative_price_unit')

    def test_invoice_price_unit_more_decimals(self):
        tax_21 = self.percent_tax(21.0)
        decimal_precision = self.env['decimal.precision'].search([('name', '=', 'Product Price')], limit=1)
        decimal_precision.digits = 4
        product = self._create_product(lst_price=0.4567, taxes_id=tax_21)
        invoice = self._create_invoice_one_line(
            product_id=product,
            quantity=10000.0,
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_price_unit_more_decimals')

    def test_invoice_BR_CO_10_line_extension_amount_sum_lines(self):
        """ [BR_CO_10] Sum of Invoice line net amount (BT-106) = Σ Invoice line net amount (BT-131). """
        tax_21 = self.percent_tax(21.0)
        decimal_precision = self.env['decimal.precision'].search([('name', '=', 'Product Price')], limit=1)
        decimal_precision.digits = 4
        product = self._create_product(lst_price=0.4567, taxes_id=tax_21)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(product_id=product),
                self._prepare_invoice_line(product_id=product),
                self._prepare_invoice_line(product_id=product),
                self._prepare_invoice_line(product_id=product),
                self._prepare_invoice_line(product_id=product),
                self._prepare_invoice_line(product_id=product),
                self._prepare_invoice_line(product_id=product, price_unit=1000.45),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_BR_CO_10_line_extension_amount_sum_lines')

    def test_invoice_PEPPOL_EN16931_R120_line_extension_amount_huge_number_of_decimals(self):
        """ [PEPPOL-EN16931-R120]-Invoice line net amount MUST equal (Invoiced quantity * (Item net price/item price base quantity)
        + Sum of invoice line charge amount - sum of invoice line allowance amount
        """
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=0.01110515963896, taxes_id=tax_21)
        invoice = self._create_invoice_one_line(
            product_id=product,
            quantity=278362.5,
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_PEPPOL_EN16931_R120_line_extension_amount_huge_number_of_decimals')

    def test_invoice_PEPPOL_EN16931_R040_allowance_amount_base_amount_percentage(self):
        """ [PEPPOL-EN16931-R040] Allowance/charge amount must equal base amount * percentage/100 if base amount and percentage exist. """
        self.env.company.tax_calculation_rounding_method = 'round_globally'
        tax_6 = self.percent_tax(6.0, price_include_override='tax_included')
        tax_21 = self.percent_tax(21.0, price_include_override='tax_included')
        lines_data = [
            (10.0, 17.95, tax_6), (10.0, 9.95, tax_6), (10.0, 9.95, tax_6), (10.0, 9.95, tax_6), (10.0, 9.95, tax_6),
            (10.0, 9.95, tax_6), (10.0, 18.95, tax_21), (10.0, 19.95, tax_6), (10.0, 15.95, tax_6), (10.0, 15.95, tax_6),
            (10.0, 12.50, tax_6), (10.0, 12.50, tax_6), (10.0, 15.95, tax_6), (1.0, 15.95, tax_6), (10.0, 15.95, tax_6),
            (10.0, 15.95, tax_6), (6.0, 14.95, tax_6), (10.0, 15.95, tax_6), (10.0, 19.95, tax_6), (6.0, 15.95, tax_6),
            (10.0, 7.95, tax_6), (10.0, 7.95, tax_6), (10.0, 7.95, tax_6), (10.0, 6.95, tax_6), (10.0, 6.95, tax_6),
            (10.0, 15.95, tax_6), (10.0, 8.95, tax_6),
        ]
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(product_id=self.product_a, quantity=quantity, price_unit=price_unit, discount=52.3, tax_ids=tax)
                for quantity, price_unit, tax in lines_data
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        xml_tree = etree.fromstring(invoice.ubl_cii_xml_file.content)
        for line_node in xml_tree.findall('./{*}InvoiceLine'):
            allowance_node = line_node.find('./{*}AllowanceCharge')
            base_amount = float(allowance_node.findtext('./{*}BaseAmount'))
            percentage = float(allowance_node.findtext('./{*}MultiplierFactorNumeric'))
            amount = float(allowance_node.findtext('./{*}Amount'))
            self.assertLessEqual(abs(base_amount * percentage / 100.0 - amount), 0.02, f"R040 failed on line {line_node.findtext('./{*}ID')}")

    def test_invoice_price_amount_rounding_precision_with_price_included_taxes(self):
        tax_21 = self.percent_tax(21.0, price_include_override='tax_included')
        product = self._create_product(lst_price=1039.99, taxes_id=tax_21)
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_price_amount_rounding_precision_with_price_included_taxes')

    def test_invoice_price_amount_rounding_precision_with_price_included_taxes_plus_free_product(self):
        tax_6 = self.percent_tax(6.0, price_include_override='tax_included')
        tax_21 = self.percent_tax(21.0, price_include_override='tax_included')
        product_1 = self._create_product(lst_price=0.0, taxes_id=tax_6)
        product_2 = self._create_product(lst_price=1.45, taxes_id=tax_21)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(product_id=product_1, quantity=20.0, name="Miel des Cabanes - 250gr"),
                self._prepare_invoice_line(product_id=product_2, quantity=50.0, name="Conditionnement spécial - pots de 50gr"),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_price_amount_rounding_precision_with_price_included_taxes_plus_free_product')

    def test_invoice_tax_exempt(self):
        tax_0 = self.percent_tax(0.0)
        product = self._create_product(lst_price=990.0, taxes_id=tax_0)
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_tax_exempt')

    def test_invoice_tax_withholding(self):
        tax_21 = self.percent_tax(21.0)
        tax_minus_10_67 = self.percent_tax(-10.67)
        product = self._create_product(lst_price=1000.0, taxes_id=tax_21 + tax_minus_10_67)
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_tax_withholding')

    def test_invoice_BR_S_08_tax_subtotal_taxable_amount(self):
        """ [BR-S-08] For each different value of VAT category rate (BT-119) where the VAT category code (BT-118) is "Standard rated",
        the VAT category taxable amount (BT-116) in a VAT breakdown (BG-23) shall equal the sum of Invoice line net amounts (BT-131)
        plus the sum of document level charge amounts (BT-99) minus the sum of document level allowance amounts (BT-92)
        where the VAT category code (BT-151, BT-102, BT-95) is "Standard rated" and the VAT rate (BT-152, BT-103, BT-96)
        equals the VAT category rate (BT-119)

        Note: There is a tolerance of 1 euro for the delta. This test is only producing a difference of 0.01 so,
        technically, the xml is still valid.
        """
        tax_recupel = self.fixed_tax(1.254, name="RECUPEL", include_base_amount=True)
        tax_auvibel = self.fixed_tax(1.254, name="AUVIBEL", include_base_amount=True)
        tax_21 = self.percent_tax(21.0)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=100.0,
                    tax_ids=tax_recupel + tax_21,
                ),
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=100.0,
                    tax_ids=tax_auvibel + tax_21,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_BR_S_08_tax_subtotal_taxable_amount')

    def test_invoice_allowance_charge_fixed_tax_recycling_contribution(self):
        """ Ensure the recycling contribution taxes are turned into allowance/charges at the document line level. """
        tax_recupel = self.fixed_tax(1.0, name="RECUPEL", include_base_amount=True)
        tax_auvibel = self.fixed_tax(2.0, name="AUVIBEL", include_base_amount=True)
        tax_bebat = self.fixed_tax(3.0, name="BEBAT", include_base_amount=True)
        tax_21 = self.percent_tax(21.0)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=99.0,
                    tax_ids=tax_recupel + tax_21,
                ),
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=98.0,
                    quantity=4.0,
                    discount=25.0,
                    tax_ids=tax_auvibel + tax_21,
                ),
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=97.0,
                    tax_ids=tax_bebat + tax_21,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_allowance_charge_fixed_tax_recycling_contribution')

    def test_invoice_allowance_charge_custom_tax_recycling_contribution(self):
        """ Ensure the recycling contribution taxes are turned into allowance/charges at the document line level. """
        tax_recupel = self.python_tax("quantity * 1.0", name="RECUPEL", include_base_amount=True)
        tax_auvibel = self.python_tax("quantity * 2.0", name="AUVIBEL", include_base_amount=True)
        tax_21 = self.percent_tax(21.0)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=99.0,
                    tax_ids=tax_recupel + tax_21,
                ),
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=98.0,
                    quantity=4.0,
                    discount=25.0,
                    tax_ids=tax_auvibel + tax_21,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_allowance_charge_custom_tax_recycling_contribution')

    def test_invoice_fixed_tax_emptying_turned_as_extra_invoice_lines(self):
        """ Ensure the emptying taxes (a.k.a 'vidange') are turned into extra invoice lines inside the xml. """
        tax_emptying = self.fixed_tax(0.10, name="Vidange")
        tax_21 = self.percent_tax(21.0)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=100.0,
                    quantity=4.0,
                    tax_ids=tax_emptying + tax_21,
                ),
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=100.0,
                    quantity=1.0,
                    tax_ids=tax_emptying + tax_21,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_fixed_tax_emptying_turned_as_extra_invoice_lines')

    def test_invoice_multiple_fixed_tax_emptying_turned_as_extra_invoice_lines(self):
        tax_emptying_1 = self.fixed_tax(0.1, name="Vidange")
        tax_emptying_2 = self.fixed_tax(0.2, name="Vidange x2")
        tax_21 = self.percent_tax(21.0)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=20.0,
                    quantity=2.0,
                    tax_ids=tax_emptying_1 + tax_21,
                ),
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=0.0,
                    quantity=-4.0,
                    tax_ids=tax_emptying_1 + tax_21,
                ),
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=40.0,
                    quantity=2.0,
                    tax_ids=tax_emptying_2 + tax_21,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_multiple_fixed_tax_emptying_turned_as_extra_invoice_lines')

    def test_invoice_with_fixed_tax_on_negative_line(self):
        """ CASE 5: simple invoice with a recupel tax, with one negative line.
        1) Subtotal (price without taxes): (10+1) * 5 + (10+1) * -3 = 22.00
        2) Taxes:
            - recupel = 5 - 3 = 2
            - VAT = (20 + 2) * 0.21 = 4.62
        3) Total = 20 + 2 + 4.62 = 26.62
        """
        tax_emptying = self.fixed_tax(1.0, name="RECUPEL", include_base_amount=True)
        tax_21 = self.percent_tax(21.0)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=10.0,
                    quantity=5.0,
                    tax_ids=tax_emptying + tax_21,
                ),
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=10.0,
                    quantity=-3.0,
                    tax_ids=tax_emptying + tax_21,
                ),
            ],
            post=True,
        )
        self.assertEqual(invoice.amount_total, 26.62)
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_with_fixed_tax_on_negative_line')

    def test_invoice_custom_tax_emptying_turned_as_extra_invoice_lines(self):
        """ Ensure the emptying taxes (a.k.a 'vidange') are turned into extra invoice lines inside the xml. """
        tax_emptying = self.python_tax("quantity * 0.10", name="Vidange")
        tax_21 = self.percent_tax(21.0)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=100.0,
                    quantity=4.0,
                    tax_ids=tax_emptying + tax_21,
                ),
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=100.0,
                    quantity=1.0,
                    tax_ids=tax_emptying + tax_21,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        # Same output as with a fixed emptying tax.
        self._assert_invoice_ubl_file(invoice, 'test_invoice_fixed_tax_emptying_turned_as_extra_invoice_lines')

    def test_invoice_fixed_tax_emptying_return_turned_as_extra_invoice_lines(self):
        """ Ensure the emptying taxes (a.k.a 'vidange') works on line with negative quantity for when the clients return the 'vidange'."""
        tax_emptying = self.fixed_tax(1.0, name="Vidange")
        tax_21 = self.percent_tax(21.0)
        tax_0 = self.percent_tax(0)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=5.0,
                    quantity=2.0,
                    tax_ids=tax_emptying + tax_21,
                ),
                # line with price zero used for returning 'vidange'.
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=0.0,
                    quantity=-1.0,
                    tax_ids=tax_emptying + tax_0,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_fixed_tax_emptying_return_turned_as_extra_invoice_lines')

    def test_invoice_with_discount_and_fixed_tax_emptying_return(self):
        """ Ensure the emptying taxes (a.k.a 'vidange') works on line with negative quantity for when the clients return the 'vidange'."""
        tax_emptying = self.fixed_tax(1.0, name="Vidange")
        tax_21 = self.percent_tax(21.0)
        tax_0 = self.percent_tax(0)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=5.0,
                    quantity=2.0,
                    discount=10.0,
                    tax_ids=tax_emptying + tax_21,
                ),
                # line with price zero used for returning 'vidange'.
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=0.0,
                    quantity=-2.0,
                    tax_ids=tax_emptying + tax_0,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_with_discount_and_fixed_tax_emptying_return')

    def test_invoice_manual_tax_amount(self):
        tax_12 = self.percent_tax(12.0)
        tax_21 = self.percent_tax(21.0)
        product_1 = self._create_product(lst_price=200.0, taxes_id=tax_21)
        product_2 = self._create_product(lst_price=100.0, taxes_id=tax_12)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(product_id=product_1),
                self._prepare_invoice_line(product_id=product_1),
                self._prepare_invoice_line(product_id=product_2),
                self._prepare_invoice_line(product_id=product_2),
            ],
        )
        tax_line_21 = invoice.line_ids.filtered(lambda aml: aml.tax_line_id == tax_21)
        tax_line_12 = invoice.line_ids.filtered(lambda aml: aml.tax_line_id == tax_12)
        invoice.write({'line_ids': [
            Command.update(tax_line_21.id, {'amount_currency': tax_line_21.amount_currency + 0.01}),
            Command.update(tax_line_12.id, {'amount_currency': tax_line_12.amount_currency - 0.01}),
        ]})
        invoice.action_post()

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_manual_tax_amount')

    def test_invoice_early_pay_discount_multiple_taxes(self):
        tax_6 = self.percent_tax(6.0)
        tax_21 = self.percent_tax(21.0)
        mixed_early_payment_term = self._create_mixed_early_payment_term()
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_payment_term_id=mixed_early_payment_term.id,
            invoice_line_ids=[
                self._prepare_invoice_line(product_id=self.product_a, price_unit=200.0, tax_ids=tax_6),
                self._prepare_invoice_line(product_id=self.product_a, price_unit=2400.0, tax_ids=tax_21),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_early_pay_discount_multiple_taxes')

    def test_invoice_early_pay_discount_with_recycling_contribution_tax(self):
        tax_recupel = self.fixed_tax(1.0, name="RECUPEL", include_base_amount=True)
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=99.0, taxes_id=tax_recupel + tax_21)
        mixed_early_payment_term = self._create_mixed_early_payment_term()
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            invoice_payment_term_id=mixed_early_payment_term.id,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_early_pay_discount_with_recycling_contribution_tax')

    def test_invoice_early_pay_discount_with_discount_on_lines(self):
        tax_21 = self.percent_tax(21.0)
        mixed_early_payment_term = self._create_mixed_early_payment_term()
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_payment_term_id=mixed_early_payment_term.id,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=price_unit,
                    quantity=quantity,
                    discount=discount,
                    tax_ids=tax_21,
                )
                for quantity, price_unit, discount in (
                    (20.0, 180.75, 41.0),
                    (480.0, 25.80, 41.0),
                    (3.0, 532.5, 39.0),
                    (3.0, 74.25, 39.0),
                    (3.0, 369.0, 39.0),
                    (5.0, 79.5, 39.0),
                    (5.0, 107.5, 39.0),
                    (5.0, 160.0, 39.0),
                    (5.0, 276.75, 39.0),
                    (60.0, 8.32, 39.0),
                    (60.0, 8.32, 39.0),
                    (12.0, 37.65, 39.0),
                    (12.0, 89.4, 39.0),
                    (12.0, 149.4, 39.0),
                    (6.0, 124.8, 39.0),
                    (1.0, 253.2, 39.0),
                    (12.0, 48.3, 39.0),
                    (20.0, 34.8, 39.0),
                    (10.0, 48.3, 39.0),
                    (10.0, 72.0, 39.0),
                    (5.0, 96.0, 39.0),
                    (3.0, 115.5, 39.0),
                    (4.0, 50.75, 39.0),
                    (30.0, 21.37, 39.0),
                    (3.0, 40.8, 39.0),
                    (3.0, 40.8, 39.0),
                    (3.0, 39.0, 39.0),
                    (-1.0, 1337.83, 0.0),
                )
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_early_pay_discount_with_discount_on_lines')

    def test_invoice_early_pay_discount_with_0_tax(self):
        mixed_early_payment_term = self._create_mixed_early_payment_term()
        invoice = self._create_invoice_one_line(
            partner_id=self.partner_be,
            product_id=self.product_a,
            invoice_payment_term_id=mixed_early_payment_term.id,
            tax_ids=self.percent_tax(0.0),
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_early_pay_discount_with_0_tax')

    def test_invoice_early_pay_discount_zero_amount(self):
        invoice = self._create_invoice_one_line(
            partner_id=self.partner_be,
            product_id=self.product_a,
            price_unit=0.0,
            tax_ids=self.percent_tax(21.0),
            invoice_payment_term_id=self._create_mixed_early_payment_term(),
            invoice_date="2026-05-12",
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_early_pay_discount_zero_amount')

    def test_invoice_with_global_discount_line_sale_order(self):
        self.ensure_installed('sale')

        tax_21 = self.percent_tax(21.0)
        product_a = self._create_product(name='product_a', lst_price=1000, taxes_id=tax_21)
        self.env.user.group_ids |= self.env.ref('sales_team.group_sale_salesman')
        sale_order = self._create_sale_order_one_line(
            partner_id=self.partner_be.id,
            product_id=product_a,
        )
        self._apply_sale_order_discount(sale_order, 'percent', 10)  # Global Discount of 10%
        invoice = self._create_final_invoice(sale_order, post=True)
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_with_global_discount_line_sale_order')

    def test_invoice_cash_rounding_add_invoice_line(self):
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=1039.99, taxes_id=tax_21)
        cash_rounding = self._create_add_invoice_line_cash_rounding()
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            invoice_cash_rounding_id=cash_rounding,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_cash_rounding_add_invoice_line')

        # The cash rounding line gets no tax category, in PINT itself and not only in the exported file:
        # BIS3 also inherits the EN 16931 since another format could be excluding the line by itself.
        vals = {'customer': self.partner_be, 'supplier': self.env.company.partner_id}
        currency = self.env.company.currency_id
        grouping_key = self.env['account.edi.ubl_pint']._ubl_default_tax_category_grouping_key
        self.assertTrue(grouping_key({'special_type': False}, None, vals, currency))
        self.assertFalse(grouping_key({'special_type': 'cash_rounding'}, None, vals, currency))

    def test_invoice_cash_rounding_biggest_tax(self):
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=1039.99, taxes_id=tax_21)
        cash_rounding = self._create_biggest_tax_cash_rounding()
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            invoice_cash_rounding_id=cash_rounding,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_cash_rounding_biggest_tax')

    def test_invoice_tax_currency_code_tax_totals_foreign_currency(self):
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=1039.99, taxes_id=tax_21)
        foreign_currency = self.setup_other_currency('RON')
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            currency_id=foreign_currency,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_tax_currency_code_tax_totals_foreign_currency')

    def test_invoice_sent_to_partner_with_gln(self):
        self.partner_be.global_location_number = '9780471117094'

        tax_21 = self.percent_tax(21.0)
        product = self._create_product(
            lst_price=100.0,
            taxes_id=tax_21,
        )
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_sent_to_partner_with_gln')

    def test_invoice_send_generates_xml_once(self):
        """ Embedding the PDF in the UBL must neither compute its export values nor render it a second time. """
        invoice = self._create_invoice_one_line(product_id=self.product_a, partner_id=self.partner_be, post=True)
        builder_class = self.env.registry['account.edi.xml.ubl_bis3']
        init_invoice_export_values = builder_class._init_invoice_export_values
        render_invoice = builder_class._render_invoice
        with (
            patch.object(
                builder_class,
                '_init_invoice_export_values',
                autospec=True,
                side_effect=init_invoice_export_values,
            ) as mock_init_invoice_export_values,
            patch.object(builder_class, '_render_invoice', autospec=True, side_effect=render_invoice) as mock_render_invoice,
        ):
            self._generate_invoice_ubl_file(invoice)

        self.assertEqual(mock_init_invoice_export_values.call_count, 1)
        self.assertEqual(mock_render_invoice.call_count, 1)
        xml_tree = etree.fromstring(invoice.ubl_cii_xml_file.content)
        self.assertEqual(
            xml_tree.findtext('./cac:AdditionalDocumentReference/cbc:ID', namespaces=UBL_NS),
            invoice.invoice_pdf_report_file.filename,
        )

    def test_invoice_send_and_print_additional_documents(self):
        """ Ensure an additional document is added to the UBL under AdditionalDocumentReference. """
        self.ensure_installed('test_base')

        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=1039.99, taxes_id=tax_21)
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )

        # Supported
        xlsx_attachment = self.env['ir.attachment'].create({
            'name': 'xlsx attachment',
            'raw': XLSX_RAW,
            'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        })
        # Not supported
        docx_attachment = self.env['ir.attachment'].create({
            'name': 'docx attachment',
            'raw': DOCX_RAW,
            'mimetype': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        })
        xml_attachment = self.env['ir.attachment'].create({
            'name': 'xml attachment',
            'raw': b"<?xml version='1.0' encoding='UTF-8'?><test/>",
            'mimetype': 'application/xml',
        })
        txt_attachment = self.env['ir.attachment'].create({
            'name': 'txt attachment',
            'raw': b'txt attachment'
        })

        wizard = self._create_account_move_send_wizard_single(invoice, sending_methods=['manual'])
        wizard.mail_attachments_widget = wizard.mail_attachments_widget + [{
            'id': attachment.id,
            'name': attachment.name,
            'mimetype': attachment.mimetype,
            'placeholder': False,
            'manual': True,
        } for attachment in [xlsx_attachment, docx_attachment, xml_attachment, txt_attachment]]
        wizard.action_send_and_print()

        self._assert_invoice_ubl_file(invoice, 'test_invoice_send_and_print_additional_documents')

    def test_invoice_negative_discount_upsell(self):
        """ Ensure a negative discount (upsell) is correctly handled as a Charge
        with the appropriate UNCL 7161 reason code (ADK) instead of an Allowance.
        """
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=5.76, taxes_id=tax_21)
        invoice = self._create_invoice_one_line(
            product_id=product,
            quantity=10.0,
            discount=-1.09,
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_negative_discount_upsell')

    def test_invoice_product_commodity_code_intrastat(self):
        self.ensure_installed('account_intrastat')
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(
            lst_price=10.0,
            taxes_id=tax_21,
            intrastat_code_id=self.env.ref('account_intrastat.commodity_code_2018_25309000'),
        )
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_product_commodity_code_intrastat')

    def test_invoice_product_commodity_code_unspsc(self):
        self.ensure_installed('product_unspsc')
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(
            lst_price=10.0,
            taxes_id=tax_21,
            unspsc_code_id=self.env.ref('product_unspsc.unspsc_code_12141906'),
        )
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_product_commodity_code_unspsc')

    def test_invoice_product_commodity_code_cpv(self):
        self.ensure_installed('l10n_ro_edi')
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(
            lst_price=10.0,
            taxes_id=tax_21,
            cpv_code_id=self.env.ref('l10n_ro_edi.351131100'),
        )
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_product_commodity_code_cpv')

    def _assert_invoice_partner_party_identifiers(self, partner, test_file):
        # Also used by l10n_fr_facturx_chorus_pro.
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=100.0, taxes_id=tax_21)
        invoice = self._create_invoice_one_line(
            product_id=product,
            partner_id=partner,
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, test_file)

    def test_invoice_customer_party_identifiers_partner_be(self):
        # VAT and company registry set.
        # PartyIdentification is filled using the company registry.
        # PartyTaxScheme is filled using the VAT.
        # PartyLegalEntity is filled using the company registry.
        self._assert_invoice_partner_party_identifiers(
            partner=self.partner_be,
            test_file='test_invoice_customer_party_identifiers_partner_be_vat_and_company_registry',
        )

        # With only VAT (no BE_EN typed identifier).
        # PartyIdentification is not there.
        # PartyTaxScheme / PartyLegalEntity are filled using the VAT.
        self.partner_be.additional_identifiers = False
        self._assert_invoice_partner_party_identifiers(
            partner=self.partner_be,
            test_file='test_invoice_customer_party_identifiers_partner_be_vat',
        )

        # With a VAT and a reference.
        # PartyIdentification is filled using the reference.
        # PartyTaxScheme / PartyLegalEntity are filled using the VAT.
        self.partner_be.ref = 'PARTNER_BE'
        self._assert_invoice_partner_party_identifiers(
            partner=self.partner_be,
            test_file='test_invoice_customer_party_identifiers_partner_be_vat_and_ref',
        )

        # No VAT, no ref, only EAS/Endpoint. `routing_identifier` is now an explicit routing override
        # (no longer auto-computed from the other identifiers), so it is set on purpose here.
        # PartyIdentification is not there.
        # PartyTaxScheme is filled using EAS/Endpoint.
        # PartyLegalEntity is filled using the Endpoint only.
        self.partner_be.vat = None
        self.partner_be.ref = None
        self.partner_be.routing_identifier = '0208:0477472701'
        self._assert_invoice_partner_party_identifiers(
            partner=self.partner_be,
            test_file='test_invoice_customer_party_identifiers_partner_be_only_eas_endpoint',
        )

        # Invoice address without any name.
        # PartyIdentification is not there.
        # PartyTaxScheme is filled using EAS/Endpoint.
        # PartyLegalEntity is filled using the Endpoint only.
        self.partner_be.additional_identifiers = {'BE_EN': '0477472701'}
        self.partner_be.vat = 'BE0477472701'
        partner_be_invoice_address = self._create_partner_be(
            name=False,
            type='invoice',
            parent_id=self.partner_be.id,
        )
        self._assert_invoice_partner_party_identifiers(
            partner=partner_be_invoice_address,
            test_file='test_invoice_customer_party_identifiers_partner_be_invoice_address',
        )

        # BE_EN is stored normalized through `_set_additional_identifier`, which
        # uses `be_vat.validate`; a malformed value should be rejected at write time.
        with self.assertRaises(ValidationError):
            self.partner_be.additional_identifiers = {'BE_EN': 'BEWrongOne'}

    def test_invoice_customer_party_identifiers_partner_lu(self):
        # Only VAT is set
        self._assert_invoice_partner_party_identifiers(
            partner=self.partner_lu_dig,
            test_file='test_invoice_customer_party_identifiers_partner_lu_only_vat',
        )

        # VAT + LU_EN identifiers are set.
        self.partner_lu_dig.additional_identifiers = {'LU_EN': "B123456"}
        self._assert_invoice_partner_party_identifiers(
            partner=self.partner_lu_dig,
            test_file='test_invoice_customer_party_identifiers_partner_lu_company_registry',
        )

        self.partner_lu_dig.write({
            'additional_identifiers': None,
            'vat': None,
            'routing_identifier': '9938:LU12345613'
        })
        self._assert_invoice_partner_party_identifiers(
            partner=self.partner_lu_dig,
            test_file='test_invoice_customer_party_identifiers_partner_lu_only_vat',  # should give the same output as if VAT was set (thanks to enrich=True)
        )

    def test_invoice_customer_party_identifiers_partner_nl(self):
        # VAT is set plus a KVK number as EAS/Endpoint.
        # PartyIdentification is not there.
        # PartyTaxScheme is filled using VAT.
        # PartyLegalEntity is filled using the EAS/Endpoint.
        self._assert_invoice_partner_party_identifiers(
            partner=self.partner_nl,
            test_file='test_invoice_customer_party_identifiers_partner_nl_vat_kvk_eas',
        )

        # VAT + a typed NL_OIN identifier: PartyLegalEntity is filled from NL_OIN
        # with schemeID 0190; routing_identifier resolves to the OIN as the routable id.
        self.partner_nl.additional_identifiers = {'NL_OIN': '00000001822477348000'}
        self.partner_nl.routing_identifier = '0190:00000001822477348000'
        self._assert_invoice_partner_party_identifiers(
            partner=self.partner_nl,
            test_file='test_invoice_customer_party_identifiers_partner_nl_vat_oin_eas',
        )

        # VAT used as the routable id (routing_identifier = 9944:NL VAT) but NL_KVK
        # still typed: PartyLegalEntity is filled from NL_KVK with schemeID 0106.
        self.partner_nl.additional_identifiers = {'NL_KVK': '77777677'}
        self.partner_nl.routing_identifier = '9944:NL000099998B57'
        self._assert_invoice_partner_party_identifiers(
            partner=self.partner_nl,
            test_file='test_invoice_customer_party_identifiers_partner_nl_vat_eas_kvk_company_registry',
        )

        # Same with NL_OIN typed (PartyLegalEntity uses NL_OIN, schemeID 0190).
        self.partner_nl.additional_identifiers = {'NL_OIN': '00000001822477348000'}
        self.partner_nl.routing_identifier = '9944:NL000099998B57'
        self._assert_invoice_partner_party_identifiers(
            partner=self.partner_nl,
            test_file='test_invoice_customer_party_identifiers_partner_nl_vat_eas_oin_company_registry',
        )

    def test_invoice_BR_E_08_line_extension_amount(self):
        """ [BR-E-08] In a VAT breakdown (BG-23) where the VAT category code (BT-118) is "Exempt from VAT"
            the VAT category taxable amount (BT-116) shall equal the sum of Invoice line net amounts (BT-131)
            minus the sum of Document level allowance amounts (BT-92) plus the sum of Document level charge
            amounts (BT-99) where the VAT category codes (BT-151, BT-95, BT-102) are "Exempt from VAT".
        """
        tax_0 = self.percent_tax(0.0)
        tax_6 = self.percent_tax(6.0)
        product_1 = self._create_product(lst_price=90.30, taxes_id=tax_0)
        product_2 = self._create_product(lst_price=2.54, taxes_id=tax_6)
        product_3 = self._create_product(lst_price=6.87, taxes_id=tax_6)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(product_id=product_1),
                self._prepare_invoice_line(product_id=product_2, quantity=0.45),
                self._prepare_invoice_line(product_id=product_3, quantity=0.28),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_BR_E_08_line_extension_amount')

    def test_export_sections_as_invoice_lines(self):
        """
        A collapsed section should be exported as invoice lines grouped by tax.
        The order of the cac:InvoiceLine elements should match the order of the lines on the generated PDF.
        """
        tax_12 = self.percent_tax(12.0)
        tax_21 = self.percent_tax(21.0)
        product_1 = self._create_product(lst_price=100, name="product_1")
        product_2 = self._create_product(lst_price=50, name="product_2")
        product_3 = self._create_product(lst_price=200, name="product_3")
        product_4 = self._create_product(lst_price=500, name="product_4")

        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                # This section should be ignored, the product line should be exported instead.
                self._prepare_invoice_line(name="Section 2", display_type='line_section', collapse_composition=False, price_unit=0.0),
                self._prepare_invoice_line(product_id=product_4, tax_ids=[tax_21.id]),
                # This section should be exported twice : one for 12%, other for 21%.
                self._prepare_invoice_line(name="Section 1", display_type='line_section', collapse_composition=True, price_unit=0.0),
                self._prepare_invoice_line(product_id=product_1, tax_ids=[tax_12.id]),
                self._prepare_invoice_line(product_id=product_2, tax_ids=[tax_12.id]),
                self._prepare_invoice_line(product_id=product_3, tax_ids=[tax_21.id]),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_export_sections_as_invoice_lines')

    def test_invoice_customer_license_plate(self):
        """
        Test if vehicle is set on lines, its license plate should be exported in the XML under
        AdditionalItemProperty/Value with AdditionalItemProperty/Name == 'PlateNumber'
        """
        self.ensure_installed('fleet')
        self.env.user.group_ids |= self.env.ref('fleet.fleet_group_manager')
        brand = self.env['fleet.vehicle.model.brand'].create({  # noqa: OLS03001
            'name': 'Test Brand',
        })
        model = self.env['fleet.vehicle.model'].create({  # noqa: OLS03001
            'name': 'Test Model',
            'brand_id': brand.id,
        })
        car = self.env['fleet.vehicle'].create({  # noqa: OLS03001
            'model_id': model.id,
            'license_plate': '1-ABC-123',
        })
        car2 = self.env['fleet.vehicle'].create({  # noqa: OLS03001
            'model_id': model.id,
            'license_plate': '2-DEF-456',
        })
        tax_21 = self.percent_tax(21.0)
        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=200.0,
                    quantity=1.0,
                    tax_ids=tax_21,
                    vehicle_id=car,
                ),
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    price_unit=200.0,
                    quantity=1.0,
                    tax_ids=tax_21,
                    vehicle_id=car2,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_with_vehicle_license_plate')

    def test_export_collapsed_sections_amounts(self):
        """ Test that the amounts of collapsed sections are correctly exported. """
        tax_21 = self.percent_tax(21.0)
        for rounding_method, sections in (
            ('round_globally', [[(10.03, tax_21)], [(10.03, tax_21)]]),
            ('round_per_line', [[(10.03, tax_21), (10.03, tax_21)]]),
        ):
            self.env.company.tax_calculation_rounding_method = rounding_method
            invoice_line_ids = []
            for index, lines in enumerate(sections):
                invoice_line_ids.append(self._prepare_invoice_line(name=f"Section {index}", display_type='line_section', collapse_composition=True, price_unit=0.0))
                invoice_line_ids += [self._prepare_invoice_line(product_id=self.product_a, price_unit=price_unit, tax_ids=tax) for price_unit, tax in lines]
            invoice = self._create_invoice(partner_id=self.partner_be, invoice_line_ids=invoice_line_ids, post=True)

            xml_tree = etree.fromstring(self.env['account.edi.xml.ubl_bis3']._export_invoice(invoice)[0])
            self.assertEqual(float(xml_tree.findtext('./{*}TaxTotal/{*}TaxAmount')), invoice.amount_tax)
            self.assertEqual(float(xml_tree.findtext('./{*}LegalMonetaryTotal/{*}TaxExclusiveAmount')), invoice.amount_untaxed)
            self.assertEqual(float(xml_tree.findtext('./{*}LegalMonetaryTotal/{*}TaxInclusiveAmount')), invoice.amount_total)

    def test_invoice_tax_subtotal_exempt_amount(self):
        """ Test that the taxable amount for exempt taxes is correctly computed,
        regardless of the tax calculation rounding method.
        """
        tax_0 = self.percent_tax(0.0)
        for rounding_method in ('round_per_line', 'round_globally'):
            self.env.company.tax_calculation_rounding_method = rounding_method
            invoice = self._create_invoice(
                partner_id=self.partner_be,
                invoice_line_ids=[
                    self._prepare_invoice_line(product_id=self.product_a, price_unit=39.615, quantity=4.0, discount=20.0, tax_ids=tax_0),
                    self._prepare_invoice_line(product_id=self.product_a, price_unit=0.84, quantity=4.0, discount=20.0, tax_ids=tax_0),
                ],
                post=True,
            )
            self._generate_invoice_ubl_file(invoice)
            self._assert_invoice_ubl_file(invoice, f'test_invoice_tax_subtotal_exempt_amount_{rounding_method}')

    def test_invoice_tax_out_of_scope(self):
        """ [BR-O-06] A Document level allowance (BG-20) where VAT category code (BT-95)
            is "Not subject to VAT" shall not contain a Document level allowance VAT rate (BT-96)
            [BR-O-02] An Invoice that contains an Invoice line (BG-25) where the Invoiced item
            VAT category code (BT-151) is "Not subject to VAT" shall not contain the Seller VAT
            identifier (BT-31), the Seller tax representative VAT identifier (BT-63) or the
            Buyer VAT identifier (BT-48).
        """
        self.ensure_installed('account_edi_ubl_cii_tax_extension')
        out_of_scope_tax = self.percent_tax(0.0, ubl_cii_tax_category_code='O', ubl_cii_tax_exemption_reason_code='VATEX-EU-O')
        invoice = self._create_invoice_one_line(
            product_id=self.product_a,
            tax_ids=out_of_scope_tax,
            partner_id=self.partner_be,
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_tax_out_of_scope')

    def test_invoice_export_sections_with_price_included_taxes(self):
        """
        When a section is collapsed ('Hide composition' / collapse_composition=True)
        and its lines use price-included taxes, the generated collapsed line should
        not double-strip the tax amount.
        """
        tax_21_included = self.percent_tax(21.0, price_include_override='tax_included')
        tax_21_excluded = self.percent_tax(21.0)

        product_1 = self._create_product(lst_price=100.0, name="product_included_1")
        product_2 = self._create_product(lst_price=50.0, name="product_included_2")
        product_3 = self._create_product(lst_price=80.0, name="product_excluded_1")

        invoice = self._create_invoice(
            partner_id=self.partner_be,
            invoice_line_ids=[
                self._prepare_invoice_line(name="Collapsed Mixed Section", display_type='line_section', collapse_composition=True, price_unit=0.0),
                self._prepare_invoice_line(product_id=product_1, price_unit=100.0, tax_ids=[tax_21_included.id]),
                self._prepare_invoice_line(product_id=product_2, price_unit=50.0, tax_ids=[tax_21_included.id]),
                self._prepare_invoice_line(product_id=product_3, price_unit=80.0, tax_ids=[tax_21_excluded.id]),
            ],
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_export_sections_with_price_included_taxes')

    def test_debit_note_as_invoice_document(self):
        """ BIS3 export of Debit Note of a regular Customer Invoice because
        BIS3 does not have any specifications from Debit Notes.
        """
        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=10.0, taxes_id=tax_21)

        invoice = self._create_invoice_one_line(
            invoice_date=fields.Date.from_string('2019-02-01'),
            product_id=product,
            partner_id=self.partner_be,
            post=True,
        )
        debit_note_args = {
            'date': fields.Date.from_string('2019-02-01'),
            'reason': 'no reason',
            'copy_lines': True,
        }
        debit_note = self._create_debit_note(invoice, post=True, **debit_note_args)

        self._generate_invoice_ubl_file(debit_note)
        self._assert_invoice_ubl_file(debit_note, 'test_export_debit_note')

    def test_sale_order_down_payment(self):
        self.ensure_installed('sale')
        self.env.user.group_ids |= self.env.ref('sales_team.group_sale_manager')

        tax_21 = self.percent_tax(21.0)
        product = self._create_product(lst_price=3015.19, taxes_id=tax_21)
        sale_order = self._create_sale_order_one_line(
            partner_id=self.partner_be.id,
            product_id=product,
        )
        self.assertRecordValues(sale_order, [{
            'amount_untaxed': 3015.19,
            'amount_tax': 633.19,
            'amount_total': 3648.38,
        }])

        invoice = self._create_down_payment_invoice(
            sale_order=sale_order,
            amount_type='percentage',
            amount=40.0,
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_sale_order_down_payment_first_invoice')

    def _get_billing_reference_ids(self, credit_note):
        xml_content = self.env['account.edi.xml.ubl_bis3']._export_invoice(credit_note)[0]
        xml_tree = etree.fromstring(xml_content)
        return [
            node.text
            for node in xml_tree.findall('./cac:BillingReference/cac:InvoiceDocumentReference/cbc:ID', UBL_NS)
        ]

    def test_credit_note_billing_reference_reversed_invoice(self):
        """ [BT-25] A credit note references the invoice it reverses, reconciled with it or not. """
        invoice = self._create_invoice_one_line(product_id=self.product_a, partner_id=self.partner_be, post=True)
        credit_note = invoice._reverse_moves(cancel=True)
        self.assertEqual(self._get_billing_reference_ids(credit_note), [invoice.name])

        credit_note.line_ids.remove_move_reconcile()
        self.assertEqual(self._get_billing_reference_ids(credit_note), [invoice.name])

    def test_credit_note_billing_reference_reconciled_invoices(self):
        """ [BT-25] A credit note references the invoices it is reconciled with, one BillingReference each. """
        invoice_1 = self._create_invoice_one_line(product_id=self.product_a, partner_id=self.partner_be, post=True)
        invoice_2 = self._create_invoice_one_line(product_id=self.product_a, partner_id=self.partner_be, post=True)
        credit_note = self._create_invoice_one_line(
            move_type='out_refund',
            product_id=self.product_a,
            price_unit=self.product_a.lst_price * 2,
            partner_id=self.partner_be,
            post=True,
        )
        (invoice_1 + invoice_2 + credit_note).line_ids.filtered(lambda line: line.display_type == 'payment_term').reconcile()
        self.assertEqual(sorted(self._get_billing_reference_ids(credit_note)), sorted([invoice_1.name, invoice_2.name]))


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestBeExport(TestUblExportBis3BE):
    @classmethod
    @TestUblExportBis3BE.setup_chart_template('be_comp')
    def setUpClass(cls):
        super().setUpClass()
        cls.ubl_namespaces = {
            'cbc': "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
            'cac': "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
        }

    def test_invoice_cocontractant_tax_exemption_reason(self):

        co_contractant = self.env['account.chart.template'].ref('fiscal_position_template_4', raise_if_not_found=False)
        valid_tax = self.env['account.chart.template'].ref('attn_VAT-OUT-00-CC', raise_if_not_found=False)
        co_contractant.note = "Test note"
        invoice = self._create_invoice_one_line(
            product_id=self.product_a,
            partner_id=self.partner_be,
            tax_ids=valid_tax,
        )
        invoice.fiscal_position_id = co_contractant
        invoice.action_post()
        xml_content = self.env['account.edi.xml.ubl_bis3']._export_invoice(invoice)[0]
        xml_tree = etree.fromstring(xml_content)
        note = xml_tree.find('.//cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:TaxExemptionReason', self.ubl_namespaces)
        self.assertEqual(note.text, 'Test note')
