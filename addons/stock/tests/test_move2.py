# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta

from odoo.addons.stock.tests.common import TestStockCommon
from odoo.exceptions import UserError

from odoo import Command
from odoo.tests import tagged, Form
from odoo.tools import float_is_zero, float_compare

from datetime import datetime
from dateutil.relativedelta import relativedelta


class TestPickShip(TestStockCommon):
    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'stock.group_stock_manager',  # FIXME: stock.group_stock_user
    )

    _test_user_name = 'Test Product Manager'

    def create_pick_ship(self):
        picking_client = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })

        dest = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 10,
            'uom_id': self.productA.uom_id.id,
            'picking_id': picking_client.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'state': 'waiting',
            'procure_method': 'make_to_order',
        })

        picking_pick = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.pack_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })

        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 10,
            'uom_id': self.productA.uom_id.id,
            'picking_id': picking_pick.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.pack_location.id,
            'move_dest_ids': [Command.link(dest.id)],
            'state': 'confirmed',
        })
        return picking_pick, picking_client

    def create_pick_pack_ship(self):
        picking_ship = self.env['stock.picking'].create({
            'location_id': self.output_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })

        ship = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 1,
            'uom_id': self.productA.uom_id.id,
            'picking_id': picking_ship.id,
            'location_id': self.output_location.id,
            'location_dest_id': self.customer_location.id,
        })

        picking_pack = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.output_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })

        pack = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 1,
            'uom_id': self.productA.uom_id.id,
            'picking_id': picking_pack.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.output_location.id,
            'move_dest_ids': [Command.link(ship.id)],
        })

        picking_pick = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.pack_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })

        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 1,
            'uom_id': self.productA.uom_id.id,
            'picking_id': picking_pick.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.pack_location.id,
            'move_dest_ids': [Command.link(pack.id)],
            'state': 'confirmed',
        })
        return picking_pick, picking_pack, picking_ship

    def test_unreserve_only_required_quantity(self):
        product_unreserve = self.env['product.product'].create({
            'name': 'product unreserve',
            'is_storable': True,
        })
        self.env['stock.quant']._update_available_quantity(product_unreserve, self.stock_location, 4.0)
        quants = self.env['stock.quant']._gather(product_unreserve, self.stock_location, strict=True)
        self.assertEqual(quants[0].reserved_quantity, 0)
        move = self.MoveObj.create({
            'product_id': product_unreserve.id,
            'product_uom_qty': 3,
            'uom_id': product_unreserve.uom_id.id,
            'state': 'confirmed',
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        move._action_assign()
        self.assertEqual(quants[0].reserved_quantity, 3)
        move_2 = self.MoveObj.create({
            'product_id': product_unreserve.id,
            'product_uom_qty': 2,
            'quantity': 2,
            'uom_id': product_unreserve.uom_id.id,
            'state': 'confirmed',
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        move_2._action_assign()
        move_2.picked = True
        move_2._action_done()
        quants = self.env['stock.quant']._gather(product_unreserve, self.stock_location, strict=True)
        self.assertEqual(quants[0].reserved_quantity, 2)


    def test_mto_moves(self):
        """
            10 in stock, do pick->ship and check ship is assigned when pick is done, then backorder of ship
        """
        picking_pick, picking_client = self.create_pick_ship()

        # make some stock
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)
        picking_pick.action_assign()
        picking_pick.move_ids[0].move_line_ids[0].quantity = 10.0
        picking_pick.move_ids[0].picked = True
        picking_pick._action_done()

        self.assertEqual(picking_client.state, 'assigned', 'The state of the client should be assigned')

        # Now partially transfer the ship
        picking_client.move_ids[0].move_line_ids[0].quantity = 5
        picking_client.move_ids[0].picked = True
        picking_client._action_done()  # no new in order to create backorder

        backorder = self.env['stock.picking'].search([('backorder_id', '=', picking_client.id)])
        self.assertEqual(backorder.state, 'confirmed', 'Backorder should be waiting for reservation')

    def test_mto_to_mts(self):
        """ 10 in stock, create pick and ship, change destination of pick, ship should become MTS
        """
        picking_pick, picking_ship = self.create_pick_ship()
        self.env['stock.quant'].create({
            'product_id': self.productA.id,
            'location_id': self.stock_location.id,
            'quantity': 10
        })
        (picking_pick + picking_ship).action_assign()
        self.assertEqual(picking_pick.state, 'assigned')
        self.assertEqual(picking_ship.state, 'waiting')
        self.assertEqual(picking_ship.move_ids.procure_method, 'make_to_order')
        picking_pick.location_dest_id = self.output_location
        picking_pick.move_ids.location_dest_id = self.output_location
        picking_pick.move_ids.picked = True
        picking_pick.button_validate()
        self.assertEqual(picking_pick.state, 'done')
        self.assertEqual(picking_ship.state, 'confirmed')
        # ship source location remains unchanged
        self.assertEqual(picking_ship.location_id.id, self.pack_location.id)
        self.assertEqual(picking_ship.move_ids.procure_method, 'make_to_stock')

    def test_mto_to_mts_2(self):
        """
            10 in stock, create pick and ship, cancel pick, ship should become MTS
        """
        picking_pick, picking_ship = self.create_pick_ship()
        self.env['stock.quant'].create({
            'product_id': self.productA.id,
            'location_id': self.stock_location.id,
            'quantity': 10
        })
        (picking_pick + picking_ship).action_assign()
        self.assertEqual(picking_pick.state, 'assigned')
        self.assertEqual(picking_ship.state, 'waiting')
        self.assertEqual(picking_ship.move_ids.procure_method, 'make_to_order')
        # this prevents cancel of ship move
        picking_pick.move_ids.propagate_cancel = False
        picking_pick.action_cancel()
        self.assertEqual(picking_pick.state, 'cancel')
        self.assertEqual(picking_ship.state, 'confirmed')
        self.assertEqual(picking_ship.move_ids.procure_method, 'make_to_stock')

    def test_mto_to_mts_3(self):
        """
            10 in stock, create pick and ship, change source of ship, ship should become MTS
        """
        picking_pick, picking_ship = self.create_pick_ship()
        self.env['stock.quant'].create({
            'product_id': self.productA.id,
            'location_id': self.stock_location.id,
            'quantity': 10
        })
        (picking_pick + picking_ship).action_assign()
        self.assertEqual(picking_pick.state, 'assigned')
        self.assertEqual(picking_ship.state, 'waiting')
        self.assertEqual(picking_ship.move_ids.procure_method, 'make_to_order')
        picking_ship.location_id = self.output_location
        picking_ship.move_ids.location_id = self.output_location
        picking_pick.move_ids.picked = True
        picking_pick.button_validate()
        self.assertEqual(picking_pick.state, 'done')
        self.assertEqual(picking_ship.state, 'confirmed')
        # pick destination location remains unchanged
        self.assertEqual(picking_pick.location_dest_id.id, self.pack_location.id)
        self.assertEqual(picking_ship.move_ids.procure_method, 'make_to_stock')

    def test_mto_moves_transfer(self):
        """
            10 in stock, 5 in pack.  Make sure it does not assign the 5 pieces in pack
        """
        picking_pick, picking_client = self.create_pick_ship()
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)
        self.env['stock.quant']._update_available_quantity(self.productA, self.pack_location, 5.0)

        self.assertEqual(len(self.env['stock.quant']._gather(self.productA, self.stock_location)), 1.0)
        self.assertEqual(len(self.env['stock.quant']._gather(self.productA, self.pack_location)), 1.0)

        (picking_pick + picking_client).action_assign()

        move_pick = picking_pick.move_ids
        move_cust = picking_client.move_ids
        self.assertEqual(move_pick.state, 'assigned')
        self.assertEqual(picking_pick.state, 'assigned')
        self.assertEqual(move_cust.state, 'waiting')
        self.assertEqual(picking_client.state, 'waiting', 'The picking should not assign what it does not have')
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.stock_location), 0.0)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 5.0)

        move_pick.move_line_ids[0].quantity = 10.0
        move_pick.picked = True
        picking_pick._action_done()

        self.assertEqual(move_pick.state, 'done')
        self.assertEqual(picking_pick.state, 'done')
        self.assertEqual(move_cust.state, 'assigned')
        self.assertEqual(picking_client.state, 'assigned', 'The picking should not assign what it does not have')
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.stock_location), 0.0)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 5.0)
        self.assertEqual(sum(self.env['stock.quant']._gather(self.productA, self.stock_location).mapped('quantity')), 0.0)
        self.assertEqual(len(self.env['stock.quant']._gather(self.productA, self.pack_location)), 1.0)

    def test_mto_moves_return(self):
        picking_pick, picking_client = self.create_pick_ship()
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)

        picking_pick.action_assign()
        picking_pick.move_ids[0].move_line_ids[0].quantity = 10.0
        picking_pick.move_ids[0].picked = True
        picking_pick._action_done()
        self.assertEqual(picking_pick.state, 'done')
        self.assertEqual(picking_client.state, 'assigned')

        # return a part of what we've done
        return_pick = picking_pick._create_return()
        return_pick.move_ids[0].product_uom_qty = 2.0
        return_pick.button_validate()
        # the client move only loses the quantity that was returned
        self.assertEqual(picking_client.move_ids.quantity, 8.0)
        self.assertEqual(return_pick.move_ids.quantity, 2.0)

    def test_mto_moves_extra_qty(self):
        """ Ensure that a move in MTO will support an extra quantity. The extra
        move should be created in MTS even if the initial move is in MTO so that
        it won't trigger the rules. The extra move will then be merge back to the
        initial move.
        """
        picking_pick, picking_client = self.create_pick_ship()
        self.productA.route_ids = [Command.link(self.route_mto.id)]
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)
        picking_pick.action_assign()
        picking_pick.move_ids[0].move_line_ids[0].quantity = 15.0
        picking_pick.move_ids[0].picked = True
        picking_pick._action_done()
        self.assertEqual(picking_pick.state, 'done')
        self.assertEqual(picking_client.state, 'assigned')

        picking_client.move_ids[0].move_line_ids[0].quantity = 15.0
        picking_client.move_ids[0].picked = True
        picking_client.move_ids._action_done()
        self.assertEqual(len(picking_client.move_ids), 1)
        move = picking_client.move_ids
        self.assertEqual(move.procure_method, 'make_to_order')
        self.assertEqual(move.product_uom_qty, 10.0)
        self.assertEqual(move.quantity, 15.0)

    def test_mto_moves_return_extra(self):
        picking_pick, picking_client = self.create_pick_ship()
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)

        picking_pick.action_assign()
        picking_pick.move_ids[0].move_line_ids[0].quantity = 10.0
        picking_pick.move_ids[0].picked = True
        picking_pick._action_done()
        self.assertEqual(picking_pick.state, 'done')
        self.assertEqual(picking_client.state, 'assigned')

        # return more than we've done
        return_pick = picking_pick._create_return()
        return_pick.move_ids[0].product_uom_qty = 12.0
        picking_client.do_unreserve()
        return_pick.action_assign()

        # Verify the extra move has been merged with the original move
        self.assertAlmostEqual(return_pick.move_ids.product_uom_qty, 12.0)
        self.assertAlmostEqual(return_pick.move_ids.quantity, 10.0)

    def test_mto_resupply_cancel_ship(self):
        """ This test simulates a pick pack ship with a resupply route
        set. Pick and pack are validated, ship is cancelled. This test
        ensure that new picking are not created from the cancelled
        ship after the scheduler task. The supply route is only set in
        order to make the scheduler run without mistakes (no next
        activity).
        """
        picking_pick, picking_pack, picking_ship = self.create_pick_pack_ship()
        warehouse_1 = self.warehouse_1
        warehouse_1.delivery_steps = 'pick_pack_ship'
        warehouse_2 = self.env['stock.warehouse'].sudo().create({
            'name': 'Small Warehouse',
            'code': 'SWH'
        })
        warehouse_1.resupply_wh_ids = [Command.set([warehouse_2.id])]
        resupply_route = self.env['stock.route'].search([('supplier_wh_id', '=', warehouse_2.id), ('supplied_wh_id', '=', warehouse_1.id)])
        self.assertTrue(resupply_route)
        self.productA.route_ids = [Command.set([resupply_route.id, self.route_mto.id])]

        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)

        picking_pick.action_assign()
        picking_pick.move_ids[0].move_line_ids[0].quantity = 10.0
        picking_pick.move_ids[0].picked = True
        picking_pick._action_done()

        picking_pack.action_assign()
        picking_pack.move_ids[0].move_line_ids[0].quantity = 10.0
        picking_pack.move_ids[0].picked = True
        picking_pack._action_done()

        picking_ship.action_cancel()
        picking_ship.move_ids.procure_method = 'make_to_order'

        self.env['stock.rule'].run_scheduler()
        next_activity = self.env['mail.activity'].search([('res_model', '=', 'product.template'), ('res_id', '=', self.productA.product_tmpl_id.id)])
        self.assertEqual(picking_ship.state, 'cancel')
        self.assertFalse(next_activity, 'If a next activity has been created if means that scheduler failed\
        and the end of this test do not have sense.')
        self.assertEqual(len(picking_ship.move_ids.mapped('move_orig_ids')), 0,
        'Scheduler should not create picking pack and pick since ship has been manually cancelled.')

    def test_no_backorder_1(self):
        """ Check the behavior of doing less than asked in the picking pick and chosing not to
        create a backorder. In this behavior, the second picking should obviously only be able to
        reserve what was brought, but its initial demand should stay the same and the system will
        ask the user will have to consider again if he wants to create a backorder or not.
        """
        picking_pick, picking_client = self.create_pick_ship()

        # make some stock
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)
        picking_pick.action_assign()
        picking_pick.move_ids[0].move_line_ids[0].quantity = 5.0
        picking_pick.move_ids[0].picked = True

        # create a backorder
        picking_pick._action_done()
        picking_pick_backorder = self.env['stock.picking'].search([('backorder_id', '=', picking_pick.id)])
        self.assertEqual(picking_pick_backorder.state, 'confirmed')
        self.assertEqual(picking_pick_backorder.move_ids.product_qty, 5.0)

        self.assertEqual(picking_client.state, 'assigned')

        # cancel the backorder
        picking_pick_backorder.action_cancel()
        self.assertEqual(picking_client.state, 'assigned')

    def test_edit_done_chained_move(self):
        """ Let’s say two moves are chained: the first is done and the second is assigned.
        Editing the move line of the first move should impact the reservation of the second one.
        """
        picking_pick, picking_client = self.create_pick_ship()

        # make some stock
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)
        picking_pick.action_assign()
        picking_pick.move_ids[0].move_line_ids[0].quantity = 10.0
        picking_pick.move_ids[0].picked = True
        picking_pick._action_done()

        self.assertEqual(picking_pick.state, 'done', 'The state of the pick should be done')
        self.assertEqual(picking_client.state, 'assigned', 'The state of the client should be assigned')
        self.assertEqual(picking_pick.move_ids.quantity, 10.0, 'Wrong quantity for pick move')
        self.assertEqual(picking_client.move_ids.product_qty, 10.0, 'Wrong initial demand for client move')
        self.assertEqual(picking_client.move_ids.quantity, 10.0, 'Wrong quantity already reserved for client move')

        picking_pick.move_ids[0].move_line_ids[0].quantity = 5.0
        self.assertEqual(picking_pick.state, 'done', 'The state of the pick should be done')
        self.assertEqual(picking_client.state, 'assigned', 'The state of the client should be partially available')
        self.assertEqual(picking_pick.move_ids.quantity, 5.0, 'Wrong quantity for pick move')
        self.assertEqual(picking_client.move_ids.product_qty, 10.0, 'Wrong initial demand for client move')
        self.assertEqual(picking_client.move_ids.quantity, 5.0, 'Wrong quantity already reserved for client move')

        # Check if run action_assign does not crash
        picking_client.action_assign()

    def test_edit_done_chained_move_with_lot(self):
        """ Let’s say two moves are chained: the first is done and the second is assigned.
        Editing the lot on the move line of the first move should impact the reservation of the second one.
        """
        self.productA.tracking = 'lot'
        lot1 = self.env['stock.lot'].create({
            'name': 'lot1',
            'product_id': self.productA.id,
        })
        lot2 = self.env['stock.lot'].create({
            'name': 'lot2',
            'product_id': self.productA.id,
        })
        picking_pick, picking_client = self.create_pick_ship()

        # make some stock
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)
        picking_pick.action_assign()
        picking_pick.move_ids[0].move_line_ids[0].write({
            'quantity': 10.0,
            'lot_id': lot1.id,
        })
        picking_pick.move_ids[0].picked = True
        picking_pick._action_done()

        self.assertEqual(picking_pick.state, 'done', 'The state of the pick should be done')
        self.assertEqual(picking_client.state, 'assigned', 'The state of the client should be assigned')
        self.assertEqual(picking_pick.move_ids.quantity, 10.0, 'Wrong quantity for pick move')
        self.assertEqual(picking_client.move_ids.product_qty, 10.0, 'Wrong initial demand for client move')
        self.assertEqual(picking_client.move_ids.move_line_ids.lot_id, lot1, 'Wrong lot for client move line')
        self.assertEqual(picking_client.move_ids.quantity, 10.0, 'Wrong quantity already reserved for client move')

        picking_pick.move_ids[0].move_line_ids[0].lot_id = lot2.id
        self.assertEqual(picking_pick.state, 'done', 'The state of the pick should be done')
        self.assertEqual(picking_client.state, 'assigned', 'The state of the client should be partially available')
        self.assertEqual(picking_pick.move_ids.quantity, 10.0, 'Wrong quantity for pick move')
        self.assertEqual(picking_client.move_ids.product_qty, 10.0, 'Wrong initial demand for client move')
        self.assertEqual(picking_client.move_ids.move_line_ids.lot_id, lot2, 'Wrong lot for client move line')
        self.assertEqual(picking_client.move_ids.quantity, 10.0, 'Wrong quantity already reserved for client move')

        # Check if run action_assign does not crash
        picking_client.action_assign()

    def test_chained_move_with_uom(self):
        """ Create pick ship with a different uom than the once used for quant.
        Check that reserved quantity and flow work correctly.
        """
        picking_client = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        dest = self.MoveObj.create({
            'product_id': self.gB.id,
            'product_uom_qty': 5,
            'uom_id': self.uom_kg.id,
            'picking_id': picking_client.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'state': 'waiting',
        })

        picking_pick = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.pack_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })

        self.MoveObj.create({
            'product_id': self.gB.id,
            'product_uom_qty': 5,
            'uom_id': self.uom_kg.id,
            'picking_id': picking_pick.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.pack_location.id,
            'move_dest_ids': [Command.link(dest.id)],
            'state': 'confirmed',
        })

        # make some stock
        self.env['stock.quant']._update_available_quantity(self.gB, self.stock_location, 10000.0)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.gB, self.pack_location), 0.0)
        picking_pick.action_assign()
        picking_pick.move_ids[0].move_line_ids[0].quantity = 5.0
        picking_pick.move_ids[0].picked = True
        picking_pick._action_done()

        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.gB, self.stock_location), 5000.0)
        self.assertEqual(self.env['stock.quant']._gather(self.gB, self.pack_location).quantity, 5000.0)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.gB, self.pack_location), 0.0)
        self.assertEqual(picking_client.state, 'assigned')
        self.assertEqual(picking_client.move_ids.quantity, 5.0)

    def test_pick_ship_return(self):
        """ Create pick and ship. Bring it to the customer and then return
        it to stock. This test check the state and the quantity after each move in
        order to ensure that it is correct. No return picking type is provided to invert the
        delivery pickings.
        """
        picking_pick, picking_ship = self.create_pick_ship()
        picking_ship.picking_type_id.return_picking_type_id = False
        self.productA.tracking = 'lot'
        lot = self.env['stock.lot'].create({
            'product_id': self.productA.id,
            'name': '123456789',
        })
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0, lot_id=lot)

        picking_pick.action_assign()
        picking_pick.move_ids.picked = True
        picking_pick._action_done()
        self.assertEqual(picking_pick.state, 'done')
        self.assertEqual(picking_ship.state, 'assigned')

        picking_ship.action_assign()
        picking_ship.move_ids.picked = True
        picking_ship._action_done()

        customer_quantity = self.env['stock.quant']._get_available_quantity(self.productA, self.customer_location, lot_id=lot)
        self.assertEqual(customer_quantity, 10, 'It should be one product in customer')

        # First we create the return picking for pick picking.
        # Since we do not have created the return between customer and
        # output. This return should not be available and should only have
        # picking pick as origin move.

        return_pick_picking = picking_pick._create_return()
        return_pick_picking.move_ids.product_uom_qty = 10.0
        return_pick_picking.action_confirm()

        self.assertEqual(return_pick_picking.state, 'waiting')

        return_ship_picking = picking_ship._create_return()
        return_ship_picking.move_ids.product_uom_qty = 10.0
        return_ship_picking.action_confirm()
        return_ship_picking.action_assign()

        self.assertEqual(return_ship_picking.state, 'assigned', 'Return ship picking should automatically be assigned')
        """ We created the return for ship picking. The origin/destination
        link between return moves should have been created during return creation.
        """
        self.assertTrue(return_ship_picking.move_ids in return_pick_picking.move_ids.mapped('move_orig_ids'),
                        'The pick return picking\'s moves should have the ship return picking\'s moves as origin')

        self.assertTrue(return_pick_picking.move_ids in return_ship_picking.move_ids.mapped('move_dest_ids'),
                        'The ship return picking\'s moves should have the pick return picking\'s moves as destination')

        return_ship_picking.move_ids[0].move_line_ids[0].write({
            'quantity': 10.0,
            'lot_id': lot.id,
        })
        return_ship_picking.move_ids.picked = True
        return_ship_picking._action_done()
        self.assertEqual(return_ship_picking.state, 'done')
        self.assertEqual(return_pick_picking.state, 'assigned')

        customer_quantity = self.env['stock.quant']._get_available_quantity(self.productA, self.customer_location, lot_id=lot)
        self.assertEqual(customer_quantity, 0, 'It should be one product in customer')

        pack_quantity = self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location, lot_id=lot)
        self.assertEqual(pack_quantity, 0, 'It should be one product in pack location but is reserved')

        # Should use previous move lot.
        return_pick_picking.move_ids[0].move_line_ids[0].quantity = 10.0
        return_pick_picking.move_ids[0].picked = True
        return_pick_picking._action_done()
        self.assertEqual(return_pick_picking.state, 'done')

        stock_quantity = self.env['stock.quant']._get_available_quantity(self.productA, self.stock_location, lot_id=lot)
        self.assertEqual(stock_quantity, 10, 'The product is not back in stock')

    def test_pick_pack_ship_return(self):
        """ This test do a pick pack ship delivery to customer and then
        return it to stock following the receipt picking_type_id.
        Once everything is done, this test will check
        if all the link orgini/destination between moves are correct.
        """
        picking_pick, picking_pack, picking_ship = self.create_pick_pack_ship()
        self.productA.tracking = 'serial'
        lot = self.env['stock.lot'].create({
            'product_id': self.productA.id,
            'name': '123456789',
        })
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 1.0, lot_id=lot)

        picking_pick.action_assign()
        picking_pick.move_ids[0].move_line_ids[0].quantity = 1.0
        picking_pick.move_ids[0].picked = True
        picking_pick._action_done()

        picking_pack.action_assign()
        picking_pack.move_ids[0].move_line_ids[0].quantity = 1.0
        picking_pack.move_ids[0].picked = True
        picking_pack._action_done()

        picking_ship.action_assign()
        picking_ship.move_ids[0].move_line_ids[0].quantity = 1.0
        picking_ship.move_ids[0].picked = True
        picking_ship._action_done()

        return_ship_picking = picking_ship._create_return()
        return_ship_picking.move_ids.product_uom_qty = 1.0
        return_ship_picking.action_confirm()
        return_ship_picking.action_assign()

        return_ship_picking.move_ids[0].move_line_ids[0].write({
            'quantity': 1.0,
            'lot_id': lot.id,
        })
        return_ship_picking.button_validate()

        stock_quant = self.env['stock.quant']._gather(self.productA, self.stock_location, lot_id=lot)
        self.assertEqual(stock_quant.quantity, 1)

        # Now that everything is returned we will check if the return moves are correctly linked between them.
        # +--------------------------------------------------------------------------------------------------------+
        # |         -- picking_pick(1) -->       -- picking_pack(2) -->         -- picking_ship(3) -->
        # | Stock                          Pack                         Output                          Customer
        # |         <------------------------------ return in one step(4)  ----------------------------->
        # +--------------------------------------------------------------------------------------------------------+
        # Recaps of final link (MO = move_orig_ids, MD = move_dest_ids)
        # picking_pick(1) : MO = (), MD = (2,6)
        # picking_pack(2) : MO = (1), MD = (3,5)
        # picking ship(3) : MO = (2), MD = (4)
        # return ship(4) : MO = (3), MD = (5)

        self.assertEqual(len(picking_pick.move_ids.move_orig_ids), 0, 'Picking pick should not have origin moves')
        self.assertEqual(set(picking_pick.move_ids.move_dest_ids.ids), set(picking_pack.move_ids.ids))

        self.assertEqual(set(picking_pack.move_ids.move_orig_ids.ids), set(picking_pick.move_ids.ids))
        self.assertEqual(set(picking_pack.move_ids.move_dest_ids.ids), set(picking_ship.move_ids.ids))

        self.assertEqual(set(picking_ship.move_ids.move_orig_ids.ids), set(picking_pack.move_ids.ids))
        self.assertEqual(set(picking_ship.move_ids.move_dest_ids.ids), set(return_ship_picking.move_ids.ids))

        self.assertEqual(set(return_ship_picking.move_ids.move_orig_ids.ids), set(picking_ship.move_ids.ids))
        self.assertEqual(len(return_ship_picking.move_ids.move_dest_ids), 0)

    def test_merge_move_mto_mts(self):
        """ Create 2 moves of the same product in the same picking with
        one in 'MTO' and the other one in 'MTS'. The moves shouldn't be merged
        """
        picking_pick, picking_client = self.create_pick_ship()

        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 3,
            'uom_id': self.productA.uom_id.id,
            'picking_id': picking_client.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'origin': 'MPS',
            'procure_method': 'make_to_stock',
        })
        picking_client.action_confirm()
        self.assertEqual(len(picking_client.move_ids), 2, 'Moves should not be merged')

    def test_mto_cancel_move_line(self):
        """ Create a pick ship situation. Then process the pick picking
        with a backorder. Then try to unlink the move line created on
        the ship and check if the picking and move state are updated.
        Then validate the backorder and unlink the ship move lines in
        order to check again if the picking and state are updated.
        """
        picking_pick, picking_client = self.create_pick_ship()

        # make some stock
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)
        picking_pick.move_ids.quantity = 5.0
        picking_pick.move_ids.picked = True
        backorder_wizard_values = picking_pick.button_validate()
        backorder_wizard = self.env[(backorder_wizard_values.get('res_model'))].browse(backorder_wizard_values.get('res_id')).with_context(backorder_wizard_values['context'])
        backorder_wizard.process()

        self.assertTrue(picking_client.move_line_ids, 'A move line should be created.')
        self.assertEqual(picking_client.move_line_ids.quantity, 5, 'The move line should have 5 unit reserved.')

        # Directly delete the move lines on the picking. (Use show detail operation on picking type)
        # Should do the same behavior than unreserve
        picking_client.move_line_ids.unlink()

        self.assertEqual(picking_client.move_ids.state, 'waiting', 'The move state should be waiting since nothing is reserved and another origin move still in progess.')
        self.assertEqual(picking_client.state, 'waiting', 'The picking state should not be ready anymore.')

        picking_client.action_assign()

        back_order = self.env['stock.picking'].search([('backorder_id', '=', picking_pick.id)])
        back_order.move_ids.quantity = 5
        back_order.move_ids.picked = True
        back_order.button_validate()

        self.assertEqual(picking_client.move_ids.quantity, 10, 'The total quantity should be reserved since everything is available.')
        picking_client.move_line_ids.unlink()

        self.assertEqual(picking_client.move_ids.state, 'confirmed', 'The move should be confirmed since all the origin moves are processed.')
        self.assertEqual(picking_client.state, 'confirmed', 'The picking should be confirmed since all the moves are confirmed.')

    def test_unreserve(self):
        picking_pick, picking_client = self.create_pick_ship()

        self.assertEqual(picking_pick.state, 'confirmed')
        picking_pick.do_unreserve()
        self.assertEqual(picking_pick.state, 'confirmed')
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)
        picking_pick.action_assign()
        self.assertEqual(picking_pick.state, 'assigned')
        picking_pick.do_unreserve()
        self.assertEqual(picking_pick.state, 'confirmed')

        self.assertEqual(picking_client.state, 'waiting')
        picking_client.do_unreserve()
        self.assertEqual(picking_client.state, 'waiting')

    def test_return_only_one_product(self):
        """ test returning only one product in a picking then return the leftovers"""
        picking_client = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
            'move_ids': [Command.create({
                'product_id': p.id,
                'product_uom_qty': 10 + i,
                'uom_id': p.uom_id.id,
                'location_id': self.stock_location.id,
                'location_dest_id': self.customer_location.id,
                'state': 'waiting',
                'procure_method': 'make_to_order',
            }) for i, p in enumerate((self.productA, self.productB, self.productC))]
        })
        for move in picking_client.move_ids:
            move.quantity = move.product_uom_qty
        picking_client.move_ids.picked = True
        picking_client.button_validate()

        return_pick = picking_client._create_return()
        return_pick.move_ids.filtered(lambda m: m.product_id.id == self.productB.id).product_uom_qty = 5.0
        return_pick.move_ids = return_pick.move_ids.filtered(lambda m: m.product_uom_qty > 0.0)
        return_pick.action_confirm()
        return_pick.action_assign()
        return_pick.button_validate()

        self.assertEqual(len(return_pick.move_ids), 1)
        self.assertEqual(return_pick.move_ids.product_id, self.productB)
        self.assertEqual(return_pick.move_ids.product_uom_qty, 5)

        return_pick_leftorvers = picking_client._create_return()
        return_pick_leftorvers.action_return_all()

        self.assertRecordValues(return_pick_leftorvers.move_ids.sorted('product_uom_qty'), [
            {'product_id': self.productB.id, 'product_uom_qty': 6},
            {'product_id': self.productA.id, 'product_uom_qty': 10},
            {'product_id': self.productC.id, 'product_uom_qty': 12},
        ])

    def test_return_location(self):
        """ In a pick ship scenario, send two items to the customer, then return one in the ship
        location and one in a return location that is located in another warehouse.
        """
        return_warehouse = self.env['stock.warehouse'].sudo().create({'name': 'return warehouse', 'code': 'rw'})
        return_location = self.env['stock.location'].create({
            'name': 'return internal',
            'usage': 'internal',
            'location_id': return_warehouse.view_location_id.id
        })

        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)
        picking_pick, picking_client = self.create_pick_ship()

        # send the items to the customer
        picking_pick.action_assign()
        picking_pick.move_ids[0].move_line_ids[0].quantity = 10.0
        picking_pick.move_ids[0].picked = True
        picking_pick._action_done()
        picking_client.move_ids[0].move_line_ids[0].quantity = 10.0
        picking_client.move_ids[0].picked = True
        picking_client._action_done()

        # return half in the pick location
        return_to_pick_picking = picking_client._create_return()
        return_to_pick_picking.move_ids[0].product_uom_qty = 5.0
        return_to_pick_picking.button_validate()

        # return the remainig products in the return warehouse
        return_to_return_picking = picking_client._create_return()
        return_to_return_picking.location_dest_id = return_location
        return_to_return_picking.move_ids[0].product_uom_qty = 5.0
        return_to_return_picking.button_validate()

        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.stock_location), 5.0)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, return_location), 5.0)
        self.assertEqual(len(self.env['stock.quant'].search([('product_id', '=', self.productA.id), ('quantity', '!=', 0)])), 2)

    def test_return_lot(self):
        """ With two distinct deliveries for the same product tracked by lot, ensure that the
        return of the second picking suggest the lot from the picking returned.
        """
        self.productA.tracking = 'lot'
        lot1 = self.env['stock.lot'].create({
            'name': 'lot1',
            'product_id': self.productA.id,
        })
        lot2 = self.env['stock.lot'].create({
            'name': 'lot2',
            'product_id': self.productA.id,
        })
        lot3 = self.env['stock.lot'].create({
            'name': 'lot3',
            'product_id': self.productA.id,
        })

        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 7.0, lot_id=lot1)
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 7.0, lot_id=lot2)
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 7.0, lot_id=lot3)

        picking_pick, picking_client = self.create_pick_ship()
        picking_pick.action_confirm()
        picking_pick.action_assign()
        picking_pick.move_ids.picked = True
        picking_pick._action_done()
        picking_client.action_confirm()
        picking_client.action_assign()
        picking_client.move_ids.picked = True
        picking_client._action_done()

        picking_pick, picking_client = self.create_pick_ship()
        picking_pick.action_confirm()
        picking_pick.action_assign()
        picking_pick.move_ids.picked = True
        picking_pick._action_done()
        picking_client.action_confirm()
        picking_client.action_assign()
        picking_client.move_ids.picked = True
        picking_client._action_done()

        # Following FIFO strategy, First picking should have empty lot1 and took 3 of lot2.
        # So the second picking contains 4 lot2 and 6 lot3
        self.assertEqual(picking_client.move_line_ids[0].lot_id, lot2)
        self.assertEqual(picking_client.move_line_ids[0].quantity, 4)
        self.assertEqual(picking_client.move_line_ids[1].lot_id, lot3)
        self.assertEqual(picking_client.move_line_ids[1].quantity, 6)

        return_pick = picking_client._create_return()
        return_pick.move_ids.product_uom_qty = 10.0
        return_pick.action_assign()

        self.assertEqual(len(return_pick.move_line_ids), 2)
        self.assertEqual(return_pick.move_line_ids[0].lot_id, lot2)
        self.assertEqual(return_pick.move_line_ids[0].quantity, 4)
        self.assertEqual(return_pick.move_line_ids[1].lot_id, lot3)
        self.assertEqual(return_pick.move_line_ids[1].quantity, 6)
        self.assertEqual(return_pick.picking_type_id, picking_client.location_id.warehouse_id.in_type_id)


