# Part of Odoo. See LICENSE file for full copyright and licensing details.
from unittest.mock import patch
from uuid import uuid4

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import Form, freeze_time
from odoo.tools import mute_logger

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


class TestPosAccounting(AccountTestInvoicingCommon):

    @classmethod
    def _get_main_company(self):
        return self.company_data['company']

    @classmethod
    def setUpClass(self):
        super().setUpClass()
        self.main_company = self._get_main_company()
        pos_manager = self.env.ref('point_of_sale.group_pos_manager')
        self.env.user.group_ids += pos_manager

        # Create journals
        self.bank_journal = self.env['account.journal'].create({
            'name': 'Bank Test',
            'type': 'bank',
            'company_id': self.main_company.id,
            'code': 'BNK',
            'sequence': 10,
        })
        self.cash_journal = self.env['account.journal'].create({
            'name': 'Cash Test',
            'type': 'cash',
            'company_id': self.main_company.id,
            'code': 'CSH',
            'sequence': 10,
        })
        self.config_sale_journal = self.env['account.journal'].create({
            'name': 'PoS Sale',
            'type': 'sale',
            'code': 'POSS',
            'company_id': self.company.id,
            'sequence': 12,
        })

        # Accounts
        self.bank_outstanding_account = self.copy_account(
            self.inbound_payment_method_line.payment_account_id,
            {'name': 'Outstanding Bank'},
        )

        # Create payment methods
        self.cash_pm = self.env['pos.payment.method'].create({
            'name': 'Cash',
            'type': 'cash',
            'journal_id': self.cash_journal.id,
        })
        self.customer_pm = self.env['pos.payment.method'].create({
            'name': 'Customer Account',
            'type': 'pay_later',
        })
        self.bank_pm = self.env['pos.payment.method'].create({
            'name': 'Bank',
            'type': 'bank',
            'journal_id': self.bank_journal.id,
            'outstanding_account_id': self.bank_outstanding_account.id,
        })

        # Create taxes with different rates
        self.tax_received_account = self.env['account.account'].create({
            'name': 'TAX_BASE',
            'code': 'TBASE',
            'account_type': 'asset_current',
        })
        tax_repartition = [
            (0, 0, {'repartition_type': 'base'}),
            (0, 0, {
                'repartition_type': 'tax',
                'account_id': self.tax_received_account.id,
            }),
        ]
        self.tax_6 = self.env['account.tax'].create({
            'name': 'Tax 6%',
            'amount_type': 'percent',
            'amount': 6,
            'invoice_repartition_line_ids': tax_repartition,
            'refund_repartition_line_ids': tax_repartition,
        })
        self.tax_12 = self.env['account.tax'].create({
            'name': 'Tax 12%',
            'amount_type': 'percent',
            'amount': 12,
            'invoice_repartition_line_ids': tax_repartition,
            'refund_repartition_line_ids': tax_repartition,
        })
        self.tax_21 = self.env['account.tax'].create({
            'name': 'Tax 21%',
            'amount_type': 'percent',
            'amount': 21,
            'invoice_repartition_line_ids': tax_repartition,
            'refund_repartition_line_ids': tax_repartition,
        })
        self.tax_fixed = self.env['account.tax'].create({
            'name': 'fixed amount tax',
            'amount_type': 'fixed',
            'amount': 1,
            'price_include_override': 'tax_excluded',
            'invoice_repartition_line_ids': tax_repartition,
            'refund_repartition_line_ids': tax_repartition,
        })

        # Create products with different tax configurations
        self.product_6 = self.env['product.product'].create({
            'name': 'Product 6%',
            'type': 'consu',
            'qty_available': 100,
            'is_storable': True,
            'list_price': 10,
            'taxes_id': [(6, 0, [self.tax_6.id])],
            'available_in_pos': True,
        })
        self.product_12 = self.env['product.product'].create({
            'name': 'Product 12%',
            'type': 'consu',
            'qty_available': 100,
            'is_storable': True,
            'list_price': 10,
            'taxes_id': [(6, 0, [self.tax_12.id])],
            'available_in_pos': True,
        })
        self.product_21 = self.env['product.product'].create({
            'name': 'Product 21%',
            'type': 'consu',
            'is_storable': True,
            'list_price': 10,
            'taxes_id': [(6, 0, [self.tax_21.id])],
            'available_in_pos': True,
        })
        self.product_6_12 = self.env['product.product'].create({
            'name': 'Product 6% + 12%',
            'type': 'consu',
            'is_storable': True,
            'list_price': 10,
            'taxes_id': [(6, 0, [self.tax_6.id, self.tax_12.id])],
            'available_in_pos': True,
        })
        taxes = [self.tax_6.id, self.tax_12.id, self.tax_21.id]
        self.product_6_12_21 = self.env['product.product'].create({
            'name': 'Product 6% + 12% + 21%',
            'type': 'consu',
            'is_storable': True,
            'list_price': 10,
            'taxes_id': [(6, 0, taxes)],
            'available_in_pos': True,
        })

        # Create different partners to use customer account
        self.partner_1 = self.env['res.partner'].create({
            'name': 'Partner 1',
        })
        self.partner_2 = self.env['res.partner'].create({
            'name': 'Partner 2',
        })

        # Create the main PoS configuration used in the tests
        revenue = self.company_data['default_account_revenue'].id
        expense = self.company_data['default_account_expense'].id
        self.rounding_method = self.env['account.cash.rounding'].create({
            'name': 'Rounding up',
            'rounding': 0.05,
            'rounding_method': 'UP',
            'profit_account_id': revenue,
            'loss_account_id': expense,
        })
        self.pos_config = self.env['pos.config'].create({
            'name': 'PoS Config',
            'journal_id': self.config_sale_journal.id,
            'payment_method_ids': [
                (4, self.cash_pm.id),
                (4, self.customer_pm.id),
                (4, self.bank_pm.id),
            ],
        })

    def get_pos_session(self, config=None):
        config = config or self.pos_config
        return config.current_session_id

    def open_pos_session(self, opening=0, note="", config=None):
        config = config or self.pos_config
        config.open_ui()
        session = self.get_pos_session(config)
        session.set_opening_control(opening, note)
        self.assertEqual(session.state, 'opened')
        return session

    def simulate_cron_trigger(self):
        session = self.get_pos_session()
        session._validate_session_accounting()

    def close_session(self, amount=0):
        session = self.get_pos_session()
        closing_data = session.get_closing_control_data()
        cash_details = closing_data['default_cash_details']
        expected_cashbox_amount = amount or cash_details['payment_amount']
        session.close_session_from_ui({
            self.cash_pm.id: expected_cashbox_amount,
        })
        self.assertEqual(session.state, 'closed')
        return session

    def create_pos_order(self, payment_method=[], products=[], extra_data={}, session=None):
        session = session or self.get_pos_session()
        order = {
            'amount_total': 0,
            'amount_paid': 0,
            'amount_tax': 0,
            'amount_return': 0,
            'state': 'draft',
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'company_id': self.env.company.id,
            'session_id': session.id,
            'lines': [Command.create({
                'qty': 1,
                'product_id': product.id,
                'price_unit': product.lst_price,
                'price_subtotal': product.lst_price,
                'tax_ids': [(6, 0, product.taxes_id.ids)],
                'price_subtotal_incl': 0,
                **extra_data,
            }) for [product, extra_data] in products],
            'payment_ids': [
                Command.create({
                    'payment_method_id': pm.id,
                    **data,
                }) for [pm, data] in payment_method
            ],
            **extra_data,
        }

        data = self.env['pos.order'].sync_from_ui([order])
        order = self.env['pos.order'].browse(data['pos.order'][0]['id'])
        order._compute_prices()
        if len(payment_method):
            order_ctx = order.with_context({'generate_pdf': False})
            order_ctx._process_saved_order(False)
        return order

    def test_cash_closing_data_do_not_take_into_account_invoiced_order(self):
        session = self.open_pos_session()
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )

        # Payment amount doesn't need to be taken into account for
        # invoiced orders since the statement line is already generated
        closing_data = session.get_closing_control_data()
        cash_details = closing_data['default_cash_details']
        self.assertEqual(cash_details['amount'], 10.6)
        self.assertEqual(cash_details['payment_amount'], 0)

    def test_closing_data_amounts_are_rounded(self):
        """ The sum of the payment amounts must not carry float noise
        (e.g. 25.810000000000002), otherwise the closing popup shows a
        difference while the counted amount matches the expected one.
        """
        self.env['decimal.precision'].search([('name', '=', 'Product Price')]).digits = 3
        products = self.env['product.product'].create([{
            'name': f'Product {price}',
            'list_price': price,
            'taxes_id': False,
            'available_in_pos': True,
        } for price in [12.345, 4.987, 8.474]])
        session = self.open_pos_session()
        for pm in [self.bank_pm, self.cash_pm]:
            for product, amount in zip(products, [12.35, 4.99, 8.47]):
                self.create_pos_order(
                    payment_method=[[pm, {'amount': amount}]],
                    products=[[product, {}]],
                )

        closing_data = session.get_closing_control_data()
        bank_details = next(pm for pm in closing_data['non_cash_payment_methods'] if pm['id'] == self.bank_pm.id)
        self.assertEqual(bank_details['amount'], 25.81)
        self.assertEqual(closing_data['default_cash_details']['amount'], 25.81)
        self.assertEqual(closing_data['default_cash_details']['payment_amount'], 25.81)

    def test_invoiced_order_are_on_partner_receivable_account(self):
        session = self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        self.close_session()
        move = order.account_move
        self.assertNotIn(move, session.sale_move_ids)

    def test_cash_statement_opening_and_closing_consistency(self):
        def open_and_close_session_with_cash_amounts(init, start, end):
            cash_pm = self.pos_config._get_cash_payment_method()
            cash_pm.journal_id._compute_current_statement_balance()     # Force recompute in tests.
            opening_balance = self.pos_config._get_opening_balance()
            self.assertEqual(opening_balance, init)
            session = self.open_pos_session(start)
            session.close_session_from_ui({self.cash_pm.id: end})
            self.assertEqual(session.state, 'closed')
            return session.bank_statement_id

        # OPEN WITH MORE CLOSE EQUAL
        # Initial balance is 0
        # - Opening 10      line +10       balance 10
        # - Closing 10      line N/A       balance 10
        statement = open_and_close_session_with_cash_amounts(0, 10, 10)
        self.assertEqual(len(statement.line_ids), 1)
        self.assertEqual(statement.line_ids.amount, 10)
        self.assertEqual(statement.balance_end_real, 10)

        # OPEN WITH LESS CLOSE WITH MORE
        # Initial balance is 10
        # - Opening 5       line -5        balance 5
        # - Closing 10      line +5        balance 10
        statement = open_and_close_session_with_cash_amounts(10, 5, 10)
        self.assertEqual(len(statement.line_ids), 2)
        self.assertEqual(statement.line_ids[0].amount, -5)
        self.assertEqual(statement.line_ids[1].amount, 5)
        self.assertEqual(statement.balance_end_real, 10)

        # OPEN WITH MORE CLOSE WITH LESS
        # Initial balance is 10
        # - Opening 20      line +10       balance 20
        # - Closing 10      line -10       balance 10
        statement = open_and_close_session_with_cash_amounts(10, 20, 10)
        self.assertEqual(len(statement.line_ids), 2)
        self.assertEqual(statement.line_ids[0].amount, 10)
        self.assertEqual(statement.line_ids[1].amount, -10)
        self.assertEqual(statement.balance_end_real, 10)

        # OPEN EQUAL CLOSE EQUAL
        # Initial balance is 10
        # - Opening 10      line N/A       balance 10
        # - Closing 10      line N/A       balance 10
        statement = open_and_close_session_with_cash_amounts(10, 10, 10)
        self.assertEqual(len(statement.line_ids), 0)
        self.assertEqual(statement.balance_end_real, 10)

        # OPEN EQUAL CLOSE WITH MORE
        # Initial balance is 10
        # - Opening 10      line N/A       balance 10
        # - Closing 20      line +10       balance 20
        statement = open_and_close_session_with_cash_amounts(10, 10, 20)
        self.assertEqual(len(statement.line_ids), 1)
        self.assertEqual(statement.line_ids[0].amount, 10)
        self.assertEqual(statement.balance_end_real, 20)

        # OPEN EQUAL CLOSE WITH LESS
        # Initial balance is 20
        # - Opening 20      line N/A       balance 20
        # - Closing 15      line -5        balance 15
        statement = open_and_close_session_with_cash_amounts(20, 20, 15)
        self.assertEqual(len(statement.line_ids), 1)
        self.assertEqual(statement.line_ids[0].amount, -5)
        self.assertEqual(statement.balance_end_real, 15)

        # OPEN WITH LESS CLOSE EQUAL
        # Initial balance is 15
        # - Opening 10      line -5        balance 10
        # - Closing 10      line N/A       balance 10
        statement = open_and_close_session_with_cash_amounts(15, 10, 10)
        self.assertEqual(len(statement.line_ids), 1)
        self.assertEqual(statement.line_ids[0].amount, -5)
        self.assertEqual(statement.balance_end_real, 10)

        # OPEN WITH LESS CLOSE WITH LESS
        # Initial balance is 10
        # - Opening 5       line -5        balance 5
        # - Closing 3       line -2        balance 3
        statement = open_and_close_session_with_cash_amounts(10, 5, 3)
        self.assertEqual(len(statement.line_ids), 2)
        self.assertEqual(statement.line_ids[0].amount, -5)
        self.assertEqual(statement.line_ids[1].amount, -2)
        self.assertEqual(statement.balance_end_real, 3)

        # OPEN WITH MORE CLOSE WITH MORE
        # Initial balance is 3
        # - Opening 8       line +5        balance 8
        # - Closing 12      line +4        balance 12
        statement = open_and_close_session_with_cash_amounts(3, 8, 12)
        self.assertEqual(len(statement.line_ids), 2)
        self.assertEqual(statement.line_ids[0].amount, 5)
        self.assertEqual(statement.line_ids[1].amount, 4)
        self.assertEqual(statement.balance_end_real, 12)

    def test_tax_change_blocked_when_open_pos_session(self):
        """
        Changing a POS sale tax must be blocked when a POS session
        is open, this test also check if the tax is correctly marked
        as used when it's part of a PoS order line
        """
        session = self.open_pos_session()
        tax_pos = self.product_6.taxes_id
        self.assertFalse(tax_pos.is_used)

        order = self.create_pos_order(
            products=[[self.product_6, {}]],
            extra_data={'state': 'draft'},
        )
        self.assertEqual(order.lines.tax_ids, self.tax_6)               # sanity check to ensure the order line has the correct tax
        self.assertEqual(order.session_id, session)                     # sanity check to ensure the order is linked to the current session
        with self.assertRaises(UserError):
            self.tax_6.write({
                'price_include_override': 'tax_included',
            })

        self.assertTrue(tax_pos.is_used)

    def test_classic_order(self):
        session = self.open_pos_session()
        self.create_pos_order(
            payment_method=[[self.customer_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
            extra_data={'partner_id': self.partner_1.id},
        )

        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )

        self.create_pos_order(
            payment_method=[[self.bank_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )

        self.close_session()
        sale_move = session.move_ids
        cash_statement = self.cash_pm.journal_id.last_statement_id
        amount_total = session.currency_id.round(
            sum(session.order_ids.mapped('amount_total'))
        )
        amount_tax = session.currency_id.round(
            sum(session.order_ids.mapped('amount_tax'))
        )
        self.assertEqual(cash_statement, session.bank_statement_id)     # Cash statement should be the one linked to the session
        self.assertEqual(len(sale_move.line_ids), 5)                    # 3 payment_term + 1 product + 1 tax
        self.assertAlmostEqual(sale_move.amount_total, amount_total)    # 10 + 6% tax * 3 orders
        self.assertEqual(sale_move.amount_tax, amount_tax)              # 6% tax on 30
        self.assertEqual(len(cash_statement.line_ids), 1)               # Only one line in the cash statement since the 3 orders are merged into one statement line
        self.assertEqual(cash_statement.line_ids.amount, 10.6)          # 10 + 6% tax from the cash order
        self.assertEqual(cash_statement.is_complete, True)

    def test_cash_statement_line(self):
        session = self.open_pos_session()

        # Cash payment of 10.6 (10 + 6% tax)
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )

        # Cash payment of 11.2 (10 + 12% tax)
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
        )

        # Cash payment of 12.0 (10 + 21% tax)
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 12.1}]],
            products=[[self.product_21, {}]],
        )

        self.close_session()
        cash_statement = self.cash_pm.journal_id.last_statement_id
        self.assertEqual(cash_statement, session.bank_statement_id)     # Cash statement should be the one linked to the session
        statement_lines = cash_statement.line_ids
        self.assertEqual(len(statement_lines), 1)
        self.assertEqual(statement_lines.amount, 33.9)                  # 10 + 6% tax + 10 + 12% tax + 10 + 21% tax

    def test_closing_entry_by_product(self):
        self.pos_config.use_closing_entry_by_product = True
        session = self.open_pos_session()

        # Create a PoS order with 2 products with different taxes
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 21.8}]],          # Total amount of the order is 10 + 6% tax + 10 + 12% tax = 21.8
            products=[[self.product_6, {}], [self.product_12, {}]],
            extra_data={'partner_id': self.partner_1.id},
        )

        closing_data = session.get_closing_control_data()
        cash_details = closing_data['default_cash_details']
        expected_cashbox_amount = cash_details['payment_amount']
        session.close_session_from_ui({self.cash_pm.id: expected_cashbox_amount})
        self.assertEqual(session.state, 'closed')

        sale_move = session.move_ids
        self.assertEqual(len(sale_move.line_ids), 5)                    # 1 payment_term + 2 product + 2 tax
        product_lines = sale_move.line_ids.filtered(
            lambda line: line.display_type == 'product',
        )
        tax_lines = sale_move.line_ids.filtered(
            lambda line: line.display_type == 'tax',
        )
        product1 = product_lines[0]
        product2 = product_lines[1]
        self.assertEqual(product1.product_id, self.product_6)           # First product line should be for product with 6% tax
        self.assertEqual(product2.product_id, self.product_12)          # Second product line should be for product with 12% tax
        self.assertEqual(product1.tax_ids.ids, [self.tax_6.id])         # First tax line should be for 6% tax
        self.assertEqual(product2.tax_ids.ids, [self.tax_12.id])        # Second tax line should be for 12% tax
        self.assertEqual(tax_lines[0].amount_currency, -0.6)            # First tax line should be at 0.6 (6% of 10)
        self.assertEqual(tax_lines[1].amount_currency, -1.2)            # Second tax line should be at 1.2 (12% of 10)

    def test_fixed_tax_negative_qty_should_be_negative(self):
        service = self.env.ref('product.product_category_services').id
        zero_amount_product = self.env['product.product'].create({
            'name': 'Zero Amount Product',
            'available_in_pos': True,
            'list_price': 0,
            'taxes_id': [(6, 0, [self.tax_fixed.id])],
            'categ_id': service,
        })
        self.pos_config.write({'iface_tax_included': 'total'})

        # Test with a positive order first
        session = self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 1}]],
            products=[[zero_amount_product, {'qty': 1}]],
        )
        session.close_session_from_ui({self.cash_pm.id: 1})
        self.assertEqual(session.state, 'closed')
        move = session.move_ids
        tax_line = move.line_ids.filtered(
            lambda line: line.display_type == 'tax',
        )
        product_line = move.line_ids.filtered(
            lambda line: line.display_type == 'product',
        )
        payment_line = move.line_ids.filtered(
            lambda line: line.display_type == 'payment_term',
        )
        self.assertEqual(order.amount_total, 1)                         # Total amount should be 1 since it's a fixed tax
        self.assertEqual(tax_line.credit, 1)                            # We credit the tax account with 1 since it's a fixed tax on a positive order
        self.assertEqual(tax_line.debit, 0)                             # Nothing should be debited
        self.assertEqual(product_line.debit, 0)                         # Product line should be at 0 since it's a zero amount product
        self.assertEqual(product_line.credit, 0)                        # Product line should be at 0 since it's a zero amount product
        self.assertEqual(payment_line.credit, 0)                        # Nothing should be credited since it's a payment
        self.assertEqual(payment_line.debit, 1)                         # Total amount (only taxes) should be debited to the payment line since it's a positive order

        # Now test with a negative order
        session = self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': -1}]],
            products=[[zero_amount_product, {'qty': -1}]],
            extra_data={'is_refund': True},
        )
        session.close_session_from_ui({self.cash_pm.id: 0})
        self.assertEqual(session.state, 'closed')
        move = session.move_ids
        tax_line = move.line_ids.filtered(
            lambda line: line.display_type == 'tax',
        )
        product_line = move.line_ids.filtered(
            lambda line: line.display_type == 'product',
        )
        payment_line = move.line_ids.filtered(
            lambda line: line.display_type == 'payment_term',
        )
        self.assertEqual(order.amount_total, -1)                        # Total amount should be 1 since it's a fixed tax
        self.assertEqual(tax_line.credit, 0)                            # Nothing should be credited since it's a refund order
        self.assertEqual(tax_line.debit, 1)                             # We debit the tax account with 1 since it's a fixed tax on a refund
        self.assertEqual(product_line.debit, 0)                         # Product line should be at 0 since it's a zero amount product
        self.assertEqual(product_line.credit, 0)                        # Product line should be at 0 since it's a zero amount product
        self.assertEqual(payment_line.credit, 1)                        # Nothing should be credited since it's a payment, but we debit the payment line with 1 since it's a refund
        self.assertEqual(payment_line.debit, 0)                         # Total amount (only taxes) should be debited to the payment line since it's a positive order

    def test_user_right_on_statement_line_for_pos_user(self):
        """Test cash difference *loss* at closing.
        """
        session = self.open_pos_session()
        session.close_session_from_ui({self.cash_pm.id: 0})
        session = self.open_pos_session()
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )
        closing_data = session.get_closing_control_data()
        cash_details = closing_data['default_cash_details']
        expected_cashbox_amount = cash_details['payment_amount']
        session.close_session_from_ui({self.cash_pm.id: expected_cashbox_amount})
        self.assertEqual(session.state, 'closed')
        bank_statement = session.bank_statement_id
        self.assertEqual(bank_statement.balance_end_real, 10.6)         # The order is 10 + 0.60 taxes

    def test_rounding_when_closing_session(self):
        rounding_method = self.rounding_method
        rounding_method.rounding_method = 'HALF-UP'
        self.product_a.write({
            'name': 'Product Test',
            'list_price': 0.04,
            'taxes_id': False,
        })
        self.pos_config.write({
            'rounding_method': rounding_method.id,
            'cash_rounding': True,
            'only_round_cash_method': False,
        })

        def check_difference(session, difference):
            currency = self.pos_config.currency_id
            rounded = currency.round(difference)
            closing_data = session.get_closing_control_data()
            cash_details = closing_data['default_cash_details']
            expected_cashbox_amount = cash_details['payment_amount']
            session.close_session_from_ui({self.cash_pm.id: expected_cashbox_amount})
            self.assertEqual(session.state, 'closed')
            rounding_lines = session.sale_move_ids.line_ids.filtered(
                lambda line: line.display_type == 'rounding',
            )
            if difference > 0:
                self.assertEqual(rounding_lines.credit, rounded)
                self.assertEqual(rounding_lines.debit, 0)
            else:
                self.assertEqual(rounding_lines.debit, abs(rounded))
                self.assertEqual(rounding_lines.credit, 0)

        def create_order_and_check(amount, qty=1, pm=self.cash_pm, extra_data={}):
            order = self.create_pos_order(
                payment_method=[[pm, {'amount': amount}]],
                products=[[self.product_a, {'qty': qty}]],
                extra_data=extra_data
            )
            rounded = rounding_method.round(order.amount_total)
            self.assertEqual(order.amount_paid, rounded)
            self.assertEqual(order.amount_return, 0)
            return order.amount_difference

        # Only cash check when rounding amount is negative, it should be
        # debited from the move to be credited on the rounding account
        self.product_a.list_price = 0.04
        session = self.open_pos_session()
        difference = 0
        difference += create_order_and_check(0.05)                      # Rounding +0.01 (total is 0.04)
        difference += create_order_and_check(0.10, 2)                   # Rounding +0.02 (total is 0.08)
        difference += create_order_and_check(0.10, 3)                   # Rounding -0.02 (total is 0.12)
        check_difference(session, difference)                           # Difference +0.01

        # Only cash check when rounding amount is positive, it should be
        # credited from the move to be debited on the rounding account
        self.product_a.list_price = 0.06
        session = self.open_pos_session()
        difference = 0
        difference += create_order_and_check(0.05)                      # Rounding -0.01 (total is 0.04)
        difference += create_order_and_check(0.10, 2)                   # Rounding -0.02 (total is 0.12)
        check_difference(session, difference)                           # Difference -0.03

        # Round bank payment method as well
        self.product_a.list_price = 0.03
        session = self.open_pos_session()
        difference = 0
        difference += create_order_and_check(0.05, 2, self.bank_pm)     # Rounding -0.01 (total is 0.06)
        difference += create_order_and_check(0.10, 3, self.bank_pm)     # Rounding +0.01 (total is 0.09)
        check_difference(session, difference)                           # Difference 0.00

        # Round pay_later payment method as well
        self.product_a.list_price = 0.03
        session = self.open_pos_session()
        difference = 0
        difference += create_order_and_check(0.05, 2, self.customer_pm, extra_data={'partner_id': self.partner_1.id})     # Rounding -0.01 (total is 0.06)
        difference += create_order_and_check(0.10, 3, self.customer_pm, extra_data={'partner_id': self.partner_1.id})     # Rounding +0.01 (total is 0.09)
        check_difference(session, difference)                           # Difference 0.00

        # check for receipt too
        order_prices = session.order_ids[0].order_receipt_generate_data()['extra_data']['prices']
        self.assertEqual(order_prices['rounding_amount'], "$ -\ufeff0.01")
        self.assertEqual(order_prices['total_amount'], "$ 0.05")
        self.assertEqual(order_prices['subtotal_amount'], "$ 0.06")

        # Try to round with mixed payment methods, both should be taken
        # into account for the rounding
        self.product_a.list_price = 0.03
        session = self.open_pos_session()
        difference = 0
        difference += create_order_and_check(0.05, 2, self.bank_pm)     # Rounding -0.01 (total is 0.06)
        difference += create_order_and_check(0.10, 4)                   # Rounding -0.02 (total is 0.12)
        check_difference(session, difference)                           # Difference -0.03

    def test_journal_entries_category_without_account(self):
        # Set company's default accounts to false
        self.env.company.income_account_id = False
        self.env.company.expense_account_id = False
        self.product_12.write({
            'property_account_income_id': False,
            'property_account_expense_id': False,
        })
        account = self.env['account.account'].create({
            'name': 'Account for category without account',
            'code': 'X1111',
        })
        self.open_pos_session()
        self.pos_config.journal_id.default_account_id = account.id
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
        )

    def test_invoice_a_negative_order_should_create_credit_note(self):
        self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': -10.6}]],
            products=[[self.product_6, {'qty': -1}]],
            extra_data={
                'is_refund': True,
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        self.assertEqual(order.account_move.move_type, 'out_refund')    # Negative order should be flagged as a refund order

    def test_order_with_positive_and_negative_lines(self):
        self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.0}]],          # 10.6 * 2 + -11.2 = = 10.0
            products=[
                [self.product_6, {'qty': 2}],
                [self.product_12, {'qty': -1}],
            ],
            extra_data={
                'partner_id': self.partner_1.id,
            },
        )
        self.close_session()
        invoice = order._generate_pos_order_invoice()
        self.assertEqual(order.amount_total, 10.0)
        self.assertEqual(invoice.amount_total, 10.0)                    # Total should be 10 since we have 2 lines at 10.6 and one line at -11.2
        self.assertEqual(invoice.move_type, 'out_invoice')              # Invoice should be flagged as a regular invoice
        self.open_pos_session()
        refund = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': -10.0}]],
            products=[
                [self.product_6, {'qty': -2}],
                [self.product_12, {'qty': 1}],
            ],
            extra_data={
                'partner_id': self.partner_1.id,
                'is_refund': True,
            },
        )
        self.close_session()
        refund_invoice = refund._generate_pos_order_invoice()
        self.assertEqual(refund.amount_total, -10.0)
        self.assertEqual(refund_invoice.amount_total, 10.0)
        self.assertEqual(refund_invoice.move_type, 'out_refund')        # Refund invoice should be flagged as a refund

    def test_invoice_an_order_from_closed_session(self):
        self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
            extra_data={'partner_id': self.partner_1.id},
        )
        refund = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': -10.6}]],
            products=[[self.product_6, {'qty': -1}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'is_refund': True,
                'refunded_order_id': order.id,
            },
        )
        session = self.close_session()

        # Refund the sale order to check if move are correctly created
        order.action_pos_order_invoice()
        refund.action_pos_order_invoice()

        session_sales = session.sale_move_ids
        session_refunds = session.refund_move_ids[0]
        reversal_sale_move = session_sales.reversal_move_ids
        reversal_refund_move = session_refunds.reversal_move_ids

        receivable = order.partner_id.property_account_receivable_id
        reversal_payment_lines = reversal_sale_move.line_ids.filtered(
            lambda line: line.account_id == receivable,
        )
        invoice_payment_lines = order.account_move.line_ids.filtered(
            lambda line: line.account_id == receivable,
        )
        self.assertEqual(reversal_payment_lines.credit, invoice_payment_lines.debit)

        receivable = order.partner_id.property_account_receivable_id
        reversal_payment_lines = reversal_refund_move.line_ids.filtered(
            lambda line: line.account_id == receivable,
        )
        invoice_payment_lines = refund.account_move.line_ids.filtered(
            lambda line: line.account_id == receivable,
        )
        self.assertEqual(reversal_payment_lines.credit, invoice_payment_lines.debit)

    def test_invoice_after_closing_reversal_is_negative(self):
        self.open_pos_session()
        orders = self.env['pos.order']
        for pm in (self.cash_pm, self.bank_pm, self.customer_pm):
            orders |= self.create_pos_order(
                payment_method=[[pm, {'amount': 10.6}]],
                products=[[self.product_6, {}]],
                extra_data={'partner_id': self.partner_1.id},
            )
        session = self.close_session()

        # The last invoiced order detaches the closing entry from all its
        # orders, the sign of every reversal must not depend on it.
        for order in orders:
            order.action_pos_order_invoice()

        reversal_moves = session.sale_move_ids.reversal_move_ids
        self.assertEqual(len(reversal_moves), 3)
        for order in orders:
            reversal = reversal_moves.filtered(lambda m, o=order: m.reversed_pos_order_id == o)
            self.assertEqual(
                reversal.amount_total_signed,
                -10.6,
                f"Reversal of order paid with {order.payment_ids.payment_method_id.name} should be negative",
            )

    def test_order_partial_refund_rounding(self):
        """
        This test ensures that the refund amount of a partial order
        corresponds to the price of the item, without rounding.
        """
        self.rounding_method.rounding = 5.0
        self.rounding_method.rounding_method = 'DOWN'
        self.pos_config.write({
            'rounding_method': self.rounding_method.id,
            'cash_rounding': True,
        })

        session = self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 30}]],
            products=[[self.product_6, {'qty': 3}]],
            extra_data={'partner_id': self.partner_1.id},
        )
        rounded_amount = order._get_rounded_amount(order.amount_total)
        self.assertEqual(rounded_amount, order.amount_paid)

        refund_action = order.refund()
        refund = self.env['pos.order'].browse(refund_action['res_id'])
        with Form(refund) as refund_form:
            with refund_form.lines.edit(0) as line:
                line.qty = -1
        refund = refund_form.save()

        self.assertEqual(refund.amount_total, -10.6)
        payment_context = self.env['pos.make.payment'].with_context({
            "active_ids": refund.ids,
            "active_id": refund.id,
        })
        refund_payment = payment_context.create({
            'amount': refund.amount_total,
            'payment_method_id': self.cash_pm.id,
        })
        refund_payment.check()
        self.assertEqual(refund.amount_paid, -10)

        closing_data = session.get_closing_control_data()
        cash_details = closing_data['default_cash_details']
        expected_cashbox_amount = cash_details['payment_amount']
        session.close_session_from_ui({self.cash_pm.id: expected_cashbox_amount})

        self.assertEqual(refund.state, 'done')
        self.assertEqual(session.state, 'closed')

    def test_qty_available_updated_at_closing_without_stock(self):
        if not self.env['pos.order']._should_update_quantity_on_product():
            self.skipTest("The quantity is handled by the stock module")
        self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 21.2}]],
            products=[[self.product_6, {'qty': 2}]],
            extra_data={'partner_id': self.partner_1.id},
        )
        refund = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': -10.6}]],
            products=[[self.product_6, {'qty': -1}]],
            extra_data={'partner_id': self.partner_1.id, 'is_refund': True, 'refunded_order_id': order.id},
        )
        self.assertEqual(self.product_6.qty_available, 100)
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
            extra_data={'partner_id': self.partner_1.id, 'to_invoice': True},
        )
        self.assertEqual(self.product_6.qty_available, 99)  # moved by its invoice

        self.close_session()
        self.assertEqual(self.product_6.qty_available, 98)

        # Invoicing after closing must not move it a second time
        order.action_pos_order_invoice()
        refund.action_pos_order_invoice()
        self.assertEqual(self.product_6.qty_available, 98)

        # Closing entry with product lines must not move it a second time either
        self.pos_config.use_closing_entry_by_product = True
        self.open_pos_session()
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )
        self.close_session()
        self.assertEqual(self.product_6.qty_available, 97)

    def test_pos_order_sale_and_refund_with_taxes_not_invoiced(self):
        """
        It will also check if cash_pm receivable account is correctly
        updated. Statement line should also be created with the correct
        amount.
        """
        config_partner = self.pos_config.default_partner_id
        cash_receivable = config_partner.property_account_receivable_id
        session = self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 21.8}]],          # Total amount of the order is 10 + 6% tax + 10 + 12% tax = 21.8
            products=[[self.product_6, {}], [self.product_12, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
            },
        )
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': -21.8}]],         # Total amount of the order is 10 + 6% tax + 10 + 12% tax = 21.8
            products=[
                [self.product_6, {'qty': -1}],
                [self.product_12, {'qty': -1}],
            ],
            extra_data={
                'partner_id': self.partner_1.id,
                'is_refund': True,
                'refunded_order_id': order.id,
            },
        )

        closing_data = session.get_closing_control_data()
        cash_details = closing_data['default_cash_details']
        expected_cashbox_amount = cash_details['payment_amount']
        session.close_session_from_ui({self.cash_pm.id: expected_cashbox_amount})
        self.assertEqual(session.state, 'closed')
        sale_move = session.sale_move_ids
        refund_move = session.refund_move_ids[0]

        self.assertEqual(sale_move.move_type, 'out_invoice')
        self.assertEqual(sale_move.amount_total, 21.8)
        self.assertEqual(refund_move.move_type, 'out_refund')
        self.assertEqual(refund_move.amount_total, 21.8)

        sale_product_lines = sale_move.line_ids.filtered(
            lambda line: line.display_type == 'product',
        )
        refund_product_lines = refund_move.line_ids.filtered(
            lambda line: line.display_type == 'product',
        )
        self.assertEqual(len(sale_product_lines), 2)
        self.assertEqual(len(refund_product_lines), 2)
        taxes = [self.tax_6, self.tax_12]
        zippeeeed = zip(sale_product_lines, refund_product_lines, taxes)
        for sale_line, refund_line, tax in zippeeeed:
            self.assertEqual(sale_line.tax_ids, refund_line.tax_ids)
            self.assertEqual(sale_line.tax_ids.ids, tax.ids)
            self.assertEqual(sale_line.credit, refund_line.debit)

        cash_move = self.env['account.move.line'].search([
            ('account_id', '=', cash_receivable.id),
        ]).mapped('amount_currency')
        self.assertEqual([-21.8, 21.8, 21.8, -21.8], cash_move)         # The config default journal is used because cash_pm doesn't have a journal

        product_line_balance = sale_move.line_ids.filtered(
            lambda line: line.display_type == 'product',
        ).mapped('balance')
        self.assertEqual([-10.0, -10.0], product_line_balance)          # Product lines should be at 10 (without taxes)

        tax_line_balance = sale_move.line_ids.filtered(
            lambda line: line.display_type == 'tax',
        ).mapped('balance')
        self.assertEqual([-0.6, -1.2], tax_line_balance)                # Tax lines should be at 0.6 and 1.2 for the 6

        sale_move = session.move_ids
        cash_statement = self.cash_pm.journal_id.last_statement_id
        self.assertEqual(cash_statement, session.bank_statement_id)     # Cash statement should be the one linked to the session
        cash_lines = cash_statement.line_ids.mapped('amount')
        self.assertEqual([21.8, -21.8], cash_lines)                     # One by closing entry (refund and sale)

    def test_pos_order_sale_and_refund_with_taxes_invoiced(self):
        """
        This test will check if the taxes on refunds and sales are
        correctly applied when closing the session or when invoicing
        the order.

        It will also check if cash_pm receivable account is correctly
        updated. Statement line should also be created with the correct
        amount.
        """
        cash_receivable = self.partner_1.property_account_receivable_id
        self.open_pos_session()

        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 21.8}]],          # Total amount of the order is 10 + 6% tax + 10 + 12% tax = 21.8
            products=[[self.product_6, {}], [self.product_12, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        refund = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': -21.8}]],         # Total amount of the order is 10 + 6% tax + 10 + 12% tax = 21.8
            products=[
                [self.product_6, {'qty': -1}],
                [self.product_12, {'qty': -1}],
            ],
            extra_data={
                'partner_id': self.partner_1.id,
                'is_refund': True,
                'refunded_order_id': order.id,
                'to_invoice': True,
            },
        )
        sale_move = order.account_move
        refund_move = refund.account_move

        self.assertEqual(sale_move.move_type, 'out_invoice')
        self.assertEqual(sale_move.amount_total, 21.8)
        self.assertEqual(refund_move.move_type, 'out_refund')
        self.assertEqual(refund_move.amount_total, 21.8)

        sale_product_lines = sale_move.line_ids.filtered(
            lambda line: line.display_type == 'product',
        )
        refund_product_lines = refund_move.line_ids.filtered(
            lambda line: line.display_type == 'product',
        )
        self.assertEqual(len(sale_product_lines), 2)
        self.assertEqual(len(refund_product_lines), 2)
        taxes = [self.tax_6, self.tax_12]
        zippeeeed = zip(sale_product_lines, refund_product_lines, taxes)
        for sale_line, refund_line, tax in zippeeeed:
            self.assertEqual(sale_line.tax_ids, refund_line.tax_ids)
            self.assertEqual(sale_line.tax_ids.ids, tax.ids)
            self.assertEqual(sale_line.credit, refund_line.debit)

        cash_move = self.env['account.move.line'].search([
            ('account_id', '=', cash_receivable.id),
        ]).mapped('amount_currency')
        self.assertEqual([-21.8, 21.8, 21.8, -21.8], cash_move)         # The config default journal is used because cash_pm doesn't have a journal

        product_line_balance = sale_move.line_ids.filtered(
            lambda line: line.display_type == 'product',
        ).mapped('balance')
        self.assertEqual([-10.0, -10.0], product_line_balance)          # Product lines should be at 10 (without taxes)

        tax_line_balance = sale_move.line_ids.filtered(
            lambda line: line.display_type == 'tax',
        ).mapped('balance')
        self.assertEqual([-0.6, -1.2], tax_line_balance)                # Tax lines should be at 0.6 and 1.2 for the 6

        cash_statement = order.session_id.bank_statement_id
        cash_lines = cash_statement.line_ids.mapped('amount')
        self.assertEqual([21.8, -21.8], cash_lines)                     # One by invoice

    def test_invoiced_order_with_discount_sale_and_refund_with_tax(self):
        """
        This test will check if the taxes on refunds and sales with
        discount are correctly applied when closing the session or when
        invoicing the order.

        It will also check if cash_pm receivable account is correctly
        updated. Statement line should also be created with the correct
        amount.
        """
        cash_receivable = self.partner_1.property_account_receivable_id
        self.open_pos_session()

        order = self.create_pos_order(
            products=[
                [self.product_6, {'discount': 50}],
                [self.product_12, {'discount': 50}],
            ],
            payment_method=[[self.cash_pm, {'amount': 10.9}]],          # Total amount of the order is 5 + 6% tax + 5 + 12% tax = 10.9
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        refund = self.create_pos_order(
            products=[
                [self.product_6, {'discount': 50, 'qty': -1}],
                [self.product_12, {'discount': 50, 'qty': -1}],
            ],
            payment_method=[[self.cash_pm, {'amount': -10.9}]],         # Total amount of the order is 5 + 6% tax + 5 + 12% tax = 10.9
            extra_data={
                'partner_id': self.partner_1.id,
                'is_refund': True,
                'refunded_order_id': order.id,
                'to_invoice': True,
            },
        )
        sale_move = order.account_move
        refund_move = refund.account_move

        refund_product_line = refund_move.line_ids.filtered(
            lambda line: line.display_type == 'product',
        )
        sale_product_line = sale_move.line_ids.filtered(
            lambda line: line.display_type == 'product',
        )
        zippeeeed = zip(sale_product_line, refund_product_line)
        for sale_line, refund_line in zippeeeed:
            self.assertEqual(sale_line.discount, 50)                    # Discount should be at 50%
            self.assertEqual(sale_line.discount, refund_line.discount)  # Discount should be the same on sale and refund

        self.assertEqual(sale_move.move_type, 'out_invoice')
        self.assertEqual(sale_move.amount_total, 10.9)
        self.assertEqual(refund_move.move_type, 'out_refund')
        self.assertEqual(refund_move.amount_total, 10.9)

        cash_move = self.env['account.move.line'].search([
            ('account_id', '=', cash_receivable.id),
        ]).mapped('amount_currency')
        self.assertEqual([-10.9, 10.9, 10.9, -10.9], cash_move)

    def test_pos_payment_direction_and_account(self):
        """
        Ensure POS payments create correct inbound/outbound payments
        and accounts. This test will check for invoiced orders and
        classic global entry of the session.
        """
        inbound = self.inbound_payment_method_line.payment_account_id
        self.bank_pm.outstanding_account_id = inbound.id
        config_partner = self.pos_config.default_partner_id
        pos_receivable = config_partner.property_account_receivable_id
        session = self.env['pos.session']

        def create_session_with_single_order(**kwargs):
            config = self.pos_config
            config.open_ui()
            session = self.get_pos_session()
            cash_acc = config._get_opening_balance()
            session.set_opening_control(cash_acc, "")
            order = self.create_pos_order(**kwargs)
            self.assertEqual(order.state, 'paid')
            closing_data = session.get_closing_control_data()
            cash_details = closing_data['default_cash_details']
            expected_cashbox_amount = cash_details['amount']
            session.close_session_from_ui({self.cash_pm.id: expected_cashbox_amount})
            self.assertEqual(session.state, 'closed')
            return session

        session |= create_session_with_single_order(
            payment_method=[[self.bank_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )
        session |= create_session_with_single_order(
            payment_method=[[self.bank_pm, {'amount': -10.6}]],
            products=[[self.product_6, {'qty': -1}]],
            extra_data={'is_refund': True},
        )
        session |= create_session_with_single_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
        )
        session |= create_session_with_single_order(
            payment_method=[[self.cash_pm, {'amount': -11.2}]],
            products=[[self.product_12, {'qty': -1}]],
            extra_data={'is_refund': True},
        )
        payments = self.env['account.payment'].search(
            [('pos_session_id', 'in', session.ids)],
            order='id',
        )

        # Check bank payments in global entry
        expected_out_acc = self.bank_pm.outstanding_account_id
        destination_account = payments.destination_account_id
        outstanding_account = payments.outstanding_account_id
        self.assertEqual(len(payments), 2)
        self.assertEqual(destination_account, pos_receivable)           # Bank payment should be posted on the account defined on the payment method or default config account
        self.assertEqual(outstanding_account, expected_out_acc)
        self.assertEqual(payments.pos_payment_method_id, self.bank_pm)  # Only bank pm cash payment is managed from statements
        self.assertEqual(
            payments.mapped('payment_type'),
            ['inbound', 'outbound'],                                    # One sale and one refund
        )

        # Check cash payments
        lines = session.bank_statement_id.line_ids
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines.mapped('amount'), [11.2, -11.2])         # One line for the sale and one for the refund
        accounts = lines.invoice_line_ids.account_id.ids
        cash_acc = self.cash_pm.journal_id.default_account_id
        self.assertEqual(accounts, [cash_acc.id, pos_receivable.id])    # Cash payment should be posted on the cash account of the statement

        # Open session
        self.pos_config.open_ui()
        session = self.get_pos_session()
        cash_acc = self.pos_config._get_opening_balance()
        session.set_opening_control(cash_acc, "")
        order1 = self.create_pos_order(
            payment_method=[[self.bank_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        refund1 = self.create_pos_order(
            payment_method=[[self.bank_pm, {'amount': -10.6}]],
            products=[[self.product_6, {'qty': -1}]],
            extra_data={
                'is_refund': True,
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        order2 = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        refund2 = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': -11.2}]],
            products=[[self.product_12, {'qty': -1}]],
            extra_data={
                'is_refund': True,
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )

        # Check bank payments for invoiced orders
        expected_out_acc = self.bank_pm.outstanding_account_id
        destination_account = payments.destination_account_id
        outstanding_account = payments.outstanding_account_id
        self.assertEqual(len(payments), 2)
        self.assertEqual(destination_account, pos_receivable)           # Bank payment should be posted on the account defined on the payment method or default config account
        self.assertEqual(outstanding_account, expected_out_acc)
        self.assertEqual(payments.pos_payment_method_id, self.bank_pm)  # Only bank pm cash payment is managed from statements
        self.assertEqual(
            payments.mapped('payment_type'),
            ['inbound', 'outbound'],                                    # One sale and one refund
        )

        sale_invoices = order1.account_move + order2.account_move
        refund_invoices = refund1.account_move + refund2.account_move
        partner_invoices = self.partner_1.invoice_ids.ids
        for id in sale_invoices.ids + refund_invoices.ids:
            self.assertIn(id, partner_invoices)

    def test_invoicing_zero_amount_pos_order(self):
        session = self.open_pos_session()
        self.product_6.lst_price = 0

        order = self.create_pos_order(
            payment_method=[
                [self.cash_pm, {'amount': 0}],
            ],
            products=[[self.product_6, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )

        session.close_session_from_ui({self.cash_pm.id: 0})
        self.assertEqual(session.state, 'closed')

        receivable = self.partner_1.property_account_receivable_id
        line_ids = order.account_move.line_ids
        self.assertEqual(len(line_ids), 2)                              # Only one line for the product
        self.assertEqual(line_ids[0].account_id, receivable)            # Line should be posted on the partner receivable
        self.assertEqual(line_ids[0].display_type, 'payment_term')
        self.assertEqual(line_ids[0].debit, 0)                          # Line should be at 0 since it's a zero amount order
        self.assertEqual(line_ids[0].credit, 0)                         # Line should be at 0 since it's a zero amount order

        # Check product line
        self.assertEqual(line_ids[1].display_type, 'product')
        self.assertEqual(line_ids[1].debit, 0)                          # Line should be at 0 since it's a zero amount order
        self.assertEqual(line_ids[1].credit, 0)                         # Line should be at 0 since it's a zero amount order

    def test_close_session_with_only_fully_discounted_orders(self):
        session = self.open_pos_session()
        orders = self.env['pos.order']
        for qty in (1, -1):
            order = self.create_pos_order(products=[[self.product_6, {'discount': 100, 'qty': qty}]])
            order.with_context(generate_pdf=False)._process_saved_order(False)
            self.assertEqual(order.state, 'paid')
            self.assertEqual(order.amount_total, 0)
            orders |= order

        session.close_session_from_ui({self.cash_pm.id: 0})
        self.assertEqual(session.state, 'closed')
        self.assertEqual(orders.mapped('state'), ['done', 'done'])
        self.assertFalse(session.move_ids)

    def test_close_session_with_only_zero_total_order_paid_by_zero_payment(self):
        session = self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.bank_pm, {'amount': 0}]],
            products=[[self.product_6, {'qty': 1}], [self.product_6, {'qty': -1}]],
        )
        self.assertEqual(order.state, 'paid')
        self.assertEqual(order.amount_total, 0)

        session.close_session_from_ui({self.cash_pm.id: 0})
        self.assertEqual(session.state, 'closed')
        self.assertEqual(order.state, 'done')
        self.assertFalse(session.move_ids)

    def test_various_orders(self):
        StatementLine = self.env['account.bank.statement.line']
        BankPayment = self.env['account.payment']
        defaut_partner = self.pos_config.default_partner_id

        def create_order_and_check(order_args, values={
            'amount_total': 0,
            'amount_tax': 0,
            'amount_paid': 0,
        }):
            receivable = defaut_partner.property_account_receivable_id
            cash_acc = self.pos_config._get_opening_balance()
            session = self.open_pos_session(cash_acc)
            order = self.create_pos_order(**order_args)

            self.assertEqual(order.state, 'paid')
            self.assertEqual(order.amount_total, values['amount_total'])
            self.assertEqual(order.amount_tax, values['amount_tax'])
            self.assertEqual(order.amount_paid, values['amount_paid'])
            self.assertEqual(order.state, 'paid')
            self.assertEqual(session.state, 'opened')

            cash_pm = order.payment_ids.filtered(
                lambda pm: pm.payment_method_id.type == 'cash',
            )
            closing_amount = sum(cash_pm.mapped('amount')) + cash_acc
            session.close_session_from_ui({self.cash_pm.id: closing_amount})
            move = session.move_ids

            self.assertEqual(session.state, 'closed')
            self.assertEqual(order.state, 'done')

            if order.is_singly_invoiced and order.account_move:
                move = order.account_move
                partner = order.partner_id
                nb_product = len(order_args['products'])
                nb_payment = len(order_args['payment_method'])
                tax_ids = [p[0].taxes_id.ids for p in order_args['products']]
                flat = [x for xs in tax_ids for x in xs]
                nb_lines = nb_product + nb_payment + len(flat)
                self.assertEqual(move.state, 'posted')
                self.assertEqual(len(move.line_ids), nb_lines)
                self.assertEqual(move.amount_total, order.amount_total)
                self.assertEqual(move.amount_tax, order.amount_tax)

                if partner.property_account_receivable_id:
                    receivable = partner.property_account_receivable_id

            payment_term = move.line_ids.filtered(
                lambda line: line.display_type == 'payment_term',
            )
            zipped = zip(order.payment_ids, payment_term)
            for payment, term in zipped:
                pm = payment.payment_method_id

                if not order.to_invoice and pm.receivable_account_id:
                    receivable = pm.receivable_account_id

                if pm.type == 'cash':
                    self.assertEqual(term.account_id, receivable)
                    statement = StatementLine.search([
                        ('pos_session_id', '=', order.session_id.id),
                    ])
                    self.assertEqual(len(statement), 1)
                    self.assertEqual(statement.amount, payment.amount)
                elif pm.type == 'pay_later':
                    session_move = session.sale_move_ids
                    self.assertEqual(order.account_move, session_move)  # Customer account can now be globally invoiced
                elif pm.type == 'bank':
                    payment = BankPayment.search([
                        ('pos_session_id', '=', order.session_id.id),
                    ])
                    self.assertEqual(term.account_id, receivable)
                    self.assertEqual(len(payment), 1)
                    self.assertEqual(payment.amount, term.debit)

        one_product_6_check_values = {
            'amount_total': 10.6,
            'amount_tax': 0.6,
            'amount_paid': 10.6,
        }
        create_order_and_check(
            order_args={
                'payment_method': [[self.customer_pm, {'amount': 10.6}]],
                'products': [[self.product_6, {}]],
                'extra_data': {'partner_id': self.partner_1.id},
            },
            values=one_product_6_check_values,
        )
        create_order_and_check(
            order_args={
                'payment_method': [[self.bank_pm, {'amount': 10.6}]],
                'products': [[self.product_6, {}]],
            },
            values=one_product_6_check_values,
        )
        create_order_and_check(
            order_args={
                'payment_method': [[self.cash_pm, {'amount': 10.6}]],
                'products': [[self.product_6, {}]],
            },
            values=one_product_6_check_values,
        )
        create_order_and_check(
            order_args={
                'payment_method': [
                    [self.cash_pm, {'amount': 5.3}],
                    [self.bank_pm, {'amount': 5.3}],
                ],
                'products': [[self.product_6, {}]],
            },
            values=one_product_6_check_values,
        )
        create_order_and_check(
            order_args={
                'payment_method': [
                    [self.bank_pm, {'amount': 2.3}],
                    [self.customer_pm, {'amount': 5.3}],
                    [self.cash_pm, {'amount': 3.0}],
                ],
                'products': [[self.product_6, {}]],
                'extra_data': {'partner_id': self.partner_1.id},
            },
            values=one_product_6_check_values,
        )
        total = 10.6 + 11.2 + 12.1
        create_order_and_check(
            order_args={
                'payment_method': [[self.bank_pm, {'amount': total}]],
                'products': [
                    [self.product_6, {}],
                    [self.product_12, {}],
                    [self.product_21, {}],
                ],
            },
            values={
                'amount_total': total,
                'amount_paid': total,
                'amount_tax': 0.6 + 1.2 + 2.1,
            },
        )
        total = 13.9
        create_order_and_check(
            order_args={
                'payment_method': [[self.bank_pm, {'amount': total}]],
                'products': [
                    [self.product_6_12_21, {}],
                ],
            },
            values={
                'amount_total': total,
                'amount_paid': total,
                'amount_tax': 0.6 + 1.2 + 2.1,
            },
        )
        self.tax_6.price_include_override = 'tax_included'
        create_order_and_check(
            order_args={
                'payment_method': [[self.bank_pm, {'amount': 10}]],
                'products': [[self.product_6, {}]],
            },
            values={
                'amount_total': 10,
                'amount_paid': 10,
                'amount_tax': 0.57,
            },
        )

    def test_pos_config_with_other_currency_than_company(self):
        eur = self.env.ref('base.EUR')
        usd = self.env.ref('base.USD')
        self.env['res.currency.rate'].search([]).unlink()
        self.env['res.currency.rate'].create({
            'name': '2010-01-01',
            'rate': 2.0,
            'currency_id': usd.id,
        })

        self.pos_config.company_id.currency_id = eur
        self.pos_config.journal_id.currency_id = usd
        self.pos_config.currency_id = usd
        self.cash_pm.journal_id.currency_id = usd

        self.assertEqual(self.pos_config.company_id.currency_id, eur)
        self.assertEqual(self.pos_config.currency_id, usd)
        self.assertEqual(self.pos_config.journal_id.currency_id, usd)
        self.assertEqual(self.cash_pm.journal_id.currency_id, usd)

        session = self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 21.8}]],          # Total amount of the order is 10 + 6% tax + 10 + 12% tax = 21.8
            products=[[self.product_6, {}], [self.product_12, {}]],
        )

        self.assertEqual(order.amount_total, 21.8)
        self.assertEqual(order.amount_paid, 21.8)
        self.assertEqual(order.state, 'paid')
        self.close_session()

        self.assertTrue(session.move_ids)
        self.assertEqual(session.move_ids.currency_id, usd)

        total_usd = session.move_ids.amount_total_in_currency_signed
        total_eur = session.move_ids.amount_total_signed
        self.assertEqual(total_usd, 21.8)
        self.assertEqual(total_eur, 10.9)                               # 21.8 / 2 because of the rate we set on USD

        session = self.open_pos_session()
        invoiced_order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 21.8}]],          # Total amount of the order is 10 + 6% tax + 10 + 12% tax = 21.8
            products=[[self.product_6, {}], [self.product_12, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        move = invoiced_order.account_move
        self.assertEqual(move.currency_id, usd)
        total_usd = move.amount_total_in_currency_signed
        total_eur = move.amount_total_signed
        self.assertEqual(total_usd, 21.8)
        self.assertEqual(total_eur, 10.9)                               # 21.8 / 2 because of the rate we set on USD

    def test_accounting_items_when_closing_with_bank_difference(self):
        session = self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.bank_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )
        self.assertEqual(order.state, 'paid')
        session.close_session_from_ui({self.bank_pm.id: 9.6})           # Simulate a bank difference of -1
        self.assertEqual(session.state, 'closed')

        move = session.correction_move_ids
        account_names = move.line_ids.mapped('account_id.name')
        balances = move.line_ids.mapped('balance')

        self.assertEqual(balances, [-1.0, 1.0])
        self.assertEqual(
            account_names,
            ['Accounts Receivable (PoS)', 'Cash Difference Loss'],
        )

        session = self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.bank_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )
        self.assertEqual(order.state, 'paid')
        session.close_session_from_ui({self.bank_pm.id: 11.6})          # Simulate a bank difference of +1
        self.assertEqual(session.state, 'closed')

        move = session.correction_move_ids
        account_names = move.line_ids.mapped('account_id.name')
        balances = move.line_ids.mapped('balance')

        self.assertEqual(balances, [1.0, -1.0])
        self.assertEqual(
            account_names,
            ['Accounts Receivable (PoS)', 'Cash Difference Gain'],
        )

    def test_pos_order_with_closing_storno(self):
        with freeze_time('2020-01-01'):
            session = self.open_pos_session()
            order = self.create_pos_order(
                payment_method=[[self.bank_pm, {'amount': 10.6}]],
                products=[[self.product_6, {}]],
            )
            self.create_pos_order(
                payment_method=[[self.bank_pm, {'amount': -10.6}]],
                products=[[self.product_6, {'qty': -1}]],
                extra_data={
                    'is_refund': True,
                    'refunded_order_id': order.id,
                },
            )
            self.close_session()
            classic_refund = session.refund_move_ids[0]
            classic_sale = session.sale_move_ids

            self.env.company.account_storno = True
            session = self.open_pos_session()
            order = self.create_pos_order(
                payment_method=[[self.bank_pm, {'amount': 10.6}]],
                products=[[self.product_6, {}]],
            )
            self.create_pos_order(
                payment_method=[[self.bank_pm, {'amount': -10.6}]],
                products=[[self.product_6, {'qty': -1}]],
                extra_data={
                    'is_refund': True,
                    'refunded_order_id': order.id,
                },
            )
            self.close_session()
            storno_refund = session.refund_move_ids[0]
            storno_sale = session.sale_move_ids

            r_classic_credit = classic_refund.line_ids.mapped('credit')
            r_classic_debit = classic_refund.line_ids.mapped('debit')
            r_storno_credit = storno_refund.line_ids.mapped('credit')
            r_storno_debit = storno_refund.line_ids.mapped('debit')

            self.assertEqual(r_classic_credit, [10.6, 0.0, 0.0])
            self.assertEqual(r_classic_debit, [0.0, 10.0, 0.6])
            self.assertEqual(r_storno_credit, [0.0, -10.0, -0.6])
            self.assertEqual(r_storno_debit, [-10.6, 0.0, 0.0])

            s_classic_credit = classic_sale.line_ids.mapped('credit')
            s_classic_debit = classic_sale.line_ids.mapped('debit')
            s_storno_credit = storno_sale.line_ids.mapped('credit')
            s_storno_debit = storno_sale.line_ids.mapped('debit')

            self.assertEqual(s_classic_credit, s_storno_credit)
            self.assertEqual(s_classic_debit, s_storno_debit)

    def test_pos_order_session_closing_with_fp(self):
        """
        PoS orders can have fiscal positions applied on them. This test
        will check that when closing a session with orders with fiscal
        position, the correct taxes are applied and the correct accounts
        are used for the move lines of the session move.

        Will test to use the tax 21% with a fiscal position that
        replaces it with the tax 6%.

        Will also test with a product with tax of 12% with no
        destination tax (0%)
        """
        src_account = self.company.income_account_id
        dest_account = self.env['account.account'].search([
            ('company_ids', '=', self.company.id),
            ('account_type', '=', 'income'),
            ('id', '!=', src_account.id),
        ], limit=1)

        fp = self.env['account.fiscal.position'].create({
            'name': 'Test Fiscal Position',
        })
        account_fp = self.env['account.fiscal.position.account'].create({
            'position_id': fp.id,
            'account_src_id': src_account.id,
            'account_dest_id': dest_account.id,
        })
        fp.write({
            'account_ids': [(6, 0, account_fp.ids)],
        })
        self.tax_6.write({
            'fiscal_position_ids': [Command.link(fp.id)],
            'original_tax_ids': [Command.link(self.tax_21.id)],
        })
        self.env['account.tax'].create({
            'name': 'Tax 0%',
            'amount': 0,
            'fiscal_position_ids': [Command.link(fp.id)],
            'original_tax_ids': [Command.link(self.tax_12.id)],
        })

        # So when selling a product with 21% tax, the fiscal position
        # should replace it with the 6% tax
        session = self.open_pos_session()
        order_with_fp = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],          # Fiscal position apply 6% tax instead of 21% tax
            products=[[self.product_21, {}]],
            extra_data={
                'fiscal_position_id': fp.id,
            },
        )
        self.assertEqual(order_with_fp.amount_total, 10.6)
        self.assertEqual(order_with_fp.amount_tax, 0.6)
        self.assertEqual(order_with_fp.amount_paid, 10.6)
        self.assertEqual(order_with_fp.state, 'paid')

        order_without_fp = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 12.1}]],          # No fiscal position, so 21% tax should be applied
            products=[[self.product_21, {}]],
        )
        self.assertEqual(order_without_fp.amount_total, 12.1)
        self.assertEqual(order_without_fp.amount_tax, 2.1)
        self.assertEqual(order_without_fp.amount_paid, 12.1)
        self.assertEqual(order_without_fp.state, 'paid')

        order_with_0_tax = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10}]],            # Fiscal position applies 0% tax instead of 12% tax
            products=[[self.product_12, {}]],
            extra_data={
                'fiscal_position_id': fp.id,
            },
        )
        self.assertEqual(order_with_0_tax.amount_total, 10)
        self.assertEqual(order_with_0_tax.amount_tax, 0)
        self.assertEqual(order_with_0_tax.amount_paid, 10)
        self.assertEqual(order_with_0_tax.state, 'paid')
        self.close_session()
        move = session.move_ids
        product_line = move.line_ids.filtered(
            lambda line: line.display_type == 'product',
        )
        tax_lines = move.line_ids.filtered(
            lambda line: line.display_type == 'tax',
        )

        tax_sorted = tax_lines.sorted('balance')
        self.assertEqual(tax_sorted[0].balance, -2.1)
        self.assertEqual(tax_sorted[1].balance, -0.6)

        product_line_6 = product_line.filtered(
            lambda line: self.tax_6 in line.tax_ids,
        )
        product_line_21 = product_line.filtered(
            lambda line: self.tax_21 in line.tax_ids,
        )
        product_line_0 = product_line - product_line_6 - product_line_21
        self.assertEqual(product_line_6.account_id, dest_account)       # Product line with tax_6 should be posted on the dest account of the fiscal position
        self.assertEqual(product_line_21.account_id, src_account)       # Product line with tax_21 should be posted on the src account of the fiscal position
        self.assertEqual(product_line_0.account_id, dest_account)

    def test_pos_order_invoice_with_fp(self):
        src_account = self.company.income_account_id
        dest_account = self.env['account.account'].search([
            ('company_ids', '=', self.company.id),
            ('account_type', '=', 'income'),
            ('id', '!=', src_account.id),
        ], limit=1)

        fp = self.env['account.fiscal.position'].create({
            'name': 'Test Fiscal Position',
        })
        account_fp = self.env['account.fiscal.position.account'].create({
            'position_id': fp.id,
            'account_src_id': src_account.id,
            'account_dest_id': dest_account.id,
        })
        fp.write({
            'account_ids': [(6, 0, account_fp.ids)],
        })
        self.tax_6.write({
            'fiscal_position_ids': [Command.link(fp.id)],
            'original_tax_ids': [Command.link(self.tax_21.id)],
        })
        self.env['account.tax'].create({
            'name': 'Tax 0%',
            'amount': 0,
            'fiscal_position_ids': [Command.link(fp.id)],
            'original_tax_ids': [Command.link(self.tax_12.id)],
        })

        # So when selling a product with 21% tax, the fiscal position
        # should replace it with the 6% tax
        session = self.open_pos_session()
        order_with_fp = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],          # Fiscal position apply 6% tax instead of 21% tax
            products=[[self.product_21, {}]],
            extra_data={
                'fiscal_position_id': fp.id,
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        self.assertEqual(order_with_fp.amount_total, 10.6)
        self.assertEqual(order_with_fp.amount_tax, 0.6)
        self.assertEqual(order_with_fp.amount_paid, 10.6)
        self.assertEqual(order_with_fp.state, 'paid')
        self.assertEqual(order_with_fp.account_move.state, 'posted')
        move = order_with_fp.account_move
        self.assertEqual(move.fiscal_position_id, fp)

        order_without_fp = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 12.1}]],          # No fiscal position, so 21% tax should be applied
            products=[[self.product_21, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        self.assertEqual(order_without_fp.amount_total, 12.1)
        self.assertEqual(order_without_fp.amount_tax, 2.1)
        self.assertEqual(order_without_fp.amount_paid, 12.1)
        self.assertEqual(order_without_fp.state, 'paid')
        self.assertEqual(order_without_fp.account_move.state, 'posted')
        move = order_without_fp.account_move
        self.assertFalse(move.fiscal_position_id)

        order_with_0_tax = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10}]],            # Fiscal position applies 0% tax instead of 12% tax
            products=[[self.product_12, {}]],
            extra_data={
                'fiscal_position_id': fp.id,
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        self.assertEqual(order_with_0_tax.amount_total, 10)
        self.assertEqual(order_with_0_tax.amount_tax, 0)
        self.assertEqual(order_with_0_tax.amount_paid, 10)
        self.assertEqual(order_with_0_tax.state, 'paid')
        self.assertEqual(order_with_0_tax.account_move.state, 'posted')
        move = order_with_0_tax.account_move
        self.assertEqual(move.fiscal_position_id, fp)
        self.close_session()
        self.assertFalse(session.move_ids)

    def test_pos_order_with_company_branch(self):
        branch = self.env['res.company'].create({
            'name': 'Sub Company',
            'parent_id': self.env.company.id,
            'chart_template': self.env.company.chart_template,
            'country_id': self.env.company.country_id.id,
        })
        self.env.cr.precommit.run()

        AccJournal = self.env['account.journal'].with_company(branch)
        PosPm = self.env['pos.payment.method'].with_company(branch)
        PosConfig = self.env['pos.config'].with_company(branch)

        cash_journal = AccJournal.create({
            'name': 'Cash Test',
            'type': 'cash',
            'company_id': branch.id,
            'code': 'CSH',
            'sequence': 10,
        })
        cash_pm = PosPm.create({
            'name': 'Bank',
            'type': 'cash',
            'journal_id': cash_journal.id,
        })
        self.pos_config = PosConfig.create({
            'name': 'Main - Sub Company',
            'journal_id': self.company_data['default_journal_sale'].id,
            'payment_method_ids': [(4, cash_pm.id)],
        })

        self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        self.close_session()
        self.assertEqual(order.config_id, self.pos_config)

    def test_pos_branch_closing_with_parent_cash_journal(self):
        branch = self.env['res.company'].create({
            'name': 'Sub Company',
            'parent_id': self.env.company.id,
            'chart_template': self.env.company.chart_template,
            'country_id': self.env.company.country_id.id,
        })
        self.env.cr.precommit.run()
        parent_cash_journal = self.env['account.journal'].create({
            'name': 'Parent Cash',
            'type': 'cash',
            'code': 'PCSH',
        })
        branch_env = self.env(context=dict(self.env.context, allowed_company_ids=branch.ids))
        cash_pm = branch_env['pos.payment.method'].create({
            'name': 'Cash',
            'type': 'cash',
            'journal_id': parent_cash_journal.id,
        })
        config = branch_env['pos.config'].create({
            'name': 'Main - Sub Company',
            'payment_method_ids': [Command.link(cash_pm.id)],
        })

        session = self.open_pos_session(opening=100, config=config)
        self.assertEqual(session.bank_statement_id.sudo().company_id, self.env.company)
        self.env.invalidate_all()
        closing_data = session.get_closing_control_data()
        self.assertEqual(closing_data['default_cash_details']['amount'], 100)
        session.close_session_from_ui({cash_pm.id: 100})
        self.assertEqual(session.state, 'closed')
        config.open_ui()
        self.env.invalidate_all()
        data = config.current_session_id.load_data({'only_records': True})
        self.assertEqual(data['pos.config'][0]['_last_opening_balance'], 100)
        self.env.invalidate_all()
        self.assertEqual(config.current_cash_register_balance, 100)

    def test_pos_order_rounding_two_payment_methods(self):
        """
        This test check the cash rounding is correctly applied when
        there is multiple payment methods on the order.
        Invoicing orders shouldn't raise any traceback.
        """
        self.product_21.lst_price = 6  # Was tested in the UI with this price and it crashes
        self.rounding_method.rounding_method = 'HALF-UP'
        self.pos_config.write({
            'cash_rounding': True,
            'rounding_method': self.rounding_method.id,
            'only_round_cash_method': True,
        })
        self.open_pos_session()
        self.create_pos_order(
            payment_method=[
                [self.cash_pm, {'amount': 5}],
                [self.bank_pm, {'amount': 2.26}],
            ],
            products=[[self.product_21, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        self.create_pos_order(
            payment_method=[
                [self.bank_pm, {'amount': 5}],
                [self.cash_pm, {'amount': 2.25}],
            ],
            products=[[self.product_21, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        self.close_session()

    def _setup_invoice_cash_rounding(self, only_round_cash_method):
        self.product_21.lst_price = 6  # Total is 7.26 (6 + 21% tax), not a multiple of 0.05
        self.rounding_method.rounding_method = 'HALF-UP'
        self.pos_config.write({
            'cash_rounding': True,
            'rounding_method': self.rounding_method.id,
            'only_round_cash_method': only_round_cash_method,
        })

    def _create_invoiced_order(self, payments, qty=1, to_invoice=True):
        return self.create_pos_order(
            payment_method=[[pm, {'amount': amount}] for pm, amount in payments],
            products=[[self.product_21, {'qty': qty}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': to_invoice,
            },
        )

    def _consolidate_invoices(self, orders):
        self.env['pos.make.invoice'].create({
            'consolidated_billing': True,
        }).with_context(active_ids=orders.ids).action_create_invoices()

    def _assert_invoice_cash_rounding(self, orders, expected_rounding):
        """ Check the invoice of `orders` matches what the customer actually paid:
        a single rounding line of `expected_rounding` (in invoice currency, signed
        like the order amounts) or none at all, a balanced move and a fully paid invoice.
        """
        invoice = orders.account_move
        amount_paid = abs(sum(orders.mapped('amount_paid')))
        self.assertEqual(len(invoice), 1)
        self.assertEqual(invoice.state, 'posted')
        # 1 for an invoice, -1 for a credit note
        sign = -invoice.direction_sign

        rounding_lines = invoice.line_ids.filtered(lambda line: line.display_type == 'rounding')
        if expected_rounding:
            self.assertEqual(len(rounding_lines), 1, "Exactly one rounding line is expected")
            self.assertAlmostEqual(
                -rounding_lines.amount_currency * sign,
                expected_rounding,
                places=2,
            )
        else:
            self.assertFalse(rounding_lines, "No rounding line is expected when no rounding is needed")

        self.assertAlmostEqual(sum(invoice.line_ids.mapped('balance')), 0.0, places=2)
        self.assertAlmostEqual(abs(invoice.amount_total), amount_paid, places=2)
        self.assertAlmostEqual(invoice.amount_residual, 0.0, places=2)
        self.assertIn(invoice.payment_state, ('paid', 'in_payment'))

        payment_term_lines = invoice.line_ids.filtered(lambda line: line.display_type == 'payment_term')
        self.assertAlmostEqual(
            sum(payment_term_lines.mapped('amount_currency')) * sign,
            amount_paid,
            places=2,
        )
        return invoice

    def test_invoice_cash_rounding_mixed_payments_no_rounding_needed(self):
        """ Cash + bank paying the exact unrounded total must not leave the rounding
        line computed by account.move on the whole move total on the invoice.
        """
        self._setup_invoice_cash_rounding(only_round_cash_method=True)
        self.open_pos_session()

        # Cash first, bank pays the exact remaining amount: no rounding at all
        order = self._create_invoiced_order([(self.cash_pm, 5), (self.bank_pm, 2.26)])
        self.assertAlmostEqual(order.amount_paid, 7.26, places=2)
        self._assert_invoice_cash_rounding(order, 0.0)

        # Same with several units, total 21.78
        order = self._create_invoiced_order([(self.cash_pm, 10), (self.bank_pm, 11.78)], qty=3)
        self.assertAlmostEqual(order.amount_paid, 21.78, places=2)
        self._assert_invoice_cash_rounding(order, 0.0)

        # Bank only, nothing to round since only cash is rounded
        order = self._create_invoiced_order([(self.bank_pm, 7.26)])
        self._assert_invoice_cash_rounding(order, 0.0)

        session = self.close_session()
        self.assertTrue(all(move.state == 'posted' for move in session.sale_move_ids))

    def test_invoice_cash_rounding_mixed_payments_rounding_needed(self):
        """ When the cash payment is the last one and gets rounded, the invoice keeps
        exactly one rounding line for the rounded difference.
        """
        self._setup_invoice_cash_rounding(only_round_cash_method=True)
        self.open_pos_session()

        # Bank first, cash pays the remaining 2.26 rounded down to 2.25
        order = self._create_invoiced_order([(self.bank_pm, 5), (self.cash_pm, 2.25)])
        self.assertAlmostEqual(order.amount_paid, 7.25, places=2)
        self._assert_invoice_cash_rounding(order, -0.01)

        # Cash only, 7.26 rounded down to 7.25
        order = self._create_invoiced_order([(self.cash_pm, 7.25)])
        self._assert_invoice_cash_rounding(order, -0.01)

        # Cash only, 21.78 rounded up to 21.80
        order = self._create_invoiced_order([(self.cash_pm, 21.80)], qty=3)
        self._assert_invoice_cash_rounding(order, 0.02)

        self.close_session()

    def test_invoice_cash_rounding_all_payment_methods(self):
        """ Without only_round_cash_method, every payment is rounded so a mixed payment
        of the rounded total has a rounding line, while an already rounded total has none.
        """
        self._setup_invoice_cash_rounding(only_round_cash_method=False)
        self.open_pos_session()

        order = self._create_invoiced_order([(self.cash_pm, 5), (self.bank_pm, 2.25)])
        self.assertAlmostEqual(order.amount_paid, 7.25, places=2)
        self._assert_invoice_cash_rounding(order, -0.01)

        # 6 * 1.21 * 5 = 36.30, already a multiple of 0.05
        order = self._create_invoiced_order([(self.cash_pm, 20), (self.bank_pm, 16.30)], qty=5)
        self._assert_invoice_cash_rounding(order, 0.0)

        self.close_session()

    def test_invoice_cash_rounding_consolidated_differences_cancel_out(self):
        """ Each order is rounded, so the invoice gets the cash rounding method, but the
        differences cancel out on the consolidated invoice. account.move computes a rounding
        line on the whole move total (14.52 -> 14.50) which must be dropped since the
        customer paid exactly 14.52.
        """
        self._setup_invoice_cash_rounding(only_round_cash_method=True)
        self.open_pos_session()

        # 7.26: bank 5.02, remaining 2.24 paid 2.25 in cash -> +0.01
        order_up = self._create_invoiced_order([(self.bank_pm, 5.02), (self.cash_pm, 2.25)], to_invoice=False)
        # 7.26: bank 5.00, remaining 2.26 paid 2.25 in cash -> -0.01
        order_down = self._create_invoiced_order([(self.bank_pm, 5.00), (self.cash_pm, 2.25)], to_invoice=False)
        orders = order_up + order_down
        self.assertAlmostEqual(order_up.amount_difference, 0.01, places=2)
        self.assertAlmostEqual(order_down.amount_difference, -0.01, places=2)

        self._consolidate_invoices(orders)
        self.assertTrue(orders.account_move.invoice_cash_rounding_id)
        self._assert_invoice_cash_rounding(orders, 0.0)

        self.close_session()

    def test_invoice_cash_rounding_consolidated_cash_only_differences_cancel_out(self):
        """ Same as above with cash only payments and without only_round_cash_method. """
        self._setup_invoice_cash_rounding(only_round_cash_method=False)
        self.open_pos_session()

        # 7.26 -> 7.25 (-0.01) and 21.78 -> 21.80 (+0.02): the whole total 29.04 would be
        # rounded to 29.05 by account.move while the customer paid 29.05 with -0.01 + 0.02
        order_down = self._create_invoiced_order([(self.cash_pm, 7.25)], to_invoice=False)
        order_up = self._create_invoiced_order([(self.cash_pm, 21.80)], qty=3, to_invoice=False)
        orders = order_down + order_up

        self._consolidate_invoices(orders)
        self._assert_invoice_cash_rounding(orders, 0.01)

        self.close_session()

    def test_invoice_cash_rounding_consolidated_differences_add_up(self):
        """ When the differences of the consolidated orders do not cancel out, the invoice
        keeps a single rounding line for their sum.
        """
        self._setup_invoice_cash_rounding(only_round_cash_method=True)
        self.open_pos_session()

        # Two orders of 7.26 paid 7.25 -> -0.02 in total, on a whole total of 14.52
        orders = self._create_invoiced_order([(self.bank_pm, 5), (self.cash_pm, 2.25)], to_invoice=False)
        orders += self._create_invoiced_order([(self.cash_pm, 7.25)], to_invoice=False)

        self._consolidate_invoices(orders)
        self._assert_invoice_cash_rounding(orders, -0.02)

        self.close_session()

    def test_invoice_cash_rounding_mixed_payments_refund(self):
        """ Refunding a cash + bank order paid without rounding gives a credit note
        without rounding line either.
        """
        self._setup_invoice_cash_rounding(only_round_cash_method=True)
        self.open_pos_session()

        order = self._create_invoiced_order([(self.cash_pm, 5), (self.bank_pm, 2.26)])
        self._assert_invoice_cash_rounding(order, 0.0)

        refund = self.env['pos.order'].browse(order.refund()['res_id'])
        self.assertAlmostEqual(refund.amount_total, -7.26, places=2)
        refund_payment = self.env['pos.make.payment'].with_context(
            active_ids=refund.ids,
            active_id=refund.id,
        ).create({
            'amount': refund.amount_total,
            'payment_method_id': self.bank_pm.id,
        })
        refund_payment.check()
        refund.action_pos_order_invoice()

        credit_note = self._assert_invoice_cash_rounding(refund, 0.0)
        self.assertEqual(credit_note.move_type, 'out_refund')
        self.assertEqual(credit_note.reversed_entry_id, order.account_move)

        self.close_session()

    def test_cash_destination_account(self):
        session = self.open_pos_session()
        session_dest = session._get_receivable_account()
        cash_profit_dest = self.cash_pm.journal_id.profit_account_id
        cash_loss_dest = self.cash_pm.journal_id.loss_account_id
        cash_suspense_dest = self.cash_pm.journal_id.suspense_account_id
        cash_default_dest = self.cash_pm.journal_id.default_account_id
        partner_dest = self.partner_1.property_account_receivable_id

        partner_order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        account_move_lines = partner_order.account_move.line_ids
        payment_line = account_move_lines.filtered_domain([
            ('display_type', '=', 'payment_term'),
        ])
        self.assertEqual(payment_line.account_id, partner_dest)
        self.assertEqual(
            payment_line.reconciled_lines_ids.statement_id,
            session.bank_statement_id,
        )

        session.try_cash_in_out('out', 10, '10 Out', False)
        out_line = session.bank_statement_id.line_ids[-1]
        session.try_cash_in_out('in', 10, '10 In', False)
        in_line = session.bank_statement_id.line_ids[-1]
        out_accounts = out_line.line_ids.account_id
        in_accounts = in_line.line_ids.account_id
        self.assertEqual(out_accounts[0], cash_default_dest)
        self.assertEqual(out_accounts[1], cash_suspense_dest)
        self.assertEqual(in_accounts[0], cash_default_dest)
        self.assertEqual(in_accounts[1], cash_suspense_dest)

        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
        )
        self.close_session()
        account_move = order.account_move
        payment_line = account_move.line_ids.filtered_domain([
            ('display_type', '=', 'payment_term'),
        ])
        self.assertEqual(payment_line.account_id, session_dest)
        last_closing = self.env['pos.session'].search(
            [], limit=1, order="id desc",
        ).closing_balance

        cash_pm = self.pos_config._get_cash_payment_method()
        cash_pm.journal_id._compute_current_statement_balance()         # Force recompute in tests.
        session = self.open_pos_session(last_closing - 10)
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
        )
        closing_data = session.get_closing_control_data()
        cash_details = closing_data['default_cash_details']
        expected_cashbox_amount = cash_details['payment_amount'] + 100
        self.close_session(expected_cashbox_amount)
        statement_lines = session.bank_statement_id.line_ids
        opening_statement = statement_lines[0]
        order_statement = statement_lines[1]
        closing_statement = statement_lines[2]
        self.assertEqual(
            opening_statement.line_ids[0].account_id,
            cash_default_dest,
        )
        self.assertEqual(
            opening_statement.line_ids[1].account_id,
            cash_loss_dest,
        )
        self.assertEqual(
            order_statement.line_ids[0].account_id,
            cash_default_dest,
        )
        self.assertEqual(
            order_statement.line_ids[1].account_id,
            session_dest,
        )
        self.assertEqual(
            closing_statement.line_ids[0].account_id,
            cash_default_dest,
        )
        self.assertEqual(
            closing_statement.line_ids[1].account_id,
            cash_profit_dest,
        )

    def test_fake_refund_order_closing(self):
        session = self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': -10.6}]],
            products=[[self.product_6, {'qty': -1}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        self.close_session()
        self.assertFalse(session.refund_move_ids)
        self.assertFalse(session.sale_move_ids)
        self.assertEqual(order.account_move.move_type, 'out_refund')

        session = self.open_pos_session()
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': -10.6}]],
            products=[[self.product_6, {'qty': -1}]],
        )
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': -10.6}]],
            products=[[self.product_6, {'qty': -1}]],
        )
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {'qty': 1}]],
        )
        self.close_session()
        self.assertTrue(session.refund_move_ids[0])
        self.assertTrue(session.sale_move_ids)
        self.assertEqual(session.refund_move_ids[0].move_type, 'out_refund')
        self.assertEqual(session.sale_move_ids.move_type, 'out_invoice')
        self.assertEqual(session.refund_move_ids[0].amount_total, 21.2)
        self.assertEqual(session.sale_move_ids.amount_total, 10.6)

    def test_periodic_closing_with_cron(self):
        session = self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
        )
        self.assertEqual(order.state, 'paid')
        self.assertEqual(session.state, 'opened')
        self.simulate_cron_trigger()
        self.assertEqual(order.state, 'done')
        self.assertEqual(len(session.sale_move_ids), 1)
        self.close_session()
        self.assertEqual(len(session.sale_move_ids), 1)                 # Should not create any new move since the order is already posted by the cron

    def test_periodic_closing_with_cron_and_post_invoicing(self):
        session = self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
            extra_data={'partner_id': self.partner_1.id},
        )
        self.assertEqual(order.state, 'paid')
        self.assertEqual(session.state, 'opened')
        self.simulate_cron_trigger()
        self.assertEqual(order.state, 'done')
        self.assertEqual(len(session.sale_move_ids), 1)
        order.action_pos_order_invoice()
        self.assertTrue(order.is_singly_invoiced)

        receivable = order.partner_id.property_account_receivable_id
        session_sales = session.sale_move_ids
        reversal_sale_move = session_sales.reversal_move_ids

        # Check that the reversal moves have the exact opposite lines
        # than the original moves
        reversal_payment_lines = reversal_sale_move.line_ids.filtered(
            lambda line: line.account_id == receivable,
        )
        invoice_payment_lines = order.account_move.line_ids.filtered(
            lambda line: line.account_id == receivable,
        )
        self.assertEqual(reversal_payment_lines.credit, invoice_payment_lines.debit)

        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
        )
        self.close_session()
        self.assertEqual(len(session.sale_move_ids), 2)                 # Should create a new move since the order is posted after the cron

    def test_post_invoicing_take_the_correct_move_after_cron_job(self):
        session = self.open_pos_session()
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
        )
        self.simulate_cron_trigger()
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
        )
        self.simulate_cron_trigger()
        self.assertEqual(len(session.sale_move_ids), 2)
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
            extra_data={'partner_id': self.partner_1.id},
        )
        self.simulate_cron_trigger()
        order_move = order.account_move
        order.action_pos_order_invoice()
        self.assertTrue(order_move.reversal_move_ids)
        other_orders = session.order_ids - order
        self.assertFalse(other_orders.account_move.reversal_move_ids)

    def test_consolidated_invoice_customer_account_after_closing(self):
        """
        The customer account line of the closing entry holds the amount of
        every order of the customer, each reversal must only take the share
        of its own order.
        """
        session = self.open_pos_session()
        orders = self.env['pos.order']
        for _i in range(2):
            orders |= self.create_pos_order(
                payment_method=[[self.customer_pm, {'amount': 11.2}]],
                products=[[self.product_12, {}]],
                extra_data={'partner_id': self.partner_1.id},
            )
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
        )
        self.close_session()

        receivable = self.partner_1.property_account_receivable_id
        transfer_line = self.env['account.move.line'].search([
            ('account_id', '=', receivable.id),
            ('partner_id', '=', self.partner_1.id),
            ('move_id.move_type', '=', 'entry'),
        ])
        self.assertEqual(transfer_line.debit, 22.4)                     # One transfer for both orders

        self.env['pos.make.invoice'].create({
            'consolidated_billing': True,
        }).with_context(active_ids=orders.ids).action_create_invoices()

        invoice = orders.account_move
        self.assertEqual(len(invoice), 1)
        self.assertEqual(invoice.amount_total, 22.4)

        reversal = session.sale_move_ids.reversal_move_ids
        self.assertEqual(len(reversal), 1)                              # One reversal for the orders of the session
        reversal_lines = reversal.line_ids.filtered(
            lambda line: line.account_id == receivable,
        )
        self.assertEqual(sum(reversal_lines.mapped('credit')), 22.4)    # Only the share of these orders, not the cash one

        # The customer debt moved from the transfer entry to the invoice
        self.assertTrue(transfer_line.reconciled)
        self.assertEqual(invoice.amount_residual, 22.4)

    @mute_logger('odoo.addons.point_of_sale.models.pos_session')
    def test_launch_cron_generate_invoice_period_rollback_on_failure(self):
        session_ok = self.open_pos_session()
        order_ok = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
            session=session_ok,
        )

        cash_journal_2 = self.env['account.journal'].create({
            'name': 'Cash Test 2',
            'type': 'cash',
            'company_id': self.main_company.id,
            'code': 'CSH2',
            'sequence': 10,
        })
        cash_pm_2 = self.env['pos.payment.method'].create({
            'name': 'Cash 2',
            'type': 'cash',
            'journal_id': cash_journal_2.id,
        })
        pos_config_2 = self.env['pos.config'].create({
            'name': 'PoS Config 2',
            'journal_id': self.config_sale_journal.id,
            'payment_method_ids': [(4, cash_pm_2.id)],
        })
        session_ko = self.open_pos_session(config=pos_config_2)
        order_ko = self.create_pos_order(
            payment_method=[[cash_pm_2, {'amount': 11.2}]],
            products=[[self.product_12, {}]],
            session=session_ko,
        )

        # Force an accounting failure for the session_ko
        PosOrderModel = self.env.registry['pos.order']
        original_prepare_payments = PosOrderModel._prepare_account_move_line_data_for_payments

        def patched_prepare_payments(orders, partner=None):
            result = original_prepare_payments(orders, partner=partner)
            if orders and orders[0].session_id == session_ko:
                result[0]['account.move.line']['amount_currency'] += 0.01
            return result

        # Marker to identify the failing session in the accounting entries
        marker = 'TEST_MARKER_KO'
        PosSessionModel = self.env.registry['pos.session']
        original_prepare_move_vals = PosSessionModel._prepare_session_move_vals

        def patched_prepare_move_vals(session, orders):
            vals = original_prepare_move_vals(session, orders)
            if session == session_ko:
                vals['ref'] = marker
            return vals

        with patch.object(PosOrderModel, '_prepare_account_move_line_data_for_payments', patched_prepare_payments), \
            patch.object(PosSessionModel, '_prepare_session_move_vals', patched_prepare_move_vals):
            self.env['pos.session']._launch_cron_generate_invoice_period()

        # Healthy session is validated normally
        self.assertEqual(order_ok.state, 'done')
        self.assertTrue(session_ok.sale_move_ids)
        for move in session_ok.sale_move_ids:
            self.assertEqual(move.state, 'posted')
            self.assertAlmostEqual(sum(move.line_ids.mapped('balance')), 0)

        # Failing session is not validated and accounting entries are rolled back
        self.assertFalse(session_ko.sale_move_ids)
        self.assertFalse(order_ko.account_move)
        self.assertEqual(order_ko.state, 'paid')
        self.assertFalse(self.env['account.move'].search([('ref', '=', marker)]))

    def test_pos_closing_journal_set(self):
        """ With a Closing Journal, the closing entries go there while the customer invoices
        stay in the Orders journal.
        """
        closing_journal = self.env['account.journal'].create({
            'name': 'PoS Closing',
            'type': 'sale',
            'code': 'POSCL',
            'company_id': self.main_company.id,
        })
        self.pos_config.closing_journal_id = closing_journal

        session = self.open_pos_session()
        invoiced_order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
            extra_data={
                'partner_id': self.partner_1.id,
                'to_invoice': True,
            },
        )
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )
        self.close_session()

        self.assertEqual(
            invoiced_order.account_move.journal_id, self.pos_config.journal_id,
            "the customer invoices stay in the Orders journal",
        )
        self.assertEqual(session.sale_move_ids.journal_id, closing_journal)
        self.assertEqual(session.sale_move_ids.move_type, 'out_invoice')
        self.assertEqual(session.sale_move_ids.amount_total, 10.6)

    def test_closing_untaxed_line_keeps_global_rounding_delta(self):
        """ With global rounding, the base delta of an order can be allocated to an
        untaxed line. It must be kept in the closing entry or the move is unbalanced.
        """
        self.main_company.tax_calculation_rounding_method = 'round_globally'
        tax_21_incl, tax_12_incl = (self.tax_21 + self.tax_12).copy({'price_include_override': 'tax_included'})
        product_21 = self.product_21.copy({'taxes_id': [(6, 0, tax_21_incl.ids)]})
        product_12 = self.product_12.copy({'taxes_id': [(6, 0, tax_12_incl.ids)]})
        product_untaxed = self.product_21.copy({'taxes_id': [(5, 0, 0)]})

        session = self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 4.5}]],
            products=[
                [product_21, {'price_unit': 0.4}],
                [product_12, {'price_unit': 0.12}],
                [product_12, {'price_unit': 1.47}],
                [product_12, {'price_unit': 0.15}],
                [product_12, {'price_unit': 0.36}],
                [product_21, {'price_unit': 3.2}],
                [product_21, {'price_unit': 3.8}],
                [product_untaxed, {'price_unit': -5.0}],
            ],
        )
        self.assertEqual(order.amount_total, 4.5)
        self.close_session()

        move = session.sale_move_ids
        self.assertEqual(move.state, 'posted')
        self.assertEqual(move.amount_total, 4.5)
        self.assertEqual(sum(move.line_ids.mapped('debit')), sum(move.line_ids.mapped('credit')))
        untaxed_line = move.line_ids.filtered(lambda line: line.display_type == 'product' and not line.tax_ids)
        self.assertEqual(untaxed_line.balance, 4.99)

    def test_closing_default_pos_receivable_not_receivable_type(self):
        """ Some charts (e.g. l10n_tn) set a cash account as default PoS receivable. The
        closing invoice must still put its payment_term lines on a receivable account.
        """
        cash_account = self.cash_journal.default_account_id
        self.assertEqual(cash_account.account_type, 'asset_cash')
        self.main_company.account_default_pos_receivable_account_id = cash_account
        self.pos_config.default_partner_id = self.pos_config._default_partner()

        session = self.open_pos_session()
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )
        self.close_session()

        move = session.sale_move_ids
        self.assertEqual(move.state, 'posted')
        self.assertEqual(move.payment_state, 'paid')
        term_lines = move.line_ids.filtered(lambda line: line.display_type == 'payment_term')
        self.assertEqual(term_lines.account_id, self.main_company.receivable_account_id)

    def test_invoice_pos_order_without_customer(self):
        """Test that invoicing a POS order without a customer raises a UserError."""
        self.open_pos_session()
        order = self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )
        self.close_session()

        with self.assertRaisesRegex(UserError, "A customer is required on the order to create an invoice."):
            order.action_pos_order_invoice()

    def test_bank_payment_method_without_outstanding_account(self):
        outstanding_receipts = self.env['account.chart.template'].ref('account_journal_payment_debit_account_id')
        # Created without outstanding account, as from an import or by a user without accounting rights
        new_bank_pm = self.env['pos.payment.method'].create({
            'name': 'New Bank',
            'type': 'bank',
            'journal_id': self.bank_journal.id,
        })
        self.assertEqual(new_bank_pm.outstanding_account_id, outstanding_receipts)

        # With accounting installed, account.payment does not fall back to a default outstanding account
        self.startPatcher(patch.object(self.env.registry['account.move'], '_get_invoice_in_payment_state', return_value='in_payment'))
        self.bank_pm.outstanding_account_id = False
        method_lines = self.bank_journal.inbound_payment_method_line_ids | self.bank_journal.outbound_payment_method_line_ids
        method_lines.payment_account_id = False
        session = self.open_pos_session()
        self.create_pos_order(
            payment_method=[[self.bank_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )

        # No payment without journal entry
        with self.assertRaisesRegex(UserError, "The payment method Bank has no outstanding account"):
            self.create_pos_order(
                payment_method=[[self.bank_pm, {'amount': 10.6}]],
                products=[[self.product_6, {}]],
                extra_data={
                    'partner_id': self.partner_1.id,
                    'to_invoice': True,
                },
            )
        with self.assertRaisesRegex(UserError, "The payment method Bank has no outstanding account"):
            self.close_session()
        self.assertFalse(self.env['account.payment'].search([('pos_session_id', '=', session.id)]))

        # The missing account can be set while the session is open, but not changed afterwards
        self.bank_pm.outstanding_account_id = outstanding_receipts
        with self.assertRaisesRegex(UserError, "Please close and validate the following open PoS Sessions"):
            self.bank_pm.outstanding_account_id = self.bank_outstanding_account
        self.close_session()
        payment = self.env['account.payment'].search([('pos_session_id', '=', session.id)])
        self.assertEqual(payment.outstanding_account_id, outstanding_receipts)
        self.assertTrue(payment.move_id)
        self.assertEqual(session.sale_move_ids.amount_residual, 0.0)

        # A copy in another company gets the default of that company
        company_2_data = self.setup_other_company()
        company_2_pm = new_bank_pm.copy({
            'company_id': company_2_data['company'].id,
            'journal_id': company_2_data['default_journal_bank'].id,
        })
        self.assertIn(company_2_data['company'], company_2_pm.outstanding_account_id.company_ids)

    def test_invoice_payments_widget_two_payment_methods(self):
        """
        Tests that the number payments is correct after invoicing with multiple payments
        """
        self.open_pos_session()
        order = self._create_invoiced_order([(self.cash_pm, 5), (self.bank_pm, 7.1)])

        payments = order.account_move.invoice_payments_widget['content']
        self.assertEqual(len(payments), 2)
        self.assertEqual(sorted(p['amount'] for p in payments), [5, 7.1])

    def test_closing_cash_amount_after_daily_closing(self):
        session = self.open_pos_session()
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )
        self.env['pos.session']._launch_cron_generate_invoice_period([('id', '=', session.id)])
        self.assertEqual(session.bank_statement_id.balance_end, 10.6)
        self.create_pos_order(
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
            products=[[self.product_6, {}]],
        )
        cash_details = session.get_closing_control_data()['default_cash_details']
        self.assertEqual(cash_details['amount'], 21.2)
        session.close_session_from_ui({self.cash_pm.id: cash_details['amount']})
        self.assertEqual(session.bank_statement_id.line_ids.mapped('amount'), [10.6, 10.6])

    def _create_combo_product(self, children):
        combo = self.env['product.combo'].create({
            'name': 'Combo',
            'combo_item_ids': [Command.create({'product_id': product.id}) for product in children],
        })
        return self.env['product.product'].create({
            'name': 'Combo Product',
            'type': 'combo',
            'list_price': 10,
            'taxes_id': False,
            'combo_ids': [Command.link(combo.id)],
            'available_in_pos': True,
        })

    def _create_combo_order(self, children, payment_method=None, extra_data=None, qty=1):
        """
        Create an order with a combo whose price is carried by its children, as the
        PoS sends it: the parent line is at 0 and `children` is a list of
        (product, price_unit), the zero priced children being at 0.
        """
        combo_product = self._create_combo_product([product for product, _price in children])
        parent_uuid = str(uuid4())
        products = [[combo_product, {'uuid': parent_uuid, 'price_unit': 0, 'price_subtotal': 0, 'qty': qty}]]
        mapping = {}
        for product, price_unit in children:
            child_uuid = str(uuid4())
            products.append([product, {
                'uuid': child_uuid,
                'price_unit': price_unit,
                'price_subtotal': price_unit * qty,
                'qty': qty,
            }])
            mapping[child_uuid] = {'combo_parent_id': parent_uuid}

        order = self.create_pos_order(
            payment_method=payment_method or [],
            products=products,
            extra_data={
                'relations_uuid_mapping': {'pos.order.line': mapping},
                **(extra_data or {}),
            },
        )
        parent_line = order.lines.filtered(lambda line: line.product_id == combo_product)
        self.assertEqual(len(parent_line.combo_line_ids), len(children))
        return order, parent_line

    def _get_session_move_lines(self, session, display_type):
        return session.move_ids.line_ids.filtered(
            lambda line: line.display_type == display_type,
        )

    def test_combo_zero_priced_child_order_amounts(self):
        self.open_pos_session()
        order, parent_line = self._create_combo_order(
            [(self.product_6, 10), (self.product_12, 0)],
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
        )
        zero_line = order.lines.filtered(lambda line: line.product_id == self.product_12)

        self.assertEqual(order.state, 'paid')
        self.assertEqual(order.amount_total, 10.6)
        self.assertEqual(order.amount_tax, 0.6)
        self.assertEqual(parent_line.price_subtotal_incl, 0)
        self.assertEqual(zero_line.price_subtotal, 0)
        self.assertEqual(zero_line.price_subtotal_incl, 0)

    def test_combo_zero_priced_child_session_closing(self):
        session = self.open_pos_session()
        self._create_combo_order(
            [(self.product_6, 10), (self.product_12, 0)],
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
        )
        self.close_session()

        move = session.move_ids
        tax_lines = self._get_session_move_lines(session, 'tax')
        self.assertEqual(move.state, 'posted')
        self.assertAlmostEqual(move.amount_total, 10.6)
        self.assertAlmostEqual(move.amount_tax, 0.6)
        self.assertEqual(sum(tax_lines.mapped('amount_currency')), -0.6)
        self.assertFalse(tax_lines.filtered(lambda line: line.tax_line_id == self.tax_12 and line.amount_currency))
        self.assertEqual(session.bank_statement_id.line_ids.amount, 10.6)

    def test_combo_zero_priced_children_session_closing_balanced(self):
        session = self.open_pos_session()
        self._create_combo_order(
            [(self.product_6, 0), (self.product_12, 10), (self.product_21, 0)],
            payment_method=[[self.bank_pm, {'amount': 11.2}]],
        )
        self.close_session()

        move = session.move_ids
        self.assertEqual(move.state, 'posted')
        self.assertAlmostEqual(move.amount_total, 11.2)
        self.assertAlmostEqual(move.amount_tax, 1.2)
        self.assertAlmostEqual(sum(move.line_ids.mapped('balance')), 0)
        self.assertFalse(move.line_ids.filtered(lambda line: line.tax_line_id in (self.tax_6 | self.tax_21) and line.balance))

    def test_combo_all_children_zero_priced_but_first(self):
        """ All children are zero priced: the first one carries the whole combo price. """
        session = self.open_pos_session()
        order, _parent_line = self._create_combo_order(
            [(self.product_21, 10), (self.product_6, 0), (self.product_12, 0)],
            payment_method=[[self.cash_pm, {'amount': 12.1}]],
        )
        self.assertEqual(order.amount_total, 12.1)
        self.assertEqual(order.amount_tax, 2.1)

        self.close_session()
        move = session.move_ids
        self.assertAlmostEqual(move.amount_total, 12.1)
        self.assertAlmostEqual(move.amount_tax, 2.1)

    def test_combo_balance_line_rounding_session_closing(self):
        """ 10 split over 3 children, the rounding balance on the last non zero one. """
        session = self.open_pos_session()
        product_21_b = self.product_21.copy({'name': 'Product 21% B'})
        product_21_c = self.product_21.copy({'name': 'Product 21% C'})
        order, _parent_line = self._create_combo_order(
            [(self.product_21, 3.33), (product_21_b, 3.33), (product_21_c, 3.34), (self.product_6, 0)],
            payment_method=[[self.cash_pm, {'amount': 12.1}]],
        )
        self.assertEqual(order.amount_total, 12.1)
        self.assertEqual(order.amount_tax, 2.1)

        self.close_session()
        move = session.move_ids
        product_lines = self._get_session_move_lines(session, 'product')
        self.assertAlmostEqual(move.amount_total, 12.1)
        self.assertAlmostEqual(move.amount_tax, 2.1)
        self.assertAlmostEqual(-sum(product_lines.mapped('balance')), 10)

    def test_combo_zero_priced_child_closing_entry_by_product(self):
        self.pos_config.use_closing_entry_by_product = True
        session = self.open_pos_session()
        self._create_combo_order(
            [(self.product_6, 10), (self.product_12, 0)],
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
        )
        self.close_session()

        product_lines = self._get_session_move_lines(session, 'product')
        priced_line = product_lines.filtered(lambda line: line.product_id == self.product_6)
        zero_line = product_lines.filtered(lambda line: line.product_id == self.product_12)
        self.assertEqual(priced_line.balance, -10)
        self.assertFalse(zero_line.balance)
        self.assertFalse(product_lines.filtered(lambda line: line.product_id.type == 'combo'))
        self.assertAlmostEqual(session.move_ids.amount_total, 10.6)

    def test_combo_zero_priced_child_invoice(self):
        self.open_pos_session()
        order, _parent_line = self._create_combo_order(
            [(self.product_6, 10), (self.product_12, 0)],
            payment_method=[[self.bank_pm, {'amount': 10.6}]],
            extra_data={'partner_id': self.partner_1.id, 'to_invoice': True},
        )
        invoice = order.account_move
        product_lines = invoice.invoice_line_ids.filtered(lambda line: line.display_type == 'product')
        zero_line = product_lines.filtered(lambda line: line.product_id == self.product_12)

        self.assertEqual(invoice.state, 'posted')
        self.assertEqual(invoice.amount_total, 10.6)
        self.assertEqual(invoice.amount_tax, 0.6)
        self.assertEqual(invoice.payment_state, 'paid')
        self.assertEqual(len(invoice.invoice_line_ids.filtered(lambda line: line.display_type == 'line_section')), 1)
        self.assertEqual(product_lines.product_id, self.product_6 | self.product_12)
        self.assertEqual(zero_line.price_unit, 0)
        self.assertEqual(zero_line.price_total, 0)

        self.close_session()
        self.assertEqual(order.state, 'done')

    def test_combo_zero_priced_child_qty_invoice(self):
        self.open_pos_session()
        order, _parent_line = self._create_combo_order(
            [(self.product_12, 10), (self.product_6, 0)],
            payment_method=[[self.cash_pm, {'amount': 22.4}]],
            extra_data={'partner_id': self.partner_1.id, 'to_invoice': True},
            qty=2,
        )
        self.assertEqual(order.amount_total, 22.4)
        self.assertEqual(order.amount_tax, 2.4)
        self.assertEqual(order.account_move.amount_total, 22.4)
        self.assertEqual(order.account_move.amount_tax, 2.4)

        self.assertFalse(order.account_move.amount_residual)

        self.close_session()
        self.assertEqual(order.state, 'done')

    def test_combo_zero_priced_child_refund(self):
        session = self.open_pos_session()
        order, parent_line = self._create_combo_order(
            [(self.product_6, 10), (self.product_12, 0)],
            payment_method=[[self.cash_pm, {'amount': 10.6}]],
        )

        refund = self.env['pos.order'].browse(order.refund()['res_id'])
        refund_parent_line = refund.lines.filtered(lambda line: line.refunded_orderline_id == parent_line)
        refund_zero_line = refund.lines.filtered(lambda line: line.product_id == self.product_12)
        self.assertEqual(refund.amount_total, -10.6)
        self.assertEqual(refund.amount_tax, -0.6)
        self.assertEqual(refund_parent_line.combo_line_ids, refund.lines - refund_parent_line)
        self.assertEqual(refund_zero_line.price_subtotal_incl, 0)

        self.env['pos.make.payment'].with_context(active_ids=refund.ids, active_id=refund.id).create({
            'amount': refund.amount_total,
            'payment_method_id': self.cash_pm.id,
        }).check()
        self.assertEqual(refund.state, 'paid')

        session.close_session_from_ui({self.cash_pm.id: 0})
        self.assertEqual(session.state, 'closed')
        self.assertEqual(refund.state, 'done')
        self.assertEqual(sum(session.move_ids.line_ids.mapped('balance')), 0)

    def test_combo_zero_priced_children_only_zero_total(self):
        """ A combo at 0 with all children at 0 closes without any amount nor tax. """
        session = self.open_pos_session()
        order, _parent_line = self._create_combo_order(
            [(self.product_6, 0), (self.product_12, 0)],
            payment_method=[[self.bank_pm, {'amount': 0}]],
        )
        self.assertEqual(order.state, 'paid')
        self.assertEqual(order.amount_total, 0)

        session.close_session_from_ui({self.cash_pm.id: 0})
        self.assertEqual(session.state, 'closed')
        self.assertEqual(order.state, 'done')
        self.assertFalse(session.move_ids.line_ids.filtered('balance'))
        self.assertFalse(self._get_session_move_lines(session, 'tax'))
