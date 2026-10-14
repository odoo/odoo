from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


class TestAngloSaxonCommon(AccountTestInvoicingCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids |= cls.env.ref('point_of_sale.group_pos_manager')
        cls.PosMakePayment = cls.env['pos.make.payment']
        cls.PosOrder = cls.env['pos.order']
        cls.Statement = cls.env['account.bank.statement']
        cls.company = cls.env.company
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.partner = cls.env['res.partner'].create({'name': 'Partner 1'})
        cls.category = cls.env.ref('product.product_category_services')
        cls.category = cls.category.copy({'name': 'New category', 'property_valuation': 'real_time'})
        cls.account = cls.env['account.account'].create({'name': 'Receivable', 'code': 'RCV00', 'account_type': 'asset_receivable'})
        account_expense = cls.env['account.account'].create({'name': 'Expense', 'code': 'EXP00', 'account_type': 'expense'})
        account_income = cls.env['account.account'].create({'name': 'Income', 'code': 'INC00', 'account_type': 'income'})
        account_valuation = cls.env['account.account'].create({'name': 'Valuation', 'code': 'STV00', 'account_type': 'expense'})
        cls.partner.property_account_receivable_id = cls.account
        cls.category.property_account_income_categ_id = account_income
        cls.category.property_account_expense_categ_id = account_expense
        cls.category.property_stock_valuation_account_id = account_valuation
        cls.category.property_stock_journal = cls.env['account.journal'].create({'name': 'Stock journal', 'type': 'sale', 'code': 'STK00'})
        cls.cash_journal = cls.env['account.journal'].create(
            {'name': 'CASH journal', 'type': 'cash', 'code': 'CSH02'})
        cls.cash_payment_method = cls.env['pos.payment.method'].create({
            'name': 'Cash Test',
            'type': 'cash',
            'journal_id': cls.cash_journal.id,
        })
        cls.pos_config = cls.env['pos.config'].create({
            'name': 'New POS config',
            'payment_method_ids': cls.cash_payment_method,
        })
        cls.product = cls.env['product.product'].create({
            'name': 'New product',
            'standard_price': 100,
            'available_in_pos': True,
            'is_storable': True,
        })
        cls.company.anglo_saxon_accounting = True
        cls.company.point_of_sale_update_stock_quantities = 'real'
        cls.product.categ_id = cls.category
        cls.product.property_account_expense_id = account_expense
        cls.product.property_account_income_id = account_income
        sale_journal = cls.env['account.journal'].create({'name': 'POS journal', 'type': 'sale', 'code': 'POS00'})
        cls.pos_config.journal_id = sale_journal
        cls.cash_journal = cls.env['account.journal'].create({'name': 'CASH journal', 'type': 'cash', 'code': 'CSH00'})
        cls.sale_journal = cls.env['account.journal'].create({'name': 'SALE journal', 'type': 'sale', 'code': 'INV00'})
        cls.pos_config.journal_id = cls.sale_journal
        cls.cash_payment_method = cls.env['pos.payment.method'].create({
            'name': 'Cash Test',
            'type': 'cash',
            'journal_id': cls.cash_journal.id,
            'receivable_account_id': cls.account.id,
        })
        cls.pos_config.write({'payment_method_ids': [(6, 0, cls.cash_payment_method.ids)]})


@tagged('post_install', '-at_install')
class TestAngloSaxonFlow(TestAngloSaxonCommon):

    _test_user_groups = None  # FIXME list needed groups

    def test_create_account_move_line(self):
        # This test will check that the correct journal entries are created when a product in real time valuation
        # is sold in a company using anglo-saxon
        self.pos_config.open_ui()
        current_session = self.pos_config.current_session_id
        self.cash_journal.loss_account_id = self.account
        current_session.set_opening_control(0, None)

        # I create a PoS order with 1 unit of New product at 450 EUR
        self.pos_order_pos0 = self.PosOrder.create({
            'company_id': self.company.id,
            'partner_id': self.partner.id,
            'pricelist_id': self.company.partner_id.property_product_pricelist.id,
            'session_id': self.pos_config.current_session_id.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.product.id,
                'price_unit': 450,
                'discount': 0.0,
                'qty': 1.0,
                'price_subtotal': 450,
                'price_subtotal_incl': 450,
            })],
            'amount_total': 450,
            'amount_tax': 0,
            'amount_paid': 0,
            'amount_return': 0,
        })

        # I make a payment to fully pay the order
        context_make_payment = {"active_ids": [self.pos_order_pos0.id], "active_id": self.pos_order_pos0.id}
        self.pos_make_payment_0 = self.PosMakePayment.with_context(context_make_payment).create({
            'amount': 450.0,
            'payment_method_id': self.cash_payment_method.id,
        })

        # I click on the validate button to register the payment.
        context_payment = {'active_id': self.pos_order_pos0.id}
        self.pos_make_payment_0.with_context(context_payment).check()

        # I check that the order is marked as paid
        self.assertEqual(self.pos_order_pos0.state, 'paid', 'Order should be in paid state.')
        self.assertEqual(self.pos_order_pos0.amount_paid, 450, 'Amount paid for the order should be updated.')

        # I close the current session to generate the journal entries
        current_session_id = self.pos_config.current_session_id
        current_session_id.close_session_from_ui({self.cash_payment_method.id: 450.0})
        self.assertEqual(current_session_id.state, 'closed', 'Check that session is closed')

        # The order is not invoiced, so its account_move is only the session's closing entry.
        self.assertFalse(self.pos_order_pos0.is_singly_invoiced, 'There should be no invoice in the order.')

        # I test that the generated journal entries are correct.
        expense_account = self.category.property_account_expense_categ_id
        valuation_account = self.category.property_stock_valuation_account_id
        aml = current_session.sale_move_ids.line_ids
        aml_output = aml.filtered(lambda l: l.account_id.id == valuation_account.id)
        aml_expense = aml.filtered(lambda l: l.account_id.id == expense_account.id)
        self.assertEqual(aml_output.credit, self.product.standard_price, "Cost of Good Sold entry missing or mismatching")
        self.assertEqual(aml_expense.debit, self.product.standard_price, "Cost of Good Sold entry missing or mismatching")

    def _prepare_pos_order(self):
        """ Set the cost method of `self.product` as FIFO. Receive 5@5 and 5@1 and
        create a `pos.order` record selling 7 units @ 450.
        """
        # check fifo Costing Method of product.category
        self.product.categ_id.property_cost_method = 'fifo'
        move = self.env['stock.move'].create({
            'product_id': self.product.id,
            'location_id': self.env.ref('stock.stock_location_suppliers').id,
            'location_dest_id': self.warehouse.lot_stock_id.id,
            'product_uom_qty': 5,
            'picking_type_id': self.warehouse.in_type_id.id,
            'value_manual': 5 * 5,
            'price_unit': 5,
        })
        move.quantity = move.product_uom_qty
        move.picked = True
        move._action_done()
        move = self.env['stock.move'].create({
            'product_id': self.product.id,
            'location_id': self.env.ref('stock.stock_location_suppliers').id,
            'location_dest_id': self.warehouse.lot_stock_id.id,
            'product_uom_qty': 5,
            'picking_type_id': self.warehouse.in_type_id.id,
            'value_manual': 5 * 1,
            'price_unit': 1,
        })
        move.quantity = move.product_uom_qty
        move.picked = True
        move._action_done()
        self.assertEqual(self.product.total_value, 30, "Value should be (5*5 + 5*1) = 30")
        self.assertEqual(self.product.virtual_available, 10)
        self.pos_config.open_ui()
        pos_session = self.pos_config.current_session_id
        pos_session.set_opening_control(0, None)

        pos_order_values = {
            'company_id': self.company.id,
            'partner_id': self.partner.id,
            'pricelist_id': self.company.partner_id.property_product_pricelist.id,
            'session_id': self.pos_config.current_session_id.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.product.id,
                'price_unit': 450,
                'discount': 0.0,
                'qty': 7.0,
                'price_subtotal': 7 * 450,
                'price_subtotal_incl': 7 * 450,
            })],
            'amount_total': 7 * 450,
            'amount_tax': 0,
            'amount_paid': 0,
            'amount_return': 0,
        }

        return self.PosOrder.create(pos_order_values)

    def test_fifo_valuation_no_invoice(self):
        """Register a payment and validate a session after selling a fifo
        product without making an invoice for the customer"""
        pos_order_pos0 = self._prepare_pos_order()
        context_make_payment = {"active_ids": [pos_order_pos0.id], "active_id": pos_order_pos0.id}
        self.pos_make_payment_0 = self.PosMakePayment.with_context(context_make_payment).create({
            'amount': 7 * 450.0,
            'payment_method_id': self.cash_payment_method.id,
        })

        # register the payment
        context_payment = {'active_id': pos_order_pos0.id}
        self.pos_make_payment_0.with_context(context_payment).check()

        # validate the session
        current_session_id = self.pos_config.current_session_id
        current_session_id.close_session_from_ui({self.cash_payment_method.id: 7 * 450.0})

        # check the anglo saxon move lines
        # with uninvoiced orders, the accounting lines are in the session's closing entry.
        session_move = pos_order_pos0.session_id.move_ids
        line = session_move.line_ids.filtered(lambda l: l.debit and l.account_id == self.category.property_account_expense_categ_id)
        self.assertEqual(session_move.journal_id, self.pos_config.closing_journal_id)
        self.assertEqual(line.debit, 27, 'As it is a fifo product, the move\'s value should be 5*5 + 2*1')

    def test_fifo_valuation_with_invoice(self):
        """Register a payment and validate a session after selling a fifo
        product and make an invoice for the customer"""
        delivery_address = self.partner.copy({
            'type': 'delivery',
            'parent_id': self.partner.id,
        })
        pos_order_pos0 = self._prepare_pos_order()
        pos_order_pos0.partner_id = delivery_address.id
        context_make_payment = {"active_ids": [pos_order_pos0.id], "active_id": pos_order_pos0.id}
        self.pos_make_payment_0 = self.PosMakePayment.with_context(context_make_payment).create({
            'amount': 7 * 450.0,
            'payment_method_id': self.cash_payment_method.id,
        })

        # register the payment
        context_payment = {'active_id': pos_order_pos0.id}
        self.pos_make_payment_0.with_context(context_payment).check()

        # Ensure session is closed
        session = self.pos_config.current_session_id
        session.close_session_from_ui({self.cash_payment_method.id: 7 * 450.0})

        # Create the customer invoice
        pos_order_pos0.action_pos_order_invoice()

        # check that the invoice address on the invoice is the parent_id of the delivery address
        self.assertEqual(pos_order_pos0.partner_id.parent_id, pos_order_pos0.account_move.partner_id)

        # check the anglo saxon move lines
        line = pos_order_pos0.account_move.line_ids.filtered(lambda l: l.debit and l.account_id == self.category.property_account_expense_categ_id)
        self.assertEqual(pos_order_pos0.account_move.journal_id, self.pos_config.journal_id)
        self.assertEqual(line.debit, 27, 'As it is a fifo product, the move\'s value should be 5*5 + 2*1')

    def _close_session_with_ship_later_order(self, lines):
        """ Sell `lines` in a ship-later uninvoiced order paid in cash and close the session. """
        self.pos_config.open_ui()
        session = self.pos_config.current_session_id
        session.set_opening_control(0, None)
        amount = sum(line['price_unit'] * line['qty'] for line in lines)
        order = self.PosOrder.create({
            'company_id': self.company.id,
            'partner_id': self.partner.id,
            'pricelist_id': self.company.partner_id.property_product_pricelist.id,
            'session_id': session.id,
            'to_invoice': False,
            'shipping_date': '2023-01-01',
            'lines': [Command.create({
                **line,
                'price_subtotal': line['price_unit'] * line['qty'],
                'price_subtotal_incl': line['price_unit'] * line['qty'],
            }) for line in lines],
            'amount_total': amount,
            'amount_tax': 0,
            'amount_paid': 0,
            'amount_return': 0,
        })
        payment_context = {"active_ids": [order.id], "active_id": order.id}
        self.PosMakePayment.with_context(payment_context).create({
            'amount': amount,
            'payment_method_id': self.cash_payment_method.id,
        }).with_context(payment_context).check()
        session.close_session_from_ui({self.cash_payment_method.id: amount})
        return session

    def test_cogs_ship_later_uninvoiced_and_backorder(self):
        """
        Check an uninvoiced ship-later delivery posts the cost of the delivered goods at closing.
        Checks also that a backordered unit posts its cost only once it is delivered, and that
        nothing is posted for costless products.
        """
        product_no_cost = self.env['product.product'].create({
            'name': 'Costless product',
            'standard_price': 0,
            'available_in_pos': True,
            'is_storable': True,
            'categ_id': self.category.id,
        })
        self.env['stock.quant']._update_available_quantity(self.product, self.warehouse.lot_stock_id, 5)
        self.env['stock.quant']._update_available_quantity(product_no_cost, self.warehouse.lot_stock_id, 5)
        self.company.action_close_stock_valuation(auto_post=True)

        session = self._close_session_with_ship_later_order([
            {'product_id': self.product.id, 'price_unit': 450, 'qty': 2.0},
            {'product_id': product_no_cost.id, 'price_unit': 100, 'qty': 1.0},
        ])

        valuation_account = self.category.property_stock_valuation_account_id
        variation_account = self.company.expense_account_id

        # deliver one unit and backorder the rest
        picking = session.picking_ids
        picking.move_ids.filtered(lambda m: m.product_id == self.product).quantity = 1
        picking.move_ids.filtered(lambda m: m.product_id == product_no_cost).quantity = 0
        backorder_action = picking.button_validate()
        self.env['stock.backorder.confirmation'].with_context(backorder_action['context']).process()

        # the delivered unit is valued at the product cost on the move but posts no accounting entry
        self.assertEqual(self.product.standard_price, 100)
        out_move = picking.move_ids.filtered(lambda m: m.product_id == self.product)
        self.assertRecordValues(out_move, [
            {'value': -100, 'is_valued': True, 'account_move_id': False},
        ])

        # the cost of the delivered unit is considered only at closing
        closing_move = self.env['account.move'].browse(
            self.company.action_close_stock_valuation(auto_post=True)['res_id'])
        self.assertRecordValues(closing_move.line_ids.sorted(lambda line: line.debit), [
            {'account_id': valuation_account.id, 'debit': 0,   'credit': 100},
            {'account_id': variation_account.id, 'debit': 100, 'credit': 0},
        ])

        # deliver one unit and backorder the rest
        backorder = picking.backorder_ids
        backorder.move_ids.filtered(lambda m: m.product_id == self.product).quantity = 1
        backorder.move_ids.filtered(lambda m: m.product_id == product_no_cost).quantity = 0
        backorder_action = backorder.button_validate()
        self.env['stock.backorder.confirmation'].with_context(backorder_action['context']).process()

        # closing again considers the backordered unit's cost, once it is delivered
        closing_move = self.env['account.move'].browse(
            self.company.action_close_stock_valuation(auto_post=True)['res_id'])
        self.assertRecordValues(closing_move.line_ids.sorted(lambda line: line.debit), [
            {'account_id': valuation_account.id, 'debit': 0,   'credit': 100},
            {'account_id': variation_account.id, 'debit': 100, 'credit': 0},
        ])

        # finally ship the costless product: nothing more is posted at closing
        costless_backorder = backorder.backorder_ids
        costless_backorder.move_ids.quantity = 1
        costless_backorder.button_validate()
        with self.assertRaisesRegex(UserError, "Everything is correctly closed"):
            self.company.action_close_stock_valuation(auto_post=True)

    def test_cogs_ship_later_closing_entry_by_product(self):
        self.env['stock.quant']._update_available_quantity(self.product, self.warehouse.lot_stock_id, 5)
        self.company.action_close_stock_valuation(auto_post=True)
        self.pos_config.use_closing_entry_by_product = True
        session = self._close_session_with_ship_later_order([
            {'product_id': self.product.id, 'price_unit': 450, 'qty': 1.0},
        ])

        # the goods are not delivered yet: the closing entry posts no cost
        valuation_account = self.category.property_stock_valuation_account_id
        self.assertFalse(session.move_ids.line_ids.filtered(lambda line: line.account_id == valuation_account))

        # the cost is posted once, by the stock valuation closing after the delivery
        session.picking_ids.button_validate()
        closing_move = self.env['account.move'].browse(
            self.company.action_close_stock_valuation(auto_post=True)['res_id'])
        self.assertRecordValues(closing_move.line_ids.sorted(lambda line: line.debit), [
            {'account_id': valuation_account.id, 'debit': 0, 'credit': 100},
            {'account_id': self.company.expense_account_id.id, 'debit': 100, 'credit': 0},
        ])

    def test_no_duplicate_picking_on_repeated_invoice_action(self):
        """Calling action_pos_order_invoice multiple times (e.g. a backend user
        clicking 'Customer Invoice' on an already-invoiced order) must not
        create more than one stock picking for the same POS order.

        Regression test for the guard added to _create_order_picking:
        the condition at the top of action_pos_order_invoice (anglo_saxon +
        update_stock_at_closing + session open) would previously call
        _create_order_picking unconditionally, producing one extra picking on
        every repeated click.
        """
        self.company.point_of_sale_update_stock_quantities = 'closing'

        self.pos_config.open_ui()
        order = self.PosOrder.create({
            'company_id': self.company.id,
            'partner_id': self.partner.id,
            'session_id': self.pos_config.current_session_id.id,
            'lines': [(0, 0, {
                'product_id': self.product.id,
                'price_unit': 450,
                'qty': 1.0,
                'price_subtotal': 450,
                'price_subtotal_incl': 450,
            })],
            'amount_total': 450,
            'amount_tax': 0,
            'amount_paid': 0,
            'amount_return': 0,
        })
        context_make_payment = {'active_ids': [order.id], 'active_id': order.id}
        self.PosMakePayment.with_context(context_make_payment).create({
            'amount': 450.0,
            'payment_method_id': self.cash_payment_method.id,
        }).with_context({'active_id': order.id}).check()

        # First legitimate call: invoice + picking created
        order.action_pos_order_invoice()
        self.assertEqual(len(order.picking_ids), 1, "First call should create exactly one picking")

        # Second call: simulates a backend user clicking 'Customer Invoice' again
        order.action_pos_order_invoice()
        self.assertEqual(len(order.picking_ids), 1, "Repeated call must not create a duplicate picking")

    def test_invoice_wizard_picking_update_stock_at_closing(self):
        """Invoicing an order with the invoice wizard while the session is open must
        create its picking, without costing it again in the closing entry."""
        self.company.point_of_sale_update_stock_quantities = 'closing'

        self.pos_config.open_ui()
        session = self.pos_config.current_session_id
        order = self.PosOrder.create({
            'company_id': self.company.id,
            'partner_id': self.partner.id,
            'session_id': session.id,
            'lines': [Command.create({
                'product_id': self.product.id,
                'price_unit': 450,
                'qty': 1.0,
                'price_subtotal': 450,
                'price_subtotal_incl': 450,
            })],
            'amount_total': 450,
            'amount_tax': 0,
            'amount_paid': 0,
            'amount_return': 0,
        })
        payment_context = {'active_ids': order.ids, 'active_id': order.id}
        self.PosMakePayment.with_context(payment_context).create({
            'amount': 450.0,
            'payment_method_id': self.cash_payment_method.id,
        }).with_context(payment_context).check()

        self.env['pos.make.invoice'].with_context(active_ids=order.ids).create({}).action_create_invoices()
        session.close_session_from_ui()

        self.assertEqual(order.picking_ids.state, 'done')
        expense_account = self.category.property_account_expense_categ_id
        self.assertFalse(session.move_ids.line_ids.filtered(lambda l: l.account_id == expense_account))

    def test_action_pos_order_invoice_with_discount(self):
        """This test make sure that the line containing 'Discoun from' is correctly added to the invoice"""

        # Setup a running session, with a paid pos order that is not invoiced
        self.pos_config.open_ui()
        self.pos_config.current_session_id.set_opening_control(0, None)
        pricelist = self.env['product.pricelist'].create({
            'name': 'Test Pricelist',
            'item_ids': [
                Command.create({
                    'compute_price': 'discount',
                    'price_discount': '5.0',
                    'min_quantity': 0,
                    'applied_on': '3_global',
                })
            ],
        })
        self.product.lst_price = 100
        self.pos_order_pos0 = self.PosOrder.create({
            'company_id': self.company.id,
            'partner_id': self.partner.id,
            'session_id': self.pos_config.current_session_id.id,
            'pricelist_id': pricelist.id,
            'lines': [(0, 0, {
                'product_id': self.product.id,
                'price_unit': 95,
                'qty': 1.0,
                'tax_ids': [(6, 0, self.tax_purchase_a.ids)],
                'price_subtotal': 90.25,
                'price_subtotal_incl': 103.79,
                'discount': 5,
            })],
            'amount_total': 103.79,
            'amount_tax': 13.51,
            'amount_paid': 0,
            'amount_return': 0,
            'to_invoice': True,
        })
        context_make_payment = {"active_ids": [self.pos_order_pos0.id], "active_id": self.pos_order_pos0.id}
        self.pos_make_payment_0 = self.PosMakePayment.with_context(context_make_payment).create({
            'amount': 103.79,
            'payment_method_id': self.cash_payment_method.id,
        })
        context_payment = {'active_id': self.pos_order_pos0.id}
        self.pos_make_payment_0.with_context(context_payment).check()

        invoice = self.pos_order_pos0._generate_pos_order_invoice()
        self.assertTrue('Price discount from 100.00 to 95.00' in invoice.invoice_line_ids.filtered(lambda l: l.display_type == "line_note").display_name)
        product_line = invoice.invoice_line_ids.filtered(
            lambda line: line.product_id == self.product,
        )
        self.assertEqual(product_line.price_unit, 95)  # Only pricelist applies
        self.assertEqual(product_line.discount, 5)  # Disount is reflected
        self.assertEqual(product_line.price_subtotal, 90.25)  # Discount applies on price_unit
        self.assertEqual(product_line.price_total, 103.79)  # Taxes applied with price_total

    def test_cogs_multi_products_perpetual(self):
        """
        Check that an order with mutliple products that is invoiced
        in anglo saxon perpetual posts its stock valuation entries
        """
        self.category.property_valuation = 'real_time'
        self.product.write({
            'categ_id': self.category,
            'standard_price': 20,
            'list_price': 100
        })
        product2 = self.env['product.product'].create({
            'name': 'P2',
            'categ_id': self.category.id,
            'standard_price': 100,
            'list_price': 200,
            'available_in_pos': True,
            'is_storable': True,
        })

        self.pos_config.open_ui()
        pos_session = self.pos_config.current_session_id
        pos_session.set_opening_control(0, None)

        # create order
        pos_order_values = {
            'company_id': self.company.id,
            'partner_id': self.partner.id,
            'session_id': self.pos_config.current_session_id.id,
            'lines': [Command.create({
                'product_id': self.product.id,
                'price_unit': 100,
                'discount': 0.0,
                'qty': 1.0,
                'price_subtotal': 100,
                'price_subtotal_incl': 100,
            }), Command.create({
                'product_id': product2.id,
                'price_unit': 200,
                'discount': 0.0,
                'qty': 1.0,
                'price_subtotal': 200,
                'price_subtotal_incl': 200,
            })],
            'amount_total': 300,
            'amount_tax': 0,
            'amount_paid': 0,
            'amount_return': 0,
            'to_invoice': True,
        }
        pos_order = self.PosOrder.create(pos_order_values)

        # register payment
        context_make_payment = {"active_ids": [pos_order.id], "active_id": pos_order.id}
        pos_payment = self.PosMakePayment.with_context(context_make_payment).create({
            'amount': 300.0,
            'payment_method_id': self.cash_payment_method.id,
        })
        context_payment = {'active_id': pos_order.id}
        pos_payment.with_context(context_payment).check()

        valuation_account = self.category.property_stock_valuation_account_id
        valuation_lines = pos_order.account_move.line_ids.filtered(lambda line: line.account_id == valuation_account)

        self.assertRecordValues(valuation_lines.sorted(lambda aml: aml.product_id.id), [
            {'product_id': self.product.id, 'credit': 20.0},
            {'product_id': product2.id, 'credit': 100.0},
        ])

    def test_cogs_serial_product_without_serial_number(self):
        """
        Check that closing a session posts the COGS of a serial tracked product sold
        without serial number, and that delivering it afterwards doesn't post them again
        """
        self.product.write({'tracking': 'serial', 'standard_price': 100})
        product_in_stock = self.env['product.product'].create({
            'name': 'Product in stock',
            'categ_id': self.category.id,
            'standard_price': 20,
            'available_in_pos': True,
            'is_storable': True,
            'tracking': 'serial',
        })
        lot = self.env['stock.lot'].create({'name': 'SN2', 'product_id': product_in_stock.id})
        self.env['stock.quant']._update_available_quantity(product_in_stock, self.warehouse.lot_stock_id, 1, lot_id=lot)
        self.company.action_close_stock_valuation(auto_post=True)

        self.pos_config.open_ui()
        session = self.pos_config.current_session_id
        session.set_opening_control(0, "")
        pos_order = self.PosOrder.create({
            'company_id': self.company.id,
            'partner_id': self.partner.id,
            'session_id': session.id,
            'lines': [Command.create({
                'product_id': self.product.id,
                'price_unit': 200,
                'qty': 1.0,
                'price_subtotal': 200,
                'price_subtotal_incl': 200,
            }), Command.create({
                'product_id': product_in_stock.id,
                'price_unit': 100,
                'qty': 1.0,
                'price_subtotal': 100,
                'price_subtotal_incl': 100,
                'pack_lot_ids': [Command.create({'lot_name': 'SN2'})],
            })],
            'amount_total': 300,
            'amount_tax': 0,
            'amount_paid': 0,
            'amount_return': 0,
        })
        context_make_payment = {"active_ids": [pos_order.id], "active_id": pos_order.id}
        self.PosMakePayment.with_context(context_make_payment).create({
            'amount': 300.0,
            'payment_method_id': self.cash_payment_method.id,
        }).with_context(active_id=pos_order.id).check()
        session.close_session_from_ui({self.cash_payment_method.id: 300.0})

        expense_lines = session.sale_move_ids.line_ids.filtered(lambda l: l.account_id == self.category.property_account_expense_categ_id)
        self.assertEqual(sum(expense_lines.mapped('debit')), 120.0)

        # set the serial number afterwards and deliver it
        move = pos_order.picking_ids.move_ids.filtered(lambda m: m.product_id == self.product)
        move.move_line_ids = [Command.create({
            'product_id': self.product.id,
            'lot_name': 'SN1',
            'quantity': 1,
            'location_id': move.location_id.id,
            'location_dest_id': move.location_dest_id.id,
        })]
        move.picking_id.button_validate()
        with self.assertRaisesRegex(UserError, "Everything is correctly closed"):
            self.company.action_close_stock_valuation(auto_post=True)

    def test_cogs_with_ship_later_invoicing(self):
        # This test will check that the correct journal entries are created when an order use ship later and is invoiced
        self.pos_config.open_ui()
        current_session = self.pos_config.current_session_id
        current_session.set_opening_control(0, None)

        self.product = self.env['product.product'].create({
            'name': 'New product 1',
            'standard_price': 25,
            'available_in_pos': True,
            'is_storable': True,
            'categ_id': self.category.id,
        })

        # I create a PoS order with 1 unit of New product at 450 EUR
        self.pos_order_pos0 = self.PosOrder.create({
            'company_id': self.company.id,
            'partner_id': self.partner.id,
            'pricelist_id': self.company.partner_id.property_product_pricelist.id,
            'session_id': self.pos_config.current_session_id.id,
            'to_invoice': False,
            'shipping_date': '2023-01-01',
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.product.id,
                'price_unit': 100,
                'discount': 0.0,
                'qty': 1.0,
                'price_subtotal': 100,
                'price_subtotal_incl': 100,
            })],
            'amount_total': 100,
            'amount_tax': 0,
            'amount_paid': 0,
            'amount_return': 0,
        })

        # I make a payment to fully pay the order
        context_make_payment = {"active_ids": [self.pos_order_pos0.id], "active_id": self.pos_order_pos0.id}
        self.pos_make_payment_0 = self.PosMakePayment.with_context(context_make_payment).create({
            'amount': 100.0,
            'payment_method_id': self.cash_payment_method.id,
        })
        context_payment = {'active_id': self.pos_order_pos0.id}
        self.pos_make_payment_0.with_context(context_payment).check()
        self.pos_order_pos0._generate_pos_order_invoice()
        self.pos_order_pos0
        self.assertRecordValues(self.pos_order_pos0.account_move.line_ids,
            [{'account_id': self.account.id, 'balance': 100.0},
            {'account_id': self.category.property_account_income_categ_id.id, 'balance': -100.0},
            {'account_id': self.category.property_stock_valuation_account_id.id, 'balance': -25.0},
            {'account_id': self.category.property_account_expense_categ_id.id, 'balance': 25.0}])