@tagged('at_install', '-post_install')  # LEGACY at_install Fails in post install
class TestSinglePicking(TestStockCommon):
    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'stock.group_stock_user',
        # FIXME: test_unlink_move_1 removes a move from a picking, which unlinks
        # a stock.move; deleting stock.move requires stock.group_stock_manager.
        'stock.group_stock_manager',
    )

    _test_user_name = 'Test Stock User & Product Manager'

    def test_backorder_1(self):
        """ Check the good behavior of creating a backorder for an available stock move.
        """
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 2,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
        })

        # make some stock
        self.env['stock.quant']._update_available_quantity(self.productA, self.pack_location, 2)

        # assign
        delivery_order.action_confirm()
        delivery_order.action_assign()
        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 0.0)

        # valid with backorder creation
        delivery_order.move_ids[0].move_line_ids[0].quantity = 1
        delivery_order.move_ids[0].picked = True
        delivery_order._action_done()
        self.assertNotEqual(delivery_order.date_done, False)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 1.0)

        backorder = self.env['stock.picking'].search([('backorder_id', '=', delivery_order.id)])
        self.assertEqual(backorder.state, 'confirmed')
        backorder.action_assign()
        self.assertEqual(backorder.state, 'assigned')
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 0.0)

    def test_backorder_2(self):
        """ Check the good behavior of creating a backorder for a partially available stock move.
        """
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 2,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
        })

        # make some stock
        self.env['stock.quant']._update_available_quantity(self.productA, self.pack_location, 1)

        # assign to partially available
        delivery_order.action_confirm()
        delivery_order.action_assign()
        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 0.0)

        # valid with backorder creation
        delivery_order.move_ids[0].move_line_ids[0].quantity = 1
        delivery_order.move_ids[0].picked = True
        delivery_order._action_done()
        self.assertNotEqual(delivery_order.date_done, False)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 0.0)

        backorder = self.env['stock.picking'].search([('backorder_id', '=', delivery_order.id)])
        self.assertEqual(backorder.state, 'confirmed')

    def test_backorder_3(self):
        """ Check the good behavior of creating a backorder for an available move on a picking with
        two available moves.
        """
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 2,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
        })
        self.MoveObj.create({
            'product_id': self.productB.id,
            'product_uom_qty': 2,
            'uom_id': self.productB.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
        })

        # make some stock
        self.env['stock.quant']._update_available_quantity(self.productA, self.pack_location, 2)
        self.env['stock.quant']._update_available_quantity(self.productA, self.pack_location, 2)

        # assign to partially available
        delivery_order.action_confirm()
        delivery_order.action_assign()
        self.assertEqual(delivery_order.state, 'assigned')

        delivery_order.move_ids[0].move_line_ids[0].quantity = 2
        delivery_order.move_ids[0].picked = True
        delivery_order._action_done()

        backorder = self.env['stock.picking'].search([('backorder_id', '=', delivery_order.id)])
        self.assertEqual(backorder.state, 'confirmed')

    def test_backorder_4(self):
        """ Check the good behavior if no backorder are created
        for a picking with a missing product.
        """
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 2,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
        })
        self.MoveObj.create({
            'product_id': self.productB.id,
            'product_uom_qty': 2,
            'uom_id': self.productB.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
        })

        # Update available quantities for each products
        self.env['stock.quant']._update_available_quantity(self.productA, self.pack_location, 2)
        self.env['stock.quant']._update_available_quantity(self.productB, self.pack_location, 2)

        delivery_order.action_confirm()
        delivery_order.action_assign()
        self.assertEqual(delivery_order.state, 'assigned')

        # Process only one product without creating a backorder
        delivery_order.move_ids[0].move_line_ids[0].quantity = 2
        delivery_order.move_ids[0].picked = True

        res_dict = delivery_order.button_validate()
        backorder_wizard = Form(self.env['stock.backorder.confirmation'].with_context(res_dict['context'])).save()
        backorder_wizard.process_cancel_backorder()

        # No backorder should be created and the move corresponding to the missing product should be cancelled
        backorder = self.env['stock.picking'].search([('backorder_id', '=', delivery_order.id)])
        self.assertFalse(backorder)
        self.assertEqual(delivery_order.state, 'done')
        self.assertEqual(delivery_order.move_ids[1].state, 'cancel')

    def test_assign_deadline(self):
        """ Check if similar items with shorter deadline are prioritized. """
        delivery_order = self.PickingObj.create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        # Avoid to merge move3 and move4 for the test case
        self.env['ir.config_parameter'].sudo().set_bool('stock.merge_only_same_date', True)
        move1 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 4,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'date_deadline': datetime.now() + relativedelta(days=1)
        })
        move2 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 4,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'date_deadline': datetime.now() + relativedelta(days=2)
        })
        move3 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 1,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'date': datetime.now() + relativedelta(days=10)
        })
        move4 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 1,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'date': datetime.now() + relativedelta(days=0)
        })

        # make some stock
        self.StockQuantObj._update_available_quantity(self.productA, self.pack_location, 2)

        # assign to partially available
        delivery_order.action_confirm()
        delivery_order.action_assign()

        self.assertEqual(move1.quantity, 2, "Earlier deadline should have reserved quantity")
        self.assertEqual(move2.quantity, 0, "Later deadline should not have reserved quantity")

        # add new stock
        self.StockQuantObj._update_available_quantity(self.productA, self.pack_location, 2)
        delivery_order.action_assign()
        self.assertEqual(move1.quantity, 4, "Earlier deadline should have reserved quantity")
        self.assertEqual(move2.quantity, 0, "Later deadline should not have reserved quantity")

        self.StockQuantObj._update_available_quantity(self.productA, self.pack_location, 1)
        delivery_order.action_assign()
        self.assertEqual(move1.quantity, 4, "Earlier deadline should have reserved quantity")
        self.assertEqual(move2.quantity, 1, "Move with deadline should take priority")
        self.assertEqual(move3.quantity, 0, "Move without deadline should not have reserved quantity")
        self.assertEqual(move4.quantity, 0, "Move without deadline should not have reserved quantity")

        self.StockQuantObj._update_available_quantity(self.productA, self.pack_location, 4)
        delivery_order.action_assign()
        self.assertEqual(move1.quantity, 4, "Earlier deadline should have reserved quantity")
        self.assertEqual(move2.quantity, 4, "Move with deadline should take priority")
        self.assertEqual(move3.quantity, 0, "Latest move without deadline should not have reserved quantity")
        self.assertEqual(move4.quantity, 1, "Earlier move without deadline should take the priority")

    def test_extra_move_1(self):
        """ Check the good behavior of creating an extra move in a delivery order. This usecase
        simulates the delivery of 2 item while the initial stock move had to move 1 and there's
        only 1 in stock.
        """
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        move1 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 1,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
        })

        # make some stock
        self.env['stock.quant']._update_available_quantity(self.productA, self.pack_location, 1)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 1.0)

        # assign to available
        delivery_order.action_confirm()
        delivery_order.action_assign()
        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 0.0)

        # valid with backorder creation
        delivery_order.move_ids[0].move_line_ids[0].quantity = 2
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 0.0)
        delivery_order.move_ids[0].picked = True
        delivery_order._action_done()
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 0.0)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location, allow_negative=True), -1.0)

        self.assertEqual(move1.product_qty, 1.0)
        self.assertEqual(move1.quantity, 2.0)
        self.assertEqual(move1.state, 'done')

    def test_extra_move_2(self):
        """ Check the good behavior of creating an extra move in a delivery order. This usecase
        simulates the delivery of 3 item while the initial stock move had to move 1 and there's
        only 1 in stock.
        """
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        move1 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 1,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
        })

        # make some stock
        self.env['stock.quant']._update_available_quantity(self.productA, self.pack_location, 1)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 1.0)

        # assign to available
        delivery_order.action_confirm()
        delivery_order.action_assign()
        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 0.0)

        # valid with backorder creation
        delivery_order.move_ids[0].move_line_ids[0].quantity = 3
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 0.0)
        delivery_order.move_ids[0].picked = True
        delivery_order._action_done()
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 0.0)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location, allow_negative=True), -2.0)

        self.assertEqual(move1.product_qty, 1.0)
        self.assertEqual(move1.quantity, 3.0)
        self.assertEqual(move1.state, 'done')

    def test_extra_move_3(self):
        """ Check the good behavior of creating an extra move in a receipt. This usecase simulates
         the receipt of 2 item while the initial stock move had to move 1.
        """
        receipt = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
            'state': 'draft',
        })
        move1 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 1,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
        })

        # assign to available
        receipt.action_confirm()
        receipt.action_assign()
        self.assertEqual(receipt.state, 'assigned')

        # valid with backorder creation
        receipt.move_ids[0].move_line_ids[0].quantity = 2
        receipt.move_ids[0].picked = True
        receipt._action_done()
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.stock_location), 2.0)

        self.assertEqual(move1.product_qty, 1.0)
        self.assertEqual(move1.quantity, 2.0)
        self.assertEqual(move1.state, 'done')

    def test_extra_move_4(self):
        """ Create a picking with similar moves (created after
        confirmation). Action done should propagate all the extra
        quantity and only merge extra moves in their original moves.
        """
        delivery = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 5,
            'quantity': 10,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 5)
        delivery.action_confirm()
        delivery.action_assign()

        delivery.write({
            'move_ids': [Command.create({
                'product_id': self.productA.id,
                'product_uom_qty': 0,
                'quantity': 10,
                'state': 'assigned',
                'uom_id': self.productA.uom_id.id,
                'picking_id': delivery.id,
                'location_id': self.stock_location.id,
                'location_dest_id': self.customer_location.id,
            })]
        })
        delivery.move_ids.picked = True
        delivery._action_done()
        self.assertEqual(len(delivery.move_ids), 2, 'Move should not be merged together')
        for move in delivery.move_ids:
            self.assertNotEqual(move.quantity, move.product_uom_qty, 'Initial demand shouldn\'t be modified')

    def test_recheck_availability_1(self):
        """ Check the good behavior of the 'Reserve' button. I create a DO for 2 unit with
        only one in stock. After the first reservation, I should have 1 reserved
        product with one move line. After adding a second unit in stock and re-reserve.
        The DO should have 2 reserved unit, be in available state and have only one move line.
        """
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 1.0)
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        move1 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 2,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        delivery_order.action_confirm()
        delivery_order.action_assign()
        # Check State
        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(move1.state, 'partially_available')

        # Check reserved quantity
        self.assertEqual(move1.quantity, 1.0)
        self.assertEqual(len(move1.move_line_ids), 1)

        inventory_quant = self.env['stock.quant'].create({
            'location_id': self.stock_location.id,
            'product_id': self.productA.id,
            'inventory_quantity': 2
        })
        inventory_quant.action_apply_inventory()
        delivery_order.action_assign()
        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(move1.state, 'assigned')

        # Check reserved quantity
        self.assertEqual(move1.quantity, 2.0)
        self.assertEqual(len(move1.move_line_ids), 1)

    def test_recheck_availability_2(self):
        """ Same check than test_recheck_availability_1 but with lot this time.
        If the new product has the same lot that already reserved one, the move lines
        reserved quantity should be updated.
        Otherwise a new move lines with the new lot should be added.
        """
        self.productA.tracking = 'lot'
        lot1 = self.env['stock.lot'].create({
            'name': 'lot1',
            'product_id': self.productA.id,
        })
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 1.0, lot_id=lot1)
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        move1 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 2,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        delivery_order.action_confirm()
        delivery_order.action_assign()
        # Check State
        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(move1.state, 'partially_available')

        # Check reserved quantity
        self.assertEqual(move1.quantity, 1.0)
        self.assertEqual(len(move1.move_line_ids), 1)

        inventory_quant = self.env['stock.quant'].create({
            'location_id': self.stock_location.id,
            'product_id': self.productA.id,
            'inventory_quantity': 2,
            'lot_id': lot1.id
        })
        inventory_quant.action_apply_inventory()
        delivery_order.action_assign()
        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(move1.state, 'assigned')

        # Check reserved quantity
        self.assertEqual(move1.quantity, 2.0)
        self.assertEqual(len(move1.move_line_ids), 1)
        self.assertEqual(move1.move_line_ids.lot_id.id, lot1.id)
        self.assertEqual(move1.move_line_ids.quantity, 2)

    def test_recheck_availability_3(self):
        """ Same check than test_recheck_availability_2 but with different lots.
        """
        self.productA.tracking = 'lot'
        lot1 = self.env['stock.lot'].create({
            'name': 'lot1',
            'product_id': self.productA.id,
        })
        lot2 = self.env['stock.lot'].create({
            'name': 'lot2',
            'product_id': self.productA.id,
        })
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 1.0, lot_id=lot1)
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        move1 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 2,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        delivery_order.action_confirm()
        delivery_order.action_assign()
        # Check State
        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(move1.state, 'partially_available')

        # Check reserved quantity
        self.assertEqual(move1.quantity, 1.0)
        self.assertEqual(len(move1.move_line_ids), 1)

        inventory_quant = self.env['stock.quant'].create({
            'location_id': self.stock_location.id,
            'product_id': self.productA.id,
            'inventory_quantity': 1,
            'lot_id': lot2.id
        })
        inventory_quant.action_apply_inventory()
        delivery_order.action_assign()
        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(move1.state, 'assigned')

        # Check reserved quantity
        self.assertEqual(move1.quantity, 2.0)
        self.assertEqual(len(move1.move_line_ids), 2)
        move_lines = move1.move_line_ids.sorted()
        self.assertEqual(move_lines[0].lot_id.id, lot1.id)
        self.assertEqual(move_lines[1].lot_id.id, lot2.id)

    def test_recheck_availability_4(self):
        """ Same check than test_recheck_availability_2 but with serial number this time.
        Serial number reservation should always create a new move line.
        """
        self.productA.tracking = 'serial'
        serial1 = self.env['stock.lot'].create({
            'name': 'serial1',
            'product_id': self.productA.id,
        })
        serial2 = self.env['stock.lot'].create({
            'name': 'serial2',
            'product_id': self.productA.id,
        })
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 1.0, lot_id=serial1)
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        move1 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 2,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        delivery_order.action_confirm()
        delivery_order.action_assign()
        # Check State
        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(move1.state, 'partially_available')

        # Check reserved quantity
        self.assertEqual(move1.quantity, 1.0)
        self.assertEqual(len(move1.move_line_ids), 1)

        inventory_quant = self.env['stock.quant'].create({
            'location_id': self.stock_location.id,
            'product_id': self.productA.id,
            'inventory_quantity': 1,
            'lot_id': serial2.id
        })
        inventory_quant.action_apply_inventory()
        delivery_order.action_assign()
        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(move1.state, 'assigned')

        # Check reserved quantity
        self.assertEqual(move1.quantity, 2.0)
        self.assertEqual(len(move1.move_line_ids), 2)
        move_lines = move1.move_line_ids.sorted()
        self.assertEqual(move_lines[0].lot_id.id, serial1.id)
        self.assertEqual(move_lines[1].lot_id.id, serial2.id)

    def test_use_create_lot_use_existing_lot_1(self):
        """ Check the behavior of a picking when `use_create_lot` and `use_existing_lot` are
        set to False and there's a move for a tracked product.
        """
        self.picking_type_out.sudo().write({
            'use_create_lots': False,
            'use_existing_lots': False,
        })
        self.productA.tracking = 'lot'

        delivery_order = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 2,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'picking_type_id': self.picking_type_out.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
        })

        delivery_order.action_confirm()
        delivery_order.move_ids.quantity = 2
        delivery_order.move_ids.picked = True
        # do not set a lot_id or lot_name, it should work
        delivery_order._action_done()

    def test_use_create_lot_use_existing_lot_2(self):
        """ Check the behavior of a picking when `use_create_lot` and `use_existing_lot` are
        set to True and there's a move for a tracked product.
        """
        self.picking_type_out.sudo().write({
            'use_create_lots': True,
            'use_existing_lots': True,
        })
        self.productA.tracking = 'lot'

        delivery_order = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 2,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'picking_type_id': self.picking_type_out.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
        })

        delivery_order.action_confirm()
        delivery_order.move_ids.quantity = 2
        move_line = delivery_order.move_ids.move_line_ids
        delivery_order.move_ids.picked = True

        # not lot_name set, should raise
        with self.assertRaises(UserError):
            delivery_order._action_done()

        # enter a new lot name, should work
        move_line.lot_name = 'newlot'
        delivery_order._action_done()

    def test_use_create_lot_use_existing_lot_3(self):
        """ Check the behavior of a picking when `use_create_lot` is set to True and
        `use_existing_lot` is set to False and there's a move for a tracked product.
        """
        self.picking_type_out.sudo().write({
            'use_create_lots': True,
            'use_existing_lots': False,
        })
        self.productA.tracking = 'lot'

        delivery_order = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 2,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'picking_type_id': self.picking_type_out.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
        })

        delivery_order.action_confirm()
        delivery_order.move_ids.quantity = 2
        move_line = delivery_order.move_ids.move_line_ids
        delivery_order.move_ids.picked = True

        # not lot_name set, should raise
        with self.assertRaises(UserError):
            delivery_order._action_done()

        # enter a new lot name, should work
        move_line.lot_name = 'newlot'
        delivery_order._action_done()

    def test_use_create_lot_use_existing_lot_4(self):
        """ Check the behavior of a picking when `use_create_lot` is set to False and
        `use_existing_lot` is set to True and there's a move for a tracked product.
        """
        self.picking_type_out.sudo().write({
            'use_create_lots': False,
            'use_existing_lots': True,
        })
        self.productA.tracking = 'lot'

        delivery_order = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 2,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'picking_type_id': self.picking_type_out.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
        })

        delivery_order.action_confirm()
        delivery_order.move_ids.quantity = 2
        move_line = delivery_order.move_ids.move_line_ids
        delivery_order.move_ids.picked = True

        # not lot_name set, should raise
        with self.assertRaises(UserError):
            delivery_order._action_done()

        # creating a lot from the view should raise
        with self.assertRaises(UserError):
            self.env['stock.lot']\
                .with_context(active_picking_id=delivery_order.id)\
                .create({
                    'name': 'lot1',
                    'product_id': self.productA.id,
                })

        # enter an existing lot_id, should work
        lot1 = self.env['stock.lot'].create({
            'name': 'lot1',
            'product_id': self.productA.id,
        })
        move_line.lot_id = lot1
        delivery_order._action_done()

    def test_use_create_lot_use_existing_lot_5(self):
        """Check if a quant without lot exist, it will be decrease even if a
        quant with the right lot exists but is empty"""
        self.picking_type_in.sudo().write({
            'use_create_lots': False,
            'use_existing_lots': False,
        })
        self.productA.tracking = 'lot'

        receipt = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 2,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'picking_type_id': self.picking_type_in.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
        })

        receipt.action_confirm()
        receipt.move_ids.quantity = 2
        receipt.move_ids.picked = True

        receipt._action_done()
        quant = self.env['stock.quant'].search([
            ('product_id', '=', self.productA.id),
            ('location_id', '=', self.stock_location.id),
            ('lot_id', '=', False),
        ])
        self.assertTrue(quant, 'A quant without lot should exist')
        self.assertEqual(quant.quantity, 2, 'The quantity of the quant without lot should be 2')
        lot = self.env['stock.lot'].create({
            'name': 'lot1',
            'product_id': self.productA.id,
            'company_id': self.env.company.id,
        })
        new_quant = self.env['stock.quant'].create({
            'product_id': self.productA.id,
            'location_id': self.stock_location.id,
            'lot_id': lot.id,
        })
        out_move = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 1,
            'uom_id': self.productA.uom_id.id,
            'picking_type_id': self.picking_type_out.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        out_move._action_confirm()
        out_move._action_assign()
        out_move.move_line_ids.lot_id = lot
        out_move.move_line_ids.quantity = 1
        out_move.picked = True
        out_move._action_done()
        self.assertEqual(new_quant.quantity, 0, 'The quant with lot should remain untouched  1')
        self.assertEqual(quant.quantity, 1, 'The quantity of the quant without lot should be 1')

    def test_merge_moves_1(self):
        receipt = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 3,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 5,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 1,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
        })
        self.MoveObj.create({
            'product_id': self.productB.id,
            'product_uom_qty': 5,
            'uom_id': self.productB.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
        })
        receipt.action_confirm()
        self.assertEqual(len(receipt.move_ids), 2, 'Moves were not merged')
        self.assertEqual(receipt.move_ids.filtered(lambda m: m.product_id == self.productA).product_uom_qty, 9, 'Merged quantity is not correct')
        self.assertEqual(receipt.move_ids.filtered(lambda m: m.product_id == self.productB).product_uom_qty, 5, 'Merge should not impact product B reserved quantity')

    def test_merge_moves_2(self):
        receipt = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 3,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'origin': 'MPS'
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 5,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'origin': 'PO0001'
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 3,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'origin': 'MPS'
        })
        receipt.action_confirm()
        self.assertEqual(len(receipt.move_ids), 1, 'Moves were not merged')
        self.assertEqual(receipt.move_ids.origin.count('MPS'), 1, 'Origin not merged together or duplicated')
        self.assertEqual(receipt.move_ids.origin.count('PO0001'), 1, 'Origin not merged together or duplicated')

    def test_merge_moves_3(self):
        """ Create 2 moves without initial_demand and already a
        quantity done. Check that we still have only 2 moves after
        validation.
        """
        receipt = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
            'state': 'draft',
        })
        move_1 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 0,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'origin': 'MPS'
        })
        move_2 = self.MoveObj.create({
            'product_id': self.productB.id,
            'product_uom_qty': 0,
            'uom_id': self.productB.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'origin': 'PO0001'
        })
        move_1.quantity = 5
        move_2.quantity = 5
        receipt.button_validate()
        self.assertEqual(len(receipt.move_ids), 2, 'Moves were not merged')

    def test_merge_moves_never_attributes(self):
        """ Create 2 moves without initial_demand and already a
        quantity done. Check that we still have only 2 moves after
        validation.
        """
        product_attribute = self.env['product.attribute'].create({
            'name': 'PA',
            'create_variant': 'no_variant',
        })

        self.env['product.attribute.value'].create([{
            'name': 'PAV' + str(i),
            'attribute_id': product_attribute.id
        } for i in range(2)])

        tmpl_attr_lines = self.env['product.template.attribute.line'].create({
            'attribute_id': product_attribute.id,
            'product_tmpl_id': self.productA.product_tmpl_id.id,
            'value_ids': [Command.set(product_attribute.value_ids.ids)],
        })
        receipt = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 3,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'never_product_template_attribute_value_ids': tmpl_attr_lines.product_template_value_ids[0],
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 5,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'never_product_template_attribute_value_ids': tmpl_attr_lines.product_template_value_ids[1],
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 1,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'never_product_template_attribute_value_ids': tmpl_attr_lines.product_template_value_ids[1],
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 1,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
        })
        receipt.action_confirm()
        self.assertEqual(len(receipt.move_ids), 3, 'Moves were not merged')
        self.assertEqual(receipt.move_ids.filtered(lambda m: m.product_id == self.productA
            and m.never_product_template_attribute_value_ids == tmpl_attr_lines.product_template_value_ids[1]).product_uom_qty, 6, 'Merged quantity is not correct')

    def test_merge_chained_moves(self):
        """ Imagine multiple step reception. Two different receipt picking for the same product should only generate
        1 picking from input to QC and another from QC to stock, only when both receipt moves share the same stock reference.
        The link at the end should follow this scheme.
        Move receipt 1 \
                        Move Input-> QC - Move QC -> Stock
        Move receipt 2 /
        """
        warehouse = self.env['stock.warehouse'].sudo().create({
            'name': 'TEST WAREHOUSE',
            'code': 'TEST1',
            'reception_steps': 'three_steps',
        })
        # stock reference simulating a common source document (e.g. PO/SO)
        ref = self.env['stock.reference'].create({'name': 'purchase order'})
        receipt1 = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': warehouse.wh_input_stock_loc_id.id,
            'picking_type_id': warehouse.in_type_id.id,
            'state': 'draft',
        })
        receipt2 = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': warehouse.wh_input_stock_loc_id.id,
            'picking_type_id': warehouse.in_type_id.id,
            'state': 'draft',
        })
        move_values = {
            'product_id': self.productA.id,
            'uom_id': self.productA.uom_id.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': warehouse.wh_input_stock_loc_id.id,
            'reference_ids': [Command.link(ref.id)],
        }
        move_receipt_1, move_receipt_2 = self.MoveObj.create([
            {**move_values, 'product_uom_qty': 5, 'picking_id': receipt1.id},
            {**move_values, 'product_uom_qty': 3, 'picking_id': receipt2.id},
        ])
        receipt1.action_confirm()
        receipt2.action_confirm()
        (receipt1 | receipt2).button_validate()

        # Check following move has been created and grouped in one picking.
        self.assertTrue(move_receipt_1.move_dest_ids, 'No move created from push rules')
        self.assertTrue(move_receipt_2.move_dest_ids, 'No move created from push rules')
        self.assertEqual(move_receipt_1.move_dest_ids.picking_id, move_receipt_2.move_dest_ids.picking_id, 'Destination moves should be in the same picking')

        # Check link for input move are correct.
        input_move = move_receipt_2.move_dest_ids
        self.assertEqual(len(input_move.move_dest_ids), 0, 'Push rule not yet triggered')
        self.assertEqual(set(input_move.move_orig_ids.ids), set((move_receipt_2 | move_receipt_1).ids),
                         'Move from input to QC should be merged and have the two receipt moves as origin.')
        self.assertEqual(move_receipt_1.move_dest_ids, input_move)
        self.assertEqual(move_receipt_2.move_dest_ids, input_move)
        input_move.picking_id.button_validate()
        self.assertEqual(len(input_move.move_dest_ids), 1)

        # Check link for quality check move are also correct.
        qc_move = input_move.move_dest_ids
        self.assertEqual(len(qc_move), 1)
        self.assertTrue(qc_move.move_orig_ids == input_move, 'Move between QC and stock should only have the input move as origin')

    def test_prevent_merge_moves_without_stock_reference(self):
        """Imagine multiple step reception. When two receipts are created manually that
        do not have a stock reference, they should not merge in the next steps even if
        they share the same partner. Each receipt must generate its own Input→QC and QC→Stock moves.
        """
        warehouse = self.env['stock.warehouse'].sudo().create({
            'name': 'TEST WAREHOUSE',
            'code': 'TEST1',
            'reception_steps': 'three_steps',
        })
        receipt1 = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': warehouse.wh_input_stock_loc_id.id,
            'picking_type_id': warehouse.in_type_id.id,
            'state': 'draft',
        })
        receipt2 = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': warehouse.wh_input_stock_loc_id.id,
            'picking_type_id': warehouse.in_type_id.id,
            'state': 'draft',
        })
        move_values = {
            'product_id': self.productA.id,
            'uom_id': self.productA.uom_id.id,
            'product_uom_qty': 5,
            'location_id': self.supplier_location.id,
            'location_dest_id': warehouse.wh_input_stock_loc_id.id,
        }
        self.MoveObj.create([
            {**move_values, 'picking_id': receipt1.id},
            {**move_values, 'picking_id': receipt2.id},
        ])
        self.assertFalse((receipt1 | receipt2).reference_ids)
        (receipt1 | receipt2).button_validate()
        self.assertNotEqual(receipt1._get_next_transfers(), receipt2._get_next_transfers(), "Input→QC pickings should not merged without stock reference.")

    def test_empty_moves_validation_1(self):
        """ Use button validate on a picking that contains only moves
        without initial demand and without quantity done should be
        impossible and raise a usererror.
        """
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 0,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        self.MoveObj.create({
            'product_id': self.productB.id,
            'product_uom_qty': 0,
            'uom_id': self.productB.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        delivery_order.action_confirm()
        delivery_order.action_assign()
        with self.assertRaises(UserError):
            delivery_order.button_validate()

    def test_empty_moves_validation_2(self):
        """ Use button validate on a picking that contains only moves
        without initial demand but at least one with a quantity done
        should process the move with quantity done and cancel the
        other.
        """
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        move_a = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 0,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        move_b = self.MoveObj.create({
            'product_id': self.productB.id,
            'product_uom_qty': 0,
            'uom_id': self.productB.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        delivery_order.action_confirm()
        delivery_order.action_assign()
        move_a.quantity = 1
        move_a.picked = True
        delivery_order.button_validate()

        self.assertEqual(move_a.state, 'done')
        self.assertEqual(move_b.state, 'cancel')
        back_order = self.env['stock.picking'].search([('backorder_id', '=', delivery_order.id)])
        self.assertFalse(back_order, 'There should be no back order')

    def test_unlink_move_1(self):
        picking = Form(self.env['stock.picking'])
        picking.picking_type_id = self.picking_type_out
        with picking.move_ids.new() as move:
            move.product_id = self.productA
            move.quantity = 10
        picking = picking.save()
        self.assertEqual(picking.state, 'assigned')

        picking = Form(picking)
        picking.move_ids.remove(0)
        picking = picking.save()
        self.assertEqual(len(picking.move_ids), 0)

    def test_additional_move_1(self):
        """ On a planned trasfer, add a stock move when the picking is already ready. Check that
        the reserve button appears and works.
        """
        # Make some stock for productA and productB.
        receipt = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
            'state': 'draft',
        })
        move_1 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 10,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
        })
        move_2 = self.MoveObj.create({
            'product_id': self.productB.id,
            'product_uom_qty': 10,
            'uom_id': self.productB.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
        })
        receipt.action_confirm()
        move_1.quantity = 10
        move_2.quantity = 10
        receipt.move_ids.picked = True
        receipt.button_validate()
        self.assertEqual(self.productA.qty_available, 10)
        self.assertEqual(self.productB.qty_available, 10)

        # Create a delivery for 1 productA, reserve, check the picking is ready
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'move_type': 'one',
            'state': 'draft',
        })
        move_3 = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 10,
            'uom_id': self.productA.uom_id.id,
            'picking_id': delivery_order.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        delivery_order.action_confirm()
        delivery_order.action_assign()
        self.assertEqual(delivery_order.state, 'assigned')

        # Add a unit of productB, the check_availability button should appear.
        delivery_order = Form(delivery_order)
        with delivery_order.move_ids.new() as move:
            move.product_id = self.productB
            move.product_uom_qty = 10
        delivery_order = delivery_order.save()

        # The autocofirm ran, the picking shoud be confirmed and reservable.
        self.assertEqual(delivery_order.state, 'confirmed')
        self.assertEqual(delivery_order.show_check_availability, True)

        delivery_order.action_assign()
        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(delivery_order.show_check_availability, False)

        self.assertEqual(self.env['stock.quant']._gather(self.productA, self.stock_location).reserved_quantity, 10.0)
        self.assertEqual(self.env['stock.quant']._gather(self.productB, self.stock_location).reserved_quantity, 10.0)

    def test_additional_move_2(self):
        """ On an immediate trasfer, add a stock move when the picking is already ready. Check that
        the reserve button does not appear.
        """
        # Create a delivery for 1 productA, check the picking is ready
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'move_ids': [Command.create({
                'product_id': self.productA.id,
                'uom_id': self.productA.uom_id.id,
                'location_id': self.stock_location.id,
                'location_dest_id': self.customer_location.id,
                'quantity': 5,
            })],
        })
        self.assertEqual(delivery_order.state, 'assigned')

        # Add a unit of productB, the check_availability button should not appear.
        delivery_order = Form(delivery_order)
        with delivery_order.move_ids.new() as move:
            move.product_id = self.productB
        delivery_order = delivery_order.save()

        self.assertEqual(delivery_order.state, 'assigned')
        self.assertEqual(delivery_order.show_check_availability, False)

    def test_delete_move_line_reserve_button(self):
        """Test "Reserve" button (show_check_availability) should
        reappear on the delivery.
        """
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'move_ids': [
                Command.create({
                    'product_id': self.productA.id,
                    'product_uom_qty': 10,
                    'uom_id': self.productA.uom_id.id,
                    'location_id': self.stock_location.id,
                    'location_dest_id': self.customer_location.id,
                }),
            ],
        })
        delivery_order.action_confirm()
        delivery_order.action_assign()
        move = delivery_order.move_ids
        with Form(move, view='stock.view_stock_move_operations') as move_form:
            move_form.move_line_ids.remove(index=0)
            move_form.save()
        self.assertEqual(move.state, 'confirmed')
        self.assertEqual(delivery_order.show_check_availability, True, 'The Reserve button should reappear.')

    def test_discard_backorder_wizard_keeps_moves_unpicked(self):
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 5.0)
        delivery_order = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'move_ids': [Command.create({
                'product_id': self.productA.id,
                'product_uom_qty': 10,
                'uom_id': self.productA.uom_id.id,
                'location_id': self.stock_location.id,
                'location_dest_id': self.customer_location.id,
            })],
        })
        delivery_order.action_confirm()
        delivery_order.action_assign()

        res = delivery_order.button_validate()
        self.assertEqual(res.get('res_model'), 'stock.backorder.confirmation')
        self.assertFalse(delivery_order.move_ids.picked)
        self.assertTrue(delivery_order.show_check_availability)

        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 5.0)
        delivery_order.action_assign()
        self.assertEqual(delivery_order.move_ids.quantity, 10.0)
        self.assertEqual(delivery_order.state, 'assigned')

    def test_owner_1(self):
        # Required for `owner_id` to be visible in the view
        self.env.user.group_ids += self.env.ref("stock.group_tracking_owner")
        """Make a receipt, set an owner and validate"""
        owner1 = self.env['res.partner'].sudo().create({'name': 'owner'})
        receipt = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
            'state': 'draft',
        })
        move1 = self.env['stock.move'].create({
            'product_id': self.productA.id,
            'product_uom_qty': 1,
            'uom_id': self.productA.uom_id.id,
            'picking_id': receipt.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
        })
        receipt.action_confirm()
        receipt = Form(receipt)
        receipt.owner_id = owner1
        receipt = receipt.save()
        receipt.button_validate()

        supplier_quant = self.env['stock.quant']._gather(self.productA, self.supplier_location)
        stock_quant = self.env['stock.quant']._gather(self.productA, self.stock_location)

        self.assertEqual(supplier_quant.owner_id, owner1)
        self.assertEqual(supplier_quant.quantity, -1)
        self.assertEqual(stock_quant.owner_id, owner1)
        self.assertEqual(stock_quant.quantity, 1)

    def test_putaway_for_picking_sml(self):
        """ Checks picking's move lines will take in account the putaway rules
        to define the `location_dest_id`.
        """
        partner = self.env['res.partner'].sudo().create({'name': 'Partner'})
        shelf_location = self.env['stock.location'].create({
            'name': 'shelf1',
            'usage': 'internal',
            'location_id': self.stock_location.id,
        })

        # We need to activate multi-locations to use putaway rules.
        grp_multi_loc = self.env.ref('stock.group_stock_multi_locations')
        self.env.user.group_ids = [Command.link(grp_multi_loc.id)]
        putaway_product = self.env['stock.putaway.rule'].create({
            'product_id': self.productA.id,
            'location_in_id': self.stock_location.id,
            'location_out_id': shelf_location.id,
        })
        # Changes config of receipt type to allow to edit move lines directly.
        receipt_form = Form(self.env['stock.picking'], view='stock.view_picking_form')
        receipt_form.partner_id = partner
        receipt_form.picking_type_id = self.picking_type_in
        # <field name="location_id" invisible="picking_type_code' == 'incoming'"
        receipt_form.location_dest_id = self.stock_location
        receipt = receipt_form.save()

        with receipt_form.move_ids.new() as move:
            move.product_id = self.productA
            move.quantity = 1.0

        receipt = receipt_form.save()
        # Checks receipt has still its destination location and checks its move
        # line took the one from the putaway rule.
        self.assertEqual(receipt.location_dest_id.id, self.stock_location.id)
        self.assertEqual(receipt.move_line_ids.location_dest_id.id, shelf_location.id)

    def test_cancel_plan_transfer(self):
        """ Test canceling plan transfer """
        # Create picking with stock move.
        picking = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
            'move_ids': [Command.create({
                'product_id': self.productA.id,
                'product_uom_qty': 10,
                'uom_id': self.productA.uom_id.id,
                'location_id': self.pack_location.id,
                'location_dest_id': self.customer_location.id,
            })]
        })
        # Confirm the outgoing picking, state should be changed.
        picking.action_confirm()
        self.assertEqual(picking.state, 'confirmed', "Picking should be in a confirmed state.")

        # Picking in a confirmed state and try to cancel it.
        picking.action_cancel()
        self.assertEqual(picking.state, 'cancel', "Picking should be in a cancel state.")

    def test_immediate_transfer(self):
        """ Test picking should be in ready state if immediate transfer and SML is created via view +
            Test picking cancelation with immediate transfer and done quantity"""
        # create picking with stock move line
        picking = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'move_line_ids': [Command.create({
                'product_id': self.productA.id,
                'quantity': 10,
                'uom_id': self.productA.uom_id.id,
                'location_id': self.pack_location.id,
                'location_dest_id': self.customer_location.id,
            })]
        })

        self.assertEqual(picking.state, 'assigned', "Picking should not be in a draft state.")
        self.assertEqual(len(picking.move_ids), 1, "Picking should have stock move.")
        picking.action_cancel()
        self.assertEqual(picking.move_ids.state, 'cancel', "Stock move should be in a cancel state.")
        self.assertEqual(picking.state, 'cancel', "Picking should be in a cancel state.")

    def test_immediate_picking_with_lot(self):
        self.productA.tracking = 'serial'
        picking = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
            'move_line_ids': [Command.create({
                'product_id': self.productA.id,
                'uom_id': self.productA.uom_id.id,
                'location_id': self.supplier_location.id,
                'location_dest_id': self.stock_location.id,
                'quantity': 1,
                'lot_name': '12345',
            })]
        })

        self.assertEqual(len(picking.move_line_ids), 1, "Picking should have a single move line")
        picking.button_validate()
        self.assertEqual(len(picking.move_line_ids), 1, "Picking should have a single move line")

    def test_picking_reservation_at_confirm(self):
        """
        Check that picking with reservation method at_confirm
        are reserved by the scheduler
        """
        product = self.productA
        self.picking_type_out.sudo().reservation_method = 'at_confirm'
        picking = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'move_ids': [Command.create({
                'product_id': product.id,
                'product_uom_qty': 10,
                'uom_id': product.uom_id.id,
                'location_id': self.stock_location.id,
                'location_dest_id': self.customer_location.id,
            })],
        })
        picking.action_confirm()
        self.assertFalse(picking.move_line_ids)
        self.env['stock.quant']._update_available_quantity(product, self.stock_location, 5)
        self.env['stock.rule'].run_scheduler()
        self.assertRecordValues(picking.move_line_ids, [{'state': 'partially_available', 'quantity': 5.0}])
        self.env['stock.quant']._update_available_quantity(product, self.stock_location, 10)
        self.env['stock.rule'].run_scheduler()
        self.assertRecordValues(picking.move_line_ids, [{'state': 'assigned', 'quantity': 10.0}])

    def test_create_picked_move_line(self):
        """
        Check that a move line created and auto assigned to a picked move will also be picked
        """
        product = self.productA
        self.picking_type_out.sudo().reservation_method = 'at_confirm'
        picking = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'move_ids': [Command.create({
                'product_id': product.id,
                'product_uom_qty': 10,
                'uom_id': product.uom_id.id,
                'location_id': self.stock_location.id,
                'location_dest_id': self.customer_location.id,
            })],
        })
        picking.action_confirm()
        picking.move_ids.quantity = 5
        picking.move_ids.picked = True
        sml = self.env['stock.move.line'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': product.id,
            'picking_id': picking.id,
            'quantity': 1.0,
        })
        self.assertEqual(picking.move_ids.quantity, 6.0)
        self.assertTrue(sml.picked)

    def test_unreservation_on_qty_decrease(self):
        """
        Check that the move_lines are unreserved backwards on qty
        decrease to respect lifo/fifo/... removal strategies
        """
        tracked_product = self.env['product.product'].create({
            'name': "Lovely Product",
            'is_storable': True,
            'tracking': 'lot',
            'categ_id': self.env.ref('product.product_category_goods').id,
        })
        # Use the removal strategy by alphabetical order of locations
        closest_strategy = self.env['product.removal'].search([('method', '=', 'closest')])
        tracked_product.categ_id.removal_strategy_id = closest_strategy
        lot_count = 5
        lots = self.env['stock.lot'].create([
            {
                'product_id': tracked_product.id,
                'name': f'LOT00{1 + i}'
            }
            for i in range(lot_count)
        ])
        locations = self.env['stock.location'].sudo().create([
            {
                'name': f'Shell {lot_count - i}',
                'usage': 'internal',
                'location_id': self.stock_location.id,
            }
            for i in range(lot_count)
        ])
        for i in range(lot_count):
            self.env['stock.quant']._update_available_quantity(tracked_product, locations[i], 10.0, lot_id=lots[i])
        delivery = self.env['stock.picking'].create({
            'name': 'Lovely Delivery',
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'move_ids': [
                Command.create({
                    'product_id': tracked_product.id,
                    'product_uom_qty': 50,
                    'location_id': self.stock_location.id,
                    'location_dest_id': self.customer_location.id,
                    'uom_id': tracked_product.uom_id.id,
                })
            ]
        })
        delivery.picking_type_id.reservation_method = 'at_confirm'
        delivery.action_confirm()
        self.assertEqual(delivery.move_line_ids.mapped(lambda sml: (sml.location_id.name, sml.lot_id.name, sml.quantity)), [
            ('Shell 1', 'LOT005', 10.0),
            ('Shell 2', 'LOT004', 10.0),
            ('Shell 3', 'LOT003', 10.0),
            ('Shell 4', 'LOT002', 10.0),
            ('Shell 5', 'LOT001', 10.0),
        ])
        # Decrease the quantity to 45 units
        with Form(delivery) as delivery_form:
            with delivery_form.move_ids.edit(0) as move:
                move.quantity = 45
        self.assertEqual(delivery.move_line_ids.mapped(lambda sml: (sml.location_id.name, sml.lot_id.name, sml.quantity)), [
            ('Shell 1', 'LOT005', 10.0),
            ('Shell 2', 'LOT004', 10.0),
            ('Shell 3', 'LOT003', 10.0),
            ('Shell 4', 'LOT002', 10.0),
            ('Shell 5', 'LOT001', 5.0),
        ])
        # Decrease the quantity to 25 units
        with Form(delivery) as delivery_form:
            with delivery_form.move_ids.edit(0) as move:
                move.quantity = 25
        self.assertEqual(delivery.move_line_ids.mapped(lambda sml: (sml.location_id.name, sml.lot_id.name, sml.quantity)), [
            ('Shell 1', 'LOT005', 10.0),
            ('Shell 2', 'LOT004', 10.0),
            ('Shell 3', 'LOT003', 5.0),
        ])
        # Decrease the quantity to 12 units
        with Form(delivery) as delivery_form:
            with delivery_form.move_ids.edit(0) as move:
                move.quantity = 12
        self.assertEqual(delivery.move_line_ids.mapped(lambda sml: (sml.location_id.name, sml.lot_id.name, sml.quantity)), [
            ('Shell 1', 'LOT005', 10.0),
            ('Shell 2', 'LOT004', 2.0),
        ])

    def test_unreservation_on_qty_decrease_2(self):
        """
        Check that the move_lines are unreserved correctly when decreasing quantity via
        internal method `_set_quantity_done_prepare_vals`
        """
        packages = self.env['stock.package'].create([
            {'name': 'pack1'}, {'name': 'pack2'},
        ])
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 3, package_id=packages[0])
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 2, package_id=packages[1])

        move = self.env['stock.move'].create({
            'product_id': self.productA.id,
            'product_uom_qty': 10,
            'uom_id': self.productA.uom_id.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            })
        move._action_confirm()
        move._action_assign()
        self.assertEqual(move.quantity, 5)
        move.move_line_ids = move._set_quantity_done_prepare_vals(1)
        self.assertRecordValues(move.move_line_ids, [{
            'quantity': 1, 'result_package_id': packages[0].id,
        }])

    def test_unreservation_on_qty_decrease_3(self):
        """
        Check that the move_lines are unreserved correctly when decreasing quantity via
        internal method `_set_quantity_done_prepare_vals`
        """
        packages = self.env['stock.package'].create([
            {'name': 'pack1'},
        ])
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 3, package_id=packages[0])
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 2)

        move = self.env['stock.move'].create({
            'product_id': self.productA.id,
            'product_uom_qty': 10,
            'uom_id': self.productA.uom_id.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            })
        move._action_confirm()
        move._action_assign()
        self.assertEqual(move.quantity, 5)
        move.move_line_ids = move._set_quantity_done_prepare_vals(1)
        self.assertRecordValues(move.move_line_ids, [{
            'quantity': 1, 'result_package_id': packages[0].id,
        }])

    def test_onchange_picking_locations(self):
        """
        Check that changing the location/destination of a picking propagets the info
        to the related moves.
        """
        new_location, new_destination = self.env['stock.location'].sudo().create([
            {
                'name': f'Super location',
                'usage': 'internal',
                'location_id': self.stock_location.id,
            },
            {
                'name': f'Super destination',
                'usage': 'internal',
                'location_id': self.stock_location.id,
            }
        ])
        with Form(self.env['stock.picking'].with_context(restricted_picking_type_code='internal')) as picking_form:
            with picking_form.move_ids.new() as new_move:
                new_move.product_id = self.product
                new_move.product_uom_qty = 3.0
            picking_form.save()
            picking_form.location_id = new_location
            picking_form.location_dest_id = new_destination
        picking = picking_form.save()
        self.assertRecordValues(picking.move_ids, [
            { 'location_id': new_location.id, 'location_dest_id': new_destination.id }
        ])

    def test_onchange_lot_ids_for_lot_tracked_product_without_reservation(self):
        """
        Check that updating the lot_ids field of the moves accurately adapts
        the quantity and updates the existing move lines following these rules:
        - Existing move lines with a valid lot or lot name should be kept unchanged.
        - Removing a lot should delete its related move lines and adjust the move quantity accordingly.
        - Each newly assigned lot must be linked to at least one move line of the move.
        - Assignment should be performed, in priority, on an existing free move line.
        - If no suitable free move line exists, a new move line should be created with the largest possible
          quantity that does not cause the total assigned quantity to exceed the move demand.
        - If such a quantity cannot be assigned, the new move line should be created with a quantity of 1
          in the product.uom_id.
        """
        product_serial, product_lot = self.product, self.productA
        product_serial.write({'is_storable': True, 'tracking': 'serial'})
        product_lot.write({'is_storable': True, 'tracking': 'lot', 'uom_id': self.uom_dunit.id})
        serials = self.env['stock.lot'].create([
            {'name': f'SuperSerial {i + 1}', 'product_id': product_serial.id} for i in range(5)
        ])
        lots = self.env['stock.lot'].create([
            {'name': f'Superlot {i + 1}', 'product_id': product_lot.id} for i in range(5)
        ])
        receipt = self.env['stock.picking'].create({
            'name': 'Lovely Receipt',
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
            'move_ids': [
                Command.create({
                    'product_id': product_serial.id,
                    'product_uom_qty': 3 / 10,
                    'uom_id': self.uom_dunit.id,
                    'location_id': self.supplier_location.id,
                    'location_dest_id': self.stock_location.id,
                }),
                Command.create({
                    'product_id': product_lot.id,
                    'product_uom_qty': 50,
                    'uom_id': self.uom_unit.id,
                    'location_id': self.supplier_location.id,
                    'location_dest_id': self.stock_location.id,
                }),
            ]
        })
        receipt.action_confirm()
        with Form(receipt) as receipt_form:
            with receipt_form.move_ids.edit(0) as move_form:
                # Adds S1, S2
                move_form.lot_ids = serials[:2]
                self.assertEqual(move_form.quantity, 3 / 10)
            with receipt_form.move_ids.edit(1) as move_form:
                # Adds lot1
                move_form.lot_ids = lots[0]
                self.assertEqual(move_form.quantity, 50.0)
        self.assertRecordValues(receipt.move_ids, [{'quantity': 3 / 10}, {'quantity': 50.0}])
        self.assertRecordValues(receipt.move_ids[0].move_line_ids, [
            {'quantity': 1.0, 'lot_id': serials[0].id, 'uom_id': self.uom_unit.id},
            {'quantity': 1.0, 'lot_id': serials[1].id, 'uom_id': self.uom_unit.id},
            {'quantity': 0.1, 'lot_id': False, 'uom_id': self.uom_dunit.id},
        ])
        self.assertRecordValues(receipt.move_ids[1].move_line_ids, [
            {'quantity': 50.0, 'lot_id': lots[0].id},
        ])

        with Form(receipt) as receipt_form:
            with receipt_form.move_ids.edit(0) as move_form:
                # Removes S2 but adds S3 -> S5
                move_form.lot_ids = serials[0] + serials[2:]
                self.assertEqual(move_form.quantity, 4 / 10)
            with receipt_form.move_ids.edit(1) as move_form:
                move_form.lot_ids = self.env['stock.lot']
                self.assertEqual(move_form.quantity, 0)
                move_form.lot_ids = lots[3]
                self.assertEqual(move_form.quantity, 50)
                move_form.lot_ids = lots[0] + lots[3]
                self.assertEqual(move_form.quantity, 60)
                # remove lot1 and adds lot2 -> lot5
                move_form.lot_ids = lots[3] | lots[1:]
                self.assertEqual(move_form.quantity, 50)
        self.assertRecordValues(receipt.move_ids, [{'quantity': 4 / 10}, {'quantity': 50.0}])
        self.assertRecordValues(receipt.move_ids[0].move_line_ids, [
            {'quantity': 1.0, 'lot_id': serials[0].id},
            {'quantity': 1.0, 'lot_id': serials[2].id},
            {'quantity': 1.0, 'lot_id': serials[3].id},
            {'quantity': 1.0, 'lot_id': serials[4].id},
        ])
        self.assertRecordValues(receipt.move_ids[1].move_line_ids, [
            {'quantity': 20, 'lot_id': lots[3].id},
            {'quantity': 10, 'lot_id': lots[1].id},
            {'quantity': 10, 'lot_id': lots[2].id},
            {'quantity': 10, 'lot_id': lots[4].id},
        ])

    def test_onchange_lot_ids_for_lot_tracked_product_with_reservation(self):
        """
        Check that updating the lot_ids field of the moves accurately adapts
        the quantity and updates the existing move lines following these rules:
        - Existing move lines with a valid lot or lot name should be kept unchanged.
        - Removing a lot should delete its related move lines and adjust the move quantity accordingly.
        - Each newly assigned lot must be linked to at least one move line of the move with a minimum
          quantity of 1 in product.uom_id.
        - Each new lot should be assigned from an existing quants with the maximum available quantity
          to satisfy at best the remaining demand.
        - If no available quantity can be assigned from existing quants, the lot should be assigned a
          minimum quantity of 1 in product.uom_id.
        """
        sublocations = self.env['stock.location'].create([
            {'name': f'Super location{i + 1}', 'location_id': self.stock_location.id} for i in range(3)
        ])
        product_serial, product_lot = self.product, self.productA
        product_serial.write({'is_storable': True, 'tracking': 'serial'})
        product_lot.write({'is_storable': True, 'tracking': 'lot', 'uom_id': self.uom_dunit.id})
        serials = self.env['stock.lot'].create([
            {'name': f'SuperSerial {i + 1}', 'product_id': product_serial.id} for i in range(9)
        ])
        lots = self.env['stock.lot'].create([
            {'name': f'Superlot {i + 1}', 'product_id': product_lot.id} for i in range(9)
        ])
        delivery = self.env['stock.picking'].create({
            'name': 'Lovely Delivery',
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'move_ids': [
                Command.create({
                    'product_id': product_serial.id,
                    'product_uom_qty': 5 / 10,
                    'uom_id': self.uom_dunit.id,
                    'location_id': self.stock_location.id,
                    'location_dest_id': self.customer_location.id,
                }),
                Command.create({
                    'product_id': product_lot.id,
                    'product_uom_qty': 80,
                    'uom_id': self.uom_unit.id,
                    'location_id': self.stock_location.id,
                    'location_dest_id': self.customer_location.id,
                }),
            ]
        })
        self.picking_type_out.reservation_method = 'at_confirm'
        delivery.action_confirm()
        with Form(delivery) as delivery_form:
            with delivery_form.move_ids.edit(0) as move_form:
                move_form.quantity = 5 / 10
            with delivery_form.move_ids.edit(1) as move_form:
                move_form.quantity = 80.0
        self.assertRecordValues(delivery.move_ids, [{'quantity': 5 / 10}, {'quantity': 80.0}])

        # Put serials and lots in stock
        self.env['stock.quant']._update_available_quantity(product_lot, sublocations[0], 1.0, lot_id=lots[1])
        self.env['stock.quant']._update_available_quantity(product_lot, sublocations[2], 2.0, lot_id=lots[3])
        for i in range(8):
            self.env['stock.quant']._update_available_quantity(product_serial, sublocations[i % 3], 1.0, lot_id=serials[i])
            self.env['stock.quant']._update_available_quantity(product_lot, sublocations[i % 3], 2.0, reserved_quantity=i % 2, lot_id=lots[i])

        with Form(delivery) as delivery_form:
            with delivery_form.move_ids.edit(0) as move_form:
                # Adds S1, S2, S3
                move_form.lot_ids = serials[:3]
                self.assertEqual(move_form.quantity, 5 / 10)
            with delivery_form.move_ids.edit(1) as move_form:
                # Adds lot1, lot2, lot3
                move_form.lot_ids = lots[:3]
                self.assertEqual(move_form.quantity, 80.0)
        self.assertRecordValues(delivery.move_ids, [{'quantity': 5 / 10}, {'quantity': 80.0}])
        self.assertRecordValues(delivery.move_ids[0].move_line_ids, [
            {'quantity': 1.0, 'lot_id': serials[0].id, 'location_id': sublocations[0].id, 'uom_id': self.uom_unit.id},
            {'quantity': 1.0, 'lot_id': serials[1].id, 'location_id': sublocations[1].id, 'uom_id': self.uom_unit.id},
            {'quantity': 1.0, 'lot_id': serials[2].id, 'location_id': sublocations[2].id, 'uom_id': self.uom_unit.id},
            {'quantity': 1.0, 'lot_id': False, 'location_id': self.stock_location.id, 'uom_id': self.uom_unit.id},
            {'quantity': 1.0, 'lot_id': False, 'location_id': self.stock_location.id, 'uom_id': self.uom_unit.id},
        ])
        self.assertRecordValues(delivery.move_ids[1].move_line_ids, [
            {'quantity': 20.0, 'lot_id': lots[0].id, 'location_id': sublocations[0].id},
            {'quantity': 10.0, 'lot_id': lots[1].id, 'location_id': sublocations[0].id},
            {'quantity': 10.0, 'lot_id': lots[1].id, 'location_id': sublocations[1].id},
            {'quantity': 20.0, 'lot_id': lots[2].id, 'location_id': sublocations[2].id},
            {'quantity': 20.0, 'lot_id': False, 'location_id': self.stock_location.id},
        ])

        with Form(delivery) as delivery_form:
            with delivery_form.move_ids.edit(0) as move_form:
                # Removes S1, S2 but adds S4 -> S9, 2 additional units required
                move_form.lot_ids = serials[2:]
                self.assertEqual(move_form.quantity, 7 / 10)
                # Add back S1, 1 additional unit required
                move_form.lot_ids = serials[0] + serials[2:]
                self.assertEqual(move_form.quantity, 8 / 10)
            with delivery_form.move_ids.edit(1) as move_form:
                # Remove lot1 and lot2 which frees 40 units
                # adds lot4 -> lot9 (6 new lots) which should
                # not affect the quantity since the 6 new lot
                # can be added with a quantity of 6 * 10
                move_form.lot_ids = lots[2:]
                self.assertEqual(move_form.quantity, 80)
                # Add back lot1 -> 20 additional units will be required
                move_form.lot_ids = lots[0] + lots[2:]
                self.assertEqual(move_form.quantity, 100)
                # Add 30 units to force more reservation than the minimal required
                move_form.quantity = 130
        self.assertRecordValues(delivery.move_ids, [{'quantity': 8 / 10}, {'quantity': 130.0}])
        # Since S9 is not available it should be reserved from stock
        self.assertRecordValues(delivery.move_ids[0].move_line_ids, [
            {'quantity': 1.0, 'lot_id': serials[0].id, 'location_id': sublocations[0].id},
            {'quantity': 1.0, 'lot_id': serials[2].id, 'location_id': sublocations[2].id},
            {'quantity': 1.0, 'lot_id': serials[3].id, 'location_id': sublocations[0].id},
            {'quantity': 1.0, 'lot_id': serials[4].id, 'location_id': sublocations[1].id},
            {'quantity': 1.0, 'lot_id': serials[5].id, 'location_id': sublocations[2].id},
            {'quantity': 1.0, 'lot_id': serials[6].id, 'location_id': sublocations[0].id},
            {'quantity': 1.0, 'lot_id': serials[7].id, 'location_id': sublocations[1].id},
            {'quantity': 1.0, 'lot_id': serials[8].id, 'location_id': self.stock_location.id},
        ])
        # Since Lot9 is not available it should be reserved from stock
        self.assertRecordValues(delivery.move_ids[1].move_line_ids, [
            {'quantity': 20.0, 'lot_id': lots[0].id, 'location_id': sublocations[0].id},
            {'quantity': 20.0, 'lot_id': lots[2].id, 'location_id': sublocations[2].id},
            {'quantity': 20.0, 'lot_id': lots[3].id, 'location_id': sublocations[2].id},
            {'quantity': 10.0, 'lot_id': lots[3].id, 'location_id': sublocations[0].id},
            {'quantity': 20.0, 'lot_id': lots[4].id, 'location_id': sublocations[1].id},
            {'quantity': 10.0, 'lot_id': lots[5].id, 'location_id': sublocations[2].id},
            {'quantity': 10.0, 'lot_id': lots[6].id, 'location_id': sublocations[0].id},
            {'quantity': 10.0, 'lot_id': lots[7].id, 'location_id': sublocations[1].id},
            {'quantity': 10.0, 'lot_id': lots[8].id, 'location_id': self.stock_location.id},
        ])

    def test_validate_picking_twice(self):
        """
        Check that validating an already validated picking bypasses the call.
        """
        picking = self.env['stock.picking'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_out.id,
            'move_ids': [
                Command.create({
                    'product_id': self.productA.id,
                    'product_uom_qty': 50,
                    'location_id': self.stock_location.id,
                    'location_dest_id': self.customer_location.id,
                    'uom_id': self.productA.uom_id.id,
                }),
            ],
        })
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        self.assertRecordValues(picking.move_ids, [
            {'quantity': 50.0, 'state': 'done'}
        ])
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        self.assertRecordValues(picking.move_ids, [
            {'quantity': 50.0, 'state': 'done'}
        ])

    def test_picking_destination_from_operation_type_and_contact(self):
        """
        Check which destination a delivery gets when both its operation type and
        its contact define one.
        """
        customer_stock, customer_location, transit_location = self.env['stock.location'].create([
            {'name': 'Customer stock', 'usage': 'customer', 'location_id': self.customer_location.id},
            {'name': 'Customer location', 'usage': 'customer', 'location_id': self.customer_location.id},
            {'name': 'Inter-warehouse transit', 'usage': 'transit', 'location_id': self.stock_location.id},
        ])
        custom_delivery_type = self.env['stock.picking.type'].sudo().create({
            'name': 'Deliver Super Customer',
            'code': 'outgoing',
            'sequence_code': 'DSC',
            'warehouse_id': self.warehouse_1.id,
            'default_location_src_id': self.warehouse_1.lot_stock_id.id,
            'default_location_dest_id': customer_stock.id,
        })
        delivery_type = self.picking_type_out
        customer, sibling_company = self.env['res.partner'].create([
            {'name': 'Customer', 'property_stock_customer': customer_location.id},
            {'name': 'Sibling company', 'property_stock_customer': transit_location.id},
        ])
        customer_without_location = self.partner_1
        for picking_type, contact, expected_location in [
            (delivery_type, customer, customer_location),
            (delivery_type, sibling_company, transit_location),
            (custom_delivery_type, customer_without_location, customer_stock),
            (custom_delivery_type, customer, customer_location),
        ]:
            with self.subTest(operation_type=picking_type.name, contact=contact.name):
                picking_form = Form(self.env['stock.picking'].with_context(default_picking_type_id=picking_type.id))
                picking_form.partner_id = contact
                self.assertEqual(picking_form.save().location_dest_id, expected_location)

    def test_picking_source_from_operation_type_and_contact(self):
        """
        Check which source a receipt gets when both its operation type and
        its contact define one.
        """
        vendor_stock, vendor_location, transit_location = self.env['stock.location'].create([
            {'name': 'Vendor stock', 'usage': 'supplier', 'location_id': self.supplier_location.id},
            {'name': 'Vendor location', 'usage': 'supplier', 'location_id': self.supplier_location.id},
            {'name': 'Inter-warehouse transit', 'usage': 'transit', 'location_id': self.stock_location.id},
        ])
        custom_receipt_type = self.env['stock.picking.type'].sudo().create({
            'name': 'Receive Super Vendor',
            'code': 'incoming',
            'sequence_code': 'RSV',
            'warehouse_id': self.warehouse_1.id,
            'default_location_src_id': vendor_stock.id,
            'default_location_dest_id': self.warehouse_1.lot_stock_id.id,
        })
        receipt_type = self.picking_type_in
        vendor, sibling_company = self.env['res.partner'].create([
            {'name': 'Vendor', 'property_stock_supplier': vendor_location.id},
            {'name': 'Sibling company', 'property_stock_supplier': transit_location.id},
        ])
        vendor_without_location = self.partner_1
        for picking_type, contact, expected_location in [
            (receipt_type, vendor, vendor_location),
            (receipt_type, sibling_company, transit_location),
            (custom_receipt_type, vendor_without_location, vendor_stock),
            (custom_receipt_type, vendor, vendor_location),
        ]:
            with self.subTest(operation_type=picking_type.name, contact=contact.name):
                picking_form = Form(self.env['stock.picking'].with_context(default_picking_type_id=picking_type.id))
                picking_form.partner_id = contact
                self.assertEqual(picking_form.save().location_id, expected_location)


