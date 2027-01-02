# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import tagged, common, Form, HttpCase
from odoo.tools import float_compare, float_is_zero


class TestRepairCommon(common.TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # Partners
        cls.res_partner_1 = cls.env['res.partner'].create({'name': 'Wood Corner'})
        cls.res_partner_address_1 = cls.env['res.partner'].create({'name': 'Willie Burke', 'parent_id': cls.res_partner_1.id})
        cls.res_partner_12 = cls.env['res.partner'].create({'name': 'Partner 12'})
        # Uoms
        cls.uom_unit = cls.env.ref('uom.product_uom_unit')
        cls.uom_dozen = cls.env.ref('uom.product_uom_dozen')
        # Products
        cls.product_product_3 = cls.env['product.product'].create({'name': 'Desk Combination'})
        cls.product_product_11 = cls.env['product.product'].create({
            'name': 'Conference Chair',
            'lst_price': 30.0,
            })
        cls.product_product_5 = cls.env['product.product'].create({'name': 'Product 5'})
        cls.product_product_6 = cls.env['product.product'].create({'name': 'Large Cabinet'})
        cls.product_product_12 = cls.env['product.product'].create({'name': 'Office Chair Black'})
        cls.product_product_13 = cls.env['product.product'].create({'name': 'Corner Desk Left Sit'})

        # Storable products
        cls.product_storable_no = cls.env['product.product'].create({
            'name': 'Product Storable No Tracking #1',
            'is_storable': True,
        })
        cls.product_storable_no2 = cls.env['product.product'].create({
            'name': 'Product Storable No Tracking #2',
            'is_storable': True,
        })
        cls.product_storable_serial = cls.env['product.product'].create({
            'name': 'Product Storable Serial',
            'is_storable': True,
            'tracking': 'serial',
        })
        cls.product_storable_lot = cls.env['product.product'].create({
            'name': 'Product Storable Lot',
            'is_storable': True,
            'tracking': 'lot',
        })

        # Repair product
        cls.product_order_repair = cls.env['product.product'].create({
            'name': 'Repair Service',
            'type': 'service',
            'service_tracking': 'repair',
        })

        # Location
        cls.stock_warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.stock_location_14 = cls.env['stock.location'].create({
            'name': 'Shelf 2',
            'location_id': cls.stock_warehouse.lot_stock_id.id,
        })

        # Repair Orders
        cls.repair1 = cls.env['repair.order'].create({
            'product_id': cls.product_product_3.id,
            'uom_id': cls.env.ref('uom.product_uom_unit').id,
            'picking_type_id': cls.stock_warehouse.repair_type_id.id,
            'move_ids': [
                (0, 0, {
                    'product_id': cls.product_product_11.id,
                    'product_uom_qty': 1.0,
                    'state': 'draft',
                    'repair_line_type': 'add',
                    'company_id': cls.env.company.id,
                })
            ],
            'partner_id': cls.res_partner_12.id,
        })

        cls.repair0 = cls.env['repair.order'].create({
            'product_id': cls.product_product_5.id,
            'uom_id': cls.env.ref('uom.product_uom_unit').id,
            'user_id': False,
            'picking_type_id': cls.stock_warehouse.repair_type_id.id,
            'move_ids': [
                (0, 0, {
                    'product_id': cls.product_product_12.id,
                    'product_uom_qty': 1.0,
                    'state': 'draft',
                    'repair_line_type': 'add',
                    'company_id': cls.env.company.id,
                })
            ],
            'partner_id': cls.res_partner_12.id,
        })

        cls.repair2 = cls.env['repair.order'].create({
            'product_id': cls.product_product_6.id,
            'uom_id': cls.env.ref('uom.product_uom_unit').id,
            'user_id': False,
            'picking_type_id': cls.stock_warehouse.repair_type_id.id,
            'move_ids': [
                (0, 0, {
                    'product_id': cls.product_product_13.id,
                    'product_uom_qty': 1.0,
                    'state': 'draft',
                    'repair_line_type': 'add',
                    'company_id': cls.env.company.id,
                })
            ],
            'partner_id': cls.res_partner_12.id,
        })

        cls.env.user.group_ids |= cls.env.ref('stock.group_stock_user')

    def _create_simple_repair_order(self):
        product_to_repair = self.product_product_5
        return self.env['repair.order'].create({
            'product_id': product_to_repair.id,
            'uom_id': product_to_repair.uom_id.id,
            'picking_type_id': self.stock_warehouse.repair_type_id.id,
            'partner_id': self.res_partner_12.id
        })

    def _create_repair_order_with_moves_and_services(self):
        return self.env['repair.order'].create({
            'product_id': self.product_product_5.id,
            'uom_id': self.uom_unit.id,
            'partner_id': self.res_partner_12.id,
            'picking_type_id': self.stock_warehouse.repair_type_id.id,
            'move_ids': [Command.create({
                'product_id': self.product_product_11.id,
                'product_uom_qty': 1.0,
                'state': 'draft',
                'uom_id': self.uom_unit.id,
                'repair_line_type': 'add',
                'company_id': self.env.company.id,
            })],
            'repair_service_line_ids': [Command.create({
                'product_id': self.product_order_repair.id,
                'quantity': 2.0,
                'uom_id': self.uom_unit.id,
            })],
        })

    def _create_simple_part_move(self, repair_id=False, qty=0.0, product=False):
        if not product:
            product = self.product_product_5
        return self.env['stock.move'].create({
            'repair_line_type': 'add',
            'product_id': product.id,
            'product_uom_qty': qty,
            'repair_id': repair_id,
            'company_id': self.env.company.id,
        })

    @classmethod
    def create_quant(cls, product, qty, offset=0, name="L"):
        i = 1
        if product.tracking == 'serial':
            i, qty = qty, 1
            if name == "L":
                name = "S"

        vals = []
        for x in range(1, i + 1):
            qDict = {
                'location_id': cls.stock_warehouse.lot_stock_id.id,
                'product_id': product.id,
                'inventory_quantity': qty,
            }

            if product.tracking in ['lot', 'serial']:
                qDict['lot_id'] = cls.env['stock.lot'].create({
                    'name': name + str(offset + x),
                    'product_id': product.id,
                }).id
            vals.append(qDict)

        return cls.env['stock.quant'].create(vals)


@tagged('post_install', '-at_install')
class TestRepair(TestRepairCommon):

    def test_stock_user_can_read_repair_order_without_invoicing_rights(self):
        """A user with only Inventory/User rights must be able to open a repair
        order even though they have no access to account.move."""
        stock_user = self.env['res.users'].create({
            'name': 'Stock User',
            'login': 'repair_stock_user',
            'group_ids': [Command.set([self.env.ref('stock.group_stock_user').id])],
        })
        self.repair0.invalidate_recordset()
        self.repair0.with_user(stock_user).read(['invoice_count', 'can_create_sale_or_invoice'])

    def test_01_repair_states_transition(self):
        repair = self._create_simple_repair_order()
        # Draft -> Confirmed -> Cancel -> Draft -> Done -> Failing Cancel
        # draft -> confirmed (action_validate -> _action_repair_confirm)
            # PRE
                # lines' qty >= 0 !-> UserError
            # POST
                # state = confirmed
                # move_ids in (partially reserved, fully reserved, waiting availability)

        #  Line A with qty < 0 --> UserError
        lineA = self._create_simple_part_move(repair.id, -1.0, self.product_storable_no)
        repair.move_ids |= lineA
        with self.assertRaises(UserError):
            repair.action_validate()

        #  Line A with qty > 0 & not available, Line B with qty >= 0 & available
        lineA.product_uom_qty = 2.0
        lineB = self._create_simple_part_move(repair.id, 2.0, self.product_storable_lot)
        repair.move_ids |= lineB
        quant = self.create_quant(self.product_storable_no, 1)
        quant |= self.create_quant(self.product_storable_lot, 3)
        quant.action_apply_inventory()

        lineC = self._create_simple_part_move(repair.id, 1.0, self.product_storable_no2)
        repair.move_ids |= lineC

        repair.product_id = self.product_storable_serial
        validate_action = repair.action_validate()

        self.assertEqual(repair.state, "confirmed", 'Repair order should be in "Confirmed" state.')
        self.assertEqual(lineA.state, "partially_available", 'Repair line #1 should be in "Partial Availability" state.')
        self.assertEqual(lineB.state, "assigned", 'Repair line #2 should be in "Available" state.')
        self.assertEqual(lineC.state, "confirmed", 'Repair line #3 should be in "Waiting Availability" state.')

        # Create quotation
        # No partner warning -> working case -> already linked warning

        # Ensure SO doesn't exist
        self.assertEqual(len(repair.sale_order_id), 0)
        repair.partner_id = None
        with self.assertRaises(UserError) as err:
            repair.action_create_sale_order()
        self.assertIn("You need to define a customer", err.exception.args[0])
        repair.partner_id = self.res_partner_12.id
        repair.action_create_sale_order()
        # Ensure SO and SOL were created
        self.assertNotEqual(len(repair.sale_order_id), 0)
        self.assertEqual(len(repair.sale_order_id.order_line), 3)
        with self.assertRaises(UserError) as err:
            repair.action_create_sale_order()

        # (*) -> cancel (action_repair_cancel)
            # PRE
                # state != done !-> UserError (cf. end of this test)
            # POST
                # moves_ids state == cancelled
                # 'Lines" SOL product_uom_qty == 0
                # state == cancel

        self.assertNotEqual(repair.state, "done")
        repair.action_repair_cancel()
        self.assertEqual(repair.state, "cancel")
        self.assertTrue(all(m.state == "cancel" for m in repair.move_ids))
        self.assertTrue(all(float_is_zero(sol.product_uom_qty, 2) for sol in repair.sale_order_line_id))

        # (*)/cancel -> draft (action_repair_cancel_draft)
            # PRE
                # state == cancel !-> action_repair_cancel()
                # state != done !~> UserError (transitive..., don't care)
            # POST
                # move_ids.state == draft
                # state == draft

        repair.action_repair_cancel_draft()
        self.assertEqual(repair.state, "draft")
        self.assertTrue(all(m.state == "draft" for m in repair.move_ids))

        # draft -> confirmed
            # Enforce product_id availability to skip warning
        quant = self.create_quant(self.product_storable_serial, 1)
        quant.action_apply_inventory()
        repair.lot_id = quant.lot_id
        repair.action_validate()
        self.assertEqual(repair.state, "confirmed")

        # confirmed -> done (action_repair_end -> action_repair_done)
            # PRE
                # lines' quantity >= lines' product_uom_qty !-> Warning
                # line tracked => line has lot_ids !-> ValidationError
            # POST
                # lines with quantity == 0 are cancelled (related sol product_uom_qty is consequently set to 0)
                # repair.product_id => repair.move_id
                # move_ids.state == (done || cancel)
                # state == done
                # move_ids with quantity (LOWER or HIGHER than) product_uom_qty MUST NOT be splitted
        # Any line with quantity < product_uom_qty => Warning
        repair.move_ids.picked = True
        self.assertTrue(repair.has_uncomplete_moves)
        # LineB : no serial => ValidationError
        lot = lineB.move_line_ids.lot_id
        with self.assertRaises(UserError) as err:
            lineB.move_line_ids.lot_id = False
            repair.action_repair_done()

        # LineB with lots
        lineB.move_line_ids.lot_id = lot

        lineA.quantity = 2  # quantity = product_uom_qty
        lineC.quantity = 2  # quantity > product_uom_qty (Consumption Warning)
        lineD = self._create_simple_part_move(repair.id, 0.0)
        repair.move_ids |= lineD  # product_uom_qty = 0   : state is cancelled

        self.assertEqual(lineD.state, 'assigned')
        num_of_lines = len(repair.move_ids)
        self.assertFalse(repair.move_id)
        self.assertFalse(repair.has_uncomplete_moves)
        repair.action_repair_end()
        # Skip consumption warning
        consumption_warning = self.env['repair.consumption.warning'].create({'repair_id': repair.id})
        consumption_warning.action_confirm()
        self.assertFalse((repair.move_id | repair.move_ids).picking_id, "No picking for repair moves")
        self.assertEqual(repair.state, "done")
        done_moves = repair.move_ids - lineD
        #line a,b,c are 'done', line d is 'cancel'
        self.assertTrue(all(m.state == 'done' for m in done_moves))
        self.assertEqual(lineD.state, 'cancel')
        self.assertEqual(len(repair.move_id), 1)
        self.assertEqual(len(repair.move_ids), num_of_lines)  # No split

        # (*) -> cancel (action_repair_cancel)
            # PRE
                # state != done !-> UserError
        with self.assertRaises(UserError) as err:
            repair.action_repair_cancel()

    def test_02_repair_sale_order_binding(self):
        # Binding from SO to RO(s)
        #   On SO Confirm
        #     - Create linked RO per line (only if service_tracking == 'repair')
        #   Create Repair SOL
        #     - sol qty updated to 0 -> RO canceled (Reciprocal is true too)
        #     - sol qty back to >0 -> RO Confirmed (Reciprocal is not true)
        #   RO Parts SOL
        #     - SOL qty change is NOT propagated to RO
        #     - However, these changes FROM RO are propagated to SO
        #----------------------------------------------------------------------------------
        #  Binding from RO to SO
        so_form = Form(self.env['sale.order'])
        so_form.partner_id = self.res_partner_1
        with so_form.order_line.new() as line:
            line.product_id = self.product_order_repair
            line.product_uom_qty = 2.0
        with so_form.order_line.new() as line:
            line.display_type = 'line_section'
            line.name = 'Dummy Section'
        sale_order = so_form.save()
        order_line = sale_order.order_line[0]
        line_section = sale_order.order_line[1]
        self.assertEqual(len(sale_order.repair_order_ids), 0)
        sale_order.action_confirm()
        # Quantity set on the "create repair" product doesn't affect the number of RO created
        self.assertEqual(len(sale_order.repair_order_ids), 1)
        repair_order = sale_order.repair_order_ids[0]
        self.assertEqual(sale_order, repair_order.sale_order_id)
        self.assertEqual(repair_order.state, 'confirmed')
        order_line.product_uom_qty = 0
        self.assertEqual(repair_order.state, 'cancel')
        order_line.product_uom_qty = 1
        line_section.name = 'updated section'
        self.assertEqual(repair_order.state, 'confirmed')
        repair_order.action_repair_cancel()
        self.assertTrue(float_is_zero(order_line.product_uom_qty, 2))
        order_line.product_uom_qty = 3
        self.assertEqual(repair_order.state, 'confirmed')
        # Add RO line
        ro_form = Form(repair_order)
        with ro_form.move_ids.new() as ro_line_form:
            ro_line_form.repair_line_type = 'add'
            ro_line_form.product_id = self.product_product_11
            ro_line_form.product_uom_qty = 1
        ro_form.save()
        ro_line_0 = repair_order.move_ids[0]
        sol_part_0 = ro_line_0.sale_line_id
        self.assertEqual(float_compare(sol_part_0.product_uom_qty, ro_line_0.product_uom_qty, 2), 0)
        # chg qty in SO -> No effect on RO
        sol_part_0.product_uom_qty = 5
        self.assertNotEqual(float_compare(sol_part_0.product_uom_qty, ro_line_0.product_uom_qty, 2), 0)
        # chg qty in RO -> Update qty in SO
        ro_line_0.product_uom_qty = 3
        self.assertEqual(float_compare(sol_part_0.product_uom_qty, ro_line_0.product_uom_qty, 2), 0)
        # with/without warranty
        self.assertFalse(float_is_zero(sol_part_0.price_unit, 2))
        repair_order.under_warranty = True
        self.assertTrue(float_is_zero(sol_part_0.price_unit, 2))
        repair_order.under_warranty = False
        self.assertFalse(float_is_zero(sol_part_0.price_unit, 2))

        # stock_move transitions
        #   add -> remove -> add -> recycle -> add transitions
        ro_line_0.repair_line_type = 'remove'
        self.assertTrue(float_is_zero(sol_part_0.product_uom_qty, 2))
        ro_line_0.repair_line_type = 'add'
        self.assertEqual(float_compare(sol_part_0.product_uom_qty, ro_line_0.product_uom_qty, 2), 0)
        ro_line_0.repair_line_type = 'recycle'
        self.assertTrue(float_is_zero(sol_part_0.product_uom_qty, 2))
        ro_line_0.repair_line_type = 'add'
        self.assertEqual(float_compare(sol_part_0.product_uom_qty, ro_line_0.product_uom_qty, 2), 0)
        #   remove and recycle line : not added to SO.
        sol_count = len(sale_order.order_line)
        with ro_form.move_ids.new() as ro_line_form:
            ro_line_form.repair_line_type = 'remove'
            ro_line_form.product_id = self.product_product_12
            ro_line_form.product_uom_qty = 1
        with ro_form.move_ids.new() as ro_line_form:
            ro_line_form.repair_line_type = 'recycle'
            ro_line_form.product_id = self.product_product_13
            ro_line_form.product_uom_qty = 1
        ro_form.save()
        ro_line_1 = repair_order.move_ids[1]
        self.assertEqual(len(sale_order.order_line), sol_count)
        # remove to add -> added to SO
        ro_line_1.repair_line_type = 'add'
        sol_part_1 = ro_line_1.sale_line_id
        self.assertNotEqual(len(sale_order.order_line), sol_count)
        self.assertEqual(float_compare(sol_part_1.product_uom_qty, ro_line_1.product_uom_qty, 2), 0)
        # delete 'remove to add' line in RO -> SOL qty set to 0
        repair_order.move_ids = [(2, ro_line_1.id, 0)]
        self.assertTrue(float_is_zero(sol_part_1.product_uom_qty, 2))

        # repair_order.action_repair_end()
        #   -> order_line.qty_delivered == order_line.product_uom_qty
        #   -> "RO Lines"'s SOL.qty_delivered == move.quantity
        for line in repair_order.move_ids:
            line.quantity = line.product_uom_qty
        repair_order.action_repair_end()
        self.assertEqual(order_line.product_uom_qty, order_line.qty_delivered)
        self.assertEqual(float_compare(sol_part_0.product_uom_qty, ro_line_0.quantity, 2), 0)
        self.assertTrue(float_is_zero(sol_part_1.qty_delivered, 2))

    def test_repair_compute_uom_id(self):
        repair = self.env['repair.order'].create({
            'product_id': self.product_product_3.id,
            'picking_type_id': self.stock_warehouse.repair_type_id.id,
            'move_ids': [
                (0, 0, {
                    'repair_line_type': 'add',
                    'product_id': self.product_product_11.id,
                })
            ],
        })
        self.assertEqual(repair.uom_id, self.product_product_3.uom_id)
        self.assertEqual(repair.move_ids[0].uom_id, self.product_product_11.uom_id)

    def test_repair_compute_location(self):
        repair = self.env['repair.order'].create({
            'product_id': self.product_product_3.id,
            'picking_type_id': self.stock_warehouse.repair_type_id.id,
            'move_ids': [
                (0, 0, {
                    'repair_line_type': 'add',
                    'product_id': self.product_product_11.id,
                })
            ],
        })
        self.assertEqual(repair.location_id, self.stock_warehouse.lot_stock_id)
        self.assertEqual(repair.move_ids[0].location_id, self.stock_warehouse.lot_stock_id)
        location_dest_id = self.env['stock.location'].search([
            ('usage', '=', 'production'),
            ('company_id', '=', repair.company_id.id),
        ], limit=1)
        self.assertEqual(repair.move_ids[0].location_dest_id, location_dest_id)

    def test_no_recompute_location_when_change_user_after_confirm(self):
        user1 = self.env['res.users'].create({
            'name': 'A User',
            'login': 'a_user',
            'email': 'a@user.com',
        })
        repair_order = self._create_simple_repair_order()
        repair_order.location_id = self.stock_location_14
        repair_order.recycle_location_id = self.stock_location_14
        repair_order.action_validate()
        repair_order.user_id = user1
        self.assertEqual(repair_order.location_id, self.stock_location_14)
        self.assertEqual(repair_order.recycle_location_id, self.stock_location_14)
        repair_order.action_repair_end()
        with Form(repair_order) as ro_form:
            ro_form.user_id = user1
        self.assertEqual(repair_order.location_id, self.stock_location_14)
        self.assertEqual(repair_order.recycle_location_id, self.stock_location_14)

    def test_purchase_price_so_create_from_repair(self):
        """
        Test that the purchase price is correctly set on the SO line,
        when creating a SO from a repair order.
        """
        if not self.env['ir.module.module'].search([('name', '=', 'sale_margin'), ('state', '=', 'installed')]):
            self.skipTest("sale_margin is not installed, so there is no purchase price to test")
        self.product_product_11.standard_price = 10
        repair = self.env['repair.order'].create({
            'partner_id': self.res_partner_1.id,
            'product_id': self.product_product_3.id,
            'picking_type_id': self.stock_warehouse.repair_type_id.id,
            'move_ids': [
                (0, 0, {
                    'repair_line_type': 'add',
                    'product_id': self.product_product_11.id,
                })
            ],
        })
        repair.action_create_sale_order()
        self.assertEqual(repair.sale_order_id.order_line.product_id, self.product_product_11)
        self.assertEqual(repair.sale_order_id.order_line.purchase_price, 10)

    def test_repair_from_return(self):
        """
        create a repair order from a return delivery and ensure that the stock.move
        resulting from the repair is not associated with the return picking.
        """

        product = self.env['product.product'].create({
            'name': 'Test Product',
            'is_storable': True,
        })
        self.env['stock.quant']._update_available_quantity(product, self.stock_location_14, 1)
        picking_form = Form(self.env['stock.picking'])
        #create a delivery order
        picking_form.picking_type_id = self.stock_warehouse.out_type_id
        picking_form.partner_id = self.res_partner_1
        with picking_form.move_ids.new() as move:
            move.product_id = product
            move.product_uom_qty = 1.0
        picking = picking_form.save()
        picking.action_confirm()
        picking.action_assign()
        picking.button_validate()

        self.assertEqual(picking.state, 'done')
        # Create a return
        return_picking = picking._create_return()
        return_picking.move_ids.product_uom_qty = 1.0
        return_picking.action_assign()
        return_picking.button_validate()
        self.assertEqual(return_picking.state, 'done')

        res_dict = return_picking.action_repair_return()
        repair_form = Form.from_action(self.env, res_dict)
        repair_form.product_id = product
        # The repair needs to be saved to ensure the context is correctly set.
        repair = repair_form.save()
        repair_form = Form(repair)
        with repair_form.move_ids.new() as move:
            move.product_id = self.product_product_5
            move.product_uom_qty = 1.0
            move.quantity = 1.0
            move.repair_line_type = 'add'
        repair = repair_form.save()
        repair.action_validate()
        repair.action_repair_end()
        self.assertEqual(repair.state, 'done')
        self.assertEqual(len(return_picking.move_ids), 1, "Parts added to the repair order shoudln't be added to the return picking")
        self.assertEqual(repair.location_id, return_picking.location_dest_id, "Repair location should have defaulted to return destination location")
        self.assertEqual(repair.partner_id, return_picking.partner_id, "Repair customer should have defaulted to return customer")
        self.assertEqual(repair.picking_type_id, return_picking.picking_type_id.warehouse_id.repair_type_id)

    def test_repair_with_product_in_package(self):
        """
        Test That a repair order can be validated when the repaired product is tracked and in a package
        """
        self.product_product_3.tracking = 'serial'
        self.product_product_3.is_storable = True
        # Create two serial numbers
        sn_1 = self.env['stock.lot'].create({'name': 'sn_1', 'product_id': self.product_product_3.id})
        sn_2 = self.env['stock.lot'].create({'name': 'sn_2', 'product_id': self.product_product_3.id})

        # Create two packages
        package_1 = self.env['stock.package'].create({'name': 'Package-test-1'})
        package_2 = self.env['stock.package'].create({'name': 'Package-test-2'})

        # update the quantity of the product in the stock
        self.env['stock.quant']._update_available_quantity(self.product_product_3, self.stock_warehouse.lot_stock_id, 1, lot_id=sn_1, package_id=package_1)
        self.env['stock.quant']._update_available_quantity(self.product_product_3, self.stock_warehouse.lot_stock_id, 1, lot_id=sn_2, package_id=package_2)
        self.assertEqual(self.product_product_3.qty_available, 2)
        # create a repair order
        repair_order = self.env['repair.order'].create({
            'product_id': self.product_product_3.id,
            'uom_id': self.product_product_3.uom_id.id,
            # 'guarantee_limit': '2019-01-01',
            'location_id': self.stock_warehouse.lot_stock_id.id,
            'lot_id': sn_1.id,
            'picking_type_id': self.stock_warehouse.repair_type_id.id,
            'move_ids': [
                (0, 0, {
                    'product_id': self.product_product_5.id,
                    'product_uom_qty': 1.0,
                    'state': 'draft',
                    'repair_line_type': 'add',
                })
            ],
        })
        # Validate and complete the repair order
        repair_order.action_validate()
        self.assertEqual(repair_order.state, 'confirmed')
        repair_order.move_ids.quantity = 1
        repair_order.action_repair_end()
        self.assertEqual(repair_order.state, 'done')

    def test_sn_with_no_tracked_product(self):
        """
        Check that the lot_id field is cleared after updating the product in the repair order.
        """
        self.env.ref('base.group_user').implied_ids += (
            self.env.ref('stock.group_production_lot')
        )
        sn_1 = self.env['stock.lot'].create({'name': 'sn_1', 'product_id': self.product_storable_serial.id})
        ro_form = Form(self.env['repair.order'])
        ro_form.product_id = self.product_storable_serial
        ro_form.lot_id = sn_1
        repair_order = ro_form.save()
        ro_form = Form(repair_order)
        ro_form.product_id = self.product_storable_no
        repair_order = ro_form.save()
        self.assertFalse(repair_order.lot_id)

    def test_onchange_picking_type_id_and_name(self):
        """
        Test that when changing the picking_type_id, the name of the repair order should be changed too
        """
        stock_location_1 = self.env.ref('stock.stock_location_stock')
        stock_location_2 = stock_location_1.copy()
        picking_type_1 = self.env['stock.picking.type'].create({
            'name': 'new_picking_type_1',
            'code': 'repair_operation',
            'sequence_code': 'PT1/',
            'default_location_src_id': stock_location_1.id,
        })
        picking_type_2 = self.env['stock.picking.type'].create({
            'name': 'new_picking_type_2',
            'code': 'repair_operation',
            'sequence_code': 'PT2/',
            'default_location_src_id': stock_location_2.id,
        })
        repair_order = self.env['repair.order'].create({
            'product_id': self.product_product_3.id,
            'picking_type_id': picking_type_1.id,
        })
        part = self.env['product.product'].create({
            'name': 'Part',
            'is_storable': True,
        })
        self.env['stock.move'].create({
            'repair_line_type': 'add',
            'product_id': part.id,
            'product_uom_qty': 1,
            'repair_id': repair_order.id,
        })
        self.env['stock.quant']._update_available_quantity(part, stock_location_2, 1)
        repair_order._action_repair_confirm()
        move = repair_order.move_ids[0]
        self.assertEqual(repair_order.name, "PT1/00001")
        self.assertEqual(move.reference, "PT1/00001")
        self.assertEqual(move.location_id, stock_location_1)
        self.assertEqual(move.quantity, 0.0)
        repair_order.picking_type_id = picking_type_2
        self.assertEqual(repair_order.name, "PT2/00001")
        self.assertEqual(move.reference, "PT2/00001")
        self.assertEqual(move.location_id, stock_location_2)
        self.assertEqual(move.quantity, 1.0)
        repair_order.picking_type_id = picking_type_1
        self.assertEqual(repair_order.name, "PT1/00002")
        self.assertEqual(move.reference, "PT1/00002")
        repair_order.picking_type_id = picking_type_1
        self.assertEqual(repair_order.name, "PT1/00002")
        self.assertEqual(move.reference, "PT1/00002")

    def test_change_picking_type_and_remove_part(self):
        """Check that a part can be removed from a repair order while changing its
        operation type."""
        picking_type_2 = self.stock_warehouse.repair_type_id.copy()

        with Form(self.repair1) as ro_form:
            ro_form.picking_type_id = picking_type_2
            ro_form.move_ids.remove(0)

        self.assertEqual(self.repair1.picking_type_id, picking_type_2)
        self.assertFalse(self.repair1.move_ids)

    def test_repair_components_lots_show_in_invoice(self):
        """
        Test that the lots of the components of a repair order are shown in the invoice.
        Also checks that picking description is propogated to sales orders and invoices.
        """
        quant = self.create_quant(self.product_storable_serial, 1)
        quant.action_apply_inventory()
        repair_order = self.env['repair.order'].create({
            'product_id': self.product_product_3.id,
            'uom_id': self.product_product_3.uom_id.id,
            'partner_id': self.res_partner_12.id,
            'move_ids': [
                Command.create({
                    'product_id': self.product_storable_serial.id,
                    'product_uom_qty': 1.0,
                    'state': 'draft',
                    'repair_line_type': 'add',
                    'description_picking': 'Picking Description',
                })
            ],
        })
        repair_order.action_validate()
        repair_order.action_repair_end()
        repair_order.action_create_sale_order()
        sale_order = repair_order.sale_order_id
        sale_order.action_confirm()
        invoice = sale_order._create_invoices()
        invoice.action_post()
        res = invoice._get_invoiced_lot_values()
        self.assertEqual(len(res), 1, "The invoice should have one line")
        self.assertEqual(res[0]['product_name'], self.product_storable_serial.display_name, "The product name should be the same")
        self.assertEqual(res[0]['lot_name'], quant.lot_id.name, "The lot name should be the same")
        self.assertEqual(sale_order.order_line[0].name, 'Picking Description')
        self.assertEqual(invoice.line_ids[0].name, 'Picking Description')

    def test_create_repair_order_from_cross_company_sn(self):
        """
        Test that a repair order can be created from a cross-company SN.
        """
        sn_01 = self.env['stock.lot'].create({'name': 'sn_1', 'product_id': self.product_product_3.id})
        action = sn_01.action_lot_open_repairs()
        repair_order = self.env['repair.order'].with_context(action.get('context')).create({
            'product_id': self.product_product_3.id,
            'uom_id': self.product_product_3.uom_id.id,
            'partner_id': self.res_partner_12.id,
        })
        self.assertEqual(repair_order.company_id, self.env.company)

    def test_delivered_qty_of_generated_so(self):
        """
        Test that checks that `qty_delivered` of the generated SOL is correctly set when the repair is done.
        """
        repair_order = self._create_repair_order_with_moves_and_services()
        repair_order.action_validate()
        repair_order.action_repair_end()
        self.assertEqual(repair_order.state, 'done')
        self.assertEqual(repair_order.move_ids.quantity, 1.0)
        repair_order.action_create_sale_order()
        sale_order = repair_order.sale_order_id
        sale_order.action_confirm()
        self.assertEqual(sale_order.order_line.mapped('qty_delivered'), [1.0, 2.0])

    def test_repair_order_uncomplete_moves(self):
        """
        This test checks that the `has_uncomplete_moves` field is correctly set on a repair order.
        """
        repair_order = self.env['repair.order'].create({
            'product_id': self.product_order_repair.id,
            'uom_id': self.product_order_repair.uom_id.id,
            'partner_id': self.res_partner_1.id,
            'move_ids': [
                Command.create({
                    'product_id': self.product_product_5.id,
                    'product_uom_qty': 3.0,
                    'state': 'draft',
                    'repair_line_type': 'add',
                }),
                Command.create({
                    'product_id': self.product_product_6.id,
                    'product_uom_qty': 4.0,
                    'state': 'draft',
                    'repair_line_type': 'add',
                }),
            ],
        })
        repair_order.action_validate()
        self.assertFalse(repair_order.has_uncomplete_moves)
        repair_order.move_ids[0].quantity = 1.0
        self.assertTrue(repair_order.has_uncomplete_moves)
        repair_order.move_ids[1].quantity = 2
        self.assertTrue(repair_order.has_uncomplete_moves)
        repair_order.move_ids[0].quantity = 3.0
        repair_order.move_ids[1].quantity = 4.0
        self.assertFalse(repair_order.has_uncomplete_moves)
        repair_order.action_repair_end()

    def test_repair_final_product_generate_lot_and_serial(self):
        """
        This test checks that the product lot_id value generate on the fly.
        """
        self.stock_warehouse.repair_type_id.use_create_lots = True
        repair_order = self.env['repair.order'].create({
            'product_id': self.product_storable_lot.id,
            'uom_id': self.product_storable_lot.uom_id.id,
            'partner_id': self.res_partner_1.id,
            'move_ids': [
                Command.create({
                    'product_id': self.product_product_5.id,
                    'product_uom_qty': 3.0,
                    'state': 'draft',
                    'repair_line_type': 'add',
                }),
            ],
        })
        repair_order.action_validate()
        self.assertFalse(repair_order.lot_id.name)
        repair_order.action_generate_serial()
        self.assertTrue(repair_order.lot_id.name)

    def test_trigger_orderpoint_from_repair(self):
        """
        Test that the order point triggered by the repair order creates a move linked to a picking.
        """
        self.assertFalse(self.env['stock.move'].search([('product_id', '=', self.product_storable_no.id)]))
        route = self.env['stock.route'].create({
            'name': 'new route',
            'rule_ids': [(0, False, {
                'name': 'rule_test',
                'location_src_id': self.stock_warehouse.lot_stock_id.id,
                'location_dest_id': self.stock_location_14.id,
                'company_id': self.env.company.id,
                'action': 'pull',
                'picking_type_id': self.env.ref('stock.picking_type_in').id,
                'procure_method': 'make_to_stock'
            })],
        })
        self.env['stock.warehouse.orderpoint'].create({
            'name': 'Cake RR',
            'product_id': self.product_storable_no,
            'route_id': route.id,
            'location_id': self.stock_location_14.id,
            'product_id': self.product_storable_no.id,
            'product_min_qty': 0,
            'product_max_qty': 1,
            'trigger': 'auto'
        })
        self.product_product_3.is_storable = True
        repair_order = self.env['repair.order'].create({
            'product_id': self.product_product_3.id,
            'uom_id': self.product_product_3.uom_id.id,
            'partner_id': self.res_partner_12.id,
            'location_id': self.stock_location_14.id,
            'move_ids': [
                Command.create({
                    'product_id': self.product_storable_no.id,
                    'product_uom_qty': 1.0,
                    'state': 'draft',
                    'repair_line_type': 'add',
                })
            ],
        })
        validate_action = repair_order.action_validate()
        self.assertEqual(repair_order.state, "confirmed", 'Repair order should be in "Confirmed" state.')
        move = self.env['stock.move'].search([
            ('product_id', '=', self.product_storable_no.id),
            ('location_dest_id', '=', self.stock_location_14.id,)
        ])
        self.assertTrue(move.picking_id)
        self.assertFalse(move.repair_id)
        self.assertEqual(move.location_id, self.stock_warehouse.lot_stock_id)
        self.assertEqual(move.location_dest_id, self.stock_location_14)

    def test_open_and_create_repair_from_lot(self):
        """
        Test that the repair order can be opened from the lot and that it is created correctly.
        """
        sn_1 = self.env['stock.lot'].create({'name': 'sn_1', 'product_id': self.product_storable_serial.id})
        action = sn_1.action_lot_open_repairs()
        context = action.get('context')
        tracked_product_repair_line = self.env['product.product'].create({
            'name': 'Test Product',
            'is_storable': True,
            'tracking': 'serial',
        })
        tracked_product_sn = self.env['stock.lot'].create({'name': 'tracked_product_sn1', 'product_id': tracked_product_repair_line.id})
        repair_order = self.env['repair.order'].with_context(context).create({
            'product_id': self.product_storable_serial.id,
            'uom_id': self.product_storable_serial.uom_id.id,
            'location_id': self.stock_warehouse.lot_stock_id.id,
            'lot_id': sn_1.id,
            'picking_type_id': self.stock_warehouse.repair_type_id.id,
        })
        repair_order.with_context(context).move_ids = [Command.create({
            'product_id': tracked_product_repair_line.id,
            'product_uom_qty': 1.0,
            'repair_line_type': 'add',
            'lot_ids': [(4, tracked_product_sn.id)],
            'quantity': 1.0,
        })]
        self.assertEqual(repair_order.lot_id, sn_1)
        # duplicate the move and check that the link to the repair order is not copied
        copied_move = repair_order.move_ids.copy()
        self.assertFalse(copied_move.repair_id)

    def test_missing_production_location_raises_user_error(self):
        """
        Test that a missing production location raises a UserError when creating a warehouse.
        """
        company = Form(self.env['res.company'])
        company.name = "ELCT Co."
        company = company.save()
        # mimic missing production location with intentional misconfiguration
        prod_location = self.env['stock.location'].search([('usage', '=', 'production'), ('company_id', '=', company.id)], limit=1)
        if prod_location:
            prod_location.usage = "internal"
        with self.assertRaises(UserError):
            self.env['stock.warehouse'].sudo().create({
                'name': 'ELCT',
                'code': 'ET',
                'company_id': company.id,
            })

    def test_missing_inventory_loss_location_raises_user_error(self):
        """
        Test that a missing inventory loss location raises a UserError when creating a warehouse.
        """
        inv_locations = self.env['stock.location'].search([
            ('usage', '=', 'inventory'),
            ('company_id', '=', self.env.company.id),
        ])
        if inv_locations:
            inv_locations.write({'usage': "internal"})
        with self.assertRaises(UserError):
            self.env['stock.warehouse'].sudo().create({
                'name': 'ELCT',
                'code': 'ET',
            })

    def test_add_product_from_catalog(self):
        """Check that only consumable products are available in the catalog."""
        catalog_action = self.repair0.with_context(child_field='move_ids').action_add_from_catalog()
        domain = catalog_action.get('domain')
        self.assertEqual(self.product_order_repair.type, 'service')
        self.assertEqual(self.product_product_11.type, 'consu')
        self.assertTrue(self.product_product_11.filtered_domain(domain))
        self.assertFalse(self.product_order_repair.filtered_domain(domain))

    def test_search_date_category(self):
        """
        Test that the search_date_category field search functionality works correctly.
        """
        repair_order = self.env['repair.order'].create({
            'partner_id': self.res_partner_1.id,
            'schedule_date': fields.Datetime.now(),
            'picking_type_id': self.stock_warehouse.repair_type_id.id,
        })
        repair_order.action_validate()
        repairs = self.env['repair.order'].search([('search_date_category', 'in', ['yesterday', 'today'])])
        self.assertIn(repair_order, repairs)

    def test_sale_order_line_discount_on_repair_order(self):
        """
        Test that the discount on the sale order line created from a repair order is correctly set.
        """
        repair_order = self.repair0
        repair_order.action_create_sale_order()
        sale_line = repair_order.move_ids.sale_line_id
        sale_line.discount = 15
        repair_order.action_validate()
        repair_order.action_repair_end()
        self.assertEqual(sale_line.discount, 15)

    def test_invoice_discount_on_repair_order(self):
        """
        Test that the discount on the invoice line created from a repair order is correctly set and avoid breaking if
        discount on account.move.line is changed into a computed field.
        """
        repair_order = self.repair0
        repair_order.action_create_invoice()
        invoice_line_ids = repair_order.move_ids.invoice_line_ids
        invoice_line_ids.discount = 15
        repair_order.action_validate()
        repair_order.action_repair_end()
        self.assertEqual(invoice_line_ids.discount, 15)

    def test_repair_invoice_binding(self):
        """
        Test that the repair order is correctly linked to the invoice created directly from it.
        """
        repair_order = self._create_simple_repair_order()
        self._create_simple_part_move(repair_order.id, 2.0, product=self.product_product_11)
        self.env['stock.move'].create({
            'repair_line_type': 'remove',
            'product_id': self.product_product_12.id,
            'product_uom_qty': 1.0,
            'repair_id': repair_order.id,
        })
        self.env['stock.move'].create({
            'repair_line_type': 'recycle',
            'product_id': self.product_product_13.id,
            'product_uom_qty': 1.0,
            'repair_id': repair_order.id,
        })
        repair_order.action_validate()
        repair_order.action_repair_end()
        repair_order.action_create_invoice()
        invoice = repair_order.invoice_ids
        self.assertEqual(len(invoice), 1)
        self.assertEqual(len(invoice.invoice_line_ids), 1)
        self.assertEqual(invoice.move_type, 'out_invoice')
        repair_order.under_warranty = True
        self.assertEqual(invoice.invoice_line_ids[0].price_unit, 0)
        repair_order.under_warranty = False
        self.assertEqual(invoice.invoice_line_ids[0].price_unit, 30.0)
        invoice.action_post()  # After posting, toggling "Under Warranty" should not impact the invoice lines
        repair_order.under_warranty = True
        self.assertEqual(invoice.invoice_line_ids[0].price_unit, 30.0)

    def test_warranty_only_updates_repair_lines_of_invoice(self):
        """ Toggling "Under Warranty" must only update the invoice lines of the repair, not the
        other lines of the invoice (e.g. of another sale order invoiced together).
        """
        repair_order = self._create_repair_order_with_moves_and_services()
        repair_order.action_create_sale_order()
        other_sale_order = self.env['sale.order'].create({
            'partner_id': self.res_partner_12.id,
            'order_line': [Command.create({'product_id': self.product_product_3.id, 'price_unit': 100.0})],
        })
        (repair_order.sale_order_id | other_sale_order).action_confirm()
        repair_order.action_validate()
        invoice = (repair_order.sale_order_id | other_sale_order)._create_invoices()
        self.assertEqual(len(invoice), 1)
        part_line = invoice.invoice_line_ids.filtered(lambda line: line.product_id == self.product_product_11)
        other_line = invoice.invoice_line_ids.filtered(lambda line: line.product_id == self.product_product_3)

        repair_order.under_warranty = True
        self.assertEqual(part_line.price_unit, 0.0)
        self.assertEqual(other_line.price_unit, 100.0)
        repair_order.under_warranty = False
        self.assertEqual(part_line.price_unit, 30.0)
        self.assertEqual(other_line.price_unit, 100.0)

    def test_delete_repair_resets_outgoing_stock_moves(self):
        """
        Test that deleting draft repair order clears its outgoing stock quantities and
        related moves are unlinked
        """
        repair = self._create_simple_repair_order()
        self._create_simple_part_move(repair.id, 1.0)
        moves = repair.move_ids
        self.assertEqual(repair.state, 'draft')
        self.assertEqual(moves.state, 'draft')
        repair.unlink()
        self.assertFalse(repair.exists())
        self.assertFalse(moves.exists())

    def test_invoice_fields_propagation(self):
        repair_order = self._create_repair_order_with_moves_and_services()
        repair_order.action_create_invoice()
        invoice = repair_order.invoice_ids
        inv_part_line = invoice.invoice_line_ids.filtered(lambda l: l.product_id == self.product_product_11)
        inv_service_line = invoice.invoice_line_ids.filtered(lambda l: l.product_id == self.product_order_repair)
        price_part = inv_part_line.price_unit
        price_service = inv_service_line.price_unit

        # Initial propagation
        self.assertEqual(inv_part_line.quantity, 1)
        self.assertEqual(inv_part_line.product_uom_id, self.uom_unit)

        self.assertEqual(inv_service_line.quantity, 2)
        self.assertEqual(inv_service_line.product_uom_id, self.uom_unit)

        # Propagation after invoice creation
        repair_order.move_ids[0].write({
            'product_uom_qty': 5,
            'uom_id': self.uom_dozen.id,
        })
        repair_order.repair_service_line_ids[0].write({
            'quantity': 6,
            'uom_id': self.uom_dozen.id,
        })
        self.assertEqual(inv_part_line.quantity, 5)
        self.assertEqual(inv_part_line.product_uom_id, self.uom_dozen)
        self.assertEqual(inv_part_line.price_unit, price_part * self.uom_dozen.factor)

        self.assertEqual(inv_service_line.quantity, 6)
        self.assertEqual(inv_service_line.product_uom_id, self.uom_dozen)
        self.assertEqual(inv_service_line.price_unit, price_service * self.uom_dozen.factor)

        repair_order.move_ids[0].unlink()
        repair_order.repair_service_line_ids[0].unlink()

        self.assertEqual(inv_part_line.quantity, 0)
        self.assertEqual(inv_service_line.quantity, 0)

    def test_sale_order_fields_propagation(self):
        repair_order = self._create_repair_order_with_moves_and_services()
        repair_order.action_create_sale_order()
        sale_order = repair_order.sale_order_id
        so_part_line = sale_order.order_line.filtered(lambda l: l.product_id == self.product_product_11)
        so_service_line = sale_order.order_line.filtered(lambda l: l.product_id == self.product_order_repair)

        # Initial Propagation
        self.assertEqual(so_part_line.product_uom_qty, 1)
        self.assertEqual(so_part_line.product_uom_id, self.uom_unit)

        self.assertEqual(so_service_line.product_uom_qty, 2)
        self.assertEqual(so_service_line.product_uom_id, self.uom_unit)

        # Propagation after sale order creation
        repair_order.move_ids[0].write({
            'product_uom_qty': 10.0,
            'quantity': 10,
            'uom_id': self.uom_dozen.id,
        })
        repair_order.repair_service_line_ids[0].write({
            'quantity': 12.0,
            'uom_id': self.uom_dozen.id,
        })

        self.assertEqual(so_part_line.product_uom_qty, 10)
        self.assertEqual(so_part_line.product_uom_id, self.uom_dozen)

        self.assertEqual(so_service_line.product_uom_qty, 12)
        self.assertEqual(so_service_line.product_uom_id, self.uom_dozen)

        repair_order.move_ids[0].unlink()
        repair_order.repair_service_line_ids[0].unlink()

        self.assertEqual(so_part_line.product_uom_qty, 0)
        self.assertEqual(so_service_line.product_uom_qty, 0)

    def test_warranty_sets_repair_service_sale_order_line_price_to_zero(self):
        repair_order = self._create_repair_order_with_moves_and_services()
        repair_order.action_create_sale_order()
        repair_order.under_warranty = True

        repair_order.action_validate()
        repair_order.action_repair_end()

        self.assertEqual(repair_order.repair_service_line_ids.sale_line_id.price_unit, 0.0)

    def test_repair_order_from_sale_order_in_branch(self):
        """ The RO created on SO confirmation must belong to the SO's company, even when confirming
        from another company (e.g. a branch SO confirmed by the payment post-processing cron).
        """
        main_company = self.env.company
        branch = self.env['res.company'].create({
            'name': 'Branch Company',
            'parent_id': main_company.id,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.res_partner_1.id,
            'company_id': branch.id,
            'order_line': [Command.create({'product_id': self.product_order_repair.id})],
        })
        sale_order.with_company(main_company).action_confirm()
        self.assertEqual(sale_order.repair_order_ids.company_id, branch)

    def test_add_reference_and_remove_reference_for_repair_order(self):
        self.repair1.action_validate()
        picking_receipt = self.env['stock.picking'].create({
            'picking_type_id': self.env.ref('stock.picking_type_in').id,
            'partner_id': self.res_partner_1.id,
            'move_ids': [Command.create({
                'product_id': self.product_product_11.id,
                'product_uom_qty': 1,
            })],
        })
        picking_receipt.action_confirm()

        self.env['stock.allocation.report']._allocate_moves(
            picking_receipt.move_ids,
            self.repair1.move_ids,
        )
        self.assertEqual(picking_receipt.move_ids.reference_ids, self.repair1.move_ids.reference_ids)

        self.env['stock.allocation.report']._unallocate_moves(
            picking_receipt.move_ids,
            self.repair1.move_ids,
        )
        self.assertNotIn(picking_receipt.move_ids.reference_ids, self.repair1.move_ids.reference_ids)


@tagged('post_install', '-at_install')
class TestRepairHttp(HttpCase):

    def test_repair_without_product_in_parts(self):
        """Test that setting and unsetting a product in repair line triggers has_uncomplete_moves compute correctly."""
        self.env['res.partner'].create({'name': 'A Partner'})
        product = self.env['product.product'].create({'name': 'A Product', 'default_code': '1234'})
        repair = self.env['repair.order'].create({
            'move_ids': [Command.create({
                'product_id': product.id,
                'product_uom_qty': 1.0,
                'repair_line_type': 'add',
            })],
        })

        self.start_tour(f"/odoo/repairs/{repair.id}", "test_repair_without_product_in_parts", login='admin')
        self.assertTrue(repair.has_uncomplete_moves)
