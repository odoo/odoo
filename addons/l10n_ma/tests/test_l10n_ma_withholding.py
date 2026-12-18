# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nMaWithholding(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('ma')
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data['company']
        cls.chart_template = cls.env['account.chart.template'].with_company(cls.company)

        cls.individual = cls.env['res.partner'].create({
            'name': "Individual supplier",
            'l10n_ma_is_individual': True,
            'country_id': cls.env.ref('base.ma').id,
            'vat': '10000030',
            'l10n_ma_tax_certificate_date': '2026-03-01',
        })
        cls.legal_entity = cls.env['res.partner'].create({
            'name': "Legal entity supplier",
            'country_id': cls.env.ref('base.ma').id,
            'vat': '10000050',
        })

        cls.product_service = cls._create_product(
            name="Maintenance",
            type='service',
            supplier_taxes_id=cls.chart_template.ref('vat_in_20_140'),
        )
        cls.product_service_10 = cls._create_product(
            name="Transport",
            type='service',
            supplier_taxes_id=cls.chart_template.ref('vat_in_10_150'),
        )
        cls.product_goods = cls._create_product(
            name="Desk",
            type='consu',
            supplier_taxes_id=cls.chart_template.ref('vat_in_20_140'),
        )

    def _create_bill(self, partner, product, price_unit, invoice_date='2026-03-10'):
        return self._create_invoice_one_line(
            move_type='in_invoice',
            partner_id=partner,
            product_id=product,
            price_unit=price_unit,
            invoice_date=invoice_date,
            post=True,
        )

    def _register_payment(self, move, **values):
        return self.env['account.payment.register'].with_context(
            active_model='account.move',
            active_ids=move.ids,
        ).create(values)

    def _assert_withholding_tax(self, bill, xmlid=None):
        expected = self.chart_template.ref(xmlid) if xmlid else self.env['account.tax']
        self.assertEqual(bill.invoice_line_ids.tax_ids.filtered('is_withholding_tax'), expected)

    def test_vat_withholding_individual(self):
        """ Every company withholds 75% of the VAT of the services of individuals with a valid certificate. """
        bill = self._create_bill(self.individual, self.product_service, 10000.0)
        self._assert_withholding_tax(bill, 'ma_wht_vat_75_20_purchase')
        self.assertEqual(bill.amount_total, 12000.0)

        wizard = self._register_payment(bill)
        self.assertRecordValues(wizard.withholding_line_ids, [{'base_amount': 10000.0, 'amount': 1500.0}])
        self.assertEqual(wizard.withholding_net_amount, 10500.0)
        payment = wizard._create_payments()
        self.assertRecordValues(payment.move_id.line_ids.filtered('tax_line_id'), [{
            'account_id': self.chart_template.ref('pcg_44571').id,
            'balance': -1500.0,
        }])

        bill = self._create_bill(self.individual, self.product_service_10, 10000.0)
        self._assert_withholding_tax(bill, 'ma_wht_vat_75_10_purchase')

    def test_vat_withholding_certificate(self):
        """ 100% of the VAT is withheld without a certificate issued less than 6 months before the bill. """
        self._assert_withholding_tax(
            self._create_bill(self.individual, self.product_service, 10000.0, invoice_date='2026-08-31'),
            'ma_wht_vat_75_20_purchase',
        )
        self._assert_withholding_tax(
            self._create_bill(self.individual, self.product_service, 10000.0, invoice_date='2026-09-01'),
            'ma_wht_vat_100_20_purchase',
        )
        self._assert_withholding_tax(
            self._create_bill(self.individual, self.product_service, 10000.0, invoice_date='2026-02-28'),
            'ma_wht_vat_100_20_purchase',
        )

    def test_vat_withholding_legal_entity(self):
        """ The VAT of legal entities is only withheld by the companies set to. """
        self._assert_withholding_tax(self._create_bill(self.legal_entity, self.product_service, 10000.0))
        self.company.l10n_ma_vat_withholding = True
        self._assert_withholding_tax(
            self._create_bill(self.legal_entity, self.product_service, 10000.0),
            'ma_wht_vat_100_20_purchase',
        )

    def test_no_vat_withholding(self):
        self.company.l10n_ma_vat_withholding = True
        self._assert_withholding_tax(self._create_bill(self.individual, self.product_goods, 10000.0))

        foreign_supplier = self.env['res.partner'].create({
            'name': "Foreign supplier",
            'country_id': self.env.ref('base.fr').id,
        })
        self._assert_withholding_tax(self._create_bill(foreign_supplier, self.product_service, 10000.0))

        self.legal_entity.l10n_ma_vat_withholding_exempt = True
        self._assert_withholding_tax(self._create_bill(self.legal_entity, self.product_service, 10000.0))

    def test_vat_withholding_alerts(self):
        bill = self._create_bill(self.individual, self.product_service, 10000.0)
        self.assertFalse({'l10n_ma_vat_withholding_100', 'l10n_ma_partner_vat_missing'} & (bill.alerts or {}).keys())

        supplier = self.env['res.partner'].create({
            'name': "Individual without certificate nor Tax ID",
            'l10n_ma_is_individual': True,
            'country_id': self.env.ref('base.ma').id,
        })
        bill = self._create_bill(supplier, self.product_service, 10000.0)
        self.assertTrue({'l10n_ma_vat_withholding_100', 'l10n_ma_partner_vat_missing'} <= bill.alerts.keys())

    def test_vat_withholding_services_only(self):
        with self.assertRaises(ValidationError):
            self.product_goods.l10n_ma_vat_withholding = True
        # Turning a service into a good removes the flag.
        self.product_service.type = 'consu'
        self.assertFalse(self.product_service.l10n_ma_vat_withholding)

    def test_vat_withholding_threshold(self):
        """ Example of NC 735: a bill of 5,000 MAD or less including taxes is withheld once the bills of services of
        the supplier in the month, up to it, total more than 50,000 MAD.
        """
        # 4,800 MAD including taxes.
        self._assert_withholding_tax(self._create_bill(self.individual, self.product_service, 4000.0, '2026-03-02'))
        # Goods don't count: 4,800 + 4,800 = 9,600 MAD.
        self._create_bill(self.individual, self.product_goods, 50000.0, '2026-03-03')
        self._assert_withholding_tax(self._create_bill(self.individual, self.product_service, 4000.0, '2026-03-04'))
        # 45,000 MAD including taxes.
        self._assert_withholding_tax(
            self._create_bill(self.individual, self.product_service, 37500.0, '2026-03-05'),
            'ma_wht_vat_75_20_purchase',
        )
        # 9,600 + 45,000 + 4,800 = 59,400 MAD.
        self._assert_withholding_tax(
            self._create_bill(self.individual, self.product_service, 4000.0, '2026-03-25'),
            'ma_wht_vat_75_20_purchase',
        )
        # The bills dated after it don't count.
        self._assert_withholding_tax(self._create_bill(self.individual, self.product_service, 4000.0, '2026-03-01'))
        # A new month starts a new total.
        self._assert_withholding_tax(self._create_bill(self.individual, self.product_service, 4000.0, '2026-04-01'))

    def test_vat_withholding_kept_as_set(self):
        """ The tax set by the user is kept, and the bill is not changed when posted again. """
        bill = self._create_invoice_one_line(
            move_type='in_invoice',
            partner_id=self.individual,
            product_id=self.product_service,
            price_unit=10000.0,
            invoice_date='2026-03-10',
        )
        bill.invoice_line_ids.tax_ids |= self.chart_template.ref('ma_wht_vat_100_20_purchase')
        bill.action_post()
        self._assert_withholding_tax(bill, 'ma_wht_vat_100_20_purchase')

        bill.button_draft()
        bill.invoice_line_ids.tax_ids = self.chart_template.ref('vat_in_20_140')
        bill.action_post()
        self._assert_withholding_tax(bill)

    def test_vat_withheld_by_customer(self):
        invoice = self._create_invoice_one_line(
            partner_id=self.legal_entity,
            product_id=self.product_service,
            tax_ids=self.chart_template.ref('vat_out_20_81'),
            price_unit=10000.0,
            invoice_date='2026-03-10',
            post=True,
        )
        wizard = self._register_payment(invoice, withhold='withhold_pay')
        wizard.withholding_line_ids = [Command.create({
            'tax_id': self.chart_template.ref('ma_wht_vat_75_20_sale').id,
            'base_amount': 10000.0,
        })]
        self.assertEqual(wizard.withholding_net_amount, 10500.0)
        payment = wizard._create_payments()
        withholding_line = payment.move_id.line_ids.filtered('tax_line_id')
        self.assertRecordValues(withholding_line, [{
            'account_id': self.chart_template.ref('pcg_34581').id,
            'balance': 1500.0,
        }])
        self.assertEqual(withholding_line.tax_tag_ids.mapped('name'), ['131T'])
