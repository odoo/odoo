from odoo import Command

from odoo.addons.account_edi_ubl_cii.tests.test_cii_import_facturx_fr import CiiImportFacturXFR
from odoo.tests import tagged

from freezegun import freeze_time


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestCiiImportFacturXFRRetrieve(CiiImportFacturXFR):

    # -------------------------------------------------------------------------
    # PARTNER
    # -------------------------------------------------------------------------

    @freeze_time('2020-01-01')
    def test_import_partner_creation(self):
        self.partner_fr.unlink()
        self.assertFalse(self.env['res.partner'].search([('vat', '=', 'FR05677404089')]))

        # Test the partner has been created.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation',
            journal=self.company_data['default_journal_sale'],
        )
        partner = invoice.partner_id
        self.assertRecordValues(partner, [{
            'name': 'partner_fr',
            'street': "Rue Jean Jaurès, 42",
            'zip': "75000",
            'city': "Paris",
            'vat': 'FR05677404089',
        }])

        # Test the partner has been retrieved.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(invoice.partner_id, [{'id': partner.id}])

        # Test the partner is still retrieved, not its contact.
        self.env['res.partner'].create({
            'parent_id': partner.id,
            'name': 'My contact',
            'company_id': partner.company_id.id,
        })
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_import_partner_creation',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertEqual(partner, invoice.partner_id, "We find the partner, not his contact")

    @freeze_time('2020-01-01')
    def test_import_partner_creation_email(self):
        self.assertFalse(self.env['res.partner'].search([('vat', '=', 'DE100007911')]))

        # Test the partner has been created.
        bill = self._import_invoice_as_attachment_on(test_name='test_import_partner_creation_email')
        partner = bill.partner_id
        self.assertRecordValues(partner, [{
            'name': 'partner_de',
            'vat': 'DE100007911',
            'routing_scheme': 'EM',
            'routing_endpoint': 'partner_de+invoices@company.com',
        }])

        # Test the partner has been retrieved.
        bill = self._import_invoice_as_attachment_on(test_name='test_import_partner_creation_email')
        self.assertRecordValues(bill.partner_id, [{'id': partner.id}])

    # -------------------------------------------------------------------------
    # PRODUCT / ACCOUNT / ANALYTIC DISTRIBUTION
    # -------------------------------------------------------------------------

    def test_partial_import_product_description(self):
        self._create_product(name='XYZ')
        invoice = self._import_invoice_as_attachment_on(test_name='test_partial_import_product_description')

        # Not enough information to retrieve the product.
        self.assertRecordValues(invoice.invoice_line_ids, [{
            'label': '[1234] XYZ',
            'product_id': None,
        }])

    def test_partial_import_product_name(self):
        company = self.company_data['company']
        if "predict_bill_product" in company._fields:
            company.predict_bill_product = True

        product = self._create_product(name='XYZ')
        invoice = self._import_invoice_as_attachment_on(test_name='test_partial_import_product_name')
        self.assertRecordValues(invoice.invoice_line_ids, [{
            'label': 'XYZ',
            'product_id': product.id,
        }])

    def test_partial_import_product_barcode(self):
        product = self._create_product(name='XYZ', barcode='12345678912345')
        invoice = self._import_invoice_as_attachment_on(test_name='test_partial_import_product_barcode')
        self.assertRecordValues(invoice.invoice_line_ids, [{
            'label': 'XYZ',
            'product_id': product.id,
        }])

    def test_partial_import_product_default_code(self):
        product = self._create_product(name='XYZ', default_code='abcdefghij')
        invoice = self._import_invoice_as_attachment_on(test_name='test_partial_import_product_default_code')
        self.assertRecordValues(invoice.invoice_line_ids, [{
            'label': '[abcdefghij] XYZ',
            'product_id': product.id,
        }])

    @freeze_time('2020-01-01')
    def test_partial_import_product_invoice_predictive(self):
        self.ensure_installed('account_accountant')
        # First invoice to train the prediction.
        product = self._create_product(name='XYZ')
        self._create_invoice_one_line(
            name="turlututu",
            product_id=product,
            partner_id=self.partner_fr,
            post=True,
        )

        # Check the prediction.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_product_invoice_predictive',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(invoice, [{'partner_id': self.partner_fr.id}])
        self.assertRecordValues(invoice.invoice_line_ids, [{
            'name': "turlutututu",
            'product_id': product.id,
        }])

    def test_partial_import_account_and_analytic_distribution_invoice_predictive(self):
        self.ensure_installed('account_accountant')

        account = self.company_data['default_account_revenue'].copy(default={'name': "turlututu"})
        self.env.user.group_ids += self.env.ref('analytic.group_analytic_accounting')
        analytic_plan = self.env['account.analytic.plan'].create({'name': "Plan Test"})
        analytic_account = self.env['account.analytic.account'].create({
            'name': "turlututu",
            'plan_id': analytic_plan.id,
        })
        analytic_distribution = {str(analytic_account.id): 100.0}
        product = self._create_product(name='turlututu', barcode='12345678912345')

        # Invoice to train the prediction.
        # We also make an exact match with the name to ensure the prediction will
        # also retrieve the product. This is made that way to avoid the call to
        # '_get_most_frequent_account_for_partner' in '_compute_account_id'.
        invoice = self._create_invoice_one_line(
            name="turlututu",
            product_id=product,
            account_id=account.id,
            partner_id=self.partner_be,
        )
        invoice.invoice_line_ids.analytic_distribution = analytic_distribution
        invoice.action_post()

        # Check the prediction.
        self.env.flush_all()
        imported_invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_account_invoice_predictive',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(imported_invoice, [{'partner_id': self.partner_be.id}])
        self.assertRecordValues(imported_invoice.invoice_line_ids, [{
            'name': "turlutututu",
            'account_id': account.id,
            'product_id': product.id,
            'analytic_distribution': analytic_distribution,
        }])

    # -------------------------------------------------------------------------
    # TAX
    # -------------------------------------------------------------------------

    def test_partial_import_tax_manual_tax_amounts(self):
        # Fail to retrieve the tax.
        tax_ids = self.env['account.tax'].search([('amount_type', '=', 'percent'), ('amount', '=', 20)])
        tax_ids.unlink()
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_tax_manual_tax_amounts',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(
            invoice.invoice_line_ids,
            [
                {
                    'quantity': 1.0,
                    'price_unit': 500.0,
                    'tax_ids': [],
                },
                {
                    'quantity': 1.0,
                    'price_unit': 500.0,
                    'tax_ids': [],
                },
            ],
        )
        self.assertRecordValues(
            invoice,
            [
                {
                    'amount_untaxed': 1000.0,
                    'amount_tax': 0.0,
                    'amount_total': 1000.0,
                },
            ],
        )

        # Lines are linked to a single tax, the tax amount has been fixed
        tax_20 = self.percent_tax(20.0)
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_tax_manual_tax_amounts',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(
            invoice.invoice_line_ids,
            [
                {
                    'quantity': 1.0,
                    'price_unit': 500.0,
                    'tax_ids': tax_20.ids,
                },
                {
                    'quantity': 1.0,
                    'price_unit': 500.0,
                    'tax_ids': tax_20.ids,
                },
            ],
        )
        self.assertRecordValues(
            invoice,
            [
                {
                    'amount_untaxed': 1000.0,
                    'amount_tax': 200.0,
                    'amount_total': 1200.0,
                },
            ],
        )

    def test_partial_import_tax_reverse_charge(self):
        # Fail to retrieve the tax: no reverse charge tax configured yet.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_tax_reverse_charge',
            journal=self.company_data['default_journal_sale'],
        )

        self.assertRecordValues(invoice.line_ids, [
            {
                'balance': -500.0,
                'tax_ids': [],
            },
            {
                'balance': 500.0,
                'tax_ids': [],
            },
        ])

        # The reverse charge tax is reported as 0% in the document, but the
        # tax matching it (same category code) is not 0%.
        tax_21_reverse_charge = self.percent_tax(
            21.0,
            ubl_cii_tax_category_code='AE',
            invoice_repartition_line_ids=[
                Command.create({'repartition_type': 'base', 'tag_ids': []}),
                Command.create({'repartition_type': 'tax', 'tag_ids': [], 'factor_percent': 100}),
                Command.create({'repartition_type': 'tax', 'tag_ids': [], 'factor_percent': -100}),
            ],
            refund_repartition_line_ids=[
                Command.create({'repartition_type': 'base', 'tag_ids': []}),
                Command.create({'repartition_type': 'tax', 'tag_ids': [], 'factor_percent': 100}),
                Command.create({'repartition_type': 'tax', 'tag_ids': [], 'factor_percent': -100}),
            ],
        )
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_tax_reverse_charge',
            journal=self.company_data['default_journal_sale'],
        )
        self.assertRecordValues(invoice.line_ids, [
            {
                'balance': -500.0,
                'tax_ids': tax_21_reverse_charge.ids,
            },
            {
                'balance': -105.0,
                'tax_ids': [],
            },
            {
                'balance': 105.0,
                'tax_ids': [],
            },
            {
                'balance': 500.0,
                'tax_ids': [],
            },
        ])

    def test_partial_import_tax_charge_to_fixed_tax(self):
        def assert_invoice_values(invoice):
            self.assertRecordValues(invoice.invoice_line_ids, [{
                'quantity': 5.0,
                'price_unit': 199.0,
                'discount': 0.0,
                'tax_ids': (tax_20 + created_tax).ids,
            }])
            self.assertRecordValues(invoice, [{
                'amount_untaxed': 995.0,
                'amount_tax': 205.0,
                'amount_total': 1200.0,
            }])

        tax_20 = self.percent_tax(20.0)

        # Ensure no fixed tax matching 'RECUPEL (1.00 €)' exists before import.
        fixed_tax_domain = [
            ('name', '=', 'RECUPEL (1.00 €)'),
            ('amount_type', '=', 'fixed'),
            ('amount', '=', 1.0),
            ('company_id', '=', self.company_data['company'].id),
        ]
        self.assertFalse(self.env['account.tax'].search(fixed_tax_domain))

        # Fail to retrieve the tax: a new fixed tax is auto-created.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_tax_charge_to_fixed_tax',
            journal=self.company_data['default_journal_sale'],
        )
        created_tax = self.env['account.tax'].search(fixed_tax_domain, limit=1)
        self.assertTrue(created_tax, "The import should have auto-created the fixed tax 'RECUPEL (1.00 €)'.")

        assert_invoice_values(invoice)

        # Successfully retrieve the already created fixed tax on re-import.
        # The cursor cache still holds the failed search: the tax must not be created twice.
        invoice = self._import_invoice_as_attachment_on(
            test_name='test_partial_import_tax_charge_to_fixed_tax',
            journal=self.company_data['default_journal_sale'],
        )
        assert_invoice_values(invoice)
