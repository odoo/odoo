# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import UserError
from odoo.tests import Form, tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestFlatRateScheme(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_chart_template('uk')
    def setUpClass(cls):
        super().setUpClass()
        ChartTemplate = cls.env['account.chart.template']
        cls.fiscal_position_frs = ChartTemplate.ref('account_fiscal_position_flat_rate_scheme')
        cls.tax_purchase_goods = ChartTemplate.ref('PT_20_G')
        cls.tax_purchase_services = ChartTemplate.ref('PT_20_S')
        cls.tax_purchase_capital_goods = ChartTemplate.ref('PT_20_FRS')
        cls.tax_purchase_irrecoverable = ChartTemplate.ref('PT_20_FRS_IRRECOVERABLE')

        cls.product_goods = cls._create_product(name='Goods', type='consu')
        cls.product_service = cls._create_product(name='Service', type='service')

    def test_frs_irrecoverable_purchases(self):
        """ Under the Flat Rate Scheme fiscal position, the standard purchase taxes become the irrecoverable one: its VAT
        is part of the cost of the purchase, booked on the account of the purchased line, without any tax grid.
        """
        for tax in self.tax_purchase_goods + self.tax_purchase_services:
            with self.subTest(tax=tax.name):
                self.assertEqual(self.fiscal_position_frs.map_tax(tax), self.tax_purchase_irrecoverable)

        bill = self._create_invoice_one_line(
            move_type='in_invoice',
            price_unit=100.0,
            tax_ids=self.tax_purchase_irrecoverable,
            invoice_date='2025-01-15',
            post=True,
        )
        tax_line = bill.line_ids.filtered('tax_line_id')
        self.assertRecordValues(tax_line, [{
            'account_id': bill.invoice_line_ids.account_id.id,
            'balance': 20.0,
            'tax_tag_ids': [],
        }])

    def test_frs_capital_goods_threshold(self):
        """ The VAT on capital goods can only be reclaimed on a single purchase of goods costing £2,000 or
        more, including VAT. The draft bill warns about it, and cannot be confirmed until the tax is changed.
        """
        for name, lines, expected_alert in (
            ("goods of £3,000 including VAT", [(2500.0, self.product_goods)], False),
            ("goods bought together", [(1500.0, self.product_goods), (700.0, self.product_goods)], False),
            ("no product", [(2500.0, None)], False),
            ("goods below £2,000 including VAT", [(1500.0, self.product_goods)], True),
            ("service", [(2500.0, self.product_service)], True),
        ):
            with self.subTest(name):
                bill = self._create_invoice(
                    move_type='in_invoice',
                    invoice_date='2025-01-15',
                    invoice_line_ids=[
                        self._prepare_invoice_line(price_unit=price_unit, product_id=product, tax_ids=self.tax_purchase_capital_goods)
                        for price_unit, product in lines
                    ],
                )
                self.assertEqual('l10n_uk_frs_capital_goods' in (bill.alerts or {}), expected_alert)

        # The banner also follows the edition of the bill
        with Form(bill) as bill_form:
            with bill_form.invoice_line_ids.edit(0) as line_form:
                line_form.price_unit = 3000.0
            self.assertIn('l10n_uk_frs_capital_goods', bill_form.alerts)

        with self.assertRaises(UserError):
            bill.action_post()

        bill.invoice_line_ids.tax_ids = self.tax_purchase_irrecoverable
        bill.action_post()
        self.assertEqual(bill.state, 'posted')
