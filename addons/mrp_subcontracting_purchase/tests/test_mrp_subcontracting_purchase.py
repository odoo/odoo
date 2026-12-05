# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
from datetime import datetime, timedelta
from json import loads

from freezegun import freeze_time

from odoo import Command
from odoo.fields import Date
from odoo.tests import Form, tagged, new_test_user

from odoo.addons.mrp_subcontracting_account.tests.test_subcontracting_account import TestAccountSubcontractingFlows

_logger = logging.getLogger(__name__)


@tagged('post_install', '-at_install')
class MrpSubcontractingPurchaseTest(TestAccountSubcontractingFlows):

    @classmethod
    def setUpClass(self):
        super().setUpClass()

        self.finished2, self.comp3 = self.env['product.product'].create([{
            'name': 'SuperProduct',
            'is_storable': True,
        }, {
            'name': 'Component',
            'type': 'consu',
        }])
        self.vendor = self.env['res.partner'].create({
            'name': 'Vendor',
        })

        self.bom_finished2 = self.env['mrp.bom'].create({
            'product_tmpl_id': self.finished2.product_tmpl_id.id,
            'type': 'subcontract',
            'subcontractor_ids': [(6, 0, self.subcontractor_partner1.ids)],
            'bom_line_ids': [(0, 0, {
                'product_id': self.comp3.id,
                'product_qty': 1,
            })],
        })

        self.finished3, self.comp4 = self.env['product.product'].create([{
            'name': 'Finished 3',
            'is_storable': True,
        }, {
            'name': 'Component 4',
            'type': 'consu',
        }])

        self.bom_finished3 = self.env['mrp.bom'].create({
            'product_tmpl_id': self.finished3.product_tmpl_id.id,
            'type': 'subcontract',
            'subcontractor_ids': [(6, 0, self.subcontractor_partner1.ids)],
            'bom_line_ids': [(0, 0, {
                'product_id': self.comp4.id,
                'product_qty': 1,
            })],
        })

    def return_picking(self, picking, quantity):
        return_form = Form(self.env['stock.return.picking'].with_context(active_id=picking.id, active_model='stock.picking'))
        return_wizard = return_form.save()
        return_wizard.product_return_moves.quantity = quantity
        new_picking = return_wizard._create_return()
        new_picking.move_ids.quantity = quantity
        new_picking.move_ids.picked = True
        new_picking.button_validate()
        return new_picking

    def test_bom_overview_availability(self):
        # Create routes for components and the main product
        self.comp2.bom_ids.unlink()
        self.env['product.supplierinfo'].create({
            'product_tmpl_id': self.finished.product_tmpl_id.id,
            'partner_id': self.subcontractor_partner1.id,
            'price': 1.0,
            'delay': 10
        })
        self.env['product.supplierinfo'].create({
            'product_tmpl_id': self.comp1.product_tmpl_id.id,
            'partner_id': self.subcontractor_partner1.id,
            'price': 648.0,
            'delay': 5
        })
        self.env['product.supplierinfo'].create({
            'product_tmpl_id': self.comp2.product_tmpl_id.id,
            'partner_id': self.subcontractor_partner1.id,
            'price': 648.0,
            'delay': 5
        })

        self.bom.produce_delay = 1
        self.bom.days_to_prepare_mo = 3

        # Add 4 units of each component to subcontractor's location
        subcontractor_location = self.env.company.subcontracting_location_id
        self.env['stock.quant']._update_available_quantity(self.comp1, subcontractor_location, 4)
        self.env['stock.quant']._update_available_quantity(self.comp2, subcontractor_location, 4)

        # Generate a report for 3 products: all products should be ready for production
        bom_data = self.env['report.mrp.report_bom_structure']._get_report_data(self.bom.id, 3)

        self.assertTrue(bom_data['lines']['components_available'])
        for component in bom_data['lines']['components']:
            self.assertEqual(component['quantity_on_hand'], 4)
            self.assertEqual(component['availability_state'], 'available')

        # Generate a report for 5 products: only 4 products should be ready for production
        bom_data = self.env['report.mrp.report_bom_structure']._get_report_data(self.bom.id, 5)

        self.assertFalse(bom_data['lines']['components_available'])
        for component in bom_data['lines']['components']:
            self.assertEqual(component['quantity_on_hand'], 4)
            self.assertEqual(component['availability_state'], 'estimated')

    def test_count_smart_buttons(self):
        """
        Test the source PO smart button both when the Resupply subcontractor rule is MTO and MTSO
        """
        resupply_sub_on_order_route = self.env['stock.route'].search([('name', '=', 'Resupply Subcontractor on Order')])
        (self.comp1 + self.comp2).write({'route_ids': [Command.link(resupply_sub_on_order_route.id)]})

        # Create 2 subcontracted PO's, one to be resupplied in MTO the other in MTSO
        purchase_orders = self.env['purchase.order'].create([{
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [Command.create({
                'name': 'finished',
                'product_id': self.finished.id,
                'product_qty': 1.0,
                'product_uom_id': self.finished.uom_id.id,
                'price_unit': 50.0}
            )],
        } for _ in range(2)])

        # Perform the flow in Flow once in mto and once in mtso
        for po, procure_method in zip(purchase_orders, ('make_to_order', 'mts_else_mto')):
            resupply_sub_on_order_route.rule_ids.procure_method = procure_method
            po.button_confirm()
            self.assertEqual(po.subcontracting_resupply_picking_count, 1)
            action1 = po.action_view_subcontracting_resupply()
            picking = self.env[action1['res_model']].browse(action1['res_id'])
            self.assertEqual(picking.subcontracting_source_purchase_count, 1)
            action2 = picking.action_view_subcontracting_source_purchase()
            po_action2 = self.env[action2['res_model']].browse(action2['res_id'])
            self.assertEqual(po_action2, po)

    def test_mixed_mto_subcontracting_source_button(self):
        """
        Test the PO/Picking link when a regular and a subcontracted
        PO are generated to fulfill the component demand of a common MO
        """
        mto_route = self.env.ref('stock.route_warehouse0_mto')
        mto_route.active = True
        resupply_route = self.env.ref('mrp_subcontracting.route_resupply_subcontractor_mto')

        final_product, regular_product, subcontracted_product, component = self.env['product.product'].create([{
            'name': 'Final Product',
            'is_storable': True,
        }, {
            'name': 'Regular Product',
            'is_storable': True,
            'route_ids': mto_route.ids,
        }, {
            'name': 'Subcontracted Product',
            'is_storable': True,
            'route_ids': mto_route.ids,
        }, {
            'name': 'Component',
            'is_storable': True,
            'route_ids': resupply_route.ids,
        }])

        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)])
        self.env['stock.quant']._update_available_quantity(component, warehouse.lot_stock_id, 10)

        self.env['product.supplierinfo'].create([{
            'partner_id': self.vendor.id,
            'product_tmpl_id': regular_product.product_tmpl_id.id,
        }, {
            'partner_id': self.subcontractor_partner1.id,
            'product_tmpl_id': subcontracted_product.product_tmpl_id.id,
        }])

        self.env['mrp.bom'].create([{
            'product_tmpl_id': final_product.product_tmpl_id.id,
            'type': 'normal',
            'bom_line_ids': [
                Command.create({'product_id': regular_product.id, 'product_qty': 1.0}),
                Command.create({'product_id': subcontracted_product.id, 'product_qty': 1.0}),
            ],
        }, {
            'product_tmpl_id': subcontracted_product.product_tmpl_id.id,
            'type': 'subcontract',
            'subcontractor_ids': [Command.link(self.subcontractor_partner1.id)],
            'bom_line_ids': [
                Command.create({'product_id': component.id, 'product_qty': 1.0})
            ],
        }])

        mo = self.env['mrp.production'].create({
            'product_id': final_product.id,
            'product_qty': 1.0,
        })
        mo.action_confirm()

        purchase_orders = mo.move_raw_ids.created_purchase_line_ids.order_id
        self.assertEqual(len(purchase_orders), 2)
        purchase_orders.button_confirm()

        regular_po = purchase_orders.filtered(lambda po: po.partner_id == self.vendor)
        subcontracted_po = purchase_orders.filtered(lambda po: po.partner_id == self.subcontractor_partner1)

        regular_receipt = regular_po.picking_ids
        subcontract_receipt = subcontracted_po.picking_ids
        action = subcontracted_po.action_view_subcontracting_resupply()
        resupply_picking = self.env[action['res_model']].browse(action['res_id'])

        # The regular and subcontracted product receipts should have 0 source POs
        # The resupply product picking (component) should should have 1
        self.assertRecordValues(regular_receipt | subcontract_receipt | resupply_picking, [
            {'subcontracting_source_purchase_count': 0},
            {'subcontracting_source_purchase_count': 0},
            {'subcontracting_source_purchase_count': 1},
        ])

        action = resupply_picking.action_view_subcontracting_source_purchase()
        self.assertEqual(self.env[action['res_model']].browse(action['res_id']), subcontracted_po)

    def test_subcontracted_component_resupply_smart_link(self):
        """ Two-level subcontracting, both subcontractors on the shared subcontracting location:
        finished (subcontractor_partner1)
            comp2 (vendor)
                comp2comp
        Receiving the finished product before any resupply should not remove the resupply of the
        comp2 PO, and receiving comp2 should still produce it.
        """
        self.warehouse.route_ids = [Command.link(self.env.ref('mrp_subcontracting.route_resupply_subcontractor_mto').id)]
        self.comp2_bom.write({'type': 'subcontract', 'subcontractor_ids': [Command.link(self.vendor.id)]})
        po_comp2, po_finished = self.env['purchase.order'].create([{
            'partner_id': partner.id,
            'order_line': [Command.create({'product_id': product.id, 'product_qty': 1})],
        } for partner, product in [(self.vendor, self.comp2), (self.subcontractor_partner1, self.finished)]])
        (po_comp2 | po_finished).button_confirm()
        comp2_mo = self.env['mrp.production'].search([('bom_id', '=', self.comp2_bom.id)])

        po_finished.picking_ids.button_validate()
        self.assertEqual(po_finished.picking_ids.state, 'done')
        self.assertEqual(po_comp2.subcontracting_resupply_picking_count, 1)

        po_comp2.picking_ids.button_validate()
        self.assertEqual(po_comp2.picking_ids.state, 'done')
        self.assertEqual(comp2_mo.state, 'done')

    def test_decrease_qty(self):
        """ Tests when a PO for a subcontracted product has its qty decreased after confirmation
        """

        self.finished.seller_ids.price = 50.0  # to merge the neg move
        product_qty = 5.0
        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [Command.create({
                'name': 'finished',
                'product_id': self.finished.id,
                'product_qty': product_qty,
                'product_uom_id': self.finished.uom_id.id,
                'price_unit': 50.0}
            )],
        })

        po.button_confirm()
        receipt = po.picking_ids
        sub_mo = receipt._get_subcontract_production()
        self.assertEqual(len(receipt), 1, "A receipt should have been created")
        self.assertEqual(receipt.move_ids.product_qty, product_qty, "Qty of subcontracted product to receive is incorrect")
        self.assertEqual(len(sub_mo), 1, "A subcontracting MO should have been created")
        self.assertEqual(sub_mo.product_qty, product_qty, "Qty of subcontracted product to produce is incorrect")

        # create a neg qty to proprogate to receipt
        lower_qty = product_qty - 1.0
        po.order_line.product_qty = lower_qty
        sub_mos = receipt._get_subcontract_production()
        self.assertEqual(receipt.move_ids.product_qty, lower_qty, "Qty of subcontracted product to receive should update (not validated yet)")
        self.assertEqual(len(sub_mos), 1, "Original subcontract MO should have absorbed qty change")
        self.assertEqual(sub_mo.product_qty, lower_qty, "Qty of subcontract MO should update (none validated yet)")

        # increase qty again
        po.order_line.product_qty = product_qty
        sub_mos = receipt._get_subcontract_production()
        self.assertEqual(sum(receipt.move_ids.mapped('product_qty')), product_qty, "Qty of subcontracted product to receive should update (not validated yet)")
        self.assertEqual(len(sub_mos), 1, "The subcontracted mo should have been updated")

        # check that a neg qty can't proprogate once receipt is done
        for move in receipt.move_ids:
            move.move_line_ids.quantity = move.product_qty
        receipt.move_ids.picked = True
        receipt.button_validate()
        self.assertEqual(receipt.state, 'done')
        self.assertEqual(sub_mos.state, 'done')

    def test_multilevel_subcontracting_manufacturing_chain(self):
        """ Check that the resupply pickings of different subcontractors sharing the same reference don't merge.
        Finished (Subcontracting - subcontractor_partner1)
            --> Comp 1
            --> Comp 2 (MTO, Subcontracting - vendor)
                    -> Comp2comp
        """
        self.warehouse.route_ids = [Command.link(self.env.ref('mrp_subcontracting.route_resupply_subcontractor_mto').id)]
        self.comp2_bom.write({
            'type': 'subcontract',
            'subcontractor_ids': [Command.set(self.vendor.ids)],
        })
        mto_route = self.env.ref('stock.route_warehouse0_mto')
        mto_route.active = True
        self.comp2.write({
            'route_ids': [Command.link(mto_route.id)],
            'seller_ids': [Command.create({'partner_id': self.vendor.id})],
        })
        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [Command.create({'product_id': self.finished.id, 'product_qty': 1.0})],
        })

        po.button_confirm()
        resupply_finished = po._get_subcontracting_resupplies()
        self.assertRecordValues(resupply_finished, [{'partner_id': self.subcontractor_partner1.commercial_partner_id.id}])
        self.assertEqual(resupply_finished.move_ids.product_id, self.comp1 | self.comp2)

        comp2_po = self.env['purchase.order'].search([('partner_id', '=', self.vendor.id)])
        self.assertEqual(comp2_po.order_line.product_id, self.comp2)

        comp2_po.button_confirm()
        resupply_comp2 = comp2_po._get_subcontracting_resupplies()
        self.assertRecordValues(resupply_finished, [{'partner_id': self.subcontractor_partner1.commercial_partner_id.id}])
        self.assertEqual(resupply_finished.move_ids.product_id, self.comp1 | self.comp2)
        self.assertRecordValues(resupply_comp2, [{'partner_id': self.vendor.id}])
        self.assertEqual(resupply_comp2.move_ids.product_id, self.comp2comp)

    def test_purchase_and_return01(self):
        """
        The user buys 10 x a subcontracted product P. He receives the 10
        products and then does a return with 3 x P. The test ensures that the
        final received quantity is correctly computed
        """
        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [(0, 0, {
                'name': self.finished2.name,
                'product_id': self.finished2.id,
                'product_uom_qty': 10,
                'product_uom_id': self.finished2.uom_id.id,
                'price_unit': 1,
            })],
        })
        po.button_confirm()

        mo = self.env['mrp.production'].search([('bom_id', '=', self.bom_finished2.id)])
        self.assertTrue(mo)

        receipt = po.picking_ids
        receipt.move_ids.quantity = 10
        receipt.move_ids.picked = True
        receipt.button_validate()

        return_form = Form(self.env['stock.return.picking'].with_context(active_id=receipt.id, active_model='stock.picking'))
        return_wizard = return_form.save()
        return_wizard.product_return_moves.quantity = 3
        return_wizard.product_return_moves.to_refund = True
        return_picking = return_wizard._create_return()
        return_picking.move_ids.quantity = 3
        return_picking.move_ids.picked = True
        return_picking.button_validate()

        self.assertEqual(self.finished2.qty_available, 7.0)
        self.assertEqual(po.order_line.qty_received, 7.0)

    def test_purchase_and_return02(self):
        """
        The user buys 10 x a subcontracted product P. He receives the 10
        products and then does a return with 3 x P (with the flag to_refund
        disabled and the subcontracting location as return location). The test
        ensures that the final received quantity is correctly computed
        """
        grp_multi_loc = self.env.ref('stock.group_stock_multi_locations')
        self.env.user.write({'group_ids': [(4, grp_multi_loc.id)]})

        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [(0, 0, {
                'name': self.finished2.name,
                'product_id': self.finished2.id,
                'product_uom_qty': 10,
                'product_uom_id': self.finished2.uom_id.id,
                'price_unit': 1,
            })],
        })
        po.button_confirm()

        mo = self.env['mrp.production'].search([('bom_id', '=', self.bom_finished2.id)])
        self.assertTrue(mo)

        receipt = po.picking_ids
        receipt.move_ids.quantity = 10
        receipt.move_ids.picked = True
        receipt.button_validate()

        return_form = Form(self.env['stock.return.picking'].with_context(active_id=receipt.id, active_model='stock.picking'))
        return_wizard = return_form.save()
        return_wizard.product_return_moves.quantity = 3
        return_wizard.product_return_moves.to_refund = False
        return_picking = return_wizard._create_return()
        return_picking.move_ids.quantity = 3
        return_picking.move_ids.picked = True
        return_picking.button_validate()

        self.assertEqual(self.finished2.qty_available, 7.0)
        self.assertEqual(po.order_line.qty_received, 10.0)

    def test_subcontracting_purchase_bill(self):
        (self.comp1 | self.comp2 | self.finished).categ_id = self.category_fifo_auto
        self.finished.purchase_method = 'purchase'
        po_form = Form(self.env['purchase.order'])
        po_form.partner_id = self.subcontractor_partner1
        with po_form.order_line.new() as po_line:
            po_line.product_id = self.finished
            po_line.product_qty = 2
            po_line.price_unit = 50   # should be 70
        po = po_form.save()
        po.button_confirm()
        # create bill
        po.action_create_invoice()
        aml = self.env['account.move.line'].search([('purchase_line_id', '=', po.order_line.id)])
        # add 50 per unit ( 50 x 1 ) = 50 extra valuation
        aml.price_unit = 60
        aml.move_id.invoice_date = Date.today()
        aml.move_id.action_post()
        amls = self.env['account.move.line'].search([
            ('product_id', 'in', (self.comp1 | self.comp2 | self.finished).ids)
        ])
        self.assertRecordValues(amls, [
            {'account_id': self.account_stock_valuation.id, 'debit': 120, 'product_id': self.finished.id},
        ])

        # receive subcontracted product (MO will be done)
        receipt = po.picking_ids
        receipt.move_ids.picked = True
        receipt.button_validate()
        # Total value of subcontracted product = 60 new price + components (20 + 40)
        self.assertEqual(self.finished.total_value, 180)
        self.assertEqual(self.finished.standard_price, 90)
        amls = self.env['account.move.line'].search([
            ('product_id', 'in', (self.comp1 | self.comp2 | self.finished).ids)
        ])
        self.assertRecordValues(amls, [
            {'account_id': self.account_production.id, 'debit': 0, 'credit': 60, 'product_id': self.finished.id},
            {'account_id': self.account_stock_valuation.id, 'debit': 60, 'credit': 0, 'product_id': self.finished.id},
            {'account_id': self.account_stock_valuation.id, 'debit': 0, 'credit': 20, 'product_id': self.comp1.id},
            {'account_id': self.account_production.id, 'debit': 20, 'credit': 0, 'product_id': self.comp1.id},
            {'account_id': self.account_stock_valuation.id, 'debit': 0, 'credit': 40, 'product_id': self.comp2.id},
            {'account_id': self.account_production.id, 'debit': 40, 'credit': 0, 'product_id': self.comp2.id},
            {'account_id': self.account_stock_valuation.id, 'debit': 120, 'credit': 0, 'product_id': self.finished.id},
        ])

    def test_purchase_and_exchange(self):
        """
        The user buys 10 x a subcontracted product P. He receives the 10
        products and then does a return for exchange with 3 x P. The test
        ensures that the final received quantity is correctly computed.
        """
        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [Command.create({
                'product_id': self.finished2.id,
                'product_uom_qty': 10,
            })],
        })
        po.button_confirm()

        receipt = po.picking_ids
        receipt.move_ids.quantity = 10
        receipt.move_ids.picked = True
        receipt.button_validate()

        return_form = Form(self.env['stock.return.picking'].with_context(active_id=receipt.id, active_model='stock.picking'))
        return_wizard = return_form.save()
        return_wizard.product_return_moves.quantity = 3
        action = return_wizard.action_create_exchanges()

        return_picking = self.env['stock.picking'].browse(action['res_id'])
        return_picking.move_ids.quantity = 3
        return_picking.move_ids.picked = True
        return_picking.button_validate()
        self.assertEqual(po.order_line.qty_received, 7.0)

        exchange_picking = self.env['stock.picking'].search([('return_id', '=', return_picking.id)])
        exchange_picking.move_ids.quantity = 3
        exchange_picking.move_ids.picked = True
        exchange_picking.button_validate()
        self.assertEqual(po.order_line.qty_received, 10.0)

        subcontract_location = self.env.company.subcontracting_location_id
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.finished2, self.warehouse.lot_stock_id), 10.0)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.finished2, subcontract_location), 0.0)

    def test_purchase_and_exchange_cross_warehouse_subcontracting(self):
        """
        Make an exchange of a product but for a subcontractor
        with another WH's stock as subcontracting location.
        """
        warehouse_2 = self.env['stock.warehouse'].create({
            'name': 'Warehouse 2',
            'code': 'WH2',
        })
        self.subcontractor_partner1.property_stock_subcontractor = warehouse_2.lot_stock_id

        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [Command.create({
                'product_id': self.finished2.id,
                'product_uom_qty': 5,
            })],
        })
        po.button_confirm()

        receipt = po.picking_ids
        receipt.move_ids.quantity = 5
        receipt.move_ids.picked = True
        receipt.button_validate()
        self.assertEqual(po.order_line.qty_received, 5)

        return_to_subcontractor = self.return_picking(receipt, 4)
        self.assertEqual(po.order_line.qty_received, 1)
        _ = self.return_picking(return_to_subcontractor, 4)
        self.assertEqual(po.order_line.qty_received, 5)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.finished2, self.warehouse.lot_stock_id), 5)

    def test_purchase_and_return_chain(self):
        """
        Ensure a return chain for a subcontracted product correctly updates the
        PO's qty_received.
        """
        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [Command.create({
                'product_id': self.finished2.id,
                'product_uom_qty': 5,
            })],
        })
        po.button_confirm()

        receipt = po.picking_ids
        receipt.move_ids.quantity = 5
        receipt.move_ids.picked = True
        receipt.button_validate()
        self.assertEqual(po.order_line.qty_received, 5)

        # Return > Return of 4 units
        return_to_subcontractor_1 = self.return_picking(receipt, 4)
        self.assertEqual(po.order_line.qty_received, 1)
        return_of_return_1 = self.return_picking(return_to_subcontractor_1, 4)
        self.assertEqual(po.order_line.qty_received, 5)

        # Return > Return of 3 units
        return_to_subcontractor_2 = self.return_picking(return_of_return_1, 3)
        self.assertEqual(po.order_line.qty_received, 2)
        _ = self.return_picking(return_to_subcontractor_2, 3)
        self.assertEqual(po.order_line.qty_received, 5)

        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.finished2, self.warehouse.lot_stock_id), 5)

    def test_subcontracting_resupply_price_diff(self):
        """Test that the price difference is correctly computed when a subcontracted
        product is resupplied.
        """
        (self.comp1 | self.comp2 | self.finished).categ_id = self.category_standard_auto

        stock_price_diff_acc_id = self.env['account.account'].create({
            'name': 'default_account_stock_price_diff',
            'code': 'STOCKDIFF',
            'reconcile': True,
            'account_type': 'asset_current',
        })
        self.finished.categ_id.property_price_difference_account_id = stock_price_diff_acc_id

        self.comp1.standard_price = 10.0
        self.comp2.standard_price = 20.0
        self.finished.standard_price = 100

        # Create a PO for 1 finished product.
        po_form = Form(self.env['purchase.order'])
        po_form.partner_id = self.subcontractor_partner1
        with po_form.order_line.new() as po_line:
            po_line.product_id = self.finished
            po_line.product_qty = 2
            po_line.price_unit = 50
        po = po_form.save()
        po.button_confirm()

        action = po.action_view_subcontracting_resupply()
        resupply_picking = self.env[action['res_model']].browse(action['res_id'])
        resupply_picking.move_ids.quantity = 2
        resupply_picking.move_ids.picked = True
        resupply_picking.button_validate()

        action = po.action_view_picking()
        final_picking = self.env[action['res_model']].browse(action['res_id'])
        final_picking.move_ids.quantity = 2
        final_picking.move_ids.picked = True
        final_picking.button_validate()

        action = po.action_create_invoice()
        invoice = self.env['account.move'].browse(action['res_id'])
        invoice.invoice_date = Date.today()
        invoice.invoice_line_ids.quantity = 1
        invoice.action_post()

        # price diff line should be 50 - 100 + 10 + 20
        price_diff_line = invoice.line_ids.filtered(lambda m: m.account_id == stock_price_diff_acc_id)
        self.assertEqual(price_diff_line.credit, 20)

    def test_subcontracting_multi_currency_price_diff(self):
        """ Ensure the price difference lines are computed correctly when the company
            currency and invoice currency differ
        """
        currency_grp = self.env.ref('base.group_multi_currency')
        self.env.user.write({'group_ids': [(4, currency_grp.id)]})

        self.env.company.anglo_saxon_accounting = True
        product_category_all = self.product_category
        product_category_all.property_cost_method = 'standard'
        product_category_all.property_valuation = 'real_time'
        self._setup_category_stock_journals()

        stock_price_diff_acc_id = self.env['account.account'].create({
            'name': 'default_account_stock_price_diff',
            'code': 'STOCKDIFF',
            'reconcile': True,
            'account_type': 'asset_current',
        })
        product_category_all.property_price_difference_account_id = stock_price_diff_acc_id

        self.comp1.standard_price = 10.0
        self.comp2.standard_price = 20.0
        self.finished.standard_price = 100

        mock_currency = self.env['res.currency'].create({
            'name': 'MOCK',
            'symbol': 'MC',
        })
        self.env['res.currency.rate'].create({
            'name': '2023-01-01',
            'company_rate': 2.0,
            'currency_id': mock_currency.id,
            'company_id': self.env.company.id,
        })

        # Create a PO for 1 finished product.
        po_form = Form(self.env['purchase.order'])
        po_form.partner_id = self.subcontractor_partner1
        po_form.currency_id = mock_currency
        with po_form.order_line.new() as po_line:
            po_line.product_id = self.finished
            po_line.product_qty = 1
            # Ideally, 100 - 10 - 20 = 70 USD
            # We will create a price diff of 10 USD
            # 60 USD * 2 = 120 MC
            po_line.price_unit = 120
        po = po_form.save()
        po.button_confirm()

        action = po.action_view_picking()
        final_picking = self.env[action['res_model']].browse(action['res_id'])
        final_picking.move_ids.quantity = 1
        final_picking.move_ids.picked = True
        final_picking.button_validate()

        action = po.action_create_invoice()
        invoice = self.env['account.move'].browse(action['res_id'])
        invoice.invoice_date = Date.today()
        invoice.invoice_line_ids.quantity = 1
        invoice.action_post()

        # price diff line should be 100 - 60 - 10 - 20
        price_diff_line = invoice.line_ids.filtered(lambda m: m.account_id == stock_price_diff_acc_id)
        self.assertEqual(price_diff_line.credit, 10)

    def test_subcontracting_price_diff_billing_user(self):
        """ Ensure a user with billing rights only can post the bill of a subcontracted
            product using the standard cost method
        """
        self.env.company.anglo_saxon_accounting = True
        self._setup_category_stock_journals()

        stock_price_diff_acc_id = self.env['account.account'].create({
            'name': 'default_account_stock_price_diff',
            'code': 'STOCKDIFF',
            'reconcile': True,
            'account_type': 'asset_current',
        })
        self.category_standard_auto.property_price_difference_account_id = stock_price_diff_acc_id

        (self.comp1 | self.comp2 | self.finished).categ_id = self.category_standard_auto
        self.comp1.standard_price = 10.0
        self.comp2.standard_price = 20.0
        self.finished.standard_price = 100

        po_form = Form(self.env['purchase.order'])
        po_form.partner_id = self.subcontractor_partner1
        with po_form.order_line.new() as po_line:
            po_line.product_id = self.finished
            po_line.product_qty = 1
            po_line.price_unit = 60
        po = po_form.save()
        po.button_confirm()

        action = po.action_view_picking()
        final_picking = self.env[action['res_model']].browse(action['res_id'])
        final_picking.move_ids.quantity = 1
        final_picking.move_ids.picked = True
        final_picking.button_validate()

        action = po.action_create_invoice()
        invoice = self.env['account.move'].browse(action['res_id'])
        invoice.invoice_date = Date.today()

        billing_user = new_test_user(self.env, login='billing_user', groups='base.group_user,account.group_account_invoice')
        invoice.with_user(billing_user).action_post()

        # price diff line should be 100 - 60 - 10 - 20
        price_diff_line = invoice.line_ids.filtered(lambda m: m.account_id == stock_price_diff_acc_id)
        self.assertEqual(price_diff_line.credit, 10)

    def test_subcontract_product_price_change(self):
        """ Create a PO for subcontracted product, receive the product (finish MO),
            create vendor bill and edit the product price, confirm the bill.
            An extra SVL should be created to correct the valuation of the product
            Also check account move data for real time inventory
        """
        (self.comp1 | self.comp2 | self.finished).categ_id = self.category_fifo_auto
        purchase = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [Command.create({
                'name': self.finished.name,
                'product_id': self.finished.id,
                'product_uom_qty': 1,
                'product_uom_id': self.finished.uom_id.id,
                'price_unit': 100,
            })],
        })
        purchase.button_confirm()
        # receive subcontracted product (MO will be done)
        receipt = purchase.picking_ids
        receipt.move_ids.picked = True
        receipt.button_validate()
        self.assertEqual(self.finished.total_value, 130)
        # create bill
        purchase.action_create_invoice()
        aml = self.env['account.move.line'].search([('purchase_line_id', '=', purchase.order_line.id)])
        # add 50 per unit ( 50 x 1 ) = 50 extra valuation
        aml.price_unit = 150
        aml.move_id.invoice_date = Date.today()
        aml.move_id.action_post()
        # Total value of subcontracted product should be updated by the invoice
        self.assertEqual(self.finished.total_value, 180)
        self.assertEqual(self.finished.standard_price, 180)

    def test_return_and_decrease_pol_qty(self):
        """
        Buy and receive 10 subcontracted products. Return one. Then adapt the
        demand on the PO to 9.
        """
        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [(0, 0, {
                'name': self.finished2.name,
                'product_id': self.finished2.id,
                'product_qty': 10,
                'product_uom_id': self.finished2.uom_id.id,
                'price_unit': 1,
            })],
        })
        po.button_confirm()

        receipt = po.picking_ids
        receipt.move_ids.quantity = 10
        receipt.button_validate()

        return_form = Form(self.env['stock.return.picking'].with_context(active_id=receipt.id, active_model='stock.picking'))
        wizard = return_form.save()
        wizard.product_return_moves.quantity = 1.0
        return_picking = wizard._create_return()
        return_picking.move_ids.quantity = 1.0
        return_picking.button_validate()

        pol = po.order_line
        pol.product_qty = 9.0

        self.assertEqual(pol.qty_received, 9.0)
        self.assertEqual(pol.product_qty, 9.0)
        self.assertEqual(len(po.picking_ids), 2)
        warehouse = po.picking_ids.move_ids.warehouse_id
        self.assertRecordValues(po.picking_ids.move_ids, [
            {'location_dest_id': warehouse.lot_stock_id.id, 'quantity': 10.0, 'state': 'done'},
            {'location_dest_id': self.company.subcontracting_location_id.id, 'quantity': 1.0, 'state': 'done'},
        ])

    def test_subcontracting_lead_days(self):
        """ Test the lead days computation for subcontracting. Subcontracting delay =
            max(Vendor lead time, Manufacturing lead time + DTPMO) + Days to Purchase
        """
        rule = self.env['stock.rule'].search([
            ('action', '=', 'buy'),
            ('company_id', '=', self.company.id),
        ], limit=1)

        self.company.days_to_purchase = 2
        # Case 1 Vendor lead time >= Manufacturing lead time + DTPMO
        seller = self.env['product.supplierinfo'].create({
            'product_tmpl_id': self.finished.product_tmpl_id.id,
            'partner_id': self.subcontractor_partner1.id,
            'price': 12.0,
            'delay': 10,
        })

        self.bom.produce_delay = 3
        self.bom.days_to_prepare_mo = 4
        delays, _ = rule._get_lead_days(self.finished, supplierinfo=seller)
        self.assertEqual(delays['total_delay'], seller.delay + self.company.days_to_purchase)
        # Case 2 Vendor lead time < Manufacturing lead time + DTPMO
        self.bom.produce_delay = 5
        self.bom.days_to_prepare_mo = 6
        delays, _ = rule._get_lead_days(self.finished, supplierinfo=seller)
        self.assertEqual(delays['total_delay'], self.bom.produce_delay + self.bom.days_to_prepare_mo + self.company.days_to_purchase)

    def test_subcontracting_lead_days_on_overview(self):
        """Test on the BOM overview, the lead days and resupply availability are
        correctly computed. The dtpmo on the bom should be used for the lead days,
        while the resupply availability should be based on the calculated dtpmo.
        """
        # should be added in all cases
        self.company.days_to_purchase = 5
        self.comp2.bom_ids.unlink()

        self.finished.seller_ids.write({
            'price': 648,
            'delay': 15,
        })
        self.env['product.supplierinfo'].create({
            'product_tmpl_id': self.comp1.product_tmpl_id.id,
            'partner_id': self.vendor.id,
            'price': 648.0,
            'delay': 10
        })
        self.env['product.supplierinfo'].create({
            'product_tmpl_id': self.comp2.product_tmpl_id.id,
            'partner_id': self.vendor.id,
            'price': 648.0,
            'delay': 6
        })
        self.bom.produce_delay = 10
        self.bom.days_to_prepare_mo = 0

        # Case 1: Vendor lead time >= Manufacturing lead time + DTPMO on BOM
        bom_data = self.env['report.mrp.report_bom_structure']._get_bom_data(self.bom, self.warehouse, self.finished)
        self.assertEqual(bom_data['lead_time'], 15 + 5 + 0,
            "Lead time = Purchase lead time(finished) + Days to Purchase + DTPMO on BOM")
        # Resupply delay = 0 (received from MRP, where route type != "manufacture")
        # Vendor lead time = 10 (finished product supplier delay)
        # Manufacture lead time = 10 (BoM.produce_delay)
        # Max purchase component delay = max delay(comp1, comp2) + days_to_purchase = 20
        self.assertEqual(bom_data['resupply_avail_delay'], 0 + 10 + 20 + 5,
            'Resupply avail delay = Resupply delay + Max(Vendor lead time, Manufacture lead time)'
            ' + Max purchase component delay + Days to Purchase'
        )

        # Case 2: Vendor lead time < Manufacturing lead time + DTPMO on BOM
        self.bom.action_compute_bom_days()
        self.assertEqual(self.bom.days_to_prepare_mo, 10 + 5,
            "DTPMO = Purchase lead time(comp1) + Days to Purchase")

        self.bom.days_to_prepare_mo = 10
        # Temp increase BoM.produce_delay, to check if it is now used in the final calculation
        self.bom.produce_delay = 30

        bom_data = self.env['report.mrp.report_bom_structure']._get_bom_data(self.bom, self.warehouse, self.finished)
        self.assertEqual(bom_data['lead_time'], 30 + 5 + 10,
            "Lead time = Manufacturing lead time + Days to Purchase + DTPMO on BOM")
        # Resupply delay = 0 (received from MRP, where route type != "manufacture")
        # Vendor lead time = 15 (finished product supplier delay)
        # Manufacture lead time = 30 (BoM.produce_delay)
        # Max purchase component delay = max delay(comp1, comp2) + days_to_purchase = 15
        self.assertEqual(bom_data['resupply_avail_delay'], 0 + 30 + 15 + 5,
            'Resupply avail delay = Resupply delay + Max(Vendor lead time, Manufacture lead time)'
            ' + Max purchase component delay + Days to Purchase'
        )
        # Continue the test with the original produce_delay
        self.bom.produce_delay = 10

        # Update stock for components, calculate DTPMO should be 0
        self.env['stock.quant']._update_available_quantity(self.comp1, self.company.subcontracting_location_id, 100)
        self.env['stock.quant']._update_available_quantity(self.comp2, self.company.subcontracting_location_id, 100)
        self.env.invalidate_all()   # invalidate cache to get updated qty_available
        # Case 1: Vendor lead time >= Manufacturing lead time + DTPMO on BOM
        self.bom.days_to_prepare_mo = 2
        bom_data = self.env['report.mrp.report_bom_structure']._get_bom_data(self.bom, self.warehouse, self.finished)
        self.assertEqual(bom_data['lead_time'], 15 + 5,
            "Lead time = Purchase lead time(finished) + Days to Purchase")
        for component in bom_data['components']:
            self.assertEqual(component['availability_state'], 'available')
        # Case 2: Vendor lead time < Manufacturing lead time + DTPMO on BOM
        self.bom.action_compute_bom_days()
        self.assertEqual(self.bom.days_to_prepare_mo, 10 + 5,
            "DTPMO = Purchase lead time(comp1) + Days to Purchase")
        bom_data = self.env['report.mrp.report_bom_structure']._get_bom_data(self.bom, self.warehouse, self.finished)
        self.assertEqual(bom_data['lead_time'], 10 + 5 + 15,
            "Lead time = Manufacturing lead time + Days to Purchase + DTPMO on BOM")
        for component in bom_data['components']:
            self.assertEqual(component['availability_state'], 'available')

    def test_resupply_order_buy_mto(self):
        """ Test a subcontract component can has resupply on order + buy + mto route"""
        mto_route = self.env.ref('stock.route_warehouse0_mto')
        mto_route.active = True
        resupply_sub_on_order_route = self.env['stock.route'].search([('name', '=', 'Resupply Subcontractor on Order')])
        self.comp2.bom_ids.unlink()
        (self.comp1 | self.comp2).write({
             'route_ids': [
                Command.link(resupply_sub_on_order_route.id),
                Command.link(mto_route.id)],
             'seller_ids': [Command.create({
                 'partner_id': self.vendor.id,
             })],
            })

        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [Command.create({
                'name': 'finished',
                'product_id': self.finished.id,
                'product_qty': 1.0,
                'product_uom_id': self.finished.uom_id.id,
                'price_unit': 50.0}
            )],
        })

        po.picking_type_id.warehouse_id.route_ids = [Command.link(self.env.ref('mrp_subcontracting.route_resupply_subcontractor_mto').id)]
        po.button_confirm()
        ressuply_pick = self.env['stock.picking'].search([('location_dest_id', '=', self.company.subcontracting_location_id.id)])
        self.assertEqual(len(ressuply_pick.move_ids), 2)
        self.assertEqual(ressuply_pick.move_ids.mapped('product_id'), self.comp1 | self.comp2)

        # should have create a purchase order for the components
        comp_po = self.env['purchase.order'].search([('partner_id', '=', self.vendor.id)])
        self.assertEqual(len(comp_po.order_line), 2)
        self.assertEqual(comp_po.order_line.mapped('product_id'), self.comp1 | self.comp2)
        # confirm the po should create stock moves linked to the resupply
        comp_po.button_confirm()
        comp_receipt = comp_po.picking_ids
        self.assertEqual(comp_receipt.move_ids.move_dest_ids, ressuply_pick.move_ids)

        # validate the comp receipt should reserve the resupply
        self.assertEqual(ressuply_pick.state, 'waiting')
        comp_receipt.move_ids.quantity = 1
        comp_receipt.move_ids.picked = True
        comp_receipt.button_validate()
        self.assertEqual(ressuply_pick.state, 'assigned')

    def test_forecast_of_subcontracted_component(self):
        """
        Check that the expected availability of an MTO subcontracted component coincides with
        its linked subcontracted receipt expected date.
        """
        mto_route = self.env.ref('stock.route_warehouse0_mto')
        mto_route.active = True
        subcontracted_component = self.finished
        subcontracted_component.route_ids = [Command.link(mto_route.id)]
        final_product = self.env['product.product'].create({
            'name': 'Regular manufactured product',
            'is_storable': True,
        })
        self.env['mrp.bom'].create({
            'product_tmpl_id': final_product.product_tmpl_id.id,
            'bom_line_ids': [Command.create({'product_id': subcontracted_component.id, 'product_qty': 1})],
        })
        production = self.env['mrp.production'].create({'product_id': final_product.id})
        production.action_confirm()

        component_move = production.move_raw_ids
        subcontracted_po = component_move.reference_ids.purchase_ids
        subcontracted_po.button_confirm()

        receipt_move = subcontracted_po.picking_ids.move_ids
        self.assertRecordValues(component_move, [{'move_orig_ids': receipt_move.ids, 'forecast_availability': 1.0, 'forecast_expected_date': receipt_move.date}])

    def test_subcontract_with_multi_receipts(self):
        """
        Compute the value of a subcontract move with multiple receipts
        Up to 18.4: a stock move could have multiple move_dest_ids
        """
        self.env['mrp.bom'].create({
            'product_tmpl_id': self.product.product_tmpl_id.id,
            'product_qty': 1.0,
            'type': 'subcontract',
            'subcontractor_ids': [(4, self.subcontractor_partner1.id)],
        })
        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [Command.create({
                'product_id': self.product.id,
                'product_qty': 5,
                'product_uom_id': self.product.uom_id.id,
            })],
        })
        po.button_confirm()

        self.assertEqual(len(po.picking_ids), 1)
        self.assertEqual(len(po.picking_ids.move_line_ids), 1)

        po.picking_ids.move_line_ids.quantity = 2
        Form.from_action(self.env, po.picking_ids.button_validate()).save().process()

        po.picking_ids.filtered(lambda x: x.state == 'assigned').button_validate()

        subcontract_mo_move = po.picking_ids.move_ids.move_orig_ids[0]
        subcontract_mo_move.move_dest_ids = po.picking_ids.move_ids
        self.assertEqual(len(subcontract_mo_move.move_dest_ids), 2)

        self.assertEqual(subcontract_mo_move._get_value_from_account_move(1).get('value'), 20.0)

    def test_update_qty_purchased_with_subcontracted_product(self):
        """
        Test That we can update the quantity of a purchase order line with a subcontracted product
        """
        mto_route = self.env.ref('stock.route_warehouse0_mto')
        mto_route.active = True
        self.comp2.bom_ids.unlink()
        self.finished.route_ids = mto_route.ids
        self.env['product.supplierinfo'].create({
            'product_id': self.finished.id,
            'partner_id': self.vendor.id,
            'price': 12.0,
            'delay': 0
        })

        mo = self.env['mrp.production'].create({
            'product_id': self.finished2.id,
            'product_qty': 3.0,
            'move_raw_ids': [(0, 0, {
                'product_id': self.finished.id,
                'product_uom_qty': 3.0,
                'product_uom': self.finished.uom_id.id,
            })]
        })
        mo.action_confirm()
        po = self.env['purchase.order.line'].search([('product_id', '=', self.finished.id)]).order_id
        po.button_confirm()
        self.assertEqual(len(po.picking_ids), 1)
        picking = po.picking_ids
        picking.move_ids.quantity = 2.0
        # When we validate the picking manually, we create a backorder.
        Form.from_action(self.env, picking.button_validate()).save().process()
        self.assertEqual(len(po.picking_ids), 2)
        picking.backorder_ids.action_cancel()
        self.assertEqual(picking.backorder_ids.state, 'cancel')
        po.order_line.product_qty = 2.0
        self.assertEqual(po.order_line.product_qty, 2.0)

    def test_increase_qty_purchased_on_po_with_subcontracted_product(self):
        """
        Test that when we increase the qty purchased on a purchase order,
        it should create a new picking and a new subcontracting mo.
        Also test that when we modify the quantity of the new MO, it only impacts
        its related moves.
        """
        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [Command.create({
                'product_id': self.finished.id,
                'product_qty': 2,
            })],
        })
        po.button_confirm()

        self.assertEqual(len(po.picking_ids), 1)
        mo = po.picking_ids.move_ids.move_orig_ids.production_id
        po.picking_ids.button_validate()
        po.order_line.product_qty = 5
        self.assertEqual(len(po.picking_ids), 2)
        self.assertEqual(po.picking_ids[0].move_ids.move_orig_ids.production_id, mo)
        self.assertEqual(len(po.picking_ids[1].move_ids.move_orig_ids), 1)
        self.assertNotEqual(po.picking_ids[1].move_ids.move_orig_ids.production_id, mo)
        # change the quantity of the new mo and check it doesn't affect the first mo and picking
        new_mo = po.picking_ids[1].move_ids[0].move_orig_ids.production_id
        self.env['change.production.qty'].create({'mo_id': new_mo.id, 'product_qty': 5}).change_prod_qty()
        new_mo.qty_producing = 5
        new_mo.button_mark_done()
        self.assertEqual(po.picking_ids[0].move_ids[0].move_orig_ids.production_id.product_qty, 2)
        self.assertEqual(po.picking_ids[0].move_ids.move_line_ids.quantity, 2)
        self.assertEqual(po.picking_ids[1].move_ids[0].move_orig_ids.move_line_ids[0].quantity, 5)

    def test_mrp_report_bom_structure_subcontracting_quantities(self):
        """Testing quantities and availablility states in subcontracted BoM report
        1. Create a BoM of a finished product with a single component
        2. Update the on hand quantity of BoM to 100
        3. Move 20 components to subcontracting location
        4. Check that the free/on-hand quantity of component is 100 (sum of warehouse stock and subcontracting location stock)
        5. Check that producible quantity of 'Product' is equal to only subcontractor location stock
        6. Check availability states when:
            6a. Search quantity <= subcontractor quantity: component is available
            6b. Subcontractor quantity <= search quantity <= total quantity: component is available
            6c. Total quantity < search quantity: component is unavailable
        """
        search_qty_less_than_or_equal_moved = 10
        moved_quantity_to_subcontractor = 20
        total_component_quantity = 100
        search_qty_more_than_total = 110

        resupply_route = self.env['stock.route'].search([('name', '=', 'Resupply Subcontractor on Order')])
        finished, component = self.env['product.product'].create([{
            'name': 'Finished Product',
            'is_storable': True,
            'seller_ids': [(0, 0, {'partner_id': self.subcontractor_partner1.id})]
        }, {
            'name': 'Component',
            'is_storable': True,
            'route_ids': [(4, resupply_route.id)],
        }])

        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': finished.product_tmpl_id.id,
            'product_qty': 1.0,
            'type': 'subcontract',
            'subcontractor_ids': [(4, self.subcontractor_partner1.id)],
            'bom_line_ids': [(0, 0, {'product_id': component.id, 'product_qty': 1.0})],
        })

        self.env['stock.quant']._update_available_quantity(component, self.warehouse.lot_stock_id, total_component_quantity)
        # Check quantity was updated
        self.assertEqual(component.virtual_available, total_component_quantity)
        self.assertEqual(component.qty_available, total_component_quantity)

        quantity_before_move = self.env['stock.quant']._get_available_quantity(component, self.subcontractor_partner1.property_stock_subcontractor, allow_negative=True)
        picking_form = Form(self.env['stock.picking'])
        picking_form.picking_type_id = self.warehouse.subcontracting_resupply_type_id
        picking_form.partner_id = self.subcontractor_partner1
        with picking_form.move_ids.new() as move:
            move.product_id = component
            move.product_uom_qty = moved_quantity_to_subcontractor
        picking = picking_form.save()
        picking.action_confirm()
        picking.move_ids.quantity = moved_quantity_to_subcontractor
        picking.move_ids.picked = True
        picking.button_validate()
        quantity_after_move = self.env['stock.quant']._get_available_quantity(component, self.subcontractor_partner1.property_stock_subcontractor, allow_negative=True)
        self.assertEqual(quantity_after_move, quantity_before_move + moved_quantity_to_subcontractor)

        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom.id, searchQty=search_qty_less_than_or_equal_moved, searchVariant=False)
        self.assertEqual(report_values['lines']['components'][0]['quantity_available'], moved_quantity_to_subcontractor)
        self.assertEqual(report_values['lines']['components'][0]['quantity_on_hand'], moved_quantity_to_subcontractor)
        self.assertEqual(report_values['lines']['quantity_available'], 0)
        self.assertEqual(report_values['lines']['quantity_on_hand'], 0)
        self.assertEqual(report_values['lines']['producible_qty'], moved_quantity_to_subcontractor)
        self.assertEqual(report_values['lines']['stock_avail_state'], 'unavailable')

        self.assertEqual(report_values['lines']['components'][0]['stock_avail_state'], 'available')

        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom.id, searchQty=search_qty_less_than_or_equal_moved, searchVariant=False)
        self.assertEqual(report_values['lines']['components'][0]['stock_avail_state'], 'available')

        report_values = self.env['report.mrp.report_bom_structure']._get_report_data(bom.id, searchQty=search_qty_more_than_total, searchVariant=False)
        self.assertEqual(report_values['lines']['components'][0]['stock_avail_state'], 'unavailable')

    # TODO: po_lead doesn't exist anymore, remove?
    def test_bom_overview_availability_po_lead(self):
        # Create routes for components and the main product
        self.comp2.bom_ids.unlink()
        self.env['product.supplierinfo'].create({
            'product_tmpl_id': self.finished.product_tmpl_id.id,
            'partner_id': self.subcontractor_partner1.id,
            'delay': 10
        })
        self.env['product.supplierinfo'].create({
            'product_tmpl_id': self.comp1.product_tmpl_id.id,
            'partner_id': self.subcontractor_partner1.id,
            'delay': 5
        })
        self.env['product.supplierinfo'].create({
            'product_tmpl_id': self.comp2.product_tmpl_id.id,
            'partner_id': self.subcontractor_partner1.id,
            'delay': 5
        })

        self.bom.produce_delay = 1
        self.bom.days_to_prepare_mo = 3

        # Add 4 units of each component to subcontractor's location
        subcontractor_location = self.env.company.subcontracting_location_id
        self.env['stock.quant']._update_available_quantity(self.comp1, subcontractor_location, 4)
        self.env['stock.quant']._update_available_quantity(self.comp2, subcontractor_location, 4)

        # Generate a report for 3 products: all products should be ready for production
        bom_data = self.env['report.mrp.report_bom_structure']._get_report_data(self.bom.id, 3)

        self.assertTrue(bom_data['lines']['components_available'])
        for component in bom_data['lines']['components']:
            self.assertEqual(component['quantity_on_hand'], 4)
            self.assertEqual(component['availability_state'], 'available')

        # Generate a report for 5 products: only 4 products should be ready for production
        bom_data = self.env['report.mrp.report_bom_structure']._get_report_data(self.bom.id, 5)

        self.assertFalse(bom_data['lines']['components_available'])
        for component in bom_data['lines']['components']:
            self.assertEqual(component['quantity_on_hand'], 4)
            self.assertEqual(component['availability_state'], 'estimated')

    def test_location_after_dest_location_update_backorder_production(self):
        """
        Buy 2 subcontracted products.
        Receive 1 product after changing the destination location.
        Create a backorder.
        Receive the last one.
        Check the locations.
        """
        grp_multi_loc = self.env.ref('stock.group_stock_multi_locations')
        self.env.user.write({'group_ids': [Command.link(grp_multi_loc.id)]})
        subcontract_loc = self.env.company.subcontracting_location_id
        production_loc = self.finished.property_stock_production
        final_loc = self.env['stock.location'].create({
            'name': 'Final location',
            'location_id': self.warehouse.lot_stock_id.id,
        })
        # buy 2 subcontracted products
        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [Command.create({
                'name': self.finished.name,
                'product_id': self.finished.id,
                'product_qty': 2.0,
                'product_uom_id': self.finished.uom_id.id,
                'price_unit': 1.0,
            })],
        })
        po.button_confirm()

        receipt = po.picking_ids
        # receive 1 subcontracted product
        receipt.move_ids.quantity = 1
        receipt_form = Form(receipt)
        # change the destination location
        receipt_form.location_dest_id = final_loc
        receipt_form.save()
        # change the destination location on the move line too
        receipt.move_line_ids.location_dest_id = final_loc
        # create the backorder
        Form.from_action(self.env, receipt.button_validate()).save().process()
        backorder = receipt.backorder_ids
        # test the stock quantities after receiving 1 product
        stock_quants = self.env['stock.quant'].search([('product_id', '=', self.finished.id)])
        self.assertEqual(len(stock_quants), 3)
        self.assertEqual(stock_quants.filtered(lambda q: q.location_id == final_loc).quantity, 1.0)
        self.assertEqual(stock_quants.filtered(lambda q: q.location_id == subcontract_loc).quantity, 0.0)
        self.assertEqual(stock_quants.filtered(lambda q: q.location_id == production_loc).quantity, -1.0)
        # receive the last subcontracted product
        backorder.move_ids.quantity = 1
        backorder.button_validate()
        # test the final stock quantities
        stock_quants = self.env['stock.quant'].search([('product_id', '=', self.finished.id)])
        self.assertEqual(len(stock_quants), 3)
        self.assertEqual(stock_quants.filtered(lambda q: q.location_id == final_loc).quantity, 2.0)
        self.assertEqual(stock_quants.filtered(lambda q: q.location_id == subcontract_loc).quantity, 0.0)
        self.assertEqual(stock_quants.filtered(lambda q: q.location_id == production_loc).quantity, -2.0)

    def test_return_subcontracted_product_to_supplier_location(self):
        """
        Test that we can return subcontracted product to the supplier location.
        """
        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [Command.create({
                'name': self.finished.name,
                'product_id': self.finished.id,
                'product_qty': 2.0,
                'product_uom_id': self.finished.uom_id.id,
                'price_unit': 10.0,
            })],
        })

        po.button_confirm()
        self.assertEqual(len(po.picking_ids), 1)
        picking = po.picking_ids
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        # create a return to the vendor location
        supplier_location = self.env.ref('stock.stock_location_suppliers')
        return_form = Form(self.env['stock.return.picking'].with_context(active_id=picking.id, active_model='stock.picking'))
        wizard = return_form.save()
        wizard.product_return_moves.quantity = 2.0
        return_picking = wizard._create_return()
        return_picking.location_dest_id = supplier_location
        return_picking.button_validate()
        self.assertEqual(return_picking.state, 'done')

    def test_global_horizon_days_affect_lead_time(self):
        """ Don't count global horizon days more than once, make sure a PO generated from
        replenishment/orderpoint has a sensible planned reception date.
        """
        wh = self.warehouse
        self.finished.seller_ids.delay = 0
        orderpoint = self.env['stock.warehouse.orderpoint'].create({
            'product_id': self.finished.id,
            'location_id': self.stock_location.id,
        })
        out_picking = self.env['stock.picking'].create({
            'picking_type_id': wh.out_type_id.id,
            'location_id': wh.lot_stock_id.id,
            'location_dest_id': self.customer_location.id,
            'move_ids': [Command.create({
                'product_id': self.finished.id,
                'product_uom_qty': 2,
                'location_id': wh.lot_stock_id.id,
                'location_dest_id': self.customer_location.id,
            })],
        })
        out_picking.with_context(global_horizon_days=365).action_assign()
        r = orderpoint.action_stock_replenishment_info()
        repl_info = self.env[r['res_model']].browse(r['res_id'])
        lead_horizon_date = datetime.strptime(
            loads(repl_info.with_context(global_horizon_days=365).json_lead_days)['lead_horizon_date'], '%m/%d/%Y').date()
        self.assertEqual(lead_horizon_date, Date.today() + timedelta(days=365))

        orderpoint.action_replenish()
        purchase_order = self.env['purchase.order'].search([
            ('order_line', 'any', [
                ('product_id', '=', self.finished.id),
            ]),
        ], limit=1)
        self.assertEqual(purchase_order.date_planned.date(), Date.today())

    @freeze_time('2000-05-01')
    def test_mrp_subcontract_modify_date(self):
        """ Ensure consistent results when modifying date fields of a weakly-linked reception and
        manufacturing order. Additionally, modifying `date_start` directly on an MO has a
        well-defined result.
        """
        self.bom_finished2.produce_delay = 35
        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [Command.create({
                'name': self.finished2.name,
                'product_id': self.finished2.id,
                'product_qty': 10,
                'product_uom_id': self.finished2.uom_id.id,
                'price_unit': 1,
            })],
        })
        po.button_confirm()
        mo = po.picking_ids.move_ids.move_orig_ids.production_id
        original_mo_start_date = mo.date_start
        with Form(po.picking_ids[0].with_user(self.inventory_user)) as receipt_form:
            receipt_form.scheduled_date = '2000-06-01'
        self.assertEqual(mo.date_start, datetime(year=2000, month=6, day=1) - timedelta(days=self.bom_finished2.produce_delay))
        with Form(po.picking_ids[0].with_user(self.inventory_user)) as receipt_form:
            receipt_form.scheduled_date = '2000-05-01'
        self.assertEqual(mo.date_start, original_mo_start_date)

        with Form(mo) as production_form:
            production_form.date_start = '2000-03-20'
        self.assertEqual(mo.date_start.date(), Date.to_date('2000-03-20'))
        with Form(mo) as production_form:
            production_form.date_start = original_mo_start_date
        self.assertEqual(mo.date_start, original_mo_start_date)

    def test_create_invoice_with_subcontracted_tracked_products(self):
        """ Ensure that invoice creation doesn't trigger an error
        with subcontracted tracked products."""
        todo_nb = 5
        self.finished2.tracking = 'serial'
        self.finished2.purchase_method = 'purchase'
        po = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [(0, 0, {
                'product_id': self.finished2.id,
                'product_qty': todo_nb,
                'price_unit': 50,
            })],
        })

        po.button_confirm()
        picking_receipt = po.picking_ids
        picking_receipt.do_unreserve()

        serials_finished = []
        for i in range(todo_nb):
            serials_finished.append(self.env['stock.lot'].create({
                'name': 'serial_fin_%s' % i,
                'product_id': self.finished2.id,
            }))

        action = picking_receipt.move_ids.action_show_details()
        with Form(picking_receipt.move_ids.with_context(action['context']), view=action['view_id']) as move_form:
            for serial in serials_finished:
                with move_form.move_line_ids.new() as move_line:
                    move_line.lot_id = serial
                    move_line.picked = True
                    move_line.quantity = 1
            move_form.save()

        picking_receipt.move_ids.picked = True
        picking_receipt.button_validate()
        self.assertEqual(picking_receipt.state, 'done')

        po.action_create_invoice()
        invoice = po.invoice_ids
        self.assertTrue(invoice)

    def test_subcontracted_products_single_resupply_picking(self):
        """ Test that two subcontracted products in the same PO
        result in ONE resupply picking to the subcontractor.

        Additionally, adding a product after the PO is confirmed
        should group its component with the existing resupply picking.
        """

        resupply_sub_on_order_route = self.env['stock.route'].search([('name', '=', 'Resupply Subcontractor on Order')])
        (self.comp1 + self.comp2 + self.comp3 + self.comp4).write({'route_ids': [Command.link(resupply_sub_on_order_route.id)]})

        purchase_order = self.env['purchase.order'].create({
            'partner_id': self.subcontractor_partner1.id,
            'order_line': [
                Command.create({'product_id': self.finished.id}),
                Command.create({'product_id': self.finished2.id}),
            ],
        })
        purchase_order.button_confirm()

        resupply_pickings = purchase_order._get_subcontracting_resupplies()

        self.assertEqual(len(resupply_pickings), 1, "Should have grouped both products' components into one picking.")
        self.assertRecordValues(resupply_pickings.move_ids, [
            {'product_id': self.comp1.id, 'product_uom_qty': 1.0},
            {'product_id': self.comp2.id, 'product_uom_qty': 1.0},
            {'product_id': self.comp3.id, 'product_uom_qty': 1.0},
        ])

        purchase_order.write({
            'order_line': [Command.create({'product_id': self.finished3.id})],
        })

        resupply_pickings = purchase_order._get_subcontracting_resupplies()

        self.assertEqual(len(resupply_pickings), 1, "Should have grouped new product's component with the existing picking.")
        self.assertRecordValues(resupply_pickings.move_ids, [
            {'product_id': self.comp1.id, 'product_uom_qty': 1.0},
            {'product_id': self.comp2.id, 'product_uom_qty': 1.0},
            {'product_id': self.comp3.id, 'product_uom_qty': 1.0},
            {'product_id': self.comp4.id, 'product_uom_qty': 1.0},
        ])

    def test_replenish_with_subcontracting_bom(self):
        """ Checks that a subcontracting bom cannot trigger a 'Manufacture' replenish.
        """
        self.assertEqual(self.finished.bom_ids.type, 'subcontract')
        replenish_wizard = self.env['product.replenish'].with_context(default_product_tmpl_id=self.finished.product_tmpl_id.id).create({
            'product_id': self.finished.id,
        })
        buy_routes = self.env['stock.rule'].search([('action', '=', 'buy'), ('company_id', '=', self.company.id)]).route_id
        self.assertIn(replenish_wizard.route_id, buy_routes)
        manufacture_route = self.env['stock.rule'].search([('action', '=', 'manufacture'), ('company_id', '=', self.company.id)]).route_id
        self.assertNotIn(manufacture_route, replenish_wizard.allowed_route_ids)

    def test_forecast_after_scrap_resupply(self):
        """Tests that the computation of the forecast_availability of the resupply of a PO
        does not raise after scraping"""
        resupply_sub_on_order_route = self.env['stock.route'].search([('name', '=', 'Resupply Subcontractor on Order')])
        self.comp1.route_ids += resupply_sub_on_order_route

        po = self.env['purchase.order'].create({
            'partner_id': self.bom.subcontractor_ids.id,
            'order_line': [Command.create({
                'product_id': self.finished.id,
                'product_qty': 1,
            })],
        })
        po.button_confirm()
        resupply = po._get_subcontracting_resupplies()
        self.env['stock.quant']._update_available_quantity(self.comp1, resupply.location_id, 1)
        scrap = self.env['stock.scrap'].with_context(default_picking_type_id=po.picking_type_id.id).create({
            'product_id': self.comp1.id,
            'scrap_qty': 1,
            'picking_id': resupply.id
        })
        scrap.action_validate()
        self.assertEqual(scrap.state, 'done')
        resupply.move_ids.invalidate_recordset(['forecast_availability'])
        self.assertRecordValues(resupply.move_ids, [{'forecast_availability': -1.0}, {'forecast_availability': 0.0}])

    def test_monthly_demand_subcontracting_resupply(self):
        """Ensure that monthly demand is correctly counted for subcontracting
        resupply transfers generated from a subcontracting purchase order.
        """
        resupply_product = self.comp3
        resupply_sub_on_order_route = self.env['stock.route'].search([('name', '=', 'Resupply Subcontractor on Order')], limit=1)
        resupply_product.route_ids = [Command.link(resupply_sub_on_order_route.id)]
        self.finished2.seller_ids = [Command.create({
            'partner_id': self.subcontractor_partner1.id,
            'delay': 0,
        })]

        orderpoint = self.env['stock.warehouse.orderpoint'].create({
            'product_id': self.finished2.id,
            'qty_to_order': 20,
        })
        orderpoint.action_replenish()
        po = self.env['purchase.order'].search([('partner_id', '=', self.subcontractor_partner1.id)], limit=1)
        po.button_confirm()

        # Monthly demand should be 20.0 with and without warehouse.
        self.assertEqual(resupply_product.with_context(warehouse_id=self.warehouse.id).monthly_demand, 20.0)
        self.assertEqual(resupply_product.monthly_demand, 20.0)
