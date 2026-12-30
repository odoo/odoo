from dateutil.relativedelta import relativedelta
from freezegun import freeze_time

from odoo import fields
from odoo.fields import Command
from odoo.addons.pos_stock.tests.common import CommonPosStockTest


class TestPosStockFlow(CommonPosStockTest):

    _test_user_groups = None  # FIXME list needed groups

    def test_order_to_picking(self):
        """
            In order to test the Point of Sale in module, I will do three orders
            from the sale to the payment, invoicing + picking, but will only
            check the picking consistency in the end.

            TODO: Check the negative picking after changing the picking relation
            to One2many (also for a mixed use case), check the quantity, the
            locations and return picking logic
        """
        order_1, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_jcb.id,
                'pricelist_id': self.partner_jcb.property_product_pricelist.id,
            },
            'line_data': [
                {'product_id': self.twenty_dollars_with_15_incl.product_variant_id.id},
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.credit_payment_method.id, 'amount': 30},
            ],
        })
        order_2, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_lowe.id,
                'pricelist_id': self.partner_lowe.property_product_pricelist.id,
            },
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id},
                {'product_id': self.twenty_dollars_with_15_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.credit_payment_method.id, 'amount': 30},
            ],
        })
        order_3, order_refund_3 = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_vlst.id,
                'pricelist_id': self.partner_vlst.property_product_pricelist.id,
            },
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id},
                {'product_id': self.twenty_dollars_with_15_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 30},
            ],
            'refund_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': -30},
            ],
        })

        self.assertEqual(order_1.state, 'paid', 'Order should be in paid state.')
        self.assertEqual(order_1.picking_ids[0].state, 'done')
        self.assertEqual(order_1.picking_ids[0].move_ids.mapped('state'), ['done', 'done'])
        self.assertEqual(order_2.state, 'paid', 'Order should be in paid state.')
        self.assertEqual(order_2.picking_ids[0].state, 'done')
        self.assertEqual(order_2.picking_ids[0].move_ids.mapped('state'), ['done', 'done'])
        self.assertEqual(order_3.state, 'paid', 'Order should be in paid state.')
        self.assertEqual(order_3.picking_ids[0].state, 'done')
        self.assertEqual(order_3.picking_ids[0].move_ids.mapped('state'), ['done', 'done'])

        order_refund_3.action_pos_order_invoice()
        legal_documents = order_refund_3.account_move._get_invoice_legal_documents('pdf', allow_fallback=True)
        self.assertEqual(len(legal_documents), 1)
        invoice_pdf_content = legal_documents[0]['content'].decode()
        self.assertTrue("Paid on" in invoice_pdf_content)
        self.assertEqual(order_refund_3.picking_count, 1)
        self.pos_config_usd.current_session_id.close_session_from_ui()

    def test_order_to_picking02(self):
        """
            This test is similar to test_order_to_picking except that this time,
            there are two products:
                - One tracked by lot (ten_dollars_with_10_incl)
                - One untracked (twenty_dollars_with_15_incl)
                - Both are in a sublocation of the main warehouse
        """
        wh_location = self.company_data['default_warehouse'].lot_stock_id
        shelf1_location = self.env['stock.location'].create({
            'name': 'shelf1',
            'usage': 'internal',
            'location_id': wh_location.id,
        })
        self.ten_dollars_with_10_incl.product_variant_id.tracking = 'lot'
        self.twenty_dollars_with_15_incl.product_variant_id.is_storable = True
        lot = self.env['stock.lot'].create({
            'name': 'SuperLot',
            'product_id': self.ten_dollars_with_10_incl.product_variant_id.id,
        })

        quantity_1 = self.env['stock.quant']._update_available_quantity(
            self.ten_dollars_with_10_incl.product_variant_id, shelf1_location, 2, lot_id=lot)
        quantity_2 = self.env['stock.quant']._update_available_quantity(
            self.twenty_dollars_with_15_incl.product_variant_id, shelf1_location, 2)

        self.assertEqual(quantity_1[0], 2)
        self.assertEqual(quantity_2[0], 2)
        self.pos_config_usd.open_ui()
        self.pos_config_usd.current_session_id.update_stock_at_closing = False
        order, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_manv.id,
                'pricelist_id': self.partner_manv.property_product_pricelist.id,
            },
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id},
                {'product_id': self.twenty_dollars_with_15_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 30},
            ],
        })

        self.assertEqual(order.state, 'paid')
        tracked_line = self.env['stock.move.line'].search(
            [('product_id', '=', self.ten_dollars_with_10_incl.product_variant_id.id)])
        untracked_line = order.picking_ids.move_line_ids - tracked_line
        self.assertEqual(tracked_line.lot_id, lot)
        self.assertFalse(untracked_line.lot_id)
        self.assertEqual(tracked_line.location_id, shelf1_location)
        self.assertEqual(untracked_line.location_id, shelf1_location)

        res = order.action_pos_order_invoice()
        invoice_test = self.env['account.move'].browse(res['res_id'])
        self.assertTrue(invoice_test.pos_order_ids.display_name in invoice_test.ref)
        self.pos_config_usd.current_session_id.close_session_from_ui()

    def test_order_to_invoice_uses_correct_shipping_address(self):
        """
        Test that invoice created from POS uses the correct shipping address
        same as selected in the POS order.
        """
        _, delivery2 = self.env["res.partner"].create([{
                'name': f"Delivery Address {i + 1}",
                'type': 'delivery',
                'parent_id': self.partner.id,
            } for i in range(2)]
        )

        self.pos_config_eur.open_ui()
        current_session = self.pos_config_eur.current_session_id
        untax, tax = self.compute_tax(self.product, 100, 1)

        pos_order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': delivery2.id,
            'pricelist_id': self.partner.property_product_pricelist.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.product.id,
                'price_unit': 100,
                'qty': 1.0,
                'tax_ids': [(6, 0, self.product.taxes_id.ids)],
                'price_subtotal': untax,
                'price_subtotal_incl': untax + tax,
            })],
            'amount_tax': tax,
            'amount_total': untax + tax,
            'amount_paid': 0.0,
            'amount_return': 0.0,
        })

        pos_order.action_pos_order_invoice()
        invoice = pos_order.account_move

        self.assertEqual(
            invoice.partner_shipping_id.id,
            delivery2.id,
            "The shipping address should be 'Delivery Address 2' as selected in the POS order."
        )

    def test_order_multi_step_route(self):
        """
            Test that orders in sessions with "Ship Later" enabled and
            "Specific Route" set to a multi-step (2/3) route can be validated.
            This config implies multiple picking types and multiple move_lines.
        """
        self.ten_dollars_with_10_incl.product_variant_id.write({
            'tracking': 'lot',
            'is_storable': True,
        })
        self.twenty_dollars_with_10_incl.product_variant_id.write({
            'tracking': 'lot',
            'is_storable': True,
        })
        twenty_dollars_lot = self.env['stock.lot'].create({
            'name': '80085',
            'product_id': self.twenty_dollars_with_10_incl.product_variant_id.id,
        })
        stock_location = self.company_data['default_warehouse'].lot_stock_id
        stock_quantity = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.twenty_dollars_with_10_incl.product_variant_id.id,
            'inventory_quantity': 1,
            'location_id': stock_location.id,
            'lot_id': twenty_dollars_lot.id
        })
        stock_quantity.action_apply_inventory()
        warehouse_id = self.company_data['default_warehouse']
        warehouse_id.delivery_steps = 'pick_ship'

        self.pos_config_usd.write({
            'ship_later': True,
            'warehouse_id': warehouse_id.id,
            'route_id': warehouse_id.route_ids[-1].id,
        })

        self.pos_config_usd.open_ui()
        self.pos_config_usd.current_session_id.update_stock_at_closing = False
        order, _ = self.create_backend_pos_order({
            'order_data': {
                'shipping_date': fields.Date.today(),
                'partner_id': self.partner_mobt.id,
                'pricelist_id': self.partner_mobt.property_product_pricelist.id,
            },
            'line_data': [
                {
                    'product_id': self.ten_dollars_with_10_incl.product_variant_id.id,
                    'pack_lot_ids': [[0, 0, {'lot_name': '80085'}]],
                },
                {
                    'product_id': self.twenty_dollars_with_10_incl.product_variant_id.id,
                    'pack_lot_ids': [[0, 0, {'lot_name': '80085'}]],
                },
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 30},
            ],
        })
        picking_mls_no_stock = order.picking_ids.move_line_ids.filtered(
            lambda l: l.product_id.id == self.ten_dollars_with_10_incl.product_variant_id.id)
        picking_mls_stock = order.picking_ids.move_line_ids.filtered(
            lambda l: l.product_id.id == self.twenty_dollars_with_10_incl.product_variant_id.id)
        self.assertEqual(order.state, 'paid')
        self.assertEqual(len(picking_mls_no_stock), 0)
        self.assertEqual(len(picking_mls_stock), 1)
        self.assertEqual(len(order.picking_ids.picking_type_id), 1)

    def test_sale_order_postponed_invoicing_anglosaxon(self):
        """ Test the flow of creating an invoice later, after the POS session has been closed and everything has been processed
        in the case of anglo-saxon accounting.
        """
        self.env.company.anglo_saxon_accounting = True
        self.env.company.point_of_sale_update_stock_quantities = 'closing'
        order, _ = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.twenty_dollars_with_15_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 20.0},
            ],
        })
        self.pos_config_usd.current_session_id.close_session_from_ui()
        with freeze_time('2020-01-03'):
            order.partner_id = self.partner_stva.id
            order.action_pos_order_invoice()

        picking_ids = order.session_id.picking_ids
        self.assertEqual(sum(picking_ids.move_line_ids.mapped('quantity')), 1)

    def test_tracked_product_with_owner(self):
        self.stock_location = self.company_data['default_warehouse'].lot_stock_id
        self.ten_dollars_with_10_incl.product_variant_id.write({
            'tracking': 'serial',
            'is_storable': True,
        })
        lot1 = self.env['stock.lot'].create({
            'name': '1001',
            'product_id': self.ten_dollars_with_10_incl.product_variant_id.id,
        })
        self.env['stock.quant']._update_available_quantity(
            self.ten_dollars_with_10_incl.product_variant_id,
            self.stock_location,
            1, lot_id=lot1, owner_id=self.partner_adgu)

        # create pos order with the two SN created before
        self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_adgu.id,
                'pricelist_id': self.pos_config_usd.pricelist_id.id,
            },
            'line_data': [
                {
                    'product_id': self.ten_dollars_with_10_incl.product_variant_id.id,
                    'pack_lot_ids': [[0, 0, {'lot_name': lot1.name}]],
                },
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 10},
            ],
        })
        current_session = self.pos_config_usd.current_session_id
        current_session.close_session_from_ui()
        self.assertEqual(current_session.picking_ids.move_line_ids.owner_id.id, self.partner_adgu.id)

    def test_multi_exp_account_real_time(self):
        self.real_time_categ = self.env['product.category'].create({
            'name': 'test category',
            'parent_id': False,
            'property_cost_method': 'fifo',
            'property_valuation': 'real_time',
        })
        self.account1 = self.env['account.account'].create({
            'name': 'Account 1',
            'code': 'AC1',
            'account_type': 'expense',
        })
        self.account2 = self.env['account.account'].create({
            'name': 'Account 2',
            'code': 'AC2',
            'account_type': 'expense',
        })
        self.ten_dollars_with_15_incl.write({
            'is_storable': True,
            'categ_id': self.real_time_categ.id,
            'property_account_expense_id': self.account1.id,
            'property_account_income_id': self.account1.id,
        })
        self.twenty_dollars_with_15_incl.write({
            'is_storable': True,
            'categ_id': self.real_time_categ.id,
            'property_account_expense_id': self.account2.id,
            'property_account_income_id': self.account2.id,
        })
        order, _ = self.create_backend_pos_order({
            'order_data': {
                'pricelist_id': self.pos_config_usd.pricelist_id.id,
                'partner_id': self.partner_adgu.id,
                'shipping_date': fields.Date.today(),
            },
            'line_data': [
                {'product_id': self.ten_dollars_with_15_incl.product_variant_id.id},
                {'product_id': self.twenty_dollars_with_15_incl.product_variant_id.id},
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 30},
            ],
        })

        self.pos_config_usd.current_session_id.close_session_from_ui()
        order.picking_ids._action_done()
        self.assertEqual(len(order.picking_ids.move_ids), 2)

    def test_order_different_lots(self):
        self.pos_config_usd.open_ui()
        self.stock_location = self.company_data['default_warehouse'].lot_stock_id
        self.ten_dollars_with_10_incl.product_variant_id.write({
            'tracking': 'lot',
            'is_storable': True,
        })

        lot_1 = self.env['stock.lot'].create({
            'name': '1001',
            'product_id': self.ten_dollars_with_10_incl.product_variant_id.id,
        })
        lot_2 = self.env['stock.lot'].create({
            'name': '1002',
            'product_id': self.ten_dollars_with_10_incl.product_variant_id.id,
        })

        stock_quant_1 = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.ten_dollars_with_10_incl.product_variant_id.id,
            'inventory_quantity': 5,
            'location_id': self.stock_location.id,
            'lot_id': lot_1.id
        })
        stock_quant_1.action_apply_inventory()
        stock_quant_2 = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.ten_dollars_with_10_incl.product_variant_id.id,
            'inventory_quantity': 5,
            'location_id': self.stock_location.id,
            'lot_id': lot_2.id
        })
        stock_quant_2.action_apply_inventory()
        self.assertEqual(stock_quant_1.quantity, 5)
        self.assertEqual(stock_quant_2.quantity, 5)
        order, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_adgu.id,
                'pricelist_id': self.pos_config_usd.pricelist_id.id,
            },
            'line_data': [{
                    'product_id': self.ten_dollars_with_10_incl.product_variant_id.id,
                    'pack_lot_ids': [[0, 0, {'lot_name': '1001'}]],
                    'qty': 1,
                }, {
                    'product_id': self.ten_dollars_with_10_incl.product_variant_id.id,
                    'pack_lot_ids': [[0, 0, {'lot_name': '1002'}]],
                    'qty': 2,
                },
            ],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 30},
            ],
        })
        self.pos_config_usd.current_session_id.close_session_from_ui()
        self.assertEqual(order.state, 'done')

        # Quantity decreased because from the same location
        self.assertEqual(stock_quant_1.quantity, 4)
        self.assertEqual(stock_quant_2.quantity, 3)

    def test_order_unexisting_lots(self):
        self.ten_dollars_with_10_incl.product_variant_id.write({
            'tracking': 'lot',
            'is_storable': True,
        })

        order, _ = self.create_backend_pos_order({
            'line_data': [{
                'product_id': self.ten_dollars_with_10_incl.product_variant_id.id,
                'pack_lot_ids': [[0, 0, {'lot_name': '1001'}]],
            }],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 10},
            ],
        })

        self.pos_config_usd.current_session_id.close_session_from_ui()
        order_lot_id = order.picking_ids.move_line_ids.lot_id
        self.assertEqual(order_lot_id.name, '1001')
        self.assertTrue(all(
            quant.lot_id == order_lot_id
            for quant in self.env['stock.quant'].search([
                ('product_id', '=', self.ten_dollars_with_10_incl.product_variant_id.id)
            ])
        ))

    def test_order_existing_lot_gs1_nomenclature(self):
        """An existing lot whose name is also a valid GS1 barcode (e.g. "10156":
        AI "10" -> Batch/Lot) must still be found when the order is validated,
        instead of being recreated and raising a duplicate lot error.
        """
        if not self.env['ir.module.module'].search_count([('name', '=', 'stock_barcode'), ('state', '=', 'installed')]):
            self.skipTest("stock_barcode is not installed")
        gs1_nomenclature = self.env.ref('barcodes_gs1_nomenclature.default_gs1_nomenclature')
        self.env.company.nomenclature_id = gs1_nomenclature
        self.pos_config_usd.picking_type_id.write({
            'use_create_lots': True,
            'use_existing_lots': True,
        })
        product = self.ten_dollars_with_10_incl.product_variant_id
        product.write({
            'tracking': 'lot',
            'is_storable': True,
        })

        order_data = {
            'line_data': [{
                'product_id': product.id,
                'pack_lot_ids': [Command.create({'lot_name': '10156'})],
            }],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': 10},
            ],
        }
        order1, _ = self.create_backend_pos_order(order_data)
        lot = order1.picking_ids.move_line_ids.lot_id
        self.assertEqual(lot.name, '10156')

        order2, _ = self.create_backend_pos_order(order_data)
        self.pos_config_usd.current_session_id.close_session_from_ui()

        self.assertEqual(order2.state, 'done')
        self.assertEqual(order2.picking_ids.move_line_ids.lot_id, lot)

    def test_reordering_rules_triggered_closing_pos(self):
        if self.env['ir.module.module']._get('purchase').state != 'installed':
            self.skipTest("Purchase module is required for this test to run")

        self.env['stock.route'].search([('name', '=', 'Buy')]).warehouse_ids = self.env['stock.warehouse'].search([])
        self.ten_dollars_with_15_incl.write({
            'seller_ids': [Command.create({
                'partner_id': self.partner_stva.id,
                'min_qty': 1.0,
                'price': 10.0,
            })]
        })
        product = self.ten_dollars_with_15_incl.product_variant_id
        location = self.pos_config_usd.picking_type_id.default_location_src_id
        # Start at the minimum stock so the sale triggers replenishment of one unit.
        self.env['stock.quant']._update_available_quantity(product, location, 1.0)

        self.env['stock.warehouse.orderpoint'].create({
            'product_id': product.id,
            'location_id': location.id,
            'product_min_qty': 1.0,
            'product_max_qty': 1.0,
        })

        self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_stva.id,
                'pricelist_id': self.pos_config_usd.pricelist_id.id,
            },
            'line_data': [
                {'product_id': product.id},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 10},
            ],
        })
        self.pos_config_usd.current_session_id.close_session_from_ui()
        purchase_order = self.env['purchase.order'].search([], limit=1)
        self.assertEqual(purchase_order.order_line.product_qty, 1)
        self.assertEqual(purchase_order.order_line.product_id.id,
                        product.id)

    def test_pos_order_refund_ship_delay_totalcost(self):
        # test that the total cost is computed for refund with a shipping delay and an avco/fifo product
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        self.pos_config_usd.write({'ship_later': True})
        categ = self.env['product.category'].create({
            'name': 'test',
            'property_cost_method': 'average',
            'property_valuation': 'real_time',
        })
        product = self.env['product.product'].create({
            'name': 'Product A',
            'categ_id': categ.id,
            'lst_price': 10,
            'standard_price': 10,
            'is_storable': True,
        })
        productB = self.env['product.product'].create({
            'name': 'Product B',
            'categ_id': categ.id,
            'lst_price': 10,
            'standard_price': 10,
            'is_storable': True,
        })

        order_data = {
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': self.partner.id,
            'lines': [[0, 0, {
                'name': "OL/0001",
                'product_id': product.id,
                'price_unit': 10,
                'discount': 0,
                'qty': 2,
                'tax_ids': [[6, False, []]],
                'price_subtotal': 20,
                'price_subtotal_incl': 20,
                'total_cost': 20,
            }], [0, 0, {
                'name': "OL/0001",
                'product_id': productB.id,
                'price_unit': 10,
                'discount': 0,
                'qty': 2,
                'tax_ids': [[6, False, []]],
                'price_subtotal': 20,
                'price_subtotal_incl': 20,
                'total_cost': 20,
            }]],
            'payment_ids': [(0, 0, {
                'amount': 40,
                'name': fields.Datetime.now(),
                'payment_method_id': self.cash_payment_method.id
            })],
            'amount_paid': 40.0,
            'amount_total': 40.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': True,
            }
        self.env['pos.order'].sync_from_ui([order_data])
        order = current_session.order_ids[0]
        refund_values = [{
            'name': 'a new test refund order',
            'company_id': self.env.company.id,
            'user_id': self.env.user.id,
            'session_id': current_session.id,
            'partner_id': self.partner.id,
            'amount_paid': 40,
            'amount_tax': 0,
            'amount_return': 0,
            'amount_total': 40,
            'fiscal_position_id': False,
            'lines': [[0, 0, {
                'product_id': product.id,
                'price_unit': 10,
                'discount': 0,
                'qty': -2,
                'tax_ids': [[6, False, []]],
                'price_subtotal': 20,
                'price_subtotal_incl': 20,
                'refunded_orderline_id': order.lines[0].id,
                'price_type': 'automatic'
            }], [0, 0, {
                'product_id': productB.id,
                'price_unit': 10,
                'discount': 0,
                'qty': -2,
                'tax_ids': [[6, False, []]],
                'price_subtotal': 20,
                'price_subtotal_incl': 20,
                'refunded_orderline_id': order.lines[1].id,
                'price_type': 'automatic',
            }]],
            'shipping_date': fields.Date.today(),
            'sequence_number': 2,
            'to_invoice': True,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'uuid': '12345-123-1234',
            'payment_ids': [[0, 0, {
                'amount': -40,
                'name': fields.Datetime.now(),
                'payment_method_id': self.cash_payment_method.id
            }]],
            'is_refund': True,
        }]
        self.env['pos.order'].sync_from_ui(refund_values)
        refunded_order_line = self.env['pos.order.line'].search([('product_id', '=', product.id), ('qty', '=', -2)])
        self.assertEqual(refunded_order_line.total_cost, -20)

    def test_ship_later_total_cost_fallback_to_standard_price(self):
        # Test that total_cost falls back to standard_price for a regular (non-refund) ship later
        # order on a FIFO/AVCO product when the stock moves have no valuation yet (goods not
        # yet delivered). Before the fix, total_cost was incorrectly computed as 0.
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        self.pos_config_usd.write({'ship_later': True})

        categ = self.env['product.category'].create({
            'name': 'AVCO Category',
            'property_cost_method': 'average',
            'property_valuation': 'real_time',
        })
        product = self.env['product.product'].create({
            'name': 'Ship Later AVCO Product',
            'categ_id': categ.id,
            'lst_price': 15,
            'standard_price': 10,
            'is_storable': True,
        })

        order_data = {
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': self.partner.id,
            'shipping_date': fields.Date.today(),
            'lines': [[0, 0, {
                'name': "OL/0001",
                'product_id': product.id,
                'price_unit': 15,
                'discount': 0,
                'qty': 2,
                'tax_ids': [[6, False, []]],
                'price_subtotal': 30,
                'price_subtotal_incl': 30,
            }]],
            'payment_ids': [(0, 0, {
                'amount': 30,
                'name': fields.Datetime.now(),
                'payment_method_id': self.cash_payment_method.id,
            })],
            'amount_paid': 30.0,
            'amount_total': 30.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
        }
        self.env['pos.order'].sync_from_ui([order_data])
        order = current_session.order_ids[0]

        # Stock moves exist (ship later picking created) but are unvalued because the goods
        # have not been delivered yet. total_cost must fall back to qty * standard_price.
        self.assertEqual(
            order.lines[0].total_cost, 20,
            "total_cost should equal qty * standard_price (2 * 10 = 20) when ship later "
            "stock moves have zero valuation",
        )

    def test_no_serial_total_cost_fallback_to_standard_price(self):
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        stock_location = self.company_data['default_warehouse'].lot_stock_id

        categ = self.env['product.category'].create({
            'name': 'FIFO Serial Category',
            'property_cost_method': 'fifo',
            'property_valuation': 'real_time',
        })
        # needed in the order so total quantity is not 0 and backorder is created
        available_product = self.env['product.product'].create({
            'name': 'Available Product',
            'categ_id': categ.id,
            'lst_price': 5,
            'standard_price': 2,
            'is_storable': True,
        })
        self.env['stock.quant']._update_available_quantity(available_product, stock_location, 5)
        serial_product = self.env['product.product'].create({
            'name': 'Out of Stock Serial Product',
            'categ_id': categ.id,
            'lst_price': 15,
            'standard_price': 10,
            'is_storable': True,
            'tracking': 'serial',
        })

        order_data = {
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': self.partner.id,
            'lines': [Command.create({
                'name': "OL/0001",
                'product_id': available_product.id,
                'price_unit': 5,
                'discount': 0,
                'qty': 1,
                'tax_ids': [Command.clear()],
                'price_subtotal': 5,
                'price_subtotal_incl': 5,
            }), Command.create({
                'name': "OL/0002",
                'product_id': serial_product.id,
                'price_unit': 15,
                'discount': 0,
                'qty': 1,
                'pack_lot_ids': [],
                'tax_ids': [Command.clear()],
                'price_subtotal': 15,
                'price_subtotal_incl': 15,
            })],
            'payment_ids': [Command.create({
                'amount': 20,
                'name': fields.Datetime.now(),
                'payment_method_id': self.cash_payment_method.id,
            })],
            'amount_paid': 20.0,
            'amount_total': 20.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
        }
        self.env['pos.order'].sync_from_ui([order_data])
        order = current_session.order_ids[0]
        serial_line = order.lines.filtered(lambda l: l.product_id == serial_product)

        self.assertTrue(order.picking_ids.backorder_ids, "A backorder should have been created for the missing serial")
        self.assertEqual(
            serial_line.total_cost, 10,
            "total_cost should equal qty * standard_price (1 * 10 = 10) when the serial "
            "line has no valued stock move because it was sold out of stock",
        )

    def test_zero_cost_delivered_stock_not_overridden_by_standard_price(self):
        categ = self.env['product.category'].create({
            'name': 'FIFO Category',
            'property_cost_method': 'fifo',
            'property_valuation': 'real_time',
        })
        product = self.env['product.product'].create({
            'name': 'Free Sample Product',
            'categ_id': categ.id,
            'standard_price': 10,
            'is_storable': True,
        })
        self.env['stock.quant']._update_available_quantity(
            product, self.company_data['default_warehouse'].lot_stock_id, 1)

        order, _ = self.create_backend_pos_order({
            'line_data': [{'product_id': product.id}],
            'payment_data': [{'payment_method_id': self.cash_payment_method.id}],
        })
        out_move = order.picking_ids.move_ids
        self.assertTrue(out_move._get_valued_qty(), "The move should have a real delivered quantity")
        self.env['product.value'].create({'move_id': out_move.id, 'value': 0})
        order.lines.is_total_cost_computed = False
        order.lines._compute_total_cost()

        self.assertEqual(
            order.lines.total_cost, 0,
            "total_cost should stay 0 for a move that was actually delivered and genuinely "
            "costs 0, even though the product's standard_price is non-zero: only moves with "
            "no valued quantity at all should fall back to standard_price",
        )

    def test_sum_only_pos_locations(self):
        """Test that quantities are summed only from POS source locations"""

        self.product = self.env['product.product'].create({
            'name': 'Test Product',
            'tracking': 'lot',
            'is_storable': True,
        })

        self.warehouse = self.env['stock.warehouse'].sudo().create({
            'name': 'Test Warehouse',
            'code': 'TWH',
        })

        self.pos_child_location = self.env['stock.location'].create({
            'name': 'POS Child Location',
            'usage': 'internal',
            'location_id': self.warehouse.lot_stock_id.id,
        })

        self.other_location = self.env['stock.location'].create({
            'name': 'Other Location',
            'usage': 'internal',
        })

        picking_type = self.env['stock.picking.type'].create({
            'name': 'POS Operations',
            'code': 'outgoing',
            'sequence_code': 'POS',
            'warehouse_id': self.warehouse.id,
            'default_location_src_id': self.warehouse.lot_stock_id.id,
        })

        self.pos_config = self.env['pos.config'].create({
            'name': 'Test POS Config',
            'picking_type_id': picking_type.id,
        })

        self.lot = self.env['stock.lot'].create({
            'name': 'TEST_LOT',
            'product_id': self.product.id,
        })

        # Create quants in different locations for the same lot
        self.env['stock.quant'].create([{
            'product_id': self.product.id,
            'location_id': self.warehouse.lot_stock_id.id,
            'lot_id': self.lot.id,
            'quantity': 10.0,
        }, {
            'product_id': self.product.id,
            'location_id': self.pos_child_location.id,
            'lot_id': self.lot.id,
            'quantity': 5.0,
        }, {
            'product_id': self.product.id,
            'location_id': self.other_location.id,
            'lot_id': self.lot.id,
            'quantity': 20.0,
        }])

        result = self.env['pos.order.line'].get_existing_lots(self.env.company.id, self.pos_config.id, self.product.id)

        self.assertEqual(len(result), 1, "Should return exactly one lot")
        self.assertEqual(result[0]['name'], 'TEST_LOT')
        self.assertEqual(result[0]['product_qty'], 15.0, "Should sum only quantities from POS source locations")

    def test_order_refund_lot_valuated(self):
        product2 = self.env['product.product'].create({
            'name': 'Product B',
            'is_storable': True,
            'tracking': 'lot',
            'available_in_pos': True,
            'lot_valuated': True,
            'lst_price': 500.0
        })
        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': product2.id,
            'inventory_quantity': 10,
            'location_id': self.env.user._get_default_warehouse_id().lot_stock_id.id,
            'lot_id': self.env['stock.lot'].create({'name': '1001', 'product_id': product2.id}).id,
        }).sudo().action_apply_inventory()

        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        # I create a new PoS order with 2 lines
        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': self.partner.id,
            'pricelist_id': self.partner.property_product_pricelist.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': product2.id,
                'price_unit': 500,
                'discount': 0,
                'qty': 1.0,
                'tax_ids': [],
                'price_subtotal': 500,
                'price_subtotal_incl': 500,
                'pack_lot_ids': [Command.create({'lot_name': '1001'})]
            })],
            'amount_total': 500.0,
            'amount_tax': 0.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
        })

        payment_context = {"active_ids": order.ids, "active_id": order.id}
        order_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': order.amount_total,
            'payment_method_id': self.cash_payment_method.id
        })
        order_payment.with_context(**payment_context).check()
        self.assertAlmostEqual(order.amount_total, order.amount_paid, msg='Order should be fully paid.')

        # I create a refund
        refund_action = order.refund()
        refund = self.env['pos.order'].browse(refund_action['res_id'])

        payment_context = {"active_ids": refund.ids, "active_id": refund.id}
        refund_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': refund.amount_total,
            'payment_method_id': self.cash_payment_method.id,
        })

        # I click on the validate button to register the payment.
        refund_payment.with_context(**payment_context).check()
        current_session.close_session_from_ui()
        self.assertEqual(current_session.picking_ids.mapped('state'), ['done', 'done'])

    def test_invoiced_lot_values_use_stock_lot_for_pos_lot(self):
        self.stock_location = self.company_data['default_warehouse'].lot_stock_id
        product = self.twenty_dollars_no_tax.product_variant_id
        product.write({
            'tracking': 'serial',
            'is_storable': True,
        })
        lot = self.env['stock.lot'].create({
            'name': '1001',
            'product_id': product.id,
            'company_id': self.env.company.id,
        })
        lot.lot_properties = [{
            'name': 'prop1',
            'string': 'Test',
            'type': 'char',
            'value': 'abc',
            'definition_changed': True,
        }]
        self.env['stock.quant']._update_available_quantity(product, self.stock_location, 1, lot_id=lot)

        order, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_adgu.id,
                'to_invoice': True,
            },
            'line_data': [{
                'product_id': product.id,
                'pack_lot_ids': [Command.create({'lot_name': lot.name})],
            }],
            'payment_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': product.lst_price},
            ],
        })

        lot_values = order.account_move._get_invoiced_lot_values()

        self.assertEqual(len(lot_values), 1)
        self.assertEqual(lot_values[0]['lot_name'], lot.name)
        self.assertEqual(lot_values[0]['pos_lot_id'], order.lines.pack_lot_ids.id)
        self.assertEqual(lot_values[0]['lot_id'], lot.id)
        self.assertEqual(lot_values[0]['lot_properties'][0]['value'], 'abc')

    def test_search_order_ids(self):
        """ Test if the orders from other configs are excluded in search_order_ids """
        other_pos_config = self.env['pos.config'].create({
            'name': 'Other POS',
            'picking_type_id': self.env['stock.picking.type'].search([('code', '=', 'outgoing')], limit=1).id,
        })
        self.pos_config_usd.open_ui()
        other_pos_config.open_ui()
        current_session = self.pos_config_usd.current_session_id
        other_session = other_pos_config.current_session_id

        paid_order_1, paid_order_2 = self.env['pos.order'].create([{
            'company_id': self.env.company.id,
            'session_id': session_id,
            'partner_id': self.partner.id,
            'lines': [
                Command.create({
                    'product_id': self.product_a.id,
                    'qty': 1,
                    'price_subtotal': 134.38,
                    'price_subtotal_incl': 134.38,
                }),
            ],
            'amount_tax': 0.0,
            'amount_total': 134.38,
            'amount_paid': 134.38,
            'amount_return': 0.0,
            'state': 'paid',
        } for session_id in (current_session.id, other_session.id)])

        cancelled_order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': other_session.id,
            'partner_id': self.partner.id,
            'lines': [
                Command.create({
                    'product_id': self.product_a.id,
                    'qty': 1,
                    'price_subtotal': 134.38,
                    'price_subtotal_incl': 134.38,
                }),
            ],
            'amount_tax': 0.0,
            'amount_total': 134.38,
            'amount_paid': 0.0,
            'amount_return': 0.0,
            'state': 'cancel',
        })

        # paid filter: excludes other config and cancelled orders
        order_ids = [oi[0] for oi in self.env['pos.order'].search_order_ids(other_pos_config.id, [], 80, 0, state_filter='paid')['ordersInfo']]
        self.assertNotIn(paid_order_1.id, order_ids)
        self.assertIn(paid_order_2.id, order_ids)
        self.assertNotIn(cancelled_order.id, order_ids)

        order_ids = [oi[0] for oi in self.env['pos.order'].search_order_ids(other_pos_config.id, [('partner_id.complete_name', 'ilike', self.partner.complete_name)], 80, 0, state_filter='paid')['ordersInfo']]
        self.assertNotIn(paid_order_1.id, order_ids)
        self.assertIn(paid_order_2.id, order_ids)
        self.assertNotIn(cancelled_order.id, order_ids)

        # cancelled filter: excludes other config and paid orders
        order_ids = [oi[0] for oi in self.env['pos.order'].search_order_ids(other_pos_config.id, [], 80, 0, state_filter='cancelled')['ordersInfo']]
        self.assertNotIn(paid_order_1.id, order_ids)
        self.assertNotIn(paid_order_2.id, order_ids)
        self.assertIn(cancelled_order.id, order_ids)

    def test_valuation_order_invoiced_after_session_closed(self):
        """Test that an order can be invoiced after its session is closed.
        Scenario:
            1. Create a POS session and two orders:
            - Order A: Not to be invoiced immediately.
            - Order B: To be invoiced immediately.
            2. Close the POS session.
            3. Ensure:
            - Both orders have `reversed_move_ids` unset.
            4. Assign a partner to Order A and invoice it AFTER the session is closed.
            - Confirm that `reversed_move_ids` is set accordingly.
        """
        self.env.user.company_ids = self.env.company  # else the default tax picks another company's
        self.env.company.inventory_valuation = 'real_time'
        self.real_time_categ = self.env['product.category'].create({
            'name': 'test category',
            'parent_id': False,
            'property_cost_method': 'fifo',
            'property_valuation': 'real_time',
        })
        tracked_product = self.env['product.product'].create({
            'name': 'Tracked Product',
            'is_storable': True,
            'available_in_pos': True,
            'lst_price': 100.0,
            'standard_price': 80.0,
            'categ_id': self.real_time_categ.id,
        })

        order_data = {
            'line_data': [
                {'product_id': tracked_product.id},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 115},
            ],
            'refund_data': [
                {'payment_method_id': self.cash_payment_method.id, 'amount': -115},
            ]
        }

        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        order_no_invoice, refund_order_no_invoice = self.create_backend_pos_order({**order_data, 'to_invoice': False, 'partner_id': False})
        current_session.close_session_from_ui()
        self.assertEqual(current_session.state, 'closed')
        order_no_invoice.partner_id = self.partner
        order_no_invoice.action_pos_order_invoice()

        reversal_move = order_no_invoice.reversed_move_ids
        self.assertEqual(len(reversal_move.line_ids), 5)
        receivable = order_no_invoice.partner_id.property_account_receivable_id
        reversal_payment_lines = reversal_move.line_ids.filtered(
            lambda line: line.account_id == receivable,
        )
        invoice_payment_lines = order_no_invoice.account_move.line_ids.filtered(
            lambda line: line.account_id == receivable,
        )
        self.assertEqual(reversal_payment_lines.credit, invoice_payment_lines.debit)

        refund_order_no_invoice.partner_id = self.partner
        refund_order_no_invoice.action_pos_order_invoice()
        reversal_move = refund_order_no_invoice.reversed_move_ids
        self.assertEqual(len(reversal_move.line_ids), 5)
        receivable = refund_order_no_invoice.partner_id.property_account_receivable_id
        reversal_payment_lines = reversal_move.line_ids.filtered(
            lambda line: line.account_id == receivable,
        )
        invoice_payment_lines = refund_order_no_invoice.account_move.line_ids.filtered(
            lambda line: line.account_id == receivable,
        )
        self.assertEqual(reversal_payment_lines.credit, invoice_payment_lines.debit)

    def test_description_is_computed_for_product_with_attribute(self):
        """
        Test that description is computed on the move for a product with
        atttribute when sold through POS
        """
        chair_fabrics_attribute = self.env['product.attribute'].create({
            'name': 'Fabrics',
            'display_type': 'radio',
            'create_variant': 'no_variant',
            'value_ids': [
                Command.create({
                    'name': 'Leather',
                }),
                Command.create({
                    'name': 'Custom',
                    'is_custom': True,
                }),
            ]
        })
        product_a = self.env['product.template'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'is_storable': True,
            'list_price': 10.0,
            'seller_ids': [(0, 0, {
                'partner_id': self.partner_adgu.id,
                'min_qty': 1.0,
                'price': 1.0,
            })],
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': chair_fabrics_attribute.id,
                    'value_ids': [Command.set(chair_fabrics_attribute.value_ids.ids)]
                })
            ],
        })
        ptavs = self.env["product.template.attribute.value"].search(
            [("product_attribute_value_id", "in", chair_fabrics_attribute.value_ids.ids)]
        ).sorted("id")
        self.pos_config_usd.open_ui()
        self.pos_config_usd.current_session_id.update_stock_at_closing = False
        order_data = {
            "company_id": self.env.company.id,
            "session_id": self.pos_config_usd.current_session_id.id,
            "partner_id": self.partner.id,
            "lines": [[0, 0, {
                        "name": "OL/0001",
                        "product_id": product_a.product_variant_id.id,
                        "price_unit": 10,
                        "qty": 2,
                        "tax_ids": [[6, False, []]],
                        "attribute_value_ids": [ptavs[0].id],
                        "full_product_name": "Product A (Leather)",
                        "price_subtotal": 20,
                        "price_subtotal_incl": 20,
                        "total_cost": 20,
                    }], [0, 0, {
                        "name": "OL/0001",
                        "product_id": product_a.product_variant_id.id,
                        "price_unit": 10,
                        "attribute_value_ids": [ptavs[1].id],
                        "full_product_name": "Product A (Fabrics: Custom: Test Instructions)",
                        "qty": 2,
                        "tax_ids": [[6, False, []]],
                        "price_subtotal": 20,
                        "price_subtotal_incl": 20,
                        "total_cost": 20,
                        'custom_attribute_value_ids': [Command.create({
                            'custom_product_template_attribute_value_id': ptavs[1].id,
                            'custom_value': 'Test Instructions',
                        })],
                    }]],
            'payment_ids': [(0, 0, {
                'amount': 40.0,
                'name': fields.Datetime.now(),
                'payment_method_id': self.cash_payment_method.id
            })],
            "amount_paid": 40.0,
            "amount_total": 40.0,
            "amount_tax": 0.0,
            "amount_return": 0.0,
            "shipping_date": fields.Date.today(),
            "to_invoice": True,
        }
        self.env["pos.order"].sync_from_ui([order_data])

        moves = self.pos_config_usd.current_session_id.order_ids[0].picking_ids.move_ids
        self.assertEqual(["Fabrics: Leather", "Fabrics: Custom: Test Instructions"], moves.mapped("description_picking"))

    def test_mo_custom_description_ship_later(self):
        """
        Tests that a custom attribute is shown on the MO when being
        processed through the PoS, in the custom description field
        """
        no_variant_attribute, custom_attribute, color_attribute = self.env['product.attribute'].create([
            {
                'name': 'No variant',
                'create_variant': 'no_variant',
                'value_ids': [
                    Command.create({'name': 'extra'}),
                ]
            },
            {
                'name': 'Custom',
                'create_variant': 'no_variant',
                'value_ids': [
                    Command.create({'name': 'Custom', 'is_custom': True}),
                ]
            },
            {
                'name': 'Color',
                'value_ids': [
                    Command.create({'name': 'red'}),
                ],
            }
        ])
        no_variant_attribute_extra = no_variant_attribute.value_ids[0]
        custom_attribute_value = custom_attribute.value_ids[0]
        color_attribute_red = color_attribute.value_ids[0]

        self.test_product_1 = self.env['product.template'].create({
            'name': 'Custom Product',
            'available_in_pos': True,
            'list_price': 10.0,
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': custom_attribute.id,
                    'value_ids': [Command.set([custom_attribute_value.id])],
                }),
                Command.create({
                    'attribute_id': no_variant_attribute.id,
                    'value_ids': [Command.set([no_variant_attribute_extra.id])],
                }),
                Command.create({
                    'attribute_id': color_attribute.id,
                    'value_ids': [Command.set([color_attribute_red.id])],
                }),
            ],
        })
        product_variant = self.test_product_1.product_variant_id
        ptavs = self.test_product_1.attribute_line_ids.product_template_value_ids
        ptav_custom = ptavs.filtered(lambda p: p.attribute_id == custom_attribute)
        ptav_never = ptavs.filtered(lambda p: p.attribute_id == no_variant_attribute)
        ptav_always = ptavs.filtered(lambda p: p.attribute_id == color_attribute)
        self.pos_config_usd.open_ui()

        order = {
            'name': 'Order 12345-123-1234',
            'company_id': self.env.company.id,
            'session_id': self.pos_config_usd.current_session_id.id,
            'partner_id': self.partner.id,
            'lines': [Command.create({
                'product_id': product_variant.id,
                'price_unit': 10.0,
                'qty': 1.0,
                'price_subtotal': 10.0,
                'price_subtotal_incl': 10.0,
                'attribute_value_ids': [Command.set([
                    ptav_custom.id,
                    ptav_never.id,
                    ptav_always.id
                ])],
                'custom_attribute_value_ids': [Command.create({
                    'custom_product_template_attribute_value_id': ptav_custom.id,
                    'custom_value': 'White',
                })],
            })],
            'payment_ids': [Command.create({
                'amount': 10,
                'name': fields.Datetime.now(),
                'payment_method_id': self.cash_payment_method.id
            })],
            'amount_paid': 10.0,
            'amount_total': 10.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'shipping_date': fields.Date.today(),
        }
        self.env["pos.order"].sync_from_ui([order])
        moves = self.pos_config_usd.current_session_id.order_ids[0].picking_ids.move_ids
        self.assertEqual(moves.mapped('description_picking'), ['No variant: extra\nCustom: Custom: White'])

    def test_fiscal_position_mapping_no_invoice(self):
        """
        Tests that the mapping of accounts on a fiscal position is correctly
        done even if no invoices are asked.
        """
        default_expense, mapped_expense = self.env['account.account'].create([
            {
                'name': 'Default Expense',
                'code': 'ORI',
                'account_type': 'expense',
            },
            {
                'name': 'Mapped Expense',
                'code': 'MAP',
                'account_type': 'expense',
            }
        ])
        fiscal_position = self.env['account.fiscal.position'].create({
            'name': 'Mapping',
            'account_ids': [Command.create({
                'account_src_id': default_expense.id,
                'account_dest_id': mapped_expense.id,
            })]
        })
        categ = self.env['product.category'].create({
            'name': 'Category',
            'property_valuation': 'real_time',
            'property_cost_method': 'fifo',
            'property_account_expense_categ_id': default_expense.id,
        })
        product = self.env['product.product'].create({
            'name': 'Mapped',
            'is_storable': True,
            'categ_id': categ.id,
            'standard_price': 10.0,
            'available_in_pos': True,
        })

        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id
        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': self.partner.id,
            'fiscal_position_id': fiscal_position.id,
            'lines': [Command.create({
                'name': "OL/0001",
                'product_id': product.id,
                'price_unit': 20.0,
                'discount': 0.0,
                'qty': 1.0,
                'price_subtotal': 20.0,
                'price_subtotal_incl': 20.0,
            })],
            'amount_tax': 0.0,
            'amount_total': 20.0,
            'amount_paid': 0,
            'amount_return': 0,
            'to_invoice': False,
        })
        payment_context = {"active_ids": order.ids, "active_id": order.id}
        order_payment = self.env['pos.make.payment'].with_context(payment_context).create({
            'amount': 20.0,
            'payment_method_id': self.cash_payment_method.id
        })
        order_payment.with_context(payment_context).check()
        current_session.close_session_from_ui()

        used_accounts = current_session.move_ids.line_ids.mapped('account_id')
        self.assertIn(mapped_expense, used_accounts)
        self.assertNotIn(default_expense, used_accounts)

    def test_refund_ship_later_cancels_picking(self):
        self.pos_config_usd.write({
            'ship_later': True,
            'payment_method_ids': [(6, 0, self.cash_payment_method.ids)],
        })
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        shipping_date = fields.Date.today() + relativedelta(days=1)
        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': self.partner.id,
            'lines': [Command.create({
                'name': "OL/0001",
                'product_id': self.ten_dollars_no_tax.product_variant_id.id,
                'price_unit': 20.0,
                'discount': 0.0,
                'qty': 1.0,
                'price_subtotal': 20.0,
                'price_subtotal_incl': 20.0,
            })],
            'amount_tax': 0.0,
            'amount_total': 20.0,
            'amount_paid': 0,
            'amount_return': 0,
            'to_invoice': False,
            'shipping_date': fields.Date.to_string(shipping_date),
        })
        payment_context = {"active_ids": order.ids, "active_id": order.id}
        order_payment = self.env['pos.make.payment'].with_context(payment_context).create({
            'amount': 20.0,
            'payment_method_id': self.cash_payment_method.id
        })
        order_payment.with_context(payment_context).check()
        self.assertEqual(order.state, 'paid')
        self.assertTrue(order.picking_ids)
        self.assertTrue(order.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel')))

        refund_action = order.refund()
        refund_order = self.env['pos.order'].browse(refund_action['res_id'])
        payment_context = {"active_ids": [refund_order.id], "active_id": refund_order.id}
        make_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'payment_method_id': self.cash_payment_method.id,
            'amount': -20,
        })
        make_payment.check()
        self.assertEqual(refund_order.state, 'paid')

        order.invalidate_model()
        self.assertEqual(set(order.picking_ids.mapped('state')), {'cancel'})
        self.assertFalse(refund_order.picking_ids)

    def test_partial_refund_ship_later_reduces_picking(self):
        """Test that partial refunds before delivery reduce the picking quantities:
        - product1 (2 units): fully refunded → move cancelled
        - product2 (3 units): partially refunded (1 unit) → move qty reduced to 2
        - product3 (2 units): not refunded at all → move qty unchanged
        """
        product1 = self.ten_dollars_no_tax.product_variant_id
        product2 = self.twenty_dollars_no_tax.product_variant_id
        product3 = self.twenty_dollars_with_5_incl.product_variant_id
        # Provide enough stock to reserve the delivery before the refund.
        stock_location = self.pos_config_usd.picking_type_id.default_location_src_id
        for product, quantity in [(product1, 2.0), (product2, 3.0), (product3, 2.0)]:
            self.env['stock.quant']._update_available_quantity(product, stock_location, quantity)
        self.pos_config_usd.write({
            'ship_later': True,
            'payment_method_ids': [(6, 0, self.cash_payment_method.ids)],
        })
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        shipping_date = fields.Date.today() + relativedelta(days=1)
        # product1: 2 * $10 = $20, product2: 3 * $20 = $60, product3: 2 * $30 = $60
        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': self.partner.id,
            'lines': [
                Command.create({
                    'name': "OL/0001",
                    'product_id': product1.id,
                    'price_unit': 10.0,
                    'discount': 0.0,
                    'qty': 2.0,
                    'price_subtotal': 20.0,
                    'price_subtotal_incl': 20.0,
                }),
                Command.create({
                    'name': "OL/0002",
                    'product_id': product2.id,
                    'price_unit': 20.0,
                    'discount': 0.0,
                    'qty': 3.0,
                    'price_subtotal': 60.0,
                    'price_subtotal_incl': 60.0,
                }),
                Command.create({
                    'name': "OL/0003",
                    'product_id': product3.id,
                    'price_unit': 30.0,
                    'discount': 0.0,
                    'qty': 2.0,
                    'price_subtotal': 60.0,
                    'price_subtotal_incl': 60.0,
                })
            ],
            'amount_tax': 0.0,
            'amount_total': 140.0,
            'amount_paid': 0,
            'amount_return': 0,
            'to_invoice': False,
            'shipping_date': fields.Date.to_string(shipping_date),
        })
        payment_context = {"active_ids": order.ids, "active_id": order.id}
        order_payment = self.env['pos.make.payment'].with_context(payment_context).create({
            'amount': 140.0,
            'payment_method_id': self.cash_payment_method.id
        })
        order_payment.with_context(payment_context).check()
        self.assertEqual(order.state, 'paid')
        self.assertTrue(order.picking_ids)

        # Verify initial move quantities
        picking = order.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel'))
        self.assertTrue(picking)
        product1_move = picking.move_ids.filtered(lambda m: m.product_id == product1)
        product2_move = picking.move_ids.filtered(lambda m: m.product_id == product2)
        product3_move = picking.move_ids.filtered(lambda m: m.product_id == product3)
        self.assertEqual(product1_move.product_uom_qty, 2.0)
        self.assertEqual(product2_move.product_uom_qty, 3.0)
        self.assertEqual(product3_move.product_uom_qty, 2.0)

        # Create refund order (starts as full refund of all lines)
        refund_action = order.refund()
        refund_order = self.env['pos.order'].browse(refund_action['res_id'])

        # Remove product3 from refund (not refunded at all)
        refund_order.lines.filtered(lambda l: l.product_id == product3).unlink()
        # Reduce product2 refund to 1 unit (partial refund, was -3)
        refund_order.lines.filtered(lambda l: l.product_id == product2).write({'qty': -1})
        refund_order.lines._onchange_amount_line_all()
        refund_order._compute_prices()

        # product1: -2 * $10 = -$20, product2: -1 * $20 = -$20 → total refund = -$40
        payment_context = {"active_ids": [refund_order.id], "active_id": refund_order.id}
        make_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'payment_method_id': self.cash_payment_method.id,
            'amount': -(20 + 20),
        })
        make_payment.check()
        self.assertEqual(refund_order.state, 'paid')

        order.invalidate_model()
        picking.invalidate_model()

        # Original picking should still exist and stay reserved (ready)
        self.assertEqual(picking.state, 'assigned')

        # product1 move should be completely removed (fully refunded, not just greyed out)
        self.assertFalse(
            picking.move_ids.filtered(lambda m: m.product_id == product1),
            "Fully-refunded move for product1 should be deleted from the picking."
        )

        # product2 move should be reduced from 3 to 2 (1 unit refunded)
        product2_move.invalidate_model()
        self.assertEqual(product2_move.product_uom_qty, 2.0)
        self.assertIn(product2_move.state, ('draft', 'confirmed', 'assigned'))

        # product3 move should be unchanged (not refunded)
        product3_move.invalidate_model()
        self.assertEqual(product3_move.product_uom_qty, 2.0)
        self.assertIn(product3_move.state, ('draft', 'confirmed', 'assigned'))

        # No return picking should be created since nothing was delivered
        self.assertFalse(refund_order.picking_ids)

    def test_partial_refund_ship_later_removes_fully_refunded_move(self):
        """Test that a fully-refunded move is completely removed from the picking
        (not left as a greyed-out/cancelled move).

        Scenario: buy 2x A + 1x B + 1x C, then cancel 1x A and 1x B.
        Expected picking: 1x A and 1x C — B should be gone entirely, not greyed out.
        """
        product1 = self.ten_dollars_no_tax.product_variant_id
        product2 = self.twenty_dollars_no_tax.product_variant_id
        product3 = self.twenty_dollars_with_5_incl.product_variant_id
        self.pos_config_usd.write({
            'ship_later': True,
            'payment_method_ids': [(6, 0, self.cash_payment_method.ids)],
        })
        self.pos_config_usd.open_ui()
        current_session = self.pos_config_usd.current_session_id

        shipping_date = fields.Date.today() + relativedelta(days=1)
        # product1=A: 2 * $10 = $20, product2=B: 1 * $20 = $20, product3=C: 1 * $30 = $30
        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': self.partner.id,
            'lines': [
                Command.create({
                    'name': "OL/0001",
                    'product_id': product1.id,
                    'price_unit': 10.0,
                    'discount': 0.0,
                    'qty': 2.0,
                    'price_subtotal': 20.0,
                    'price_subtotal_incl': 20.0,
                }),
                Command.create({
                    'name': "OL/0002",
                    'product_id': product2.id,
                    'price_unit': 20.0,
                    'discount': 0.0,
                    'qty': 1.0,
                    'price_subtotal': 20.0,
                    'price_subtotal_incl': 20.0,
                }),
                Command.create({
                    'name': "OL/0003",
                    'product_id': product3.id,
                    'price_unit': 30.0,
                    'discount': 0.0,
                    'qty': 1.0,
                    'price_subtotal': 30.0,
                    'price_subtotal_incl': 30.0,
                })
            ],
            'amount_tax': 0.0,
            'amount_total': 70.0,
            'amount_paid': 0,
            'amount_return': 0,
            'to_invoice': False,
            'shipping_date': fields.Date.to_string(shipping_date),
        })
        payment_context = {"active_ids": order.ids, "active_id": order.id}
        order_payment = self.env['pos.make.payment'].with_context(payment_context).create({
            'amount': 70.0,
            'payment_method_id': self.cash_payment_method.id
        })
        order_payment.with_context(payment_context).check()
        self.assertEqual(order.state, 'paid')

        picking = order.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel'))
        self.assertTrue(picking)

        # Create refund: remove product3 (C) line → only refunding 1x A and 1x B
        refund_action = order.refund()
        refund_order = self.env['pos.order'].browse(refund_action['res_id'])
        refund_order.lines.filtered(lambda l: l.product_id == product3).unlink()
        # Reduce A refund to 1 unit
        refund_order.lines.filtered(lambda l: l.product_id == product1).write({'qty': -1})
        refund_order.lines._onchange_amount_line_all()
        refund_order._compute_prices()

        # 1x A refund = -$10, 1x B refund = -$20 → total = -$30
        payment_context = {"active_ids": [refund_order.id], "active_id": refund_order.id}
        make_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'payment_method_id': self.cash_payment_method.id,
            'amount': -(10 + 20),
        })
        make_payment.check()
        self.assertEqual(refund_order.state, 'paid')

        picking.invalidate_model()

        # Picking should still be active (C not refunded)
        self.assertIn(picking.state, ('draft', 'confirmed', 'assigned'))

        # A (product1) move should be reduced to 1 unit
        product1_move = picking.move_ids.filtered(lambda m: m.product_id == product1 and m.state != 'cancel')
        self.assertEqual(len(product1_move), 1)
        self.assertEqual(product1_move.product_uom_qty, 1.0)

        # C (product3) move should be unchanged at 1 unit
        product3_move = picking.move_ids.filtered(lambda m: m.product_id == product3 and m.state != 'cancel')
        self.assertEqual(len(product3_move), 1)
        self.assertEqual(product3_move.product_uom_qty, 1.0)

        # B (product2) move should be completely removed — not just greyed out
        product2_move_all = picking.move_ids.filtered(lambda m: m.product_id == product2)
        self.assertFalse(
            product2_move_all,
            "Fully-refunded move for product2 (B) should be deleted from the picking, not left as a cancelled/greyed-out move."
        )

        # No return picking should be created
        self.assertFalse(refund_order.picking_ids)

    def test_packaging_uom_stock_move_quantities(self):
        pack_of_6 = self.env.ref('uom.product_uom_pack_6')
        self.ten_dollars_no_tax.write({
            'is_storable': True,
            'uom_ids': [(4, pack_of_6.id)],
        })
        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.ten_dollars_no_tax.product_variant_id.id,
            'inventory_quantity': 100,
            'location_id': self.company_data['default_warehouse'].lot_stock_id.id,
        }).action_apply_inventory()
        self.assertEqual(self.ten_dollars_no_tax.qty_available, 100)
        order_data = {
            'line_data': [
                {'product_id': self.ten_dollars_no_tax.product_variant_id.id, 'qty': 1, 'product_uom_id': self.ten_dollars_no_tax.uom_id.id, 'price_unit': 10},
                {'product_id': self.ten_dollars_no_tax.product_variant_id.id, 'qty': 1, 'product_uom_id': pack_of_6.id, 'price_unit': 60},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 70},
            ],
        }

        self.pos_config_usd.open_ui()

        order, _ = self.create_backend_pos_order(order_data)
        self.assertEqual(order.state, 'paid')
        self.assertEqual(len(order.picking_ids), 1)
        self.assertEqual(order.picking_ids.state, 'done')
        self.assertEqual(len(order.picking_ids.move_line_ids), 2)
        self.assertEqual(order.picking_ids.move_ids[0].product_uom_qty, 1)
        self.assertEqual(order.picking_ids.move_ids[0].packaging_uom_qty, 1)
        self.assertEqual(order.picking_ids.move_ids[1].product_uom_qty, 6)
        self.assertEqual(order.picking_ids.move_ids[1].packaging_uom_qty, 1)
        self.assertEqual(self.ten_dollars_no_tax.qty_available, 93, "Available quantity should be reduced from 100 to 93 (100 - 1 - 6).")

    def test_packaging_uom_partial_refund_before_delivery(self):
        pack_of_6 = self.env.ref('uom.product_uom_pack_6')
        product = self.ten_dollars_no_tax.product_variant_id
        self.ten_dollars_no_tax.write({
            'is_storable': True,
            'uom_ids': [(4, pack_of_6.id)],
        })
        stock_location = self.pos_config_usd.picking_type_id.default_location_src_id
        self.env['stock.quant']._update_available_quantity(product, stock_location, 20.0)
        self.pos_config_usd.ship_later = True

        order, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner.id,
                'shipping_date': fields.Date.to_string(fields.Date.today() + relativedelta(days=1)),
            },
            'line_data': [
                {'product_id': product.id, 'qty': 1, 'price_unit': 10},
                {'product_id': product.id, 'qty': 2, 'product_uom_id': pack_of_6.id, 'price_unit': 60},
            ],
            'payment_data': [
                {'payment_method_id': self.bank_payment_method.id, 'amount': 130},
            ],
        })
        picking = order.picking_ids
        unit_move = picking.move_ids.filtered(lambda m: m.packaging_uom_id == product.uom_id)
        pack_move = picking.move_ids.filtered(lambda m: m.packaging_uom_id == pack_of_6)
        self.assertEqual(unit_move.product_uom_qty, 1)
        self.assertEqual(pack_move.product_uom_qty, 12)

        refund = self.env['pos.order'].browse(order.refund()['res_id'])
        refund.lines.filtered(lambda l: l.product_uom_id == product.uom_id).unlink()
        refund.lines.qty = -1
        refund.lines._onchange_amount_line_all()
        refund._compute_prices()
        payment_context = {'active_ids': refund.ids, 'active_id': refund.id}
        self.env['pos.make.payment'].with_context(**payment_context).create({
            'payment_method_id': self.bank_payment_method.id,
            'amount': -60,
        }).check()

        self.assertEqual(unit_move.product_uom_qty, 1)
        self.assertEqual(pack_move.product_uom_qty, 6)
        self.assertEqual(pack_move.packaging_uom_qty, 1)

    def test_ship_later_lot_kept_when_paid_as_public_user(self):
        product = self.twenty_dollars_no_tax.product_variant_id
        self.twenty_dollars_no_tax.write({'is_storable': True, 'tracking': 'lot'})
        stock_location = self.pos_config_usd.picking_type_id.default_location_src_id
        lot_a, lot_b = self.env['stock.lot'].create([
            {'name': 'LOT-A', 'product_id': product.id},
            {'name': 'LOT-B', 'product_id': product.id},
        ])
        for lot in lot_a | lot_b:
            self.env['stock.quant']._update_available_quantity(product, stock_location, 5.0, lot_id=lot)
        self.pos_config_usd.ship_later = True

        order, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner.id,
                'shipping_date': fields.Date.to_string(fields.Date.today() + relativedelta(days=1)),
            },
            'line_data': [
                {'product_id': product.id, 'qty': 1, 'pack_lot_ids': [Command.create({'lot_name': 'LOT-B'})]},
            ],
        })
        public_env = self.env(user=self.env.ref('base.public_user'), su=True)
        payment_context = {'active_ids': order.ids, 'active_id': order.id}
        public_env['pos.make.payment'].with_context(**payment_context).create({
            'payment_method_id': self.bank_payment_method.id,
            'amount': 20,
        }).check()

        self.assertEqual(order.state, 'paid')
        self.assertEqual(order.picking_ids.move_ids.pos_order_line_ids, order.lines)
        self.assertEqual(order.picking_ids.move_line_ids.lot_id, lot_b)

    def test_intercompany_vendor_with_invoice(self):
        """
        Tests that we do not get an access error while trying to sell a
        product that has a replenishment rule in another company.
        """
        if self.env['ir.module.module']._get('purchase').state != 'installed':
            self.skipTest("Purchase module is required for this test to run")

        company_a = self.env.company
        company_data_2 = self.setup_other_company(name='Company B')
        company_b = company_data_2['company']
        partner_a, partner_b = self.env['res.partner'].create([
            {'name': 'Partner A'},
            {'name': 'Partner B'},
        ])
        product = self.env['product.product'].create({
            'name': 'Office Lamp',
            'default_code': 'LAMP01',
            'is_storable': True,
            'available_in_pos': True,
            'seller_ids': [
                Command.create({'partner_id': partner_a.id, 'company_id': company_b.id, 'min_qty': 1.0, 'price': 10.0}),
                Command.create({'partner_id': partner_a.id, 'company_id': company_a.id, 'min_qty': 1.0, 'price': 10.0}),
                Command.create({'partner_id': partner_b.id, 'company_id': company_a.id, 'min_qty': 1.0, 'price': 10.0}),
            ]
        })
        vendor_a = product.seller_ids.filtered(lambda s: s.company_id == company_a and s.partner_id == partner_a)
        self.env['stock.warehouse.orderpoint'].create({
            'product_id': product.id,
            'company_id': company_a.id,
            'product_min_qty': 1.0,
            'product_max_qty': 5.0,
            'supplier_id': vendor_a.id,
        })
        payment_method_b = self.env['pos.payment.method'].create({
            'name': 'Cash B',
            'company_id': company_b.id,
            'type': 'cash',
            'journal_id': company_data_2['default_journal_cash'].id,
        })
        pos_config_b = self.env['pos.config'].with_company(company_b).create({
            'name': 'POS Company B',
            'company_id': company_b.id,
        })
        pos_config_b.open_ui()
        current_session_b = pos_config_b.current_session_id

        order_data = {
            'company_id': company_b.id,
            'session_id': current_session_b.id,
            'partner_id': partner_b.id,
            'lines': [[0, 0, {
                'product_id': product.id,
                'full_product_name': 'Office Lamp',
                'price_unit': 100,
                'qty': 1,
                'price_subtotal': 100,
                'price_subtotal_incl': 100,
            }]],
            'payment_ids': [[0, 0, {
                'amount': 100,
                'payment_method_id': payment_method_b.id
            }]],
            'amount_paid': 100.0,
            'amount_total': 100.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': True,
        }
        self.env.invalidate_all()
        self.env['pos.order'].with_company(company_b).env['pos.order'].sync_from_ui([order_data])

        order = self.env['pos.order'].search([('session_id', '=', current_session_b.id)])
        self.assertEqual(len(order), 1)
        self.assertTrue(order.account_move)

    def test_no_delivery_confirmation_for_counter_sales(self):
        """
        No delivery confirmation is sent for orders picked up over the counter
        """
        self.env.company.stock_move_email_validation = True
        self.pos_config_usd.picking_type_id = self.pos_config_usd.picking_type_id.copy()
        self.pos_config_usd.open_ui()

        order = self.create_pos_order(
            [[self.ten_dollars_no_tax.product_variant_id, 1, 0, {'price_unit': 450, 'tax_ids': [Command.set([])]}]],
            payments=[[self.bank_pm, 450]],
            customer=self.partner,
        )

        self.assertEqual(order.picking_ids.state, 'done')
        self.assertFalse(order.picking_ids.message_ids.filtered(lambda m: m.subtype_id == self.env.ref('mail.mt_comment')))
