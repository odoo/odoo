# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date, datetime, timedelta

from odoo import Command
from odoo.tests import tagged, Form
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.addons.product.tests.common import ProductVariantsCommon


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestCreatePicking(ProductVariantsCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_id = cls.env['res.partner'].create({'name': 'Wood Corner Partner'})
        cls.product_id_1 = cls.env['product.product'].create({'name': 'Large Desk'})
        cls.product_id_2 = cls.env['product.product'].create({'name': 'Conference Chair'})

        cls.user_purchase_user = mail_new_test_user(
            cls.env,
            name='Pauline Poivraisselle',
            login='pauline',
            email='pur@example.com',
            notification_type='inbox',
            groups='purchase.group_purchase_user',
        )

        cls.po_vals = {
            'partner_id': cls.partner_id.id,
            'order_line': [
                (0, 0, {
                    'name': cls.product_id_1.name,
                    'product_id': cls.product_id_1.id,
                    'product_qty': 5.0,
                    'uom_id': cls.product_id_1.uom_id.id,
                    'price_unit': 500.0,
                })],
        }

    def test_00_create_picking(self):
        """
        Check that purchase orders and receipts are properly synchronized.
        """

        # Draft purchase order created
        self.po = self.env['purchase.order'].create(self.po_vals)
        self.assertTrue(self.po, 'Purchase: no purchase order created')

        # Purchase order confirm
        self.po.button_confirm()
        self.assertEqual(self.po.state, 'purchase', 'Purchase: PO state should be "Purchase')
        self.assertEqual(self.po.incoming_picking_count, 1, 'Purchase: one picking should be created')
        self.assertEqual(len(self.po.order_line.move_ids), 1, 'One move should be created')
        # Change purchase order line product quantity
        self.po.order_line.write({'product_qty': 7.0})
        self.assertEqual(len(self.po.order_line.move_ids), 1, 'The two moves should be merged in one')

        # Validate first shipment
        receipt_1 = self.po.picking_ids[0]
        receipt_1.move_ids.picked = True
        receipt_1._action_done()
        self.assertEqual(self.po.order_line.mapped('qty_received'), [7.0], 'Purchase: all products should be received')

        # create new order line
        self.po.write({'order_line': [
            (0, 0, {
                'name': self.product_id_2.name,
                'product_id': self.product_id_2.id,
                'product_qty': 5.0,
                'uom_id': self.product_id_2.uom_id.id,
                'price_unit': 250.0,
                })]})
        self.assertEqual(self.po.incoming_picking_count, 2, 'New picking should be created')
        moves = self.po.order_line.mapped('move_ids').filtered(lambda x: x.state not in ('done', 'cancel'))
        self.assertEqual(len(moves), 1, 'One moves should have been created')
        # In second receipt, add product which is not in the PO.
        receipt_2 = self.po.picking_ids - receipt_1
        receipt_2.move_ids.quantity = 1
        receipt_2_form = Form(receipt_2)
        with receipt_2_form.move_ids.new() as move:
            move.product_id = self.product_sofa_blue
            move.quantity = 1.0
        receipt_2 = receipt_2_form.save()
        Form.from_action(self.env, receipt_2.button_validate()).save().process()
        backorder = receipt_2.backorder_ids
        receipt_type_id = self.ref('stock.picking_type_in')

        self.assertEqual(self.po.picking_ids, receipt_1 | receipt_2 | backorder)
        self.assertRecordValues(receipt_2.move_line_ids, [
            {'product_id': self.product_id_2.id, 'quantity': 1, 'picking_type_id': receipt_type_id},
            {'product_id': self.product_sofa_blue.id, 'quantity': 1, 'picking_type_id': receipt_type_id}])
        self.assertRecordValues(backorder.move_line_ids, [
            {'product_id': self.product_id_2.id, 'quantity': 4, 'picking_type_id': receipt_type_id}])

        backorder.button_validate()

        # Ensure that, after all those operations, it is still possible to create a PO
        # Need use of `Form` to ensure that all compute/onchange are working (cf commit)
        po_form = Form(self.env['purchase.order'])
        po_form.partner_id = self.po.partner_id
        with po_form.order_line.new() as po_line:
            po_line.product_id = self.product_id_2
        po = po_form.save()
        self.assertTrue(po)

    def test_extra_product_in_receipt_with_po_moves_in_backorder(self):
        """
        Add a product which is not in the PO to the receipt and receive only that one, the PO
        product going to the backorder: the extra product should still be added to the PO.
        """
        po = self.env['purchase.order'].create({
            'partner_id': self.partner_id.id,
            'order_line': [Command.create({
                'product_id': self.product_id_1.id,
                'product_qty': 1.0,
            })],
        })
        po.button_confirm()
        receipt = po.picking_ids
        receipt.move_ids.quantity = 0
        with Form(receipt) as receipt_form:
            with receipt_form.move_ids.new() as move:
                move.product_id = self.product_sofa_blue
                move.quantity = 1.0
        Form.from_action(self.env, receipt.button_validate()).save().process()

        self.assertRecordValues(po.order_line, [
            {'product_id': self.product_id_1.id, 'product_qty': 1, 'qty_received': 0},
            {'product_id': self.product_sofa_blue.id, 'product_qty': 0, 'qty_received': 1},
        ])

    def test_extra_product_first_move_of_receipt(self):
        """
        Add a product which is not in the PO to a receipt where it becomes the first move (the
        PO moves have a higher sequence): the extra product should still be added to the PO.
        """
        po = self.env['purchase.order'].create({
            'partner_id': self.partner_id.id,
            'order_line': [Command.create({'product_id': self.service_product.id, 'product_qty': 1.0, 'sequence': 10})],
        })
        po.button_confirm()
        po.order_line = [Command.create({'product_id': self.product_id_1.id, 'product_qty': 1.0, 'sequence': 11})]
        receipt = po.picking_ids
        with Form(receipt) as receipt_form:
            with receipt_form.move_ids.new() as move:
                move.product_id = self.product_sofa_blue
                move.quantity = 1.0
        receipt.button_validate()

        self.assertEqual(receipt.state, 'done')
        self.assertEqual(receipt.move_ids[0].product_id, self.product_sofa_blue)
        self.assertRecordValues(po.order_line, [
            {'product_id': self.service_product.id, 'product_qty': 1, 'qty_received': 0},
            {'product_id': self.product_id_1.id, 'product_qty': 1, 'qty_received': 1},
            {'product_id': self.product_sofa_blue.id, 'product_qty': 0, 'qty_received': 1},
        ])

    def test_01_check_double_validation(self):

        # make double validation two step
        self.env.company.write({'po_double_validation': 'two_step','po_double_validation_amount':2000.00})

        # Draft purchase order created
        self.po = self.env['purchase.order'].with_user(self.user_purchase_user).create(self.po_vals)
        self.assertTrue(self.po, 'Purchase: no purchase order created')

        # Purchase order confirm
        self.po.button_confirm()
        self.assertEqual(self.po.state, 'to approve', 'Purchase: PO state should be "to approve".')

        # PO approved by manager
        self.po.env.user.group_ids += self.env.ref("purchase.group_purchase_manager")
        self.po.button_approve()
        self.assertEqual(self.po.state, 'purchase', 'PO state should be "Purchase".')

    def test_02_check_mto_chain(self):
        """ Simulate a mto chain with a purchase order. Cancel the
        purchase order should also change the procure_method of the
        following move to MTS in order to be able to link it to a
        manually created purchase order.
        """
        stock_location = self.env.ref('stock.stock_location_stock')
        customer_location = self.env.ref('stock.stock_location_customers')
        picking_type_out = self.env.ref('stock.picking_type_out')
        picking_type_out.reservation_method = 'at_confirm'
        # route buy should be there by default
        partner = self.env['res.partner'].create({
            'name': 'Jhon'
        })

        vendor = self.env['res.partner'].create({
            'name': 'Roger'
        })

        product = self.env['product.product'].create({
            'name': 'product',
            'is_storable': True,
            'route_ids': [(4, self.ref('stock.route_warehouse0_mto')), (4, self.ref('purchase_stock.route_warehouse0_buy'))],
            'supplier_taxes_id': [(6, 0, [])],
        })

        seller = self.env['product.supplierinfo'].create({
            'product_id': product.id,
            'partner_id': partner.id,
            'price': 12.0,
        })

        customer_move = self.env['stock.move'].create({
            'location_id': stock_location.id,
            'location_dest_id': customer_location.id,
            'product_id': product.id,
            'uom_id': product.uom_id.id,
            'product_uom_qty': 100.0,
            'procure_method': 'make_to_order',
            'picking_type_id': picking_type_out.id,
        })

        customer_move._action_confirm()

        purchase_order = self.env['purchase.order'].search([('partner_id', '=', partner.id)])
        self.assertTrue(purchase_order, 'No purchase order created.')

        # Check purchase order line data.
        purchase_order_line = purchase_order.order_line
        self.assertEqual(purchase_order_line.product_id, product, 'The product on the purchase order line is not correct.')
        self.assertEqual(purchase_order_line.price_unit, seller.price, 'The purchase order line price should be the same as the seller.')
        self.assertEqual(purchase_order_line.product_qty, customer_move.product_uom_qty, 'The purchase order line qty should be the same as the move.')
        self.assertEqual(purchase_order_line.price_subtotal, 1200.0, 'The purchase order line subtotal should be equal to the move qty * seller price.')

        purchase_order.button_cancel()
        self.assertEqual(purchase_order.state, 'cancel', 'Purchase order should be cancelled.')
        self.assertEqual(customer_move.procure_method, 'make_to_stock', 'Customer move should be passed to mts.')

        purchase = purchase_order.create({
            'partner_id': vendor.id,
            'order_line': [
                (0, 0, {
                    'name': product.name,
                    'product_id': product.id,
                    'product_qty': 100.0,
                    'uom_id': product.uom_id.id,
                    'price_unit': 11.0,
                })],
        })
        self.assertTrue(purchase, 'RFQ should be created')
        purchase.button_confirm()

        picking = purchase.picking_ids
        self.assertTrue(picking, 'Picking should be created')

        # Process pickings
        picking.action_confirm()
        picking.move_ids.quantity = 100.0
        picking.move_ids.picked = True
        picking.button_validate()

        # mts move will be automatically assigned
        self.assertEqual(customer_move.state, 'assigned', 'Automatically assigned due to the incoming move makes it available.')
        self.assertEqual(self.env['stock.quant']._get_available_quantity(product, stock_location), 0.0, 'Wrong quantity in stock.')

    def test_03_uom(self):
        """ Buy a dozen of products stocked in units. Check that the quantities on the purchase order
        lines as well as the received quantities are handled in dozen while the moves themselves
        are handled in units. Edit the ordered quantities, check that the quantities are correctly
        updated on the moves. Edit the ir.config_parameter to propagate the uom of the purchase order
        lines to the moves and edit a last time the ordered quantities. Receive, check the quantities.
        """
        uom_unit = self.env.ref('uom.product_uom_unit')
        uom_dozen = self.env.ref('uom.product_uom_dozen')

        self.assertEqual(self.product_id_1.uom_id.id, uom_unit.id)

        self.env.user.group_ids += self.env.ref('uom.group_uom')

        # buy a dozen
        po_form = Form(self.env['purchase.order'])
        po_form.partner_id = self.partner_id
        with po_form.order_line.new() as po_line:
            po_line.product_id = self.product_id_1
            po_line.product_qty = 1
            po_line.uom_id = uom_dozen
        po = po_form.save()
        po.button_confirm()

        # the move should be 12 units
        # note: move.product_qty = computed field, always in the uom of the quant
        #       move.product_uom_qty = stored field representing the initial demand in move.uom_id
        move1 = po.picking_ids.move_ids.sorted()[0]
        self.assertEqual(move1.product_uom_qty, 12)
        self.assertEqual(move1.uom_id.id, uom_unit.id)
        self.assertEqual(move1.product_qty, 12)

        # edit the po line, buy 2 dozen, the move should now be 24 units
        po.order_line.product_qty = 2
        move1 = po.picking_ids.move_ids.sorted()[0]
        self.assertEqual(move1.product_uom_qty, 24)
        self.assertEqual(move1.uom_id.id, uom_unit.id)
        self.assertEqual(move1.product_qty, 24)

        # force the propagation of the uom, sell 3 dozen
        self.env['ir.config_parameter'].sudo().set_bool('stock.propagate_uom', True)
        with po_form.order_line.edit(0) as po_line:
            po_line.product_qty = 3
        po_form.save()
        move2 = po.picking_ids.move_ids.filtered(lambda m: m.uom_id.id == uom_dozen.id)
        self.assertEqual(move2.product_uom_qty, 1)
        self.assertEqual(move2.uom_id.id, uom_dozen.id)
        self.assertEqual(move2.product_qty, 12)

        # deliver everything
        move1.quantity = 24
        move1.picked = True
        move2.quantity = 1
        move2.picked = True

        po.picking_ids.button_validate()

        # check the delivered quantity
        self.assertEqual(po.order_line.qty_received, 3.0)

    def test_mtso_multi_reference_order(self):
        """ Run 2 procurements for a product at the same times then receipt them via a purchase
        order. Check the reservation search for stock move of the same procurement group in priority
        even if the stock move are in MTS. """
        partner_demo_customer = self.partner_id
        final_location = partner_demo_customer.property_stock_customer
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        mto_route = self.env.ref('stock.route_warehouse0_mto')
        mto_route.active = True
        mto_route.rule_ids.procure_method = 'mts_else_mto'
        self.product_id_1 = self.env['product.product'].create({
            'name': 'ProductA',
            'is_storable': True,
            'route_ids': [(4, self.ref('stock.route_warehouse0_mto')), (4, self.ref('purchase_stock.route_warehouse0_buy'))],
            'seller_ids': [Command.create({
                'partner_id': self.partner_id.id,
                'min_qty': 5,
                'price': 250,
            })],
        })

        ref1, ref2 = self.env['stock.reference'].create([{
            'name': 'ref 1',
        }, {
            'name': 'ref 2',
        }])

        self.env['stock.rule'].run([
            self.env['stock.rule'].Procurement(
                self.product_id_1,
                2.0,
                self.product_id_1.uom_id,
                final_location,
                'test_mtso_mts_1',
                'test_mtso_mts_1',
                warehouse.company_id,
                {
                    'warehouse_id': warehouse,
                    'reference_ids': ref1,
                },
            ),
            self.env['stock.rule'].Procurement(
                self.product_id_1,
                2.0,
                self.product_id_1.uom_id,
                final_location,
                'test_mtso_mts_2',
                'test_mtso_mts_2',
                warehouse.company_id,
                {
                    'warehouse_id': warehouse,
                    'reference_ids': ref2,
                },
            ),
        ])

        lines = self.env['purchase.order.line'].search([
            ('product_id', '=', self.product_id_1.id),
        ])
        lines.order_id.button_confirm()
        self.assertEqual(len(lines.order_id), 2)

        lines[1].move_ids.picking_id.button_validate()
        reserved_delivery = self.env['stock.move'].search([
            ('product_id', '=', self.product_id_1.id),
            ('picking_type_id', '=', self.ref('stock.picking_type_out')),
            ('state', '=', 'assigned'),
        ])
        self.assertEqual(len(reserved_delivery), 1)
        self.assertEqual(reserved_delivery.reference_ids, lines[1].order_id.reference_ids)

    def test_04_mto_multiple_po(self):
        """ Simulate a mto chain with 2 purchase order.
        Create a move with qty 1, confirm the RFQ then create a new
        move that will not be merged in the first one(simulate an increase
        order quantity on a SO). It should generate a new RFQ, validate
        and receipt the picking then try to reserve the delivery
        picking.
        """
        stock_location = self.env.ref('stock.stock_location_stock')
        customer_location = self.env.ref('stock.stock_location_customers')
        picking_type_out = self.env.ref('stock.picking_type_out')
        # route buy should be there by default
        partner = self.env['res.partner'].create({
            'name': 'Jhon'
        })

        product = self.env['product.product'].create({
            'name': 'product',
            'is_storable': True,
            'route_ids': [(4, self.ref('stock.route_warehouse0_mto')), (4, self.ref('purchase_stock.route_warehouse0_buy'))],
        })

        seller = self.env['product.supplierinfo'].create({
            'product_id': product.id,
            'partner_id': partner.id,
            'price': 12.0,
        })

        # A picking is require since only moves inside the same picking are merged.
        customer_picking = self.env['stock.picking'].create({
            'location_id': stock_location.id,
            'location_dest_id': customer_location.id,
            'partner_id': partner.id,
            'picking_type_id': picking_type_out.id,
        })

        customer_move = self.env['stock.move'].create({
            'location_id': stock_location.id,
            'location_dest_id': customer_location.id,
            'product_id': product.id,
            'uom_id': product.uom_id.id,
            'product_uom_qty': 80.0,
            'procure_method': 'make_to_order',
            'picking_id': customer_picking.id,
        })
        customer_picking.action_confirm()

        purchase_order = self.env['purchase.order'].search([('partner_id', '=', partner.id)])
        self.assertTrue(purchase_order, 'No purchase order created.')

        # Check purchase order line data.
        purchase_order_line = purchase_order.order_line
        self.assertEqual(purchase_order_line.product_id, product, 'The product on the purchase order line is not correct.')
        self.assertEqual(purchase_order_line.price_unit, seller.price, 'The purchase order line price should be the same as the seller.')
        self.assertEqual(purchase_order_line.product_qty, customer_move.product_uom_qty, 'The purchase order line qty should be the same as the move.')

        purchase_order.button_confirm()

        customer_move_2 = self.env['stock.move'].create({
            'location_id': stock_location.id,
            'location_dest_id': customer_location.id,
            'product_id': product.id,
            'uom_id': product.uom_id.id,
            'product_uom_qty': 20.0,
            'procure_method': 'make_to_order',
            'picking_id': customer_picking.id,
        })

        customer_move_2._action_confirm()

        self.assertTrue(customer_move_2.exists(), 'The second customer move should not be merged in the first.')
        self.assertEqual(sum(customer_picking.move_ids.mapped('product_uom_qty')), 100.0)

        purchase_order_2 = self.env['purchase.order'].search([('partner_id', '=', partner.id), ('state', '=', 'draft')])
        self.assertTrue(purchase_order_2, 'No purchase order created.')

        purchase_order_2.button_confirm()

        purchase_order.picking_ids.move_ids.quantity = 80.0
        purchase_order.picking_ids.move_ids.picked = True
        purchase_order.picking_ids.button_validate()

        purchase_order_2.picking_ids.move_ids.quantity = 20.0
        purchase_order_2.picking_ids.move_ids.picked = True
        purchase_order_2.picking_ids.button_validate()

        self.assertEqual(sum(customer_picking.move_ids.mapped('quantity')), 100.0, 'The total quantity for the customer move should be available and reserved.')

    def test_04_rounding(self):
        """ We set the Unit(s) rounding to 1.0 and ensure buying 1.2 units in a PO is rounded to 1.0
            at reception.
        """
        self.env['decimal.precision'].search([('name', '=', 'Product Unit')]).digits = 0
        uom_unit = self.env.ref('uom.product_uom_unit')
        self.env['decimal.precision'].search([('name', '=', 'Product Unit')]).digits = 0

        # buy a dozen
        po = self.env['purchase.order'].create(self.po_vals)

        po.order_line.product_qty = 1.2
        po.button_confirm()

        # the move should be 1.0 units
        move1 = po.picking_ids.move_ids[0]
        self.assertEqual(move1.product_uom_qty, 1.0)
        self.assertEqual(move1.uom_id.id, uom_unit.id)
        self.assertEqual(move1.product_qty, 1.0)

        # edit the po line, buy 2.4 units, the move should now be 2.0 units
        po.order_line.product_qty = 2.4
        self.assertEqual(move1.product_uom_qty, 2.0)
        self.assertEqual(move1.uom_id.id, uom_unit.id)
        self.assertEqual(move1.product_qty, 2.0)

        # deliver everything
        move1.quantity = 2.0
        move1.picked = True
        po.picking_ids.button_validate()

        # check the delivered quantity
        self.assertEqual(po.order_line.qty_received, 2.0)

    def test_05_uom_rounding(self):
        """ We set the Unit(s) and Dozen(s) rounding to 1.0 and ensure buying 1.3 dozens in a PO is
            rounded to 1.0 at reception.
        """
        self.env['decimal.precision'].search([('name', '=', 'Product Unit')]).digits = 0

        uom_unit = self.env.ref('uom.product_uom_unit')
        uom_dozen = self.env.ref('uom.product_uom_dozen')
        self.env['decimal.precision'].search([('name', '=', 'Product Unit')]).digits = 0

        # buy 1.3 dozen
        po = self.env['purchase.order'].create(self.po_vals)

        po.order_line.uom_id = uom_dozen.id
        po.order_line.product_qty = 1.3
        po.button_confirm()

        # the move should be 12.0 units
        move1 = po.picking_ids.move_ids[0]
        self.assertEqual(move1.product_uom_qty, 12.0)
        self.assertEqual(move1.uom_id.id, uom_unit.id)
        self.assertEqual(move1.product_qty, 12.0)

        # force the propagation of the uom, buy 2.6 dozen, the move 2 should have 2 dozen
        self.env['ir.config_parameter'].sudo().set_bool('stock.propagate_uom', True)
        po.order_line.product_qty = 2.6
        move2 = po.picking_ids.move_ids.filtered(lambda m: m.uom_id.id == uom_dozen.id)
        self.assertEqual(move2.product_uom_qty, 2)
        self.assertEqual(move2.uom_id.id, uom_dozen.id)
        self.assertEqual(move2.product_qty, 24)

    def create_delivery_order(self):
        stock_location = self.env.ref('stock.stock_location_stock')
        customer_location = self.env.ref('stock.stock_location_customers')
        unit = self.ref("uom.product_uom_unit")
        picking_type_out = self.env.ref('stock.picking_type_out')
        partner = self.env['res.partner'].create({'name': 'AAA', 'email': 'from.test@example.com'})

        warehouse1 = self.env.ref('stock.warehouse0')
        route_buy = warehouse1.buy_pull_id.route_id
        route_mto = warehouse1.mto_pull_id.route_id

        product = self.env['product.product'].create({
            'name': 'Usb Keyboard',
            'is_storable': True,
            'uom_id': unit,
            'route_ids': [(6, 0, [route_buy.id, route_mto.id])]
        })
        self.env['product.supplierinfo'].create({
            'product_id': product.id,
            'partner_id': partner.id,
            'price': 50,
        })

        delivery_order = self.env['stock.picking'].create({
            'location_id': stock_location.id,
            'location_dest_id': customer_location.id,
            'partner_id': partner.id,
            'picking_type_id': picking_type_out.id,
        })

        customer_move = self.env['stock.move'].create({
            'location_id': stock_location.id,
            'location_dest_id': customer_location.id,
            'product_id': product.id,
            'uom_id': product.uom_id.id,
            'product_uom_qty': 10.0,
            'procure_method': 'make_to_order',
            'picking_id': delivery_order.id,
        })

        delivery_order.action_confirm()
        # find created po the product
        purchase_order = self.env['purchase.order'].search([('partner_id', '=', partner.id)])

        return delivery_order, purchase_order

    def test_05_propagate_deadline(self):
        """ In order to check deadline date of the delivery order is changed and the planned date not."""

        # Create Delivery Order and with propagate date and minimum delta
        delivery_order, purchase_order = self.create_delivery_order()

        # check po is created or not
        self.assertTrue(purchase_order, 'No purchase order created.')

        purchase_order_line = purchase_order.order_line

        # change scheduled date of po line.
        purchase_order_line.write({'date_planned': purchase_order_line.date_planned + timedelta(days=5)})

        # Now check scheduled date and deadline of delivery order.
        self.assertNotEqual(
            purchase_order_line.date_planned, delivery_order.scheduled_date,
            'Scheduled delivery order date should not changed.')
        self.assertEqual(
            purchase_order_line.date_planned, delivery_order.date_deadline,
            'Delivery deadline date should be changed.')

    def test_07_differed_schedule_date(self):
        # Required for `reception_steps` to be visible in the view
        self.env.user.group_ids += self.env.ref('stock.group_adv_location')
        warehouse = self.env['stock.warehouse'].search([], limit=1)

        with Form(warehouse) as w:
            w.reception_steps = 'three_steps'
        po_form = Form(self.env['purchase.order'])
        po_form.partner_id = self.partner_id
        with po_form.order_line.new() as line:
            line.product_id = self.product_id_1
            line.date_planned = datetime.today()
            line.product_qty = 1.0
        with po_form.order_line.new() as line:
            line.product_id = self.product_id_1
            line.date_planned = datetime.today() + timedelta(days=7)
            line.product_qty = 1.0
        po = po_form.save()

        po.button_approve()

        po.picking_ids.move_line_ids.write({
            'quantity': 1.0,
            'picked': True
        })
        po.picking_ids.button_validate()

        pickings = self.env['stock.picking'].search([('reference_ids', '=', po.reference_ids.id)])
        for picking in pickings:
            self.assertEqual(picking.scheduled_date.date(), date.today())

    def test_update_quantity_and_return(self):
        po = self.env['purchase.order'].create(self.po_vals)

        po.order_line.product_qty = 10
        po.button_confirm()

        first_picking = po.picking_ids
        first_picking.move_ids.quantity = 5
        first_picking.move_ids.picked = True
        # create the backorder
        Form.from_action(self.env, first_picking.button_validate()).save().process()

        self.assertEqual(len(po.picking_ids), 2)

        # Create a partial return
        stock_return_picking_form = Form(
            self.env['stock.return.picking'].with_context(
                active_ids=first_picking.ids,
                active_id=first_picking.ids[0],
                active_model='stock.picking'
            )
        )
        stock_return_picking = stock_return_picking_form.save()
        stock_return_picking.product_return_moves.quantity = 2.0
        stock_return_picking_action = stock_return_picking.action_create_returns()
        return_pick = self.env['stock.picking'].browse(stock_return_picking_action['res_id'])
        return_pick.action_assign()
        return_pick.move_ids.quantity = 2
        return_pick.move_ids.picked = True
        return_pick._action_done()

        self.assertEqual(po.order_line.qty_received, 3)

        po.order_line.product_qty += 2
        backorder = po.picking_ids.filtered(lambda picking: picking.state == 'assigned')
        self.assertEqual(backorder.move_ids.product_uom_qty, 9)

    def test_08_check_update_qty_mto_chain(self):
        """ Simulate a mto chain with a purchase order. Updating the
        initial demand should also impact the initial move and the
        purchase order if it wasn't yet confirmed.
        """
        def create_run_procurement(product, product_qty, values=None):
            if not values:
                values = {
                    'warehouse_id': picking_type_out.warehouse_id,
                    'action': 'pull_push',
                    'reference_ids': reference,
                }
            return self.env['stock.rule'].run([self.env['stock.rule'].Procurement(
                product, product_qty, self.uom_unit, vendor.property_stock_customer,
                product.name, '/', self.env.company, values)
            ])

        # Prepare procurement that replicates a sale order.
        picking_type_out = self.env.ref('stock.picking_type_out')
        partner = self.env['res.partner'].create({
            'name': 'Jhon'
        })
        vendor = self.env['res.partner'].create({
            'name': 'Roger'
        })
        # This needs to be tried with MTO route activated
        self.env['stock.route'].browse(self.ref('stock.route_warehouse0_mto')).action_unarchive()
        self.env['stock.route'].browse(self.ref('stock.route_warehouse0_mto')).rule_ids.procure_method = "make_to_order"
        product = self.env['product.product'].create({
            'name': 'product',
            'is_storable': True,
            'route_ids': [(4, self.ref('stock.route_warehouse0_mto')), (4, self.ref('purchase_stock.route_warehouse0_buy'))],
            'supplier_taxes_id': [(6, 0, [])],
        })
        self.env['product.supplierinfo'].create({
            'product_id': product.id,
            'partner_id': partner.id,
            'price': 12.0,
        })

        reference = self.env['stock.reference'].create({'name': 'reference'})
        # Create initial procurement that will generate the initial move and its picking.
        create_run_procurement(product, 50, {
            'reference_ids': reference,
            'warehouse_id': picking_type_out.warehouse_id,
            'partner_id': vendor.id
        })
        customer_move = self.env['stock.move'].search([('product_id', '=', product.id)])
        purchase_order = self.env['purchase.order'].search([('partner_id', '=', partner.id)])
        self.assertTrue(purchase_order, 'No purchase order created.')

        # Check purchase order line data.
        purchase_order_line = purchase_order.order_line
        self.assertEqual(purchase_order_line.product_id, product, 'The product on the purchase order line is not correct.')
        self.assertEqual(purchase_order_line.product_qty, 50, 'The purchase order line qty should be the same as the move.')

        # Create procurement to decrease quantity in the initial move and the related RFQ.
        create_run_procurement(product, -10.00)
        self.assertEqual(customer_move.product_uom_qty, 40, 'The demand on the initial move should have been decreased when merged with the procurement.')
        self.assertEqual(purchase_order_line.product_qty, 40, 'The demand on the Purchase Order should have been decreased since it is still a RFQ.')

        # Create procurement to increase quantity on the initial move and the related RFQ.
        create_run_procurement(product, 5.00)
        self.assertEqual(customer_move.product_uom_qty, 45, 'The demand on the initial move should have been increased when merged with the procurement.')
        self.assertEqual(purchase_order_line.product_qty, 45, 'The demand on the Purchase Order should have been increased since it is still a RFQ.')

        purchase_order.button_confirm()
        # Create procurement to decrease quantity in the initial move but not the confirmed PO.
        create_run_procurement(product, -10.00)
        self.assertEqual(customer_move.product_uom_qty, 35, 'The demand on the initial move should have been decreased when merged with the procurement.')
        self.assertEqual(purchase_order_line.product_qty, 45, 'The demand on the Purchase Order should not have been decreased since it is has been confirmed.')
        purchase_orders = self.env['purchase.order'].search([('partner_id', '=', partner.id)])
        self.assertEqual(len(purchase_orders), 1, 'No RFQ should have been created for a negative demand')

        # Create procurement to increase quantity on the initial move that will create a new move and a new RFQ for missing demand.
        create_run_procurement(product, 5.00)
        self.assertEqual(customer_move.product_uom_qty, 35, 'The demand on the initial move should not have been increased since it should be a new move.')
        self.assertEqual(purchase_order_line.product_qty, 45, 'The demand on the Purchase Order should not have been increased since it is has been confirmed.')
        purchase_orders = self.env['purchase.order'].search([('partner_id', '=', partner.id)])
        self.assertEqual(len(purchase_orders), 2, 'A new RFQ should have been created for missing demand.')

    def test_update_qty_purchased(self):
        """
            Test that the price unit in the purchase order line and the move is updated
            according to the pricelist defined in the product, and that the "stock.moves"
            are merged correctly when changing the qty purchased.
        """
        # add vendor to the product
        self.product_id_1.seller_ids = [(0, 0, {
            'partner_id': self.partner_id.id,
            'min_qty': 10,
            'price': 15,
        })]

        # Create PO
        po_form = Form(self.env['purchase.order'])
        po_form.partner_id = self.partner_id
        with po_form.order_line.new() as po_line:
            po_line.product_id = self.product_id_1
            po_line.product_qty = 10
        purchase_order = po_form.save()

        # Confirm Purchase order
        purchase_order.button_confirm()
        # Check purchase order state, it should be "purchase".
        self.assertEqual(purchase_order.state, 'purchase', 'Purchase order should be in purchase state.')
        # Make sure that picking has been created
        self.assertEqual(len(purchase_order.picking_ids), 1)
        # check that the price list has been applied
        self.assertEqual(purchase_order.order_line.price_unit, 15)
        self.assertEqual(purchase_order.picking_ids.move_ids.price_unit, 15)
        # update the product qty purchased
        with po_form.order_line.edit(0) as po_line:
            po_line.product_qty = 9
        purchase_order = po_form.save()
        # verify that the move for the decreased qty has been merged with the initial move
        self.assertEqual(len(purchase_order.picking_ids), 1)
        self.assertEqual(len(purchase_order.picking_ids.move_ids), 1)
        # check that the price has been updated in the purchase order line and in the stock.move
        self.assertEqual(purchase_order.order_line.price_unit, 0)
        self.assertEqual(purchase_order.picking_ids.move_ids.price_unit, 0)

    def test_update_qty_on_confirmed_po(self):
        """ A PO is confirmed with an Expected Arrival in 8 days. Decreasing and increasing the
        ordered quantity updates the receipt move, whose deadline stays on the Promised Date.
        """
        date_promised = datetime.today().replace(microsecond=0) + timedelta(days=8)
        purchase_order = self.env['purchase.order'].create({
            'partner_id': self.partner_id.id,
            'order_line': [Command.create({'product_id': self.product_id_1.id, 'product_qty': 3.0, 'date_planned': date_promised})],
        })
        purchase_order.button_confirm()

        with Form(purchase_order) as po_form:
            with po_form.order_line.edit(0) as line:
                line.product_qty = 2.0
        self.assertRecordValues(purchase_order.picking_ids.move_ids, [{'product_uom_qty': 2.0, 'date_deadline': date_promised}])

        with Form(purchase_order) as po_form:
            with po_form.order_line.edit(0) as line:
                line.product_qty = 5.0
        self.assertRecordValues(purchase_order.picking_ids.move_ids, [{'product_uom_qty': 5.0, 'date_deadline': date_promised}])

    def test_return_to_vendor_multi_step(self):
        self.env.user.group_ids += self.env.ref('stock.group_stock_multi_locations')
        self.env.user.group_ids += self.env.ref('stock.group_adv_location')
        warehouse = self.env['stock.warehouse'].search([], limit=1)

        with Form(warehouse) as w:
            w.reception_steps = 'three_steps'

        vendor_returns_loc = self.env['stock.location'].create({
            'name': 'Vendor returns processing',
            'usage': 'internal',
            'location_id': warehouse.view_location_id.id,
        })

        self.env['stock.rule'].create({
            'name': 'Vendor returns',
            'route_id': warehouse.reception_route_id.id,
            'location_dest_id': self.env.ref('stock.stock_location_suppliers').id,
            'location_src_id': vendor_returns_loc.id,
            'action': 'push',
            'auto': 'manual',
            'picking_type_id': self.env.ref('stock.picking_type_out').id,
        })

        po_form = Form(self.env['purchase.order'])
        po_form.partner_id = self.partner_id
        with po_form.order_line.new() as line:
            line.product_id = self.product_id_1
            line.product_qty = 10
        po = po_form.save()
        po.button_approve()
        first_picking = po.picking_ids
        first_picking.move_ids.quantity = 10
        first_picking.move_ids.picked = True
        first_picking.button_validate()
        second_picking = first_picking.move_ids.move_dest_ids.picking_id
        second_picking.move_ids.quantity = 10
        second_picking.move_ids.picked = True
        second_picking.button_validate()

        self.assertEqual(po.order_line.qty_received, 10)

        stock_return_picking_form = Form(
            self.env['stock.return.picking'].with_context(
                active_ids=second_picking.ids,
                active_id=second_picking.ids[0],
                active_model='stock.picking'
            )
        )
        stock_return_picking_form.product_return_moves._records[0]['quantity'] = 2
        stock_return_picking = stock_return_picking_form.save()
        stock_return_picking_action = stock_return_picking.action_create_returns()
        return_pick = self.env['stock.picking'].browse(stock_return_picking_action['res_id'])
        return_pick.action_assign()
        return_pick.location_dest_id = vendor_returns_loc
        return_pick.move_ids.quantity = 2
        return_pick.move_ids.picked = True
        return_pick._action_done()
        push_pick = return_pick.move_ids.move_dest_ids.picking_id
        push_pick.action_assign()
        push_pick.move_ids.quantity = 2
        push_pick.move_ids.picked = True
        push_pick._action_done()

        self.assertEqual(po.order_line.qty_received, 8)
        self.assertEqual(push_pick.partner_id, po.partner_id)

    def test_create_return_exchange_with_no_picking_origin(self):
        """ Test that we can create a return exchange with no picking origin """

        self.product_id_2.seller_ids = [(0, 0, {
            'partner_id': self.partner_id.id,
            'price': 10,
        })]
        stock_picking = self.env['stock.picking'].create({
            'location_id': self.env.ref('stock.stock_location_suppliers').id,
            'location_dest_id': self.env.ref('stock.stock_location_stock').id,
            'picking_type_id': self.env.ref('stock.picking_type_out').id,
            'move_ids': [(0, 0, {
                'product_id': self.product_id_2.id,
                'product_uom_qty': 10,
                'uom_id': self.product_id_2.uom_id.id,
                'location_id': self.env.ref('stock.stock_location_suppliers').id,
                'location_dest_id': self.env.ref('stock.stock_location_stock').id,
            })]
        })
        stock_picking.button_validate()

        stock_return_picking = self.env['stock.return.picking'].with_context(
            active_ids=stock_picking.ids, active_id=stock_picking.ids[0], active_model='stock.picking').create({})

        stock_return_picking.product_return_moves.quantity = 1.0
        res = stock_return_picking.action_create_exchanges()
        exchange_return_picking = self.env['stock.picking'].browse(res['res_id'])

        self.assertTrue(exchange_return_picking)
        self.assertEqual(exchange_return_picking.origin, 'Return of ' + stock_picking.name)

    def test_po_with_return_for_exchange_shows_3_transfers(self):
        po = self.env['purchase.order'].create(self.po_vals)
        po.button_confirm()

        stock_picking = po.picking_ids
        stock_picking.button_validate()

        return_picking_wizard = self.env['stock.return.picking'].with_context(
            active_ids=stock_picking.ids, active_id=stock_picking.id, active_model='stock.picking'
        ).create({})

        return_picking_wizard.product_return_moves.quantity = 1.0
        return_picking_wizard.action_create_exchanges()

        self.assertEqual(
            po.incoming_picking_count, 3,
            'All 3 transfers (orig, return, exchange) should be associated with the PO.'
        )

        picking_type_out = self.env.ref('stock.picking_type_out')
        picking_type_in = self.env.ref('stock.picking_type_in')

        # Orig: receipt for 5 items
        self.assertEqual(po.picking_ids[0].picking_type_id, picking_type_in)
        self.assertEqual(po.picking_ids[0].move_ids.quantity, 5)
        # Return: delivery for 1 item
        self.assertEqual(po.picking_ids[1].picking_type_id, picking_type_out)
        self.assertEqual(po.picking_ids[1].move_ids.quantity, 1)
        # Exchange: receipt for 1 item
        self.assertEqual(po.picking_ids[2].picking_type_id, picking_type_in)
        self.assertEqual(po.picking_ids[2].move_ids.quantity, 1)

    def test_move_description(self):
        """
        Test that the pol description is correctly propagated to the move description
        """
        product_matrix_installed = 'purchase_product_matrix' in self.env['ir.module.module']._installed()
        # product with all description items: vendor product name, vendor product code, receipt description, purchase description, attribute variant value, attribute no variant value
        attribute_vals = [{
            'attribute_id': self.color_attribute.id,
            'value_ids': [Command.set(self.color_attribute.value_ids.ids)],
        }]
        if product_matrix_installed:
            attribute_vals.append({
                'attribute_id': self.no_variant_attribute.id,
                'value_ids': [Command.set(self.no_variant_attribute.value_ids.ids)],
            })
        product_with_description = self.env['product.template'].create({
            'name': 'Product with description',
            'description_pickingin': 'Receive with care',
            'description_purchase': 'Purchase description',
            'seller_ids': [Command.create({
                'partner_id': self.partner_id.id,
                'product_name': 'ABC',
                'product_code': '123',
                'min_qty': 1,
                'price': 1,
            })],
            'attribute_line_ids': [
                Command.create(val) for val in attribute_vals
            ]
        })
        po = self.env['purchase.order'].create({
            'partner_id': self.partner_id.id,
            'order_line': [Command.create({
                    'product_id': product_with_description.product_variant_ids.filtered(lambda p: p.product_template_attribute_value_ids.name == 'red').id,
                    'product_no_variant_attribute_value_ids': product_matrix_installed and [Command.set(product_with_description.attribute_line_ids[1].product_template_value_ids[0].ids)],
                    'product_qty': 1,
                }),
            ]
        })
        self.assertEqual(po.order_line.name, '[123] ABC (red)\nPurchase description' + ('\nNo variant: extra' if product_matrix_installed else ''))
        po.order_line.name += '\nRandom purchase notes'
        po.button_confirm()
        self.assertEqual(po.picking_ids.move_ids.description_picking, ('No variant: extra\n' if product_matrix_installed else '') + '[123] ABC\nReceive with care')

    def test_receipt_return_type_change_qty_received(self):
        """
        Purchase, receive and return 1 unit of a product. Change the return operation type to be a delivery
        in one step. Check that the qty_received is udpated accordingly.
        """
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        warehouse.delivery_steps = 'pick_ship'
        warehouse.in_type_id.return_picking_type_id = warehouse.pick_type_id

        po = self.env['purchase.order'].create({
            'partner_id': self.partner_id.id,
            'order_line': [Command.create({
                'product_id': self.product_id_1.id,
                'product_qty': 1.0,
                'uom_id': self.product_id_1.uom_id.id,
                'price_unit': 100.0,
            })],
        })
        po.button_confirm()
        receipt = po.picking_ids
        receipt.move_ids.quantity = 1.0
        receipt.button_validate()
        self.assertEqual(po.order_line.qty_received, 1.0)

        return_wizard = self.env['stock.return.picking'].with_context(
            active_ids=receipt.ids,
            active_id=receipt.id,
            active_model='stock.picking',
        ).create({})
        return_wizard.product_return_moves.quantity = 1.0
        res = return_wizard.action_create_returns()
        return_pick = self.env['stock.picking'].browse(res['res_id'])
        return_pick.picking_type_id = warehouse.out_type_id
        return_pick.move_ids.quantity = 1.0
        return_pick.button_validate()

        self.assertEqual(po.order_line.qty_received, 0.0)

    def test_average_cost_updated_after_po_with_discount(self):
        """
        Check the product price update from receiving discounted goods.
        """
        self.env['product.value'].search([('product_id', '=', self.product_id_1.id)]).unlink()
        self.product_id_1.categ_id = self.env['product.category'].create({
            'name': 'average',
            'property_cost_method': 'average',
        })
        self.product_id_1.seller_ids = [Command.create({
            'partner_id': self.partner_id.id,
            'min_qty': 10,
            'price': 500.0,
            'discount': 10,
        })]
        po = self.env['purchase.order'].create(self.po_vals)  # create a PO for 5 units
        po.button_confirm()
        with Form(po) as po_form:
            with po_form.order_line.edit(0) as po_line:
                po_line.product_qty = 10.0
        po.picking_ids.button_validate()
        # Update the quantity to 10 to trigger the discount
        self.assertEqual(self.product_id_1.standard_price, 450.0)

    def test_new_po_line_follows_picking_destination(self):
        """ When the destination location of the receipt is changed, a product
        added afterwards on the PO must generate a move going to the new
        destination location of the receipt. """
        po = self.env['purchase.order'].create(self.po_vals)
        po.button_confirm()
        receipt = po.picking_ids
        self.assertEqual(len(receipt), 1)

        new_location = self.env['stock.location'].create({
            'name': 'Shelf 1',
            'location_id': receipt.location_dest_id.id,
        })
        receipt.location_dest_id = new_location
        self.assertEqual(receipt.move_ids.location_dest_id, new_location)

        po.order_line = [Command.create({
            'product_id': self.product_id_2.id,
            'product_qty': 3.0,
            'price_unit': 100.0,
        })]
        self.assertEqual(po.picking_ids, receipt, 'No new receipt should be created')
        new_move = po.order_line.filtered(lambda l: l.product_id == self.product_id_2).move_ids
        self.assertEqual(len(new_move), 1)
        self.assertEqual(new_move.picking_id, receipt)
        self.assertEqual(new_move.location_dest_id, new_location)

    def test_duplicate_move_description(self):
        """ Ensure the vendor reference appears only once in the description. """

        self.product_id_1.update({
            "seller_ids": [Command.create({
                "partner_id": self.partner_id.id,
                "min_qty": 4,
                "price": 35,
                "product_name": "Product 1",
                "product_code": "P01"
            })]
        })

        po = self.env["purchase.order"].create({
            "partner_id": self.partner_id.id,
            "order_line": [Command.create({
                "product_id": self.product_id_1.id,
                "product_qty": 4.0,
                "price_unit": 35.0,
            })]
        })

        po.button_confirm()
        move = po.picking_ids.move_ids

        self.assertEqual(move.description_picking, "[P01] Product 1", f'The vendor reference "{move.description_picking}" is not the expected one.')

    def test_receipt_empty_list_help_purchase_orders_button(self):
        """ The "Purchase Orders" button of the empty receipts list must only be
        shown to users having access to the Purchase app. """
        stock_user = mail_new_test_user(self.env, login='stock_user_no_purchase', groups='stock.group_stock_user')
        Picking = self.env['stock.picking'].with_context(restricted_picking_type_code='incoming')
        self.assertNotIn('purchase.purchase_form_action', Picking.with_user(stock_user).get_empty_list_help(''))
        self.assertIn('purchase.purchase_form_action', Picking.with_user(self.user_purchase_user).get_empty_list_help(''))

    def test_add_line_to_confirmed_po_with_wave_receipt(self):
        """ A line added to a confirmed PO must not be received in a receipt
        that belongs to a wave transfer. """
        if self.env['ir.module.module']._get('stock_picking_batch').state != 'installed':
            self.skipTest("stock_picking_batch module is required for this test")
        po = self.env['purchase.order'].create({
            'partner_id': self.partner_id.id,
            'order_line': [
                Command.create({'product_id': self.product_id_1.id, 'product_qty': 1.0}),
                Command.create({'product_id': self.product_id_2.id, 'product_qty': 1.0}),
            ],
        })
        po.button_confirm()
        receipt = po.picking_ids
        # Only the first product goes to a wave: it is split from the receipt
        po.order_line[0].move_ids.move_line_ids._add_to_wave()  # noqa: OLS03028 (test skipped if stock_picking_batch is not installed)
        # Purchase users have no access to the waves
        self.env.invalidate_all()
        po.with_user(self.user_purchase_user).order_line = [Command.create({'product_id': self.product.id, 'product_qty': 1.0})]
        self.assertEqual(po.order_line[2].move_ids.picking_id, receipt)

        # The whole receipt goes to a wave: a new receipt is needed
        receipt.move_line_ids._add_to_wave()  # noqa: OLS03028 (test skipped if stock_picking_batch is not installed)
        po.order_line = [Command.create({'product_id': self.product_id_1.id, 'product_qty': 1.0})]
        self.assertRecordValues(po.order_line[3].move_ids.picking_id, [{'batch_id': False}])
