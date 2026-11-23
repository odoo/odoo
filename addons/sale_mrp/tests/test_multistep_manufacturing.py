# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import tagged, Form
from odoo.addons.mrp.tests.common import TestMrpCommon
from odoo import Command


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestMultistepManufacturing(TestMrpCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # Required for `uom_id ` to be visible in the view
        cls.env.user.group_ids += cls.env.ref('uom.group_uom')
        # Required for `manufacture_steps` to be visible in the view
        cls.env.user.group_ids += cls.env.ref('stock.group_adv_location')
        # Required for `product_id` to be visible in the view
        cls._enable_variants()

        cls.route_mto.active = True
        cls.MrpProduction = cls.env['mrp.production']
        # Create warehouse
        warehouse_form = Form(cls.env['stock.warehouse'])
        warehouse_form.name = 'Test'
        warehouse_form.code = 'Test'
        cls.warehouse = warehouse_form.save()
        cls.warehouse.mto_pull_id.route_id.rule_ids.procure_method = "make_to_order"

        cls.uom_unit = cls.env.ref('uom.product_uom_unit')

        # Create manufactured product
        product_form = Form(cls.env['product.product'])
        product_form.name = 'Stick'
        product_form.uom_id = cls.uom_unit
        product_form.route_ids.clear()
        product_form.route_ids.add(cls.warehouse.manufacture_pull_id.route_id)
        product_form.route_ids.add(cls.warehouse.mto_pull_id.route_id)
        cls.product_manu = product_form.save()

        # Create raw product for manufactured product
        product_form = Form(cls.env['product.product'])
        product_form.name = 'Raw Stick'
        product_form.uom_id = cls.uom_unit
        cls.product_raw = product_form.save()

        # Create bom for manufactured product
        bom_product_form = Form(cls.env['mrp.bom'])
        bom_product_form.product_tmpl_id = cls.product_manu.product_tmpl_id
        bom_product_form.product_qty = 1.0
        bom_product_form.type = 'normal'
        with bom_product_form.bom_line_ids.new() as bom_line:
            bom_line.product_id = cls.product_raw
            bom_line.product_qty = 2.0
        cls.bom_prod_manu = bom_product_form.save()

        # Create sale order
        sale_form = Form(cls.env['sale.order'])
        sale_form.partner_id = cls.env['res.partner'].create({'name': 'My Test Partner'})
        sale_form.picking_policy = 'direct'
        sale_form.warehouse_id = cls.warehouse
        with sale_form.order_line.new() as line:
            line.name = cls.product_manu.name
            line.product_id = cls.product_manu
            line.product_uom_qty = 1.0
            line.price_unit = 10.0
        cls.sale_order = sale_form.save()

    def test_00_manufacturing_step_one(self):
        """ Testing for Step-1 """
        # Change steps of manufacturing.
        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'mrp_one_step'
        # Confirm sale order.
        self.sale_order.action_confirm()
        # Check all procurements for created sale order
        mo_procurement = self.MrpProduction.search([('origin', '=', self.sale_order.name)])
        # Get manufactured procurement
        self.assertEqual(mo_procurement.location_src_id.id, self.warehouse.lot_stock_id.id, "Source loction does not match.")
        self.assertEqual(mo_procurement.location_dest_id.id, self.warehouse.lot_stock_id.id, "Destination location does not match.")
        self.assertEqual(len(mo_procurement), 1, "No Procurement !")

    def test_01_manufacturing_step_two(self):
        """ Testing for Step-2 """
        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'pbm'
        self.sale_order.action_confirm()
        # Get manufactured procurement
        mo_procurement = self.MrpProduction.search([('origin', '=', self.sale_order.name)])
        mo = self.env['mrp.production'].search([
            ('origin', '=', self.sale_order.name),
            ('product_id', '=', self.product_manu.id),
        ])
        self.assertEqual(self.sale_order.action_view_mrp_production()['res_id'], mo.id)
        self.assertEqual(mo_procurement.location_src_id.id, self.warehouse.pbm_loc_id.id, "Source loction does not match.")
        self.assertEqual(mo_procurement.location_dest_id.id, self.warehouse.lot_stock_id.id, "Destination location does not match.")

        self.assertEqual(len(mo_procurement), 1, "No Procurement !")

    def test_cancel_multilevel_manufacturing(self):
        """ Testing for multilevel Manufacturing orders.
            When user creates multi-level manufacturing orders,
            and then cancelles child manufacturing order,
            an activity should be generated on parent MO, to notify user that
            demands from child MO has been cancelled.
        """

        product_form = Form(self.env['product.product'])
        product_form.name = 'Screw'
        self.product_screw = product_form.save()

        # Add routes for manufacturing and make to order to the raw material product
        with Form(self.product_raw) as p1:
            p1.route_ids.clear()
            p1.route_ids.add(self.warehouse_1.manufacture_pull_id.route_id)
            p1.route_ids.add(self.warehouse_1.mto_pull_id.route_id)

        # New BoM for raw material product, it will generate another Production order i.e. child Production order
        bom_product_form = Form(self.env['mrp.bom'])
        bom_product_form.product_tmpl_id = self.product_raw.product_tmpl_id
        bom_product_form.product_qty = 1.0
        with bom_product_form.bom_line_ids.new() as bom_line:
            bom_line.product_id = self.product_screw
            bom_line.product_qty = 5.0
        self.bom_prod_manu = bom_product_form.save()

        # create MO from sale order.
        self.sale_order.action_confirm()
        # Find child MO.
        child_manufaturing = self.env['mrp.production'].search([('product_id', '=', self.product_raw.id)])
        self.assertTrue((len(child_manufaturing.ids) == 1), 'Manufacturing order of raw material must be generated.')
        # Cancel child MO.
        child_manufaturing.action_cancel()
        manufaturing_from_so = self.env['mrp.production'].search([('product_id', '=', self.product_manu.id)])
        # Check if activity is generated or not on parent MO.
        exception = self.env['mail.activity'].search([('res_model', '=', 'mrp.production'),
                                                      ('res_id', '=', manufaturing_from_so.id)])
        self.assertEqual(len(exception.ids), 1, 'When user cancelled child manufacturing, exception must be generated on parent manufacturing.')

    def test_manufacturing_step_three(self):
        """ Testing for Step-3 """
        with Form(self.warehouse) as warehouse:
            warehouse.manufacture_steps = 'pbm_sam'
        self.sale_order.action_confirm()

        mo = self.env['mrp.production'].search([
            ('origin', '=', self.sale_order.name),
            ('product_id', '=', self.product_manu.id),
        ])

        self.assertEqual(self.sale_order.mrp_production_count, 1)
        self.assertEqual(mo.sale_order_count, 1)

        self.assertEqual(self.sale_order.action_view_mrp_production()['res_id'], mo.id)
        self.assertEqual(mo.action_view_sale_orders()['res_id'], self.sale_order.id)

    def test_sales_order_with_mto_manufacturing(self):
        self.route_mto.active = True
        warehouse = self.warehouse_1
        warehouse.manufacture_steps = 'pbm_sam'
        prod1 = self.env['product.product'].create({
            'name': 'elct1',
            'type': 'consu',
            'route_ids': [(6, 0, [
                warehouse.manufacture_pull_id.route_id.id,
                warehouse.mto_pull_id.route_id.id
            ])],
        })
        prod2 = self.env['product.product'].create({
            'name': 'elct2',
            'type': 'consu',
            'route_ids': [(6, 0, [
                warehouse.manufacture_pull_id.route_id.id,
                warehouse.mto_pull_id.route_id.id
            ])],
        })
        partner = self.env['res.partner'].create({'name': 'Steve Buscemi'})
        so = self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [(0, 0, {'product_id': prod1.id, 'product_uom_qty': 1}),
                           (0, 0, {'product_id': prod2.id, 'product_uom_qty': 1})],
            'client_order_ref': 'Test Reference'
        })
        so.action_confirm()

    def test_mto_cancel_3_steps_mo(self):
        '''
        In 3 step manufacturing, test that when the MO gets cancelled, the
        delivery (to the client) can be made from stock.
        '''
        self.warehouse.manufacture_steps = 'pbm_sam'
        self.sale_order.order_line.product_id.is_storable = True
        self.env['stock.quant']._update_available_quantity(
            self.sale_order.order_line.product_id,
            self.sale_order.warehouse_id.lot_stock_id,
            10
        )
        self.sale_order.action_confirm()
        self.assertEqual(self.sale_order.picking_ids.state, 'waiting')
        self.assertEqual(self.sale_order.picking_ids.move_ids.procure_method, 'make_to_order')
        mo = self.sale_order.mrp_production_ids
        self.assertTrue(mo)
        self.assertEqual(self.sale_order.picking_ids.move_ids.move_orig_ids, mo.move_finished_ids)
        mo.action_cancel()
        self.assertEqual(self.sale_order.picking_ids.state, 'confirmed')
        self.assertFalse(self.sale_order.picking_ids.move_ids.move_orig_ids)
        self.sale_order.picking_ids.action_assign()
        self.assertEqual(self.sale_order.picking_ids.move_ids.quantity, 1.0)

    def test_rr_triggered_mos_shared_pick(self):
        """Test that a single PBM picking is created for multiple MOs triggered by reordering rules
        from the same SO and that its properly linked to these MOs.
        """
        self.warehouse.manufacture_steps = "pbm"
        self.warehouse.mto_pull_id.route_id.rule_ids.procure_method = "make_to_stock"

        product_1, product_2, raw_1, raw_2 = self.env["product.product"].create([
            {"name": "product 1", "uom_id": self.uom_unit.id, "is_storable": True},
            {"name": "product 2", "uom_id": self.uom_unit.id, "is_storable": True},
            {"name": "raw 1", "uom_id": self.uom_unit.id, "is_storable": True},
            {"name": "raw 2", "uom_id": self.uom_unit.id, "is_storable": True},
        ])
        bom_1, bom_2 = self.env["mrp.bom"].create([{
                "product_tmpl_id": product_1.product_tmpl_id.id,
                "product_qty": 1.0,
                "type": "normal",
                "bom_line_ids": [
                    Command.create({"product_id": raw_1.id, "product_qty": 2}),
                ],
            }, {
                "product_tmpl_id": product_2.product_tmpl_id.id,
                "product_qty": 1.0,
                "type": "normal",
                "bom_line_ids": [
                    Command.create({"product_id": raw_2.id, "product_qty": 2}),
                ],
        }])
        self.env["stock.warehouse.orderpoint"].create([{
                "name": "Orderpoint for P1",
                "product_id": product_1.id,
                "product_min_qty": 0,
                "product_max_qty": 0,
                "route_id": self.warehouse.manufacture_pull_id.route_id.id,
                "bom_id": bom_1.id,
                "warehouse_id": self.warehouse.id,
            }, {
                "name": "Orderpoint for P2",
                "product_id": product_2.id,
                "product_min_qty": 0,
                "product_max_qty": 0,
                "route_id": self.warehouse.manufacture_pull_id.route_id.id,
                "bom_id": bom_2.id,
                "warehouse_id": self.warehouse.id,
        }])

        partner = self.env["res.partner"].create({"name": "My Picking Production Test Partner"})
        so = self.env["sale.order"].create({
            "partner_id": partner.id,
            "picking_policy": "direct",
            "warehouse_id": self.warehouse.id,
            "order_line": [
                Command.create({
                    "name": product_1.name,
                    "product_id": product_1.id,
                    "product_uom_qty": 1.0,
                    "price_unit": 10.0,
                }),
                Command.create({
                    "name": product_2.name,
                    "product_id": product_2.id,
                    "product_uom_qty": 1.0,
                    "price_unit": 10.0,
                }),
            ],
        })
        so.action_confirm()
        self.assertEqual(so.mrp_production_count, 2, "There should be 2 manufactured orders linked to this sale order.")
        self.assertEqual(len(so.mrp_production_ids.picking_ids), 2, "There should only be 2 pick components transfer for the 2 manufacturing orders.")
        self.assertEqual(len(so.mrp_production_ids.picking_ids.production_ids), 2, "There should be 2 manufacture orders linked to the 2 pick components transfers.")

    def test_duplicate_mo_smartbutton_consistency(self):
        """
        Test that duplicating a Manufacturing Order (MO) created
        from a Sales Order does not keep the original sales link
        """
        self.warehouse.manufacture_steps = 'mrp_one_step'
        self.sale_order.action_confirm()
        mo = self.sale_order.mrp_production_ids
        self.assertEqual(self.sale_order.mrp_production_count, 1)
        self.assertEqual(mo.sale_order_count, 1)
        duplicate_mo = mo.copy()
        self.assertEqual(duplicate_mo.sale_order_count, 0)

    def test_component_picking_origin_is_mo_in_mto_flow(self):
        """
        Test that component picking transfers use the manufacturing order as
        their origin in MTO two-step manufacturing flow.
        """
        self.warehouse.manufacture_steps = 'pbm'
        self.sale_order.action_confirm()
        self.assertEqual(self.sale_order.mrp_production_ids.name, self.sale_order.mrp_production_ids.picking_ids.origin)

    def test_component_picking_origin_after_mo_merge(self):
        """
        In a two-step manufacturing warehouse, an MTO sale order and an
        orderpoint each create a manufacturing order. Once merged, the
        component pickings and their moves get the merged manufacturing order
        in place of the old one in their source document, and the delivery
        keeps the sale order.
        """
        self.warehouse.manufacture_steps = 'pbm'
        orderpoint = self.env['stock.warehouse.orderpoint'].create({
            'location_id': self.warehouse.lot_stock_id.id,
            'product_id': self.product_manu.id,
            'product_min_qty': 1,
            'product_max_qty': 1,
        })
        orderpoint.action_replenish()
        self.sale_order.action_confirm()
        orderpoint_production = self.env['mrp.production'].search([('orderpoint_id', '=', orderpoint.id)])
        sale_production = self.sale_order.mrp_production_ids
        component_pickings = orderpoint_production.picking_ids | sale_production.picking_ids

        merged_production = self.env['mrp.production'].browse((orderpoint_production | sale_production).action_merge()['res_id'])
        self.assertRecordValues(component_pickings, [
            {'origin': f'{orderpoint.name},{merged_production.name}'},
            {'origin': merged_production.name},
        ])
        self.assertRecordValues(component_pickings.move_ids, [
            {'origin': f'{orderpoint.name},{merged_production.name}'},
            {'origin': merged_production.name},
        ])
        self.assertRecordValues(self.sale_order.picking_ids, [{'origin': self.sale_order.name}])