class TestStockUOM(TestStockCommon):
    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'stock.group_stock_user',
    )

    _test_user_name = 'Test Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        dp = cls.env.ref('uom.decimal_product_uom')
        dp.digits = 7

    def test_pickings_transfer_with_different_uom_and_back_orders(self):
        """ Picking transfer with diffrent unit of meassure. """
        # weight category

        T_LBS = self.env['uom.uom'].create({
            'name': 'T-LBS',
        })
        T_GT = self.env['uom.uom'].create({
            'name': 'T-GT',
            'relative_factor': 2240.00,
            'relative_uom_id': T_LBS.id,
        })
        T_TEST = self.env['product.product'].create({
            'name': 'T_TEST',
            'is_storable': True,
            'uom_ids': [Command.link(T_LBS.id)],
            'tracking': 'lot',
        })

        picking_in = self.env['stock.picking'].create({
            'picking_type_id': self.picking_type_in.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'state': 'draft',
        })
        move = self.env['stock.move'].create({
            'product_id': T_TEST.id,
            'product_uom_qty': 60,
            'uom_id': T_GT.id,
            'picking_id': picking_in.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
        })
        picking_in.action_confirm()
        picking_in.do_unreserve()

        self.assertEqual(move.product_uom_qty, 60.00, 'Wrong T_GT quantity')
        self.assertEqual(move.product_qty, 134400.00, 'Wrong T_LBS quantity')

        lot = self.env['stock.lot'].create({'name': 'Lot TEST', 'product_id': T_TEST.id})
        self.env['stock.move.line'].create({
            'move_id': move.id,
            'product_id': T_TEST.id,
            'uom_id': T_LBS.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'quantity': 42760.00,
            'lot_id': lot.id,
        })
        picking_in.move_ids.picked = True
        picking_in._action_done()
        back_order_in = self.env['stock.picking'].search([('backorder_id', '=', picking_in.id)])

        self.assertEqual(len(back_order_in), 1.00, 'There should be one back order created')
        # picking_in: 42760.00 / 2240 -> 19.0892857
        # backorder: 60 - 19.0892857 -> 40.9107143 * 2240
        self.assertEqual(back_order_in.move_ids.product_qty, 91640.000032, 'There should be one back order created')

    def test_move_product_with_different_uom(self):
        """ Product defined in g with 0.01 rounding
        Decimal Accuracy (DA) 3 digits.
        Quantity on hand: 149.88g
        Picking of 1kg
        kg has 0.0001 rounding
        Due to conversions, we may end up reserving 150g
        (more than the quantity in stock), we check that
        we reserve less than the quantity in stock
        """
        precision = self.env.ref('uom.decimal_product_uom')
        precision.sudo().digits = 3

        product_G = self.env['product.product'].create({
            'name': 'Product G',
            'is_storable': True,
            'uom_id': self.uom_gm.id,
        })

        self.env['stock.quant']._update_available_quantity(product_G, self.stock_location, 149.88)
        self.assertEqual(len(product_G.stock_quant_ids), 1, 'One quant should exist for the product.')
        quant = product_G.stock_quant_ids

        # transfer 1kg of product_G
        picking = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })

        move = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_id': picking.id,
            'product_id': product_G.id,
            'uom_id': self.uom_kg.id,
            'product_uom_qty': 1,
        })

        self.assertEqual(move.uom_id.id, self.uom_kg.id)
        self.assertEqual(move.product_uom_qty, 1.0)

        picking.action_confirm()
        picking.action_assign()

        self.assertEqual(len(picking.move_line_ids), 1, 'One move line should exist for the picking.')
        move_line = picking.move_line_ids
        # check that we do not reserve more (in the same UOM) than the quantity in stock
        self.assertEqual(quant.quantity, 149.88)
        # check that we reserve the same quantity in the ml and the quant
        self.assertEqual(move_line.quantity_product_uom, quant.reserved_quantity)


