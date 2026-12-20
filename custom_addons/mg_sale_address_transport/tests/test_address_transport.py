from datetime import timedelta

from lxml import etree

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestAddressTransport(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        e = cls.env
        cls.operator = new_test_user(e, login='address_road_operator',
            groups='sales_team.group_sale_salesman,mg_land_transport.group_transport_user,stock.group_stock_user')
        cls.no_stock = new_test_user(e, login='address_road_no_stock',
            groups='sales_team.group_sale_salesman,mg_land_transport.group_transport_user')
        cls.warehouse = e['stock.warehouse'].search([('company_id', '=', e.company.id)], limit=1)
        cls.warehouse.partner_id.street = 'Historic warehouse address 41'
        cls.client = e['res.partner'].create({'name': 'Address test customer', 'street': 'Main branch 18'})
        cls.delivery = e['res.partner'].create({
            'name': 'Address test receiving gate', 'parent_id': cls.client.id, 'type': 'delivery', 'street': 'Receiving gate 22',
        })
        cls.freight = e['product.product'].create({'name': 'Warehouse cargo S', 'type': 'consu', 'is_storable': True})
        cls.service = e['product.product'].create({'name': 'Service must not appear', 'type': 'service'})
        cls.origin, cls.destination = e['mg.location'].create([
            {'name': k, 'code': k, 'country_id': e.ref('base.ye').id}
            for k in ('LEGACY-ADDR-A', 'LEGACY-ADDR-B')
        ])
        cls.route = e['mg.transport.route'].create({'name': 'Preserved route',
            'origin_id': cls.origin.id, 'destination_id': cls.destination.id})
        e.company.mg_address_transport_enabled = True

    def _sale(self, quantity=5, user=None):
        order = self.env['sale.order'].create({
            'partner_id': self.client.id, 'partner_shipping_id': self.delivery.id,
            'user_id': (user or self.operator).id, 'warehouse_id': self.warehouse.id,
            'order_line': [Command.create({'product_id': self.freight.id, 'product_uom_qty': quantity}),
                           Command.create({'product_id': self.service.id, 'product_uom_qty': 1})],
        })
        order.action_confirm()
        return order.with_user(user or self.operator)

    def _done(self, picking, units):
        picking = picking.with_user(self.env.user)
        self.env['stock.quant']._update_available_quantity(self.freight, self.warehouse.lot_stock_id, 10)
        picking.action_assign()
        move = picking.move_ids
        self.assertEqual(len(move), 1)
        move.quantity = units
        move.picked = True
        picking.with_context(skip_backorder=True).button_validate()
        self.assertEqual(picking.state, 'done')

    def _wizard(self, sale, picking):
        return self.env['mg.address.transport.wizard'].with_user(sale.env.user).create({
            'sale_order_id': sale.id, 'picking_id': picking.id,
        })

    def _record(self, sale, picking):
        act = self._wizard(sale, picking).action_create_transport()
        return self.env['mg.transport.order'].with_user(sale.env.user).browse(act['res_id'])

    def test_partial_and_backorder_distinct_immutable_snapshots(self):
        sale = self._sale()
        first = sale.picking_ids
        self.assertEqual(sale.action_mg_request_land_transport()['res_model'], 'mg.address.transport.wizard')
        self._done(first, 2)
        one = self._record(sale, first)
        self.assertEqual(one.line_ids.quantity, 2)
        self.assertEqual(one.line_ids.product_id, self.freight)
        self.assertEqual(one.line_ids.uom_id, first.move_ids.product_uom)
        self.assertEqual(one.line_ids.mg_loading_move_id, first.move_ids)
        self.assertEqual(one, self._record(sale, first))
        self.assertEqual(one.mg_loading_warehouse_id, self.warehouse)
        self.assertFalse(one.route_id)
        self.assertIn('Historic warehouse address 41', one.mg_loading_address)
        self.assertIn('Receiving gate 22', one.mg_ship_to_address)
        second = sale.picking_ids - first
        self.assertEqual(len(second), 1)
        self._done(second, 3)
        two = self._record(sale, second)
        self.assertNotEqual(one.id, two.id)
        self.assertEqual(two.line_ids.quantity, 3)
        self.assertEqual(two, self._record(sale, second))
        self.delivery.street = 'Address edited after issuance'
        self.warehouse.partner_id.street = 'Warehouse address edited after issuance'
        self.assertIn('Historic warehouse address 41', one.mg_loading_address)
        self.assertIn('Receiving gate 22', one.mg_ship_to_address)
        with self.assertRaises(AccessError):
            one.write({'amount': 50})
        with self.assertRaises(AccessError):
            one.write({'invoice_id': False})
        with self.assertRaises(AccessError):
            one.line_ids.write({'quantity': 5})
        for action in (one.action_submit, one.action_submit_emergency, one.action_approve, one._require_approved):
            with self.assertRaises(UserError):
                action()
        self.assertEqual(one.state, 'draft')

    def test_unfinished_cancelled_wrong_sale_and_missing_stock_acl(self):
        sale = self._sale()
        with self.assertRaises(UserError):
            self._record(sale, sale.picking_ids)
        self.assertFalse(self.env['mg.transport.order'].search([('mg_loading_sale_id', '=', sale.id)]))
        sale.picking_ids.with_user(self.env.user).action_cancel()
        with self.assertRaises(UserError):
            self._record(sale, sale.picking_ids)
        other = self._sale()
        self._done(other.picking_ids, 5)
        with self.assertRaises(ValidationError):
            self._record(sale, other.picking_ids)
        unauthorized = self._sale(user=self.no_stock)
        with self.assertRaises(AccessError):
            unauthorized.action_mg_request_land_transport()

    def test_legacy_order_unchanged_and_denies_duplicate_when_enabling(self):
        self.env.company.mg_address_transport_enabled = False
        sale = self._sale()
        self.assertEqual(sale.action_mg_request_land_transport()['res_model'], 'mg.sale.land.transport.wizard')
        legacy_wiz = self.env['mg.sale.land.transport.wizard'].with_user(self.operator).create({
            'sale_order_id': sale.id, 'route_id': self.route.id,
        })
        legacy_id = legacy_wiz.action_create_transport()['res_id']
        self.env.company.mg_address_transport_enabled = True
        self.assertEqual(sale.action_mg_request_land_transport()['res_id'], legacy_id)
        legacy = self.env['mg.transport.order'].browse(legacy_id)
        self.assertEqual(legacy.route_id, self.route)
        self.assertFalse(legacy.mg_loading_picking_id)
        self._done(sale.picking_ids, 5)
        with self.assertRaises(UserError):
            self._record(sale, sale.picking_ids)
        with self.assertRaises(UserError):
            legacy_wiz.action_create_transport()

    def test_company_and_new_form_excludes_predefined_route(self):
        sale = self._sale()
        packing = sale.picking_ids
        unrelated = self.env['res.company'].create({'name': 'Address test separate company'})
        other_user = new_test_user(self.env, login='address_road_other_company', company_id=unrelated.id,
            company_ids=[Command.set(unrelated.ids)],
            groups='sales_team.group_sale_salesman,mg_land_transport.group_transport_user,stock.group_stock_user')
        with self.assertRaises(AccessError):
            self._record(sale.with_user(other_user), packing)
        alternate = self.env['stock.warehouse'].search([('company_id', '=', unrelated.id)], limit=1)
        foreign = self.env['stock.picking'].with_company(unrelated).create({
            'picking_type_id': alternate.out_type_id.id, 'location_id': alternate.lot_stock_id.id,
            'location_dest_id': self.env.ref('stock.stock_location_customers').id,
        })
        self.operator.company_ids = [Command.link(unrelated.id)]
        visible_sale = sale.with_context(allowed_company_ids=[self.env.company.id, unrelated.id])
        with self.assertRaises(ValidationError):
            self._record(visible_sale, foreign)
        form = self.env.ref('mg_sale_address_transport.address_wizard_form')
        ui = self.env['mg.address.transport.wizard'].with_user(self.operator)
        arch = etree.fromstring(ui.get_view(form.id, 'form')['arch'].encode())
        self.assertTrue(arch.xpath("//field[@name='picking_id']"))
        self.assertFalse(arch.xpath("//field[@name='route_id']"))

    def test_zone_pricing_direction_validity_ambiguity_and_snapshot(self):
        states = self.env['res.country.state'].create([
            {'name': 'Loading zone fixture', 'code': 'ZA', 'country_id': self.env.ref('base.ye').id},
            {'name': 'Delivery zone fixture', 'code': 'ZB', 'country_id': self.env.ref('base.ye').id},
        ])
        self.warehouse.partner_id.write({'country_id': self.env.ref('base.ye').id, 'state_id': states[0].id})
        self.delivery.write({'country_id': self.env.ref('base.ye').id, 'state_id': states[1].id})
        sale = self._sale()
        self._done(sale.picking_ids, 5)
        draft = self._record(sale, sale.picking_ids)
        self.assertEqual(draft.mg_origin_zone_id, states[0])
        self.assertEqual(draft.mg_destination_zone_id, states[1])
        with self.assertRaises(AccessError):
            draft.action_apply_zone_tariff()
        manager = new_test_user(self.env, login='zone_tariff_manager_test',
            groups='mg_land_transport.group_transport_manager')
        approver = new_test_user(self.env, login='zone_tariff_approver_test',
            groups='mg_land_transport.group_transport_manager')
        self.env['mg.approval.policy'].create({
            'name': 'Synthetic tariff approval', 'model_id': self.env['ir.model']._get_id('mg.transport.order'),
            'minimum_amount': 0, 'approver_ids': [Command.link(approver.id)], 'quorum': 1,
        })
        draft = draft.with_user(manager)
        date = draft.mg_pricing_date
        Tariff = self.env['mg.address.zone.tariff']
        vals = {'origin_id': states[0].id, 'destination_id': states[1].id,
                'currency_id': draft.currency_id.id, 'basis': 'per_loading', 'amount': 77,
                'valid_from': date, 'valid_until': date}
        Tariff.create(dict(vals, origin_id=states[1].id, destination_id=states[0].id))
        Tariff.create(dict(vals, valid_from=date-timedelta(days=2), valid_until=date-timedelta(days=1)))
        with self.assertRaises(ValidationError):
            draft.action_apply_zone_tariff()
        correct = Tariff.create(vals)
        ambiguous = Tariff.create(dict(vals, amount=23))
        with self.assertRaises(ValidationError):
            draft.action_apply_zone_tariff()
        ambiguous.active = False
        before = self.env['account.move'].search_count([])
        draft.action_apply_zone_tariff()
        self.assertEqual(draft.mg_zone_tariff_id, correct)
        self.assertEqual(draft.amount, 77)
        correct.active = False
        draft.action_apply_zone_tariff()
        self.assertEqual(draft.amount, 77)
        draft.action_submit()
        draft.with_user(approver).action_approve()
        self.assertEqual(draft.state, 'approved')
        with self.assertRaises(UserError):
            draft._require_approved()
        self.assertEqual(self.env['account.move'].search_count([]), before)
