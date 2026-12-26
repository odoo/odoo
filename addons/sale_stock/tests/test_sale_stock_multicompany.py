# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.addons.stock_account.tests.test_anglo_saxon_valuation_reconciliation_common import ValuationReconciliationTestCommon
from odoo.addons.sale.tests.common import TestSaleCommon
from odoo.fields import Command
from odoo.tests import tagged


@tagged('post_install', '-at_install')
class TestSaleStockMultiCompany(TestSaleCommon, ValuationReconciliationTestCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_data_2 = cls.setup_other_company()

        cls.warehouse_A = cls.company_data['default_warehouse']
        cls.warehouse_A2 = cls.env['stock.warehouse'].create({
            'name': 'WH B',
            'code': 'WHB',
            'company_id': cls.env.company.id,
            'partner_id': cls.env.company.partner_id.id,
        })
        cls.warehouse_B = cls.company_data_2['default_warehouse']

        cls.env.user.group_ids |= cls.env.ref('stock.group_stock_user')
        cls.env.user.group_ids |= cls.env.ref('stock.group_stock_multi_locations')
        cls.env.user.group_ids |= cls.env.ref('sales_team.group_sale_salesman')

        cls.env.user.with_company(cls.company_data['company']).property_warehouse_id = cls.warehouse_A.id
        cls.env.user.with_company(cls.company_data_2['company']).property_warehouse_id = cls.warehouse_B.id

    def test_warehouse_definition_on_so(self):

        partner = self.partner_a
        product = self.test_product_order

        sale_order_vals = {
            'partner_id': partner.id,
            'partner_invoice_id': partner.id,
            'partner_shipping_id': partner.id,
            'user_id': False,
            'company_id': self.env.company.id,
            'order_line': [(0, 0, {
                'name': product.name,
                'product_id': product.id,
                'product_uom_qty': 10,
                'price_unit': product.list_price})],
        }
        sale_order = self.env['sale.order']

        so_no_user = sale_order.create(sale_order_vals)
        self.assertFalse(so_no_user.user_id.property_warehouse_id)
        self.assertEqual(so_no_user.warehouse_id.id, self.warehouse_A.id)

        sale_order_vals2 = {
            'partner_id': partner.id,
            'partner_invoice_id': partner.id,
            'partner_shipping_id': partner.id,
            'company_id': self.env.company.id,
            'order_line': [(0, 0, {
                'name': product.name,
                'product_id': product.id,
                'product_uom_qty': 10,
                'price_unit': product.list_price})],
        }
        so_company_A = sale_order.with_company(self.env.company).create(sale_order_vals2)
        self.assertEqual(so_company_A.warehouse_id.id, self.warehouse_A.id)

        sale_order_vals3 = {
            'partner_id': partner.id,
            'partner_invoice_id': partner.id,
            'partner_shipping_id': partner.id,
            'company_id': self.company_data_2['company'].id,
            'order_line': [(0, 0, {
                'name': product.name,
                'product_id': product.id,
                'product_uom_qty': 10,
                'price_unit': product.list_price})],
        }
        so_company_B = sale_order.with_company(self.company_data_2['company']).create(sale_order_vals3)
        self.assertEqual(so_company_B.warehouse_id.id, self.warehouse_B.id)

    def test_sale_product_from_parent_company(self):
        """
        Check that a product from a company can be sold by a branch
        and that the resulting move can be created.
        """
        parent_company = self.env.company
        branch_company = self.env['res.company'].create({
            'name': 'Branch Company',
            'parent_id': parent_company.id,
        })

        self.product_a.company_id = parent_company

        sale_order = self.env['sale.order'].with_company(branch_company).create({
            'partner_id': self.partner_a.id,
            'order_line': [(0, 0, {
                'name': self.product_a.name,
                'product_id': self.product_a.id,
                'product_uom_qty': 1,
            })],
        })

        sale_order.action_confirm()

        self.assertTrue(sale_order.picking_ids.move_ids)

    def test_intercompany_transfer_sale_order_workflow(self):
        company2 = self.company_data_2['company']

        so = self.env['sale.order'].create({
            'partner_id': company2.partner_id.id,
            'order_line': [(0, 0, {
                'name': self.product_a.name,
                'product_id': self.product_a.id,
                'product_uom_qty': 5.0,
                'product_uom_id': self.product_a.uom_id.id,
                'price_unit': self.product_a.list_price})],
        })
        so.action_confirm()

        picking = so.picking_ids

        # create another move
        self.env['stock.move'].create({
            'picking_id': picking.id,
            'location_id': picking.location_id.id,
            'location_dest_id': picking.location_dest_id.id,
            'product_id': self.product_b.id,
            'product_uom_qty': 1,
            'uom_id': self.product_b.uom_id.id,
            'quantity': 1,
        })

        # ensure we have to moves in the picking
        self.assertEqual(len(picking.move_ids), 2)

        # make the moves as picked
        picking.move_ids.picked = True

        picking.button_validate()

        # make sure an order line is created for the new stock move
        self.assertEqual(len(picking.sale_id.order_line), 2)

    def test_intercompany_show_lot_on_invoice(self):
        """
        Check that lots and serial numbers are displayed on inter-companies invoices.
        """
        self.env.user.group_ids |= self.env.ref('stock_account.group_lot_on_invoice')
        company2 = self.company_data_2['company']
        self.product_a.write({
            'is_storable': 'True',
            'tracking': 'serial',
            'invoice_policy': 'delivery',
        })
        self.product_a.tracking = 'serial'
        sn = self.env['stock.lot'].create({'name': 'SN0012', 'product_id': self.product_a.id})
        self.env['stock.quant']._update_available_quantity(self.product_a, self.warehouse_A.lot_stock_id, 1.0, lot_id=sn)
        so = self.env['sale.order'].create({
            'partner_id': company2.partner_id.id,
            'order_line': [Command.create({
                'name': self.product_a.name,
                'product_id': self.product_a.id,
                'product_uom_qty': 1.0,
                'price_unit': self.product_a.list_price})],
        })
        so.action_confirm()
        delivery = so.picking_ids
        delivery.button_validate()
        invoice = so._create_invoices()
        invoice.action_post()
        self.assertEqual(
            [(rec['product_name'], rec['lot_id']) for rec in invoice._get_invoiced_lot_values()],
            [(self.product_a.name, sn.id)]
        )

    def test_intercompany_delivered_qty(self):
        """
        Test that when an inter-company route triggers moves across multiple companies,
        the delivered quantity on the SO line isn't doubled by the outgoing moves of the other company.
        Company A -> Sells to Customer
        Company B -> Supplies Inter-company Transit -> Supplies Company A
        """
        company_a = self.env.company
        company_b = self.company_data_2['company']

        self.product_a.is_storable = True

        interco_location = self.env.ref('stock.stock_location_inter_company')
        customer_location = self.env.ref('stock.stock_location_customers')
        vendor_location = self.env.ref('stock.stock_location_suppliers')

        wh_a = self.warehouse_A
        loc_a = wh_a.lot_stock_id

        wh_b = self.warehouse_B
        loc_b = wh_b.lot_stock_id

        self.env['stock.quant']._update_available_quantity(self.product_a, loc_b, 10.0)

        route = self.env['stock.route'].create({
            'name': 'Pull from B to A via Interco',
            'sale_selectable': True,
            'company_id': False,
            'rule_ids': [
                Command.create({
                    'name': 'Co B to Interco',
                    'action': 'pull',
                    'location_src_id': loc_b.id,
                    'location_dest_id': interco_location.id,
                    'picking_type_id': wh_b.out_type_id.id,
                    'procure_method': 'make_to_order',
                    'company_id': company_b.id,
                    'route_id': False,
                    'location_dest_from_rule': True,
                }),
                Command.create({
                    'name': 'Interco to Co A',
                    'action': 'pull',
                    'location_src_id': interco_location.id,
                    'location_dest_id': loc_a.id,
                    'picking_type_id': wh_a.int_type_id.id,
                    'procure_method': 'make_to_order',
                    'company_id': company_a.id,
                    'route_id': False,
                }),
            ]
        })
        route.rule_ids[0].route_id = route.id
        route.rule_ids[1].route_id = route.id

        self.product_a.route_ids = [Command.set([route.id])]

        customer = self.partner_a

        so = self.env['sale.order'].create({
            'partner_id': customer.id,
            'company_id': company_a.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'product_uom_qty': 5.0,
            })]
        })

        so.action_confirm()

        # At this point, we should have 4 moves generated:
        # 1. Vendor -> Co B (Company B)
        # 2. Co B -> Interco (Company B)
        # 3. Interco -> Co A (Company A)
        # 4. Co A -> Customer (Company A)
        moves = so.order_line.move_ids | self.env['stock.move'].search([
            ('product_id', '=', self.product_a.id),
            ('origin', 'ilike', so.name)
        ])

        vendor_move = moves.filtered(lambda m: m.location_id == vendor_location and m.location_dest_id == loc_b)
        vendor_move.quantity = 5.0
        vendor_move.picked = True
        vendor_move.picking_id.button_validate()

        interco_1 = moves.filtered(lambda m: m.location_id == loc_b and m.location_dest_id == interco_location)
        interco_1.quantity = 5.0
        interco_1.picked = True
        interco_1.picking_id.button_validate()

        interco_2 = moves.filtered(lambda m: m.location_id == interco_location and m.location_dest_id == loc_a)
        interco_2.quantity = 5.0
        interco_2.picked = True
        interco_2.picking_id.button_validate()

        delivery = moves.filtered(lambda m: m.location_id == loc_a and m.location_dest_id == customer_location)
        delivery.quantity = 5.0
        delivery.picked = True
        delivery.picking_id.button_validate()

        self.assertEqual(so.order_line.qty_delivered, 5.0, "Intercompany transfers are being counted incorrectly")

    def test_intercompany_warehouse_on_so(self):
        """
        Test that selecting a warehouse of another company on the SO properly triggers the delivery from another company
        """
        company_a = self.env.company
        customer_location = self.env.ref('stock.stock_location_customers')

        self.product_a.is_storable = True

        wh_b = self.warehouse_B
        loc_b = wh_b.lot_stock_id

        self.env['stock.quant']._update_available_quantity(self.product_a, loc_b, 10.0)

        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'company_id': company_a.id,
            'warehouse_id': wh_b.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'product_uom_qty': 5.0,
            })]
        })

        so.action_confirm()

        delivery = so.picking_ids
        self.assertRecordValues(delivery, [{
            'location_id': loc_b.id,
            'location_dest_id': customer_location.id,
            'partner_id': self.partner_a.id,
        }])
        delivery.move_ids.write({
            'quantity': 5,
            'picked': True,
        })
        delivery.button_validate()

        self.assertEqual(so.order_line.qty_delivered, 5.0, "Intercompany transfers are being counted incorrectly")

    def test_intercompany_resupply_shipment_not_delivered(self):
        """Check that the shipment of the company resupplying the selling company through the inter-company
        transit does not count as delivered on the sale order line."""
        company_a = self.env.company
        company_b = self.company_data_2['company']
        wh_a, wh_b = self.warehouse_A, self.warehouse_B
        interco_location = self.env.ref('stock.stock_location_inter_company')
        customer_location = self.env.ref('stock.stock_location_customers')

        self.product_a.is_storable = True
        self.env['stock.quant']._update_available_quantity(self.product_a, wh_a.lot_stock_id, 5.0)
        route = self.env['stock.route'].create({
            'name': 'Resupply B from A via Interco',
            'company_id': False,
            'rule_ids': [
                Command.create({
                    'name': 'Co B to Customer',
                    'action': 'pull',
                    'location_src_id': wh_b.lot_stock_id.id,
                    'location_dest_id': customer_location.id,
                    'picking_type_id': wh_b.out_type_id.id,
                    'procure_method': 'make_to_order',
                    'company_id': company_b.id,
                }),
                Command.create({
                    'name': 'Interco to Co B',
                    'action': 'pull',
                    'location_src_id': interco_location.id,
                    'location_dest_id': wh_b.lot_stock_id.id,
                    'picking_type_id': wh_b.in_type_id.id,
                    'procure_method': 'make_to_order',
                    'company_id': company_b.id,
                }),
                Command.create({
                    'name': 'Co A to Interco',
                    'action': 'pull',
                    'location_src_id': wh_a.lot_stock_id.id,
                    'location_dest_id': interco_location.id,
                    'picking_type_id': wh_a.out_type_id.id,
                    'procure_method': 'make_to_stock',
                    'company_id': company_a.id,
                    'location_dest_from_rule': True,
                }),
            ],
        })
        self.product_a.route_ids = [Command.set(route.ids)]

        so = self.env['sale.order'].with_company(company_b).create({
            'partner_id': self.partner_a.id,
            'company_id': company_b.id,
            'warehouse_id': wh_b.id,
            'order_line': [Command.create({'product_id': self.product_a.id, 'product_uom_qty': 5.0})],
        })
        so.action_confirm()

        moves = self.env['stock.move'].search([('product_id', '=', self.product_a.id)])
        self.assertRecordValues(moves.sorted('id'), [
            {'location_id': wh_b.lot_stock_id.id, 'location_dest_id': customer_location.id, 'company_id': company_b.id, 'sale_line_id': so.order_line.id},
            {'location_id': interco_location.id, 'location_dest_id': wh_b.lot_stock_id.id, 'company_id': company_b.id, 'sale_line_id': so.order_line.id},
            {'location_id': wh_a.lot_stock_id.id, 'location_dest_id': interco_location.id, 'company_id': company_a.id, 'sale_line_id': so.order_line.id},
        ])
        shipment_a = so.picking_ids.filtered(lambda p: p.picking_type_id == wh_a.out_type_id)
        shipment_a.move_ids.quantity = 5.0
        shipment_a.with_company(company_a).button_validate()
        self.assertEqual(so.order_line.qty_delivered, 0.0)

    def test_intercompany_resupply_delivered_qty(self):
        """Check that the receipt from the inter-company transit resupplying the selling company
        does not count as a return on the delivered quantity of the sale order line."""
        company_a = self.env.company
        company_b = self.company_data_2['company']
        wh_a, wh_b = self.warehouse_A, self.warehouse_B
        interco_location = self.env.ref('stock.stock_location_inter_company')
        customer_location = self.env.ref('stock.stock_location_customers')

        self.product_a.is_storable = True
        self.env['stock.quant']._update_available_quantity(self.product_a, wh_a.lot_stock_id, 5.0)
        route = self.env['stock.route'].create({
            'name': 'Resupply B from A via Interco',
            'company_id': False,
            'rule_ids': [
                Command.create({
                    'name': 'Co B to Customer',
                    'action': 'pull',
                    'location_src_id': wh_b.lot_stock_id.id,
                    'location_dest_id': customer_location.id,
                    'picking_type_id': wh_b.out_type_id.id,
                    'procure_method': 'make_to_order',
                    'company_id': company_b.id,
                }),
                Command.create({
                    'name': 'Interco to Co B',
                    'action': 'pull',
                    'location_src_id': interco_location.id,
                    'location_dest_id': wh_b.lot_stock_id.id,
                    'picking_type_id': wh_b.in_type_id.id,
                    'procure_method': 'make_to_order',
                    'company_id': company_b.id,
                }),
                Command.create({
                    'name': 'Co A to Interco',
                    'action': 'pull',
                    'location_src_id': wh_a.lot_stock_id.id,
                    'location_dest_id': interco_location.id,
                    'picking_type_id': wh_a.out_type_id.id,
                    'procure_method': 'make_to_stock',
                    'company_id': company_a.id,
                    'location_dest_from_rule': True,
                }),
            ],
        })
        self.product_a.route_ids = [Command.set(route.ids)]

        so = self.env['sale.order'].with_company(company_b).create({
            'partner_id': self.partner_a.id,
            'company_id': company_b.id,
            'warehouse_id': wh_b.id,
            'order_line': [Command.create({'product_id': self.product_a.id, 'product_uom_qty': 5.0})],
        })
        so.action_confirm()

        moves = self.env['stock.move'].search([('product_id', '=', self.product_a.id)])
        self.assertRecordValues(moves.sorted('id'), [
            {'location_id': wh_b.lot_stock_id.id, 'location_dest_id': customer_location.id, 'company_id': company_b.id},
            {'location_id': interco_location.id, 'location_dest_id': wh_b.lot_stock_id.id, 'company_id': company_b.id},
            {'location_id': wh_a.lot_stock_id.id, 'location_dest_id': interco_location.id, 'company_id': company_a.id},
        ])
        delivery, receipt_b, shipment_a = moves.sorted('id').picking_id
        for picking in (shipment_a, receipt_b):
            picking.move_ids.quantity = 5.0
            picking.with_company(picking.company_id).button_validate()
        self.assertEqual(so.order_line.qty_delivered, 0.0)

        delivery.move_ids.quantity = 5.0
        delivery.with_company(company_b).button_validate()
        self.assertEqual(so.order_line.qty_delivered, 5.0)
