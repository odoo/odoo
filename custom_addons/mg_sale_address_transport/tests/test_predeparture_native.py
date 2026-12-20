from odoo import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestNativeLoadBeforeDelivery(TransactionCase):
    """Evidence only; neither dispatch integration nor a billing policy."""
    def _walk(self, start, relation):
        frontier = start
        found = start.browse()
        while frontier:
            found |= frontier
            frontier = frontier[relation] - found
        return found

    def _complete(self, picking, quantity):
        self.assertEqual(len(picking.move_ids), 1)
        picking.action_assign()
        move = picking.move_ids
        move.quantity = quantity
        move.picked = True
        picking.with_context(skip_backorder=True).button_validate()
        self.assertEqual(picking.state, 'done')

    def test_two_internal_load_batches_leave_customer_delivery_unvalidated(self):
        e = self.env
        wh = e['stock.warehouse'].search([('company_id', '=', e.company.id)], limit=1)
        wh.delivery_steps = 'pick_pack_ship'
        wh.partner_id.street = 'TEST Hodeidah loading gate'
        ship_to = e['res.partner'].create({'name': 'Test recipient', 'street': 'TEST Dhamar receiving gate'})
        cargo = e['product.product'].create({'name': 'Load evidence cargo', 'is_storable': True})
        sale = e['sale.order'].create({
            'partner_id': ship_to.id, 'partner_shipping_id': ship_to.id, 'warehouse_id': wh.id,
            'order_line': [Command.create({'product_id': cargo.id, 'product_uom_qty': 5})],
        })
        e['stock.quant']._update_available_quantity(cargo, wh.lot_stock_id, 5)
        sale.action_confirm()
        pick = sale.picking_ids.filtered(lambda p: p.picking_type_id == wh.pick_type_id)
        self.assertEqual(len(pick), 1)
        self.assertFalse(sale.picking_ids.filtered(lambda p: p.picking_type_id == wh.out_type_id))
        self._complete(pick, 2)
        pick_followup = pick.backorder_ids.filtered(lambda p: p.state != 'cancel')
        self.assertEqual(len(pick_followup), 1)
        pack = sale.picking_ids.filtered(lambda p: p.picking_type_id == wh.pack_type_id)
        self.assertEqual(len(pack), 1)
        self._complete(pack, 2)
        self._complete(pick_followup, 3)
        backorder = sale.picking_ids.filtered(lambda p: p.picking_type_id == wh.pack_type_id) - pack
        self.assertEqual(len(backorder), 1)
        self._complete(backorder, 3)
        final_pickings = sale.picking_ids.filtered(lambda p: p.location_dest_id.usage == 'customer')
        self.assertTrue(final_pickings)
        self.assertEqual(final_pickings.sale_id, sale)
        self.assertEqual(final_pickings.partner_id, ship_to)

        for batch, units in ((pack, 2), (backorder, 3)):
            with self.subTest(batch=batch.name):
                self.assertEqual(batch.company_id, sale.company_id)
                self.assertEqual(batch.location_id.usage, 'internal')
                self.assertEqual(batch.location_id.warehouse_id, wh)
                self.assertEqual(batch.location_dest_id, wh.wh_output_stock_loc_id)
                self.assertNotIn(batch, final_pickings)
                completed = batch.move_ids.filtered(lambda m: m.state == 'done')
                self.assertEqual(completed.product_id, cargo)
                self.assertEqual(completed.quantity, units)
                customer_moves = self._walk(completed, 'move_dest_ids').filtered(
                    lambda m: m.location_dest_id.usage == 'customer' and m.state != 'cancel')
                self.assertTrue(customer_moves)
                self.assertEqual(customer_moves.sale_line_id.order_id, sale)
                self.assertEqual(customer_moves.picking_id.partner_id, ship_to)
                self.assertFalse(customer_moves.filtered(lambda m: m.state == 'done'))

        self.assertFalse(final_pickings.filtered(lambda p: p.state == 'done'))
        self.assertEqual(sale.order_line.qty_delivered, 0)
        self.assertEqual(e['stock.quant']._get_available_quantity(cargo, wh.wh_output_stock_loc_id,
                                                                  strict=True, allow_negative=True)
                         + sum(e['stock.quant'].search([
                             ('product_id', '=', cargo.id), ('location_id', '=', wh.wh_output_stock_loc_id)
                         ]).mapped('reserved_quantity')), 5)
        self.assertFalse(sale.invoice_ids)

    def test_single_step_warehouse_has_no_pack_to_output_evidence(self):
        e = self.env
        wh = e['stock.warehouse'].search([('company_id', '=', e.company.id)], limit=1)
        wh.delivery_steps = 'ship_only'
        partner = e['res.partner'].create({'name': 'Test one-step recipient'})
        cargo = e['product.product'].create({'name': 'Test one-step cargo', 'is_storable': True})
        sale = e['sale.order'].create({
            'partner_id': partner.id, 'warehouse_id': wh.id,
            'order_line': [Command.create({'product_id': cargo.id, 'product_uom_qty': 1})],
        })
        sale.action_confirm()
        final = sale.picking_ids
        self.assertEqual(len(final), 1)
        self.assertEqual(final.location_dest_id.usage, 'customer')
        self.assertFalse(final.move_ids.move_orig_ids)
        self.assertFalse(wh.pack_type_id.active)
        self.assertEqual(sale.order_line.qty_delivered, 0)
