# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import odoo

from odoo import fields, tools
from odoo.addons.point_of_sale.tests.common import TestPoSCommon

@odoo.tests.tagged('post_install', '-at_install')
class TestPoSOtherCurrencyConfig(TestPoSCommon):
    """ Test PoS with basic configuration
    """

    def setUp(self):
        super(TestPoSOtherCurrencyConfig, self).setUp()

        self.config = self.other_currency_config
        self.product1 = self.create_product('Product 1', self.categ_basic, 10.0, 5)
        self.product2 = self.create_product('Product 2', self.categ_basic, 20.0, 10)
        self.product3 = self.create_product('Product 3', self.categ_basic, 30.0, 15)
        self.product4 = self.create_product('Product 4', self.categ_anglo, 100, 50)
        self.product5 = self.create_product('Product 5', self.categ_anglo, 200, 70)
        self.product6 = self.create_product('Product 6', self.categ_anglo, 45.3, 10.73)
        self.product7 = self.create_product('Product 7', self.categ_basic, 7, 7, tax_ids=self.taxes['tax7'].ids)
        self.adjust_inventory(
            [self.product1, self.product2, self.product3, self.product4, self.product5, self.product6, self.product7],
            [100, 50, 50, 100, 100, 100, 100]
        )
        # change the price of product2 to 12.99 fixed. No need to convert.
        pricelist_item = self.env['product.pricelist.item'].create({
            'product_tmpl_id': self.product2.product_tmpl_id.id,
            'fixed_price': 12.99,
        })
        self.config.pricelist_id.write({'item_ids': [(6, 0, (self.config.pricelist_id.item_ids | pricelist_item).ids)]})

        self.expense_account = self.categ_anglo.property_account_expense_categ_id
        self.valuation_account = self.categ_anglo.property_stock_valuation_account_id

    def test_01_check_product_cost(self):
        # Product price should be half of the original price because currency rate is 0.5.
        # (see `self._create_other_currency_config` method)
        # Except for product2 where the price is specified in the pricelist.

        self.assertAlmostEqual(self.config.pricelist_id._get_product_price(self.product1, 1), 5.00)
        self.assertAlmostEqual(self.config.pricelist_id._get_product_price(self.product2, 1), 12.99)
        self.assertAlmostEqual(self.config.pricelist_id._get_product_price(self.product3, 1), 15.00)
        self.assertAlmostEqual(self.config.pricelist_id._get_product_price(self.product4, 1), 50)
        self.assertAlmostEqual(self.config.pricelist_id._get_product_price(self.product5, 1), 100)
        self.assertAlmostEqual(self.config.pricelist_id._get_product_price(self.product6, 1), 22.65)
        self.assertAlmostEqual(self.config.pricelist_id._get_product_price(self.product7, 1), 3.50)

    def test_02_orders_without_invoice(self):
        """ orders without invoice

        Orders
        ======
        +---------+----------+-----------+----------+-----+-------+
        | order   | payments | invoiced? | product  | qty | total |
        +---------+----------+-----------+----------+-----+-------+
        | order 1 | cash     | no        | product1 |  10 |    50 |
        |         |          |           | product2 |  10 | 129.9 |
        |         |          |           | product3 |  10 |   150 |
        +---------+----------+-----------+----------+-----+-------+
        | order 2 | cash     | no        | product1 |   5 |    25 |
        |         |          |           | product2 |   5 | 64.95 |
        +---------+----------+-----------+----------+-----+-------+
        | order 3 | bank     | no        | product2 |   5 | 64.95 |
        |         |          |           | product3 |   5 |    75 |
        +---------+----------+-----------+----------+-----+-------+

        Expected Result
        ===============
        +---------------------+---------+-----------------+
        | account             | balance | amount_currency |
        +---------------------+---------+-----------------+
        | sale_account        | -1119.6 |         -559.80 |
        | pos receivable bank |   279.9 |          139.95 |
        | pos receivable cash |   839.7 |          419.85 |
        +---------------------+---------+-----------------+
        | Total balance       |     0.0 |            0.00 |
        +---------------------+---------+-----------------+
        """

        def _before_closing_cb():
            # check values before closing the session
            self.assertEqual(3, self.pos_session.order_count)
            orders_total = sum(order.amount_total for order in self.pos_session.order_ids)
            self.assertAlmostEqual(orders_total, self.pos_session.total_payments_amount, msg='Total order amount should be equal to the total payment amount.')

        self._run_test({
            'payment_methods': self.cash_pm2 | self.bank_pm2,
            'orders': [
                {'pos_order_lines_ui_args': [(self.product1, 10), (self.product2, 10), (self.product3, 10)], 'uuid': '00100-010-0001'},
                {'pos_order_lines_ui_args': [(self.product1, 5), (self.product2, 5)], 'uuid': '00100-010-0002'},
                {'pos_order_lines_ui_args': [(self.product2, 5), (self.product3, 5)], 'payments': [(self.bank_pm2, 139.95)], 'uuid': '00100-010-0003'},
            ],
            'before_closing_cb': _before_closing_cb,
            'journal_entries_before_closing': {},
            'journal_entries_after_closing': {
                'session_journal_entry': {
                    'line_ids': [
                        {'account_id': self.sales_account.id, 'partner_id': False, 'debit': 0, 'credit': 1119.6, 'reconciled': False, 'amount_currency': -559.80},
                        {'account_id': self.bank_pm2.receivable_account_id.id, 'partner_id': False, 'debit': 279.9, 'credit': 0, 'reconciled': True, 'amount_currency': 139.95},
                        {'account_id': self.cash_pm2.receivable_account_id.id, 'partner_id': False, 'debit': 839.7, 'credit': 0, 'reconciled': True, 'amount_currency': 419.85},
                    ],
                },
                'cash_statement': [
                    ((419.85, ), {
                        'line_ids': [
                            {'account_id': self.cash_pm2.journal_id.default_account_id.id, 'partner_id': False, 'debit': 839.7, 'credit': 0, 'reconciled': False, 'amount_currency': 419.85},
                            {'account_id': self.cash_pm2.receivable_account_id.id, 'partner_id': False, 'debit': 0, 'credit': 839.7, 'reconciled': True, 'amount_currency': -419.85},
                        ]
                    }),
                ],
                'bank_payments': [
                    ((139.95, ), {
                        'line_ids': [
                            {'account_id': self.bank_pm2.outstanding_account_id.id, 'partner_id': False, 'debit': 279.9, 'credit': 0, 'reconciled': False, 'amount_currency': 139.95},
                            {'account_id': self.bank_pm2.receivable_account_id.id, 'partner_id': False, 'debit': 0, 'credit': 279.9, 'reconciled': True, 'amount_currency': -139.95},
                        ]
                    }),
                ],
            },
        })

    def test_03_orders_with_invoice(self):
        """ orders with invoice

        Orders
        ======
        +---------+----------+---------------+----------+-----+-------+
        | order   | payments | invoiced?     | product  | qty | total |
        +---------+----------+---------------+----------+-----+-------+
        | order 1 | cash     | no            | product1 |  10 |    50 |
        |         |          |               | product2 |  10 | 129.9 |
        |         |          |               | product3 |  10 |   150 |
        +---------+----------+---------------+----------+-----+-------+
        | order 2 | cash     | yes, customer | product1 |   5 |    25 |
        |         |          |               | product2 |   5 | 64.95 |
        +---------+----------+---------------+----------+-----+-------+
        | order 3 | bank     | yes, customer | product2 |   5 | 64.95 |
        |         |          |               | product3 |   5 |    75 |
        +---------+----------+---------------+----------+-----+-------+

        Expected Result
        ===============
        +---------------------+---------+-----------------+
        | account             | balance | amount_currency |
        +---------------------+---------+-----------------+
        | sale_account        |  -659.8 |         -329.90 |
        | pos receivable bank |   279.9 |          139.95 |
        | pos receivable cash |   839.7 |          419.85 |
        | invoice receivable  |  -179.9 |          -89.95 |
        | invoice receivable  |  -279.9 |         -139.95 |
        +---------------------+---------+-----------------+
        | Total balance       |     0.0 |            0.00 |
        +---------------------+---------+-----------------+
        """

        def _before_closing_cb():
            # check values before closing the session
            self.assertEqual(3, self.pos_session.order_count)
            orders_total = sum(order.amount_total for order in self.pos_session.order_ids)
            self.assertAlmostEqual(orders_total, self.pos_session.total_payments_amount, msg='Total order amount should be equal to the total payment amount.')

        self._run_test({
            'payment_methods': self.cash_pm2 | self.bank_pm2,
            'orders': [
                {'pos_order_lines_ui_args': [(self.product1, 10), (self.product2, 10), (self.product3, 10)], 'uuid': '00100-010-0001'},
                {'pos_order_lines_ui_args': [(self.product1, 5), (self.product2, 5)], 'is_invoiced': True, 'customer': self.customer, 'uuid': '00100-010-0002'},
                {'pos_order_lines_ui_args': [(self.product2, 5), (self.product3, 5)], 'payments': [(self.bank_pm2, 139.95)], 'is_invoiced': True, 'customer': self.customer, 'uuid': '00100-010-0003'},
            ],
            'before_closing_cb': _before_closing_cb,
            'journal_entries_before_closing': {
                '00100-010-0002': {
                    'payments': [
                        ((self.cash_pm2, 89.95), {
                            'line_ids': [
                                {'account_id': self.c1_receivable.id, 'partner_id': self.customer.id, 'debit': 0, 'credit': 179.90, 'reconciled': True, 'amount_currency': -89.95},
                                {'account_id': self.pos_receivable_account.id, 'partner_id': False, 'debit': 179.90, 'credit': 0, 'reconciled': False, 'amount_currency': 89.95},
                            ]
                        }),
                    ],
                },
                '00100-010-0003': {
                    'payments': [
                        ((self.bank_pm2, 139.95), {
                            'line_ids': [
                                {'account_id': self.c1_receivable.id, 'partner_id': self.customer.id, 'debit': 0, 'credit': 279.9, 'reconciled': True, 'amount_currency': -139.95},
                                {'account_id': self.pos_receivable_account.id, 'partner_id': False, 'debit': 279.9, 'credit': 0, 'reconciled': False, 'amount_currency': 139.95},
                            ]
                        }),
                    ],
                },
            },
            'journal_entries_after_closing': {
                'session_journal_entry': {
                    'line_ids': [
                        {'account_id': self.sales_account.id, 'partner_id': False, 'debit': 0, 'credit': 659.8, 'reconciled': False, 'amount_currency': -329.90},
                        {'account_id': self.bank_pm2.receivable_account_id.id, 'partner_id': False, 'debit': 279.9, 'credit': 0, 'reconciled': True, 'amount_currency': 139.95},
                        {'account_id': self.cash_pm2.receivable_account_id.id, 'partner_id': False, 'debit': 839.7, 'credit': 0, 'reconciled': True, 'amount_currency': 419.85},
                        {'account_id': self.pos_receivable_account.id, 'partner_id': False, 'debit': 0, 'credit': 179.90, 'reconciled': True, 'amount_currency': -89.95},
                        {'account_id': self.pos_receivable_account.id, 'partner_id': False, 'debit': 0, 'credit': 279.9, 'reconciled': True, 'amount_currency': -139.95},
                    ],
                },
                'cash_statement': [
                    ((419.85, ), {
                        'line_ids': [
                            {'account_id': self.cash_pm2.journal_id.default_account_id.id, 'partner_id': False, 'debit': 839.7, 'credit': 0, 'reconciled': False, 'amount_currency': 419.85},
                            {'account_id': self.cash_pm2.receivable_account_id.id, 'partner_id': False, 'debit': 0, 'credit': 839.7, 'reconciled': True, 'amount_currency': -419.85},
                        ]
                    }),
                ],
                'bank_payments': [
                    ((139.95, ), {
                        'line_ids': [
                            {'account_id': self.bank_pm2.outstanding_account_id.id, 'partner_id': False, 'debit': 279.9, 'credit': 0, 'reconciled': False, 'amount_currency': 139.95},
                            {'account_id': self.bank_pm2.receivable_account_id.id, 'partner_id': False, 'debit': 0, 'credit': 279.9, 'reconciled': True, 'amount_currency': -139.95},
                        ]
                    }),
                ],
            },
        })

    def test_04_anglo_saxon_products(self):
        """
        ======
        Orders
        ======
        +---------+----------+-----------+----------+-----+----------+------------+
        | order   | payments | invoiced? | product  | qty |    total | total cost |
        |         |          |           |          |     |          |            |
        +---------+----------+-----------+----------+-----+----------+------------+
        | order 1 | cash     | no        | product4 |   7 |      700 |        350 |
        |         |          |           | product5 |   7 |     1400 |        490 |
        +---------+----------+-----------+----------+-----+----------+------------+
        | order 2 | cash     | no        | product5 |   6 |     1200 |        420 |
        |         |          |           | product4 |   6 |      600 |        300 |
        |         |          |           | product6 |  49 |   2219.7 |     525.77 |
        +---------+----------+-----------+----------+-----+----------+------------+
        | order 3 | cash     | no        | product5 |   2 |      400 |        140 |
        |         |          |           | product6 |  13 |    588.9 |     139.49 |
        +---------+----------+-----------+----------+-----+----------+------------+
        | order 4 | cash     | no        | product6 |   1 |     45.3 |      10.73 |
        +---------+----------+-----------+----------+-----+----------+------------+

        ===============
        Expected Result
        ===============
        +---------------------+------------+-----------------+
        | account             |    balance | amount_currency |
        +---------------------+------------+-----------------+
        | sale_account        |   -7153.90 |        -3576.95 |
        | pos_receivable-cash |    7153.90 |         3576.95 |
        | expense_account     |    2375.99 |         2375.99 |
        | output_account      |   -2375.99 |        -2375.99 |
        +---------------------+------------+-----------------+
        | Total balance       |       0.00 |            0.00 |
        +---------------------+------------+-----------------+
        """

        self._run_test({
            'payment_methods': self.cash_pm2,
            'orders': [
                {'pos_order_lines_ui_args': [(self.product4, 7), (self.product5, 7)], 'uuid': '00100-010-0001'},
                {'pos_order_lines_ui_args': [(self.product5, 6), (self.product4, 6), (self.product6, 49)], 'uuid': '00100-010-0002'},
                {'pos_order_lines_ui_args': [(self.product5, 2), (self.product6, 13)], 'uuid': '00100-010-0003'},
                {'pos_order_lines_ui_args': [(self.product6, 1)], 'uuid': '00100-010-0004'},
            ],
            'journal_entries_before_closing': {},
            'journal_entries_after_closing': {
                'session_journal_entry': {
                    'line_ids': [
                        {'account_id': self.sales_account.id, 'partner_id': False, 'debit': 0, 'credit': 7153.90, 'reconciled': False, 'amount_currency': -3576.95},
                        {'account_id': self.expense_account.id, 'partner_id': False, 'debit': 2375.99, 'credit': 0, 'reconciled': False, 'amount_currency': 2375.99},
                        {'account_id': self.cash_pm2.receivable_account_id.id, 'partner_id': False, 'debit': 7153.90, 'credit': 0, 'reconciled': True, 'amount_currency': 3576.95},
                        {'account_id': self.valuation_account.id, 'partner_id': False, 'debit': 0, 'credit': 2375.99, 'reconciled': False, 'amount_currency': -2375.99},
                    ],
                },
                'cash_statement': [
                    ((3576.95, ), {
                        'line_ids': [
                            {'account_id': self.cash_pm2.journal_id.default_account_id.id, 'partner_id': False, 'debit': 7153.90, 'credit': 0, 'reconciled': False, 'amount_currency': 3576.95},
                            {'account_id': self.cash_pm2.receivable_account_id.id, 'partner_id': False, 'debit': 0, 'credit': 7153.90, 'reconciled': True, 'amount_currency': -3576.95},
                        ]
                    }),
                ],
                'bank_payments': [],
            },
        })

    def test_05_tax_base_amount(self):
        self._run_test({
            'payment_methods': self.cash_pm2,
            'orders': [
                {'pos_order_lines_ui_args': [(self.product7, 7)], 'uuid': '00100-010-0001'},
            ],
            'journal_entries_before_closing': {},
            'journal_entries_after_closing': {
                'session_journal_entry': {
                    'line_ids': [
                        {'account_id': self.tax_received_account.id, 'partner_id': False, 'debit': 0, 'credit': 3.43, 'reconciled': False, 'amount_currency': -1.715, 'tax_base_amount': -49},
                        {'account_id': self.sales_account.id, 'partner_id': False, 'debit': 0, 'credit': 49, 'reconciled': False, 'amount_currency': -24.5, 'tax_base_amount': 0},
                        {'account_id': self.cash_pm2.receivable_account_id.id, 'partner_id': False, 'debit': 52.43, 'credit': 0, 'reconciled': True, 'amount_currency': 26.215, 'tax_base_amount': 0},
                    ],
                },
                'cash_statement': [
                    ((26.215, ), {
                        'line_ids': [
                            {'account_id': self.cash_pm2.journal_id.default_account_id.id, 'partner_id': False, 'debit': 52.43, 'credit': 0, 'reconciled': False, 'amount_currency': 26.215},
                            {'account_id': self.cash_pm2.receivable_account_id.id, 'partner_id': False, 'debit': 0, 'credit': 52.43, 'reconciled': True, 'amount_currency': -26.215},
                        ]
                    }),
                ],
                'bank_payments': [],
            },
        })

    def test_bank_journal_balance(self):
        """Verify that debit and credit are balanced when adding a difference to the bank."""

        # Make a sale paid by bank
        self.other_currency_config.open_ui()
        session_id = self.other_currency_config.current_session_id
        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': session_id.id,
            'partner_id': False,
            'lines': [(0, 0, {
                'name': 'OL/0001',
                'product_id': self.product1.id,
                'price_unit': 10.00,
                'discount': 0,
                'qty': 1,
                'tax_ids': False,
                'price_subtotal': 10.00,
                'price_subtotal_incl': 10.00,
            })],
            'pricelist_id': self.other_currency_config.pricelist_id.id,
            'amount_paid': 10.00,
            'amount_total': 10.00,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': False,
        })

        # Make payment
        payment_context = {"active_ids": order.ids, "active_id": order.id}
        order_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': order.amount_total,
            'payment_method_id': self.bank_pm2.id
        })
        order_payment.with_context(**payment_context).check()

        # Close session with counted +10 for bank compared with expected
        session_id.action_pos_session_closing_control(bank_payment_method_diffs={self.bank_pm2.id: 10.00})  # Real 20, expected 10, diff 10

        # Check debit/credit session's balance
        for move in session_id._get_related_account_moves():
            debit = credit = 0.0
            for line in move.line_ids:
                debit += line.debit
                credit += line.credit
            self.assertEqual(tools.float_compare(debit, credit, precision_rounding=self.other_currency_config.currency_id.rounding), 0)  # debit and credit should be equal

    def test_with_session_check_product_cost(self):
        def find_by(list_of_dicts, key, value):
            return next((d for d in list_of_dicts if d.get(key) == value), None)

        self.other_currency_config.open_ui()
        product = self.other_currency_config.current_session_id.load_data([])['product.product']

        self.assertAlmostEqual(find_by(product, 'id', self.product1.id)['lst_price'], 5.00)
        self.assertAlmostEqual(find_by(product, 'id', self.product2.id)['lst_price'], 10.00)
        self.assertAlmostEqual(find_by(product, 'id', self.product3.id)['lst_price'], 15.00)
        self.assertAlmostEqual(find_by(product, 'id', self.product4.id)['lst_price'], 50.00)
        self.assertAlmostEqual(find_by(product, 'id', self.product5.id)['lst_price'], 100.00)
        self.assertAlmostEqual(find_by(product, 'id', self.product6.id)['lst_price'], 22.65)
        self.assertAlmostEqual(find_by(product, 'id', self.product7.id)['lst_price'], 3.50)

    def test_pos_data_standard_price_converted(self):
        self.other_currency_config.open_ui()
        res = self.other_currency_config.current_session_id.load_data({})
        product1_data = next(filter(lambda product: product['display_name'] == "Product 1", res['product.product']))
        self.assertEqual(product1_data['standard_price'], 2.5)  # standard price should be converted

    def test_pos_data_shared_product_cost_currency(self):
        """ A product shared across companies (company_id = False) takes its sale-price
        currency from the main company but its cost currency from the active company.
        When the POS runs in a company whose currency differs from the main company, the
        cost (standard_price) must be converted from cost_currency_id, not currency_id,
        otherwise it gets wrongly multiplied by the exchange rate even though it is
        already expressed in the POS currency.
        """
        main_company = self.env['res.company']._get_main_company()
        self.assertNotEqual(main_company.currency_id, self.other_currency)

        other_company = self.env['res.company'].create({
            'name': 'Other Currency Company',
            'currency_id': self.other_currency.id,
        })
        self.env.user.company_ids |= other_company

        self.env['res.currency.rate'].create({
            'name': fields.Date.today(),
            'currency_id': main_company.currency_id.id,
            'rate': 2.0,
            'company_id': other_company.id,
        })

        shared_product = self.env['product.product'].create({
            'name': 'Shared Product',
            'available_in_pos': True,
            'is_storable': True,
            'taxes_id': [(5, 0, 0)],
            'lst_price': 100.0,
            'company_id': False,
        }).with_company(other_company)
        # standard_price is company-dependent: set it for the active company, where it
        # is therefore expressed in that company's currency (the "other" currency).
        shared_product.standard_price = 100.0

        self.assertEqual(shared_product.currency_id, main_company.currency_id)
        self.assertEqual(shared_product.cost_currency_id, self.other_currency)

        self.assertEqual(self.other_currency_config.currency_id, self.other_currency)
        [data] = shared_product._load_pos_data_read(shared_product, self.other_currency_config)

        self.assertAlmostEqual(data['standard_price'], 100.0)
        self.assertAlmostEqual(data['lst_price'], 50.0)

    def test_combo_prices_converted_to_pos_currency(self):
        # A combo's `base_price` and its items' `extra_price` are stored in the
        # company currency. When loaded in a PoS running another currency they
        # must be converted, just like standalone product prices (rate 0.5).
        combo = self.env['product.combo'].create({
            'name': 'Combo choice',
            'company_id': self.company.id,
            'combo_item_ids': [
                (0, 0, {'product_id': self.product1.product_variant_id.id, 'extra_price': 20.0}),
                (0, 0, {'product_id': self.product3.product_variant_id.id, 'extra_price': 0.0}),
            ],
        })
        # base_price is the min lst_price among the items, in company currency (product1 = 10.0).
        self.assertAlmostEqual(combo.base_price, 10.0)

        combo_read = self.env['product.combo']._load_pos_data_read(combo, self.config)[0]
        self.assertAlmostEqual(combo_read['base_price'], 5.0)

        combo_item_read = self.env['product.combo.item']._load_pos_data_read(combo.combo_item_ids, self.config)
        extra_prices = {rec['product_id']: rec['extra_price'] for rec in combo_item_read}
        self.assertAlmostEqual(extra_prices[self.product1.product_variant_id.id], 10.0)
        self.assertAlmostEqual(extra_prices[self.product3.product_variant_id.id], 0.0)

    def test_cash_rounding_difference_sign_in_company_currency(self):
        """ Each order's rounding difference is converted on its own, so their
        sum in company currency can end up with the opposite sign of the sum in
        the PoS currency. The closing rounding line must keep consistent signs.
        """
        self.other_currency.rate_ids.unlink()
        self.env['res.currency.rate'].create({
            'rate': 300,
            'currency_id': self.other_currency.id,
            'name': fields.Date.subtract(fields.Date.today(), days=1),
        })
        rounding_method = self.env['account.cash.rounding'].create({
            'name': 'Round to 5',
            'rounding': 5,
            'rounding_method': 'HALF-UP',
            'strategy': 'add_invoice_line',
            'profit_account_id': self.company.default_cash_difference_income_account_id.id,
            'loss_account_id': self.company.default_cash_difference_expense_account_id.id,
        })
        self.config.write({
            'cash_rounding': True,
            'rounding_method': rounding_method.id,
            'only_round_cash_method': False,
        })
        product_999 = self.create_product('Product 999', self.categ_basic, 1.0)
        product_1002 = self.create_product('Product 1002', self.categ_basic, 1.0)
        self.env['product.pricelist.item'].create([{
            'pricelist_id': self.config.pricelist_id.id,
            'product_tmpl_id': product.product_tmpl_id.id,
            'fixed_price': price,
        } for product, price in [(product_999, 999), (product_1002, 1002)]])

        session = self.open_new_session()
        # Rounding differences: 3 x +1 (0.0033 -> 0.00) and 1 x -2 (-0.0067 -> -0.01),
        # i.e. +1 in the PoS currency but -0.01 in the company currency.
        orders = [self.create_ui_order_data([(product_999, 1)], payments=[(self.cash_pm2, 1000)]) for _ in range(3)]
        orders.append(self.create_ui_order_data([(product_1002, 1)], payments=[(self.cash_pm2, 1000)]))
        self.env['pos.order'].sync_from_ui(orders)
        session.post_closing_cash_details(4000)
        # The sales (-13.33) and cash (+13.32) lines leave 0.01 to balance, as in
        # the Force Close Session wizard.
        session.action_pos_session_closing_control(session._get_balancing_account(), -0.01)

        self.assertEqual(session.state, 'closed')
        rounding_line = session.move_id.line_ids.filtered(lambda line: line.name == 'Rounding line')
        self.assertRecordValues(rounding_line, [{
            'account_id': rounding_method.profit_account_id.id,
            'amount_currency': -1.0,
            'balance': 0.0,
        }])

    def test_cash_rounding_amount_zero(self):
        ''' If each order's cash rounding cancell each other cash rounding,
            but the convertion can be an no 0 number, in this case, the
            session needs to be able to close.
        '''
        self.other_currency.rate_ids.unlink()
        self.env['res.currency.rate'].create({
            'rate': 5,
            'currency_id': self.other_currency.id,
            'name': fields.Date.subtract(fields.Date.today(), days=1),
        })
        rounding_method = self.env['account.cash.rounding'].create({
            'name': 'Round to 0.10',
            'rounding': 0.1,
            'rounding_method': 'HALF-UP',
            'strategy': 'add_invoice_line',
            'profit_account_id': self.company.default_cash_difference_income_account_id.id,
            'loss_account_id': self.company.default_cash_difference_expense_account_id.id,
        })
        self.config.write({
            'cash_rounding': True,
            'rounding_method': rounding_method.id,
            'only_round_cash_method': False,
        })
        product_point_4 = self.create_product('Product 999', self.categ_basic, 1.0)
        product_point_8 = self.create_product('Product 1002', self.categ_basic, 1.0)
        self.env['product.pricelist.item'].create([{
            'pricelist_id': self.config.pricelist_id.id,
            'product_tmpl_id': product.product_tmpl_id.id,
            'fixed_price': price,
        } for product, price in [(product_point_4, 1.04), (product_point_8, 1.08)]])
        session = self.open_new_session()
        # Roundings diferences can cancelate each other on the per-order, calculation, but
        # on the convertion can still have an non-zero value
        orders = [self.create_ui_order_data([(product_point_8, 1)], payments=[(self.cash_pm2, 1.10)]) for _ in range(2)]
        # pos currency: amount = 0.04; company currency: amount_converted = 0.0
        orders.append(self.create_ui_order_data([(product_point_4, 1)], payments=[(self.cash_pm2, 1.00)]))
        # pos currency: amount += -0.04 -> amount = 0.0; company currency amount_converted = -0.008 -> (half-up) -0.1
        self.env['pos.order'].sync_from_ui(orders)
        session.post_closing_cash_details(3.2)
        session.action_pos_session_closing_control(session._get_balancing_account())
        self.assertEqual(session.state, 'closed')
        rounding_line = session.move_id.line_ids.filtered(lambda line: line.name == 'Rounding line')
        self.assertRecordValues(rounding_line, [{
            'account_id': rounding_method.loss_account_id.id,
            'amount_currency': 0.0,
            'debit': 0.01,
        }])
