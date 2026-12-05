# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import Form, tagged, Command
from odoo.addons.mrp.tests.common import TestMrpCommon


@tagged('post_install', '-at_install')
class TestMultistepManufacturingWarehouse(TestMrpCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Required for `uom_id` to be visible in the view
        cls.env.user.group_ids += cls.env.ref('uom.group_uom')
        cls.env.user.group_ids += cls.env.ref('product.group_product_variant')
        # Required for `manufacture_steps` to be visible in the view
        cls.env.user.group_ids += cls.env.ref('stock.group_adv_location')
        # Required for `product_id` to be visible in the view
        cls.env.user.group_ids += cls.env.ref('product.group_product_variant')
        # Create warehouse
        warehouse_form = Form(cls.env['stock.warehouse'])
        warehouse_form.name = 'Test Warehouse'
        warehouse_form.code = 'TWH'
        cls.warehouse = warehouse_form.save()
        # Enable MTO
        cls.warehouse.mto_pull_id.route_id.active = True

        cls.uom_unit = cls.env.ref('uom.product_uom_unit')

        # Create manufactured product
        product_form = Form(cls.env['product.product'])
        product_form.name = 'Stick'
        product_form.uom_id = cls.uom_unit
        product_form.is_storable = True
        cls.finished_product = product_form.save()
        # Assign the MTO route directly to avoid requiring route_ids to be
        # visible in the form (which would need product_selectable routes to
        # be present, an assumption that doesn't hold on DBs without demo data)
        cls.finished_product.route_ids = cls.warehouse.mto_pull_id.route_id

        # Create raw product for manufactured product
        product_form = Form(cls.env['product.product'])
        product_form.name = 'Raw Stick'
        product_form.is_storable = True
        product_form.uom_id = cls.uom_unit
        cls.raw_product = product_form.save()

        # Create bom for manufactured product
        bom_product_form = Form(cls.env['mrp.bom'])
        bom_product_form.product_id = cls.finished_product
        bom_product_form.product_tmpl_id = cls.finished_product.product_tmpl_id
        bom_product_form.product_qty = 1.0
        bom_product_form.type = 'normal'
        with bom_product_form.bom_line_ids.new() as bom_line:
            bom_line.product_id = cls.raw_product
            bom_line.product_qty = 2.0

        cls.bom = bom_product_form.save()

    def _check_location_and_routes(self):
        # Check manufacturing pull rule.
        self.assertTrue(self.warehouse.manufacture_pull_id)
        self.assertTrue(self.warehouse.manufacture_pull_id.active, self.warehouse.manufacture_to_resupply)
        self.assertTrue(self.warehouse.manufacture_pull_id.route_id)
        # Check new routes created or not.
        self.assertTrue(self.warehouse.pbm_route_id)
        # Check location should be created and linked to warehouse.
        self.assertTrue(self.warehouse.pbm_loc_id)
        self.assertEqual(self.warehouse.pbm_loc_id.active, self.warehouse.manufacture_steps != 'mrp_one_step', "Input location must be de-active for single step only.")
        self.assertTrue(self.warehouse.manu_type_id.active)

    def test_00_create_warehouse(self):
        """ Warehouse testing for direct manufacturing """
        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'mrp_one_step'
        self._check_location_and_routes()
        # Check locations of existing pull rule
        self.assertFalse(self.warehouse.pbm_route_id.rule_ids, 'only the update of global manufacture route should happen.')
        self.assertEqual(self.warehouse.manufacture_pull_id.location_dest_id.id, self.warehouse.lot_stock_id.id)

    def test_01_warehouse_twostep_manufacturing(self):
        """ Warehouse testing for picking before manufacturing """
        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'pbm'
        self._check_location_and_routes()
        self.assertEqual(len(self.warehouse.pbm_route_id.rule_ids), 2)
        self.assertEqual(self.warehouse.manufacture_pull_id.location_dest_id.id, self.warehouse.lot_stock_id.id)

    def test_02_warehouse_twostep_manufacturing(self):
        """ Warehouse testing for picking and store after manufacturing """
        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'pbm_sam'
        self._check_location_and_routes()
        self.assertEqual(len(self.warehouse.pbm_route_id.rule_ids), 3)
        self.assertEqual(self.warehouse.manufacture_pull_id.location_dest_id.id, self.warehouse.lot_stock_id.id)

    def test_manufacturing_2_steps_sublocation(self):
        """Check having a production order taking stock in a child location of pre prod
        create correctly a 2 steps manufacturing even with only one mto rule from pre-pro to
        production. """
        self.warehouse.manufacture_steps = 'pbm'
        pre_1, pre_2 = self.env['stock.location'].create([{
            'name': name,
            'location_id': self.warehouse.pbm_loc_id.id,
            'usage': 'internal'
        } for name in ('Pre 1', 'Pre 2')])

        # create 2 picking type having 2 different pre-prod location
        pick_1 = self.warehouse.manu_type_id.copy({
            'sequence_code': 'PRE1',
            'default_location_src_id': pre_1.id,
        })
        pick_2 = self.warehouse.manu_type_id.copy({
            'sequence_code': 'PRE2',
            'default_location_src_id': pre_2.id,
        })

        production_form = Form(self.env['mrp.production'])
        production_form.picking_type_id = pick_1
        production_form.product_id = self.finished_product
        production = production_form.save()
        production.action_confirm()
        # check that picking is created
        pick = production.picking_ids
        self.assertEqual(pick.location_id, self.warehouse.lot_stock_id)
        self.assertEqual(pick.location_dest_id, pre_1)

        production_form = Form(self.env['mrp.production'])
        production_form.picking_type_id = pick_2
        production_form.product_id = self.finished_product
        production = production_form.save()
        production.action_confirm()
        # check that picking is created
        pick = production.picking_ids
        self.assertEqual(pick.location_id, self.warehouse.lot_stock_id)
        self.assertEqual(pick.location_dest_id, pre_2)

    def test_scrap_component_unreserves_correct_mo(self):
        """
        Ensure scrapping raw material from one MO, prioritise this mo to unreserve.

        Two MOs each reserve 2 units of the same component, with nothing left in
        stock beyond what both need. Scrapping those 2 units from the first MO
        should unreserve that first MO, while the second MO's reservation must
        remain untouched.
        """
        self.warehouse.manufacture_steps = 'pbm'
        self.env['stock.quant']._update_available_quantity(self.raw_product, self.warehouse.lot_stock_id, 4)

        mos = self.env['mrp.production'].create([{
            'picking_type_id': self.warehouse.manu_type_id.id,
            'bom_id': self.bom.id,
            'product_qty': 1,
        } for __ in range(2)])
        mos.action_confirm()
        mos.picking_ids.button_validate()
        self.assertRecordValues(mos.move_raw_ids, [{'state': 'assigned'}, {'state': 'assigned'}])

        scrap = self.env['stock.scrap'].create({
            'product_id': self.raw_product.id,
            'production_id': mos[0].id,
            'scrap_qty': 2.0,
        })
        scrap.action_validate()

        self.assertRecordValues(mos.move_raw_ids, [{'state': 'confirmed'}, {'state': 'assigned'}])
        self.assertFalse(mos[0].move_raw_ids.move_line_ids)
        self.assertRecordValues(mos[1].move_raw_ids.move_line_ids, [{'quantity': 2.0}])

    def test_manufacturing_3_steps(self):
        """ Test MO/picking before manufacturing/picking after manufacturing
        components and move_orig/move_dest. Ensure that everything is created
        correctly.
        """
        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'pbm_sam'

        production_form = Form(self.env['mrp.production'])
        production_form.product_id = self.finished_product
        production_form.picking_type_id = self.warehouse.manu_type_id
        production = production_form.save()
        production.action_confirm()

        move_raw_ids = production.move_raw_ids
        self.assertEqual(len(move_raw_ids), 1)
        self.assertEqual(move_raw_ids.product_id, self.raw_product)
        self.assertEqual(move_raw_ids.picking_type_id, self.warehouse.manu_type_id)
        pbm_move = move_raw_ids.move_orig_ids
        self.assertEqual(len(pbm_move), 1)
        self.assertEqual(pbm_move.location_id, self.warehouse.lot_stock_id)
        self.assertEqual(pbm_move.location_dest_id, self.warehouse.pbm_loc_id)
        self.assertEqual(pbm_move.picking_type_id, self.warehouse.pbm_type_id)
        self.assertFalse(pbm_move.move_orig_ids)

        move_finished_ids = production.move_finished_ids
        self.assertEqual(len(move_finished_ids), 1)
        self.assertEqual(move_finished_ids.product_id, self.finished_product)
        self.assertEqual(move_finished_ids.picking_type_id, self.warehouse.manu_type_id)
        production.button_mark_done()
        sam_move = move_finished_ids.move_dest_ids
        self.assertEqual(len(sam_move), 1)
        self.assertEqual(sam_move.location_id, self.warehouse.sam_loc_id)
        self.assertEqual(sam_move.location_dest_id, self.warehouse.lot_stock_id)
        self.assertEqual(sam_move.picking_type_id, self.warehouse.sam_type_id)
        self.assertFalse(sam_move.move_dest_ids)

    def test_manufacturing_flow(self):
        """ Simulate a pick pack ship delivery combined with a picking before
        manufacturing and store after manufacturing. Also ensure that the MO and
        the moves to stock are created with the generic pull rules.
        In order to trigger the rule we create a picking to the customer with
        the 'make to order' procure method
        """
        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'pbm_sam'
        self.warehouse.flush_model()
        self.route_mto.active = True
        self.env['stock.quant']._update_available_quantity(self.raw_product, self.warehouse.lot_stock_id, 4.0)
        picking_customer = self.env['stock.picking'].create({
            'location_id': self.warehouse.wh_output_stock_loc_id.id,
            'location_dest_id': self.customer_location.id,
            'partner_id': self.env['ir.model.data']._xmlid_to_res_id('base.res_partner_4'),
            'picking_type_id': self.warehouse.out_type_id.id,
            'state': 'draft',
        })

        self.env['stock.move'].create({
            'product_id': self.finished_product.id,
            'product_uom_qty': 2,
            'product_uom': self.uom_unit.id,
            'picking_id': picking_customer.id,
            'location_id': self.warehouse.lot_stock_id.id,
            'location_dest_id': self.customer_location.id,
            'procure_method': 'make_to_order',
            'origin': 'SOURCEDOCUMENT',
            'state': 'draft',
        })
        picking_customer.action_confirm()
        production_order = self.env['mrp.production'].search([('product_id', '=', self.finished_product.id)])
        self.assertTrue(production_order)
        self.assertEqual(production_order.origin, 'SOURCEDOCUMENT', 'The MO origin should be the SO name')
        self.assertNotEqual(production_order.name, 'SOURCEDOCUMENT', 'The MO name should not be the origin of the move')

        picking_stock_preprod = self.env['stock.move'].search([
            ('product_id', '=', self.raw_product.id),
            ('location_id', '=', self.warehouse.lot_stock_id.id),
            ('location_dest_id', '=', self.warehouse.pbm_loc_id.id),
            ('picking_type_id', '=', self.warehouse.pbm_type_id.id)
        ]).picking_id
        picking_stock_postprod = self.env['stock.move'].search([
            ('product_id', '=', self.finished_product.id),
            ('location_id', '=', self.warehouse.sam_loc_id.id),
            ('location_dest_id', '=', self.warehouse.lot_stock_id.id),
            ('picking_type_id', '=', self.warehouse.sam_type_id.id)
        ]).picking_id

        self.assertTrue(picking_stock_preprod)
        self.assertFalse(picking_stock_postprod)
        self.assertEqual(picking_stock_preprod.state, 'assigned')
        self.assertEqual(picking_stock_preprod.origin, production_order.name, 'The pre-prod origin should be the MO name')

        picking_stock_preprod.action_assign()
        picking_stock_preprod.move_ids.write({'quantity': 4, 'picked': True})
        picking_stock_preprod._action_done()

        self.assertFalse(sum(self.env['stock.quant']._gather(self.raw_product, self.warehouse.lot_stock_id).mapped('quantity')))
        self.assertTrue(self.env['stock.quant']._gather(self.raw_product, self.warehouse.pbm_loc_id))

        production_order.action_assign()
        self.assertEqual(production_order.reservation_state, 'assigned')

        produce_form = Form(production_order)
        produce_form.qty_producing = production_order.product_qty
        production_order = produce_form.save()
        production_order.button_mark_done()

        self.assertFalse(sum(self.env['stock.quant']._gather(self.raw_product, self.warehouse.pbm_loc_id).mapped('quantity')))

        picking_stock_postprod = self.env['stock.move'].search([
            ('product_id', '=', self.finished_product.id),
            ('location_id', '=', self.warehouse.sam_loc_id.id),
            ('location_dest_id', '=', self.warehouse.lot_stock_id.id),
            ('picking_type_id', '=', self.warehouse.sam_type_id.id)
        ]).picking_id
        self.assertTrue(picking_stock_postprod)
        self.assertEqual(picking_stock_postprod.state, 'assigned')

        self.assertEqual(picking_customer.move_ids.move_orig_ids.picking_id, picking_stock_postprod)

    def test_cancel_propagation(self):
        """ Test cancelling moves in a 'picking before
        manufacturing' and 'store after manufacturing' process. The propagation of
        cancel depends on the default values on each rule of the chain.
        """
        self.warehouse.manufacture_steps = 'pbm_sam'
        self.warehouse.flush_model()
        self.env['stock.quant']._update_available_quantity(self.raw_product, self.warehouse.lot_stock_id, 4.0)
        picking_customer = self.env['stock.picking'].create({
            'location_id': self.warehouse.lot_stock_id.id,
            'location_dest_id': self.customer_location.id,
            'partner_id': self.env['ir.model.data']._xmlid_to_res_id('base.res_partner_4'),
            'picking_type_id': self.warehouse.out_type_id.id,
            'state': 'draft',
        })
        self.env['stock.move'].create({
            'product_id': self.finished_product.id,
            'product_uom_qty': 2,
            'picking_id': picking_customer.id,
            'product_uom': self.uom_unit.id,
            'location_id': self.warehouse.lot_stock_id.id,
            'location_dest_id': self.customer_location.id,
            'procure_method': 'make_to_order',
        })
        picking_customer.action_confirm()
        production_order = self.env['mrp.production'].search([('product_id', '=', self.finished_product.id)])
        self.assertTrue(production_order)

        move_stock_preprod = self.env['stock.move'].search([
            ('product_id', '=', self.raw_product.id),
            ('location_id', '=', self.warehouse.lot_stock_id.id),
            ('location_dest_id', '=', self.warehouse.pbm_loc_id.id),
            ('picking_type_id', '=', self.warehouse.pbm_type_id.id)
        ])

        self.assertTrue(move_stock_preprod)
        self.assertEqual(move_stock_preprod.state, 'assigned')

        move_stock_preprod._action_cancel()
        self.assertEqual(production_order.state, 'confirmed')
        production_order.action_cancel()

    def test_no_initial_demand(self):
        """ Test MO/picking before manufacturing/picking after manufacturing
        components and move_orig/move_dest. Ensure that everything is created
        correctly.
        """
        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'pbm_sam'
        production_form = Form(self.env['mrp.production'])
        production_form.product_id = self.finished_product
        production_form.picking_type_id = self.warehouse.manu_type_id
        production = production_form.save()
        production.move_raw_ids.product_uom_qty = 0
        production.action_confirm()
        production.action_assign()
        self.assertFalse(production.move_raw_ids.move_orig_ids)
        self.assertEqual(production.state, 'confirmed')
        self.assertEqual(production.reservation_state, 'assigned')

    def test_manufacturing_3_steps_flexible(self):
        """ Test MO/picking before manufacturing/picking after manufacturing
        components and move_orig/move_dest. Ensure that additional moves are put
        in picking before manufacturing too.
        """
        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'pbm_sam'
        bom = self.env['mrp.bom'].search([
            ('product_id', '=', self.finished_product.id)
        ])
        new_product = self.env['product.product'].create({
            'name': 'New product',
            'is_storable': True,
        })
        bom.consumption = 'flexible'
        production_form = Form(self.env['mrp.production'])
        production_form.product_id = self.finished_product
        production_form.picking_type_id = self.warehouse.manu_type_id
        production = production_form.save()

        production.action_confirm()
        production.is_locked = False
        production_form = Form(production)
        with production_form.move_raw_ids.new() as move:
            move.product_id = new_product
            move.product_uom_qty = 2
        production = production_form.save()
        move_raw_ids = production.move_raw_ids
        self.assertEqual(len(move_raw_ids), 2)
        pbm_move = move_raw_ids.move_orig_ids
        self.assertEqual(len(pbm_move), 2)
        self.assertTrue(new_product in pbm_move.product_id)

    def test_3_steps_and_byproduct(self):
        """ Suppose a warehouse with Manufacture option set to '3 setps' and a product P01 with a reordering rule.
        Suppose P01 has a BoM and this BoM mentions that when some P01 are produced, some P02 are produced too.
        This test ensures that when a MO is generated thanks to the reordering rule, 2 pickings are also
        generated:
            - One to bring the components
            - Another to return the P01 and P02 produced
        """
        warehouse = self.warehouse
        warehouse.manufacture_steps = 'pbm_sam'
        warehouse_stock_location = warehouse.lot_stock_id
        pre_production_location = warehouse.pbm_loc_id
        post_production_location = warehouse.sam_loc_id

        one_unit_uom = self.env.ref('uom.product_uom_unit')
        [two_units_uom, four_units_uom] = self.env['uom.uom'].create([{
            'name': 'x%s' % i,
            'relative_factor': i,
            'relative_uom_id': one_unit_uom.id,
        } for i in [2, 4]])

        finished_product = self.env['product.product'].create({
            'name': 'Super Product',
            'is_storable': True,
        })
        secondary_product = self.env['product.product'].create({
            'name': 'Secondary',
            'is_storable': True,
        })
        component = self.env['product.product'].create({
            'name': 'Component',
            'type': 'consu',
        })

        self.env['mrp.bom'].create({
            'product_tmpl_id': finished_product.product_tmpl_id.id,
            'product_qty': 1,
            'product_uom_id': two_units_uom.id,
            'bom_line_ids': [(0, 0, {
                'product_id': component.id,
                'product_qty': 1,
                'product_uom_id': one_unit_uom.id,
            })],
            'byproduct_ids': [(0, 0, {
                'product_id': secondary_product.id,
                'product_qty': 1,
                'product_uom_id': four_units_uom.id,
            })],
        })

        self.env['stock.warehouse.orderpoint'].create({
            'warehouse_id': warehouse.id,
            'location_id': warehouse_stock_location.id,
            'product_id': finished_product.id,
            'product_min_qty': 2,
            'product_max_qty': 2,
        })

        self.env['stock.rule'].run_scheduler()
        mo = self.env['mrp.production'].search([('product_id', '=', finished_product.id)])
        pickings = mo.picking_ids
        self.assertEqual(len(pickings), 1)

        preprod_picking = pickings[0] if pickings[0].location_id == warehouse_stock_location else pickings[1]
        self.assertEqual(preprod_picking.location_id, warehouse_stock_location)
        self.assertEqual(preprod_picking.location_dest_id, pre_production_location)

        mo.button_mark_done()
        pickings = mo.picking_ids
        self.assertEqual(len(pickings), 2)
        postprod_picking = pickings - preprod_picking
        self.assertEqual(postprod_picking.location_id, post_production_location)
        self.assertEqual(postprod_picking.location_dest_id, warehouse_stock_location)

        byproduct_postprod_move = self.env['stock.move'].search([
            ('product_id', '=', secondary_product.id),
            ('location_id', '=', post_production_location.id),
            ('location_dest_id', '=', warehouse_stock_location.id),
        ])
        self.assertEqual(byproduct_postprod_move.state, 'assigned')
        self.assertEqual(byproduct_postprod_move.reference_ids.name, mo.name)

    def test_manufacturing_3_steps_trigger_reordering_rules(self):
        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'pbm_sam'

        # Create an additional BoM for component
        product_form = Form(self.env['product.product'])
        product_form.name = 'Wood'
        product_form.is_storable = True
        product_form.uom_id = self.uom_unit
        self.wood_product = product_form.save()

        # Create bom for manufactured product
        bom_product_form = Form(self.env['mrp.bom'])
        bom_product_form.product_id = self.raw_product
        bom_product_form.product_tmpl_id = self.raw_product.product_tmpl_id
        bom_product_form.product_qty = 1.0
        bom_product_form.type = 'normal'
        with bom_product_form.bom_line_ids.new() as bom_line:
            bom_line.product_id = self.wood_product
            bom_line.product_qty = 1.0

        bom_product_form.save()

        self.env['stock.quant']._update_available_quantity(
            self.finished_product, self.warehouse.lot_stock_id, -1.0)

        rr_form = Form(self.env['stock.warehouse.orderpoint'])
        rr_form.product_id = self.wood_product
        rr_form.location_id = self.warehouse.lot_stock_id
        rr_form.save()

        rr_form = Form(self.env['stock.warehouse.orderpoint'])
        rr_form.product_id = self.finished_product
        rr_form.location_id = self.warehouse.lot_stock_id
        rr_form.save()

        rr_form = Form(self.env['stock.warehouse.orderpoint'])
        rr_form.product_id = self.raw_product
        rr_form.location_id = self.warehouse.lot_stock_id
        rr_raw = rr_form.save()

        self.env['stock.rule'].run_scheduler()

        pickings_component = self.env['stock.picking'].search(
            [('product_id', '=', self.wood_product.id)])
        self.assertTrue(pickings_component)
        self.assertTrue(rr_raw.name in pickings_component.origin)

    def test_2_steps_and_additional_moves(self):
        """ Suppose a 2-steps configuration. If a user adds a product to an existing draft MO and then
        confirms it, the associated picking should includes this new product"""
        self.warehouse.manufacture_steps = 'pbm'

        mo_form = Form(self.env['mrp.production'])
        mo_form.product_id = self.bom.product_id
        mo_form.picking_type_id = self.warehouse.manu_type_id
        mo = mo_form.save()

        component_move = mo.move_raw_ids[0]
        mo.with_context(default_raw_material_production_id=mo.id).move_raw_ids = [
            [0, 0, {
                'location_id': component_move.location_id.id,
                'location_dest_id': component_move.location_dest_id.id,
                'picking_type_id': component_move.picking_type_id.id,
                'product_id': self.product_2.id,
                'product_uom_qty': 1,
                'product_uom': self.product_2.uom_id.id,
                'warehouse_id': component_move.warehouse_id.id,
                'raw_material_production_id': mo.id,
            }]
        ]

        mo.action_confirm()

        self.assertEqual(self.bom.bom_line_ids.product_id + self.product_2, mo.picking_ids.move_ids.product_id)

    def test_child_parent_relationship_on_backorder_creation(self):
        """ Test Child Mo and Source Mo in 2/3-step production for reorder
            rules in backorder using order points with the help of run scheduler """

        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'pbm_sam'

        rr_form = Form(self.env['stock.warehouse.orderpoint'])
        rr_form.product_id = self.finished_product
        rr_form.product_min_qty = 20
        rr_form.product_max_qty = 40
        rr_form.save()

        self.env['stock.rule'].run_scheduler()

        mo = self.env['mrp.production'].search([('product_id', '=', self.finished_product.id)])
        mo_form = Form(mo)
        mo_form.qty_producing = 20
        mo = mo_form.save()

        action = mo.button_mark_done()
        backorder = Form(self.env['mrp.production.backorder'].with_context(**action['context']))
        backorder.save().action_backorder()

        self.assertEqual(mo.mrp_production_child_count, 0, "Children MOs counted as existing where there should be none")
        self.assertEqual(mo.mrp_production_source_count, 0, "Source MOs counted as existing where there should be none")
        self.assertEqual(mo.mrp_production_backorder_count, 2)

    def test_source_location_on_merge_mo_3_steps(self):
        """Check that default values are correct after merging mos when 3-step manufacturing"""

        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'pbm_sam'

        # picking with non default location
        picking_type = self.env['stock.picking.type'].create({
            'name': 'Manufacturing',
            'code': 'mrp_operation',
            'warehouse_id': warehouse.id,
            'default_location_src_id': self.warehouse.pbm_loc_id.copy().id,
            'default_location_dest_id': self.warehouse.sam_loc_id.copy().id,
            'sequence_code': 'TMP',
            'sequence_id': self.env['ir.sequence'].create({
                'code': 'mrp.production',
                'name': 'tmp_production_sequence',
            }).id,
        })

        mo1_form = Form(self.env['mrp.production'])
        mo1_form.product_id = self.finished_product
        mo1_form.picking_type_id = picking_type
        mo1 = mo1_form.save()
        mo1.action_confirm()

        mo2_form = Form(self.env['mrp.production'])
        mo2_form.product_id = self.finished_product
        mo2_form.picking_type_id = picking_type
        mo2 = mo2_form.save()
        mo2.action_confirm()

        action = (mo1 + mo2).action_merge()
        mo = self.env[action['res_model']].browse(action['res_id'])

        self.assertEqual(picking_type.default_location_src_id, mo.move_raw_ids.location_id,
            "The default source location of the merged mo should be the same as the 1st of the original MOs")
        self.assertEqual(picking_type, mo.picking_type_id,
            "The operation type of the merged mo should be the same as the 1st of the original MOs")

    def test_manufacturing_bom_from_reordering_rules(self):
        """
            Check that the manufacturing order is created with the BoM set in the reording rule:
                - Create a product with 2 bill of materials,
                - Create an orderpoint for this product specifying the 2nd BoM that must be used,
                - Check that the MO has been created with the 2nd BoM
        """
        manufacturing_route = self.env['stock.rule'].search([
            ('action', '=', 'manufacture')]).route_id
        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'pbm_sam'
        finished_product = self.env['product.product'].create({
            'name': 'Product',
            'is_storable': True,
            'route_ids': manufacturing_route,
        })
        self.env['mrp.bom'].create({
            'product_tmpl_id': finished_product.product_tmpl_id.id,
            'product_qty': 1,
            'product_uom_id': finished_product.uom_id.id,
            'type': 'normal',
        })
        bom_2 = self.env['mrp.bom'].create({
            'product_tmpl_id': finished_product.product_tmpl_id.id,
            'product_qty': 1,
            'product_uom_id': finished_product.uom_id.id,
            'type': 'normal',
        })
        self.env['stock.warehouse.orderpoint'].create({
            'name': 'Orderpoint for P1',
            'product_id': self.finished_product.id,
            'product_min_qty': 1,
            'product_max_qty': 1,
            'route_id': manufacturing_route.id,
            'bom_id': bom_2.id,
        })
        self.env['stock.rule'].run_scheduler()
        mo = self.env['mrp.production'].search([('product_id', '=', self.finished_product.id)])
        self.assertEqual(len(mo), 1)
        self.assertEqual(mo.product_qty, 1.0)
        self.assertEqual(mo.bom_id, bom_2)

<<<<<<< 062900e876d1241f0f410d37ec090928e1d409ec
    def test_mto_3steps_lot_reservation_after_sam_sublocation(self):
        """In a MTO + 3-step manufacturing flow, when the 'Store Finished
        Products' (SAM) transfer is validated to a sublocation of WH/Stock
        (e.g. WH/Stock/Shelf 1) instead of WH/Stock directly, the downstream
        delivery order must reserve the lot that was just produced (Lot 002)
        and not fall back to pre-existing stock (Lot 001).
||||||| 2bca6c8c87fc5d8e74ad5be26f22013938f5edc9
    def test_manufacturing_bom_with_repetitions(self):
=======
    def test_mto_3steps_lot_reservation_after_sam_sublocation(self):
        """In a MTO + 3-step manufacturing flow, when the 'Store Finished
        Products' (SAM) transfer is validated to a sublocation of WH/Stock
        (e.g. WH/Stock/Shelf 1) instead of WH/Stock directly, the downstream
        delivery order must reserve the lot that was just produced (Lot 002)
        and not fall back to pre-existing stock (Lot 001).
        """
        # Configure warehouse for 3-step manufacturing and MTO
        self.warehouse_1.manufacture_steps = 'pbm_sam'
        self.warehouse_1.mto_pull_id.route_id.active = True
        # change the tracking to 'lot' and update available qty for the finished product with Lot1
        self.finished_product.tracking = 'lot'
        stock_location, shelf_1 = self.warehouse_1.lot_stock_id, self.location_1

        lot_1 = self.env['stock.lot'].create({'name': 'Lot 001', 'product_id': self.finished_product.id})
        self.env['stock.quant']._update_available_quantity(
            self.finished_product, stock_location, 1.0, lot_id=lot_1
        )
        self.env['stock.quant']._update_available_quantity(self.raw_product, stock_location, 2.0)
        # Create a MTO picking that will trigger the manufacturing order
        picking_customer = self.env['stock.picking'].create({
            'location_id': stock_location.id,
            'location_dest_id': self.customer_location,
            'picking_type_id': self.warehouse_1.out_type_id.id,
            'move_ids': [Command.create({
                'name': self.finished_product.name,
                'product_id': self.finished_product.id,
                'product_uom_qty': 1,
                'product_uom': self.uom_unit.id,
                'location_id': stock_location.id,
                'location_dest_id': self.customer_location,
                'procure_method': 'make_to_order',
            })],
        })
        picking_customer.action_confirm()

        production = self.env['mrp.production'].search([('product_id', '=', self.finished_product.id)])
        self.assertEqual(len(production), 1)

        pbm_picking = production.picking_ids
        pbm_picking.action_assign()
        pbm_picking._action_done()

        production.action_assign()
        production.action_generate_serial()
        production.button_mark_done()

        sam_picking = self.env['stock.picking'].search([
            ('picking_type_id', '=', self.warehouse_1.sam_type_id.id),
            ('state', 'not in', ['done', 'cancel']),
        ])
        self.assertEqual(len(sam_picking), 1)

        # Simulate user changing the destination to a sublocation of WH/Stock
        sam_picking.location_dest_id = shelf_1
        sam_picking.move_ids.picked = True
        self.assertEqual(picking_customer.state, 'waiting')
        sam_picking._action_done()
        self.assertEqual(sam_picking.state, 'done')
        self.assertEqual(picking_customer.move_ids.move_orig_ids, sam_picking.move_ids)
        picking_customer.action_assign()
        self.assertEqual(picking_customer.state, 'assigned')
        reserved_lots = picking_customer.move_line_ids.lot_id
        self.assertIn(production.lot_producing_id, reserved_lots, "Delivery should reserve the lot manufactured for this MTO order")
        self.assertNotIn(lot_1, reserved_lots, "Delivery should not reserve Lot 001 (pre-existing stock)")

    def test_manufacturing_bom_with_repetitions(self):
>>>>>>> 97aa43e214290346beae1f2c8a2accda237d713d
        """
        # Configure warehouse for 3-step manufacturing and MTO
        self.warehouse_1.manufacture_steps = 'pbm_sam'
        self.warehouse_1.mto_pull_id.route_id.active = True
        # change the tracking to 'lot' and update available qty for the finished product with Lot1
        self.finished_product.write({
            'tracking': 'lot',
            'route_ids': self.warehouse_1.mto_pull_id.route_id,
        })

        lot_1 = self.env['stock.lot'].create({'name': 'Lot 001', 'product_id': self.finished_product.id})
        self.env['stock.quant']._update_available_quantity(
            self.finished_product, self.stock_location, 1.0, lot_id=lot_1
        )
        self.env['stock.quant']._update_available_quantity(self.raw_product, self.stock_location, 2.0)
        # Create a MTO picking that will trigger the manufacturing order
        picking_customer = self.env['stock.picking'].create({
            'location_id': self.stock_location.id,
            'location_dest_id': self.customer_location.id,
            'picking_type_id': self.warehouse_1.out_type_id.id,
            'move_ids': [Command.create({
                'product_id': self.finished_product.id,
                'product_uom_qty': 1,
                'product_uom': self.uom_unit.id,
                'location_id': self.stock_location.id,
                'location_dest_id': self.customer_location.id,
                'procure_method': 'make_to_order',
            })],
        })
        picking_customer.action_confirm()

        production = self.env['mrp.production'].search([('product_id', '=', self.finished_product.id)])
        self.assertEqual(len(production), 1)

        pbm_picking = production.picking_ids
        pbm_picking.action_assign()
        pbm_picking._action_done()

        production.action_assign()
        production.action_generate_serial()
        production.button_mark_done()

        sam_picking = self.env['stock.picking'].search([
            ('picking_type_id', '=', self.warehouse_1.sam_type_id.id),
            ('state', 'not in', ['done', 'cancel']),
        ])
        self.assertEqual(len(sam_picking), 1)

        # Simulate user changing the destination to a sublocation of WH/Stock
        sam_picking.location_dest_id = self.shelf_1
        sam_picking.move_ids.picked = True
        self.assertEqual(picking_customer.state, 'waiting')
        sam_picking._action_done()
        self.assertEqual(sam_picking.state, 'done')
        picking_customer.action_assign()
        self.assertEqual(picking_customer.state, 'assigned')
        reserved_lots = picking_customer.move_line_ids.lot_id
        self.assertIn(production.lot_producing_ids, reserved_lots, "Delivery should reserve Lot 003 (manufactured for this MTO order)")
        self.assertNotIn(lot_1, reserved_lots, "Delivery should not reserve Lot 001 (pre-existing stock)")

    # def test_manufacturing_bom_with_repetitions(self):
    #     """
    #         Checks that manufacturing orders created to manufacture the components of a BOM
    #         are set with the correct quantities when products appear with repetitions.
    #             - Create 5 products: product 1,2,3,4 (P1,P2,P3 and P4) and a final product (FP)
    #             - Set routes to manifacture on each product
    #             - For P1, P2, P3, P4 add a 0:0 reordering rule.
    #             - Add a BOM for P2 with 1 unit of P1 as components
    #             - Add a BOM for P3 with 1 unit of P2 as components
    #             - Add a BOM for P4 with 1 unit of P3 as components
    #             - Add a BOM for FP with 3 unit of P4 and 2 units of P3 as components
    #     """
    #     manufacturing_route = self.env['stock.rule'].search([
    #         ('action', '=', 'manufacture')]).route_id
    #     products = self.env['product.product'].create([
    #         {
    #         'name': 'FP',
    #         'is_storable': True,
    #         'route_ids': manufacturing_route,
    #         },
    #         {
    #         'name': 'P1',
    #         'is_storable': True,
    #         'route_ids': manufacturing_route,
    #         },
    #         {
    #         'name': 'P2',
    #         'is_storable': True,
    #         'route_ids': manufacturing_route,
    #         },
    #         {
    #         'name': 'P3',
    #         'is_storable': True,
    #         'route_ids': manufacturing_route,
    #         },
    #         {
    #         'name': 'P4',
    #         'is_storable': True,
    #         'route_ids': manufacturing_route,
    #         },
    #
    #     ])
    #     self.env['stock.warehouse.orderpoint'].create([
    #         {
    #         'name': 'My orderpoint',
    #         'product_id': i,
    #         'product_min_qty': 0,
    #         'product_max_qty': 0,
    #         } for i in products.ids[1:]
    #     ])
    #     self.env['mrp.bom'].create([
    #         {
    #         'product_tmpl_id': products[2].product_tmpl_id.id,
    #         'product_qty': 1,
    #         'product_uom_id': products[2].uom_id.id,
    #         'type': 'normal',
    #         'bom_line_ids': [
    #             Command.create({
    #                 'product_id': products[1].id,
    #                 'product_qty': 1,
    #             })
    #         ]},
    #         {
    #         'product_tmpl_id': products[3].product_tmpl_id.id,
    #         'product_qty': 1,
    #         'product_uom_id': products[3].uom_id.id,
    #         'type': 'normal',
    #         'bom_line_ids': [
    #             Command.create({
    #                 'product_id': products[2].id,
    #                 'product_qty': 1,
    #             })
    #         ]},
    #         {
    #         'product_tmpl_id': products[4].product_tmpl_id.id,
    #         'product_qty': 1,
    #         'product_uom_id': products[4].uom_id.id,
    #         'type': 'normal',
    #         'bom_line_ids': [
    #             Command.create({
    #                 'product_id': products[3].id,
    #                 'product_qty': 1,
    #             })
    #         ]},
    #         {
    #         'product_tmpl_id': products[0].product_tmpl_id.id,
    #         'product_qty': 1,
    #         'product_uom_id': products[0].uom_id.id,
    #         'type': 'normal',
    #         'bom_line_ids': [
    #             Command.create({
    #                 'product_id': products[4].id,
    #                 'product_qty': 3,
    #             }),
    #             Command.create({
    #                 'product_id': products[2].id,
    #                 'product_qty': 2,
    #             }),
    #         ]},
    #     ])
    #     mo = self.env['mrp.production'].create({
    #         'product_id': products[0].id,
    #         'product_uom_qty': 1,
    #     })
    #     mo.action_confirm()
    #     mo_P1 = self.env['mrp.production'].search([('product_id', '=', products[1].id)])
    #     mo_P2 = self.env['mrp.production'].search([('product_id', '=', products[2].id)])
    #     self.assertEqual(mo_P1.product_uom_qty, 5.0)
    #     self.assertEqual(mo_P2.product_uom_qty, 5.0)
    #
    def test_update_component_qty(self):
        self.warehouse.manufacture_steps = "pbm"
        component = self.bom.bom_line_ids.product_id
        mo = self.env['mrp.production'].create({
            'product_id': self.bom.product_id.id,
            'bom_id': self.bom.id,
            'product_qty': 1,
            'location_src_id': self.warehouse.pbm_loc_id.id,
        })
        mo.action_confirm()
        self.assertEqual(mo.move_raw_ids.product_uom_qty, 2.0)
        self.assertEqual(mo.picking_ids.move_ids.product_uom_qty, 2.0)
        # we require a more components to complete the MO
        mo_form = Form(mo)
        with mo_form.move_raw_ids.new() as raw_move:
            raw_move.product_id = component
            raw_move.product_uom_qty = 1.0
        mo = mo_form.save()
        # check that the related moves qty is correctly updated
        self.assertEqual(mo.move_raw_ids.product_uom_qty, 3.0)
        self.assertEqual(mo.picking_ids.move_ids.product_uom_qty, 3.0)

    def test_component_and_byproduct_on_transfers(self):
        """
            Checks if transfers is updated when we adding a new byproduct/component
            after confirm the MO
        """
        self.env.user.group_ids += self.env.ref('mrp.group_mrp_byproducts')
        demo = self.env['product.product'].create({
            'name': 'DEMO',
            'is_storable': True,
        })
        comp1 = self.env['product.product'].create({
            'name': 'COMP1'
        })
        comp2 = self.env['product.product'].create({
            'name': 'COMP2'
        })
        bprod1 = self.env['product.product'].create({
            'name': 'BPROD1'
        })
        bprod2 = self.env['product.product'].create({
            'name': 'BPROD2'
        })

        warehouse = self.warehouse
        warehouse.manufacture_steps = 'pbm_sam'
        warehouse_stock_location = warehouse.lot_stock_id

        self.env['mrp.bom'].create({
            'product_tmpl_id': demo.product_tmpl_id.id,
            'product_qty': 1,
            'bom_line_ids': [(0, 0, {
                'product_id': comp1.id,
                'product_qty': 1,
            })],
            'byproduct_ids': [(0, 0, {
                'product_id': bprod1.id,
                'product_qty': 1,
            })],
        })

        self.env['stock.warehouse.orderpoint'].create({
            'warehouse_id': warehouse.id,
            'location_id': warehouse_stock_location.id,
            'product_id': demo.id,
            'product_min_qty': 2,
            'product_max_qty': 2,
        })

        self.env['stock.rule'].run_scheduler()
        mo = self.env['mrp.production'].search([('product_id', '=', demo.id)])
        mo.action_confirm()

        mo_form = Form(mo)
        with mo_form.move_raw_ids.new() as raw_move:
            raw_move.product_id = comp2
            raw_move.product_uom_qty = 1.0
        with mo_form.move_byproduct_ids.new() as byprod_move:
            byprod_move.product_id = bprod2
            byprod_move.quantity = 1.0
        mo = mo_form.save()
        mo.with_context({'skip_consumption': True}).button_mark_done()

        self.assertEqual(len(mo.picking_ids), 2, "Should have 2 pickings: Components + (Final product and byproducts)")
        for picking in mo.picking_ids:
            if demo in [m.product_id for m in picking.move_ids]:
                self.assertEqual(len(picking.move_ids), 3, "Should have 3 moves for: Demo, Bprod1 and Bprod2")
                self.assertEqual([move.product_id for move in picking.move_ids.sorted(lambda m: bool(m.product_id))], [demo, bprod1, bprod2])
            else:
                self.assertEqual(len(picking.move_ids), 2, "Should have 2 moves for: Comp1 and Comp2")
                self.assertEqual([move.product_id for move in picking.move_ids.sorted(lambda m: bool(m.product_id))], [comp1, comp2])

    def test_pick_components_uses_shipping_policy_from_picking_type(self):
        self.warehouse.manufacture_steps = "pbm"
        pick_components_type = self.warehouse.pbm_type_id

        for move_type in ["direct", "one"]:
            pick_components_type.move_type = move_type

            mo = self.env["mrp.production"].create({
                "bom_id": self.bom.id,
                "location_src_id": self.warehouse.pbm_loc_id.id,
            })
            mo.action_confirm()

            self.assertEqual(mo.picking_ids[0].picking_type_id, pick_components_type)
            self.assertEqual(mo.picking_ids[0].move_type, move_type)

    def test_update_mo_from_bom_forecast(self):
        self.warehouse_1.manufacture_steps = 'pbm_sam'
        self.env['stock.quant']._update_available_quantity(self.product_2, self.warehouse_1.lot_stock_id, 10)
        self.env['stock.quant']._update_available_quantity(self.product_3, self.warehouse_1.lot_stock_id, 20)
        mo = self.env['mrp.production'].create({
            'bom_id': self.bom_1.id,
            'picking_type_id': self.warehouse_1.manu_type_id.id,
        })
        mo.action_confirm()
        self.assertEqual(self.product_1.virtual_available, -4)
        self.assertEqual(self.product_2.virtual_available, 8)
        rr = self.env['stock.warehouse.orderpoint'].create({
            'name': 'John Cutter RR',
            'product_id': self.product_1.id,
            'warehouse_id': mo.warehouse_id.id,
        })
        self.assertEqual(rr.qty_forecast, -4)
        # Update the BoM
        self.bom_1.bom_line_ids[1].unlink()
        self.bom_1.bom_line_ids[0].product_qty = 3
        self.env['mrp.bom.line'].create({
            'product_id': self.product_3.id,
            'product_qty': 5,
            'bom_id': self.bom_1.id,
        })
        mo.action_update_bom()
        self.assertEqual(rr.qty_forecast, 0)
        self.assertEqual(self.product_1.virtual_available, 0)
        self.assertEqual(self.product_2.virtual_available, 7)
        self.assertEqual(self.product_3.virtual_available, 15)
        pre_prod_pick = mo.picking_ids.filtered(lambda p: p.picking_type_id == mo.warehouse_id.pbm_type_id)
        self.assertRecordValues(pre_prod_pick.move_ids, [
            {'product_id': self.product_2.id, 'product_uom_qty': 3, 'product_qty_available': 10},
            {'product_id': self.product_1.id, 'product_uom_qty': 0, 'product_qty_available': 0},
            {'product_id': self.product_3.id, 'product_uom_qty': 5, 'product_qty_available': 20},
        ])

    def test_3_steps_manufacturing_forecast(self):
        """Check that a confirmed MO influences the forecast of the warehouse stock"""
        self.warehouse_1.manufacture_steps = 'pbm_sam'
        lovely_product = self.bom_1.product_id.copy({'uom_id': self.uom_unit.id})
        self.bom_1.product_id = lovely_product
        self.assertEqual(lovely_product.with_context(location=self.warehouse_1.lot_stock_id.id).virtual_available, 0.0)
        mo = self.env['mrp.production'].create({
            'bom_id': self.bom_1.id,
            'picking_type_id': self.warehouse_1.manu_type_id.id,
            'product_qty': 3.0,
        })
        mo.action_confirm()
        self.assertEqual(mo.state, 'confirmed')
        self.assertEqual(lovely_product.with_context(location=self.warehouse_1.lot_stock_id.id).virtual_available, 3.0)

    def test_manufacture_to_resupply_unchecks_and_unlinks_warehouse(self):
        """Unchecking Manufacture to Resupply should keep manufacture_to_resupply disabled."""
        manufacture_route = self.warehouse.manufacture_pull_id.route_id
        self.warehouse.manufacture_to_resupply = False
        # Invalidate recordset to avoid cached `manufacture_to_resupply`
        self.warehouse.invalidate_recordset(["manufacture_to_resupply"])
        self.assertFalse(self.warehouse.manufacture_to_resupply)
        self.assertNotIn(self.warehouse, manufacture_route.warehouse_ids)
