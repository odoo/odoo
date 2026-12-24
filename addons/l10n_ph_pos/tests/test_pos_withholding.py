# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.common import CommonPosTest


@tagged('post_install', '-at_install', 'post_install_l10n')
class TestPosWithholding(CommonPosTest):

    @classmethod
    @CommonPosTest.setup_country('ph')
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_users()
        cls.env['account.journal']._ensure_company_account_journal()  # The cashier can't create it.
        ChartTemplate = cls.env['account.chart.template']
        cls.withholding_tax = ChartTemplate.ref('l10n_ph_tax_sale_0_5_wc830')
        cls.other_withholding_tax = ChartTemplate.ref('l10n_ph_tax_sale_10_wi516')
        cls.product = cls.create_pos_product('Withheld', 1000.0, cls.withholding_tax.ids)
        cls.other_product = cls.create_pos_product('Not withheld', 1000.0)
        cls.customer.vat = '789-456-123-000'
        cls.default_partner = cls.pos_config_usd.default_partner_id

    def _assert_withheld(self, expected_amounts):
        """ Assert the amount withheld by each partner, on all the journal entries. """
        amounts = self.env['account.move.line']._read_group(
            [('company_id', '=', self.company.id), ('parent_state', '=', 'posted'), ('tax_line_id.is_withholding_tax', '=', True)],
            ['partner_id'], ['balance:sum'],
        )
        self.assertEqual({partner: amount for partner, amount in amounts if not self.company_currency.is_zero(amount)}, expected_amounts)

    def _refund_product(self, order, product):
        """ Refund one unit of the product by bank. """
        refund = order._refund()
        refund.lines.filtered(lambda line: line.product_id != product).unlink()
        refund.lines.qty = -1
        refund.lines._onchange_amount_line_all()
        refund._compute_prices()
        refund.to_invoice = False
        self.make_payment(refund, self.bank_pm)
        return refund

    def test_withholding_on_session_receipt_and_invoice(self):
        """ The bank payments withhold for the customer of the order, invoiced or not, the share paid in cash staying
        due. The cashier may have no access to accounting. """
        orders = self.env['pos.order'].with_user(self.pos_user).sync_from_ui([
            self._create_ui_order_data([(self.product, 1)], payments, customer, to_invoice=to_invoice, amount_total=1000.0, amount_paid=1000.0)
            for payments, customer, to_invoice in (
                ([(self.bank_pm, 1000.0)], self.customer, True),
                ([(self.bank_pm, 1000.0)], self.customer, False),
                ([(self.bank_pm, 1000.0)], False, False),
                ([(self.bank_pm, 600.0), (self.cash_pm, 400.0)], False, False),
            )
        ])['pos.order']
        session = self.pos_config_usd.current_session_id
        session.with_user(self.pos_user).close_session_from_ui({self.cash_pm.id: 400.0})

        invoice = self.env['pos.order'].browse(orders[0]['id']).account_move
        receipt = session.sale_move_ids
        self.assertRecordValues(invoice | receipt, [
            {'amount_residual': 0.0, 'withholding_total_amount_currency': 5.0, 'withholding_residual_amount_currency': 0.0},
            {'amount_residual': 0.0, 'withholding_total_amount_currency': 15.0, 'withholding_residual_amount_currency': 2.0},
        ])
        self._assert_withheld({self.customer: 10.0, self.default_partner: 8.0})

    def test_withholding_share_of_each_payment(self):
        """ The payments withhold the taxes of the orders they pay, adding up to what is due and never more. """
        bank, cash, other_bank = self.bank_pm, self.cash_pm, self.bank_pm.copy({'name': 'Other Bank'})
        self.pos_config_usd.payment_method_ids += other_bank
        self.company.tax_calculation_rounding_method = 'round_per_line'
        taxes = self.env['account.chart.template'].ref('l10n_ph_tax_sale_12') | self.other_withholding_tax
        vat_product = self.create_pos_product('VAT', 935.0, taxes.ids)
        small_product = self.create_pos_product('Small', 1.1, self.withholding_tax.ids)
        discount = self.create_pos_product(
            'Discount', -100.0, self.withholding_tax.ids,
            property_account_income_id=self.company.income_account_id.copy({'code': '499998'}).id,
        )
        for name, orders, withholding_lines in (
            ('example of the spec', [([(vat_product, 1)], [(bank, 349.07), (other_bank, 698.13)])], [(311.67, 31.17), (623.33, 62.33)]),
            ('share too small', [([(small_product, 1), (self.other_product, 1)], [(bank, 2.0), (other_bank, 999.1)])], [(1.1, 0.01)]),
            ('discount on another account', [([(self.product, 1), (discount, 1)], [(bank, 900.0)])], [(900.0, 4.5)]),
            ('change given in cash', [([(self.product, 1)], [(bank, 1100.0), (cash, -100.0)])], [(1000.0, 5.0)]),
            ('orders rounded together on the receipt', [([(small_product, 1)], [(bank, 1.1)])] * 3, [(3.3, 0.02)]),
            ('order paid in cash', [([(self.product, 1)], [(cash, 1000.0)]), ([(self.other_product, 1)], [(bank, 1000.0)])], []),
        ):
            with self.subTest(name):
                for lines, payments in orders:
                    self.create_pos_order(lines, payments)
                receipt = self.close_pos_session().sale_move_ids
                self.assertEqual(receipt.amount_residual, 0.0)
                self.assertCountEqual(
                    [(line.base_amount, line.amount) for line in receipt.matched_payment_ids.withholding_line_ids],
                    withholding_lines,
                )

    def test_withholding_invoice_after_closing(self):
        """ Invoicing an order moves what its receipt withheld to the customer, the share on customer account staying
        fully due. """
        self.customer.vat = False  # Withheld under the default partner by the receipt.
        order = self.create_pos_order([(self.product, 1)], [(self.bank_pm, 400.0), (self.credit_pm, 600.0)], self.customer)
        self.create_pos_order([(self.product, 1)], [(self.bank_pm, 1000.0)])
        self.close_pos_session()
        self._assert_withheld({self.default_partner: 7.0})

        self.env.invalidate_all()  # The cashier has no access to the accounting payments.
        invoice = order.with_user(self.pos_user)._generate_pos_order_invoice().with_env(self.env)
        self._assert_withheld({self.customer: 2.0, self.default_partner: 5.0})
        open_lines = self.env['account.move.line'].search([
            ('account_id', '=', self.customer.property_account_receivable_id.id),
            ('parent_state', '=', 'posted'),
            ('reconciled', '=', False),
        ])
        self.assertRecordValues(open_lines, [{'move_id': invoice.id, 'amount_residual': 600.0}])

    def test_withholding_consolidated_invoice(self):
        """ The shares add up to the withholding of the invoice, its orders being closed in several sessions. """
        product = self.create_pos_product('Product 100.5', 100.5, self.withholding_tax.ids)
        orders = self.env['pos.order']
        for lines in ([(product, 2)], [(product, 1), (product, 1)]):
            orders |= self.create_pos_order(lines, [(self.bank_pm, 201.0)], self.customer)
            self.close_pos_session()
        self.assertRecordValues(orders._generate_pos_order_invoice(), [{
            'amount_residual': 0.0,
            'withholding_total_amount_currency': 2.01,
            'withholding_deducted_amount_currency': 2.01,
        }])

    def test_withholding_consolidated_invoice_with_refund(self):
        """ A refund reverses its share in the invoice it's consolidated in, the session being closed or not. """
        for product, is_closed, withheld_amount in (
            (self.product, False, 5.0),
            (self.product, True, 5.0),
            (self.other_product, False, -5.0),
        ):
            with self.subTest(product=product.name, is_closed=is_closed):
                sale = self.create_pos_order([(self.product, 2)], [(self.bank_pm, 2000.0)], self.customer)
                refund = self._refund_product(sale, self.product)
                if product == self.product:
                    orders = sale | refund
                else:
                    orders = self.create_pos_order([(product, 2)], [(self.bank_pm, 2000.0)], self.customer) | refund
                if is_closed:
                    self.close_pos_session()
                self.assertRecordValues(orders._generate_pos_order_invoice(), [{
                    'amount_residual': 0.0,
                    'withholding_total_amount_currency': withheld_amount,
                    'withholding_deducted_amount_currency': withheld_amount,
                }])

    def test_withholding_refund(self):
        """ A refund reverses the share of its products which was withheld, before and after being invoiced. """
        product = self.create_pos_product('Other withheld', 1000.0, self.other_withholding_tax.ids)
        for payments, reversed_amounts in (
            ([(self.bank_pm, 1000.0), (self.cash_pm, 1000.0)], (2.5, 50.0)),
            ([(self.cash_pm, 2000.0)], (0.0, 0.0)),
        ):
            with self.subTest(reversed_amounts=reversed_amounts):
                order = self.create_pos_order([(self.product, 1), (product, 1)], payments, self.customer)
                free_order = self.create_pos_order([(self.product, 1, 100.0)], [], self.customer)
                free_order._refund().action_pos_order_paid()
                refunds = [self._refund_product(order, refunded_product) for refunded_product in (self.product, product)]
                self.close_pos_session()
                self._assert_withheld({})
                for refund, reversed_amount in zip(refunds, reversed_amounts):
                    self.assertEqual(refund._generate_pos_order_invoice().withholding_deducted_amount_currency, reversed_amount)

    def test_withholding_exchange(self):
        """ Exchanging a product reverses no withholding, neither its own nor the one of the other orders, and still
        withholds the other taxes of the products bought. """
        vat = self.env['account.chart.template'].ref('l10n_ph_tax_sale_12')
        vat.price_include_override = 'tax_included'
        sold_product = self.create_pos_product('Returned', 1120.0, (vat | self.withholding_tax).ids)
        product = self.create_pos_product('Both taxes', 1120.0, (vat | self.withholding_tax | self.other_withholding_tax).ids)
        for other_price, payments, withholding_lines in (
            (1120.0, [], [(self.withholding_tax, 1000.0, 5.0)]),
            (3000.0, [(self.bank_pm, 1880.0)], [(self.withholding_tax, 1000.0, 5.0), (self.other_withholding_tax, 1000.0, 100.0)]),
        ):
            with self.subTest(other_price=other_price):
                self.other_product.list_price = other_price
                self.create_pos_order([(self.product, 1)], [(self.bank_pm, 1000.0)])
                self.create_pos_order([(sold_product, -2), (product, 1), (self.other_product, 1)], payments)
                receipt = self.close_pos_session().sale_move_ids
                self.assertEqual(receipt.amount_residual, 0.0)
                self.assertCountEqual(
                    [(line.tax_id, line.base_amount, line.amount) for line in receipt.matched_payment_ids.withholding_line_ids],
                    withholding_lines,
                )
