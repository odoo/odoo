# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta
from dateutil.relativedelta import relativedelta

from odoo import Command, fields
from odoo.tests import tagged, Form, TransactionCase, freeze_time
from odoo.addons.stock_account.tests.common import TestStockValuationCommon


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestSalePurchaseStockFlow(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super(TestSalePurchaseStockFlow, cls).setUpClass()
        cls.mto_route = cls.env.ref('stock.route_warehouse0_mto')
        cls.buy_route = cls.env.ref('purchase_stock.route_warehouse0_buy')
        cls.buy_route.product_selectable = True
        cls.mto_route.active = True

        cls.customer_location = cls.env.ref('stock.stock_location_customers')

        cls.vendor = cls.env['res.partner'].create({'name': 'Super Vendor'})
        cls.customer = cls.env['res.partner'].create({'name': 'Super Customer'})

        cls.mto_product = cls.env['product.product'].create({
            'name': 'SuperProduct',
            'is_storable': True,
            'route_ids': [Command.set([cls.mto_route.id])],
            'seller_ids': [(0, 0, {
                'partner_id': cls.vendor.id,
            })],
        })
        cls.mto_product_without_seller = cls.env['product.product'].create({
            'name': 'SuperProduct',
            'is_storable': True,
            'route_ids': [Command.set([cls.buy_route.id])],
        })
        cls.warehouse = cls.env['stock.warehouse'].create({
            'name': 'Other Warehouse',
            'code': 'OTH',
        })
        cls.mto_route.rule_ids.procure_method = "make_to_order"

    def test_cancel_so_with_draft_po(self):
        """
        Sell a MTO+Buy product -> a PO is generated
        Cancel the SO -> an activity should be added to the PO
        """
        so_form = Form(self.env['sale.order'])
        so_form.partner_id = self.env.user.partner_id
        with so_form.order_line.new() as line:
            line.product_id = self.mto_product
        so = so_form.save()
        so.action_confirm()

        po = self.env['purchase.order'].search([('partner_id', '=', self.vendor.id)])
        # dest_address_id should only be present for dropshipping
        self.assertFalse(po.dest_address_id)

        so._action_cancel()

        self.assertTrue(po.activity_ids)
        self.assertIn(so.name, po.activity_ids.note)

    def test_qty_delivered_with_mto_and_done_quantity_change(self):
        """
        MTO product P
        Sell 10 x P. On the delivery, set the done quantity to 12, validate and
        then set the done quantity to 10: the delivered qty of the SOL should
        be 10
        """
        so = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [(0, 0, {
                'name': self.mto_product.name,
                'product_id': self.mto_product.id,
                'product_uom_qty': 10,
                'price_unit': 1,
            })],
        })
        so.action_confirm()

        delivery = so.picking_ids.filtered(lambda p: p.location_dest_id == self.customer_location)
        sm = delivery.move_ids
        sm.move_line_ids = [(5, 0, 0), (0, 0, {
            'location_id': sm.location_id.id,
            'location_dest_id': sm.location_dest_id.id,
            'product_id': sm.product_id.id,
            'quantity': 12,
            'company_id': sm.company_id.id,
            'uom_id': sm.uom_id.id,
            'picking_id': delivery.id,
        })]
        delivery.button_validate()

        self.assertEqual(delivery.state, 'done')
        self.assertEqual(delivery.move_ids.move_line_ids.quantity, 12)
        self.assertEqual(so.order_line.qty_delivered, 12)

        sm.move_line_ids.quantity = 10
        self.assertEqual(so.order_line.qty_delivered, 10)

    def test_sale_need_purchase_variants(self):
        """
        MTO+Buy product with two variants P1 and P2 with a different vendor.
        Create a SO with 2 lines, one for each variant: 2 PO should be created.
        """

        att_color = self.env['product.attribute'].create({
            'name': 'Color',
            'value_ids': [
                Command.create({'name': 'red', 'sequence': 1}),
                Command.create({'name': 'blue', 'sequence': 2}),
            ],
        })
        product_template = self.env['product.template'].create({
            'name': 'SuperProduct',
            'route_ids': [Command.set((self.mto_route + self.buy_route).ids)],
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': att_color.id,
                    'value_ids': att_color.value_ids.ids,
                }),
            ],
        })
        red_product, blue_product = product_template.product_variant_ids
        red_vendor, blue_vendor = self.env['res.partner'].create([
            {'name': 'Super red vendor'},
            {'name': 'Super blue vendor'},
        ])
        self.env['product.supplierinfo'].create([
            {
                'product_id': red_product.id,
                'partner_id': red_vendor.id,
                'price': 5,
            },
            {
                'product_id': blue_product.id,
                'partner_id': blue_vendor.id,
                'price': 10,
            },
        ])
        so = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [
                Command.create({
                    'name': red_product.name,
                    'product_id': red_product.id,
                    'product_uom_qty': 2,
                    'price_unit': 20,
                }),
                Command.create({
                    'name': blue_product.name,
                    'product_id': blue_product.id,
                    'product_uom_qty': 3,
                    'price_unit': 30,
                }),
            ],
        })
        so.action_confirm()

        red_po = self.env['purchase.order'].search([('partner_id', '=', red_vendor.id)], limit=1)
        self.assertTrue(red_po)
        self.assertRecordValues(red_po.order_line, [{'product_id': red_product.id, 'product_uom_qty': 2, 'price_unit': 5}])
        blue_po = self.env['purchase.order'].search([('partner_id', '=', blue_vendor.id)], limit=1)
        self.assertTrue(blue_po)
        self.assertRecordValues(blue_po.order_line, [{'product_id': blue_product.id, 'product_uom_qty': 3, 'price_unit': 10}])

    def test_link_sale_purchase_mto_link_multi_step(self):
        self.warehouse.reception_steps = 'two_steps'
        sale = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [
                Command.create({
                    'name': self.mto_product.name,
                    'product_id': self.mto_product.id,
                    'product_uom_qty': 1,
                }),
            ],
            'warehouse_id': self.warehouse.id,
        })
        sale.action_confirm()
        self.assertEqual(sale.purchase_order_count, 1)
        purchase = sale._get_purchase_orders()
        purchase.button_confirm()

        receipt = purchase.picking_ids
        receipt.move_ids.write({'quantity': 1, 'picked': True})
        receipt._action_done()
        self.assertEqual(sale.purchase_order_count, 1)

    def test_link_sale_purchase_mto_receipt_in_sublocation(self):
        """ Check that the SO and the PO stay linked when the receipt of a MTO
        product is validated to a sublocation of the delivery's source location.
        """
        shelf_1 = self.env['stock.location'].create({
            'name': 'Shelf 1',
            'location_id': self.warehouse.lot_stock_id.id,
        })
        sale = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [
                Command.create({
                    'product_id': self.mto_product.id,
                    'product_uom_qty': 1,
                }),
            ],
            'warehouse_id': self.warehouse.id,
        })
        sale.action_confirm()
        purchase = sale._get_purchase_orders()
        purchase.button_confirm()
        self.assertEqual(sale._get_purchase_orders(), purchase)
        self.assertEqual(purchase._get_sale_orders(), sale)

        receipt = purchase.picking_ids
        receipt.location_dest_id = shelf_1
        receipt.move_ids.write({'quantity': 1, 'picked': True})
        receipt.button_validate()
        self.assertEqual(sale._get_purchase_orders(), purchase)
        self.assertEqual(purchase._get_sale_orders(), sale)

    def test_mto_and_partial_cancel(self):
        """
        First, confirm a SO with two lines with the MTO + Buy routes (the products
        should not be available in stock). Put the quantity of the first SOL to 0
        then back to max. Then cancel the PO for the first product and decrease back
        the quantity of the related SOL to 0:
        - The delivery should be updated
        - There should not be any return picking
        """
        product_1 = self.mto_product
        vendor_2 = self.env['res.partner'].create({'name': 'Lovely Vendor'})
        product_2 = self.env['product.product'].create({
            'name': 'LovelyProduct',
            'is_storable': True,
            'route_ids': [Command.set((self.mto_route + self.buy_route).ids)],
            'seller_ids': [Command.create({
                'partner_id': vendor_2.id,
            })],
        })
        so = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [
                Command.create({
                    'name': product_1.name,
                    'product_id': product_1.id,
                    'product_uom_qty': 1,
                    'price_unit': 10,
                }),
                Command.create({
                    'name': product_2.name,
                    'product_id': product_2.id,
                    'product_uom_qty': 1,
                    'price_unit': 20,
                }),
            ],
        })
        so.action_confirm()
        self.assertEqual(so.delivery_count, 1)
        delivery = so.picking_ids
        # Both moves should have the procure_method set to 'make_to_order', as the products follow the MTO route
        self.assertEqual(delivery.move_ids.mapped('procure_method'), ['make_to_order', 'make_to_order'])
        # Since the products have two different vendors, two purchase orders should be created.
        self.assertEqual(so.purchase_order_count, 2)
        po_2 = self.env['purchase.order'].search([('partner_id', '=', vendor_2.id)])
        po_2.button_cancel()
        # As one PO has been canceled, one of the moves should switch to MTS, while the other should remain in MTO.
        self.assertEqual(delivery.move_ids.mapped('procure_method'), ['make_to_order', 'make_to_stock'])
        line_2 = so.order_line.filtered(lambda sol: sol.product_id == product_2)
        # Updating the SO line should trigger another delivery, as the product in the first picking is in MTS and not in MTO
        line_2.product_uom_qty = 0
        self.assertEqual(so.delivery_count, 2)
        self.assertRecordValues(delivery.move_ids, [
            {'product_id': product_1.id, 'product_uom_qty': 1.0},
            {'product_id': product_2.id, 'product_uom_qty': 1.0},
        ])
        self.assertRecordValues(so.picking_ids[1].move_ids, [
            {'product_id': product_2.id, 'product_uom_qty': 1.0},
        ])

    def test_mto_cancel_reset_to_quotation_and_update(self):
        """
        Confirm a SO with an MTO + Buy routes line. Cancel the SO,
        reset it to quotation confirm it and decrease the quantity.

        The quantity of the second delivery should be updated accordingly.
        """
        so = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [
                Command.create({
                    'name': self.mto_product.name,
                    'product_id': self.mto_product.id,
                    'product_uom_qty': 2,
                    'product_uom_id': self.mto_product.uom_id.id,
                    'price_unit': 10,
                }),
            ],
        })
        so.action_confirm()
        delivery = so.picking_ids
        self.assertRecordValues(delivery.move_ids, [
            {'product_id': self.mto_product.id, 'product_uom_qty': 2.0},
        ])
        so.action_cancel()
        self.assertEqual(delivery.state, 'cancel')
        po = so.stock_reference_ids.purchase_ids
        self.assertRecordValues(po, [{'state': 'draft'}])
        self.assertRegex(po.activity_ids.note, fr"Exception\(s\) occurred on the sale order\(s\)[\s\S]*{so.name}[\s\S]*Manual actions may be needed")
        # Cancel the associated PO and reset to draft to see if it is properly re-considered
        po.button_cancel()
        po.button_draft()

        # Reset the SO to draft and re-confirm
        so.action_draft()
        so.action_confirm()
        new_delivery = so.picking_ids - delivery
        self.assertEqual(len(new_delivery), 1)
        self.assertRecordValues(new_delivery.move_ids, [
            {'product_id': self.mto_product.id, 'product_uom_qty': 2.0},
        ])
        self.assertEqual(po, so.stock_reference_ids.purchase_ids)
        self.assertRecordValues(po.order_line, [
            {'product_id': self.mto_product.id, 'product_uom_qty': 4.0},
        ])
        with Form(so) as so_form:
            with so_form.order_line.edit(0) as line:
                line.product_uom_qty = 1
        self.assertEqual(so.picking_ids, delivery | new_delivery)
        self.assertRecordValues(new_delivery.move_ids, [
            {'product_id': self.mto_product.id, 'product_uom_qty': 1.0},
        ])
        self.assertRecordValues(po.order_line, [
            {'product_id': self.mto_product.id, 'product_uom_qty': 3.0},
        ])

    def test_two_step_delivery_forecast_after_first_picking(self):
        """ When a product is moved with 2-step delivery, the first of the two pickings associated
        with that delivery (upon completion) should have the actual physical location to which the
        product was delivered as its destination in `report.stock.quantity`: prior, irrespective of
        the move's state, it would have its location_dest_id and forecasted_location_id coalesced. This
        meant that the location that the StockMove had actually moved product to was not
        necessarily the destination location reflected in the generated report row, which lead to
        an incorrect forecast.
        """
        wh = self.env.user._get_default_warehouse_id()
        wh.delivery_steps = 'pick_ship'
        product = self.mto_product
        in_move = self.env['stock.move'].create({
            'product_id': product.id,
            'product_uom_qty': 2,
            'uom_id': product.uom_id.id,
            'location_id': self.env.ref('stock.stock_location_suppliers').id,
            'location_dest_id': wh.lot_stock_id.id,
            'picking_type_id': self.env.ref('stock.picking_type_in').id,
        })
        in_move._action_confirm()
        in_move._action_assign()
        in_move.move_line_ids.quantity = 2
        in_move.picked = True
        in_move._action_done()

        sale_order = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({'product_id': product.id,'product_uom_qty': 2})],
        })
        sale_order.action_confirm()
        pick_picking = sale_order.picking_ids[0]
        pick_picking.move_ids.quantity = 2
        pick_picking.button_validate()

        forecasted_qty = self.env['report.stock.quantity'].with_context(fill_temporal=False)._read_group(
            domain=[
                ('state', '=', 'forecast'),
                ('warehouse_id', '=', wh.id),
                ('product_tmpl_id', '=', product.product_tmpl_id.id),
                ('date', '=', fields.Date.today() - timedelta(days=20)),
            ],
            aggregates=['product_qty:sum'],
            groupby=['date:day', 'product_id'],
        )
        self.assertEqual(forecasted_qty[0][2], 0)

    def test_mtso_buy_without_supplier(self):
        self.mto_route.rule_ids.procure_method = "mts_else_mto"

        product = self.env['product.product'].create({
            'name': 'Test Product',
            'route_ids': [Command.set((self.mto_route + self.buy_route).ids)],
            'is_storable': True,
        })

        sale_order = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [
                (0, 0, {'product_id': product.id, 'price_unit': 100}),
            ],
        })
        sale_order.action_confirm()
        self.assertFalse(sale_order.order_line.move_ids.move_orig_ids)
        self.assertEqual(sale_order.order_line.move_ids.state, 'confirmed')

    def test_reservation_on_mto_product_after_po_cancellation(self):
        """Test that a reservation can be made on an MTO product after its purchase order is cancelled.
        - Create a sale order with two MTO products: one with a seller and one without.
        - Confirm the SO: only the product with a vendor should trigger a purchase order.
        - Cancel the generated purchase order.
        - The MTO product should switch to MTS (Make to Stock), allowing reservation.
        """
        sale_order = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [
                Command.create({
                    'product_id': self.mto_product.id,
                    'product_uom_qty': 1,
                }),
                Command.create({
                    'product_id': self.mto_product_without_seller.id,
                    'product_uom_qty': 1,
                }),
            ],
        })
        sale_order.action_confirm()
        self.assertEqual(sale_order.state, 'sale')
        self.assertEqual(sale_order.picking_ids.state, 'waiting')

        mto_move = sale_order.picking_ids.move_ids.filtered(lambda m: m.product_id == self.mto_product)
        self.assertEqual(mto_move.quantity, 0)
        self.assertEqual(mto_move.procure_method, 'make_to_order')
        # As the MTO product has no seller, it should be switched to MTS
        mto_move_without_seller = sale_order.picking_ids.move_ids - mto_move
        self.assertEqual(mto_move_without_seller.quantity, 0)
        self.assertEqual(mto_move_without_seller.procure_method, 'make_to_stock')
        # Cancel the purchase order related to the MTO product
        purchase_order = sale_order._get_purchase_orders()
        self.assertEqual(purchase_order.state, 'draft')
        purchase_order.button_cancel()
        self.assertEqual(purchase_order.state, 'cancel')
        # The MTO product should now be in MTS
        self.assertEqual(sale_order.picking_ids.move_ids.mapped('procure_method'), ['make_to_stock', 'make_to_stock'])
        # update the quantity on hand of the MTO product
        self.env['stock.quant']._update_available_quantity(self.mto_product, sale_order.picking_ids.move_ids.location_id, 1)
        sale_order.picking_ids.action_assign()
        self.assertEqual(mto_move.quantity, 1)
        self.assertEqual(mto_move.procure_method, 'make_to_stock')

    def test_purchase_order_uom(self):
        fuzzy_drink = self.env['product.product'].create({
            'name': 'Fuzzy Drink',
            'is_storable': True,
            'route_ids': [Command.set((self.mto_route + self.buy_route).ids)],
            'uom_id': self.env.ref('uom.product_uom_unit').id,
            'seller_ids': [Command.create({
                'partner_id': self.vendor.id,
                'uom_id': self.env.ref('uom.product_uom_unit').id,
                'price': 1,
            }),
            Command.create({
                'partner_id': self.vendor.id,
                'uom_id': self.env.ref('uom.product_uom_pack_6').id,
                'min_qty': 2,
                'price': 5,
            })],
        })
        so = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({
                'name': fuzzy_drink.name,
                'product_id': fuzzy_drink.id,
                'product_uom_qty': 10,
                'product_uom_id': self.env.ref('uom.product_uom_unit').id,
            })],
        })
        so.action_confirm()
        po = so._get_purchase_orders()
        self.assertEqual(po.order_line.uom_id, self.env.ref('uom.product_uom_unit'))
        self.assertEqual(po.order_line.product_qty, 10)
        self.assertEqual(po.order_line.price_unit, 1)
        po.button_cancel()

        so = so.copy({
            'order_line': [Command.create({
                'name': fuzzy_drink.name,
                'product_id': fuzzy_drink.id,
                'product_uom_qty': 15,
                'product_uom_id': self.env.ref('uom.product_uom_unit').id,
            })]
        })
        so.action_confirm()
        po = so._get_purchase_orders()
        self.assertEqual(po.order_line.uom_id, self.env.ref('uom.product_uom_pack_6'))
        self.assertEqual(po.order_line.product_qty, 2.5)
        self.assertEqual(po.order_line.price_unit, 5)

    def test_mto_cancel_multi_steps_confirmed_purchase(self):
        '''
        In multi step reception, after purchase confirmation, test that when the
        reception gets cancelled, the delivery (to the client) can be made from
        stock.
        '''
        two_step_wh = self.warehouse
        three_step_wh = self.env.ref('stock.warehouse0')
        two_step_wh.reception_steps = 'two_steps'
        three_step_wh.reception_steps = 'three_steps'
        sale_orders = self.env['sale.order']
        for wh in (two_step_wh, three_step_wh):
            self.env['stock.quant']._update_available_quantity(self.mto_product, wh.lot_stock_id, 10)
            sale_orders |= self.env['sale.order'].create([{
                'partner_id': self.customer.id,
                'order_line': [Command.create({
                    'product_id': self.mto_product.id,
                    'product_uom_qty': 1,
                })],
                'warehouse_id': wh.id,
            }])
        sale_orders.action_confirm()
        self.assertListEqual(sale_orders.picking_ids.mapped('state'), ['waiting', 'waiting'])
        self.assertListEqual(sale_orders.picking_ids.move_ids.mapped('procure_method'), ['make_to_order', 'make_to_order'])
        purchase_orders = sale_orders._get_purchase_orders()
        purchase_orders.button_confirm()
        self.assertListEqual(sale_orders.picking_ids.move_ids.move_orig_ids.ids, purchase_orders.picking_ids.move_ids.ids)
        purchase_orders.picking_ids.action_cancel()
        self.assertListEqual(sale_orders.picking_ids.mapped('state'), ['confirmed', 'confirmed'])
        self.assertFalse(sale_orders.picking_ids.move_ids.move_orig_ids)
        sale_orders.picking_ids.action_assign()
        self.assertListEqual(sale_orders.picking_ids.move_ids.mapped('quantity'), [1.0, 1.0])

    def test_fifo_multiple_simultaneous_purchases_and_sales(self):
        """ Make sure that when validating the receipt of multiple PO at the same time, the move value is
            correctly set in the following sale orders deliveries.
        """
        fifo_categ = self.env['product.category'].create({
            'name': 'Fifo',
            'property_valuation': 'real_time',
            'property_cost_method': 'fifo',
        })
        product = self.env['product.product'].create({
            'name': 'Fifou',
            'is_storable': True,
            'categ_id': fifo_categ.id,
        })

        po1, po2, po3 = self.env['purchase.order'].create([{
            'partner_id': self.vendor.id,
            'picking_type_id': self.warehouse.in_type_id.id,
            'order_line': [Command.create({
                'product_id': product.id,
                'product_qty': 1,
                'price_unit': price_unit,
            })],
        } for price_unit in [10, 20, 30]])
        (po1 | po2 | po3).button_confirm()

        receipts = (po1 | po2 | po3).picking_ids
        self.assertEqual(len(receipts), 3)
        receipts.button_validate()

        self.assertRecordValues(receipts.move_ids, [
            {'purchase_line_id': po1.order_line.id, 'value': 10.0},
            {'purchase_line_id': po2.order_line.id, 'value': 20.0},
            {'purchase_line_id': po3.order_line.id, 'value': 30.0},
        ])

        so1, so2 = self.env['sale.order'].create([{
            'partner_id': self.customer.id,
            'warehouse_id': self.warehouse.id,
            'order_line': [Command.create({
                'product_id': product.id,
                'product_uom_qty': 1,
                'price_unit': 50,
            })]
        } for _ in range(2)])
        (so1 | so2).action_confirm()

        deliveries = (so1 | so2).picking_ids
        self.assertEqual(len(deliveries), 2)
        deliveries.button_validate()

        self.assertRecordValues(deliveries.move_ids, [
            {'sale_line_id': so1.order_line.id, 'value': -10.0},
            {'sale_line_id': so2.order_line.id, 'value': -20.0},
        ])

    def test_mto_sale_order_propagates_analytic_distribution_to_purchase_line(self):
        """Ensure that the analytic distribution defined on a Sale Order line
        with an MTO + Buy product is propagated to the generated Purchase Order line.
        """
        default_plan = self.env['account.analytic.plan'].create({
            'name': 'Default',
        })
        analytic_account = self.env['account.analytic.account'].create({
            'name': 'Test Analytic Account',
            'plan_id': default_plan.id,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({
                'product_id': self.mto_product.id,
                'product_uom_qty': 1,
                'analytic_distribution': {str(analytic_account.id): 100},
            })],
        })
        sale_order.action_confirm()
        purchase_order = sale_order._get_purchase_orders()
        self.assertEqual(purchase_order.order_line.analytic_distribution, {str(analytic_account.id): 100})

    def test_product_monthly_demand(self):
        """
        Test monthly demand is counted once in a multi-step delivery flow.
        """
        self.warehouse.delivery_steps = 'pick_pack_ship'
        with freeze_time(fields.Datetime.now() - relativedelta(days=1)):
            so = self.env['sale.order'].create({
                'partner_id': self.customer.id,
                'warehouse_id': self.warehouse.id,
                'order_line': [Command.create({
                    'product_id': self.mto_product.id,
                    'product_uom_qty': 10,
                })],
            })
            so.action_confirm()
            so.picking_ids[0].move_ids.quantity = 10
            so.picking_ids[0].button_validate()
            so.picking_ids[1].move_ids.quantity = 10
            so.picking_ids[1].button_validate()
            so.picking_ids[2].move_ids.quantity = 10
            so.picking_ids[2].button_validate()
        self.assertEqual(self.mto_product.monthly_demand, 10.0)

    def test_reordering_rule_not_merged_into_so_po(self):
        """ With group_rfq='default' (On Order), a reordering rule procurement
        must not merge into a PO that was created for a specific sale order. """
        self.assertEqual(self.mto_product.seller_ids.partner_id.group_rfq, 'default')
        so = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({
                'product_id': self.mto_product.id,
                'product_uom_qty': 5,
                'price_unit': 10,
            })],
        })
        so.action_confirm()

        po_from_so = self.env['purchase.order'].search([('partner_id', '=', self.vendor.id)])
        self.assertEqual(len(po_from_so), 1, 'One PO should be created from the sale order')
        self.assertTrue(po_from_so.reference_ids, 'PO from sale order must carry reference_ids')

        # Trigger reordering rule for the same product, no reference involved
        orderpoint = self.env['stock.warehouse.orderpoint'].create({
            'product_id': self.mto_product.id,
            'product_min_qty': 5,
            'product_max_qty': 10,
            'trigger': 'manual',
        })
        orderpoint.action_replenish()
        all_pos = self.env['purchase.order'].search([('partner_id', '=', self.vendor.id)])
        self.assertEqual(len(all_pos), 2, 'Reordering rule must create a separate PO, not merge into the sale order PO')
        po_from_rr = all_pos - po_from_so
        self.assertFalse(po_from_rr.reference_ids, 'Reordering rule PO should have no reference_ids')

    def test_mto_po_double_quantity_update(self):
        """
        Confirm an SO for an MTO + Buy product. Increase and then decrease the quantity on the PO.
        The quantity of the receipt should be adapted accodingly.
        """
        so = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [
                Command.create({
                    'name': self.mto_product.name,
                    'product_id': self.mto_product.id,
                    'product_uom_qty': 1,
                    'product_uom_id': self.mto_product.uom_id.id,
                    'price_unit': 10,
                }),
            ],
        })
        so.action_confirm()
        delivery = so.picking_ids
        self.assertRecordValues(delivery.move_ids, [
            {'product_id': self.mto_product.id, 'product_uom_qty': 1.0},
        ])
        po = so._get_purchase_orders()
        po.button_confirm()
        po.order_line.product_qty = 10.0
        self.assertEqual(po.picking_ids.move_ids.quantity, 10.0)
        po.order_line.product_qty = 5.0
        self.assertEqual(po.picking_ids.move_ids.quantity, 5.0)


