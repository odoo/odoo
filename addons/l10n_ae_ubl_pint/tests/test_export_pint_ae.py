from unittest.mock import patch

from lxml import etree
from requests import PreparedRequest, Response, Session

from odoo import Command
from odoo.tests import freeze_time, tagged

from odoo.addons.account_edi_ubl_cii.tests.common import TestUblCiiCommon


@freeze_time('2025-03-05')
@tagged('post_install_l10n', 'post_install', '-at_install')
class TestExportPintAe(TestUblCiiCommon):

    @classmethod
    @TestUblCiiCommon.setup_country('ae')
    def setUpClass(cls):
        super().setUpClass()
        cls.company_data['company'].partner_id.write({
            'peppol_endpoint': '9900000097',
            'peppol_eas': '0235',
            'street': 'Al Maktoum Road',
            'city': 'Dubai',
            'zip': '00000',
            'state_id': cls.env.ref('base.state_ae_du').id,
            # A TRN, else the Peppol endpoint is exported as tax scheme (ibr-133-ae, ibr-148-ae).
            'vat': '100099099000003',
            'l10n_ae_registration_identifier': '112345678900001',
            'l10n_ae_registration_identifier_type': 'TL',
            'l10n_ae_authority_name': 'Trade License issuing Authority',
        })

        cls.partner_ae = cls.env['res.partner'].create({
            **cls._create_partner_default_values(),
            'name': 'AE Partner',
            'country_id': cls.env.ref('base.ae').id,
            'street': 'Sheikh Zayed Road',
            'city': 'Dubai',
            'zip': '11111',
            'state_id': cls.env.ref('base.state_ae_du').id,
            'email': 'partner@ae-example.com',
            'invoice_edi_format': 'pint_ae',
            'bank_ids': [Command.create({'acc_number': 'AE070331234567890123456', 'allow_out_payment': True})],
            'vat': '100501099000003',
            'l10n_ae_registration_identifier': '112345678900003',
            'l10n_ae_registration_identifier_type': 'TL',
            'l10n_ae_authority_name': 'Trade License issuing Authority',
        })

        cls.tax_zero_rated = cls.env['account.chart.template'].ref('uae_sale_tax_0')
        cls.tax_out_of_scope = cls.env['account.chart.template'].ref('uae_out_of_scope')

        # ibr-184-ae: a Goods line needs an HS code.
        cls.product_a.l10n_ae_hs_code = '7214'

        # ibr-185-ae: a Services line needs a service accounting code.
        cls.product_service = cls.env['product.product'].create({
            'name': 'product_service',
            'type': 'service',
            'lst_price': 100.0,
            'l10n_ae_service_accounting_code': '998596',
        })

        # A vendor bill is only exported as a self-billed invoice from a self-billing journal.
        cls.self_billing_journal = cls.env['account.journal'].create({
            'name': 'Self Billing',
            'code': 'SB',
            'type': 'purchase',
            'is_self_billing': True,
        })

    @classmethod
    def _create_company(cls, **create_values):
        # EXTENDS 'account_edi_ubl_cii': keep the AED of the AE chart instead of its EUR default.
        create_values.setdefault('currency_id', cls.env.ref('base.AED').id)
        return super()._create_company(**create_values)

    @classmethod
    def _request_handler(cls, s: Session, r: PreparedRequest, /, **kw):
        """ The buyer is on Peppol, for PINT AE billing and self-billing: it keeps its own endpoint. """
        if r.path_url.startswith('/api/peppol/1/lookup?peppol_identifier=0235%3A1005010990'):
            response = Response()
            response.status_code = 200
            response.json = lambda: {'result': {
                'identifier': '0235:1005010990',
                'services': [{'formats': ['urn:peppol:pint:billing-1@ae-1', 'urn:peppol:pint:selfbilling-1@ae-1']}],
            }}
            return response
        return super()._request_handler(s, r, **kw)

    @classmethod
    def subfolders(cls):
        return 'pint_ae', 'invoice', 'ae'

    def test_report_vat_line_amount_like_xml(self):
        """ The VAT of each line printed in AED is the BTAE-08 of the XML, also for a collapsed section. """
        self.company_data['company'].tax_calculation_rounding_method = 'round_globally'
        usd = self.env.ref('base.USD')
        self.env['res.currency.rate'].create({
            'name': '2025-01-01',
            'currency_id': usd.id,
            'company_id': self.company_data['company'].id,
            'rate': 0.272294,
        })
        tax = self.env['account.chart.template'].ref('uae_sale_tax_5_dubai')
        lines = [
            self._prepare_invoice_line(product_id=self.product_a, price_unit=price_unit, tax_ids=tax)
            for price_unit in (2.5, 2.5, 7.3)
        ]
        for collapse_composition in (False, True):
            with self.subTest(collapse_composition=collapse_composition):
                invoice = self._create_invoice(
                    partner_id=self.partner_ae,
                    currency_id=usd,
                    invoice_line_ids=[
                        Command.create({
                            'name': 'Section',
                            'display_type': 'line_section',
                            'collapse_composition': collapse_composition,
                        }),
                        *lines,
                    ],
                    post=True,
                )
                section = invoice.invoice_line_ids.filtered(lambda line: line.display_type == 'line_section')
                tax_amounts = invoice._l10n_ae_get_tax_amount_per_line()
                if collapse_composition:
                    rows = section.with_context(l10n_ae_tax_amounts=tax_amounts)._get_child_lines()
                    printed = [row['l10n_ae_tax_amount'] for row in rows]
                else:
                    printed = [tax_amounts[line.id] for line in invoice.invoice_line_ids - section]

                self._generate_invoice_ubl_file(invoice)
                tree = etree.fromstring(invoice.ubl_cii_xml_id.raw)
                exported = [float(node.text) for node in tree.findall('{*}InvoiceLine/{*}ItemPriceExtension/{*}TaxTotal/{*}TaxAmount')]
                self.assertEqual([round(amount, 2) for amount in printed], exported)

    def test_export_commercial_credit_note(self):
        """ The commercial invoice reversed: category 'O', with a reason and a BillingReference (ibr-055-ae). """
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_out_of_scope)],
            name='INV/2025/00002',
            l10n_ae_invoice_type='commercial',
            post=True,
        )
        credit_note = self._reverse_invoice(invoice, post=True, l10n_ae_credit_note_reason='DL8.61.1.A')

        self._generate_invoice_ubl_file(credit_note)
        self._assert_invoice_ubl_file(credit_note, 'commercial_credit_note')

    def test_export_commercial_invoice(self):
        """ aligned-ibrp-o-09: a commercial invoice carries no VAT, category 'O' at 0%. """
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_out_of_scope)],
            name='INV/2025/00001',
            l10n_ae_invoice_type='commercial',
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'commercial_invoice')

    def test_export_continuous_supply(self):
        """ Same 0% tax as the zero rated supplies, only the transaction type differs. """
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_zero_rated)],
            name='INV/2025/00001',
            l10n_ae_transaction_type_ids=[Command.set(self.env.ref('l10n_ae_ubl_pint.transaction_type_continuous_supply').ids)],
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'continuous_supply')

    def test_export_credit_note_with_billing_reference(self):
        """ A reversal of a posted invoice, with BTAE-03 and the BillingReference to it. """
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00002',
            post=True,
        )
        credit_note = self._reverse_invoice(invoice, post=True, l10n_ae_credit_note_reason='DL8.61.1.A')

        self._generate_invoice_ubl_file(credit_note)
        self._assert_invoice_ubl_file(credit_note, 'credit_note_billing_reference')

    def test_export_credit_note_with_reason(self):
        """ ibr-055-ae: a Volume Discount credit note is the one needing no preceding invoice. """
        invoice = self._create_invoice(
            move_type='out_refund',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
            l10n_ae_credit_note_reason='VD',
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'credit_note')

    def test_export_disclosed_agent_billing_credit_note(self):
        """ The SellerSupplierParty of a Disclosed Agent Billing, on a credit note. """
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00002',
            l10n_ae_transaction_type_ids=[Command.set(self.env.ref('l10n_ae_ubl_pint.transaction_type_disclosed_agent_billing').ids)],
            l10n_ae_principal_id='155667745601003',
            post=True,
        )
        credit_note = self._reverse_invoice(invoice, post=True, l10n_ae_credit_note_reason='DL8.61.1.E')

        self._generate_invoice_ubl_file(credit_note)
        self._assert_invoice_ubl_file(credit_note, 'disclosed_agent_billing_credit_note')

    def test_export_disclosed_agent_billing(self):
        """ ibr-137-ae: BTAE-14 Principal ID in its own SellerSupplierParty. """
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
            l10n_ae_transaction_type_ids=[Command.set(self.env.ref('l10n_ae_ubl_pint.transaction_type_disclosed_agent_billing').ids)],
            l10n_ae_principal_id='155667745601003',
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'disclosed_agent_billing')

    def test_export_supply_through_e_commerce(self):
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
            l10n_ae_transaction_type_ids=[Command.set(self.env.ref('l10n_ae_ubl_pint.transaction_type_e_commerce').ids)],
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'e_commerce')

    def test_export_exports(self):
        """ 1 USD = 3.6725 AED. The buyer isn't on Peppol, on an export: the predefined endpoint 0235:9900000099.

        The rate is created here, not in setUpClass: any foreign rate in the company changes the
        tax rounding of the AED-only tests too.
        """
        self.env['res.currency.rate'].create({
            'name': '2025-01-01',
            'rate': 1 / 3.6725,
            'currency_id': self.env.ref('base.USD').id,
            'company_id': self.company_data['company'].id,
        })

        self.partner_ae.peppol_verification_state = 'not_valid'
        # The Peppol check makes the buyer valid in demo mode.
        with patch.object(self.env.registry['res.partner'], 'button_account_peppol_check_partner_endpoint', return_value=False):
            invoice = self._create_invoice(
                move_type='out_invoice',
                partner_id=self.partner_ae,
                invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_zero_rated)],
                name='INV/2025/00001',
                l10n_ae_transaction_type_ids=[Command.set(self.env.ref('l10n_ae_ubl_pint.transaction_type_exports').ids)],
                currency_id=self.env.ref('base.USD').id,
                post=True,
            )
            self._generate_invoice_ubl_file(invoice)
            self._assert_invoice_ubl_file(invoice, 'exports')

    def test_export_free_trade_zone(self):
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
            l10n_ae_transaction_type_ids=[Command.set(self.env.ref('l10n_ae_ubl_pint.transaction_type_free_trade_zone').ids)],
            l10n_ae_beneficiary_id='189098765401003',
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'free_trade_zone')

    def test_export_self_billing_credit_note(self):
        invoice = self._create_invoice(
            move_type='in_refund',
            partner_id=self.partner_ae,
            journal_id=self.self_billing_journal.id,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
            l10n_ae_credit_note_reason='VD',
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'self_billing_credit_note')

    def test_export_self_billing_invoice(self):
        """ A vendor bill from a self-billing journal is exported as a self-billed invoice. """
        invoice = self._create_invoice(
            move_type='in_invoice',
            partner_id=self.partner_ae,
            journal_id=self.self_billing_journal.id,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'self_billing_invoice')

    def test_export_service_line(self):
        """ ibr-185-ae: a Services item carries its service accounting code (BTAE-17). """
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_service, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'service_line')

    def test_export_standard_invoice_mandatory_fields(self):
        self.company_data['company'].partner_id.write({
            'l10n_ae_registration_identifier_type': 'PAS',
            'l10n_ae_passport_issuing_country_id': self.env.ref('base.es').id,
        })

        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'standard_invoice_mandatory_fields')

    def test_export_invoice(self):
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'standard_tax_invoice')

    def test_export_summary_tax_invoice(self):
        payment_term = self.env['account.payment.term'].create({
            'name': 'Monthly billing',
            'l10n_ae_billing_frequency': 'MTH',
        })

        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
            l10n_ae_transaction_type_ids=[Command.set(self.env.ref('l10n_ae_ubl_pint.transaction_type_summary').ids)],
            invoice_payment_term_id=payment_term.id,
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'summary_tax_invoice')

    def test_export_zero_rated_supplies(self):
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_zero_rated)],
            name='INV/2025/00001',
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'zero_rated_supplies')

    def test_export_billing_frequency(self):
        """ BTAE-06 goes in the invoicing period, which then needs a start or end date (ibr-co-19). """
        payment_term = self.env['account.payment.term'].create({
            'name': 'Other billing',
            'l10n_ae_billing_frequency': 'OTH',
        })

        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
            invoice_payment_term_id=payment_term.id,
        )

        # [ibr-160-ae] "Others" has to be described in the invoice note (IBT-022).
        self.assertEqual(set(self.env['account.move.send']._l10n_ae_pint_get_alerts(invoice, '')), {'l10n_ae_pint_move_billing_frequency_note_missing'})
        invoice.narration = "Billed every 10 days"
        self.assertFalse(self.env['account.move.send']._l10n_ae_pint_get_alerts(invoice, ''))

        invoice.action_post()
        xml_content, errors = self.env['account.edi.xml.pint_ae']._export_invoice(invoice)
        self.assertFalse(errors)
        tree = etree.fromstring(xml_content)
        self.assertEqual(tree.findtext('{*}InvoicePeriod/{*}StartDate'), '2025-03-05')
        self.assertEqual(tree.findtext('{*}InvoicePeriod/{*}EndDate'), '2025-03-05')
        self.assertEqual(tree.findtext('{*}InvoicePeriod/{*}DescriptionCode'), 'OTH')
        self.assertIsNone(tree.find('{*}InvoicePeriod/{*}Description'))
        self.assertEqual(tree.findtext('{*}Note'), "Billed every 10 days")

    def test_export_exempt_tax_omits_vat_rate(self):
        """ aligned-ibrp-e-05 and ibr-121-ae: no VAT rate on category 'E', where EN16931 wants 0.

        The standard rated line keeps a tax invoice valid (ibr-151-ae) and checks only 'E' loses its rate.
        """
        tax_exempt = self.env['account.chart.template'].ref('uae_sale_tax_exempted')
        tax_exempt.ubl_cii_tax_exemption_reason_code = 'DL8.46.3'

        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[
                self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a),
                self._prepare_invoice_line(product_id=self.product_a, tax_ids=tax_exempt),
            ],
            name='INV/2025/00001',
            post=True,
        )
        xml_content, errors = self.env['account.edi.xml.pint_ae']._export_invoice(invoice)
        self.assertFalse(errors)
        xml_tree = self.get_xml_tree_from_string(xml_content)

        seen = set()
        for tag in ('ClassifiedTaxCategory', 'TaxCategory'):
            for node in xml_tree.findall(f'.//{{*}}{tag}'):
                category = node.findtext('{*}ID')
                seen.add(category)
                if category == 'E':
                    self.assertIsNone(
                        node.find('{*}Percent'),
                        f"{tag} for category 'E' must not carry a VAT rate (aligned-ibrp-e-05 / ibr-121-ae)",
                    )
                    self.assertEqual(node.findtext('{*}TaxExemptionReasonCode'), 'DL8.46.3')
                else:
                    self.assertIsNotNone(node.find('{*}Percent'), f"{tag} for '{category}' should keep its rate")
        self.assertEqual(seen, {'S', 'E'})

    def test_export_incoterm(self):
        """ BTAE-22 in cac:Delivery/cac:DeliveryTerms, and no block at all when unset (ibr-196-ae). """
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
            post=True,
        )

        invoice.invoice_incoterm_id = False
        tree = etree.fromstring(self.env['account.edi.xml.pint_ae']._export_invoice(invoice)[0])
        self.assertIsNone(
            tree.find('.//{*}DeliveryTerms'),
            "No incoterm must mean no cac:DeliveryTerms block at all (ibr-196-ae).",
        )

        invoice.invoice_incoterm_id = self.env.ref('account.incoterm_CIF')
        tree = etree.fromstring(self.env['account.edi.xml.pint_ae']._export_invoice(invoice)[0])
        delivery_terms = tree.find('.//{*}Delivery/{*}DeliveryTerms')
        self.assertIsNotNone(
            delivery_terms,
            "BTAE-22 belongs under cac:Delivery, not beside it.",
        )
        self.assertEqual(delivery_terms.findtext('{*}ID'), 'CIF')

    def test_export_volume_discount_credit_note_without_billing_reference(self):
        """ ibr-055-ae: a Volume Discount credit note has no BillingReference, even when it reverses an invoice. """
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, tax_ids=self.tax_sale_a)],
            name='INV/2025/00002',
            post=True,
        )
        credit_note = self._reverse_invoice(invoice, post=True, l10n_ae_credit_note_reason='VD')
        self.assertEqual(credit_note.reversed_entry_id, invoice)

        xml_content, errors = self.env['account.edi.xml.pint_ae']._export_invoice(credit_note)
        self.assertFalse(errors)
        tree = etree.fromstring(xml_content)
        self.assertIsNone(tree.find('{*}BillingReference'))
        self.assertEqual(tree.findtext('{*}DiscrepancyResponse/{*}ResponseCode'), 'VD')

    def test_export_line_without_product(self):
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[self._prepare_invoice_line(name='Consulting', price_unit=100.0, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
        )
        line = invoice.invoice_line_ids
        self.assertFalse(line.l10n_ae_item_type)
        self.assertFalse(self.env['account.move.send']._l10n_ae_pint_get_alerts(line, ''), "A line without an item type needs no classification.")
        tree = etree.fromstring(self.env['account.edi.xml.pint_ae']._export_invoice(invoice)[0])
        self.assertIsNone(tree.find('.//{*}InvoiceLine/{*}Item/{*}CommodityClassification'))

        # Once an item type is set on the line, its code is required.
        line.l10n_ae_item_type = 'S'
        self.assertEqual(set(self.env['account.move.send']._l10n_ae_pint_get_alerts(line, '')), {'l10n_ae_pint_line_service_accounting_code_missing'})

        line.l10n_ae_service_accounting_code = '998311'
        self.assertFalse(self.env['account.move.send']._l10n_ae_pint_get_alerts(line, ''))

        # A line without a tax blocks the sending.
        line.tax_ids = False
        self.assertEqual(set(self.env['account.move.send']._l10n_ae_pint_get_alerts(line, '')), {'l10n_ae_pint_line_tax_missing'})
        line.tax_ids = self.tax_sale_a

        invoice.action_post()
        xml_content, errors = self.env['account.edi.xml.pint_ae']._export_invoice(invoice)
        self.assertFalse(errors)
        item = etree.fromstring(xml_content).find('.//{*}InvoiceLine/{*}Item')
        self.assertEqual(item.findtext('.//{*}CommodityCode'), 'S')
        self.assertEqual(item.findtext('{*}AdditionalItemIdentification/{*}ID'), '998311')

    def test_export_early_payment_discount(self):
        """ A mixed early payment discount is exported as document level allowance/charge, not as lines. """
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_payment_term_id=self._create_mixed_early_payment_term().id,
            invoice_line_ids=[self._prepare_invoice_line(product_id=self.product_a, price_unit=1000.0, tax_ids=self.tax_sale_a)],
            name='INV/2025/00001',
            post=True,
        )
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'early_payment_discount')

    def test_export_line_discount(self):
        """ A discount on a line is its allowance: the line net amount and the totals are the invoice's (ibr-147-ae). """
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[
                self._prepare_invoice_line(product_id=self.product_a, quantity=10, price_unit=100.0, discount=10.0, tax_ids=self.tax_sale_a),
                self._prepare_invoice_line(product_id=self.product_a, quantity=1, price_unit=50.0, tax_ids=self.tax_sale_a),
            ],
            name='INV/2025/00001',
            post=True,
        )
        self.assertEqual(invoice.amount_untaxed, 950.0)
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'line_discount')

    def test_export_global_discount(self):
        """ A global discount is exported as document level allowance, not as a line with a negative price (ibr-027). """
        self.ensure_installed('sale')
        self.env.user.group_ids |= self.env.ref('sales_team.group_sale_salesman')
        sale_order = self._create_sale_order_one_line(partner_id=self.partner_ae.id, product_id=self.product_a)
        self._apply_sale_order_discount(sale_order, 'percent', 10)
        invoice = self._create_final_invoice(sale_order, post=True)
        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'global_discount')

    def test_export_collapsing_section(self):
        """ A collapsed section keeps one line per item classification: its goods and services lines,
        sharing the same tax, are not merged (BTAE-13, BTAE-17).
        """
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=self.partner_ae,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    name="Section",
                    display_type='line_section',
                    collapse_composition=True,
                ),
                self._prepare_invoice_line(
                    product_id=self.product_a,
                    tax_ids=self.tax_sale_a,
                    l10n_ae_item_type='G',
                    l10n_ae_service_accounting_code=False,
                ),
                self._prepare_invoice_line(
                    product_id=self.product_service,
                    tax_ids=self.tax_sale_a,
                    l10n_ae_item_type='S',
                    l10n_ae_service_accounting_code='998596',
                ),
            ],
            post=True,
        )

        self._generate_invoice_ubl_file(invoice)
        self._assert_invoice_ubl_file(invoice, 'collapsing_section')
