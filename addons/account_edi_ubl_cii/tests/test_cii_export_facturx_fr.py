from odoo.addons.account_edi_ubl_cii.tests.common import TestCiiFacturXCommon, TestUblCiiFRCommon
from odoo.tests import tagged

from freezegun import freeze_time
from lxml import etree


@tagged('post_install_l10n', 'post_install', '-at_install')
class CiiExportFacturXFR(TestCiiFacturXCommon, TestUblCiiFRCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.startClassPatcher(freeze_time('2026-01-01 10:00:00'))
        cls.recipient_bank = cls.env['res.partner.bank'].create({
            'acc_number': 'FR7630004028379876543210943',
            'partner_id': cls.partner_fr.id,
            'allow_out_payment': True,
        })
        cls.tax_20 = cls.percent_tax(cls, 20.0)

    @classmethod
    def _create_company(cls, **create_values):
        company = super()._create_company(**create_values)

        # Mandatory fields for Factur-x
        company.partner_id.write({
            'email': 'mycompany@company.com',
            'phone': '+33 499 65 43 21',
            'company_registry': False,
        })
        return company

    @classmethod
    def subfolders(cls):
        subfolder_format, _subfolder_document, subfolder_country = super().subfolders()
        return subfolder_format, 'invoice', subfolder_country

    @classmethod
    def _create_partner_fr(cls, **kwargs):
        partner = super()._create_partner_fr(**kwargs)
        partner.write({'invoice_edi_format': 'facturx'})
        return partner

    def test_invoice_document_header(self):
        self.ensure_installed("l10n_fr_pdp")
        invoice = self._create_invoice_one_line(
            partner_id=self.partner_fr,
            product_id=self.product,
            tax_ids=self.tax_20,
            partner_bank_id=self.recipient_bank,
            narration="Test narration",
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_document_header')

    def test_invoice_multiple_taxes(self):
        tax_0 = self.percent_tax(0.0)

        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(price_unit=100, product_id=self.product, tax_ids=self.tax_20),
                self._prepare_invoice_line(price_unit=25, product_id=self.product, tax_ids=self.tax_20),
                self._prepare_invoice_line(price_unit=50, product_id=self.product, tax_ids=self.tax_sale_a),
                self._prepare_invoice_line(price_unit=500, product_id=self.product, tax_ids=tax_0),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_multiple_taxes')

    def test_invoice_price_amount_rounding_precision(self):
        """
        Ensures amounts are correctly rounded (max 2 decimals)
        """
        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(price_unit=123.123, product_id=self.product, quantity=5, tax_ids=self.tax_20),
                self._prepare_invoice_line(price_unit=10.125, product_id=self.product, quantity=1, tax_ids=self.tax_20),
                self._prepare_invoice_line(price_unit=100.126, product_id=self.product, quantity=2, tax_ids=self.tax_20),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_price_amount_rounding_precision')

    def test_invoice_price_amount_rounding_precision_with_price_included_taxes(self):
        self.tax_20.price_include_override = 'tax_included'

        invoice = self._create_invoice_one_line(
            price_unit=1039.99,
            product_id=self.product,
            partner_id=self.partner_fr,
            tax_ids=self.tax_20,
            partner_bank_id=self.recipient_bank,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_price_amount_rounding_precision_with_price_included_taxes')

    def test_invoice_product_uom_and_discounts(self):
        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    price_unit=990,
                    product_id=self.product,
                    quantity=2,
                    product_uom_id=self.env.ref('uom.product_uom_dozen').id,
                    discount=10,
                    tax_ids=self.tax_20,
                ),
                self._prepare_invoice_line(
                    price_unit=100,
                    product_id=self.product,
                    quantity=10,
                    product_uom_id=self.env.ref('uom.product_uom_unit').id,
                    tax_ids=self.tax_20,
                ),
                self._prepare_invoice_line(
                    price_unit=100,
                    product_id=self.product,
                    quantity=-1,
                    product_uom_id=self.env.ref('uom.product_uom_unit').id,
                    tax_ids=self.tax_20,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_product_uom_and_discounts')

    def test_invoice_product_description_name(self):
        product = self._create_product(
            lst_price=100.0,
            default_code='P123',
            barcode='1234567890123',
            description='Internal note that must not be exported',
            description_sale='Sales description',
            taxes_id=self.tax_20,
        )
        invoice = self._create_invoice(
            invoice_line_ids=[
                # Default label computed from the product: split into Name / Description.
                self._prepare_invoice_line(product_id=product),
                # Label equal to the product's display_name only: Name only.
                self._prepare_invoice_line(product_id=product, name=product.display_name),
                # Label only.
                self._prepare_invoice_line(name="Custom label\nwith details", price_unit=50.0, tax_ids=self.tax_20),
            ],
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_product_description_name')

    def test_invoice_negative_price_unit(self):
        """ Ensure the price_unit and the quantity sign are inversed during the generation of the
        xml because 'ChargeAmount' cannot be negative.
        """
        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(price_unit=100.0, product_id=self.product, tax_ids=self.tax_20),
                self._prepare_invoice_line(price_unit=-10.0, product_id=self.product, tax_ids=self.tax_20),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_negative_price_unit')

    def test_invoice_partner_info(self):
        self.ensure_installed("l10n_fr")
        self.partner_fr.write({
            'company_registry': '123456789',
            'phone': '+33 499 12 34 56',
            'email': 'partner_fr@company.com',
        })
        self.company.write({
            'company_registry': '987654321',
        })

        invoice = self._create_invoice_one_line(
            product_id=self.product,
            tax_ids=self.tax_20,
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_partner_info')

    def test_invoice_buyer_contact_person(self):
        """ When the customer is a contact of a company, the Buyer name (BT-44) is the company name and the
        contact name is only used as the Buyer contact point (BT-56).
        """
        contact = self.env['res.partner'].create({
            'name': 'FR Partner Contact',
            'parent_id': self.partner_fr.id,
            'phone': '+33 499 12 34 56',
            'email': 'contact@partner_fr.com',
        })

        invoice = self._create_invoice_one_line(
            product_id=self.product,
            tax_ids=self.tax_20,
            partner_id=contact,
            partner_bank_id=self.recipient_bank,
            post=True,
        )

        # set_param(key, False) would unlink the parameter and fall back to its True default, hence str().
        for use_new_dict_to_xml_helpers in (False, True):
            self.env['ir.config_parameter'].sudo().set_param(
                'account_edi_ubl_cii.use_new_dict_to_xml_helpers', str(use_new_dict_to_xml_helpers))
            with self.subTest(use_new_dict_to_xml_helpers=use_new_dict_to_xml_helpers):
                xml_tree = etree.fromstring(self.env['account.edi.xml.cii']._export_invoice(invoice)[0])
                buyer = xml_tree.find('.//{*}BuyerTradeParty')
                self.assertEqual(buyer.findtext('{*}Name'), self.partner_fr.name)
                self.assertEqual(buyer.findtext('{*}DefinedTradeContact/{*}PersonName'), contact.name)

    def test_invoice_buyer_unnamed_address(self):
        """ When the customer is an unnamed address of a company, the commercial partner's name is used. """
        invoice_address = self.env['res.partner'].create({
            'type': 'invoice',
            'parent_id': self.partner_fr.id,
        })

        invoice = self._create_invoice_one_line(
            product_id=self.product,
            tax_ids=self.tax_20,
            partner_id=invoice_address,
            partner_bank_id=self.recipient_bank,
            post=True,
        )

        # set_param(key, False) would unlink the parameter and fall back to its True default, hence str().
        for use_new_dict_to_xml_helpers in (False, True):
            self.env['ir.config_parameter'].sudo().set_param(
                'account_edi_ubl_cii.use_new_dict_to_xml_helpers', str(use_new_dict_to_xml_helpers))
            with self.subTest(use_new_dict_to_xml_helpers=use_new_dict_to_xml_helpers):
                xml_tree = etree.fromstring(self.env['account.edi.xml.cii']._export_invoice(invoice)[0])
                buyer = xml_tree.find('.//{*}BuyerTradeParty')
                self.assertEqual(buyer.findtext('{*}Name'), self.partner_fr.name)
                if use_new_dict_to_xml_helpers:
                    # The legacy template has never had this fallback: it outputs no PersonName.
                    self.assertEqual(buyer.findtext('{*}DefinedTradeContact/{*}PersonName'), self.partner_fr.name)

    def test_invoice_partner_siret(self):
        self.ensure_installed("l10n_fr")
        self.partner_fr.write({
            'company_registry': '93062183400322',
        })
        self.company.write({
            'company_registry': '65933441140047',
        })

        invoice = self._create_invoice_one_line(
            product_id=self.product,
            tax_ids=self.tax_20,
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_partner_siret')

    def test_invoice_partner_siret_chorus_pro(self):
        self.ensure_installed("l10n_fr")
        self.partner_fr.write({
            'company_registry': '12345678900012',
        })
        self.partner_fr.write({
            'peppol_eas': '0009',
            'peppol_endpoint': '11000201100044',
        })
        self.company.write({
            'company_registry': '98765432100012',
        })

        invoice = self._create_invoice_one_line(
            product_id=self.product,
            tax_ids=self.tax_20,
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_partner_siret_chorus_pro')

    def test_invoice_tax_included(self):
        tax_20_incl = self.percent_tax(20, price_include_override='tax_included')

        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(price_unit=100, product_id=self.product, quantity=2, tax_ids=tax_20_incl),
                self._prepare_invoice_line(price_unit=100, product_id=self.product, tax_ids=tax_20_incl),
                self._prepare_invoice_line(price_unit=100, product_id=self.product, tax_ids=self.tax_20),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_tax_included')

    def test_invoice_allowance_charge_fixed_tax_recycling_contribution(self):
        """ Ensure the recycling contribution taxes are turned into allowance/charges at the document line level. """
        tax_recupel = self.fixed_tax(1.0, name="RECUPEL", include_base_amount=True)
        tax_auvibel = self.fixed_tax(2.0, name="AUVIBEL", include_base_amount=True)
        tax_bebat = self.fixed_tax(3.0, name="BEBAT", include_base_amount=True)
        tax_20 = self.percent_tax(20.0)

        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    price_unit=99.0,
                    product_id=self.product,
                    tax_ids=tax_recupel + tax_20,
                ),
                self._prepare_invoice_line(
                    price_unit=98.0,
                    product_id=self.product,
                    quantity=4.0,
                    discount=25.0,
                    tax_ids=tax_auvibel + tax_20,
                ),
                self._prepare_invoice_line(
                    price_unit=97.0,
                    product_id=self.product,
                    tax_ids=tax_bebat + tax_20,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_allowance_charge_fixed_tax_recycling_contribution')

    def test_invoice_allowance_charge_fixed_tax_included_recycling_contribution(self):
        tax_recupel = self.fixed_tax(1.0, name="RECUPEL", include_base_amount=True, price_include_override='tax_included')
        tax_20 = self.percent_tax(20.0, price_include_override='tax_included')

        # Price TTC = 120 = (99 + 1 ) * 1.20
        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    price_unit=120,
                    product_id=self.product,
                    tax_ids=tax_recupel + tax_20,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_allowance_charge_fixed_tax_included_recycling_contribution')

    def test_invoice_with_fixed_tax_on_negative_line(self):
        """ simple invoice with a recupel tax, with one negative line.
        1) Subtotal (price without taxes): (10+1) * 5 + (10+1) * -3 = 22.00
        2) Taxes:
            - recupel = 5 - 3 = 2
            - VAT = (20 + 2) * 0.2 = 4.4
        3) Total = 20 + 2 + 4.4 = 26.4
        """
        tax_recupel = self.fixed_tax(1.0, name="RECUPEL", include_base_amount=True)
        tax_20 = self.percent_tax(20.0)

        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=self.product,
                    price_unit=10.0,
                    quantity=5.0,
                    tax_ids=tax_recupel + tax_20,
                ),
                self._prepare_invoice_line(
                    product_id=self.product,
                    price_unit=10.0,
                    quantity=-3.0,
                    tax_ids=tax_recupel + tax_20,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_with_fixed_tax_on_negative_line')

    def test_invoice_immediate_payment_term(self):
        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            invoice_payment_term_id=self.pay_terms_a.id,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(price_unit=100.0, product_id=self.product, tax_ids=self.tax_sale_a),
                self._prepare_invoice_line(price_unit=100.0, product_id=self.product, tax_ids=self.tax_20),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_immediate_payment_term')

    def test_invoice_end_following_month_payment_term(self):
        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            invoice_payment_term_id=self.pay_terms_b.id,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(price_unit=100.0, product_id=self.product, tax_ids=self.tax_sale_a),
                self._prepare_invoice_line(price_unit=100.0, product_id=self.product, tax_ids=self.tax_20),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_end_following_month_payment_term')

    def test_invoice_early_pay_discount(self):
        early_payment_term = self._create_early_payment_term()

        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            invoice_payment_term_id=early_payment_term.id,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(price_unit=100.0, product_id=self.product, tax_ids=self.tax_sale_a),
                self._prepare_invoice_line(price_unit=100.0, product_id=self.product, tax_ids=self.tax_20),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_early_pay_discount')

    def test_invoice_in_foreign_currency(self):
        foreign_currency = self.setup_other_currency('RON')

        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            currency_id=foreign_currency.id,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    price_unit=10.0,
                    product_id=self.product,
                    quantity=5.0,
                    tax_ids=self.tax_20,
                ),
                self._prepare_invoice_line(
                    price_unit=100.0,
                    product_id=self.product,
                    quantity=3.0,
                    discount=10.0,
                    tax_ids=self.tax_20,
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_in_foreign_currency')

    def test_invoice_cash_rounding_add_invoice_line(self):
        cash_rounding = self._create_add_invoice_line_cash_rounding()

        invoice = self._create_invoice_one_line(
            partner_id=self.partner_fr,
            price_unit=1039.99,
            product_id=self.product,
            tax_ids=self.tax_20,
            invoice_cash_rounding_id=cash_rounding,
            partner_bank_id=self.recipient_bank,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_cash_rounding_add_invoice_line')

    def test_invoice_cash_rounding_biggest_tax(self):
        cash_rounding = self._create_biggest_tax_cash_rounding()

        invoice = self._create_invoice_one_line(
            partner_id=self.partner_fr,
            price_unit=1039.99,
            product_id=self.product,
            tax_ids=self.tax_20,
            invoice_cash_rounding_id=cash_rounding,
            partner_bank_id=self.recipient_bank,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_cash_rounding_biggest_tax')

    def test_invoice_deferred_dates(self):
        self.ensure_installed('account_accountant')
        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    price_unit=1000.0,
                    product_id=self.product,
                    tax_ids=self.tax_20,
                    deferred_start_date="2026-02-01",
                    deferred_end_date="2026-05-01",
                ),
                self._prepare_invoice_line(
                    price_unit=2000.0,
                    product_id=self.product,
                    tax_ids=self.tax_20,
                    deferred_start_date="2026-03-01",
                    deferred_end_date="2026-06-01",
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_deferred_dates')

    def test_invoice_deferred_dates_with_delivery_date(self):
        """ Every line has a start and an end date: the header BillingSpecifiedPeriod replaces the
        ActualDeliverySupplyChainEvent, so the delivery date is not exported and the XML is the same as in
        test_invoice_deferred_dates.
        """
        self.ensure_installed('account_accountant')
        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            delivery_date="2026-01-15",
            invoice_line_ids=[
                self._prepare_invoice_line(
                    price_unit=1000.0,
                    product_id=self.product,
                    tax_ids=self.tax_20,
                    deferred_start_date="2026-02-01",
                    deferred_end_date="2026-05-01",
                ),
                self._prepare_invoice_line(
                    price_unit=2000.0,
                    product_id=self.product,
                    tax_ids=self.tax_20,
                    deferred_start_date="2026-03-01",
                    deferred_end_date="2026-06-01",
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_deferred_dates')

    def test_invoice_deferred_dates_on_some_lines(self):
        """ Only the first line has a start and an end date: the header has no BillingSpecifiedPeriod, and
        ActualDeliverySupplyChainEvent holds the invoice date (20260101). The first line keeps its own period.
        """
        self.ensure_installed('account_accountant')
        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    price_unit=1000.0,
                    product_id=self.product,
                    tax_ids=self.tax_20,
                    deferred_start_date="2026-02-01",
                    deferred_end_date="2026-05-01",
                ),
                self._prepare_invoice_line(price_unit=2000.0, product_id=self.product, tax_ids=self.tax_20),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_deferred_dates_on_some_lines')

    def test_invoice_deferred_dates_on_some_lines_with_delivery_date(self):
        """ Only the first line has a start and an end date: the header has no BillingSpecifiedPeriod, and
        ActualDeliverySupplyChainEvent holds the delivery date (20260115). The first line keeps its own period.
        """
        self.ensure_installed('account_accountant')
        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            delivery_date="2026-01-15",
            invoice_line_ids=[
                self._prepare_invoice_line(
                    price_unit=1000.0,
                    product_id=self.product,
                    tax_ids=self.tax_20,
                    deferred_start_date="2026-02-01",
                    deferred_end_date="2026-05-01",
                ),
                self._prepare_invoice_line(price_unit=2000.0, product_id=self.product, tax_ids=self.tax_20),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_deferred_dates_on_some_lines_with_delivery_date')

    def test_invoice_delivery_date_and_address(self):
        partner_shipping = self.env['res.partner'].create({
            'name': 'FR Partner Delivery',
            'type': 'delivery',
            'street': "Rue Napoléon, 55",
            'zip': "75000",
            'city': "Paris",
            'country_id': self.env.ref('base.fr').id,
        })
        self.partner_fr.write({'child_ids': partner_shipping})

        invoice = self._create_invoice_one_line(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            product_id=self.product,
            tax_ids=self.tax_20,
            invoice_date_due="2026-01-31",
            delivery_date="2026-02-10",
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_delivery_date_and_address')

    def test_invoice_financial_account_iban(self):
        partner_bank = self.env['res.partner.bank'].create({
            'acc_number': 'FR7730004028379876543210943',
            'partner_id': self.partner_fr.id,
        })
        partner_bank.write({'acc_type': 'iban', 'allow_out_payment': True})

        invoice = self._create_invoice_one_line(
            partner_id=self.partner_fr,
            partner_bank_id=partner_bank,
            product_id=self.product,
            tax_ids=self.tax_20,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_financial_account_iban')

    def test_invoice_financial_account_bank(self):

        invoice = self._create_invoice_one_line(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            product_id=self.product,
            tax_ids=self.tax_20,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_financial_account_bank')

    def test_invoice_without_chorus_pro_fields(self):
        self.partner_fr.ref = 'CLI-2026-0042'

        invoice = self._create_invoice_one_line(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            product_id=self.product,
            tax_ids=self.tax_20,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_without_chorus_pro_fields')

    def test_invoice_with_chorus_pro_fields(self):
        self.ensure_installed("l10n_fr_facturx_chorus_pro")
        self.partner_fr.ref = 'CLI-2026-0042'

        invoice = self._create_invoice_one_line(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            product_id=self.product,
            tax_ids=self.tax_20,
            buyer_reference="COMPTA-SEC",
            purchase_order_reference="4500098765",
            contract_reference="MARCHE-2026-01",
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_with_chorus_pro_fields')

    def test_invoice_global_location_number(self):
        self.partner_fr.child_ids = self.env['res.partner'].create({
            'name': 'FR Partner Delivery',
            'type': 'delivery',
            'street': "Rue Napoléon, 55",
            'zip': "75000",
            'city': "Paris",
            'country_id': self.env.ref('base.fr').id,
            'global_location_number': 5412345000008,
        })

        invoice = self._create_invoice_one_line(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            product_id=self.product,
            tax_ids=self.tax_20,
            invoice_date_due="2026-01-31",
            delivery_date="2026-02-10",
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_global_location_number')

    def test_invoice_tax_withholding(self):
        self.ensure_installed("l10n_fr_pdp")
        tax_minus_10_67 = self.percent_tax(-10.67)
        invoice = self._create_invoice_one_line(
            product_id=self.product,
            price_unit=1000.0,
            tax_ids=self.tax_20 + tax_minus_10_67,
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'test_invoice_tax_withholding')

    def test_invoice_export_sections_as_invoice_lines(self):
        """When a section has collapse_composition=True, its lines are collapsed per tax group."""
        tax_10 = self.percent_tax(10.0)
        product_1 = self._create_product(lst_price=100, name="product_1")
        product_2 = self._create_product(lst_price=200, name="product_2")
        product_3 = self._create_product(lst_price=300, name="product_3")
        product_4 = self._create_product(lst_price=500, name="product_4")

        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                # Not collapsed: product line is exported as-is.
                self._prepare_invoice_line(name="Section 2", display_type='line_section', collapse_composition=False, price_unit=0.0),
                self._prepare_invoice_line(product_id=product_4, tax_ids=[self.tax_20.id]),
                # Collapsed: exported once per tax group (10% and 20%).
                self._prepare_invoice_line(name="Section 1", display_type='line_section', collapse_composition=True, price_unit=0.0),
                self._prepare_invoice_line(product_id=product_1, tax_ids=[tax_10.id]),
                self._prepare_invoice_line(product_id=product_2, tax_ids=[tax_10.id]),
                self._prepare_invoice_line(product_id=product_3, tax_ids=[self.tax_20.id]),
            ],
            post=True,
        )

        xml_bytes, errors = self.env['account.edi.xml.cii']._export_invoice(invoice)
        self.assertFalse(errors)
        xml_tree = etree.fromstring(xml_bytes)

        line_items = xml_tree.findall('./{*}SupplyChainTradeTransaction/{*}IncludedSupplyChainTradeLineItem')
        self.assertEqual(len(line_items), 3)

        exported_lines = [
            (
                item.findtext('./{*}SpecifiedTradeProduct/{*}Name'),
                float(item.findtext('./{*}SpecifiedLineTradeSettlement/{*}SpecifiedTradeSettlementLineMonetarySummation/{*}LineTotalAmount')),
                float(item.findtext('./{*}SpecifiedLineTradeSettlement/{*}ApplicableTradeTax/{*}RateApplicablePercent')),
            )
            for item in line_items
        ]
        self.assertEqual(exported_lines, [
            (product_4.display_name, 500.0, 20.0),
            ("Section 1", 300.0, 10.0),
            ("Section 1", 300.0, 20.0),
        ])
        summation = xml_tree.find('./{*}SupplyChainTradeTransaction/{*}ApplicableHeaderTradeSettlement/{*}SpecifiedTradeSettlementHeaderMonetarySummation')
        self.assertEqual(float(summation.findtext('./{*}TaxBasisTotalAmount')), invoice.amount_untaxed)
        self.assertEqual(float(summation.findtext('./{*}TaxTotalAmount')), invoice.amount_tax)
        self.assertEqual(float(summation.findtext('./{*}GrandTotalAmount')), invoice.amount_total)

    def test_invoice_collapsed_sections_composition(self):
        """ Sections set to 'Hide Composition' are exported as one line per tax group, named after the section.

        Covers: several taxes in one section, a nested subsection, discounts, tax-included prices, a negative section
        total, the order of the lines and the absence of the product information of the hidden lines.
        """

        ## Setup invoice
        tax_20 = self.tax_20
        tax_5_5 = self.percent_tax(5.5)
        tax_5_5_incl = self.percent_tax(5.5, price_include_override='tax_included')
        secret_product = self.env['product.product'].create({
            'name': "[MUST NOT LEAK] SecretBundleComponentXYZ",
            'default_code': "REF-XYZ-42",
            'barcode': "1234567890123",
        })
        # Names explain what each line tests and what is expected in the exported XML.
        line_outside = "Outside, 80.00, 20 %"
        section_a = "[A] Collapsed, multi-tax: 990 / 150 / 100"
        line_tax_included = "Tax included, 105.5 -> 100"
        subsection_a1 = "[A.1] Subsection, collapsed"
        line_nested = "A.1 line, 50.00"
        section_b = "[B] Not collapsed"
        line_plain = "B line, 30.00"
        section_c = "[C] Collapsed, negative"
        line_credit_positive = "C line, +50.00"
        line_credit = "C line, -250.00"
        subsection_b1 = "[B.1] Subsection, collapsed"
        line_b1 = "B.1 line, 10.00"
        uom_dozen = self.env.ref('uom.product_uom_dozen')
        invoice = self._create_invoice(
            partner_id=self.partner_fr,
            partner_bank_id=self.recipient_bank,
            invoice_line_ids=[
                self._prepare_invoice_line(name=line_outside, price_unit=80.0, tax_ids=tax_20),
                self._prepare_invoice_line(name=section_a, display_type='line_section', collapse_composition=True, price_unit=0.0),
                self._prepare_invoice_line(product_id=secret_product, price_unit=640.0, tax_ids=tax_20, product_uom_id=uom_dozen),
                self._prepare_invoice_line(product_id=secret_product, price_unit=35.0, quantity=6, tax_ids=tax_20),
                self._prepare_invoice_line(product_id=secret_product, price_unit=150.0, tax_ids=tax_5_5),
                self._prepare_invoice_line(product_id=secret_product, price_unit=100.0, discount=10.0, tax_ids=tax_20),
                self._prepare_invoice_line(name=line_tax_included, price_unit=105.5, tax_ids=tax_5_5_incl),
                self._prepare_invoice_line(name=subsection_a1, display_type='line_subsection', collapse_composition=True, price_unit=0.0),
                self._prepare_invoice_line(name=line_nested, price_unit=50.0, tax_ids=tax_20),
                self._prepare_invoice_line(name=section_b, display_type='line_section', collapse_composition=False, price_unit=0.0),
                self._prepare_invoice_line(name=line_plain, price_unit=30.0, tax_ids=tax_20),
                self._prepare_invoice_line(name=subsection_b1, display_type='line_subsection', collapse_composition=True, price_unit=0.0),
                self._prepare_invoice_line(name=line_b1, price_unit=10.0, tax_ids=tax_20),
                self._prepare_invoice_line(name=section_c, display_type='line_section', collapse_composition=True, price_unit=0.0),
                self._prepare_invoice_line(name=line_credit_positive, price_unit=50.0, tax_ids=tax_20),
                self._prepare_invoice_line(name=line_credit, price_unit=-250.0, tax_ids=tax_20),
            ],
            post=True,
        )
        expected_lines = [
            # (name, quantity, net price, VAT rate, line total)
            (line_outside, 1.0, 80.0, 20.0, 80.0),
            (section_a, 1.0, 990.0, 20.0, 990.0),  # 640 + 6 x 35 + 90 (discounted) + 50 (nested)
            (section_a, 1.0, 150.0, 5.5, 150.0),
            (section_a, 1.0, 100.0, 5.5, 100.0),  # tax included 105.5 -> 100 excluding tax
            (line_plain, 1.0, 30.0, 20.0, 30.0),
            (subsection_b1, 1.0, 10.0, 20.0, 10.0),
            (section_c, -1.0, 200.0, 20.0, -200.0),  # negative group net: quantity flipped, price kept positive
        ]

        self._generate_invoice_ubl_file(invoice)
        ## End setup.

        xml_tree = etree.fromstring(invoice.ubl_cii_xml_id.raw)
        lines = xml_tree.findall('.//{*}IncludedSupplyChainTradeLineItem')
        self.assertEqual(self._get_cii_lines_values(xml_tree), expected_lines)
        # The merged lines use the default unit, not the one of their first hidden line.
        self.assertEqual(
            [line.find('{*}SpecifiedLineTradeDelivery/{*}BilledQuantity').get('unitCode') for line in lines],
            ['C62'] * len(expected_lines),
        )
        # The product of the hidden lines must not leak anywhere in the document.
        for secret in ("SecretBundleComponentXYZ", "REF-XYZ-42", "1234567890123"):
            self.assertNotIn(secret, invoice.ubl_cii_xml_id.raw.decode())

        header = xml_tree.find('.//{*}ApplicableHeaderTradeSettlement/{*}SpecifiedTradeSettlementHeaderMonetarySummation')
        self.assertEqual(float(header.findtext('{*}LineTotalAmount')), 1160.0)
        self.assertEqual(float(header.findtext('{*}TaxBasisTotalAmount')), invoice.amount_untaxed)
        self.assertEqual(float(header.findtext('{*}GrandTotalAmount')), invoice.amount_total)