class TestRoutes(TestStockCommon):
    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'stock.group_stock_manager',
    )

    _test_user_name = 'Test Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product1 = cls.env['product.product'].create({
            'name': 'product a',
            'is_storable': True,
        })
        cls.partner = cls.env['res.partner'].create({'name': 'Partner'})

    def _enable_pick_ship(self):
        # create and get back the pick ship route
        self.warehouse_1.delivery_steps = 'pick_ship'
        self.pick_ship_route = self.warehouse_1.route_ids.filtered(lambda r: '(pick + ship)' in r.name)

    def test_replenish_pick_ship_1(self):
        """ Creates 2 warehouses and make a replenish using one warehouse
        to ressuply the other one, Then check if the quantity and the product are matching
        """
        self.product_uom_qty = 42

        warehouse_1 = self.warehouse_1
        warehouse_2 = self.env['stock.warehouse'].sudo().create({
            'name': 'Small Warehouse',
            'code': 'SWH'
        })
        warehouse_1.resupply_wh_ids = [Command.set([warehouse_2.id])]
        resupply_route = self.env['stock.route'].search([('supplier_wh_id', '=', warehouse_2.id), ('supplied_wh_id', '=', warehouse_1.id)])
        self.assertTrue(resupply_route, "Ressuply route not found")
        self.product1.route_ids = [Command.set([resupply_route.id, self.route_mto.id])]

        replenish_wizard = self.env['product.replenish'].with_context(default_product_tmpl_id=self.product1.product_tmpl_id.id).create({
            'product_id': self.product1.id,
            'product_tmpl_id': self.product1.product_tmpl_id.id,
            'uom_id': self.uom_unit.id,
            'quantity': self.product_uom_qty,
            'warehouse_id': self.warehouse_1.id,
        })

        genrated_picking = replenish_wizard.launch_replenishment()
        links = genrated_picking.get("params", {}).get("links")
        url = links and links[0].get("url", "") or ""
        picking_id, model_name = self.url_extract_rec_id_and_model(url)

        last_picking_id = False
        if picking_id and model_name:
            last_picking_id = self.env[model_name].browse(int(picking_id))
        self.assertTrue(last_picking_id, 'Picking not found')
        move_line = last_picking_id.move_ids.search([('product_id', '=', self.product1.id)])
        self.assertTrue(move_line,'The product is not in the picking')
        self.assertEqual(move_line[0].product_uom_qty, self.product_uom_qty, 'Quantities does not match')
        self.assertEqual(move_line[1].product_uom_qty, self.product_uom_qty, 'Quantities does not match')

    def test_pick_ship_from_subloc(self):
        """ Checks that if a picking is sent to a sublocation of its original destination during the pick->ship route,
        it will still trigger the push rule from the sublocation as well to continue the route.
        """
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        warehouse.delivery_steps = 'pick_ship'
        subloc = self.env['stock.location'].create({
            'name': 'Fancy Spot',
            'location_id': warehouse.wh_output_stock_loc_id.id,
            'usage': 'internal',
        })

        # Create first move from Stock -> Output
        pick_move = self.env['stock.move'].create({
            'picking_type_id': warehouse.pick_type_id.id,
            'location_id': warehouse.lot_stock_id.id,
            'product_id': self.product1.id,
            'product_uom_qty': 1
        })
        pick_move._action_confirm()
        self.assertEqual(pick_move.location_dest_id, warehouse.wh_output_stock_loc_id)

        # Change destination of picking to sublocation of Output & Validate the picking
        pick_move.write({'quantity': 1, 'picked': True})
        pick_move.picking_id.location_dest_id = subloc
        pick_move.picking_id._action_done()

        # Output -> Customer rule should trigger, creating the next step
        self.assertEqual(pick_move.location_dest_id, subloc)
        self.assertEqual(len(pick_move.move_dest_ids), 1)
        self.assertEqual(pick_move.move_dest_ids.location_id, subloc)

    def test_2_steps_delivery_reaches_customer_subloc(self):
        """
        Ensure Customer subloc destination of a 2-steps delivery is reached.

        Test Case:
        ==========
        1. Create child location from Partners/Customer
        2. Create delivery with the created subloc as final destination
        3. confirm the delivery
        4. check the ship move is created with the destination as the subloc
        """

        self._enable_pick_ship()

        # Create sublocation of Customer
        subloc = self.env['stock.location'].create({
            'name': 'Fancy Spot',
            'location_id': self.customer_location.id,
            'usage': 'internal',
        })

        pick_move = self.env['stock.move'].create({
            'picking_type_id': self.warehouse_1.pick_type_id.id,
            'location_id': self.warehouse_1.lot_stock_id.id,
            'product_id': self.product1.id,
            'product_uom_qty': 1,
            'forecasted_location_id': subloc.id,
        })
        pick_move._action_confirm()
        self.assertEqual(pick_move.location_dest_id, self.warehouse_1.wh_output_stock_loc_id)

        # Validate the picking
        pick_move.write({'quantity': 1, 'picked': True})
        pick_move.picking_id._action_done()

        # Output -> Customer rule should trigger, creating the next step that reaches sublocation
        self.assertEqual(len(pick_move.move_dest_ids), 1)
        self.assertEqual(pick_move.move_dest_ids.location_dest_id, subloc)

    def test_push_rule_on_move_1(self):
        """ Create a route with a push rule, force it on a move, check that it is applied.
        """
        self._enable_pick_ship()

        push_location = self.env['stock.location'].create({
            'location_id': self.stock_location.location_id.id,
            'name': 'push location',
        })

        # TODO: maybe add a new type on the "applicable on" fields?
        route = self.env['stock.route'].create({
            'name': 'new route',
            'rule_ids': [Command.create({
                'name': 'create a move to push location',
                'location_src_id': self.stock_location.id,
                'location_dest_id': push_location.id,
                'company_id': self.env.company.id,
                'action': 'push',
                'auto': 'manual',
                'picking_type_id': self.picking_type_in.id,
            })],
        })
        move1 = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': self.product1.id,
            'uom_id': self.uom_unit.id,
            'product_uom_qty': 1.0,
            'route_ids': [Command.link(route.id)],
        })
        move1._action_confirm()
        # Need to complete the move to trigger the push rules
        move1.write({'quantity': 1, 'picked': True})
        move1._action_done()

        pushed_move = move1.move_dest_ids
        self.assertEqual(pushed_move.location_dest_id.id, push_location.id)

    def test_location_dest_update(self):
        """ Check the location dest of a stock move changed by a push rule
        with auto field set to transparent is done correctly. The stock_move
        is create with the move line directly to pass into action_confirm() via
        action_done(). """
        new_loc = self.env['stock.location'].create({
            'name': 'New_location',
            'usage': 'internal',
        })
        picking_type = self.env['stock.picking.type'].sudo().create({
            'name': 'new_picking_type',
            'code': 'internal',
            'sequence_code': 'NPT',
            'default_location_src_id': self.stock_location.id,
            'default_location_dest_id': new_loc.id,
            'warehouse_id': self.warehouse_1.id,
        })
        route = self.env['stock.route'].create({
            'name': 'new route',
            'rule_ids': [Command.create({
                'name': 'create a move to push location',
                'location_src_id': self.stock_location.id,
                'location_dest_id': new_loc.id,
                'company_id': self.env.company.id,
                'action': 'push',
                'auto': 'transparent',
                'picking_type_id': picking_type.id,
            })],
        })
        product = self.env['product.product'].create({
            'name': 'new_product',
            'is_storable': True,
            'route_ids': [Command.link(route.id)],
        })
        move1 = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': product.id,
            'product_uom_qty': 1.0,
            'uom_id': self.uom_unit.id,
            'move_line_ids': [Command.create({
                'product_id': product.id,
                'uom_id': self.uom_unit.id,
                'location_id': self.supplier_location.id,
                'location_dest_id': self.stock_location.id,
                'quantity': 1.00,
            })],
        })
        move1.picked = True
        move1._action_done()
        self.assertEqual(move1.location_dest_id, new_loc)
        positive_quant = product.stock_quant_ids.filtered(lambda q: q.quantity > 0)
        self.assertEqual(positive_quant.location_id, new_loc)

    def test_mtso_mto_adjust_01(self):
        """ Run '_adjust_procure_method' for products A & B:
        - Product A has 5.0 available
        - Product B has 3.0 available
        Stock moves (SM) are created for 4.0 units
        After '_adjust_procure_method':
        - SM for A is 'make_to_stock'
        - SM for B is 'make_to_stock'
        """
        final_location = self.partner.property_stock_customer
        product_A = self.env['product.product'].create({
            'name': 'Product A',
            'is_storable': True,
        })
        product_B = self.env['product.product'].create({
            'name': 'Product B',
            'is_storable': True,
        })

        # We alter one rule and we set it to 'mts_else_mto'
        rule = self.env['stock.rule']._get_rule(product_A, final_location, {'warehouse_id': self.warehouse_1})
        rule.procure_method = 'mts_else_mto'

        self.env['stock.quant']._update_available_quantity(product_A, self.stock_location, 5.0)
        self.env['stock.quant']._update_available_quantity(product_B, self.stock_location, 3.0)

        move_tmpl = {
            'uom_id': self.uom_unit.id,
            'product_uom_qty': 4.0,
            'location_id': self.stock_location.id,
            'location_dest_id': self.partner.property_stock_customer.id,
            'warehouse_id': self.warehouse_1.id,
        }
        move_A_vals = dict(move_tmpl)
        move_A_vals.update({
            'product_id': product_A.id,
        })
        move_A = self.env['stock.move'].create(move_A_vals)
        move_B_vals = dict(move_tmpl)
        move_B_vals.update({
            'product_id': product_B.id,
        })
        move_B = self.env['stock.move'].create(move_B_vals)
        moves = move_A + move_B

        self.assertEqual(move_A.procure_method, 'make_to_stock', 'Move A should be "make_to_stock"')
        self.assertEqual(move_B.procure_method, 'make_to_stock', 'Move B should be "make_to_stock"')
        moves._adjust_procure_method()
        self.assertEqual(move_A.procure_method, 'make_to_stock', 'Move A should be "make_to_stock"')
        self.assertEqual(move_B.procure_method, 'make_to_stock', 'Move B should be "make_to_stock"')

    def test_location_for_forecast_in_push(self):
        """
        Check that the forecasted_location_id is propagated as location_dest_id
        at the end of a push chain.
        """
        warehouse = self.warehouse_1
        warehouse.delivery_steps = 'pick_ship'
        final_location = self.env['stock.location'].create({
            'name': 'Partner Stock',
            'location_id': self.partner.property_stock_customer.id,
        })
        pick = self.env['stock.picking'].create({
            'partner_id': self.partner.id,
            'location_id': warehouse.lot_stock_id.id,
            'location_dest_id': warehouse.wh_output_stock_loc_id.id,
            'picking_type_id': warehouse.pick_type_id.id,
            'move_ids': [Command.create({
                'location_id': warehouse.lot_stock_id.id,
                'location_dest_id': warehouse.wh_output_stock_loc_id.id,
                'forecasted_location_id': final_location.id,
                'product_id': self.product.id,
                'uom_id': self.product.uom_id.id,
                'product_uom_qty': 1.0,
            })]
        })
        pick.action_confirm()
        pick.button_validate()
        ship = pick.move_ids.move_dest_ids.picking_id
        self.assertEqual(ship.location_dest_id, final_location)
        self.assertEqual(ship.move_ids.location_dest_id, final_location)

    def test_push_rule_moves_source_location(self):
        """
        Check that the source location on pushed moves is accurately set to be the
        rule.location_src_id if it's a child of the old_move.location_dest_id
        """
        warehouse = self.warehouse_1
        warehouse.reception_steps = 'two_steps'
        input_subloc = self.env['stock.location'].create({
            'name': 'Sublocation',
            'location_id': warehouse.wh_input_stock_loc_id.id,
        })
        self.env['stock.rule'].create({
            'name': 'Input/Sub -> Scrap',
            'location_src_id': input_subloc.id,
            'location_dest_id': self.scrap_location.id,
            'route_id': warehouse.reception_route_id.id,
            'company_id': self.env.company.id,
            'picking_type_id': self.picking_type_in.id,
            'action': 'push',
            'auto': 'manual',
        })

        move = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': warehouse.wh_input_stock_loc_id.id,
            'picking_type_id': self.picking_type_in.id,
            'product_id': self.product1.id,
            'uom_id': self.uom_unit.id,
            'product_uom_qty': 2.0,
            'move_line_ids': [
                Command.create({
                    'location_dest_id': input_subloc.id,
                    'quantity': 1.0,
                }),
                Command.create({
                    'location_dest_id': warehouse.wh_input_stock_loc_id.id,
                    'quantity': 1.0,
                }),
            ],
        })
        move.picked = True
        move._action_done()

        self.assertEqual(len(move.move_dest_ids), 2)
        push_move_a, push_move_b = move.move_dest_ids
        self.assertEqual(push_move_a.location_id, input_subloc)
        self.assertEqual(push_move_b.location_id, warehouse.wh_input_stock_loc_id)
        self.assertEqual(push_move_a.location_dest_id, self.scrap_location)
        self.assertEqual(push_move_b.location_dest_id, self.stock_location)
        self.assertNotEqual(push_move_a.picking_id, push_move_b.picking_id)
        self.assertEqual(push_move_a.picking_id.location_id, input_subloc)
        self.assertEqual(push_move_b.picking_id.location_id, warehouse.wh_input_stock_loc_id)


