# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, timedelta
from freezegun import freeze_time
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import UserError
from odoo.fields import Datetime, Date
from odoo.tests import Form

from odoo.addons.stock_account.tests.common import TestStockValuationCommon


class TestStockValuation(TestStockValuationCommon):
    def test_realtime(self):
        """ Stock moves update stock value with product x cost price,
        price change updates the stock value based on current stock level.
        """
        # Enter 10 products while price is 5.0
        product = self.product_standard_auto
        product.standard_price = 5.0
        move1 = self._make_in_move(product, 10, 5)

        closing_move = self._close()
        debit_line = closing_move.line_ids.filtered(lambda l: l.debit > 0)
        self.assertEqual(len(debit_line), 1)
        self.assertEqual(debit_line.debit, 50.0)
        self.assertEqual(debit_line.credit, 0)
        product._invalidate_cache()

        # Set price to 6.0
        product.standard_price = 6.0
        closing_move = self._close()
        debit_line = closing_move.line_ids.filtered(lambda l: l.debit > 0)
        self.assertEqual(len(debit_line), 1)
        self.assertEqual(debit_line.debit, 10.0)
        self.assertEqual(debit_line.credit, 0)
        self.assertEqual(move1.product_id, product)

    def test_realtime_consumable(self):
        """ An automatic consumable product should not create any account move entries"""
        # Enter 10 products while price is 5.0
        product = self.product_standard_auto
        product.standard_price = 5.0
        product.is_storable = False
        self._make_in_move(product, 10, 5)
        with self.assertRaises(UserError):
            self._close()

    def test_manual_valuation_entry_without_product(self):
        manual_variation_account = self.env['account.account'].create({
            'name': 'Manual Stock Variation',
            'code': 'XMANVAR',
            'account_type': 'expense',
        })
        manual_valuation_account = self.env['account.account'].create({
            'name': 'Manual Stock Valuation',
            'code': 'XMANVAL',
            'account_type': 'asset_current',
            'account_stock_variation_id': manual_variation_account.id,
        })
        manual_category = self.category_standard.copy({
            'name': 'Manual Stock Valuation Category',
            'property_stock_valuation_account_id': manual_valuation_account.id,
        })
        self.product_standard.copy({
            'name': 'Unused Manual Stock Valuation Product',
            'categ_id': manual_category.id,
        })

        move = self.env['account.move'].create({
            'journal_id': self.company.account_stock_journal_id.id,
            'date': Date.today(),
            'line_ids': [
                Command.create({
                    'name': 'Manual stock valuation balance',
                    'account_id': manual_valuation_account.id,
                    'debit': 30,
                }),
                Command.create({
                    'name': 'Manual stock valuation counterpart',
                    'account_id': self.account_expense.id,
                    'credit': 30,
                }),
            ],
        })
        move._post()

        closing_move = self._close()
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == manual_valuation_account)
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == manual_variation_account)
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {'account_id': manual_valuation_account.id, 'debit': 0, 'credit': 30},
                {'account_id': manual_variation_account.id, 'debit': 30, 'credit': 0},
            ],
        )

    def test_fifo_perpetual_1(self):
        product = self.product_fifo

        # ---------------------------------------------------------------------
        # receive 10 units @ 10.00 per unit
        # ---------------------------------------------------------------------
        move1 = self._make_in_move(product, 10, 10)

        # stock_account values for move1
        self.assertEqual(move1._get_price_unit(), 10.0)
        self.assertEqual(move1.remaining_qty, 10.0)
        self.assertEqual(move1.value, 100.0)

        # ---------------------------------------------------------------------
        # receive 10 units @ 8.00 per unit
        # ---------------------------------------------------------------------
        move2 = self._make_in_move(product, 10, 8)

        # stock_account values for move2
        self.assertEqual(move2.remaining_qty, 10.0)
        self.assertEqual(move2.value, 80.0)

        # ---------------------------------------------------------------------
        # sale 3 units
        # ---------------------------------------------------------------------
        move3 = self._make_out_move(product, 3)

        # stock_account values for move3
        self.assertEqual(move3.value, 30.0)  # took 3 items from move 1 @ 10.00 per unit

        # ---------------------------------------------------------------------
        # Increase received quantity of move1 from 10 to 12, it should create
        # a new stock layer at the top of the queue.
        # ---------------------------------------------------------------------
        self._set_quantity(move1, 12)

        # stock_account values for move3
        self.assertEqual(move1._get_price_unit(), 10.0)
        self.assertEqual(move1.remaining_qty, 9.0)
        self.assertEqual(move1.value, 120.0)  # move 1 is now 10@10 + 2@10

        # ---------------------------------------------------------------------
        # Sale 9 units, the units available from the previous increase are not sent
        # immediately as the new layer is at the top of the queue.
        # ---------------------------------------------------------------------
        move4 = self._make_out_move(product, 9)

        # stock_account values for move4
        self.assertEqual(move4.value, 90.0)  # took 9 items from move 1 @ 10.00 per unit

        # ---------------------------------------------------------------------
        # Sale 20 units, we fall in negative stock for 10 units. Theses are
        # valued at the last FIFO cost and the total is negative.
        # ---------------------------------------------------------------------
        move5 = self._make_out_move(product, 20)

        # stock_account values for move5
        self.assertEqual(move5.value, 160.0)
        closing_move = self._close()
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {'account_id': self.account_stock_valuation.id, 'debit': 0, 'credit': 80},
                {'account_id': self.account_stock_variation.id, 'debit': 80, 'credit': 0},
            ]
        )

        # ---------------------------------------------------------------------
        # Receive 10 units @ 12.00 to counterbalance the negative, the vacuum
        # will be called directly: 10@10 should be revalued 10@12
        # ---------------------------------------------------------------------
        move6 = self._make_in_move(product, 10, 12)

        self.assertEqual(move6.value, 120.0)
        closing_move = self._close()
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {'account_id': self.account_stock_valuation.id, 'debit': 80, 'credit': 0},
                {'account_id': self.account_stock_variation.id, 'debit': 0, 'credit': 80},
            ]
        )
        self.assertEqual(sum(self._get_stock_valuation_move_lines().mapped('balance')), 0)

        # ---------------------------------------------------------------------
        # Edit move6, receive less: 2 in negative stock
        # ---------------------------------------------------------------------
        self._set_quantity(move6, 8)
        self._close()
        self.assertEqual(sum(self._get_stock_valuation_move_lines().mapped('balance')), -24)

        # -----------------------------------------------------------
        # receive 4 to counterbalance now
        # -----------------------------------------------------------
        self._make_in_move(product, 4, 15)
        self._close()
        self.assertEqual(product.total_value, 30)
        self.assertEqual(sum(self._get_stock_valuation_move_lines().mapped('balance')), 30)

    def test_fifo_perpetual_2(self):
        """ Normal fifo flow (no negative handling) """
        # http://accountingexplained.com/financial/inventories/fifo-method
        product = self.product_fifo

        # Beginning Inventory: 68 units @ 15.00 per unit
        move1 = self._make_in_move(product, 68, 15)

        self.assertEqual(move1.value, 1020.0)

        self.assertEqual(move1.remaining_qty, 68.0)

        # Purchase 140 units @ 15.50 per unit
        move2 = self._make_in_move(product, 140, 15.5)

        self.assertEqual(move2.value, 2170.0)

        self.assertEqual(move1.remaining_qty, 68.0)
        self.assertEqual(move2.remaining_qty, 140.0)

        # Sale 94 units @ 19.00 per unit
        move3 = self._make_out_move(product, 94)

        # note: it' ll have to get 68 units from the first batch and 26 from the second one
        # so its value should be -((68*15) + (26*15.5)) = -1423
        self.assertEqual(move3.value, 1423.0)

        self.assertEqual(move1.remaining_qty, 0)
        self.assertEqual(move2.remaining_qty, 114)
        self.assertEqual(move3.remaining_qty, 0.0)  # unused in out moves

        # Purchase 40 units @ 16.00 per unit
        move4 = self._make_in_move(product, 40, 16)

        self.assertEqual(move4.value, 640.0)

        self.assertEqual(move1.remaining_qty, 0)
        self.assertEqual(move2.remaining_qty, 114)
        self.assertEqual(move3.remaining_qty, 0.0)  # unused in out moves
        self.assertEqual(move4.remaining_qty, 40.0)

        # Purchase 78 units @ 16.50 per unit
        move5 = self._make_in_move(product, 78, 16.5)

        self.assertEqual(move5.value, 1287.0)

        self.assertEqual(move1.remaining_qty, 0)
        self.assertEqual(move2.remaining_qty, 114)
        self.assertEqual(move3.remaining_qty, 0.0)  # unused in out moves
        self.assertEqual(move4.remaining_qty, 40.0)
        self.assertEqual(move5.remaining_qty, 78.0)

        # Sale 116 units @ 19.50 per unit
        move6 = self._make_out_move(product, 116)

        # note: it' ll have to get 114 units from the move2 and 2 from move4
        # so its value should be -((114*15.5) + (2*16)) = 1735
        self.assertEqual(move6.value, 1799.0)

        self.assertEqual(move1.remaining_qty, 0)
        self.assertEqual(move2.remaining_qty, 0)
        self.assertEqual(move3.remaining_qty, 0.0)  # unused in out moves
        self.assertEqual(move4.remaining_qty, 38.0)
        self.assertEqual(move5.remaining_qty, 78.0)
        self.assertEqual(move6.remaining_qty, 0.0)  # unused in out moves

        # Sale 62 units @ 21 per unit
        move7 = self._make_out_move(product, 62)

        # note: it' ll have to get 38 units from the move4 and 24 from move5
        # so its value should be -((38*16) + (24*16.5)) = 608 + 396
        self.assertEqual(move7.value, 1004.0)

        self.assertEqual(move1.remaining_qty, 0)
        self.assertEqual(move2.remaining_qty, 0)
        self.assertEqual(move3.remaining_qty, 0.0)  # unused in out moves
        self.assertEqual(move4.remaining_qty, 0.0)
        self.assertEqual(move5.remaining_qty, 54.0)
        self.assertEqual(move6.remaining_qty, 0.0)  # unused in out moves
        self.assertEqual(move7.remaining_qty, 0.0)  # unused in out moves

        # send 10 units in our transit location, the valorisation should not be impacted
        transit_location = self.env['stock.location'].search([
            ('company_id', '=', self.company.id),
            ('usage', '=', 'transit'),
            ('active', '=', False)
        ], limit=1)
        transit_location.active = True
        move8 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': transit_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10.0,
        })
        move8._action_confirm()
        move8._action_assign()
        move8.move_line_ids.quantity = 10.0
        move8.picked = True
        move8._action_done()

        self.assertEqual(move8.value, 0.0)

        self.assertEqual(move1.remaining_qty, 0)
        self.assertEqual(move2.remaining_qty, 0)
        self.assertEqual(move3.remaining_qty, 0.0)  # unused in out moves
        self.assertEqual(move4.remaining_qty, 0.0)
        self.assertEqual(move5.remaining_qty, 54.0)
        self.assertEqual(move6.remaining_qty, 0.0)  # unused in out moves
        self.assertEqual(move7.remaining_qty, 0.0)  # unused in out moves
        self.assertEqual(move8.remaining_qty, 0.0)  # unused in internal moves

        # Sale 10 units @ 16.5 per unit
        move9 = self._make_out_move(product, 10)

        # note: it' ll have to get 10 units from move5 so its value should
        # be -(10*16.50) = -165
        self.assertEqual(move9.value, 165.0)

        self.assertEqual(move1.remaining_qty, 0)
        self.assertEqual(move2.remaining_qty, 0)
        self.assertEqual(move3.remaining_qty, 0.0)  # unused in out moves
        self.assertEqual(move4.remaining_qty, 0.0)
        self.assertEqual(move5.remaining_qty, 44.0)
        self.assertEqual(move6.remaining_qty, 0.0)  # unused in out moves
        self.assertEqual(move7.remaining_qty, 0.0)  # unused in out moves
        self.assertEqual(move8.remaining_qty, 0.0)  # unused in internal moves
        self.assertEqual(move9.remaining_qty, 0.0)  # unused in out moves

    def test_fifo_perpetual_3(self):
        """ Make sure that the fifo valuation is correct for non-integer quantities.
        """
        product = self.product_fifo

        move1 = self._make_in_move(product, 1.9, 10)

        self.assertAlmostEqual(move1.remaining_qty, 1.9)
        self.assertAlmostEqual(move1.remaining_value, 19)

    def test_fifo_negative_1(self):
        """ Send products that you do not have. Value the first outgoing move to the standard
        price, receive in multiple times the delivered quantity and run _fifo_vacuum to compensate.
        """
        product = self.product_fifo

        # We expect the user to set manually set a standard price to its products if its first
        # transfer is sending products that he doesn't have.
        with freeze_time(Datetime.now() - timedelta(seconds=1)):
            product.product_tmpl_id.standard_price = 8.0

        # ---------------------------------------------------------------------
        # Send 50 units you don't have
        # ---------------------------------------------------------------------
        move1 = self._make_out_move(product, 50)

        # stock values for move1
        self.assertEqual(move1.value, 400.0)
        self.assertEqual(move1.remaining_qty, 0.0)  # normally unused in out moves, but as it moved negative stock we mark it

        closing_move = self._close()
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {'account_id': self.account_stock_valuation.id, 'debit': 0, 'credit': 400},
                {'account_id': self.account_stock_variation.id, 'debit': 400, 'credit': 0},
            ]
        )

        # ---------------------------------------------------------------------
        # Receive 40 units @ 15
        # ---------------------------------------------------------------------
        move2 = self._make_in_move(product, 40, 15)

        # stock values for move2
        self.assertEqual(move2.value, 600.0)
        self.assertEqual(move2.remaining_qty, 0)

        # ---------------------------------------------------------------------
        # The vacuum ran
        # ---------------------------------------------------------------------

        closing_move = self._close()
        valuation_aml = closing_move.line_ids.filtered(
            lambda l: l.account_id == self.account_stock_valuation
        )
        variation_aml = closing_move.line_ids.filtered(
            lambda l: l.account_id == self.account_stock_variation
        )
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {"account_id": self.account_stock_valuation.id, "debit": 250, "credit": 0},
                {"account_id": self.account_stock_variation.id, "debit": 0, "credit": 250},
            ],
        )

        # ---------------------------------------------------------------------
        # Receive 20 units @ 25
        # ---------------------------------------------------------------------
        self._make_in_move(product, 20, 25)

        # ---------------------------------------------------------------------
        # The vacuum ran
        # ---------------------------------------------------------------------

        closing_move = self._close()
        valuation_aml = closing_move.line_ids.filtered(
            lambda l: l.account_id == self.account_stock_valuation
        )
        variation_aml = closing_move.line_ids.filtered(
            lambda l: l.account_id == self.account_stock_variation
        )
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {"account_id": self.account_stock_valuation.id, "debit": 400, "credit": 0},
                {"account_id": self.account_stock_variation.id, "debit": 0, "credit": 400},
            ],
        )

        # ---------------------------------------------------------------------
        # Ending
        # ---------------------------------------------------------------------
        self.assertEqual(product.qty_available, 10)
        self.assertEqual(product.total_value, 250)
        self.assertEqual(sum(self._get_stock_valuation_move_lines().mapped('balance')), 250)
        self.assertEqual(sum(self._get_stock_variation_move_lines().mapped('balance')), -250)
        self.assertEqual(sum(self._get_expense_move_lines().mapped('balance')), 0)

    def test_fifo_negative_2(self):
        """ Receives 10 units, send 10 units, then send more: the extra quantity should be valued
        at the last fifo price, running the vacuum should not do anything.
        """
        product = self.product_fifo

        # ---------------------------------------------------------------------
        # Receive 10@10
        # ---------------------------------------------------------------------
        move1 = self._make_in_move(product, 10, 10)

        # stock values for move1
        self.assertEqual(move1.value, 100.0)
        self.assertEqual(move1.remaining_qty, 10.0)

        # ---------------------------------------------------------------------
        # Send 10
        # ---------------------------------------------------------------------
        move2 = self._make_out_move(product, 10, 10)

        # stock values for move2
        self.assertEqual(move2.value, 100.0)
        self.assertEqual(move1.remaining_qty, 0.0)

        with self.assertRaises(UserError):
            self._close()

        # ---------------------------------------------------------------------
        # Send 21
        # ---------------------------------------------------------------------
        move3 = self._make_out_move(product, 21)

        # stock values for move3
        self.assertEqual(move3.value, 210.0)

        # account values for move3
        closing_move = self._close()
        valuation_aml = closing_move.line_ids.filtered(
            lambda l: l.account_id == self.account_stock_valuation
        )
        variation_aml = closing_move.line_ids.filtered(
            lambda l: l.account_id == self.account_stock_variation
        )
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {"account_id": self.account_stock_valuation.id, "debit": 0, "credit": 210},
                {"account_id": self.account_stock_variation.id, "debit": 210, "credit": 0},
            ],
        )

        # ---------------------------------------------------------------------
        # Ending
        # ---------------------------------------------------------------------
        self.assertEqual(product.qty_available, -21)
        self.assertEqual(product.total_value, -210)
        self.assertEqual(sum(self._get_stock_valuation_move_lines().mapped('balance')), -210)

    def test_fifo_add_move_in_done_picking_1(self):
        """ The flow is:

        product2 std price = 20
        IN01 10@10 product
        IN01 10@20 product2
        IN01 correction 10@20 -> 11@20 (product2)
        DO01 11 product2
        DO02 1 product2
        DO02 correction 1 -> 2 (negative stock)
        IN03 2@30 product2
        vacuum
        """
        product = self.product_fifo
        product2 = self.product_fifo.copy()

        # ---------------------------------------------------------------------
        # Receive 10@10
        # ---------------------------------------------------------------------
        move1 = self._make_in_move(product, 10, 10, create_picking=True)
        receipt = move1.picking_id

        # stock values for move1
        self.assertEqual(move1.value, 100.0)
        self.assertEqual(move1.remaining_qty, 10.0)

        # ---------------------------------------------------------------------
        # Add a stock move, receive 10@20 of another product
        # ---------------------------------------------------------------------
        product2.standard_price = 20
        move2 = self.env['stock.move'].create({
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product2.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10.0,
            'value_manual': 200.0,
            'move_line_ids': [(0, 0, {
                'product_id': product2.id,
                'location_id': self.supplier_location.id,
                'location_dest_id': self.stock_location.id,
                'product_uom_id': self.uom.id,
                'quantity': 10.0,
            })]
        })
        # Move is automatically set to Done as it is linked to a Done picking
        self.assertEqual(move2.state, 'done')
        self.assertEqual(move2.value, 200.0)
        self.assertEqual(move2.remaining_qty, 10.0)
        self.assertEqual(product2.standard_price, 20.0)

        self.assertEqual(product.qty_available, 10)
        self.assertEqual(product.total_value, 100)
        self.assertEqual(product2.qty_available, 10)
        self.assertEqual(product2.total_value, 200)

        closing_move = self.env['account.move'].browse(move2.company_id.action_close_stock_valuation()['res_id'])
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {'account_id': self.account_stock_valuation.id, 'debit': 300, 'credit': 0},
                {'account_id': self.account_stock_variation.id, 'debit': 0, 'credit': 300},
            ]
        )

        # ---------------------------------------------------------------------
        # Edit the previous stock move, receive 11
        # ---------------------------------------------------------------------
        self._set_quantity(move2, 11)

        self.assertEqual(move2.value, 220.0)  # after correction, the move should be valued at 11@20
        self.assertEqual(move2.quantity, 11.0)
        product2._invalidate_cache()
        product2.standard_price = 20.0

        closing_move = self.env['account.move'].browse(move2.company_id.action_close_stock_valuation()['res_id'])
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {'account_id': self.account_stock_valuation.id, 'debit': 320, 'credit': 0},
                {'account_id': self.account_stock_variation.id, 'debit': 0, 'credit': 320},
            ]
        )

        # ---------------------------------------------------------------------
        # Send 11 product 2
        # ---------------------------------------------------------------------
        move3 = self._make_out_move(product2, 11, create_picking=True)

        self.assertEqual(move3.value, 220.0)
        self.assertEqual(move3.remaining_qty, 0.0)
        self.assertEqual(product2.standard_price, 20.0)
        self.assertEqual(product2.qty_available, 0)
        product2._invalidate_cache()
        product2.standard_price = 20.0

        closing_move = self.env['account.move'].browse(move2.company_id.action_close_stock_valuation()['res_id'])
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {'account_id': self.account_stock_valuation.id, 'debit': 100, 'credit': 0},
                {'account_id': self.account_stock_variation.id, 'debit': 0, 'credit': 100},
            ]
        )

    def test_fifo_add_moveline_in_done_move_1(self):
        product = self.product_fifo

        # ---------------------------------------------------------------------
        # Receive 10@10
        # ---------------------------------------------------------------------
        move1 = self._make_in_move(product, 10, 10)

        # stock values for move1
        self.assertEqual(move1.value, 100.0)
        self.assertEqual(move1.remaining_qty, 10.0)

        # ---------------------------------------------------------------------
        # Add a new move line to receive 10 more
        # ---------------------------------------------------------------------
        self.assertEqual(len(move1.move_line_ids), 1)
        self._set_quantity(move1, 20)
        self.assertEqual(move1.value, 200.0)
        self.assertEqual(move1.remaining_qty, 20.0)
        self.assertEqual(len(move1.move_line_ids), 2)

        self.assertEqual(product.qty_available, 20)
        self.assertEqual(product.total_value, 200)

        closing_move = self.env['account.move'].browse(move1.company_id.action_close_stock_valuation()['res_id'])
        credit_line = closing_move.line_ids.filtered(lambda l: l.credit > 0)
        self.assertEqual(len(credit_line), 1)
        self.assertEqual(credit_line.debit, 0.0)
        self.assertEqual(credit_line.credit, 200.0)

        debit_line = closing_move.line_ids.filtered(lambda l: l.debit > 0)
        self.assertEqual(len(debit_line), 1)
        self.assertEqual(debit_line.debit, 200.0)
        self.assertEqual(debit_line.credit, 0.0)

    def test_fifo_edit_done_move1(self):
        """ Increase OUT done move while quantities are available.
        """
        product = self.product_fifo

        # ---------------------------------------------------------------------
        # Receive 10@10
        # ---------------------------------------------------------------------
        move1 = self._make_in_move(product, 10, 10)

        # stock values for move1
        self.assertEqual(move1.value, 100.0)
        self.assertEqual(move1.remaining_qty, 10.0)
        self.assertAlmostEqual(product.qty_available, 10.0)
        self.assertEqual(product.total_value, 100)

        closing_move = self._close()
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {'account_id': self.account_stock_valuation.id, 'debit': 100, 'credit': 0},
                {'account_id': self.account_stock_variation.id, 'debit': 0, 'credit': 100},
            ]
        )

        # ---------------------------------------------------------------------
        # Receive 10@12
        # ---------------------------------------------------------------------
        move2 = self._make_in_move(product, 10, 12)

        # stock values for move2
        self.assertEqual(move2.value, 120.0)
        self.assertEqual(move2.remaining_qty, 10.0)
        self.assertEqual(move2._get_price_unit(), 12.0)
        self.assertAlmostEqual(product.qty_available, 20.0)
        self.assertAlmostEqual(product.qty_available, 20.0)
        self.assertEqual(product.total_value, 220)

        closing_move = self._close()
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {"account_id": self.account_stock_valuation.id, "debit": 120, "credit": 0},
                {"account_id": self.account_stock_variation.id, "debit": 0, "credit": 120},
            ],
        )

        # ---------------------------------------------------------------------
        # Send 8
        # ---------------------------------------------------------------------
        move3 = self._make_out_move(product, 8)

        # stock values for move3
        self.assertEqual(move3.value, 80.0)
        self.assertEqual(move3.remaining_qty, 0.0)
        self.assertAlmostEqual(product.qty_available, 12.0)
        self.assertAlmostEqual(product.qty_available, 12.0)
        self.assertEqual(product.total_value, 140)
        closing_move = self._close()
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {"account_id": self.account_stock_valuation.id, "debit": 0, "credit": 80},
                {"account_id": self.account_stock_variation.id, "debit": 80, "credit": 0},
            ],
        )

        # ---------------------------------------------------------------------
        # Edit last move, send 14 instead
        # it should use a ration of old value and set the correct value at closing²
        # ---------------------------------------------------------------------
        move3.quantity = 14
        self.assertEqual(move3.product_qty, 8)
        # old value: -80 -(8@10)
        # real value: -148 => -(10@10 + 4@12)
        # estimated value: -140 => -(14@10)
        self.assertEqual(move3.value, 140)

        self.assertEqual(product.total_value, 72)
        closing_move = self._close()
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        # The closing is correct despite an incorrect out move value
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {"account_id": self.account_stock_valuation.id, "debit": 0, "credit": 68},
                {"account_id": self.account_stock_variation.id, "debit": 68, "credit": 0},
            ],
        )

        # ---------------------------------------------------------------------
        # Ending
        # ---------------------------------------------------------------------
        self.assertEqual(product.qty_available, 6)
        self.assertAlmostEqual(product.qty_available, 6.0)
        self.assertEqual(product.total_value, 72)
        self.assertEqual(sum(self._get_stock_valuation_move_lines().mapped('balance')), 72)

    def test_fifo_edit_done_move2(self):
        """ Decrease, then increase OUT done move while quantities are available.
        """
        product = self.product_fifo

        # ---------------------------------------------------------------------
        # Receive 10@10
        # ---------------------------------------------------------------------
        move1 = self._make_in_move(product, 10, 10)

        # stock values for move1
        self.assertEqual(move1.value, 100.0)
        self.assertEqual(move1.remaining_qty, 10.0)

        # ---------------------------------------------------------------------
        # Send 10
        # ---------------------------------------------------------------------
        move2 = self._make_out_move(product, 10)

        # stock values for move2
        self.assertEqual(move2.value, 100.0)
        self.assertEqual(move2.remaining_qty, 0.0)

        # ---------------------------------------------------------------------
        # Actually, send 8 in the last move
        # ---------------------------------------------------------------------
        move2.quantity = 8

        self.assertEqual(move2.value, 80.0)  # the move actually sent 8@10

        self.assertEqual(product.qty_available, 2)

        # ---------------------------------------------------------------------
        # Actually, send 10 in the last move
        # ---------------------------------------------------------------------
        move2.quantity = 10

        self.assertEqual(move2.value, 100.0)  # the move actually sent 10@10
        self.assertEqual(product.qty_available, 0)
        self.assertEqual(product.total_value, 0)

    def test_fifo_standard_price_upate_1(self):
        product = self.product_fifo
        self._make_in_move(product, 3, unit_cost=17)
        self._make_in_move(product, 1, unit_cost=23)
        self.assertEqual(product.standard_price, 18.5)
        self._make_out_move(product, 3)
        self.assertEqual(product.standard_price, 23)

    def test_fifo_standard_price_upate_2(self):
        product = self.product_fifo
        self._make_in_move(product, 5, unit_cost=17)
        self._make_in_move(product, 1, unit_cost=23)
        self.assertEqual(product.standard_price, 18)
        self._make_out_move(product, 4)
        self.assertEqual(product.standard_price, 20)

    def test_fifo_standard_price_upate_3(self):
        """Standard price must be set on move in if no product and if first move."""
        product = self.product_fifo
        self._make_in_move(product, 5, unit_cost=17)
        self._make_in_move(product, 1, unit_cost=23)
        self.assertEqual(product.standard_price, 18)
        self._make_out_move(product, 4)
        self.assertEqual(product.standard_price, 20)
        self._make_out_move(product, 1)
        self.assertEqual(product.standard_price, 23)
        self._make_out_move(product, 1)
        self.assertEqual(product.standard_price, 23)
        self._make_in_move(product, 1, unit_cost=77)
        self.assertEqual(product.standard_price, 77)

    def test_post_multiple_stock_valuation_closings_in_past(self):
        """
        Ensure multiple stock valuation closings with different accounting dates in the past
        can be posted.

        Example scenario:
        - Move 1: Accounting date = today - 4 days
        - Move 2: Accounting date = today - 2 days
        - First closing: at_date = today - 3 days
        - Second closing: at_date = today - 1 day
        Both closings should post successfully and calculate the correct valuation amounts.
        """
        self.env = self.env['base'].with_context(
            tracking_disable=False,
            mail_create_nolog=False,
            mail_notrack=False,
        ).env

        product = self.product_fifo
        today = Datetime.now()
        with freeze_time(today - timedelta(days=4)):
            move = self._make_in_move(product, 1, 10, create_picking=True, owner=self.env.company.partner_id)
        with freeze_time(today - timedelta(days=2)):
            move_2 = self._make_in_move(product, 1, 10, create_picking=True, owner=self.env.company.partner_id)

        closing_move = self.env['account.move'].browse(move.company_id.action_close_stock_valuation(at_date=Date.to_date(today - timedelta(days=3)))['res_id'])
        self.env.cr.flush()
        closing_move._post()
        self.env.cr.flush()
        closing_move_2 = self.env['account.move'].browse(move_2.company_id.action_close_stock_valuation(at_date=Date.to_date(today - timedelta(days=1)))['res_id'])
        closing_move_2._post()

        self.assertEqual(move.value, 10)
        self.assertEqual(closing_move.amount_total, 10)
        self.assertEqual(move_2.value, 10)
        self.assertEqual(closing_move_2.amount_total, 10)

    def test_create_done_move(self):
        """Stock Move created directly in Done state must impact de valuation."""
        product = self.product_avco
        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 8.0,
            'price_unit': 1,
            'state': 'done',
            'move_line_ids': [(0, 0, {
                'product_id': product.id,
                'location_id': self.supplier_location.id,
                'location_dest_id': self.stock_location.id,
                'product_uom_id': self.uom.id,
                'quantity': 8.0,
                'state': 'done',
            })]
        })
        move1.value_manual = 8.0
        self.assertEqual(product.qty_available, 8.0)
        self.assertEqual(product.total_value, 8.0)
        move1.date = Date.today() - timedelta(days=7)
        # Just to retrigger the total_value computation without influenting it
        future_date = Date.today() + timedelta(days=1)
        self.assertEqual(product.with_context(to_date=future_date).total_value, 8.0)

    def test_average_perpetual_1(self):
        # http://accountingexplained.com/financial/inventories/avco-method
        product = self.product_avco

        # Beginning Inventory: 60 units @ 15.00 per unit
        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 60.0,
            'price_unit': 15,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.move_line_ids.quantity = 60.0
        move1.picked = True
        move1._action_done()
        move1.value_manual = 900

        self.assertEqual(move1.value, 900.0)

        # Purchase 140 units @ 15.50 per unit
        move2 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 140.0,
            'price_unit': 15.50,
        })
        move2._action_confirm()
        move2._action_assign()
        move2.move_line_ids.quantity = 140.0
        move2.picked = True
        move2._action_done()
        move2.value_manual = 2170

        self.assertEqual(move2.value, 2170.0)

        # Sale 190 units @ 15.35 per unit
        move3 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 190.0,
        })
        move3._action_confirm()
        move3._action_assign()
        move3.move_line_ids.quantity = 190.0
        move3.picked = True
        move3._action_done()

        self.assertEqual(move3.value, 2916.5)

        # Purchase 70 units @ $16.00 per unit
        move4 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 70.0,
            'price_unit': 16.00,
        })
        move4._action_confirm()
        move4._action_assign()
        move4.move_line_ids.quantity = 70.0
        move4.picked = True
        move4._action_done()
        move4.value_manual = 1120

        self.assertEqual(move4.value, 1120.0)

        # Sale 30 units @ $19.50 per unit
        move5 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 30.0,
        })
        move5._action_confirm()
        move5._action_assign()
        move5.move_line_ids.quantity = 30.0
        move5.picked = True
        move5._action_done()

        self.assertEqual(move5.value, 477.56)

        # Receives 10 units but assign them to an owner, the valuation should not be impacted.
        move6 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10.0,
            'price_unit': 99,
        })
        move6._action_confirm()
        move6._action_assign()
        move6.move_line_ids.owner_id = self.owner.id
        move6.move_line_ids.quantity = 10.0
        move6.picked = True
        move6._action_done()
        move6.value_manual = 990

        self.assertEqual(move6.value, 0)

        # Sale 50 units @ $19.50 per unit (no stock anymore)
        move7 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 50.0,
        })
        move7._action_confirm()
        move7._action_assign()
        move7.move_line_ids.quantity = 50.0
        move7.picked = True
        move7._action_done()

        self.assertEqual(move7.value, 795.94)
        self.assertAlmostEqual(product.qty_available, 10)
        self.assertAlmostEqual(product.total_value, 0.0)

    def test_average_perpetual_2(self):
        product = self.product_avco
        self._make_in_move(product, 10, 10)
        self.assertEqual(product.standard_price, 10)

        move2 = self._make_in_move(product, 10, 15)
        self.assertEqual(product.standard_price, 12.5)

        self._make_out_move(product, 15)
        self.assertEqual(product.standard_price, 12.5)

        self._make_out_move(product, 10)
        # note: 5 units were sent estimated at 12.5 (negative stock)
        self.assertEqual(product.standard_price, 12.5)
        self.assertEqual(product.qty_available, -5)
        self.assertEqual(product.total_value, -62.5)

        self._set_quantity(move2, 20)

        self.assertEqual(product.qty_available, 5)
        self.assertEqual(product.total_value, 66.67)
        self.assertAlmostEqual(product.standard_price, 13.3333333)

    def test_average_perpetual_3(self):
        product = self.product_avco

        self._make_in_move(product, 10, 10)

        self.assertEqual(product.qty_available, 10.0)
        self.assertEqual(product.total_value, 100.0)

        move2 = self._make_in_move(product, 10, 15)

        self.assertEqual(product.qty_available, 20.0)
        self.assertEqual(product.total_value, 250.0)
        self._make_out_move(product, 15)

        self.assertEqual(product.qty_available, 5.0)
        self.assertEqual(product.total_value, 62.5)

        self._make_out_move(product, 10)

        self.assertEqual(product.qty_available, -5.0)
        self.assertEqual(product.total_value, -62.5)

        move2.move_line_ids.quantity = 0
        self.assertEqual(product.qty_available, -15.0)

    def test_average_perpetual_4(self):
        """receive 1@10, receive 1@5 insteadof 3@5"""
        product = self.product_avco

        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 1.0,
            'price_unit': 10,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.move_line_ids.quantity = 1.0
        move1.picked = True
        move1._action_done()
        move1.value_manual = 10.0

        move2 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 3.0,
            'price_unit': 5,
        })
        move2._action_confirm()
        move2._action_assign()
        move2.move_line_ids.quantity = 1.0
        move2.picked = True
        move2._action_done()
        move2.value_manual = 5.0

        self.assertAlmostEqual(product.qty_available, 2.0)
        self.assertAlmostEqual(product.standard_price, 7.5)

    def test_average_perpetual_5(self):
        ''' Set owner on incoming move => no valuation '''
        product = self.product_avco

        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 1.0,
            'price_unit': 10,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.move_line_ids.quantity = 1.0
        move1.move_line_ids.owner_id = self.owner.id
        move1.picked = True
        move1._action_done()
        move1.value_manual = 10.0

        self.assertAlmostEqual(move1.remaining_qty, 0.0)
        self.assertAlmostEqual(product.qty_available, 1.0)
        self.assertAlmostEqual(product.total_value, 0.0)

    def test_average_perpetual_6(self):
        """ Batch validation of moves """
        product = self.product_avco

        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 1.0,
            'price_unit': 10,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.move_line_ids.quantity = 1.0
        move1.picked = True

        move2 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 1.0,
            'price_unit': 5,
        })
        move2._action_confirm()
        move2._action_assign()
        move2.move_line_ids.quantity = 1.0
        move2.picked = True

        # Receive both at the same time
        (move1 | move2)._action_done()
        move1.value_manual = 10.0
        move2.value_manual = 5.0

        self.assertAlmostEqual(product.standard_price, 7.5)
        self.assertEqual(product.qty_available, 2)
        self.assertEqual(product.total_value, 15)

    def test_average_perpetual_7(self):
        """ Test edit in the past. Receive 5@10, receive 10@20, edit the first move to receive
        15 instead.
        """
        product = self.product_avco

        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 5,
            'price_unit': 10,
        })
        move1._action_confirm()
        move1.quantity = 5
        move1.picked = True
        move1._action_done()
        move1.value_manual = 50.0

        self.assertAlmostEqual(product.standard_price, 10)
        self.assertAlmostEqual(move1.value, 50)
        self.assertAlmostEqual(product.qty_available, 5)
        self.assertAlmostEqual(product.total_value, 50)
        product._invalidate_cache()

        move2 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10,
            'price_unit': 20,
        })
        move2._action_confirm()
        move2.quantity = 10
        move2.picked = True
        move2._action_done()
        move2.value_manual = 200.0

        self.assertAlmostEqual(product.standard_price, 16.66666667)
        self.assertAlmostEqual(move2.value, 200)
        self.assertAlmostEqual(product.qty_available, 15)
        self.assertAlmostEqual(product.total_value, 250)
        product._invalidate_cache()

        self._set_quantity(move1, 15)

        self.assertAlmostEqual(product.standard_price, 14.0)
        self.assertAlmostEqual(product.qty_available, 25)
        self.assertAlmostEqual(product.total_value, 350)

    def test_average_perpetual_8(self):
        """ Receive 1@10, then dropship 1@20, finally return the dropship. Dropship should not
            impact the price.
        """
        product = self.product_avco

        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 1,
            'price_unit': 10,
        })
        move1._action_confirm()
        move1.quantity = 1
        move1.picked = True
        move1._action_done()
        move1.value_manual = 10.0

        self.assertAlmostEqual(product.standard_price, 10)

        move2 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 1,
            'price_unit': 20,
        })
        move2._action_confirm()
        move2.quantity = 1
        move2.picked = True
        move2._action_done()

        self.assertAlmostEqual(product.standard_price, 10.0)

        move3 = self.env['stock.move'].create({
            'location_id': self.customer_location.id,
            'location_dest_id': self.supplier_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 1,
            'price_unit': 20,
        })
        move3._action_confirm()
        move3.quantity = 1
        move3.picked = True
        move3._action_done()

        self.assertAlmostEqual(product.standard_price, 10.0)

    def test_average_perpetual_9(self):
        """ When a product has an available quantity of -5, edit an incoming shipment and increase
        the received quantity by 5 units.
        """
        product = self.product_avco
        # receive 10
        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10,
            'price_unit': 10,
        })
        move1._action_confirm()
        move1.picked = True
        move1._action_done()
        move1.value_manual = 100.0

        # deliver 15
        move2 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 15.0,
        })
        move2._action_confirm()
        move2._action_assign()
        move2.move_line_ids.quantity = 15.0
        move2.picked = True
        move2._action_done()

        # increase the receipt to 15
        move1.move_line_ids.quantity = 15

    def test_average_stock_user(self):
        """ deliver an average product as a stock user. """
        product = self.product_avco
        # receive 10
        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10,
            'price_unit': 10,
        })
        move1._action_confirm()
        move1.picked = True
        move1._action_done()

        # sell 15
        move2 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 15.0,
        })
        move2._action_confirm()
        move2._action_assign()
        move2.move_line_ids.quantity = 15.0
        move2.picked = True
        move2.with_user(self.inventory_user)._action_done()

    def test_average_negative_1(self):
        """ Test edit in the past. Receive 10, send 20, edit the second move to only send 10."""
        product = self.product_avco_auto

        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10.0,
            'price_unit': 10,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.move_line_ids.quantity = 10.0
        move1.picked = True
        move1._action_done()
        move1.value_manual = 100.0

        self._create_bill(product, 10, 10)

        move2 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 20.0,
        })
        move2._action_confirm()
        move2._action_assign()
        move2.move_line_ids.quantity = 20.0
        move2.picked = True
        move2._action_done()

        self._create_invoice(product, 20, 10)
        valuation_aml = self._get_stock_valuation_move_lines()
        move2_valuation_aml = valuation_aml[-1]
        self.assertEqual(len(valuation_aml), 2)
        self.assertEqual(move2_valuation_aml.debit, 0)
        self.assertEqual(move2_valuation_aml.credit, 200)

        self._set_quantity(move2, 10.0)
        self._create_bill(product, 10, 10)

        valuation_aml = self._get_stock_valuation_move_lines()
        move2_valuation_aml = valuation_aml[-1]
        self.assertEqual(len(valuation_aml), 3)
        self.assertEqual(move2_valuation_aml.debit, 100)
        self.assertEqual(move2_valuation_aml.credit, 0)

        self._set_quantity(move2, 11.0)
        self._create_invoice(product, 1, 10)

        valuation_aml = self._get_stock_valuation_move_lines()
        move2_valuation_aml = valuation_aml[-1]
        self.assertEqual(len(valuation_aml), 4)
        self.assertEqual(move2_valuation_aml.debit, 0)
        self.assertEqual(move2_valuation_aml.credit, 10)

    def test_average_negative_2(self):
        """ Send goods that you don't have in stock and never received any unit.
        """
        product = self.product_avco

        # set a standard price
        product.standard_price = 99

        # send 10 units that we do not have
        self.assertEqual(self.env['stock.quant']._get_available_quantity(product, self.stock_location), 0)
        move1 = self._make_out_move(product, 10, force_assign=True)
        self.assertEqual(move1.value, 990)
        self.assertEqual(product.qty_available, -10)
        self.assertEqual(product.total_value, -990.0)

    def test_average_negative_3(self):
        """ Send goods that you don't have in stock but received and send some units before.
        """
        product = self.product_avco_auto

        # set a standard price
        with freeze_time(Datetime.now() - timedelta(days=10)):
            product.standard_price = 99

        # Receives 10 products at 10
        move1 = self._make_in_move(product, 10, 10)

        self.assertEqual(move1.value, 100)
        self.assertEqual(product.qty_available, 10)
        self.assertEqual(product.total_value, 100)

        # send 10 products
        move2 = self._make_out_move(product, 10)

        self.assertEqual(move2.value, 100.0)
        self.assertEqual(move2.remaining_qty, 0.0)  # unused in average move
        product._invalidate_cache()

        # send 10 products again
        move3 = self._make_out_move(product, 10)
        move3._action_done()

        self.assertEqual(move3.value, 100.0)

    def test_average_negative_4(self):
        product = self.product_avco

        # set a standard price
        product.standard_price = 99

        # Receives 10 produts at 10
        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10.0,
            'price_unit': 10,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.move_line_ids.quantity = 10.0
        move1.picked = True
        move1._action_done()
        move1.value_manual = 100.0

        self.assertEqual(move1.value, 100.0)

    def test_average_negative_5(self):
        product = self.product_avco

        # in 10 @ 10
        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10.0,
            'price_unit': 10,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.move_line_ids.quantity = 10.0
        move1.picked = True
        move1._action_done()
        move1.value_manual = 100.0

        self.assertEqual(move1.value, 100.0)
        self.assertEqual(product.standard_price, 10)

        # in 10 @ 20
        move2 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10.0,
            'price_unit': 20,
        })
        move2._action_confirm()
        move2._action_assign()
        move2.move_line_ids.quantity = 10.0
        move2.picked = True
        move2._action_done()
        move2.value_manual = 200.0

        self.assertEqual(move2.value, 200.0)
        self.assertEqual(product.standard_price, 15)

        # send 5
        move3 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 5.0,
        })
        move3._action_confirm()
        move3.quantity = 5.0
        move3.picked = True
        move3._action_done()

        self.assertEqual(move3.value, 75.0)
        self.assertEqual(product.standard_price, 15)

        # send 30
        move4 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 30.0,
        })
        move4._action_confirm()
        move4.quantity = 30.0
        move4.picked = True
        move4._action_done()

        self.assertEqual(move4.value, 450.0)
        self.assertEqual(product.standard_price, 15)

        # in 20 @ 20
        move5 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 20.0,
            'price_unit': 20,
        })
        move5._action_confirm()
        move5._action_assign()
        move5.move_line_ids.quantity = 20.0
        move5.picked = True
        move5._action_done()
        move5.value_manual = 400.0
        self.assertEqual(move5.value, 400.0)

        # Move 4 is now fixed, it initially sent 30@15 but the 5 last units were negative and estimated
        # at 15 (1125). The new receipt made these 5 units sent at 20 (1500), so a 450 value is added
        # to move4.
        self.assertEqual(move4.value, 450)

        # So we have 5@20 in stock.
        self.assertEqual(product.qty_available, 5)
        self.assertEqual(product.total_value, 100)
        self.assertEqual(product.standard_price, 20)

        # send 5 products to empty the inventory, the average price should not go to 0
        move6 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 5.0,
        })
        move6._action_confirm()
        move6.quantity = 5.0
        move6.picked = True
        move6._action_done()

        self.assertEqual(move6.value, 100.0)
        self.assertEqual(product.standard_price, 20)

        # in 10 @ 10, the new average price should be 10
        move7 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10.0,
            'price_unit': 10,
        })
        move7._action_confirm()
        move7._action_assign()
        move7.move_line_ids.quantity = 10.0
        move7.picked = True
        move7._action_done()
        move7.value_manual = 100.0

        self.assertEqual(move7.value, 100.0)
        self.assertEqual(product.standard_price, 10)

    def test_average_automated_with_cost_change(self):
        """ Test of the handling of a cost change with a negative stock quantity with FIFO+AVCO costing method"""
        product = self.product_avco
        product.categ_id.property_valuation = 'real_time'

        # Step 1: Sell (and confirm) 10 units we don't have @ 100
        product.standard_price = 100
        move1 = self._make_out_move(product, 10, force_assign=True)

        self.assertAlmostEqual(product.qty_available, -10.0)
        self.assertEqual(move1.value, 1000.0)
        self.assertAlmostEqual(product.total_value, -1000.0)

        # Step2: Change product cost from 100 to 10 -> Nothing should appear in inventory
        # valuation as the quantity is negative
        product.standard_price = 10
        self.assertEqual(product.total_value, -100.0)

        # Step 3: Make an inventory adjustment to set to total counted value at 0 -> Inventory
        # valuation should be at 0 with a compensation layer at 900 (1000 - 100)
        inventory_location = product.property_stock_inventory
        inventory_location.company_id = self.env.company.id

        move2 = self.env['stock.move'].create({
            'location_id': inventory_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10.0,
        })
        move2._action_confirm()
        move2._action_assign()
        move2.move_line_ids.quantity = 10.0
        move2.picked = True
        move2._action_done()

        # Check if the move adjustment has correctly been done
        self.assertAlmostEqual(product.qty_available, 0.0)
        self.assertAlmostEqual(move2.value, 100.0)

        # Check if the compensation layer is as expected, with final inventory value being 0
        self.assertAlmostEqual(product.total_value, 0.0)

    def test_average_manual_1(self):
        ''' Set owner on incoming move => no valuation '''
        product = self.product_avco

        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 1.0,
            'price_unit': 10,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.move_line_ids.quantity = 1.0
        move1.move_line_ids.owner_id = self.owner.id
        move1.picked = True
        move1._action_done()

        self.assertAlmostEqual(move1.remaining_qty, 0.0)
        self.assertAlmostEqual(product.qty_available, 1.0)
        self.assertAlmostEqual(product.total_value, 0.0)

    def test_standard_perpetual_1(self):
        ''' Set owner on incoming move => no valuation '''
        product = self.product_standard_auto

        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 1.0,
            'price_unit': 10,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.move_line_ids.quantity = 1.0
        move1.move_line_ids.owner_id = self.owner.id
        move1.picked = True
        move1._action_done()

        self.assertAlmostEqual(move1.remaining_qty, 0.0)
        self.assertAlmostEqual(product.qty_available, 1.0)
        self.assertAlmostEqual(product.total_value, 0.0)

    def test_standard_manual_1(self):
        ''' Set owner on incoming move => no valuation '''
        product = self.product_standard

        move1 = self._make_in_move(product, 1, 10, owner_id=self.owner.id)

        self.assertAlmostEqual(move1.remaining_qty, 0.0)
        self.assertAlmostEqual(product.qty_available, 1.0)
        self.assertAlmostEqual(product.total_value, 0.0)

    def test_standard_manual_2(self):
        """Validate a receipt as a regular stock user."""
        product = self.product_standard

        product.standard_price = 10.0

        move1 = self.env['stock.move'].with_user(self.inventory_user).create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10.0,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.move_line_ids.quantity = 10.0
        move1.picked = True
        move1._action_done()

    def test_standard_perpetual_2(self):
        """Validate a receipt as a regular stock user."""
        product = self.product_standard
        product.categ_id.property_valuation = 'real_time'

        product.standard_price = 10.0

        move1 = self.env['stock.move'].with_user(self.inventory_user).create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10.0,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.move_line_ids.quantity = 10.0
        move1.picked = True
        move1._action_done()

    def test_change_cost_method_1(self):
        """ Change the cost method from FIFO to AVCO.
        """
        # ---------------------------------------------------------------------
        # Use FIFO, make some operations
        # ---------------------------------------------------------------------
        product = self.product_fifo

        # receive 10@10
        self._make_in_move(product, 10, 10)

        # receive 10@15
        self._make_in_move(product, 10, 15)

        # sell 1
        self._make_out_move(product, 1)

        self.assertAlmostEqual(product.qty_available, 19)
        self.assertEqual(product.total_value, 240)

        # ---------------------------------------------------------------------
        # Change the production valuation to AVCO
        # ---------------------------------------------------------------------
        self.category_fifo.property_cost_method = 'average'

        # valuation should stay to ~240
        self.assertAlmostEqual(product.qty_available, 19)
        self.assertAlmostEqual(product.total_value, 237.5)

        self.assertEqual(product.standard_price, 12.5)

    def test_change_cost_method_2(self):
        """ Change the cost method from FIFO to standard.
        """
        # ---------------------------------------------------------------------
        # Use FIFO, make some operations
        # ---------------------------------------------------------------------
        product = self.product_fifo

        # receive 10@10
        self._make_in_move(product, 10, 10)

        # receive 10@15
        self._make_in_move(product, 10, 15)

        # sell 1
        self._make_out_move(product, 1)

        self.assertAlmostEqual(product.qty_available, 19)
        self.assertEqual(product.total_value, 240)

        # ---------------------------------------------------------------------
        # Change the production valuation to Standard
        # ---------------------------------------------------------------------
        product.categ_id = self.category_standard

        # valuation should stay to ~240
        self.assertAlmostEqual(product.total_value, 240, delta=0.04)
        self.assertAlmostEqual(product.qty_available, 19)

        self.assertAlmostEqual(product.standard_price, 12.6315789)

    def test_fifo_total_value_at_date(self):
        """ Ensure that a move with a location not valued but having a
        stock.move.line in a valued location will compute the same way
        the valuation today and at date
        """
        product = self.product_fifo

        location_not_valued = self.env['stock.location'].create({
            'name': 'not valued', 'usage': 'internal', 'company_id': False,
        })
        location_valued = self.env['stock.location'].create({
            'name': 'valued', 'usage': 'internal', 'company_id': self.company.id,
        })

        with freeze_time('2024-01-01 10:00:00'):
            self._make_in_move(product, 10, 10)
        before_transfer = Datetime.to_string(Datetime.from_string('2024-01-01 10:00:00') + timedelta(minutes=30))

        with freeze_time('2024-01-01 11:00:00'):
            transfer = self.env['stock.move'].create({
                'product_id': product.id,
                'product_uom_qty': 1,
                'product_uom': self.uom.id,
                'location_id': location_not_valued.id,
                'location_dest_id': self.stock_location.id,
                'company_id': self.company.id,
            })
            transfer._action_confirm()
            transfer.move_line_ids.unlink()
            transfer.move_line_ids = [Command.create({
                'product_id': product.id,
                'product_uom_id': self.uom.id,
                'quantity': 1,
                'location_id': location_valued.id,
                'location_dest_id': self.stock_location.id,
            })]
            transfer.picked = True
            transfer._action_done()

        self.assertFalse(transfer.is_in)
        self.assertFalse(transfer.is_out)

        self.assertEqual(product.total_value, 100.0)
        self.assertEqual(product.with_context(to_date=before_transfer).total_value, 100.0)

    def test_fifo_sublocation_valuation_1(self):
        """ Set the main stock as a view location. Receive 2 units of a
        product, put 1 unit in an internal sublocation and the second
        one in a scrap sublocation. Only a single unit, the one in the
        internal sublocation, should be valued. Then, send these two
        quants to a customer, only the one in the internal location
        should be valued.
        """
        product = self.product_fifo
        product.standard_price = 10

        view_location = self.env['stock.location'].create({'name': 'view', 'usage': 'view'})
        subloc1 = self.env['stock.location'].create({
            'name': 'internal',
            'usage': 'internal',
            'location_id': view_location.id,
        })
        # sane settings for a scrap location, company_id doesn't matter
        subloc2 = self.env['stock.location'].create({
            'name': 'scrap',
            'usage': 'inventory',
            'location_id': view_location.id,
        })

        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 2.0,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.write({'move_line_ids': [
            (5, 0, 0),
            (0, None, {
                'product_id': product.id,
                'quantity': 1,
                'location_id': self.supplier_location.id,
                'location_dest_id': subloc1.id,
                'product_uom_id': self.uom.id
            }),
            (0, None, {
                'product_id': product.id,
                'quantity': 1,
                'location_id': self.supplier_location.id,
                'location_dest_id': subloc2.id,
                'product_uom_id': self.uom.id
            }),
        ]})
        move1.picked = True
        move1._action_done()
        self.assertEqual(move1.value, 10)
        self.assertEqual(move1.remaining_qty, 1)
        self.assertAlmostEqual(product._with_valuation_context().qty_available, 1.0)
        self.assertEqual(product.total_value, 10)

        move2 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 2.0,
        })
        move2._action_confirm()
        move2._action_assign()

        move2.write({'move_line_ids': [
            (5, 0, 0),
            (0, None, {
                'product_id': product.id,
                'quantity': 1,
                'location_id': subloc1.id,
                'location_dest_id': self.supplier_location.id,
                'product_uom_id': self.uom.id
            }),
            (0, None, {
                'product_id': product.id,
                'quantity': 1,
                'location_id': subloc2.id,
                'location_dest_id': self.supplier_location.id,
                'product_uom_id': self.uom.id
            }),
        ]})
        move2.picked = True
        move2._action_done()
        self.assertEqual(move2.value, 10)
        self.assertEqual(move1.remaining_qty, 0)
        self.assertAlmostEqual(product.qty_available, 0.0)
        self.assertEqual(product.total_value, 0)

    def test_move_in_or_out(self):
        """ Test a few combination of move and their move lines and
        check their valuation. A valued move should be IN or OUT.
        Creating a move that is IN and OUT should be forbidden.
        """
        # an internal move should be considered as OUT if any of its move line
        # is moved in a scrap location
        product = self.product_standard
        scrap = self.env['stock.location'].create({
            'name': 'scrap',
            'usage': 'inventory',
            'location_id': self.stock_location.id,
        })

        move1 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 2.0,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.write({'move_line_ids': [
            (0, None, {
                'product_id': product.id,
                'quantity': 1,
                'location_id': self.stock_location.id,
                'location_dest_id': self.stock_location.id,
                'product_uom_id': self.uom.id
            }),
            (0, None, {
                'product_id': product.id,
                'quantity': 1,
                'location_id': self.stock_location.id,
                'location_dest_id': scrap.id,
                'product_uom_id': self.uom.id
            }),
        ]})
        move1.picked = True
        self.assertEqual(move1._is_out(), True)

        # a move should be considered as invalid if some of its move lines are
        # entering the company and some are leaving
        customer1 = self.env['stock.location'].create({
            'name': 'customer',
            'usage': 'customer',
            'location_id': self.stock_location.id,
        })
        supplier1 = self.env['stock.location'].create({
            'name': 'supplier',
            'usage': 'supplier',
            'location_id': self.stock_location.id,
        })
        move2 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 2.0,
        })
        move2._action_confirm()
        move2._action_assign()
        move2.write({'move_line_ids': [
            (0, None, {
                'product_id': product.id,
                'quantity': 1,
                'location_id': customer1.id,
                'location_dest_id': self.stock_location.id,
                'product_uom_id': self.uom.id
            }),
            (0, None, {
                'product_id': product.id,
                'quantity': 1,
                'location_id': self.stock_location.id,
                'location_dest_id': customer1.id,
                'product_uom_id': self.uom.id
            }),
        ]})
        move2.picked = True
        self.assertEqual(move2._is_in(), True)
        self.assertEqual(move2._is_out(), True)

    def test_at_date_standard_1(self):
        product = self.product_standard

        now = Datetime.now()
        date1 = now - timedelta(days=8)
        date2 = now - timedelta(days=7)
        date3 = now - timedelta(days=6)
        date4 = now - timedelta(days=5)
        date5 = now - timedelta(days=4)
        date6 = now - timedelta(days=3)
        date7 = now - timedelta(days=2)
        date8 = now - timedelta(days=1)

        # set the standard price to 10
        with freeze_time(date1 - timedelta(hours=1)):
            product.standard_price = 5.0
        with freeze_time(date1):
            product.standard_price = 10.0

        # receive 10
        with freeze_time(date2):
            self._make_in_move(product, 10)

        self.assertEqual(product.qty_available, 10)
        self.assertEqual(product.total_value, 100)

        # receive 20
        with freeze_time(date3):
            self._make_in_move(product, 20)

        self.assertEqual(product.qty_available, 30)
        self.assertEqual(product.total_value, 300)

        # send 15
        with freeze_time(date4):
            self._make_out_move(product, 15)

        self.assertEqual(product.qty_available, 15)
        self.assertEqual(product.total_value, 150)

        # set the standard price to 5
        with freeze_time(date5):
            product.standard_price = 5

        self.assertEqual(product.qty_available, 15)
        self.assertEqual(product.total_value, 75)

        # send 10
        with freeze_time(date6):
            self._make_out_move(product, 10)

        self.assertEqual(product.qty_available, 5)
        self.assertEqual(product.total_value, 25.0)

        # set the standard price to 7.5
        with freeze_time(date7):
            product.standard_price = 7.5

        # receive 90
        with freeze_time(date8):
            self._make_in_move(product, 90)

        self.assertEqual(product.qty_available, 95)
        self.assertEqual(product.total_value, 712.5)

        # Quantity available at date
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date1)).qty_available, 0)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date2)).qty_available, 10)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date3)).qty_available, 30)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date4)).qty_available, 15)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date5)).qty_available, 15)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date6)).qty_available, 5)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date7)).qty_available, 5)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date8)).qty_available, 95)

        # Valuation at date
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date1)).total_value, 0)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date2)).total_value, 100)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date3)).total_value, 300)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date4)).total_value, 150)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date5)).total_value, 75)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date6)).total_value, 25)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date8)).total_value, 712.5)

    def test_at_date_fifo_1(self):
        """ Make some operations at different dates, check that the results of the valuation at
        date wizard are consistent. Afterwards, edit the done quantity of some operations. The
        valuation at date results should take these changes into account.
        """
        product = self.product_fifo

        now = Datetime.now()
        date1 = now - timedelta(days=8)
        date2 = now - timedelta(days=7)
        date3 = now - timedelta(days=6)
        date4 = now - timedelta(days=5)
        date5 = now - timedelta(days=4)
        date6 = now - timedelta(days=3)

        # receive 10@10
        with freeze_time(date1):
            move1 = self._make_in_move(product, 10, 10)

        self.assertEqual(product.qty_available, 10)
        self.assertEqual(product.total_value, 100)

        # receive 10@12
        with freeze_time(date2):
            self._make_in_move(product, 10, 12)

        self.assertAlmostEqual(product.qty_available, 20)
        self.assertEqual(product.total_value, 220)

        # send 15
        with freeze_time(date3):
            self._make_out_move(product, 15)

        self.assertAlmostEqual(product.qty_available, 5.0)
        self.assertEqual(product.total_value, 60)

        # send 20
        with freeze_time(date4):
            self._make_out_move(product, 20)

        self.assertAlmostEqual(product.qty_available, -15.0)
        self.assertEqual(product.total_value, -180)

        # receive 100@15
        with freeze_time(date5):
            self._make_in_move(product, 100, 15)

        self.assertEqual(product.qty_available, 85)
        self.assertEqual(product.total_value, 1275)

        self.assertEqual(product.with_context(to_date=Datetime.to_string(date1)).qty_available, 10)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date1)).total_value, 100)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date2)).qty_available, 20)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date2)).total_value, 220)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date3)).qty_available, 5)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date3)).total_value, 60)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date4)).qty_available, -15)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date4)).total_value, -180)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date5)).qty_available, 85)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date5)).total_value, 1275)

        with freeze_time(date6):
            self._set_quantity(move1, 20)
        self.assertEqual(product.qty_available, 95)
        self.assertEqual(product.total_value, 1425)

        self.assertEqual(product.with_context(to_date=Datetime.to_string(date1)).qty_available, 20)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date1)).total_value, 200)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date2)).qty_available, 30)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date2)).total_value, 320)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date3)).qty_available, 15)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date3)).total_value, 170)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date4)).qty_available, -5)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date4)).total_value, -60)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date5)).qty_available, 95)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date5)).total_value, 1425)

    def test_at_date_fifo_stable_after_std_price_drift(self):
        """ Historical FIFO valuation must remain stable when standard_price
        drifts due to newer operations. For moves without a purchase link
        (inventory adjustments, initial inventory), the stored move value
        is used as the historical fallback rather than the current
        standard_price.
        """
        now = Datetime.now()
        date1 = now - timedelta(days=2)
        date2 = now - timedelta(days=1)

        product = self.product_fifo
        with freeze_time(date1):
            product.standard_price = 10

        # First move is an inventory adjustment at std_price 10
        with freeze_time(date1):
            quant = self.env['stock.quant'].create({
                'product_id': product.id,
                'location_id': self.stock_location.id,
                'inventory_quantity': 10,
            })
            quant.action_apply_inventory()

        self.assertEqual(
            product.with_context(to_date=Datetime.to_string(date1)).total_value,
            100.0,
        )

        # Second move at a higher price shifts standard_price to 15
        with freeze_time(date2):
            self._make_in_move(product=product, quantity=10, unit_cost=20)

        self.assertEqual(product.standard_price, 15.0)

        # Historical value at date1 must still be 100 despite the drift
        self.assertEqual(
            product.with_context(to_date=Datetime.to_string(date1)).total_value,
            100.0,
            "Historical FIFO value at date1 must remain 100 regardless of "
            "standard_price changes from later operations.",
        )

    def test_inventory_fifo_1(self):
        """ Make an inventory from a location with a company set, and ensure the product has a stock
        value. When the product is sold, ensure there is no remaining quantity on the original move
        and no stock value.
        """
        product = self.product_fifo
        product.standard_price = 15
        inventory_location = product.property_stock_inventory
        inventory_location.company_id = self.env.company.id

        # Start Inventory: 12 units
        move1 = self.env['stock.move'].create({
            'location_id': inventory_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 12.0,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.move_line_ids.quantity = 12.0
        move1.picked = True
        move1._action_done()
        move1.value_manual = 180.0

        self.assertAlmostEqual(move1.value, 180.0)
        self.assertAlmostEqual(move1.remaining_qty, 12.0)
        self.assertAlmostEqual(product.total_value, 180.0)
        product._invalidate_cache()

        # Sell the 12 units
        move2 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 12.0,
        })
        move2._action_confirm()
        move2._action_assign()
        move2.move_line_ids.quantity = 12.0
        move2.picked = True
        move2._action_done()

        move1._invalidate_cache()
        self.assertAlmostEqual(move1.remaining_qty, 0.0)
        self.assertAlmostEqual(product.total_value, 0.0)

    def test_at_date_average_1(self):
        """ Set a company on the inventory loss, take items from there then put items there, check
        the values and quantities at date.
        """
        now = Datetime.now()
        date1 = now - timedelta(days=8)
        date2 = now - timedelta(days=7)

        product = self.product_avco
        product.standard_price = 10
        product = self.product_avco
        inventory_location = product.property_stock_inventory
        inventory_location.company_id = self.env.company.id

        move1 = self.env['stock.move'].create({
            'location_id': inventory_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 10.0,
        })
        move1._action_confirm()
        move1._action_assign()
        move1.move_line_ids.quantity = 10.0
        move1.picked = True
        move1._action_done()
        move1.date = date1

        move2 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': inventory_location.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 5.0,
        })
        move2._action_confirm()
        move2._action_assign()
        move2.move_line_ids.quantity = 5.0
        move2.picked = True
        move2._action_done()
        move2.date = date2

        self.assertEqual(product.with_context(to_date=Datetime.to_string(date1)).qty_available, 10)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date1)).total_value, 100)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date2)).qty_available, 5)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date2)).total_value, 50)

    def test_at_date_average_2(self):
        """ Make some operations at different dates and make sure that the results of the valuation at
        date wizard are consistent.
        """

        now = Datetime.now()
        date1 = now - timedelta(days=3)
        date2 = now - timedelta(days=2)
        date3 = now - timedelta(days=1)

        product = self.product_avco
        with freeze_time(date1):
            product.standard_price = 10
        inventory_location = product.property_stock_inventory
        inventory_location.company_id = self.env.company.id

        # First move is an inventory adjustment
        with freeze_time(date2):
            quant = self.env['stock.quant'].create({
                'product_id': product.id,
                'location_id': self.stock_location.id,
                'inventory_quantity': 10
            })
            quant.action_apply_inventory()

        # Second move changes AVCO
        with freeze_time(date3):
            self._make_in_move(product=product, quantity=10, unit_cost=20)

        self.assertEqual(product.with_context(to_date=Datetime.to_string(date2)).total_value, 100)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date2)).avg_cost, 10)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date3)).total_value, 300)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(date3)).avg_cost, 15)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(now)).total_value, 300)
        self.assertEqual(product.with_context(to_date=Datetime.to_string(now)).avg_cost, 15)

    def test_forecast_report_value(self):
        """ Create a SVL for two companies using different currency, and open
        the forecast report. Checks the forecast report use the good currency to
        display the product's valuation.
        """
        # Settings
        product = self.product_standard
        # Creates two new currencies.
        currency_1 = self.env['res.currency'].create({
            'name': 'UNF',
            'symbol': 'U',
            'rounding': 0.01,
            'currency_unit_label': 'Unifranc',
            'rate': 1,
            'position': 'before',
        })
        currency_2 = self.env['res.currency'].create({
            'name': 'DBL',
            'symbol': 'DD',
            'rounding': 0.01,
            'currency_unit_label': 'Doublard',
            'rate': 2,
        })
        # Create a new company using the "Unifranc" as currency.
        company_form = Form(self.env['res.company'])
        company_form.name = "BB Inc."
        company_form.currency_id = currency_1
        company_1 = company_form.save()
        # Create a new company using the "Doublard" as currency.
        company_form = Form(self.env['res.company'])
        company_form.name = "BB Corp"
        company_form.currency_id = currency_2
        company_2 = company_form.save()
        # Gets warehouses and locations.
        warehouse_1 = self.env['stock.warehouse'].search([('company_id', '=', company_1.id)], limit=1)
        warehouse_2 = self.env['stock.warehouse'].search([('company_id', '=', company_2.id)], limit=1)
        stock_1 = warehouse_1.lot_stock_id
        stock_2 = warehouse_2.lot_stock_id
        self.env.user.company_ids += company_1
        self.env.user.company_ids += company_2
        # Updates the product's value.
        product.with_company(company_1).standard_price = 10
        product.with_company(company_2).standard_price = 12

        # ---------------------------------------------------------------------
        # Receive 5 units @ 10.00 per unit (company_1)
        # ---------------------------------------------------------------------
        move_1 = self.env['stock.move'].with_company(company_1).create({
            'location_id': self.supplier_location.id,
            'location_dest_id': stock_1.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 5.0,
        })
        move_1._action_confirm()
        move_1.move_line_ids.quantity = 5.0
        move_1.picked = True
        move_1._action_done()

        # ---------------------------------------------------------------------
        # Receive 4 units @ 12.00 per unit (company_2)
        # ---------------------------------------------------------------------
        move_2 = self.env['stock.move'].with_company(company_2).create({
            'location_id': self.supplier_location.id,
            'location_dest_id': stock_2.id,
            'product_id': product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 4.0,
        })
        move_2._action_confirm()
        move_2.move_line_ids.quantity = 4.0
        move_2.picked = True
        move_2._action_done()

        # Opens the report for each company and compares the values.
        report = self.env['stock.forecasted_product_product']
        report_for_company_1 = report.with_company(company_1).with_context(warehouse_id=warehouse_1.id)
        report_for_company_2 = report.with_company(company_2).with_context(warehouse_id=warehouse_2.id)
        report_value_1 = report_for_company_1.get_report_values(docids=product.ids)
        report_value_2 = report_for_company_2.get_report_values(docids=product.ids)
        self.assertEqual(report_value_1['docs']['value'], "U 50.00")
        self.assertEqual(report_value_2['docs']['value'], "48.00 DD")

    @freeze_time("2024-01-10 10:00:00")
    def test_product_qty_and_value_correct_at_to_date_with_timezone(self):
        """
        Ensure that qty_available, free_qty, avg_cost, and total_value are computed
        correctly for products at a historical to_date, taking the user's timezone into account.
        A receipt in the evening of the company timezone, already the next day in UTC,
        counts on that day.
        """
        self.env.user.tz = 'Europe/Paris'
        to_date = date(2024, 1, 10)

        lot_product = self.env['product.product'].create([
            {
                'name': 'Product LOT',
                'tracking': 'lot',
                'categ_id': self.category_avco.id,
                'is_storable': True,
                'standard_price': 10.0,
                'lot_valuated': True,
            },
        ])
        lot = self.env['stock.lot'].create({
            'name': 'lot',
            'product_id': lot_product.id,
        })

        products = self.product_standard | self.product_avco | self.product_fifo | lot_product
        for product in products:
            self._make_in_move(
                product=product,
                quantity=10.0,
                location_id=self.supplier_location.id,
                location_dest_id=self.stock_location.id,
                lot_ids=lot if product.tracking == 'lot' else self.env['stock.lot'],
            )

        expected_values = [
            {
                    'qty_available': 10.0,
                    'free_qty': 10.0,
                    'avg_cost': 10.0,
                    'total_value': 100.0,
            }
            for _ in products
        ]
        self.assertRecordValues(
            products.with_context(to_date=to_date),
            expected_values,
        )
        self.assertRecordValues(
            products.with_context(to_date="2024-01-10"),
            expected_values,
        )

        self.env.company.tz = 'America/Bogota'  # UTC-5
        with freeze_time('2024-01-11 01:00:00'):  # 2024-01-10 20:00 in Bogota
            self._make_in_move(self.product_standard, 1)
        with freeze_time('2024-01-12 10:00:00'):
            self.assertRecordValues(
                self.product_standard.with_context(to_date=to_date),
                [{'qty_available': 11.0, 'total_value': 110.0}],
            )

    def test_valuation_report_and_closing_use_company_timezone(self):
        """ With the company in UTC+9 and the user in Brussels, 2026-07-01 20:00 UTC
        is July 1 for the user and July 2 for the company. The valuation report and
        a closing at July 1 count what happened until the end of the company's
        July 1, and a closing generated at that moment is dated July 2 and posted. """
        self.env.company.tz = 'Asia/Tokyo'  # UTC+9
        self.env.user.tz = 'Europe/Brussels'
        self._use_inventory_location_accounting()
        product = self.product_standard_auto
        with freeze_time('2026-07-01 01:00:00'):  # 2026-07-01 10:00 for the company
            self._make_in_move(product, 1)
        with freeze_time('2026-07-01 20:00:00'):  # 2026-07-01 22:00 for the user, 2026-07-02 05:00 for the company
            self._make_in_move(product, 1)
            self.env['stock.quant'].create({
                'product_id': self.product_standard.id,
                'location_id': self.stock_location.id,
                'inventory_quantity': 1,
            }).action_apply_inventory()
            closing_move = self._close(at_date=date(2026, 7, 1))
            valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
            variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
            self.assertRecordValues(
                valuation_aml + variation_aml,
                [
                    {'account_id': self.account_stock_valuation.id, 'debit': 10, 'credit': 0},
                    {'account_id': self.account_stock_variation.id, 'debit': 0, 'credit': 10},
                ]
            )
            closing = self._close()
            self.assertEqual(closing.date, date(2026, 7, 2))
            self.assertEqual(closing.state, 'posted')
        with freeze_time('2026-07-02 10:00:00'):  # 2026-07-02 12:00 for the user
            report = self.env['stock_account.stock.valuation.report'].get_report_values(date='2026-07-01')['data']
            self.assertEqual(report['ending_stock']['value'], 10.0)

    def test_stock_report_avco_warehouse_dependency(self):
        """ Create two warehouses and check that the total value and the on hand quantity
        displayed in the stock report accurately depends on the contextual warehouse.
        """
        self._use_multi_warehouses()
        product = self.product_avco_auto
        warehouse_1, warehouse_2 = self.warehouse, self.other_warehouse

        inventory_adjustment_loc = self.env['stock.location'].search([('usage', '=', 'inventory'), ('company_id', '=', self.env.company.id)], limit=1)
        self._make_in_move(product=product, quantity=15.0, location_id=inventory_adjustment_loc.id, location_dest_id=warehouse_1.lot_stock_id.id)
        self._make_in_move(product=product, quantity=5.0, unit_cost=50, location_dest_id=warehouse_2.lot_stock_id.id)
        self.assertRecordValues(product, [{'avg_cost': 20.0, 'total_value': 400, 'qty_available': 20}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_1.id), [{'avg_cost': 20.0, 'total_value': 300, 'qty_available': 15}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_2.id), [{'avg_cost': 20.0, 'total_value': 100, 'qty_available': 5}])

        warehouse_3 = self.env['stock.warehouse'].create({'code': 'WH-neg'})
        self._make_out_move(product=product, quantity=20.0, location_id=warehouse_3.lot_stock_id.id)
        self.assertRecordValues(product, [{'avg_cost': 20.0, 'total_value': 0.0, 'qty_available': 0.0}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_1.id), [{'avg_cost': 20.0, 'total_value': 300, 'qty_available': 15}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_2.id), [{'avg_cost': 20.0, 'total_value': 100, 'qty_available': 5}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_3.id), [{'avg_cost': 20.0, 'total_value': -400, 'qty_available': -20}])

    def test_stock_report_fifo_warehouse_dependency(self):
        """
        Create two warehouses and check that the total value and the on hand quantity
        displayed in the stock report accurately depends on the contextual warehouse.
        """
        self._use_multi_warehouses()
        product = self.product_fifo_auto
        warehouse_1, warehouse_2 = self.warehouse, self.other_warehouse

        inventory_adjustment_loc = self.env['stock.location'].search([('usage', '=', 'inventory'), ('company_id', '=', self.env.company.id)], limit=1)
        self._make_in_move(product=product, quantity=15.0, location_id=inventory_adjustment_loc.id, location_dest_id=warehouse_1.lot_stock_id.id)
        self._make_in_move(product=product, quantity=10.0, unit_cost=30, location_dest_id=warehouse_2.lot_stock_id.id)
        self._make_out_move(product=product, quantity=5.0, location_id=warehouse_2.lot_stock_id.id)
        self.assertRecordValues(product, [{'avg_cost': 20.0, 'total_value': 400, 'qty_available': 20}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_1.id), [{'avg_cost': 20.0, 'total_value': 300, 'qty_available': 15}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_2.id), [{'avg_cost': 20.0, 'total_value': 100, 'qty_available': 5}])

        warehouse_3 = self.env['stock.warehouse'].create({'code': 'WH-neg'})
        self._make_out_move(product=product, quantity=20.0, location_id=warehouse_3.lot_stock_id.id)
        self.assertRecordValues(product, [{'avg_cost': 30.0, 'total_value': 0.0, 'qty_available': 0.0}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_1.id), [{'avg_cost': 30.0, 'total_value': 450, 'qty_available': 15}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_2.id), [{'avg_cost': 30.0, 'total_value': 150, 'qty_available': 5}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_3.id), [{'avg_cost': 30.0, 'total_value': -600, 'qty_available': -20}])

    def test_stock_report_avco_lot_valuation_warehouse_dependency(self):
        """
        Create two warehouses and check that the total value and the on hand quantity
        displayed in the stock report accurately depends on the contextual warehouse.
        """
        self._use_multi_warehouses()
        product = self.product_avco_auto
        product.write({
            'tracking': 'lot',
            'lot_valuated': True,
        })
        warehouse_1, warehouse_2 = self.warehouse, self.other_warehouse
        lots = self.env['stock.lot'].create([{
            'name': f'lot{i}',
            'product_id': product.id,
        } for i in range(1, 4)])

        self._make_in_move(product=product, quantity=15.0, unit_cost=10, location_dest_id=warehouse_1.lot_stock_id.id, lot_ids=lots[0])
        self._make_in_move(product=product, quantity=5.0, unit_cost=50, location_dest_id=warehouse_2.lot_stock_id.id, lot_ids=lots[0])
        self._make_in_move(product=product, quantity=10.0, unit_cost=50, location_dest_id=warehouse_2.lot_stock_id.id, lot_ids=lots[1])
        self.assertRecordValues(product, [{'avg_cost': 30.0, 'total_value': 900, 'qty_available': 30}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_1.id), [{'avg_cost': 20.0, 'total_value': 300, 'qty_available': 15}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_2.id), [{'avg_cost': 40.0, 'total_value': 600, 'qty_available': 15}])
        warehouse_3 = self.env['stock.warehouse'].create([
            {'name': 'warehouse negative', 'code': 'WH-neg'},
        ])
        self._make_out_move(product=product, quantity=30.0, location_id=warehouse_3.lot_stock_id.id, lot_ids=lots[2])
        self.assertRecordValues(product, [{'avg_cost': 30.0, 'total_value': 600.0, 'qty_available': 0}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_1.id), [{'avg_cost': 20.0, 'total_value': 300, 'qty_available': 15.0}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_2.id), [{'avg_cost': 40.0, 'total_value': 600, 'qty_available': 15}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_3.id), [{'avg_cost': 10.0, 'total_value': -300, 'qty_available': -30}])
        self.assertRecordValues(lots, [{'total_value': 400.0}, {'total_value': 500.0}, {'total_value': -300.0}])
        self.assertRecordValues(lots.with_context(warehouse_id=warehouse_1.id), [{'total_value': 300.0}, {'total_value': 0.0}, {'total_value': 0.0}])
        self.assertRecordValues(lots.with_context(warehouse_id=warehouse_2.id), [{'total_value': 100.0}, {'total_value': 500.0}, {'total_value': 0.0}])
        self.assertRecordValues(lots.with_context(warehouse_id=warehouse_3.id), [{'total_value': 0.0}, {'total_value': 0.0}, {'total_value': -300.0}])

        # Add 30 x LOT3 so that product_qty is null but the lot should still be valued in each warehouse with stock
        self._make_in_move(product=product, quantity=30.0, location_dest_id=warehouse_2.lot_stock_id.id, lot_ids=lots[2])
        with freeze_time(Datetime.now() + timedelta(seconds=1)):
            product.standard_price = 10.0
        self.assertRecordValues(product, [{'avg_cost': 10.0, 'total_value': 300.0, 'qty_available': 30}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_1.id), [{'avg_cost': 10.0, 'total_value': 150, 'qty_available': 15.0}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_2.id), [{'avg_cost': 10.0, 'total_value': 450, 'qty_available': 45}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_3.id), [{'avg_cost': 10.0, 'total_value': -300, 'qty_available': -30}])
        self.assertRecordValues(lots, [{'total_value': 200.0}, {'total_value': 100.0}, {'total_value': 0.0}])
        self.assertRecordValues(lots.with_context(warehouse_id=warehouse_1.id), [{'total_value': 150.0}, {'total_value': 0.0}, {'total_value': 0.0}])
        self.assertRecordValues(lots.with_context(warehouse_id=warehouse_2.id), [{'total_value': 50.0}, {'total_value': 100.0}, {'total_value': 300.0}])
        self.assertRecordValues(lots.with_context(warehouse_id=warehouse_3.id), [{'total_value': 0.0}, {'total_value': 0.0}, {'total_value': -300.0}])

    def test_stock_report_fifo_lot_valuation_warehouse_dependency(self):
        """
        Create two warehouses and check that the total value and the on hand quantity
        displayed in the stock report accurately depends on the contextual warehouse.
        """
        self._use_multi_warehouses()
        product = self.product_fifo_auto
        product.write({
            'tracking': 'lot',
            'lot_valuated': True,
        })
        warehouse_1, warehouse_2 = self.warehouse, self.other_warehouse
        lots = self.env['stock.lot'].create([{
            'name': f'lot{i}',
            'product_id': product.id,
        } for i in range(1, 3)])
        self._make_in_move(product=product, quantity=15.0, unit_cost=10, location_dest_id=warehouse_1.lot_stock_id.id, lot_ids=lots[0])
        self._make_in_move(product=product, quantity=5.0, unit_cost=50, location_dest_id=warehouse_2.lot_stock_id.id, lot_ids=lots[0])
        self._make_in_move(product=product, quantity=10.0, unit_cost=35, location_dest_id=warehouse_2.lot_stock_id.id, lot_ids=lots[1])
        self.assertRecordValues(product, [{'avg_cost': 25.0, 'total_value': 750, 'qty_available': 30}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_1.id), [{'avg_cost': 20.0, 'total_value': 300, 'qty_available': 15}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_2.id), [{'avg_cost': 30.0, 'total_value': 450, 'qty_available': 15}])
        warehouse_3 = self.env['stock.warehouse'].create([
            {'name': 'warehouse negative', 'code': 'WH-neg'},
        ])
        # Remove 10 x lot1 to test the fifo
        self._make_out_move(product=product, quantity=8.0, location_id=warehouse_3.lot_stock_id.id, lot_ids=lots[0])
        self._make_out_move(product=product, quantity=2.0, location_id=warehouse_2.lot_stock_id.id, lot_ids=lots[1])
        lots.invalidate_recordset(['total_value'])
        self.assertRecordValues(product, [{'avg_cost': 30.0, 'total_value': 600.0, 'qty_available': 20.0}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_1.id), [{'avg_cost': 26.67, 'total_value': 400, 'qty_available': 15.0}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_2.id), [{'avg_cost': 31.79, 'total_value': 413.33, 'qty_available': 13}])
        self.assertRecordValues(product.with_context(warehouse_id=warehouse_3.id), [{'avg_cost': 26.67, 'total_value': -213.33, 'qty_available': -8}])
        self.assertRecordValues(lots, [{'total_value': 320.0}, {'total_value': 280.0}])
        self.assertRecordValues(lots.with_context(warehouse_id=warehouse_1.id), [{'total_value': 400.0}, {'total_value': 0.0}])
        self.assertRecordValues(lots.with_context(warehouse_id=warehouse_2.id), [{'total_value': 133.33}, {'total_value': 280.0}])
        self.assertRecordValues(lots.with_context(warehouse_id=warehouse_3.id), [{'total_value': -213.33}, {'total_value': 0.0}])

    def test_fifo_and_sml_owned_by_company(self):
        """
        When receiving a FIFO product, if the picking is owned by the company,
        there should be a SVL and an account move linked to the product SM
        """
        product = self.product_fifo

        receipt = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.env.ref('stock.picking_type_in').id,
            'owner_id': self.env.company.partner_id.id,
            'state': 'draft',
        })

        move = self._make_in_move(product, 1, 10, create_picking=True, owner=self.env.company.partner_id)

        closing_move = self.env['account.move'].browse(move.company_id.action_close_stock_valuation()['res_id'])
        self.assertEqual(move.value, 10)
        self.assertEqual(closing_move.amount_total, 10)

    def test_create_receipts_different_uom(self):
        """
        Create a transfer and use in the move a different unit of measure than
        the one set on the product form and ensure that when the qty done is changed
        and the picking is already validated, an svl is created in the uom set in the product.
        """
        product = self.product_standard
        uom_dozen = self.env.ref('uom.product_uom_dozen')
        receipt = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
            'owner_id': self.env.company.partner_id.id,
            'state': 'draft',
        })

        move = self.env['stock.move'].create({
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom': uom_dozen.id,
            'product_uom_qty': 1.0,
            'price_unit': 10,
        })
        receipt.action_confirm()
        move.quantity = 1
        move.picked = True
        receipt.button_validate()

        self.assertEqual(product.uom_name, 'Units')
        self.assertEqual(product.qty_available, 12)
        move.quantity = 2
        self.assertEqual(product.qty_available, 24)

    def test_average_manual_price_change(self):
        """
        When doing a Manual Price Change, an SVL is created to update the total_value.
        This test check that the value of this SVL is correct and does result in new_std_price * quantity.
        To do so, we create 2 In moves, which result in a standard price rounded at $5.29, the non-rounded value ≃ 5.2857.
        Then we update the standard price to $7
        We will then do one more In move to ensure that the most recent value information is used when both sources are present.
        """
        product = self.product_avco

        self._make_in_move(product, 5, unit_cost=5)
        self._make_in_move(product, 2, unit_cost=6)

        # make sure field 'value' is flagged as aggregatable
        self.assertEqual(
            self.env['stock.quant'].fields_get(['value'], ['aggregator']),
            {'value': {'aggregator': 'sum'}},
            "Field 'value' must be aggregatable.",
        )

        res = self.env['stock.quant']._read_group([('product_id', '=', product.id)], aggregates=['value:sum'])
        self.assertEqual(res[0][0], 5 * 5 + 2 * 6)
        # Avoid inderterminism since product.value and stock.move could have the same datetime in _run_avco
        with freeze_time(Datetime.now() + timedelta(minutes=1)):
            product.standard_price = 7
        self.assertEqual(product.total_value, 49)

        with freeze_time(Datetime.now() + timedelta(minutes=2)):
            move = self._make_in_move(product, 5, unit_cost=5)
            # We force the sequence here to simulate moves that are not ordered by date
            move.sequence = -1

        with freeze_time(Datetime.now() + timedelta(minutes=3)):
            self.assertEqual(product.total_value, 74)  # 49 + (5 * 5) = 74

    def test_average_manual_revaluation(self):
        product = self.product_avco

        move1 = self._make_in_move(product, 1, unit_cost=20)
        move1.value_manual = 20
        move2 = self._make_in_move(product, 1, unit_cost=30)
        move2.value_manual = 30
        self.assertEqual(product.standard_price, 25)

        move2.value_manual = 20
        self.assertEqual(product.standard_price, 20)

    def test_fifo_manual_revaluation(self):
        product = self.product_fifo
        revaluation_vals = {
            'default_product_id': product.id,
            'default_company_id': self.env.company.id,
            'default_account_id': self.account_stock_valuation,
        }
        product = self.product_fifo

        move1 = self._make_in_move(product, 1, unit_cost=15)
        move1.value_manual = 15
        move2 = self._make_in_move(product, 1, unit_cost=30)
        move2.value_manual = 30
        self.assertEqual(product.standard_price, 22.5)

        move2.value_manual = 20
        self.assertEqual(product.standard_price, 17.5)

    def test_manual_revaluation_statement(self):
        product = self.product_fifo
        product.categ_id.property_valuation = 'real_time'

        move1 = self._make_in_move(product, 1, unit_cost=15)
        move1.value_manual = 15
        move1.value_manual = 25
        self.assertEqual(product.standard_price, 25.0)

    def test_journal_entries_from_change_product_cost_method(self):
        """ Changing between non-standard cost methods when an underlying product has real_time
        accounting and a negative on hand quantity should result in journal entries with offsetting
        debit/credits for the stock valuation and stock output accounts (inverse of positive qty).
        """
        product = self.product_fifo_auto
        self._make_in_move(product, 10, 7.2)
        self._make_in_move(product, 20, 15.3)
        self._make_out_move(product, 100)
        product.categ_id = self.category_avco

        closing_move = self._close()
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)

        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': 882.0},
                {'account_id': self.account_stock_variation.id, 'debit': 882.0, 'credit': 0.0},
            ]
        )

    def test_journal_entries_from_change_category(self):
        """ Changing category having a different cost methods when an underlying product has real_time
        accounting and a negative on hand quantity should result in journal entries with offsetting
        debit/credits for the stock valuation and stock output accounts (inverse of positive qty).
        """
        product = self.product_fifo
        other_categ = product.categ_id.copy({
            'property_cost_method': 'average',
        })
        self._make_in_move(product, 10, 7.2)
        self._make_in_move(product, 20, 15.3)
        self._make_out_move(product, 100)
        product.product_tmpl_id.categ_id = other_categ

        closing_move = self._close()
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)

        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {'account_id': self.account_stock_valuation.id, 'debit': 0.0, 'credit': 882.0},
                {'account_id': self.account_stock_variation.id, 'debit': 882.0, 'credit': 0.0},
            ]
        )

    def test_diff_uom_quantity_update_after_done(self):
        """Test that when the UoM of the stock.move.line is different from the stock.move,
        the quantity update after done (unlocked) use the correct UoM"""
        product = self.product_standard
        unit_uom = self.uom
        dozen_uom = self.env.ref('uom.product_uom_dozen')
        move = self.env['stock.move'].create({
            'product_id': product.id,
            'location_id': self.env.ref('stock.stock_location_suppliers').id,
            'location_dest_id': self.stock_location.id,
            'product_uom': unit_uom.id,
            'product_uom_qty': 12,
            'picking_type_id': self.picking_type_in.id,
        })
        move._action_confirm()
        move._action_assign()
        # Change from 12 Units to 1 Dozen (aka: same quantity)
        move.move_line_ids = [
            Command.update(
                move.move_line_ids[0].id,
                {'quantity': 1, 'product_uom_id': dozen_uom.id}
            )
        ]
        move.picked = True
        move._action_done()

        self.assertEqual(move.quantity, 12)
        self.assertEqual(move.value, 120)

        move.picking_id.action_toggle_is_locked()
        # Change from 1 Dozen to 2 Dozens (12 -> 24)
        move.move_line_ids = [Command.update(move.move_line_ids[0].id, {'quantity': 2})]

        self.assertEqual(move.quantity, 24)

    def test_internal_location_with_no_company(self):
        """ An internal location without a company should not be valued """
        product = self.product_standard
        location = self.env['stock.location'].create({
            'name': 'Internal no company',
            'usage': 'internal',
            'company_id': False,
        })
        self.assertFalse(location._should_be_valued())

        move = self.env['stock.move'].create({
            'product_id': product.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': location.id,
            'product_uom_qty': 1,
            'price_unit': 1,
        })
        move._action_confirm()
        move._action_assign()
        move.quantity = 1
        move.picked = True
        move._action_done()

        self.assertEqual(move.state, "done")
        self.assertEqual(product.qty_available, 0)

    def test_product_value_with_internal_location_without_warehouse(self):
        """
        Check the influence of internal locations without warehouse (e.g. subcontracting/rental)
        on product valuation.
        """
        product = self.product_avco_auto
        location = self.env['stock.location'].create({
            'name': 'Internal no warehouse',
            'usage': 'internal',
        })
        self.assertFalse(location.warehouse_id)
        self.assertTrue(location._should_be_valued())
        self.env['stock.quant']._update_available_quantity(product, self.warehouse.lot_stock_id, 2)
        self.env['stock.quant']._update_available_quantity(product, location, 3)

        quants = self.env['stock.quant'].search([('product_id', '=', product.id), ('location_id.usage', '=', 'internal')], order='id')
        self.assertRecordValues(quants, [
            {'location_id': self.warehouse.lot_stock_id.id, 'quantity': 2.0, 'value': 20.0},
            {'location_id': location.id, 'quantity': 3.0, 'value': 30.0},
        ])
        # Check all warehouse stock report value
        self.assertRecordValues(product.with_context(warehouse_id=False), [
            {'avg_cost': 10.0, 'total_value': 50.0, 'qty_available': 2.0},
        ])
        # Check specific warehouse stock report value
        self.assertRecordValues(product.with_context(warehouse_id=self.warehouse.id), [
            {'avg_cost': 10.0, 'total_value': 20.0, 'qty_available': 2.0},
        ])

    def test_action_done_with_state_already_done(self):
        """ This test ensure that calling _action_done on a move already done
        has no effect on the valuation.
        """
        product = self.product_standard
        product.standard_price = 10

        in_move = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom_qty': 10.0,
            'picked': True,
            'quantity': 10,
        })
        # Call _action_done twice, only 1 layer should be created
        in_move._action_done()
        self.assertEqual(in_move.state, 'done')
        in_move._action_done()

        self.assertEqual(in_move.value, 100)
        self.assertEqual(in_move.quantity, 10)

    def test_scrap_reception_valuation(self):
        product = self.product_fifo
        product.product_tmpl_id.categ_id.property_valuation = 'periodic'
        receipt = self._make_in_move(product, 10, 15, create_picking=True).picking_id
        scrap_location = self.env['stock.location'].search(
            [('name', '=', 'Scrap'), ('company_id', '=', self.env.company.id)], limit=1
        )
        scrap_location.valuation_account_id = self.account_stock_variation
        scrap_form = Form(self.env['stock.scrap'].with_context(default_picking_id=receipt.id))
        scrap_form.product_id = product
        scrap_form.scrap_qty = 2
        scrap = scrap_form.save()
        scrap.action_validate()
        self.assertRecordValues(
            receipt.move_ids,
            [
                {'quantity': 10.0, 'remaining_qty': 8.0, 'value': 150.0, 'remaining_value': 120.0},
                {'quantity': 2.0, 'remaining_qty': 0.0, 'value': 30.0, 'remaining_value': 0.0},
            ]
        )

    def test_scrap_valuation_from_done_picking(self):
        """A scrap from a done picking must still post its valuation entry (real_time)."""
        product = self.product_standard_auto
        accounts_data = product.product_tmpl_id.get_product_accounts()
        receipt = self._make_in_move(product, 10, create_picking=True).picking_id

        scrap_form = Form(self.env['stock.scrap'].with_context(default_picking_id=receipt.id))
        scrap_form.product_id = product
        scrap_form.scrap_qty = 2
        scrap = scrap_form.save()
        scrap.scrap_location_id.valuation_account_id = self.account_stock_variation
        scrap.action_validate()

        self.assertRecordValues(scrap.move_ids.account_move_id.line_ids, [
            {'account_id': accounts_data['stock_valuation'].id, 'debit': 0.0, 'credit': 20.0},
            {'account_id': self.account_stock_variation.id, 'debit': 20.0, 'credit': 0.0},
        ])

    def test_positive_stock_adjustment_valuation(self):
        product = self.product_standard_auto
        accounts_data = product.product_tmpl_id.get_product_accounts()
        inventory_adjustment_loc = self.env['stock.location'].search(
            [('usage', '=', 'inventory'), ('company_id', '=', self.env.company.id)], limit=1
        )
        inventory_adjustment_loc.valuation_account_id = self.account_stock_valuation
        product.standard_price = 10
        inventory_gain_move = self._make_in_move(product, 10, location_id=inventory_adjustment_loc.id)

        amls = inventory_gain_move.account_move_id.line_ids
        self.assertEqual(len(amls), 2)
        debit_line = amls.filtered(lambda l: l.debit > 0)
        credit_line = amls.filtered(lambda l: l.credit > 0)
        self.assertEqual(debit_line.account_id, accounts_data['stock_valuation'])
        self.assertEqual(credit_line.account_id, accounts_data['stock_valuation'])

    def test_negative_stock_adjustment_valuation(self):
        product = self.product_standard_auto
        accounts_data = product.product_tmpl_id.get_product_accounts()
        inventory_adjustment_loc = self.env['stock.location'].search(
            [('usage', '=', 'inventory'), ('company_id', '=', self.env.company.id)], limit=1
        )
        inventory_adjustment_loc.valuation_account_id = self.account_stock_valuation
        product.standard_price = 10
        self._make_in_move(product, 10)
        inventory_loss_move = self._make_out_move(product, 5, location_dest_id=inventory_adjustment_loc.id)

        amls = inventory_loss_move.account_move_id.line_ids
        self.assertEqual(len(amls), 2)
        debit_line = amls.filtered(lambda l: l.debit > 0)
        credit_line = amls.filtered(lambda l: l.credit > 0)
        self.assertEqual(debit_line.account_id, accounts_data['stock_valuation'])
        self.assertEqual(credit_line.account_id, accounts_data['stock_valuation'])

    def test_valuation_at_date_robustness(self):
        """ Ensure that when we delete all the product.value for an item. The inventory at date for average cost
        method replay the valuation from the beginning of time and not from the last product.value. This is to avoid
        having an incorrect inventory at date when we delete some product.value in the past.
        """
        product_1 = self.product_avco
        product_2 = self.product_avco.copy()
        self.env['product.value'].search([('product_id', 'in', (product_1.id, product_2.id))]).unlink()

        with freeze_time(Datetime.now() - timedelta(days=5)):
            self._make_in_move(product_1, 10, unit_cost=10)
            self._make_in_move(product_2, 10, unit_cost=10)

        with freeze_time(Datetime.now() - timedelta(days=4)):
            product_1.standard_price = 20

        with freeze_time(Datetime.now() - timedelta(days=3)):
            self._make_in_move(product_1, 10, unit_cost=20)
            self._make_in_move(product_2, 10, unit_cost=20)

        valuation_date = Datetime.now() - timedelta(days=2)
        # Check both value in the same assert since it should be computed together.
        self.assertEqual((product_1 | product_2).with_context(to_date=valuation_date).mapped('total_value'), [400, 300])

    def test_valuation_rounding_method(self):
        uom_g = self.env.ref('uom.product_uom_gram')
        uom_kg = self.env.ref('uom.product_uom_kgm')
        product = self.product_standard
        product.uom_id = uom_kg

        receipt = self.env['stock.picking'].create({
            'picking_type_id': self.picking_type_in.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'move_ids': [Command.create({
                'product_id': product.id,
                'product_uom': uom_g.id,
                'product_uom_qty': 11,
                'quantity': 11,
                'location_id': self.supplier_location.id,
                'location_dest_id': self.stock_location.id,
            })],
        })
        receipt.button_validate()

        self.assertEqual(receipt.move_ids.quantity, 11)
        self.assertEqual(receipt.move_ids.product_qty, 0.01)
        self.assertEqual(product.qty_available, 0.01)

        move_out = self._make_out_move(product, 11, uom_id=uom_g.id)

        self.assertEqual(move_out.quantity, 11)
        self.assertEqual(move_out.product_qty, 0.01)
        self.assertEqual(product.qty_available, 0.00)

    def test_stock_valuation_revaluation_avco(self):
        product = self.product_avco

        move_in_1 = self._make_in_move(product, 10, unit_cost=2)
        move_in_2 = self._make_in_move(product, 10, unit_cost=4)

        self.assertEqual(product.standard_price, 3)
        self.assertEqual(product.qty_available, 20)

        moves_in = (move_in_1 | move_in_2)
        self.assertEqual(sum(moves_in.mapped('remaining_value')), 60)

        # Avoid conflict with moves in and product.value at same date
        with freeze_time(Datetime.now() + timedelta(seconds=1)):
            product.standard_price = 4

        # Check standard price change
        self.assertEqual(product.standard_price, 4)
        self.assertEqual(product.qty_available, 20)

        # Check the creation of stock.valuation.layer
        std_price_history = self.env['product.value'].search([('product_id', '=', product.id)], order="create_date desc, id desc", limit=1)
        self.assertEqual(std_price_history.value, 4)

        # Check the remaing value of current layers
        self.assertEqual(sum(moves_in.mapped('remaining_value')), 80)

        # Check account move
        closing_move = self._close()
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {'account_id': self.account_stock_valuation.id, 'debit': 80, 'credit': 0},
                {'account_id': self.account_stock_variation.id, 'debit': 0, 'credit': 80},
            ]
        )

    def test_stock_valuation_revaluation_avco_rounding(self):
        product = self.product_avco

        move1 = self._make_in_move(product, 1, unit_cost=1)
        move2 = self._make_in_move(product, 1, unit_cost=1)
        move3 = self._make_in_move(product, 1, unit_cost=1)
        moves = move1 | move2 | move3

        self.assertEqual(product.standard_price, 1)
        self.assertEqual(product.qty_available, 3)

        self.assertEqual(move1.remaining_value, 1)

        move1.value_manual = 2

        # Check standard price change
        self.assertAlmostEqual(product.standard_price, 1.3333333)
        self.assertEqual(product.qty_available, 3)
        self.assertEqual(product.total_value, 4)

        # Check the remaining value of moves (3.99 is expected since std is truncated to 2 digits)
        self.assertEqual(sum(moves.mapped('remaining_value')), 3.99)
        self.assertEqual(move1.remaining_value, 1.33)

        # Check account move
        closing_move = self._close()
        valuation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_valuation)
        variation_aml = closing_move.line_ids.filtered(lambda l: l.account_id == self.account_stock_variation)
        self.assertRecordValues(
            valuation_aml + variation_aml,
            [
                {'account_id': self.account_stock_valuation.id, 'debit': 4, 'credit': 0},
                {'account_id': self.account_stock_variation.id, 'debit': 0, 'credit': 4},
            ]
        )

    def test_stock_valuation_revaluation_avco_2_digits(self):
        """Check that a manual standard_price revaluation on an AVCO product
        propagates to total_value when product price precision is 2 digits.
        """
        product = self.product_avco
        self.env['decimal.precision'].search([
            ('name', '=', 'Product Price'),
        ]).digits = 2

        # First Move
        self._make_in_move(product, 10000, 0.022)

        self.assertEqual(product.standard_price, 0.022)
        self.assertEqual(product.qty_available, 10000)
        self.assertEqual(product.total_value, 220)

        # Second Move
        with freeze_time(Datetime.now() + timedelta(seconds=1)):
            product.write({'standard_price': 0.053})

        self.assertEqual(product.standard_price, 0.053)
        self.assertEqual(product.qty_available, 10000)
        self.assertEqual(product.total_value, 530)

    def test_stock_valuation_revaluation_avco_rounding_5_digits(self):
        """
        Check that the rounding of the new price (cost) is equivalent to the rounding of the standard price (cost)
        The check is done indirectly via the layers valuations.
        If correct => rounding method is correct too
        """
        product = self.product_avco

        self.env['decimal.precision'].search([
            ('name', '=', 'Product Price'),
        ]).digits = 5
        self.env.company.currency_id.rounding = 0.00001

        # First Move
        with freeze_time(Datetime.now() - timedelta(seconds=1)):
            product.write({'standard_price': 0.00875})
        move1 = self._make_in_move(product, 10000)

        self.assertEqual(product.standard_price, 0.00875)
        self.assertEqual(product.qty_available, 10000)

        self.assertEqual(product.total_value, 87.5)

        # Second Move
        with freeze_time(Datetime.now() + timedelta(seconds=1)):
            product.standard_price = 0.00975

        self.assertEqual(product.standard_price, 0.00975)
        self.assertEqual(product.qty_available, 10000)

        self.assertEqual(move1.value, 87.5)
        product_value = self.env['product.value'].search([('product_id', '=', product.id)], order="create_date desc, id desc", limit=1)
        self.assertEqual(product_value.value, 0.00975)

    def test_stock_valuation_revaluation_fifo(self):
        product = self.product_fifo

        move1 = self._make_in_move(product, 10, unit_cost=2)
        move2 = self._make_in_move(product, 10, unit_cost=4)

        self.assertEqual(product.standard_price, 3)
        self.assertEqual(product.qty_available, 20)

        self.assertEqual(product.total_value, 60)
        self.assertEqual(move1.remaining_value, 20)
        self.assertEqual(move2.remaining_value, 40)

        move2.value_manual = 60
        self.assertEqual(product.standard_price, 4)
        self.assertEqual(move1.remaining_value, 20)
        self.assertEqual(move2.remaining_value, 60)

        self._make_out_move(product, 10)
        self.assertEqual(move1.remaining_value, 0)
        self.assertEqual(move2.remaining_value, 60)
        self.assertEqual(product.standard_price, 6)

        self._make_out_move(product, 10)
        self.assertEqual(move1.remaining_value, 0)
        self.assertEqual(move2.remaining_value, 0)
        self.assertEqual(product.standard_price, 6)

    def test_stock_move_value_with_different_uom(self):
        """ Ensure that the stock move value is correctly computed
        when the move's UoM differs from the product's UoM.
        """
        move = self._make_in_move(self.product_standard, 1, uom_id=self.env.ref('uom.product_uom_dozen').id)
        self.assertEqual(move.value, 120, "The move value should match the price in the correct UoM (12 * 10$).")

    def test_product_valuation_scrap_different_uom(self):
        product = self.product_avco
        product.standard_price = 8
        uom_pack_6 = self.env.ref('uom.product_uom_pack_6')
        product.uom_ids = uom_pack_6
        self._make_in_move(product, 10)
        self.assertEqual(product.total_value, 80)
        self._make_out_move(product, 1, uom_id=uom_pack_6.id)
        self.assertEqual(product.total_value, 32)

    def test_journal_entry_created_with_given_accounting_date(self):
        """ Test that the journal entry is created with the specified
        accounting date from the inventory adjustment.
        """
        product = self.product_standard_auto
        self._use_inventory_location_accounting()
        past_accounting_date = Date.today() - timedelta(days=7)
        inventory_quants = self.env['stock.quant'].create([
            {
                'location_id': self.stock_location.id,
                'product_id': product.id,
                'inventory_quantity': 10,
                'quantity': 0 if i == 0 else 10,
                'accounting_date': past_accounting_date,
            }
            for i in range(2)
        ])
        inventory_quants[0].action_apply_inventory()
        self.assertEqual(
            self._get_stock_valuation_move_lines().move_id.date,
            past_accounting_date
        )
        inventory_quants[1].action_apply_inventory()
        self.assertEqual(
            len(self._get_stock_valuation_move_lines()), 1,
            "No entry should be created for the second inventory apply",
        )

    def test_journal_entry_with_packaging_uom_cogs(self):
        """Test that journal entries for COGS and stock valuation are correctly computed
        when selling a product using a different UoM (e.g., pack of 6).
        The COGS amount should reflect the total quantity converted to the product's base UoM.
        """
        invoice = self._create_invoice(self.product_avco_auto, quantity=10, price_unit=100, product_uom=self.env.ref('uom.product_uom_pack_6'))
        self.assertEqual(self.product_avco_auto.standard_price, 10)
        self.assertRecordValues(
            invoice.journal_line_ids,
            [
                {'account_id': self.category_avco_auto.property_account_income_categ_id.id, 'credit': 1000.0, 'debit': 0.0},
                {'account_id': self.account_receivable.id, 'credit': 0.0, 'debit': 1000.0},
                {'account_id': self.account_stock_valuation.id, 'credit': 600.0, 'debit': 0.0},
                {'account_id': self.account_expense.id, 'credit': 0.0, 'debit': 600.0},
            ]
        )

    def test_inventory_user_can_validate_avco_picking(self):
        """Ensure that an inventory user can validate a receipt picking
        containing an AVCO-costed product without triggering an access error.
        """
        move = self.env['stock.move'].create({
            'product_id': self.product_avco_auto.id,
            'product_uom_qty': 1,
            'product_uom': self.product_avco_auto.uom_id.id,
            'location_id': self.customer_location.id,
            'location_dest_id': self.stock_location.id,
        })
        move._action_confirm()
        move.quantity = 1.0
        move.picked = True
        move.with_user(self.inventory_user)._action_done()
        self.assertEqual(move.state, 'done')

    def test_product_value_details_computation_with_move_zero_quantity(self):
        """Test that the current value details computation is skipped when the move quantity is zero."""
        move = self._make_in_move(self.product_avco, 0.0)
        self.assertEqual(move.quantity, 0.0)

        product_value = self.env['product.value'].create({
            'move_id': move.id,
            'value': move.value_manual,
        })
        product_value_form = Form(product_value)

        self.assertFalse(product_value_form.current_value_details)

    def test_average_cost_in_negative_quantity(self):
        self.product_avco.standard_price = 10

        self._make_out_move(self.product_avco, 10)
        self.assertEqual(self.product_avco.qty_available, -10)
        self.assertEqual(self.product_avco.standard_price, 10)

        # New IN cost while staying in negative ==>> standard_price updated to last IN cost (current move)
        self._make_in_move(self.product_avco, 5, unit_cost=15)
        self.assertEqual(self.product_avco.qty_available, -5)
        self.assertEqual(self.product_avco.standard_price, 15)

        # New IN cost while reaching 0 quantity ==>> standard_price updated to last IN cost (current move)
        self._make_in_move(self.product_avco, 5, unit_cost=20)
        self.assertEqual(self.product_avco.qty_available, 0)
        self.assertEqual(self.product_avco.standard_price, 20)

        # Going back to negative for last test
        self._make_out_move(self.product_avco, 5)
        self.assertEqual(self.product_avco.qty_available, -5)
        self.assertEqual(self.product_avco.standard_price, 20)

        # New IN cost while going back to positive ==>> standard_price updated to last IN cost (current move)
        self._make_in_move(self.product_avco, 10, unit_cost=25)
        self.assertEqual(self.product_avco.qty_available, 5)
        self.assertEqual(self.product_avco.standard_price, 25)

    def test_average_cost_dropship_in_negative_quantity(self):
        self.product_avco.standard_price = 10

        self._make_out_move(self.product_avco, 10)
        self.assertEqual(self.product_avco.qty_available, -10)
        self.assertEqual(self.product_avco.standard_price, 10)

        # Make dropship move, where the quantity stay in negative
        self._make_dropship_move(self.product_avco, 5, unit_cost=15)
        self.assertEqual(self.product_avco.qty_available, -10)
        self.assertEqual(self.product_avco.standard_price, 10)

        # Make dropship move, where the quantity reach 0
        self._make_dropship_move(self.product_avco, 10, unit_cost=15)
        self.assertEqual(self.product_avco.qty_available, -10)
        self.assertEqual(self.product_avco.standard_price, 10)

        # Make dropship move, where the quantity do not go in positive
        self._make_dropship_move(self.product_avco, 15, unit_cost=15)
        self.assertEqual(self.product_avco.qty_available, -10)
        self.assertEqual(self.product_avco.standard_price, 10)

    def test_avco_adjusted_valuation_updates_unit_cost_correctly(self):
        """Ensure that for AVCO products, adjusting the total valuation recomputes
        the unit cost correctly.

        Scenario:
        - Receive 100 units with an initial total value of 1000$ (unit cost = 10$)
        - Adjust the move valuation to 2000$
        - Expected unit cost = 2000 / 100 = 20$
        """
        move = self._make_in_move(self.product_avco, 100, 10)
        self.assertEqual(move.quantity, 100.0)
        self.assertEqual(self.product_avco.total_value, 1000)
        self.assertEqual(self.product_avco.standard_price, 10)

        self.env['product.value'].create({
            'product_id': self.product_avco.id,
            'move_id': move.id,
            'value': 2000,
        })
        self.assertEqual(self.product_avco.total_value, 2000)
        self.assertEqual(self.product_avco.standard_price, 20)

    def test_avco_mixed_inventory_apply_skips_history_recompute(self):
        """Applying a count with both positive and negative lines must not recompute the whole
        history of an AVCO product that only gets an incoming move in that batch. A product with
        an incoming and an outgoing move in the same batch still needs the full recomputation.
        """
        product_in = self.product_avco
        product_out = self.product_avco.copy({'name': 'Avco Product Out'})
        product_both = self.product_avco.copy({'name': 'Avco Product Both'})
        shelf = self.env['stock.location'].create({'name': 'Shelf', 'location_id': self.stock_location.id})
        for product in (product_in, product_out, product_both):
            self._make_in_move(product, 10, 10)
            self._make_in_move(product, 10, 20)
        self._make_in_move(product_both, 10, 15, location_dest_id=shelf.id)

        Quant = self.env['stock.quant'].with_context(inventory_mode=True)
        counts = [
            (product_in, self.stock_location, 25),
            (product_out, self.stock_location, 17),
            (product_both, self.stock_location, 22),
            (product_both, shelf, 8),
        ]
        quants = Quant
        for product, location, counted_quantity in counts:
            quant = Quant._gather(product, location)
            quant.inventory_quantity = counted_quantity
            quants |= quant

        ProductProduct = self.env.registry['product.product']
        with patch.object(ProductProduct, '_run_average_batch', autospec=True,
                          side_effect=ProductProduct._run_average_batch) as run_average_batch:
            quants.action_apply_inventory()
        recomputed_products = self.env['product.product'].concat(*(
            call.args[0] for call in run_average_batch.call_args_list if call.kwargs.get('force_recompute')
        ))

        self.assertNotIn(product_in, recomputed_products)
        self.assertIn(product_both, recomputed_products)
        self.assertEqual(product_in.qty_available, 25)
        self.assertEqual(product_in.standard_price, 15)
        self.assertEqual(product_out.standard_price, 15)
        self.assertEqual(product_both.standard_price, 15)

    def test_avco_report_multiple_page(self):
        # New prod to have clean avco report
        prod_avco = self.env['product.product'].create({
            "standard_price": 10.0,
            "list_price": 20.0,
            "uom_id": self.uom.id,
            "is_storable": True,
            'name': 'Avco Product',
            'categ_id': self.category_avco.id,
        })
        recs = self.env['stock.avco.report'].search([('product_id', '=', prod_avco.id)]).sorted('date, id')
        self.assertEqual(len(recs), 1)
        self._make_in_move(prod_avco, 1, 10)
        self._make_in_move(prod_avco, 1, 10)
        self._make_in_move(prod_avco, 1, 10)
        recs = self.env['stock.avco.report'].search([('product_id', '=', prod_avco.id)]).sorted('date, id')
        self.assertEqual(len(recs), 4)
        recs[-2:]._compute_cumulative_fields()
        self.assertEqual(recs[-1].total_quantity, 3)
        self.assertEqual(recs[-1].total_value, 30)

    def test_avco_report_quantity_uses_product_uom(self):
        """Ensure the AVCO report quantity is expressed in the product UoM."""
        product = self.product_avco
        product.uom_id = self.uom_pack_of_6
        self._make_in_move(product, 18, uom_id=self.uom.id)

        report_lines = self.env['stock.avco.report'].search([('product_id', '=', product.id)]).sorted('date, id')
        self.assertEqual(report_lines[-1].quantity, 3)
        self.assertEqual(report_lines[-1].added_value, 30)

    def test_avco_report_for_lot_valuated_product(self):
        """Ensure that the AVCO justification report for lot valuated
        product is accurate at all steps.
        """
        self.product_avco.write({
            'tracking': 'lot',
            'lot_valuated': True,
        })
        lot1, lot2 = self.env['stock.lot'].create([{
            'name': f'Lot{i}',
            'product_id': self.product_avco.id,
        } for i in range(0, 2)])
        self._make_in_move(self.product_avco, quantity=1, unit_cost=10, lot_ids=lot1)
        self._make_in_move(self.product_avco, quantity=1, unit_cost=20, lot_ids=lot2)
        self._make_out_move(self.product_avco, quantity=1, lot_ids=lot2)
        report_lines = self.env['stock.avco.report'].search([('product_id', '=', self.product_avco.id)]).sorted('date, id')[1:]
        self.assertEqual(report_lines[-1].avco_value, self.product_avco.standard_price)
        self.assertRecordValues(
            report_lines,
            [
                {'added_value': 10, 'total_quantity': 1, 'total_value': 10, 'avco_value': 10},
                {'added_value': 20, 'total_quantity': 2, 'total_value': 30, 'avco_value': 15},
                {'added_value': -20, 'total_quantity': 1, 'total_value': 10, 'avco_value': 10},
            ],
        )

    def test_avco_report_after_cost_method_change(self):
        """Ensure that the AVCO justification report for a product is accurate at all steps, even if
        the cost method changed after some moves.
        """

        product_avco = self.env['product.product'].create({
            'uom_id': self.uom.id,
            'is_storable': True,
            'name': "AVCO product",
            'standard_price': 10,
        })

        self._make_in_move(product_avco, quantity=10, unit_cost=10)
        self._make_out_move(product_avco, quantity=5)
        self._make_in_move(product_avco, quantity=10, unit_cost=25)
        self._make_out_move(product_avco, quantity=5)

        product_avco.write({'categ_id': self.category_avco.id})

        report_lines = self.env['stock.avco.report'].search([('product_id', '=', product_avco.id)]).sorted('date, id')[1:]

        self.assertEqual(report_lines[-1].avco_value, product_avco.standard_price)

        self.assertRecordValues(
            report_lines,
            [
                {'added_value': 100, 'total_quantity': 10, 'total_value': 100, 'avco_value': 10},
                {'added_value': -50, 'total_quantity': 5, 'total_value': 50, 'avco_value': 10},
                {'added_value': 250, 'total_quantity': 15, 'total_value': 300, 'avco_value': 20},
                {'added_value': -100, 'total_quantity': 10, 'total_value': 200, 'avco_value': 20},
            ]
        )

    def test_accounting_user_can_reopen_inventory_valuation_report_after_closing(self):
        """Ensure users with accounting privileges but not stock can reopen the Inventory Valuation
        report after closing, without triggering access errors on technical models.
        """

        accounting_user = self._create_new_internal_user(
            name='Accounting User',
            login='accounting_user',
            groups='account.group_account_manager',
        )
        accounting_user.write({
            'company_id': self.company.id,
            'company_ids': [Command.set(self.company.ids)],
        })

        self._make_in_move(self.product_standard, 10, unit_cost=10)
        self.company.with_user(accounting_user).action_close_stock_valuation(at_date=Date.today(), auto_post=True)
        report = self.env['stock_account.stock.valuation.report'].with_user(accounting_user)._get_report_data(date=Date.today())
        self.assertTrue(report)

    def test_avg_cost_partially_consigned(self):
        """Ensures the avg_cost is correctly computed when the product is partially
        consigned (the consigned products are not taken into account in the computation).
        """
        self._make_in_move(self.product_avco, 1, 10)
        self._make_in_move(self.product_avco, 1, 20, owner_id=self.vendor)
        self.assertEqual(self.product_avco.avg_cost, 10)

    def test_quants_values_partially_consigned(self):
        """Ensures the value of the quants are correctly computed when the product is partially
        consigned (the consigned products are not taken into account in the computation).
        """
        self._make_in_move(self.product_avco, 1, 10)
        self._make_in_move(self.product_avco, 1, 20, owner_id=self.vendor)
        quants = self.product_avco.stock_quant_ids
        regular_quant = quants.filtered(lambda q: q.location_id == self.stock_location and not q.owner_id)
        consigned_quant = quants.filtered(lambda q: q.location_id == self.stock_location and q.owner_id)
        self.assertEqual(regular_quant.value, 10)
        self.assertEqual(consigned_quant.value, 0)

    def test_standard_price_with_lot_valuated_fifo(self):
        lot_product = self.env['product.product'].create([
            {
                'name': 'Product LOT',
                'is_storable': True,
                'tracking': 'lot',
                'categ_id': self.category_fifo.id,
                'lot_valuated': True,
                'standard_price': 10,
            }
        ])

        lot = self.env['stock.lot'].create({
            'name': 'lot',
            'product_id': lot_product.id,
            'product_qty': 0,
            'total_value': 0,
            'standard_price': 5,
        })
        self.assertEqual(lot.standard_price, 5)

        # Move out to make product quantity negative
        move_out = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': lot_product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 30.0,
            'lot_ids': [Command.set([lot.id])],
        })
        move_out._action_confirm()
        move_out._action_assign()
        move_out.move_line_ids.quantity = 30.0
        move_out.picked = True
        move_out._action_done()

        # Purchase 1 unit
        move_in = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': lot_product.id,
            'product_uom': self.uom.id,
            'product_uom_qty': 1.0,
            'price_unit': 15.50,
            'lot_ids': [Command.set([lot.id])],
            'is_in': True,
        })
        move_in._action_confirm()
        move_in._action_assign()
        move_in.move_line_ids.quantity = 1.0
        move_in.picked = True
        move_in._action_done()

        # Old code would have set the standard price to the product's standard price (10)
        self.assertEqual(lot.standard_price, 5)

    def test_archived_location_valuation(self):
        # Ensure that an archive location is still considered as valued when computing the total_value and avg_cost
        location = self.env['stock.location'].create({
            'name': 'Sub Loc 1',
            'usage': 'internal',
            'location_id': self.stock_location.id,
        })
        # Receipt
        m1 = self._make_in_move(self.product_avco, 2, 10, location_dest_id=location.id)
        # Internal
        m2 = self._make_out_move(self.product_avco, 1, location_id=location.id, location_dest_id=self.stock_location.id)
        # Delivery
        m3 = self._make_out_move(self.product_avco, 1)

        # Archive receipt dest location
        location.active = False

        self.assertTrue(m1.is_in)
        self.assertFalse(m2.is_in or m2.is_out)
        self.assertTrue(m3.is_out)

        date_1 = Date.today() + timedelta(days=1)
        date_2 = Date.today() + timedelta(days=2)
        with freeze_time(date_2):
            # Check current values 2 days later
            self.assertEqual(self.product_avco.total_value, 10)
            self.assertEqual(self.product_avco.avg_cost, 10)

            # Check values 1 day after the moves
            self.assertEqual(self.product_avco.with_context(to_date=date_1).avg_cost, 10)
            self.assertEqual(self.product_avco.with_context(to_date=date_1).total_value, 10)

    def test_generate_entry_multi_company(self):
        """ Check that closing is correct (i.e. focuses only on main company) when multiple companies are selected
        """
        # 2 in @ 10 in main company
        self._make_in_move(self.product_avco_auto, 2, unit_cost=10)

        # 2 in @ 50 in other company
        self.product_avco_auto.with_company(self.other_company).categ_id.property_cost_method = 'average'
        self.product_avco_auto.with_company(self.other_company).categ_id.property_valuation = 'real_time'
        self._make_in_move(self.product_avco_auto, 2, unit_cost=50, company=self.other_company)

        # Bill 1 @ 10 in main company
        self._create_bill(self.product_avco_auto, 1, 10, post=True)

        # closing amount for self.company should be 20 (value in inventory in
        # self.company) - 10 (amount in stock valuation account in self.company) = 10
        closing = self.company.with_context(allowed_company_ids=[self.company.id, self.other_company.id]).action_close_stock_valuation()
        closing_lines = self.env['account.move'].browse(closing['res_id']).line_ids
        self.assertRecordValues(closing_lines.sorted('debit'), [
            {'account_id': self.product_avco_auto.categ_id.account_stock_variation_id.id, 'debit': 0, 'credit': 10},
            {'account_id': self.product_avco_auto.categ_id.property_stock_valuation_account_id.id, 'debit': 10, 'credit': 0}
        ])

    def test_cron_post_stock_valuation_domain(self):
        """ Cron must process daily/periodic every day and add monthly/periodic
        on the last day of the month, regardless of the valuation method.
        Manual companies must be skipped. The last day of the month is the one
        of the company timezone.
        """
        Company = self.env['res.company']
        daily_periodic, monthly_periodic, daily_realtime, manual_periodic, monthly_tokyo = Company.create([
            {
                'name': 'Daily Periodic',
                'inventory_period': 'daily',
                'inventory_valuation': 'periodic',
            },
            {
                'name': 'Monthly Periodic',
                'inventory_period': 'monthly',
                'inventory_valuation': 'periodic',
            },
            {
                'name': 'Daily Realtime',
                'inventory_period': 'daily',
                'inventory_valuation': 'real_time',
            },
            {
                'name': 'Manual Periodic',
                'inventory_period': 'manual',
                'inventory_valuation': 'periodic',
            },
            {
                'name': 'Monthly Tokyo',
                'inventory_period': 'monthly',
                'tz': 'Asia/Tokyo',  # UTC+9
            },
        ])

        called_ids = []

        def fake_close(records, auto_post=False):
            called_ids.append(records.id)
            return {'res_id': False}

        with patch.object(self.env.registry['res.company'], 'action_close_stock_valuation', fake_close):
            with freeze_time('2026-03-15'):
                called_ids.clear()
                Company._cron_post_stock_valuation()
                self.assertIn(daily_periodic.id, called_ids)
                self.assertNotIn(monthly_periodic.id, called_ids)
                self.assertIn(daily_realtime.id, called_ids)
                self.assertNotIn(manual_periodic.id, called_ids)

            with freeze_time('2026-03-31'):
                called_ids.clear()
                Company._cron_post_stock_valuation()
                self.assertIn(daily_periodic.id, called_ids)
                self.assertIn(monthly_periodic.id, called_ids)
                self.assertIn(daily_realtime.id, called_ids)
                self.assertNotIn(manual_periodic.id, called_ids)

            with freeze_time('2026-02-28'):
                called_ids.clear()
                Company._cron_post_stock_valuation()
                self.assertIn(daily_periodic.id, called_ids)
                self.assertIn(monthly_periodic.id, called_ids)
                self.assertIn(daily_realtime.id, called_ids)
                self.assertNotIn(manual_periodic.id, called_ids)

            with freeze_time('2026-03-30 16:00:00'):  # 2026-03-31 01:00 in Tokyo
                called_ids.clear()
                Company._cron_post_stock_valuation()
                self.assertIn(monthly_tokyo.id, called_ids)

            with freeze_time('2026-03-31 16:00:00'):  # 2026-04-01 01:00 in Tokyo
                called_ids.clear()
                Company._cron_post_stock_valuation()
                self.assertNotIn(monthly_tokyo.id, called_ids)

    def test_continental_closing_uses_company_fiscal_year(self):
        """ In continental perpetual valuation, the variation of an inventory
        adjustment made in June 2026 belongs to the 2026 fiscal year: with the
        company in UTC+9, a closing generated at 2026-12-31 20:00 UTC is already
        on the company's 2027-01-01 and has nothing to post for 2027. """
        self.env.company.tz = 'Asia/Tokyo'  # UTC+9
        self.account_stock_valuation.account_stock_expense_id = self.account_expense
        self._use_inventory_location_accounting()
        with freeze_time('2026-06-15 10:00:00'):
            self.env['stock.quant'].create({
                'product_id': self.product_standard_auto.id,
                'location_id': self.stock_location.id,
                'inventory_quantity': 1,
            }).action_apply_inventory()
        with freeze_time('2026-12-31 20:00:00'):  # 2027-01-01 05:00 in Tokyo
            with self.assertRaises(UserError):
                self._close()

    def test_closing_after_past_date_closing_uses_company_day(self):
        """ With the company in UTC-5, an inventory adjustment at 2026-06-30 20:00
        local time is posted by a closing at June 30, so the next closing has
        nothing left to post. """
        self.env.company.tz = 'America/Bogota'  # UTC-5
        self._use_inventory_location_accounting()
        with freeze_time('2026-07-01 01:00:00'):  # 2026-06-30 20:00 in Bogota
            self.env['stock.quant'].create({
                'product_id': self.product_standard.id,
                'location_id': self.stock_location.id,
                'inventory_quantity': 1,
            }).action_apply_inventory()
        with freeze_time('2026-07-03 12:00:00'):
            self._close(at_date=date(2026, 6, 30))
            with self.assertRaises(UserError):
                self._close()

    def test_generate_entry_branch_correct_account(self):
        """ When generating entry on a branch and the main company is also selected, the account move is
        linked to the branch
        """
        # Unbilled inventory move in branch
        self.product_avco_auto.with_company(self.branch).categ_id.property_cost_method = 'average'
        self.product_avco_auto.with_company(self.branch).categ_id.property_valuation = 'real_time'
        self._make_in_move(self.product_avco_auto, 2, unit_cost=50, company=self.branch)

        # generate entry on branch with main comp also selected
        closing = self.branch.with_context(allowed_company_ids=[self.branch.id, self.company.id]).action_close_stock_valuation()
        closing_lines = self.env['account.move'].browse(closing['res_id']).line_ids
        self.assertEqual(closing_lines.move_id.company_id.id, self.branch.id)

    def test_generate_entry_branch_correct_account_on_closing(self):
        """ When generating the closing move on a branch via cron,
        the account move should be linked to the branch
        """
        self.env.company.inventory_valuation = 'periodic'
        self.env.company.inventory_period = 'daily'
        self.branch.inventory_valuation = 'periodic'
        self.branch.inventory_period = 'daily'
        self.env['res.company']._cron_post_stock_valuation()

        # Unbilled inventory move in branch
        self.product_avco_auto.with_company(self.branch).categ_id.property_cost_method = 'average'
        self.product_avco_auto.with_company(self.branch).categ_id.property_valuation = 'real_time'
        self._make_in_move(self.product_avco_auto, 2, unit_cost=50, company=self.branch)

        # generate entry with closing
        prev_moves = self.env['account.move'].search([])
        self.env['res.company']._cron_post_stock_valuation()
        closing_moves = self.env['account.move'].search([]) - prev_moves
        self.assertEqual(len(closing_moves), 1)
        self.assertEqual(closing_moves.company_id.id, self.branch.id)

    def test_multi_company_valuation(self):
        self.category_fifo.with_company(self.branch).write({
            'property_cost_method': 'fifo',
        })
        self.product_fifo.write({
            'tracking': 'lot',
            'lot_valuated': True,
            'standard_price': 10,
        })
        branch_warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.branch.id)], limit=1)
        branch_stock_location = branch_warehouse.lot_stock_id
        lot = self.env['stock.lot'].create({
            'name': 'Lot 1',
            'product_id': self.product_fifo.id,
            'lot_valuated': True,
        })
        self._make_in_move(
            product=self.product_fifo,
            quantity=1.0,
            unit_cost=100,
            location_dest_id=branch_stock_location.id,
            company=self.branch,
            lot_ids=lot,
            create_picking=True,
        )
        self.assertEqual(lot.with_company(self.branch).standard_price, 100.00)
        lot_multi_company = lot.with_context(allowed_company_ids=[self.env.company.id, self.branch.id])
        self.assertEqual(lot_multi_company.with_company(self.env.company).total_value, 100.00)

    def test_cron_generate_entry_multi_company(self):
        """ Check that in periodic, the closing entry generated by the cron is correct with multi-company.
        And that there is no traceback if one of the companies has no closing move to create.
        """
        self.env.company.inventory_valuation = 'periodic'
        self.env.company.inventory_period = 'daily'
        self.other_company.inventory_valuation = 'periodic'
        self.other_company.inventory_period = 'daily'
        no_move_company = self._create_company(name="No Move Company")
        no_move_company.inventory_valuation = 'periodic'
        no_move_company.inventory_period = 'daily'

        self.product_standard.with_company(self.other_company).standard_price = 30

        # 1 in @ 10 in main company
        self._make_in_move(self.product_standard, 1, unit_cost=10)

        # 1 in @ 30 in other company
        self._make_in_move(self.product_standard, 1, unit_cost=30, company=self.other_company)

        prev_moves = self.env['account.move'].search([])
        self.env['res.company']._cron_post_stock_valuation()
        closing_moves = self.env['account.move'].search([]) - prev_moves
        closing_move_main = closing_moves.filtered(lambda m: m.company_id == self.env.company)
        closing_move_other = closing_moves.filtered(lambda m: m.company_id == self.other_company)

        self.assertRecordValues(closing_move_main.line_ids.sorted('balance'), [
            {'account_id': self.product_standard.categ_id.account_stock_variation_id.id,            'debit': 0.0, 'credit': 10.0},
            {'account_id': self.product_standard.categ_id.property_stock_valuation_account_id.id,   'debit': 10.0, 'credit': 0.0}
        ])
        self.assertRecordValues(closing_move_other.line_ids.sorted('balance'), [
            {'account_id': self.product_standard.with_company(self.other_company).categ_id.account_stock_variation_id.id,            'debit': 0.0, 'credit': 30.0},
            {'account_id': self.product_standard.with_company(self.other_company).categ_id.property_stock_valuation_account_id.id,   'debit': 30, 'credit': 0.0}
        ])

    def test_update_standard_price_with_limited_access_users(self):
        """ Ensure that custom record rules do not impact the standard_price compute """
        product = self.product_fifo
        product.standard_price = 1.0

        # Create Location B
        location_b = self.env['stock.location'].create({
            'name': 'Location B',
            'usage': 'internal',
            'location_id': self.stock_location.id,
        })

        self.env['stock.quant']._update_available_quantity(product, self.stock_location, 10.0)
        self.env['stock.quant']._update_available_quantity(product, location_b, 100.0)

        self.assertEqual(product.total_value, 110)

        # Create a record rule so that inventory user doesn't have access to StockQuant records in location B
        self.env['ir.rule'].create({
            'name': 'Forbid Quant Access of Location B for Inventory Users',
            'model_id': self.env['ir.model']._get_id('stock.quant'),
            'domain_force': f"[('location_id', '!=', {location_b.id})]",
            'groups': [Command.set(self.env.ref('stock.group_stock_user').ids)],
        })

        # Quantity accessible to the user
        self.assertEqual(product.with_user(self.inventory_user).qty_available, 10)
        # Full value in the company
        self.assertEqual(product.with_user(self.inventory_user).total_value, 110)

        # Out move of 1 by inventory user
        self._make_out_move(product, 1, user=self.inventory_user)

        # Ensure that we didn't do 109 / 9 to compute the price
        self.assertEqual(product.standard_price, 1.0)

        # Ensure a non-sudo valuation-context qty_available read does not poison sudo _update_standard_price
        self.env.invalidate_all()
        self.assertEqual(product.with_user(self.inventory_user)._with_valuation_context().qty_available, 9)
        product.with_user(self.inventory_user)._update_standard_price()
        self.assertEqual(product.standard_price, 1.0)

    def test_fifo_standard_price_multicompany_and_duplicate_cids(self):
        """Ensure outgoing FIFO moves neither leak other companies' stock value
        nor multiply total_value when duplicate company IDs appear in allowed_company_ids.
        """
        product = self.product_fifo
        self.other_company.currency_id = self.env.company.currency_id
        product.with_company(self.other_company).categ_id.property_cost_method = 'fifo'

        self._make_in_move(product, 2, unit_cost=10.0, company=self.env.company)
        self._make_in_move(product, 5, unit_cost=1000.0, company=self.other_company)

        multi_ctx_product = product.with_context(
            allowed_company_ids=[self.env.company.id, self.env.company.id]
        ).with_company(self.env.company)
        self.assertEqual(multi_ctx_product.total_value, 20.0)

        out_move = self.env['stock.move'].with_context(
            allowed_company_ids=[self.env.company.id, self.env.company.id, self.other_company.id]
        ).with_company(self.env.company).create({
            'product_id': product.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_uom_qty': 1.0,
            'product_uom': product.uom_id.id,
            'company_id': self.env.company.id,
            'picked': True,
        })
        out_move._action_confirm()
        out_move.quantity = 1.0
        out_move.picked = True
        out_move._action_done()

        self.assertEqual(out_move.value, 10.0)
        self.assertEqual(product.with_company(self.env.company).standard_price, 10.0)
        self.assertEqual(product.with_company(self.other_company).standard_price, 1000.0)

        lot_product = self.env['product.product'].create({
            'name': 'FIFO Lot Product',
            'is_storable': True,
            'tracking': 'lot',
            'lot_valuated': True,
            'categ_id': product.categ_id.id,
        })
        lot = self.env['stock.lot'].create({
            'name': 'LOT-DUP-CIDS',
            'product_id': lot_product.id,
            'company_id': False,
        })
        lot.with_company(self.env.company).standard_price = 10.0
        supp_loc = self.env.ref('stock.stock_location_suppliers')
        in_lot_move = self.env['stock.move'].with_company(self.env.company).create({
            'product_id': lot_product.id,
            'location_id': supp_loc.id,
            'location_dest_id': self.stock_location.id,
            'product_uom_qty': 2.0,
            'product_uom': lot_product.uom_id.id,
            'company_id': self.env.company.id,
        })
        in_lot_move._action_confirm()
        in_lot_move.move_line_ids.unlink()
        self.env['stock.move.line'].with_company(self.env.company).create({
            'move_id': in_lot_move.id,
            'product_id': lot_product.id,
            'product_uom_id': lot_product.uom_id.id,
            'quantity': 2.0,
            'lot_id': lot.id,
            'location_id': supp_loc.id,
            'location_dest_id': self.stock_location.id,
            'company_id': self.env.company.id,
        })
        in_lot_move.picked = True
        in_lot_move._action_done()
        multi_ctx_lot = lot.with_context(
            allowed_company_ids=[self.env.company.id, self.env.company.id]
        ).with_company(self.env.company)
        self.assertEqual(multi_ctx_lot.total_value, 20.0)

    def test_report_includes_account_with_zero_qty_products_but_non_zero_balance(self):
        """
        Verify that the valuation report includes accounts that have non-zero
        accounting balances, even if all products associated with those accounts
        have zero quantity available.
        """
        # Ensure we are in a clean state regarding locations
        valued_locations = self.env['stock.location'].with_context(active_test=False).search(
            [('is_valued_internal', '=', True)]
        )
        self.assertTrue(valued_locations, "Should have at least one valued location")

        # Create two valuation accounts
        account_a = self.env['account.account'].create({
            'name': 'Valuation Account A',
            'code': 'VAL.A',
            'account_type': 'asset_current',
            'reconcile': True,
        })
        account_b = self.env['account.account'].create({
            'name': 'Valuation Account B',
            'code': 'VAL.B',
            'account_type': 'asset_current',
            'reconcile': True,
        })

        # Create two categories, one for each account
        categ_a = self.env['product.category'].create({
            'name': 'Category A',
            'property_valuation': 'real_time',
            'property_cost_method': 'fifo',
            'property_stock_valuation_account_id': account_a.id,
        })
        categ_b = self.env['product.category'].create({
            'name': 'Category B',
            'property_valuation': 'real_time',
            'property_cost_method': 'fifo',
            'property_stock_valuation_account_id': account_b.id,
        })

        # Create products
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'is_storable': True,
            'categ_id': categ_a.id,
        })
        product_b = self.env['product.product'].create({
            'name': 'Product B',
            'is_storable': True,
            'categ_id': categ_b.id,
        })

        # 1. Product A has inventory (Account A)
        self._make_in_move(product_a, 10, unit_cost=10)
        # Ensure qty_available is computed in the correct context
        self.assertEqual(product_a.with_context(location=valued_locations.ids).qty_available, 10)

        # 2. Product B has zero quantity but a non-zero accounting balance (Account B)
        journal = self.env['account.journal'].search([('type', '=', 'general'), ('company_id', '=', self.env.company.id)], limit=1)
        counterpart_account = self.env.company.account_journal_suspense_account_id or account_a

        self.env['account.move'].create({
            'journal_id': journal.id,
            'line_ids': [
                (0, 0, {
                    'name': 'Simulated discrepancy',
                    'account_id': account_b.id,
                    'debit': 100,
                    'credit': 0,
                }),
                (0, 0, {
                    'name': 'Counterpart',
                    'account_id': counterpart_account.id,
                    'debit': 0,
                    'credit': 100,
                }),
            ]
        }).action_post()

        self.assertEqual(product_b.with_context(location=valued_locations.ids).qty_available, 0)

        # Get report data
        report_data = self.env['stock_account.stock.valuation.report'].with_company(self.env.company)._get_report_data()

        # Check that both accounts are in the report
        account_ids_in_report = report_data['accounts_by_id'].keys()
        self.assertIn(account_a.id, account_ids_in_report, "Account A should be in the report (has qty)")
        self.assertIn(account_b.id, account_ids_in_report, f"Account B (ID {account_b.id}) should be in the report (has balance but 0 qty). Found accounts: {list(account_ids_in_report)}")

        # Specifically, check initial_balance or ending_stock for Account B
        initial_balance = report_data['initial_balance']
        self.assertEqual(initial_balance['lines_by_account_id'][account_b.id]['value'], 100,
                         "Account B should show its 100 balance in the report data")

    def test_multi_company_fifo_costing_isolation(self):
        """
        Test that an outgoing move in Company B does not use the incoming
        move cost (get_last_in) from Company A for a FIFO product.
        """
        self.product_fifo.company_id = False
        self.product_fifo.categ_id.with_company(self.other_company).property_cost_method = 'fifo'

        self.product_fifo.with_company(self.other_company).standard_price = 0.0

        move_in_a = self._make_in_move(
            product=self.product_fifo,
            quantity=10.0,
            unit_cost=50.0,
            company=self.company
        )
        self.assertEqual(move_in_a.price_unit, 50.0)

        # Make sure only one company is in the allowed_company_ids
        product = self.product_fifo.with_company(self.other_company).with_context(allowed_company_ids=[self.other_company.id])

        product._update_standard_price()

        # Company B should not have the cost from Company A, so the standard_price should remain 0.0
        self.assertEqual(product.standard_price, 0.0)

    def test_multi_company_fifo_stack_isolation(self):
        """ Check that when multiple companies are selected, the fifo logic only uses moves
        from the main company to compute the value of the outgoing move
        """
        self.product_fifo.categ_id.with_company(self.other_company).property_cost_method = 'fifo'

        self._make_in_move(product=self.product_fifo, quantity=10.0, unit_cost=200.0, company=self.company)
        self._make_in_move(product=self.product_fifo, quantity=10.0, unit_cost=100.0, company=self.other_company)

        other_warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.other_company.id)], limit=1)
        out_move = self.env['stock.move'].create({
            'product_id': self.product_fifo.id,
            'location_id': other_warehouse.lot_stock_id.id,
            'location_dest_id': self.customer_location.id,
            'product_uom_qty': 1,
            'company_id': self.other_company.id,
        })
        out_move_with_comp = out_move.with_company(self.other_company).with_context(allowed_company_ids=[self.other_company.id, self.company.id])
        out_move_with_comp._action_confirm()
        out_move_with_comp._action_assign()
        out_move_with_comp.move_line_ids.quantity = 1.0
        out_move_with_comp.picked = True
        out_move_with_comp._action_done()

        self.assertEqual(out_move_with_comp.value, 100)

    def test_standard_price_in_qty_history_report_after_recount(self):
        """Ensure the quantity history report reflects the product's standard price
        when inventory is recounted at a date preceding the product's creation."""
        product_standard = self.env['product.template'].create({
            **self.product_common_vals,
            'name': 'Standard Product',
            'categ_id': self.category_standard.id,
        }).product_variant_id  # Creating via product template for creation of product.value None -> 0.0
        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': product_standard.id,
            'inventory_quantity': 10,
            'location_id': self.stock_location.id,
        })._apply_inventory(Datetime.to_datetime('2026-07-01'))
        action = self.env['stock.quantity.history'].create({'inventory_datetime': Datetime.to_datetime('2026-07-02')}).open_at_date()
        products = self.env[action['res_model']].with_context(action['context']).search(action['domain'])
        self.assertRecordValues(
            products & product_standard,
            [{
                'standard_price': 10,
                'qty_available': 10,
                'total_value': 100,
                'avg_cost': 10
            }],
        )

    def test_avco_valuation_multicompany(self):
        """
        Test that changing values manually for an AVCO product in different companies results
        in the correct total value when the product is viewed in a single or multi-company context.
        """
        product_avco = self.product_avco
        now = Datetime.now()

        c1 = self.env.company
        c2 = self.env['res.company'].create({'name': 'Test Company'})
        c1_stock_loc = self.warehouse.lot_stock_id
        c2_stock_loc = self.env['stock.warehouse'].search([('company_id', '=', c2.id)], limit=1).lot_stock_id
        product_company1 = product_avco.with_context(allowed_company_ids=[c1.id])
        product_company2 = product_avco.with_context(allowed_company_ids=[c2.id])

        # Change cost manually and create stock move for each company
        with freeze_time(now + timedelta(minutes=1)):
            product_company1.standard_price = 10
        with freeze_time(now + timedelta(minutes=2)):
            self._make_in_move(product_company1, 2.0, company=c1, location_id=self.supplier_location.id, location_dest_id=c1_stock_loc.id)
        with freeze_time(now + timedelta(minutes=3)):
            product_company2.standard_price = 50
        with freeze_time(now + timedelta(minutes=4)):
            self._make_in_move(product_company2, 1.0, company=c2, location_id=self.supplier_location.id, location_dest_id=c2_stock_loc.id)

        self.assertRecordValues(product_company1, [{
            'total_value': 20,
            'qty_available': 2,
            'avg_cost': 10,
        }])
        self.assertRecordValues(product_company2, [{
            'total_value': 50,
            'qty_available': 1,
            'avg_cost': 50,
        }])
        product_companies = product_avco.with_context(allowed_company_ids=[c1.id, c2.id])
        product_companies.invalidate_recordset(fnames=['total_value'])
        self.assertRecordValues(product_companies, [{
            'total_value': 70,  # sum of both total_values
            'qty_available': 3,
            'avg_cost': 23.33,
        }])
