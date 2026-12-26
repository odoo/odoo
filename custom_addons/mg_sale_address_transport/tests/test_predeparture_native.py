from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestNativeLoadBeforeDelivery(TransactionCase):
    """Native staging, transport drafts and isolation from billing."""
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
        e.company.write({'mg_address_transport_enabled': True, 'mg_predeparture_loading': True})
        manager = new_test_user(e, login='prepare_road_operator',
            groups='sales_team.group_sale_salesman,mg_land_transport.group_transport_manager,stock.group_stock_user')
        wizard = e['mg.address.transport.wizard'].with_user(manager)
        transport = e['mg.transport.order'].with_user(manager)

        def request(sale, picking):
            response = wizard.create({'sale_order_id': sale.id, 'picking_id': picking.id}).action_create_transport()
            return transport.browse(response['res_id'])

        country = e.ref('base.ye')
        origin, destination, alternative = e['res.country.state'].create([
            {'name': label, 'code': code, 'country_id': country.id}
            for label, code in (('Test Hodeidah', 'ZHT1'), ('Test Dhamar', 'ZDT1'), ('Test Aden', 'ZAT1'))
        ])
        wh.partner_id.write({'street': 'TEST Hodeidah loading gate', 'country_id': country.id, 'state_id': origin.id})
        ship_to = e['res.partner'].create({
            'name': 'Test recipient', 'street': 'TEST Dhamar receiving gate',
            'country_id': country.id, 'state_id': destination.id,
        })
        cargo = e['product.product'].create({'name': 'Load evidence cargo', 'is_storable': True})
        sale = e['sale.order'].create({
            'partner_id': ship_to.id, 'partner_shipping_id': ship_to.id, 'warehouse_id': wh.id, 'user_id': manager.id,
            'order_line': [Command.create({'product_id': cargo.id, 'product_uom_qty': 5})],
        })
        e['stock.quant']._update_available_quantity(cargo, wh.lot_stock_id, 5)
        sale.action_confirm()
        pick = sale.picking_ids.filtered(lambda p: p.picking_type_id == wh.pick_type_id)
        self.assertEqual(len(pick), 1)
        with self.assertRaises(ValidationError):
            request(sale, pick)
        self.assertFalse(sale.picking_ids.filtered(lambda p: p.picking_type_id == wh.out_type_id))
        self._complete(pick, 2)
        pick_followup = pick.backorder_ids.filtered(lambda p: p.state != 'cancel')
        self.assertEqual(len(pick_followup), 1)
        pack = sale.picking_ids.filtered(lambda p: p.picking_type_id == wh.pack_type_id)
        self.assertEqual(len(pack), 1)
        with self.assertRaises(UserError):
            request(sale, pack)
        self._complete(pack, 2)
        one = request(sale, pack)
        self._complete(pick_followup, 3)
        backorder = sale.picking_ids.filtered(lambda p: p.picking_type_id == wh.pack_type_id) - pack
        self.assertEqual(len(backorder), 1)
        self._complete(backorder, 3)
        two = request(sale, backorder)
        self.assertNotEqual(one, two)
        for order, source, amount in ((one, pack, 2), (two, backorder, 3)):
            self.assertEqual(request(sale, source), order)
            self.assertFalse(order.route_id)
            self.assertTrue(order.mg_predeparture_source)
            self.assertEqual(order.mg_loading_picking_id, source)
            self.assertEqual(order.mg_loading_warehouse_id, wh)
            self.assertEqual(order.mg_ship_to_id, ship_to)
            self.assertEqual(order.line_ids.quantity, amount)
            self.assertEqual(order.line_ids.product_id, cargo)
            self.assertFalse(order.mg_pricing_date)
            self.assertFalse(order.mg_zone_tariff_id)
            self.assertFalse(order.invoice_id)
            with self.assertRaises(UserError):
                order.action_apply_zone_tariff()
            with self.assertRaises(UserError):
                order.action_submit()
        Fare = e['mg.road.trip.fare'].with_user(manager)
        rate_date = fields.Date.today()
        def estimate(records):
            return Fare.create({'name': 'Test single-truck fare', 'rate_date': rate_date,
                                'order_ids': [Command.set(records.ids)]})
        quote = estimate(one | two)
        tariff_vals = {
            'origin_id': origin.id, 'destination_id': destination.id, 'currency_id': sale.currency_id.id,
            'company_id': e.company.id, 'amount': 125, 'valid_from': rate_date, 'valid_until': rate_date,
            'basis': 'per_trip',
        }
        tariffs = e['mg.address.zone.tariff'].with_user(manager)
        with self.assertRaises(ValidationError):
            quote.action_quote()
        tariffs.create(dict(tariff_vals, origin_id=destination.id, destination_id=origin.id))
        tariffs.create(dict(tariff_vals, basis='per_loading'))
        with self.assertRaises(ValidationError):
            quote.action_quote()
        tariff = tariffs.create(tariff_vals)
        duplicate = tariffs.create(tariff_vals)
        with self.assertRaises(ValidationError):
            quote.action_quote()
        duplicate.active = False
        movements = e['stock.move'].search_count([])
        accounting = e['account.move'].search_count([])
        self.assertTrue(quote.action_quote())
        self.assertEqual(quote.amount, 125)
        self.assertEqual(quote.tariff_id, tariff)
        self.assertEqual((one | two).mg_trip_fare_id, quote)
        self.assertEqual((one | two).mapped('amount'), [0, 0])
        tariff.active = False
        self.assertTrue(quote.action_quote())
        self.assertEqual(quote.amount, 125)
        with self.assertRaises(AccessError):
            quote.write({'amount': 250})
        with self.assertRaises(AccessError):
            one.write({'mg_trip_fare_id': False})
        with self.assertRaises(ValidationError):
            estimate(one).action_quote()
        self.assertEqual(e['stock.move'].search_count([]), movements)
        self.assertEqual(e['account.move'].search_count([]), accounting)
        self.assertTrue(quote.action_cancel())
        self.assertFalse((one | two).mg_trip_fare_id)
        self.assertEqual(quote.order_ids, one | two)
        self.assertEqual(quote.amount, 125)

        other_company = e['res.company'].create({'name': 'Fixture company without access to this estimate'})
        manager.write({'company_ids': [Command.link(other_company.id)]})
        with self.assertRaises(AccessError):
            quote.with_context(allowed_company_ids=[other_company.id]).read(['amount'])

        def another_prepared(recipient, pricelist=False):
            other_sale = e['sale.order'].create(dict({
                'partner_id': recipient.id, 'warehouse_id': wh.id, 'user_id': manager.id,
                'order_line': [Command.create({'product_id': cargo.id, 'product_uom_qty': 1})],
            }, **({'pricelist_id': pricelist.id} if pricelist else {})))
            e['stock.quant']._update_available_quantity(cargo, wh.lot_stock_id, 1)
            other_sale.action_confirm()
            self._complete(other_sale.picking_ids.filtered(lambda p: p.picking_type_id == wh.pick_type_id), 1)
            other_pack = other_sale.picking_ids.filtered(lambda p: p.picking_type_id == wh.pack_type_id)
            self._complete(other_pack, 1)
            return request(other_sale, other_pack)

        # Genuine independent packing transfers with incompatible tariff scope.
        other_recipient = ship_to.copy({'name': 'Different region recipient', 'state_id': alternative.id})
        mixed = another_prepared(other_recipient)
        with self.assertRaisesRegex(ValidationError, 'متطابقة'):
            estimate(one | mixed).action_quote()
        other_currency = e.ref('base.EUR') if sale.currency_id == e.ref('base.USD') else e.ref('base.USD')
        pricelist = e['product.pricelist'].create({'name': 'Fixture second currency', 'currency_id': other_currency.id})
        different_currency = another_prepared(ship_to, pricelist)
        self.assertNotEqual(one.currency_id, different_currency.currency_id)
        with self.assertRaisesRegex(ValidationError, 'متطابقة'):
            estimate(one | different_currency).action_quote()
        self.assertFalse((mixed | different_currency).mg_trip_fare_id)
        with self.assertRaises(AccessError):
            one.write({'mg_predeparture_source': False})
        with self.assertRaises(AccessError):
            e.company.with_user(manager).write({'mg_predeparture_loading': False})
        e.company.mg_predeparture_loading = False
        self.assertEqual(request(sale, pack), one)
        with self.assertRaises(UserError):
            request(sale, sale.picking_ids.filtered(lambda p: p.picking_type_id == wh.out_type_id)[0])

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
                         ]).mapped('reserved_quantity')), 7)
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