class TestAutoAssign(TestStockCommon):
    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'stock.group_stock_manager',
    )

    _test_user_name = 'Test Product Manager'

    def create_pick_ship(self):
        self.warehouse_1.delivery_route_id.rule_ids.action = 'pull'
        picking_client = self.env['stock.picking'].create({
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })

        dest = self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 10,
            'uom_id': self.productA.uom_id.id,
            'picking_id': picking_client.id,
            'location_id': self.pack_location.id,
            'location_dest_id': self.customer_location.id,
            'state': 'waiting',
            'procure_method': 'make_to_order',
        })

        picking_pick = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.pack_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })

        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 10,
            'uom_id': self.productA.uom_id.id,
            'picking_id': picking_pick.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.pack_location.id,
            'move_dest_ids': [Command.link(dest.id)],
            'state': 'confirmed',
        })
        return picking_pick, picking_client

    def test_auto_assign_0(self):
        """Create a outgoing MTS move without enough products in stock, then
        validate a incoming move to check if the outgoing move is automatically
        assigned.
        """
        self.picking_type_out.reservation_method = 'at_confirm'

        # create customer picking and move
        customer_picking = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        customer_move = self.env['stock.move'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'product_id': self.productA.id,
            'uom_id': self.productA.uom_id.id,
            'product_uom_qty': 10.0,
            'picking_id': customer_picking.id,
            'picking_type_id': self.picking_type_out.id,
        })
        customer_picking.action_confirm()
        customer_picking.action_assign()
        self.assertEqual(customer_move.state, 'confirmed')
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.stock_location), 0)

        # create supplier picking and move
        supplier_picking = self.env['stock.picking'].create({
            'location_id': self.customer_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
            'state': 'draft',
        })
        supplier_move = self.env['stock.move'].create({
            'location_id': self.customer_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': self.productA.id,
            'uom_id': self.productA.uom_id.id,
            'product_uom_qty': 10.0,
            'picking_id': supplier_picking.id,
        })
        supplier_picking.action_confirm()
        supplier_picking.action_assign()
        supplier_move.picked = True
        supplier_picking._action_done()

        # customer move should be automatically assigned and no more available product in stock
        self.assertEqual(customer_move.state, 'assigned')
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.stock_location), 0)

    def test_auto_assign_1(self):
        """Create a outgoing MTO move without enough products, then validate a
        move to make it available to check if the outgoing move is not
        automatically assigned.
        """
        picking_pick, picking_client = self.create_pick_ship()
        self.picking_type_out.reservation_method = 'at_confirm'

        # make some stock
        self.env['stock.quant']._update_available_quantity(self.productA, self.stock_location, 10.0)

        # create another move to make product available in pack_location
        picking_pick_2 = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.pack_location.id,
            'picking_type_id': self.picking_type_out.id,
            'state': 'draft',
        })
        self.MoveObj.create({
            'product_id': self.productA.id,
            'product_uom_qty': 10,
            'uom_id': self.productA.uom_id.id,
            'picking_id': picking_pick_2.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.pack_location.id,
            'state': 'confirmed',
        })
        picking_pick_2.action_assign()
        picking_pick_2.move_ids[0].move_line_ids[0].quantity = 10.0
        picking_pick_2.move_ids[0].picked = True
        picking_pick_2._action_done()

        self.assertEqual(picking_client.state, 'waiting', "MTO moves can't be automatically assigned.")
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.pack_location), 10.0)

    def test_auto_assign_reservation_method(self):
        """Test different stock.picking.type reservation methods by:
        1. Create multiple delivery picking types with different reservation methods
        2. Create/confirm outgoing pickings for each of these picking types for a product not in stock
        3. Create/do an incoming picking that fulfills all of the outgoing pickings
        4. Check that only the correct outgoing pickings are auto_assigned
        5. Additionally check that auto-assignment at confirmation correctly works when products are in stock
        Note, default reservation method is expected to be covered by other tests.
        Also check reservation_dates are as expected
        """

        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.stock_location), 0)
        picking_type_out1 = self.picking_type_out.sudo().copy()
        picking_type_out2 = picking_type_out1.copy()
        picking_type_out3 = picking_type_out1.copy()
        picking_type_out4 = picking_type_out1.copy()
        picking_type_out1.reservation_method = 'manual'
        picking_type_out2.reservation_method = 'by_date'
        picking_type_out2.reservation_days_before = '1'
        picking_type_out3.reservation_method = 'by_date'
        picking_type_out3.reservation_days_before = '10'
        picking_type_out4.reservation_method = 'at_confirm'

        # 'manual' assign picking => should never auto-assign
        customer_picking1 = self.env['stock.picking'].create({
            'name': "Delivery 1",
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': picking_type_out1.id,
            'state': 'draft',
        })

        # 'by_date' picking w/ 1 day before scheduled date auto-assign setting, set to 5 days in advance => shouldn't auto-assign
        customer_picking2 = customer_picking1.copy({'name': "Delivery 2",
                                                    'picking_type_id': picking_type_out2.id,
                                                    'scheduled_date': customer_picking1.scheduled_date + timedelta(days=5)})
        # 'by_date' picking w/ 10 days before scheduled date auto-assign setting, set to 5 days in advance => should auto-assign
        customer_picking3 = customer_picking2.copy({'name': "Delivery 3", 'picking_type_id': picking_type_out3.id})
        customer_picking4 = customer_picking3.copy({'name': "Delivery 4", 'picking_type_id': picking_type_out3.id})
        # 'at_confirm' picking
        customer_picking5 = customer_picking1.copy({'name': "Delivery 5", 'picking_type_id': picking_type_out4.id})

        # create their associated moves (needs to be in form view so compute functions properly trigger)
        customer_picking1 = Form(customer_picking1)
        with customer_picking1.move_ids.new() as move:
            move.product_id = self.productA
            move.product_uom_qty = 10
        customer_picking1 = customer_picking1.save()

        customer_picking2 = Form(customer_picking2)
        with customer_picking2.move_ids.new() as move:
            move.product_id = self.productA
            move.product_uom_qty = 10
        customer_picking2 = customer_picking2.save()

        customer_picking3 = Form(customer_picking3)
        with customer_picking3.move_ids.new() as move:
            move.product_id = self.productA
            move.product_uom_qty = 10
        customer_picking3 = customer_picking3.save()

        customer_picking4 = Form(customer_picking4)
        with customer_picking4.move_ids.new() as move:
            move.product_id = self.productA
            move.product_uom_qty = 10
        customer_picking4 = customer_picking4.save()

        customer_picking5 = Form(customer_picking5)
        with customer_picking5.move_ids.new() as move:
            move.product_id = self.productA
            move.product_uom_qty = 10
        customer_picking5 = customer_picking5.save()

        customer_picking1.action_assign()
        customer_picking2.action_assign()
        customer_picking3.action_assign()
        self.assertEqual(customer_picking1.move_ids.quantity, 0, "There should be no products available to reserve yet.")
        self.assertEqual(customer_picking2.move_ids.quantity, 0, "There should be no products available to reserve yet.")
        self.assertEqual(customer_picking3.move_ids.quantity, 0, "There should be no products available to reserve yet.")

        self.assertFalse(customer_picking1.move_ids.reservation_date, "Reservation Method: 'manual' shouldn't have a reservation_date")
        self.assertEqual(customer_picking2.move_ids.reservation_date, (customer_picking2.scheduled_date - timedelta(days=1)).date(),
                         "Reservation Method: 'by_date' should have a reservation_date = scheduled_date - reservation_days_before")
        self.assertFalse(customer_picking5.move_ids.reservation_date, "Reservation Method: 'at_confirm' shouldn't have a reservation_date until confirmed")

        # create supplier picking and move
        supplier_picking = self.env['stock.picking'].create({
            'location_id': self.customer_location.id,
            'location_dest_id': self.stock_location.id,
            'picking_type_id': self.picking_type_in.id,
            'state': 'draft',
        })
        supplier_move = self.env['stock.move'].create({
            'location_id': self.customer_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': self.productA.id,
            'uom_id': self.productA.uom_id.id,
            'product_uom_qty': 50.0,
            'picking_id': supplier_picking.id,
        })
        supplier_move.quantity = 50
        supplier_move.picked = True
        supplier_picking._action_done()

        self.assertEqual(customer_picking1.move_ids.quantity, 0, "Reservation Method: 'manual' shouldn't ever auto-assign")
        self.assertEqual(customer_picking2.move_ids.quantity, 0, "Reservation Method: 'by_date' shouldn't auto-assign when not within reservation date range")
        self.assertEqual(customer_picking3.move_ids.quantity, 10, "Reservation Method: 'by_date' should auto-assign when within reservation date range")
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.productA, self.stock_location), 40)

        customer_picking4.action_confirm()
        customer_picking5.action_confirm()
        self.assertEqual(customer_picking4.move_ids.quantity, 10, "Reservation Method: 'by_date' should auto-assign when within reservation date range at confirmation")
        self.assertEqual(customer_picking5.move_ids.quantity, 10, "Reservation Method: 'at_confirm' should auto-assign at confirmation")

    def test_serial_lot_ids(self):
        self.product_serial = self.env['product.product'].create({
            'name': 'PSerial',
            'is_storable': True,
            'tracking': 'serial',
        })

        move = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': self.product_serial.id,
            'uom_id': self.uom_unit.id,
            'picking_type_id': self.picking_type_in.id,
        })
        self.assertEqual(move.state, 'draft')
        lot1 = self.env['stock.lot'].create({
            'name': 'serial1',
            'product_id': self.product_serial.id,
        })
        lot2 = self.env['stock.lot'].create({
            'name': 'serial2',
            'product_id': self.product_serial.id,
        })
        lot3 = self.env['stock.lot'].create({
            'name': 'serial3',
            'product_id': self.product_serial.id,
        })
        move.lot_ids = [Command.link(lot1.id)]
        move.lot_ids = [Command.link(lot2.id)]
        move.lot_ids = [Command.link(lot3.id)]
        self.assertEqual(move.quantity, 3.0)
        move.lot_ids = [Command.unlink(lot2.id)]
        self.assertEqual(move.quantity, 2.0)

        move = self.env['stock.move'].create({
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'product_id': self.product_serial.id,
            'uom_id': self.uom_dozen.id,
            'picking_type_id': self.picking_type_in.id,
        })
        move.lot_ids = [Command.link(lot1.id)]
        move.lot_ids = [Command.link(lot2.id)]
        move.lot_ids = [Command.link(lot3.id)]
        self.assertEqual(move.quantity, 3.0/12.0)

    def test_do_not_merge_deliveries_with_different_partner(self):
        """
        Check that the delivery orders generated by a manual pick of a 2 steps delivery
        warehouse are only merged if they are associated to the same partner.
        """
        warehouse = self.env['stock.warehouse'].sudo().create({
            'name': 'Warehouse test',
            'code': 'TEST',
            'delivery_steps': 'pick_ship',
        })
        (partner_1, partner_2) = self.env['res.partner'].sudo().create([
            {
                "name": "Bob",
            },
            {
                "name": "Jean"
            },
        ])
        pick_1 = self.env['stock.picking'].create({
            'picking_type_id': warehouse.pick_type_id.id,
            'location_dest_id': warehouse.wh_output_stock_loc_id.id,
            'location_id': warehouse.lot_stock_id.id,
            'partner_id': partner_1.id,
            'move_ids': [
                Command.create({
                    'product_id': self.productA.id,
                    'product_uom_qty': 2,
                    'uom_id': self.productA.uom_id.id,
                    'location_dest_id': warehouse.wh_output_stock_loc_id.id,
                    'location_id': warehouse.lot_stock_id.id,
                }),
                Command.create({
                    'product_id': self.productB.id,
                    'product_uom_qty': 3,
                    'uom_id': self.productB.uom_id.id,
                    'location_dest_id': warehouse.wh_output_stock_loc_id.id,
                    'location_id': warehouse.lot_stock_id.id,
                }),

            ]
        })
        pick_1.action_confirm()
        for move in pick_1.move_ids:
            move.quantity = move.product_uom_qty
        pick_1.button_validate()
        delivery_order_1 = self.env['stock.picking'].search([('partner_id', '=', partner_1.id), ('picking_type_id', '=', warehouse.out_type_id.id)], limit=1)
        self.assertEqual(delivery_order_1.partner_id, partner_1)
        self.assertEqual(delivery_order_1.move_ids.mapped('product_id'), self.productA | self.productB)
        self.assertEqual(delivery_order_1.move_ids.mapped('product_uom_qty'), [2.0, 3.0])
        pick_2 = self.env['stock.picking'].create({
            'picking_type_id': warehouse.pick_type_id.id,
            'location_dest_id': warehouse.wh_output_stock_loc_id.id,
            'location_id': warehouse.lot_stock_id.id,
            'partner_id': partner_2.id,
            'move_ids': [Command.create({
                'product_id': self.productA.id,
                'product_uom_qty': 1,
                'uom_id': self.productA.uom_id.id,
                'location_dest_id': warehouse.wh_output_stock_loc_id.id,
                'location_id': warehouse.lot_stock_id.id,
            })]
        })
        pick_2.action_confirm()
        pick_2.move_ids.quantity = 1
        pick_2.button_validate()
        self.assertEqual(delivery_order_1, self.env['stock.picking'].search([('partner_id', '=', partner_1.id), ('picking_type_id', '=', warehouse.out_type_id.id)], limit=1))
        delivery_order_2 = self.env['stock.picking'].search([('partner_id', '=', partner_2.id), ('picking_type_id', '=', warehouse.out_type_id.id)], limit=1)
        self.assertEqual(delivery_order_2.partner_id, partner_2)
        self.assertEqual(delivery_order_2.move_ids.mapped('product_id'), self.productA)
        self.assertEqual(delivery_order_2.move_ids.product_uom_qty, 1.0)

    def test_description_picking_consistent_with_product_description(self):
        """
        Ensure the description_picking of a move matches the product template's
        description in a multi-step reception process.
        """
        self.warehouse_1.reception_steps = 'two_steps'

        self.productA.product_tmpl_id.description_picking = 'transfer'
        receipt = self.env['stock.picking'].create({
            'picking_type_id': self.picking_type_in.id,
            'location_id': self.supplier_location.id,
            'move_line_ids': [Command.create({
                'product_id': self.productA.id,
                'quantity': 1,
                'description_picking': 'receipt',
            })]
        })
        receipt.button_validate()

        next_picking = receipt._get_next_transfers()
        self.assertEqual(next_picking.move_ids.description_picking, 'transfer')


