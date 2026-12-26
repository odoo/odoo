from datetime import timedelta
from odoo import fields, Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user


@tagged('post_install', '-at_install')
class TestLandTransport(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.dispatcher = new_test_user(cls.env, login='mg_dispatch_test',
            groups='mg_land_transport.group_transport_manager,account.group_account_readonly', company_id=cls.company.id,
            company_ids=[Command.set(cls.company.ids)])
        cls.approver = new_test_user(cls.env, login='mg_land_approve_test',
            groups='mg_land_transport.group_transport_manager,account.group_account_readonly', company_id=cls.company.id,
            company_ids=[Command.set(cls.company.ids)])
        cls.country = cls.env.ref('base.my')
        cls.origin, cls.destination = cls.env['mg.location'].create([
            {'name': 'Depot A', 'code': 'LAND-A', 'country_id': cls.country.id, 'kind': 'warehouse'},
            {'name': 'Depot B', 'code': 'LAND-B', 'country_id': cls.country.id, 'kind': 'warehouse'},
        ])
        cls.category = cls.env['mg.driver.license.category'].create({'name': 'Test Heavy', 'code': 'TEST-H'})
        cls.route = cls.env['mg.transport.route'].create({
            'name': 'Depot A to Depot B', 'origin_id': cls.origin.id, 'destination_id': cls.destination.id,
            'distance_km': 200, 'required_license_category_id': cls.category.id,
        })
        cls.partner = cls.env['res.partner'].create({'name': 'Land Test Customer'})
        cls.driver = cls.env['mg.transport.driver'].create({
            'partner_id': cls.env['res.partner'].create({'name': 'Test Driver'}).id,
            'license_number': 'TEST-LICENSE', 'license_expiry': fields.Date.today() + timedelta(days=90),
            'available': True, 'license_category_ids': [Command.set(cls.category.ids)],
        })
        brand = cls.env['fleet.vehicle.model.brand'].create({'name': 'Test Truck Brand'})
        model = cls.env['fleet.vehicle.model'].create({'name': 'Test Truck', 'brand_id': brand.id})
        cls.vehicle = cls.env['fleet.vehicle'].create({
            'model_id': model.id, 'company_id': cls.company.id, 'mg_readiness': 'ready',
            'mg_max_weight_kg': 2000, 'mg_max_volume_m3': 50,
            'mg_permit_expiry': fields.Date.today() + timedelta(days=90),
        })
        cls.policy = cls.env['mg.approval.policy'].create({
            'name': 'Independent Transport Approval', 'company_id': cls.company.id,
            'model_id': cls.env['ir.model']._get_id('mg.transport.order'),
            'minimum_amount': 0, 'approver_ids': [Command.set(cls.approver.ids)], 'quorum': 1,
        })
        cls.uom = cls.env.ref('uom.product_uom_unit')

    def _order(self, quantity=10):
        order = self.env['mg.transport.order'].with_user(self.dispatcher).create({
            'partner_id': self.partner.id, 'route_id': self.route.id, 'amount': 1000,
            'line_ids': [Command.create({
                'name': 'Cargo', 'quantity': quantity, 'uom_id': self.uom.id,
                'unit_weight_kg': 100, 'unit_volume_m3': 1,
            })],
        })
        order.action_submit()
        order.with_user(self.approver).action_approve()
        return order

    def _trip_vals(self, order, quantity=10, start=None):
        start = start or fields.Datetime.now() + timedelta(days=1)
        return {
            'route_id': self.route.id, 'vehicle_id': self.vehicle.id, 'driver_id': self.driver.id,
            'planned_start': start, 'planned_end': start + timedelta(hours=8),
            'load_ids': [Command.create({'order_line_id': order.line_ids.id, 'quantity': quantity})],
            'stop_ids': [
                Command.create({'kind': 'load', 'location_id': self.origin.id}),
                Command.create({'kind': 'unload', 'location_id': self.destination.id}),
            ],
        }

    def _trip(self, order, quantity=10, start=None):
        return self.env['mg.transport.trip'].with_user(self.dispatcher).create(self._trip_vals(order, quantity, start))

    def test_dispatch_and_partial_delivery_workflow(self):
        order = self._order()
        trip = self._trip(order)
        trip.action_assign()
        trip.action_start()
        pod = self.env['mg.transport.pod'].with_user(self.dispatcher).create({
            'trip_id': trip.id, 'load_id': trip.load_ids.id,
            'recipient_name': 'Receiving Officer', 'delivered_quantity': 4,
        })
        with self.assertRaises(UserError):
            trip.action_delivered()
        self.env['mg.transport.pod'].with_user(self.dispatcher).create({
            'trip_id': trip.id, 'load_id': trip.load_ids.id,
            'recipient_name': 'Receiving Officer', 'delivered_quantity': 6,
        })
        trip.action_delivered()
        self.assertEqual(trip.state, 'delivered')
        with self.assertRaises(UserError):
            trip.action_close()
        with self.assertRaises(AccessError):
            pod.write({'delivered_quantity': 5})
        with self.assertRaises(AccessError):
            pod.unlink()

    def test_overlap_blocks_truck_and_driver_reuse(self):
        order = self._order(quantity=20)
        first, second = self._trip(order), self._trip(order)
        first.action_assign()
        with self.assertRaises(UserError), self.cr.savepoint():
            second.action_assign()
        self.assertEqual(second.state, 'draft')

    def test_capacity_and_license_are_required(self):
        order = self._order(quantity=30)
        trip = self._trip(order, quantity=30)
        with self.assertRaises(UserError), self.cr.savepoint():
            trip.action_assign()
        self.vehicle.mg_max_weight_kg = 5000
        self.driver.available = False
        with self.assertRaises(UserError), self.cr.savepoint():
            trip.action_assign()

    def test_no_state_or_child_edit_bypass(self):
        order = self._order()
        trip = self._trip(order)
        with self.assertRaises(AccessError):
            trip.write({'state': 'closed'})
        with self.assertRaises(AccessError):
            self.env['mg.transport.trip'].create(dict(self._trip_vals(order), state='closed'))
        with self.assertRaises(UserError):
            order.line_ids.write({'quantity': 11})
        trip.action_assign()
        with self.assertRaises(UserError):
            trip.load_ids.write({'quantity': 11})
        with self.assertRaises(UserError):
            order.write({'amount': 2000})
        with self.assertRaises(UserError):
            order.action_cancel()

    def test_forged_context_cannot_skip_workflow(self):
        order = self._order()
        trip = self.env['mg.transport.trip'].with_context(
            default_state='closed', default_actual_start=fields.Datetime.now(),
        ).create(self._trip_vals(order))
        self.assertEqual(trip.state, 'draft')
        self.assertFalse(trip.actual_start)

    def test_no_overdelivery(self):
        trip = self._trip(self._order())
        trip.action_assign()
        trip.action_start()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env['mg.transport.pod'].create({
                'trip_id': trip.id, 'load_id': trip.load_ids.id,
                'recipient_name': 'Receiver', 'delivered_quantity': 11,
            })

    def test_split_quantity_cannot_exceed_order(self):
        order = self._order()
        first = self._trip(order, quantity=6)
        second = self._trip(order, quantity=6, start=fields.Datetime.now() + timedelta(days=2))
        with self.assertRaises(UserError), self.cr.savepoint():
            first.action_assign()
        second.action_cancel()
        first.action_assign()
        self.assertEqual(first.state, 'assigned')

    def test_company_mismatch_rejected(self):
        other = self.env['res.company'].create({'name': 'Other Test Operator'})
        foreign = self.env['fleet.vehicle'].create({
            'model_id': self.vehicle.model_id.id, 'company_id': other.id,
        })
        order = self._order()
        with self.assertRaises(UserError), self.cr.savepoint():
            self.env['mg.transport.trip'].create(dict(self._trip_vals(order), vehicle_id=foreign.id))
