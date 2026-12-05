# -*- coding: utf-8 -*-

from odoo import Command
from odoo.addons.stock.tests.common import TestStockCommon
from odoo.tests import tagged, Form
from odoo.tests.common import new_test_user


@tagged('-post_install', 'at_install')  # test_resupply_route breaks post install
class TestWarehouse(TestStockCommon):

    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'stock.group_stock_manager',  # FIXME: use base.group_stock_user
        # FIXME: warehouse configuration writes res.groups (base.group_user.implied_ids)
        # without sudo in stock.warehouse._check_multiwarehouse_group (stock/models/
        # stock_warehouse.py) and creates res.company for multi-company scenarios.
        'base.group_erp_manager',
    )

    _test_user_name = 'Test Stock & Product Manager'

    def test_inventory_product(self):
        self.product_1.is_storable = True

        product_1_quant = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.product_1.id,
            'inventory_quantity': 50.0,
            'location_id': self.warehouse_1.lot_stock_id.id,
        })
        product_1_quant.action_apply_inventory()
        # Make sure the inventory was successful
        move_in_id = self.env['stock.move'].search([('is_inventory', '=', True), ('product_id', '=', self.product_1.id)])
        self.assertEqual(len(move_in_id), 1)
        self.assertEqual(move_in_id.product_qty, 50.0)
        self.assertEqual(product_1_quant.quantity, 50.0)
        self.assertEqual(move_in_id.uom_id, self.product_1.uom_id)
        self.assertEqual(move_in_id.state, 'done')

        # Update the inventory, set to 35
        product_1_quant.inventory_quantity = 35.0
        product_1_quant.action_apply_inventory()

        # Check related move and quants
        move_ids = self.env['stock.move'].search([('is_inventory', '=', True), ('product_id', '=', self.product_1.id)])
        self.assertEqual(len(move_ids), 2)
        move_out_id = move_ids[-1]
        self.assertEqual(move_out_id.product_qty, 15.0)
        self.assertEqual(move_out_id.location_id, self.warehouse_1.lot_stock_id)
        self.assertEqual(move_out_id.location_dest_id, self.product_1.property_stock_inventory)  # Inventory loss
        self.assertEqual(move_out_id.state, 'done')

        quants = self.env['stock.quant']._gather(self.product_1, self.product_1.property_stock_inventory)
        self.assertEqual(len(quants), 1)  # One quant created for inventory loss

        # Check quantity of product in various locations: current, its parent, brother and other
        self.assertEqual(self.env['stock.quant']._gather(self.product_1, self.warehouse_1.lot_stock_id).quantity, 35.0)
        self.assertEqual(self.env['stock.quant']._gather(self.product_1, self.warehouse_1.lot_stock_id.location_id).quantity, 35.0)
        self.assertEqual(self.env['stock.quant']._gather(self.product_1, self.warehouse_1.view_location_id).quantity, 35.0)

        self.assertEqual(self.env['stock.quant']._gather(self.product_1, self.warehouse_1.wh_input_stock_loc_id).quantity, 0.0)
        self.assertEqual(self.env['stock.quant']._gather(self.product_1, self.env.ref('stock.stock_location_stock')).quantity, 0.0)

    def test_initial_quant_location(self):
        """
        When updating product quantity, new quant should have its location set
        to the stock location of the top warehouse.
        """
        warehouse = self.env['stock.warehouse'].sudo().create({
            'name': 'Mixed locations',
            'code': 'TEST',
            'sequence': 0,
        })
        warehouse.in_type_id.default_location_dest_id = self.supplier_location
        warehouse.lot_stock_id = self.stock_location

        quant = self.env['stock.quant'].new({
            'product_id': self.product_1.id,
            'inventory_quantity': 1,
        })
        quant._onchange_product_id()

        self.assertEqual(quant.location_id, self.stock_location)

    def test_basic_move(self):
        self.user_stock_manager.group_ids += self.env.ref("product.group_product_manager")
        product = self.product_3.with_user(self.user_stock_manager)
        product.is_storable = True
        picking_out = self.env['stock.picking'].create({
            'partner_id': self.partner_1.id,
            'picking_type_id': self.picking_type_out.id,
            'location_id': self.warehouse_1.lot_stock_id.id,
            'location_dest_id': self.customer_location.id,
        })
        customer_move = self.env['stock.move'].create({
            'product_id': product.id,
            'product_uom_qty': 5,
            'uom_id': product.uom_id.id,
            'picking_id': picking_out.id,
            'location_id': self.warehouse_1.lot_stock_id.id,
            'location_dest_id': self.customer_location.id,
        })
        # simulate create + onchange
        # test move values
        self.assertEqual(customer_move.uom_id, product.uom_id)
        self.assertEqual(customer_move.location_id, self.warehouse_1.lot_stock_id)
        self.assertEqual(customer_move.location_dest_id, self.customer_location)

        # confirm move, check quantity on hand and virtually available, without location context
        customer_move._action_confirm()
        self.assertEqual(product.qty_available, 0.0)
        self.assertEqual(product.virtual_available, -5.0)

        customer_move.quantity = 5
        customer_move.picked = True
        customer_move._action_done()
        self.assertEqual(product.qty_available, -5.0)

        # compensate negative quants by receiving products from supplier
        receive_move = self._create_move(product, self.supplier_location, self.warehouse_1.lot_stock_id, product_uom_qty=15)

        receive_move._action_confirm()
        receive_move.quantity = 15
        receive_move.picked = True
        receive_move._action_done()

        product._compute_quantities()
        self.assertEqual(product.qty_available, 10.0)
        self.assertEqual(product.virtual_available, 10.0)

        # new move towards customer
        customer_move_2 = self._create_move(product, self.warehouse_1.lot_stock_id, self.customer_location, product_uom_qty=2)

        customer_move_2._action_confirm()
        product._compute_quantities()
        self.assertEqual(product.qty_available, 10.0)
        self.assertEqual(product.virtual_available, 8.0)

        customer_move_2.quantity = 2.0
        customer_move_2.picked = True
        customer_move_2._action_done()
        product._compute_quantities()
        self.assertEqual(product.qty_available, 8.0)

    def test_inventory_adjustment_and_negative_quants_1(self):
        """Make sure negative quants from returns get wiped out with an inventory adjustment"""
        productA = self.env['product.product'].create({'name': 'Product A', 'is_storable': True})

        # Create a picking out and force availability
        picking_out = self.env['stock.picking'].create({
            'partner_id': self.partner_1.id,
            'picking_type_id': self.picking_type_out.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        self.env['stock.move'].create({
            'product_id': productA.id,
            'product_uom_qty': 1,
            'uom_id': productA.uom_id.id,
            'picking_id': picking_out.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        picking_out.action_confirm()
        picking_out.move_ids.quantity = 1
        picking_out.move_ids.picked = True
        picking_out._action_done()

        quant = self.env['stock.quant'].search([('product_id', '=', productA.id), ('location_id', '=', self.stock_location.id)])
        self.assertEqual(len(quant), 1)
        return_pick = picking_out._create_return()
        return_pick.move_ids.product_uom_qty = 1.0
        return_pick.action_assign()
        return_pick.button_validate()

        quant = self.env['stock.quant'].search([('product_id', '=', productA.id), ('location_id', '=', self.stock_location.id)])
        self.assertEqual(sum(quant.mapped('quantity')), 0)

    def test_inventory_adjustment_and_negative_quants_2(self):
        """Make sure negative quants get wiped out with an inventory adjustment"""
        productA = self.env['product.product'].create({'name': 'Product A', 'is_storable': True})
        location_loss = productA.property_stock_inventory

        # Create a picking out and force availability
        picking_out = self.env['stock.picking'].create({
            'partner_id': self.partner_1.id,
            'picking_type_id': self.picking_type_out.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        self.env['stock.move'].create({
            'product_id': productA.id,
            'product_uom_qty': 1,
            'uom_id': productA.uom_id.id,
            'picking_id': picking_out.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
        })
        picking_out.action_confirm()
        picking_out.move_ids.quantity = 1
        picking_out.move_ids.picked = True
        picking_out._action_done()

        # Make an inventory adjustment to set the quantity to 0
        quant = self.env['stock.quant'].search([('product_id', '=', productA.id), ('location_id', '=', self.stock_location.id)])
        self.assertEqual(len(quant), 1, "Wrong number of quants created.")
        self.assertEqual(quant.quantity, -1, "Theoretical quantity should be -1.")
        # Put the quantity back to 0
        quant.inventory_quantity = 0
        quant.action_apply_inventory()

        # The inventory adjustment should have created one
        move = self.env['stock.move'].search([('product_id', '=', productA.id), ('is_inventory', '=', True)])
        self.assertEqual(len(move), 1)
        self.assertEqual(move.product_qty, 1, "Moves created with wrong quantity.")
        self.assertEqual(move.location_id.id, location_loss.id)

        # There should be no quant in the stock location
        self.env['stock.quant']._quant_tasks()
        quants = self.env['stock.quant'].search([('product_id', '=', productA.id), ('location_id', '=', self.stock_location.id)])
        self.assertEqual(sum(quants.mapped('quantity')), 0)

        # There should be one quant in the inventory loss location
        quant = self.env['stock.quant'].search([('product_id', '=', productA.id), ('location_id', '=', location_loss.id)])
        self.assertEqual(len(quant), 1)

    def test_resupply_route(self):
        """ Simulate a resupply chain between warehouses.
        Stock -> transit -> Dist. -> transit -> Shop -> Customer
        Create the move from Shop to Customer and ensure that all the pull
        rules are triggered in order to complete the move chain to Stock.
        """
        warehouse_stock = self.env['stock.warehouse'].sudo().create({
            'name': 'Stock.',
            'code': 'STK',
        })

        distribution_partner = self.env['res.partner'].create({'name': 'Distribution Center'})
        warehouse_distribution = self.env['stock.warehouse'].sudo().create({
            'name': 'Dist.',
            'code': 'DIST',
            'resupply_wh_ids': [Command.set([warehouse_stock.id])],
            'partner_id': distribution_partner.id,
        })

        warehouse_shop = self.env['stock.warehouse'].sudo().create({
            'name': 'Shop',
            'code': 'SHOP',
            'resupply_wh_ids': [Command.set([warehouse_distribution.id])],
        })

        route_stock_to_dist = warehouse_distribution.resupply_route_ids
        route_dist_to_shop = warehouse_shop.resupply_route_ids

        # Change the procure_method on the pull rules between dist and shop
        # warehouses. Since mto and resupply routes are both on product it will
        # select one randomly between them and if it select the resupply it is
        # 'make to stock' and it will not create the picking between stock and
        # dist warehouses.
        route_dist_to_shop.rule_ids.procure_method = 'make_to_order'

        product = self.env['product.product'].create({
            'name': 'Fakir',
            'is_storable': True,
            'route_ids': [Command.link(route_id) for route_id in [
                route_stock_to_dist.id,
                route_dist_to_shop.id,
                self.warehouse_1.mto_pull_id.route_id.id,
            ]],
        })

        picking_out = self.env['stock.picking'].create({
            'partner_id': self.partner_1.id,
            'picking_type_id': self.picking_type_out.id,
            'location_id': warehouse_shop.lot_stock_id.id,
            'location_dest_id': self.customer_location.id,
        })
        self.env['stock.move'].create({
            'product_id': product.id,
            'product_uom_qty': 1,
            'uom_id': product.uom_id.id,
            'picking_id': picking_out.id,
            'location_id': warehouse_shop.lot_stock_id.id,
            'location_dest_id': self.customer_location.id,
            'warehouse_id': warehouse_shop.id,
            'procure_method': 'make_to_order',
        })
        picking_out.action_confirm()

        moves = self.env['stock.move'].search([('product_id', '=', product.id)])
        # Shop/Stock -> Customer
        # Transit -> Shop/Stock
        # Dist/Stock -> Transit
        # Transit -> Dist/Stock
        # Stock/Stock -> Transit
        self.assertEqual(len(moves), 5, 'Invalid moves number.')
        self.assertTrue(self.env['stock.move'].search([('location_id', '=', warehouse_stock.lot_stock_id.id)]))
        self.assertTrue(self.env['stock.move'].search([('location_dest_id', '=', warehouse_distribution.lot_stock_id.id)]))
        self.assertTrue(self.env['stock.move'].search([('location_id', '=', warehouse_distribution.lot_stock_id.id)]))
        self.assertTrue(self.env['stock.move'].search([('location_dest_id', '=', warehouse_shop.lot_stock_id.id)]))
        self.assertTrue(self.env['stock.move'].search([('location_id', '=', warehouse_shop.lot_stock_id.id)]))

        self.assertTrue(self.env['stock.picking'].search([('location_id', '=', self.env.company.internal_transit_location_id.id), ('partner_id', '=', distribution_partner.id)]))
        self.assertTrue(self.env['stock.picking'].search([('location_dest_id', '=', self.env.company.internal_transit_location_id.id), ('partner_id', '=', distribution_partner.id)]))

    def test_mutiple_resupply_warehouse(self):
        """ Simulate the following situation:
        - 2 shops with stock are resupply by 2 distinct warehouses
        - Shop Namur is resupply by the warehouse stock Namur
        - Shop Wavre is resupply by the warehouse stock Wavre
        - Simulate 2 moves for the same product but in different shop.
        This test ensure that the move are supplied by the correct distribution
        warehouse.
        """
        customer_location = self.customer_location

        warehouse_distribution_wavre = self.env['stock.warehouse'].sudo().create({
            'name': 'Stock Wavre.',
            'code': 'WV',
        })

        warehouse_shop_wavre = self.env['stock.warehouse'].sudo().create({
            'name': 'Shop Wavre',
            'code': 'SHWV',
            'resupply_wh_ids': [Command.set([warehouse_distribution_wavre.id])],
        })

        warehouse_distribution_namur = self.env['stock.warehouse'].sudo().create({
            'name': 'Stock Namur.',
            'code': 'NM',
        })

        warehouse_shop_namur = self.env['stock.warehouse'].sudo().create({
            'name': 'Shop Namur',
            'code': 'SHNM',
            'resupply_wh_ids': [Command.set([warehouse_distribution_namur.id])],
        })

        route_shop_namur = warehouse_shop_namur.resupply_route_ids
        route_shop_wavre = warehouse_shop_wavre.resupply_route_ids
        # The product contains the 2 resupply routes.
        product = self.env['product.product'].create({
            'name': 'Fakir',
            'is_storable': True,
            'route_ids': [Command.link(route_id) for route_id in [
                route_shop_namur.id,
                route_shop_wavre.id,
                self.warehouse_1.mto_pull_id.route_id.id,
            ]],
        })

        # Add 1 quant in each distribution warehouse.
        self.env['stock.quant']._update_available_quantity(product, warehouse_distribution_wavre.lot_stock_id, 1.0)
        self.env['stock.quant']._update_available_quantity(product, warehouse_distribution_namur.lot_stock_id, 1.0)

        # Create the move for the shop Namur. Should create a resupply from
        # distribution warehouse Namur.
        picking_out_namur = self.env['stock.picking'].create({
            'partner_id': self.partner_1.id,
            'picking_type_id': self.picking_type_out.id,
            'location_id': warehouse_shop_namur.lot_stock_id.id,
            'location_dest_id': customer_location.id,
            'state': 'draft',
        })
        self.env['stock.move'].create({
            'product_id': product.id,
            'product_uom_qty': 1,
            'uom_id': product.uom_id.id,
            'picking_id': picking_out_namur.id,
            'location_id': warehouse_shop_namur.lot_stock_id.id,
            'location_dest_id': customer_location.id,
            'warehouse_id': warehouse_shop_namur.id,
            'procure_method': 'make_to_order',
        })
        picking_out_namur.action_confirm()

        # Validate the picking
        # Dist. warehouse Namur -> transit Location -> Shop Namur
        picking_stock_transit = self.env['stock.picking'].search([('location_id', '=', warehouse_distribution_namur.lot_stock_id.id)])
        self.assertTrue(picking_stock_transit)
        picking_stock_transit.action_assign()
        picking_stock_transit.move_ids[0].quantity = 1.0
        picking_stock_transit.move_ids[0].picked = True
        picking_stock_transit._action_done()

        picking_transit_shop_namur = self.env['stock.picking'].search([('location_dest_id', '=', warehouse_shop_namur.lot_stock_id.id)])
        self.assertTrue(picking_transit_shop_namur)
        picking_transit_shop_namur.action_assign()
        picking_transit_shop_namur.move_ids[0].quantity = 1.0
        picking_transit_shop_namur.move_ids[0].picked = True
        picking_transit_shop_namur._action_done()

        picking_out_namur.action_assign()
        picking_out_namur.move_ids[0].picked = True
        picking_out_namur.move_ids[0].quantity = 1.0
        picking_out_namur._action_done()

        # Check that the correct quantity has been provided to customer
        self.assertEqual(self.env['stock.quant']._gather(product, customer_location).quantity, 1)
        # Ensure there still no quants in distribution warehouse
        self.assertEqual(sum(self.env['stock.quant']._gather(product, warehouse_distribution_namur.lot_stock_id).mapped('quantity')), 0)

        # Create the move for the shop Wavre. Should create a resupply from
        # distribution warehouse Wavre.
        picking_out_wavre = self.env['stock.picking'].create({
            'partner_id': self.partner_1.id,
            'picking_type_id': self.picking_type_out.id,
            'location_id': warehouse_shop_wavre.lot_stock_id.id,
            'location_dest_id': customer_location.id,
            'state': 'draft',
        })
        self.env['stock.move'].create({
            'product_id': product.id,
            'product_uom_qty': 1,
            'uom_id': product.uom_id.id,
            'picking_id': picking_out_wavre.id,
            'location_id': warehouse_shop_wavre.lot_stock_id.id,
            'location_dest_id': customer_location.id,
            'warehouse_id': warehouse_shop_wavre.id,
            'procure_method': 'make_to_order',
        })
        picking_out_wavre.action_confirm()

        # Validate the picking
        # Dist. warehouse Wavre -> transit Location -> Shop Wavre
        picking_stock_transit = self.env['stock.picking'].search([('location_id', '=', warehouse_distribution_wavre.lot_stock_id.id)])
        self.assertTrue(picking_stock_transit)
        picking_stock_transit.action_assign()
        picking_stock_transit.move_ids[0].quantity = 1.0
        picking_stock_transit.move_ids[0].picked = True
        picking_stock_transit._action_done()

        picking_transit_shop_wavre = self.env['stock.picking'].search([('location_dest_id', '=', warehouse_shop_wavre.lot_stock_id.id)])
        self.assertTrue(picking_transit_shop_wavre)
        picking_transit_shop_wavre.action_assign()
        picking_transit_shop_wavre.move_ids[0].quantity = 1.0
        picking_transit_shop_wavre.move_ids[0].picked = True
        picking_transit_shop_wavre._action_done()

        picking_out_wavre.action_assign()
        picking_out_wavre.move_ids[0].quantity = 1.0
        picking_out_wavre.move_ids[0].picked = True
        picking_out_wavre._action_done()

        # Check that the correct quantity has been provided to customer
        self.assertEqual(self.env['stock.quant']._gather(product, customer_location).quantity, 2)
        # Ensure there still no quants in distribution warehouse
        self.assertEqual(sum(self.env['stock.quant']._gather(product, warehouse_distribution_wavre.lot_stock_id).mapped('quantity')), 0)

    def test_replenish_resupplied_warehouses_with_different_partner_addresses(self):
        """
        Replenishing several orderpoints at once should keep their transfers separate when they have different partners.
        """
        warehouse_2, warehouse_3 = self.env['stock.warehouse'].create([{
            'name': f'Warehouse {i}',
            'code': f'WH{i}',
            'resupply_wh_ids': [Command.set(self.warehouse_1.ids)],
        } for i in (2, 3)])
        warehouse_2.resupply_route_ids.rule_ids.filtered(lambda r: r.location_src_id == self.stock_location).partner_address_id = self.partner
        warehouse_3.resupply_route_ids.rule_ids.filtered(lambda r: r.location_src_id == self.stock_location).partner_address_id = self.partner_1
        orderpoints = self.env['stock.warehouse.orderpoint'].create([{
            'product_id': self.productA.id,
            'location_id': warehouse.lot_stock_id.id,
            'route_id': warehouse.resupply_route_ids.id,
            'trigger': 'manual',
            'qty_to_order': 1,
        } for warehouse in (warehouse_2, warehouse_3)])
        orderpoints.action_replenish()

        delivery_moves = self.env['stock.move'].search([('picking_type_id', '=', self.picking_type_out.id), ('product_id', '=', self.productA.id)])
        delivery_wh2 = delivery_moves.filtered(lambda m: m.move_dest_ids.location_dest_id == warehouse_2.lot_stock_id).picking_id
        delivery_wh3 = delivery_moves.filtered(lambda m: m.move_dest_ids.location_dest_id == warehouse_3.lot_stock_id).picking_id
        self.assertEqual(delivery_wh2.partner_id, self.partner)
        self.assertEqual(delivery_wh3.partner_id, self.partner_1)

    def test_add_resupply_warehouse_one_by_one(self):
        """ Checks that selecting a warehouse as a resupply warehouse one after another correctly sets the routes as well.
        """
        warehouse_A, warehouse_B, warehouse_C = self.env['stock.warehouse'].sudo().create([{
            'name': code,
            'code': code,
        } for code in ['WH_A', 'WH_B', 'WH_C']])
        warehouse_A.resupply_wh_ids = [Command.link(warehouse_B.id)]
        # Assign Warehouse B as supplier warehouse
        self.assertEqual(len(warehouse_A.resupply_route_ids), 1)
        self.assertEqual(warehouse_A.resupply_route_ids.supplier_wh_id, warehouse_B)
        # Assign Warehouse C as supplier warehouse
        warehouse_A.resupply_wh_ids = [Command.link(warehouse_C.id)]
        self.assertEqual(len(warehouse_A.resupply_route_ids), 2)
        self.assertRecordValues(warehouse_A.resupply_route_ids.sorted('id'), [
            {'supplier_wh_id': warehouse_B.id},
            {'supplier_wh_id': warehouse_C.id},
        ])

    def test_toggle_resupply_warehouse(self):
        """ Checks that selecting then unselecting a warehouse as resupply correctly archives/unarchives the related route.
        """
        warehouse_A = self.env['stock.warehouse'].sudo().create({
            'name': 'Warehouse A',
            'code': 'WH_A',
        })
        warehouse_B = self.env['stock.warehouse'].sudo().create({
            'name': 'Warehouse B',
            'code': 'WH_B',
            'resupply_wh_ids': [Command.set(warehouse_A.ids)],
        })
        resupply_route = warehouse_B.resupply_route_ids
        self.assertTrue(resupply_route.active, 'Route should be active')
        # Un-select Warehouse A as a resupply warehouse
        warehouse_B.resupply_wh_ids = [Command.set([])]
        self.assertFalse(warehouse_B.resupply_route_ids)
        self.assertFalse(resupply_route.active, 'Route should now be inactive')
        # Re-select Warehouse A as a resupply warehouse
        warehouse_B.resupply_wh_ids = [Command.set(warehouse_A.ids)]
        self.assertEqual(warehouse_B.resupply_route_ids, resupply_route)
        self.assertTrue(resupply_route.active, 'Route should now be active')

    def test_muti_step_resupply_warehouse(self):
        """ Simulate the following situation:
        - First warehouse has a 3-steps delivery
        - Second warehouse has a 3-steps reception
        - Second warehouse is resupplied by the first warehouse
        - A product has some stock in the first warehouse
        - A reordering rule is set on the product to fill the second warehouse
        Ensure that the product can move all the way from the first to the second warehouse.
        """
        warehouse_A = self.env['stock.warehouse'].sudo().create({
            'name': 'Warehouse A',
            'code': 'WH_A',
            'delivery_steps': 'pick_pack_ship',
        })
        warehouse_B = self.env['stock.warehouse'].sudo().create({
            'name': 'Warehouse B',
            'code': 'WH_B',
            'reception_steps': 'three_steps',
            'resupply_wh_ids': [Command.link(warehouse_A.id)],
        })
        self.product_3.write({
            'type': 'consu',
            'is_storable': True,
            'route_ids': [Command.link(warehouse_B.resupply_route_ids.id)],
        })
        self.env['stock.quant']._update_available_quantity(self.product_3, warehouse_A.lot_stock_id, 1.0)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.product_3, warehouse_A.lot_stock_id), 1)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.product_3, warehouse_B.lot_stock_id), 0)

        orderpoint = self.env['stock.warehouse.orderpoint'].with_user(self.user_stock_manager).create({
            'location_id': warehouse_B.lot_stock_id.id,
            'product_id': self.product_3.id,
            'qty_to_order': 1.0,
            'trigger': 'manual',
        })
        orderpoint.action_replenish()
        # Check that the orderpoint generated the source move from the furthest location.
        move = self.env['stock.move'].search([('location_id', '=', warehouse_A.lot_stock_id.id), ('origin', '=', orderpoint.name)])
        self.assertTrue(move, 'No move created from WH_A/Stock')

        # Validate each intermediate transfers towards resupply of WH_B/Stock
        inter_wh_loc = self.env.company.internal_transit_location_id
        step_location_ids = [
            (warehouse_A.lot_stock_id.id, warehouse_A.wh_pack_stock_loc_id.id),             # WH_A/Stock -> WH_A/Packing Zone
            (warehouse_A.wh_pack_stock_loc_id.id, warehouse_A.wh_output_stock_loc_id.id),   # WH_A/Packing Zone -> WH_A/Output
            (warehouse_A.wh_output_stock_loc_id.id, inter_wh_loc.id),                       # WH_A/Output -> Inter-warehouse transit
            (inter_wh_loc.id, warehouse_B.wh_input_stock_loc_id.id),                        # Inter-warehouse transit -> WH_B/Input
            (warehouse_B.wh_input_stock_loc_id.id, warehouse_B.wh_qc_stock_loc_id.id),      # WH_B/Input -> WH_B/Quality Control
            (warehouse_B.wh_qc_stock_loc_id.id, warehouse_B.lot_stock_id.id),               # WH_B/Quality Control -> WH_B/Stock
        ]
        for loc_src_id, loc_dest_id in step_location_ids:
            self.assertEqual(move.location_id.id, loc_src_id)
            self.assertEqual(move.location_dest_id.id, loc_dest_id)
            move.picked = True
            move._action_done()
            self.assertEqual(move.state, 'done')
            move = move.move_dest_ids
        # Verify that the quantity has been properly transfered from WH_A/Stock to WH_B/Stock
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.product_3, warehouse_A.lot_stock_id), 0)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.product_3, warehouse_B.lot_stock_id), 1)

    def test_change_delivery_step_resupply_warehouse(self):
        """ Verifies that when changing the delivery steps of a warehouse, it correctly edits the rules to initiate the resupply.
        """
        warehouse_A = self.env['stock.warehouse'].sudo().create({
            'name': 'Warehouse X',
            'code': 'WH_X',
        })
        warehouse_B = self.env['stock.warehouse'].sudo().create({
            'name': 'Warehouse Y',
            'code': 'WH_Y',
            'resupply_wh_ids': [Command.link(warehouse_A.id)],
        })
        resupply_rules = warehouse_B.resupply_route_ids.rule_ids
        self.assertEqual(len(resupply_rules), 3)
        stock_A_to_transit = resupply_rules.filtered(lambda r: r.location_dest_id == self.env.company.internal_transit_location_id and r.action == 'pull')
        self.assertEqual(stock_A_to_transit.location_src_id, warehouse_A.lot_stock_id)
        self.assertEqual(stock_A_to_transit.picking_type_id, warehouse_A.out_type_id)

        # Set Warehouse A to 3 steps, the picking type should be updated to use PICK
        warehouse_A.delivery_steps = 'pick_pack_ship'
        self.assertEqual(len(warehouse_B.resupply_route_ids.rule_ids), 3)
        self.assertEqual(stock_A_to_transit.location_src_id, warehouse_A.lot_stock_id)
        self.assertEqual(stock_A_to_transit.picking_type_id, warehouse_A.pick_type_id)

        # Set Warehouse A to 2 steps, no change should have been made.
        warehouse_A.delivery_steps = 'pick_ship'
        self.assertEqual(len(warehouse_B.resupply_route_ids.rule_ids), 3)
        self.assertEqual(stock_A_to_transit.location_src_id, warehouse_A.lot_stock_id)
        self.assertEqual(stock_A_to_transit.picking_type_id, warehouse_A.pick_type_id)

        # Set Warehouse A to 1 step, the picking type should be updated back to OUT
        warehouse_A.delivery_steps = 'ship_only'
        self.assertEqual(stock_A_to_transit.location_src_id, warehouse_A.lot_stock_id)
        self.assertEqual(stock_A_to_transit.picking_type_id, warehouse_A.out_type_id)

    def test_noleak(self):
        # non-regression test to avoid company_id leaking to other warehouses (see blame)
        partner = self.env['res.partner'].create({'name': 'Chicago partner'})
        company = self.env['res.company'].create({
            'name': 'My Company (Chicago)1',
            'currency_id': self.ref('base.USD')
        })
        self.env.user.sudo().company_ids += company
        self.env = self.env(context=dict(self.env.context, allowed_company_ids=[self.env.company.id, company.id]))
        self.env['stock.warehouse'].sudo().create({
            'name': 'Chicago Warehouse2',
            'company_id': company.id,
            'code': 'Chic2',
            'partner_id': partner.id
        })
        wh = self.env["stock.warehouse"].search([])

        assert len(set(wh.mapped("company_id.id"))) > 1

        companies_before = wh.mapped(lambda w: (w.id, w.company_id))
        # writing on any field should change the company of warehouses
        wh.name = "whatever"
        companies_after = wh.mapped(lambda w: (w.id, w.company_id))

        self.assertEqual(companies_after, companies_before)

    def test_storage_locations_warning_multi_company(self):
        """If the company does not have any warehouse yet, the storage locations activation
        warning should not be shown when creating its first warehouse.
        """
        self.group_user.implied_ids = [Command.unlink(self.ref('stock.group_stock_multi_locations'))]
        Warehouse = self.env['stock.warehouse']
        # default company of the user (My Company), but not active in self.env
        main_company = self.env.user.company_id

        # Both companies already have a warehouse: warning should be raised.
        self.assertTrue(Warehouse.new()._onchange_company_id())
        self.assertTrue(Warehouse.new({'company_id': main_company.id})._onchange_company_id())

        # The main company has no warehouse anymore: no warning should be raised.
        Warehouse.with_company(main_company).search([('company_id', '=', main_company.id)], limit=1).action_archive()
        self.assertTrue(Warehouse.new()._onchange_company_id())
        self.assertFalse(Warehouse.new({'company_id': main_company.id})._onchange_company_id())

    def test_inventory_admin_toggles_multi_warehouse(self):
        """ A user with only Inventory Administrator rights should be able to create a
        second warehouse. The multi-location and multi-warehouse settings should become
        enabled.
        """
        group_multi_warehouses = self.env.ref('stock.group_stock_multi_warehouses')
        group_multi_locations = self.env.ref('stock.group_stock_multi_locations')

        # Remove groups
        self.group_user.sudo().implied_ids = [
            Command.unlink(group_multi_warehouses.id),
            Command.unlink(group_multi_locations.id),
        ]

        # Create user with Inventory admin rights only
        inventory_admin = new_test_user(
            self.env, login='inventory_admin',
            groups='base.group_user,stock.group_stock_manager',
            company_id=self.company.id,
        )
        self.assertFalse(inventory_admin.has_group('base.group_system'))

        self.env['stock.warehouse'].with_user(inventory_admin).create({
            'name': 'Second Warehouse',
            'code': 'WH2',
        })
        self.assertIn(group_multi_warehouses, self.group_user.implied_ids)
        self.assertIn(group_multi_locations, self.group_user.implied_ids)

    def test_toggle_active_warehouse_1(self):
        """ Basic test that create a warehouse with classic configuration.
        Archive it and check that locations, picking types, routes, rules are
        correclty active or archive.
        """
        wh = Form(self.env['stock.warehouse'])
        wh.name = "The attic of Willy"
        wh.code = "WIL"
        warehouse = wh.save()

        custom_location = Form(self.env['stock.location'])
        custom_location.name = "A Trunk"
        custom_location.location_id = warehouse.lot_stock_id
        custom_location = custom_location.save()

        # Archive warehouse
        warehouse.action_archive()
        # Global rule
        self.assertFalse(warehouse.mto_pull_id.active)

        # Route
        self.assertFalse(warehouse.reception_route_id.active)
        self.assertFalse(warehouse.delivery_route_id.active)

        # Location
        self.assertFalse(warehouse.lot_stock_id.active)
        self.assertFalse(warehouse.wh_input_stock_loc_id.active)
        self.assertFalse(warehouse.wh_qc_stock_loc_id.active)
        self.assertFalse(warehouse.wh_output_stock_loc_id.active)
        self.assertFalse(warehouse.wh_pack_stock_loc_id.active)
        self.assertFalse(custom_location.active)

        # Picking Type
        self.assertFalse(warehouse.in_type_id.active)
        self.assertFalse(warehouse.out_type_id.active)
        self.assertFalse(warehouse.int_type_id.active)
        self.assertFalse(warehouse.pick_type_id.active)
        self.assertFalse(warehouse.pack_type_id.active)

        # Active warehouse
        warehouse.action_unarchive()
        # Global rule
        self.assertTrue(warehouse.mto_pull_id.active)

        # Route
        self.assertTrue(warehouse.reception_route_id.active)
        self.assertTrue(warehouse.delivery_route_id.active)

        # Location
        self.assertTrue(warehouse.lot_stock_id.active)
        self.assertFalse(warehouse.wh_input_stock_loc_id.active)
        self.assertFalse(warehouse.wh_qc_stock_loc_id.active)
        self.assertFalse(warehouse.wh_output_stock_loc_id.active)
        self.assertFalse(warehouse.wh_pack_stock_loc_id.active)
        self.assertTrue(custom_location.active)

        # Picking Type
        self.assertTrue(warehouse.in_type_id.active)
        self.assertTrue(warehouse.out_type_id.active)
        self.assertTrue(warehouse.int_type_id.active)
        self.assertFalse(warehouse.pick_type_id.active)
        self.assertFalse(warehouse.pack_type_id.active)

    def test_toggle_active_warehouse_2(self):
        # Required for `delivery_steps` to be visible in the view
        self.env.user.group_ids += self.env.ref('stock.group_adv_location')
        wh = Form(self.env['stock.warehouse'])
        wh.name = "The attic of Willy"
        wh.code = "WIL"
        wh.reception_steps = "two_steps"
        wh.delivery_steps = "pick_pack_ship"
        warehouse = wh.save()

        warehouse.resupply_wh_ids = [Command.set([self.warehouse_1.id])]

        custom_location = Form(self.env['stock.location'])
        custom_location.name = "A Trunk"
        custom_location.location_id = warehouse.lot_stock_id
        custom_location = custom_location.save()

        # Add a warehouse on the route.
        warehouse.reception_route_id.warehouse_ids = [Command.link(self.warehouse_1.id)]

        route = Form(self.env['stock.route'])
        route.name = "Stair"
        route = route.save()

        route.warehouse_ids = [Command.set([warehouse.id, self.warehouse_1.id])]

        # Pre archive a location and a route
        warehouse.delivery_route_id.action_archive()
        warehouse.wh_pack_stock_loc_id.action_archive()

        # Archive warehouse
        warehouse.action_archive()
        # Global rule
        self.assertFalse(warehouse.mto_pull_id.active)

        # Route
        self.assertTrue(warehouse.reception_route_id.active)
        self.assertFalse(warehouse.delivery_route_id.active)
        self.assertTrue(route.active)

        # Location
        self.assertFalse(warehouse.lot_stock_id.active)
        self.assertFalse(warehouse.wh_input_stock_loc_id.active)
        self.assertFalse(warehouse.wh_qc_stock_loc_id.active)
        self.assertFalse(warehouse.wh_output_stock_loc_id.active)
        self.assertFalse(warehouse.wh_pack_stock_loc_id.active)
        self.assertFalse(custom_location.active)

        # Picking Type
        self.assertFalse(warehouse.in_type_id.active)
        self.assertFalse(warehouse.out_type_id.active)
        self.assertFalse(warehouse.int_type_id.active)
        self.assertFalse(warehouse.pick_type_id.active)
        self.assertFalse(warehouse.pack_type_id.active)

        # Active warehouse
        warehouse.action_unarchive()
        # Global rule
        self.assertTrue(warehouse.mto_pull_id.active)

        # Route
        self.assertTrue(warehouse.reception_route_id.active)
        self.assertTrue(warehouse.delivery_route_id.active)

        # Location
        self.assertTrue(warehouse.lot_stock_id.active)
        self.assertTrue(warehouse.wh_input_stock_loc_id.active)
        self.assertFalse(warehouse.wh_qc_stock_loc_id.active)
        self.assertTrue(warehouse.wh_output_stock_loc_id.active)
        self.assertTrue(warehouse.wh_pack_stock_loc_id.active)
        self.assertTrue(custom_location.active)

        # Picking Type
        self.assertTrue(warehouse.in_type_id.active)
        self.assertTrue(warehouse.out_type_id.active)
        self.assertTrue(warehouse.int_type_id.active)
        self.assertTrue(warehouse.pick_type_id.active)
        self.assertTrue(warehouse.pack_type_id.active)

    def test_edit_warehouse_1(self):
        wh = Form(self.env['stock.warehouse'])
        wh.name = "Chicago"
        wh.code = "chic"
        warehouse = wh.save()
        self.assertEqual(warehouse.int_type_id.barcode, 'CHICINT')
        self.assertEqual(warehouse.int_type_id.sequence_id.prefix, 'chic/INT/')

        wh = Form(warehouse)
        wh.code = 'CH'
        warehouse = wh.save()
        self.assertEqual(warehouse.int_type_id.barcode, 'CHINT')
        self.assertEqual(warehouse.int_type_id.sequence_id.prefix, 'CH/INT/')

        previous_address = warehouse.partner_id
        warehouse.resupply_wh_ids = [Command.set([self.warehouse_1.id])]
        rule_to_wh = warehouse.resupply_route_ids.rule_ids.filtered(lambda r: r.action == 'pull_push')
        self.assertIn(f'("partner_id", "in", [{warehouse.partner_id.id}])', rule_to_wh.push_domain)
        self.assertEqual(rule_to_wh.partner_address_id, self.warehouse_1.partner_id)
        # Updating warehouse partner should also update resupply rule push_domain
        warehouse.partner_id = self.partner_1
        self.assertIn(f'("partner_id", "in", [{self.partner_1.id}])', rule_to_wh.push_domain)
        self.warehouse_1.partner_id = previous_address
        self.assertEqual(rule_to_wh.partner_address_id, previous_address)

    def test_location_warehouse(self):
        """ Check that the closest warehouse is selected
        in a warehouse within warehouse situation
        """
        wh = self.env['stock.warehouse'].sudo().create({
            'name': 'Main Test Warehouse',
            'code': 'MTWH',
        })
        test_warehouse = self.warehouse_1
        location = test_warehouse.lot_stock_id
        self.assertEqual(location.warehouse_id, test_warehouse)

        test_warehouse.view_location_id.location_id = wh.lot_stock_id.id
        wh.sequence = 100
        test_warehouse.sequence = 1
        location._compute_warehouse_id()
        self.assertEqual(location.warehouse_id, test_warehouse)

        wh.sequence = 1
        test_warehouse.sequence = 100
        location._compute_warehouse_id()
        self.assertEqual(location.warehouse_id, test_warehouse)

    def test_location_updates_wh(self):
        warehouse_A = self.env['stock.warehouse'].sudo().create({
            'name': 'Warehouse X',
            'code': 'WH_X',
            'delivery_steps': 'pick_pack_ship'
        })
        warehouse_B = self.env['stock.warehouse'].sudo().create({
            'name': 'Warehouse Y',
            'code': 'WH_Y',
            'delivery_steps': 'pick_pack_ship'
        })
        picking_out = self.env['stock.picking'].create({
            'partner_id': self.partner_1.id,
            'picking_type_id': warehouse_A.pick_type_id.id,
            'location_id': warehouse_A.lot_stock_id.id,
            'location_dest_id': self.customer_location.id,
        })
        customer_move = self.env['stock.move'].create({
            'product_id': self.product.id,
            'product_uom_qty': 1,
            'uom_id': self.product.uom_id.id,
            'picking_id': picking_out.id,
            'location_id': warehouse_A.lot_stock_id.id,
            'location_dest_id': self.customer_location.id,
        })
        picking_form = Form(picking_out)
        picking_form.picking_type_id = warehouse_B.pick_type_id
        picking_form.save()
        self.assertEqual(customer_move.warehouse_id, warehouse_B)
        self.assertEqual(picking_out.picking_type_id, warehouse_B.pick_type_id)
        picking_out.button_validate()
        self.assertEqual(customer_move.move_dest_ids.warehouse_id, warehouse_B)

    def test_multi_step_routes_multi_company(self):
        """
        Check the pickings of the multi-step routes are correctly generated
        in multi-company set up.
        """
        companies = self.env['res.company'].create([
            {'name': 'COMP1'},
            {'name': 'COMP2'},
        ])
        self.env.user.sudo().company_ids += companies
        warehouses = self.env['stock.warehouse'].sudo().create([
            {
                'name': 'Warehouse 1',
                'company_id': companies.ids[0],
                'code': 'WHC1',
            },
            {
                'name': 'Warehouse 2',
                'company_id': companies.ids[1],
                'code': 'WHC2',
            },
        ])
        warehouse = warehouses[0]
        warehouse.delivery_steps = 'pick_ship'
        user = new_test_user(self.env, login='bub', groups='stock.group_stock_user', company_id=companies.ids[1], company_ids=[Command.set(companies.ids)])
        pick = self.env['stock.picking'].with_context(allowed_company_ids=companies.ids).with_user(user).create({
            'partner_id': self.partner_1.id,
            'picking_type_id': warehouse.pick_type_id.id,
            'location_id': warehouse.lot_stock_id.id,
            'location_dest_id': warehouse.wh_output_stock_loc_id.id,
            'company_id': companies.ids[0],
            'move_ids': [Command.create({
                'product_id': self.product.id,
                'product_uom_qty': 1,
                'uom_id': self.product.uom_id.id,
                'company_id': companies.ids[0],
                'location_id': warehouse.lot_stock_id.id,
                'location_dest_id': warehouse.wh_output_stock_loc_id.id,
            })]
        })
        pick.with_user(user).action_confirm()
        pick.with_user(user).button_validate()
        ship = pick.move_ids.move_dest_ids
        self.assertRecordValues(ship, [{
            'picking_type_id': warehouse.out_type_id.id, 'company_id': companies.ids[0], 'location_id': warehouse.wh_output_stock_loc_id.id,
        }])

    def test_sequence_preservation_on_step_change(self):
        out_type = self.warehouse_1.out_type_id
        sequence = out_type.sequence_id
        end_of_prefix = 'LOREM/'
        sequence.sudo().prefix += end_of_prefix
        self.warehouse_1.delivery_steps = 'pick_ship'
        self.assertTrue(sequence.prefix.endswith(end_of_prefix))

    def test_modified_global_route(self):
        """ Ensure that _find_or_create_global_route, if called multiple time, only creates the route once

        If a global route was renamed, and has a company setup,
          then the system would create multiple duplicates with the new name when creating a new warehouse;
          one duplicate for each call _find_or_create_global_route.
        """
        company_2 = self.env["res.company"].create({"name": "Company 2"})
        self.env.user.sudo().company_ids += company_2

        mto_route = self.warehouse_1.mto_pull_id.route_id
        mto_route.sudo().rule_ids.unlink()  # Quick patch to be able to set a company on the route
        mto_route.write({"name": "New Name (MTO)", "company_id": self.warehouse_1.company_id.id})

        self.env["stock.warehouse"].with_company(company_2).create({"name": "Warehouse 2", "code": "2"})

        route_sudo = self.env["stock.route"].sudo().with_context(active_test=False)
        renamed_route_count = route_sudo.search_count([("name", "=", "New Name (MTO)")])
        self.assertEqual(renamed_route_count, 1)

        new_mto_route = route_sudo.search([("name", "=", "Replenish on Order (MTO)")])
        self.assertEqual(len(new_mto_route), 1)
        self.assertEqual(new_mto_route.company_id.id, company_2.id)

    def test_search_qty_to_order_of_0(self):
        """
        Test that searching for orderpoints on `qty_to_order` with value = 0 for different operators
        works correctly.

        The test first creates two orderpoints with `qty_to_order_manual = 0`,
        then updates `qty_to_order` to a non-zero value to ensure the search
        properly filters records based on the field value.
        """
        self.env['stock.warehouse.orderpoint'].search([]).write({'active': False})
        orderpoints = self.env['stock.warehouse.orderpoint'].create([
            {
                'location_id': self.warehouse_1.lot_stock_id.id,
                'product_id': self.product_1.id,
                'product_min_qty': 0.0,
                'product_max_qty': 0.0,
                'trigger': 'manual',
            },
            {
                'location_id': self.warehouse_1.lot_stock_id.id,
                'product_id': self.product_2.id,
                'product_min_qty': 3.0,
                'product_max_qty': 5.0,
                'trigger': 'manual',
            },
        ])

        for op, expected in [
            ('=', orderpoints[0]),
            ('>', orderpoints[1]),
            ('>=', orderpoints),
            ('<', self.env['stock.warehouse.orderpoint']),
        ]:
            res = self.env['stock.warehouse.orderpoint'].search([('qty_to_order', op, 0)])
            self.assertEqual(res, expected, "Error with operator %s" % op)

        orderpoints[0].qty_to_order = 3

        for op, expected in [
            ('!=', orderpoints),
            ('=', self.env['stock.warehouse.orderpoint']),
        ]:
            res = self.env['stock.warehouse.orderpoint'].search([('qty_to_order', op, 0)])
            self.assertEqual(res, expected, "Error with operator %s" % op)