class TestPickShipBackorder(TestStockCommon):
    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'stock.group_stock_manager',
    )

    _test_user_name = 'Test Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.picking_type_out.use_create_lots = True
        cls.picking_type_out.write({"sequence_code": "WH/OUT"})

        cls.product_lot = cls.env["product.product"].create(
            {
                "name": "Lot Product",
                "type": "consu",
                "is_storable": True,
                "tracking": "lot",
                "uom_id": cls.uom_unit.id,
            }
        )

        cls.lot1 = cls.env["stock.lot"].create(
            {
                "name": "LOT001",
                "product_id": cls.product_lot.id,
            }
        )
        cls.lot2 = cls.env["stock.lot"].create(
            {
                "name": "LOT002",
                "product_id": cls.product_lot.id,
            }
        )

        cls.env["stock.quant"]._update_available_quantity(
            cls.product_lot, cls.stock_location, 5.0, lot_id=cls.lot1
        )
        cls.env["stock.quant"]._update_available_quantity(
            cls.product_lot, cls.stock_location, 5.0, lot_id=cls.lot2
        )

    def test_pick_assign_and_backorder(self):
        ref = self.env["stock.reference"].create({"name": "sale order"})
        self.warehouse_1.delivery_steps = "pick_ship"
        self.env["stock.rule"].run(
            [
                self.env["stock.rule"].Procurement(
                    self.product_lot,
                    10.0,
                    self.product_lot.uom_id,
                    self.customer_location,
                    "sale_order",
                    ref.name,
                    self.warehouse_1.company_id,
                    {"warehouse_id": self.warehouse_1, "group_id": ref},
                )
            ]
        )
        picking = self.env["stock.picking"].search([("origin", "=", ref.name)], limit=1)

        picking.action_confirm()
        picking.action_assign()

        move_line_obj = picking.move_ids.move_line_ids

        pack = self.env["stock.package"].create({"name": "Test Package"})
        move_line_obj[0].write({"quantity": 2.0, "lot_id": self.lot1})
        move_line_obj[1].write({"quantity": 2.0, "lot_id": self.lot2})
        picking.move_ids.move_line_ids = [
            Command.create(
                {
                    "picking_id": picking.id,
                    "move_id": picking.move_ids[0].id,
                    "product_id": self.product_lot.id,
                    "lot_id": self.lot1.id,
                    "quantity": 3.0,
                    "result_package_id": pack.id,
                }
            )
        ]

        picking.picking_type_id.create_backorder = "always"
        picking.button_validate()

        backorder = self.env["stock.picking"].search(
            [("backorder_id", "=", picking.id)]
        )

        self.assertTrue(backorder, "Backorder should exist")

        backorder.action_assign()
        backorder.button_validate()
        self.assertEqual(backorder.state, "done")

    def test_no_internal_note_as_picking_description(self):
        """ This is to make sure that if a product has an internal note but no description for
        delivery/receipt/internal pickings, the internal note does not get used as a fallback. """
        self.productA.write({
            'description': "THIS SHOULD NEVER APPEAR ON A PICKING",
            'description_pickingin': "",
        })
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.picking_type_in.id,
            'location_id': self.supplier_location.id,
            'location_dest_id': self.stock_location.id,
            'partner_id': self.partner_1.id,
            'move_ids': [Command.create({
                'product_id': self.productA.id,
                'product_uom_qty': 1,
                'uom_id': self.productA.uom_id.id,
                'location_id': self.supplier_location.id,
                'location_dest_id': self.stock_location.id,
            })]
        })
        self.assertEqual(picking.move_ids.description_picking, self.productA.display_name)

    def test_store_picking_description(self):
        """ The picking description on each stock move should only be stored in one of 2 conditions:
        - the picking is done
        - the description was manually added """
        self.productA.description_pickingout = "DELIVERY"
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.picking_type_out.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'partner_id': self.partner_1.id,
            'move_ids': [Command.create({
                'product_id': self.productA.id,
                'product_uom_qty': 1,
                'uom_id': self.productA.uom_id.id,
                'location_id': self.stock_location.id,
                'location_dest_id': self.customer_location.id,
            }), Command.create({
                'product_id': self.productA.id,
                'product_uom_qty': 1,
                'uom_id': self.productA.uom_id.id,
                'location_id': self.stock_location.id,
                'location_dest_id': self.customer_location.id,
                'description_picking': "EXTRA DELIVERY",
            })]
        })
        self.assertFalse(picking.move_ids[0].description_picking_manual)
        self.assertEqual(picking.move_ids[1].description_picking_manual, "EXTRA DELIVERY")
        picking.action_confirm()
        self.assertFalse(picking.move_ids[0].description_picking_manual)
        self.assertEqual(picking.move_ids[1].description_picking_manual, "EXTRA DELIVERY")
        picking.move_ids.quantity = 1
        picking.button_validate()
        self.assertEqual(picking.move_ids[0].description_picking_manual, "DELIVERY")
        self.assertEqual(picking.move_ids[1].description_picking_manual, "EXTRA DELIVERY")