class TestSalePurchaseStockValuation(TestStockValuationCommon):

    _test_user_groups = (
        'stock.group_stock_user',
        'purchase.group_purchase_user',
        'sales_team.group_sale_salesman',
        'account.group_account_invoice',
    )

    _test_user_name = 'Test User'

    def test_bill_during_lock_period_with_cogs(self):
        """ Checks that when a bill changes the product value which would affect cogs during a lock period,
            compensation lines are created after the lock period for the missing values.
            These compensation lines need to be reverted (not deleted) if that bill is reset to draft.
        """
        with freeze_time('2026-10-25'):
            purchase_order = self.env['purchase.order'].create({
                'partner_id': self.vendor.id,
                'order_line': [
                    Command.create({
                        'product_id': self.product_avco_auto.id,
                        'product_qty': 1,
                        'price_unit': 10,
                    })
                ],
            })
            purchase_order.button_confirm()
            purchase_order.picking_ids.move_ids.write({
                'picked': True,
                'quantity': 1,
            })
            purchase_order.picking_ids.button_validate()

        with freeze_time('2026-10-27'):
            sale_order = self.env['sale.order'].create({
                'partner_id': self.partner.id,
                'order_line': [
                    Command.create({
                        'product_id': self.product_avco_auto.id,
                        'product_uom_qty': 1,
                        'price_unit': 100,
                    }),
                ],
            })
            sale_order.action_confirm()
            out_move = sale_order.picking_ids.move_ids
            out_move.write({
                'picked': True,
                'quantity': 1,
            })
            sale_order.picking_ids.button_validate()
            invoice = sale_order._create_invoices()
            invoice.invoice_date = fields.Date.today()
            invoice.action_post()

            cogs_lines = out_move.cogs_aml_ids
            self.assertRecordValues(cogs_lines.sorted(), [
                {'account_id': self.account_stock_valuation.id, 'debit': 0, 'credit': 10},
                {'account_id': self.account_expense.id, 'debit': 10, 'credit': 0},
            ])

        with freeze_time('2026-11-01'):
            # Lock the journal entries so that the moves are within the lock period
            sale_order.company_id.sudo().fiscalyear_lock_date = fields.Date.today()

            bill = self.env['account.move'].browse(purchase_order.action_create_invoice()['res_id'])
            bill.write({'invoice_date': '2026-10-25'})
            bill.line_ids.write({'price_unit': 25})
            bill.action_post()

            # Since we're during a lock period, should have created compensation lines instead of updating the existing cogs
            out_move.invalidate_recordset(['cogs_aml_ids'])
            cogs_lines = sale_order.picking_ids.move_ids.cogs_aml_ids
            self.assertRecordValues(cogs_lines.sorted(), [
                {'account_id': self.account_stock_valuation.id, 'debit': 0, 'credit': 15},
                {'account_id': self.account_expense.id, 'debit': 15, 'credit': 0},
                {'account_id': self.account_stock_valuation.id, 'debit': 0, 'credit': 10},
                {'account_id': self.account_expense.id, 'debit': 10, 'credit': 0},
            ])

            # Setting the bill to draft should create another compensation layer that will negate the first compensation layer
            bill.button_draft()
            out_move.invalidate_recordset(['cogs_aml_ids'])
            cogs_lines = sale_order.picking_ids.move_ids.cogs_aml_ids
            self.assertRecordValues(cogs_lines.sorted(), [
                {'account_id': self.account_stock_valuation.id, 'debit': 15, 'credit': 0},
                {'account_id': self.account_expense.id, 'debit': 0, 'credit': 15},
                {'account_id': self.account_stock_valuation.id, 'debit': 0, 'credit': 15},
                {'account_id': self.account_expense.id, 'debit': 15, 'credit': 0},
                {'account_id': self.account_stock_valuation.id, 'debit': 0, 'credit': 10},
                {'account_id': self.account_expense.id, 'debit': 10, 'credit': 0},
            ])

    def test_bill_with_cogs_of_hashed_invoice(self):
        """ Checks that when a bill changes the product value which would affect the cogs of a hashed invoice,
            compensation lines are created instead of updating the hashed cogs lines.
        """
        purchase_order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [
                Command.create({
                    'product_id': self.product_avco_auto.id,
                    'product_qty': 1,
                    'price_unit': 10,
                }),
            ],
        })
        purchase_order.button_confirm()
        purchase_order.picking_ids.move_ids.write({
            'picked': True,
            'quantity': 1,
        })
        purchase_order.picking_ids.button_validate()

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [
                Command.create({
                    'product_id': self.product_avco_auto.id,
                    'product_uom_qty': 1,
                    'price_unit': 100,
                }),
            ],
        })
        sale_order.action_confirm()
        out_move = sale_order.picking_ids.move_ids
        out_move.write({
            'picked': True,
            'quantity': 1,
        })
        sale_order.picking_ids.button_validate()
        invoice = sale_order._create_invoices()
        invoice.journal_id.restrict_mode_hash_table = True
        invoice.invoice_date = fields.Date.today()
        invoice.action_post()
        self.assertTrue(invoice.inalterable_hash)

        bill = self.env['account.move'].browse(purchase_order.action_create_invoice()['res_id'])
        bill.invoice_date = fields.Date.today()
        bill.line_ids.write({'price_unit': 25})
        bill.action_post()

        # The cogs lines of the hashed invoice can't be updated: compensation lines are created instead
        out_move.invalidate_recordset(['cogs_aml_ids'])
        self.assertRecordValues(out_move.cogs_aml_ids.sorted(), [
            {'account_id': self.account_stock_valuation.id, 'debit': 0, 'credit': 15},
            {'account_id': self.account_expense.id, 'debit': 15, 'credit': 0},
            {'account_id': self.account_stock_valuation.id, 'debit': 0, 'credit': 10},
            {'account_id': self.account_expense.id, 'debit': 10, 'credit': 0},
        ])

    def test_bill_during_lock_period_compensates_zero_cost_cogs(self):
        """ A product received, delivered and invoiced at a zero cost has no COGS on its invoice.
            When the bill later gives it a value while the invoice is within a lock period,
            COGS should be booked in a compensation entry after the lock date.
        """
        today = fields.Date.today()
        product = self.product_avco_auto

        with freeze_time(today - timedelta(days=5)):
            product.sudo().standard_price = 0  # setup master-data

        with freeze_time(today - timedelta(days=3)):
            self.assertEqual(product.standard_price, 0)
            purchase_order = self.env['purchase.order'].create({
                'partner_id': self.vendor.id,
                'order_line': [
                    Command.create({
                        'product_id': product.id,
                        'product_qty': 1.0,
                        'price_unit': 0.0,
                        'tax_ids': False,
                    }),
                ],
            })
            purchase_order.button_confirm()
            purchase_order.picking_ids.move_ids.write({
                'picked': True,
                'quantity': 1,
            })
            purchase_order.picking_ids.button_validate()

            sale_order = self.env['sale.order'].create({
                'partner_id': self.partner.id,
                'order_line': [
                    Command.create({
                        'product_id': product.id,
                        'product_uom_qty': 1,
                        'price_unit': 100,
                    }),
                ],
            })
            sale_order.action_confirm()
            out_move = sale_order.picking_ids.move_ids
            out_move.write({
                'picked': True,
                'quantity': 1,
            })
            sale_order.picking_ids.button_validate()
            invoice = sale_order._create_invoices()
            invoice.invoice_date = fields.Date.today()
            invoice.action_post()

            # Nothing to value yet: no COGS on the invoice
            self.assertEqual(out_move.value, 0)
            self.assertFalse(invoice.line_ids.filtered(lambda l: l.display_type == 'cogs'))

        with freeze_time(today):
            # Lock the period so that the invoice can't be updated anymore
            self.company.sudo().fiscalyear_lock_date = today - timedelta(days=1)

            bill = self.env['account.move'].browse(purchase_order.action_create_invoice()['res_id'])
            bill.invoice_date = fields.Date.today()
            bill.invoice_line_ids.price_unit = 10.0
            bill.action_post()

            # The delivery is now valued at 10 and its COGS are compensated after the lock date
            self.assertEqual(out_move.value, -10)
            self.assertFalse(invoice.line_ids.filtered(lambda l: l.display_type == 'cogs'))
            cogs_lines = self.env['account.move.line'].search([
                ('cogs_origin_id', 'in', invoice.invoice_line_ids.ids),
            ])
            self.assertRecordValues(cogs_lines.sorted('balance'), [
                {'account_id': self.account_stock_valuation.id, 'debit': 0, 'credit': 10, 'date': fields.Date.today()},
                {'account_id': self.account_expense.id, 'debit': 10, 'credit': 0, 'date': fields.Date.today()},
            ])