@tagged('-at_install', 'post_install')
class TestWarehousePostInstall(TestStockCommon):
    _test_user_groups = (
        'product.group_product_manager',  # FIXME: use base.group_user
        'stock.group_stock_manager',
    )

    _test_user_name = 'Test Product Manager'

    def test_manual_resupply_from_wh_partner_propagation(self):
        """
        Check that the warehouse destination is set as delivery address
        when a product is manually resupplied from an other warehouse.
        """
        warehouse_2 = self.env['stock.warehouse'].sudo().create({
            'name': 'Warehouse 2',
            'company_id': self.env.company.id,
            'code': 'WHC2',
            'resupply_wh_ids': [Command.set(self.warehouse_1.ids)],
            'partner_id': self.partner.id,
        })
        self.product.route_ids = warehouse_2.resupply_route_ids
        product_replenish = Form(self.env['product.replenish'].with_context(default_product_id=self.product.id))
        product_replenish.warehouse_id = warehouse_2
        product_replenish.save().launch_replenishment()
        replenishment_pickings = self.env['stock.picking'].search([('origin', '=', 'Manual Replenishment'), ('product_id', 'in', self.product.ids)]).sorted('id')
        self.assertRecordValues(replenishment_pickings, [
            {
                'picking_type_id': self.warehouse_1.out_type_id.id,
                'location_id': self.warehouse_1.lot_stock_id.id,
                'location_dest_id': self.env.company.internal_transit_location_id.id,
                'partner_id': warehouse_2.partner_id.id,
            },
            {
                'picking_type_id': warehouse_2.in_type_id.id,
                'location_id': self.env.company.internal_transit_location_id.id,
                'location_dest_id': warehouse_2.lot_stock_id.id,
                'partner_id': self.warehouse_1.partner_id.id,
            },
        ])
