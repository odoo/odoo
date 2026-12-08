from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSP05PortCall(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        typ = cls.env['mg.vessel.type'].create({'name': 'Port call type', 'block_critical_maintenance': False})
        vessel = cls.env['mg.vessel'].create({'name': 'Port call vessel', 'code': 'SP05-PC',
            'vessel_type_id': typ.id, 'operational_state': 'available', 'dwt': 100})
        cls.port = cls.env['mg.location'].create({'name': 'Port call origin', 'code': 'SP05-PC-O',
            'country_id': cls.env.ref('base.my').id})
        dest = cls.env['mg.location'].create({'name': 'Port call destination', 'code': 'SP05-PC-D',
            'country_id': cls.env.ref('base.tr').id})
        cls.voyage = cls.env['mg.voyage'].create({'vessel_id': vessel.id, 'origin_id': cls.port.id,
            'destination_id': dest.id, 'planned_start': '2026-12-10 00:00:00',
            'planned_end': '2026-12-15 00:00:00'})
        group = cls.env.ref('mg_logistics_core.group_logistics_user')
        cls.approver = cls.env['res.users'].create({'name': 'Port call approver', 'login': 'sp05_port_approver',
            'company_id': cls.env.company.id, 'company_ids': [Command.set(cls.env.company.ids)],
            'group_ids': [Command.set([group.id])]})
        cls.env['mg.approval.policy'].create({'name': 'Port call approval',
            'model_id': cls.env['ir.model']._get_id('mg.voyage'), 'minimum_amount': 0,
            'approver_ids': [Command.set(cls.approver.ids)]})

    def _call(self, **values):
        vals = {'voyage_id': self.voyage.id, 'port_id': self.port.id, 'sequence': 10,
                'planned_arrival': '2026-12-11 00:00:00', 'planned_departure': '2026-12-11 05:00:00'}
        vals.update(values)
        return self.env['mg.voyage.port.call'].create(vals)

    def test_plan_snapshot_and_legacy_payload(self):
        self.assertNotIn('port_call_ids', self.voyage._approval_material_payload())
        call = self._call()
        payload = self.voyage._approval_material_payload()['port_call_ids'][0]
        self.assertEqual(payload['id'], call.id)
        self.assertNotIn('actual_arrival', payload)
        self.assertEqual(call.call_state, 'planned')

    def test_schedule_bounds_and_overlap(self):
        self._call()
        for values in ({'sequence': 20, 'planned_arrival': '2026-12-10 20:00:00'},
                       {'sequence': 20, 'planned_arrival': '2026-12-16 00:00:00',
                        'planned_departure': '2026-12-17 00:00:00'}):
            with self.subTest(values=values):
                with self.assertRaises(ValidationError), self.cr.savepoint():
                    self._call(**values)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.voyage.write({'planned_end': '2026-12-10 12:00:00'})

    def test_direct_clock_and_context_forgery(self):
        with self.assertRaises(AccessError), self.cr.savepoint():
            self._call(actual_arrival='2026-12-11 00:00:00')
        call = self.env['mg.voyage.port.call'].with_context(default_actual_arrival='2026-12-11 00:00:00').create({
            'voyage_id': self.voyage.id, 'port_id': self.port.id, 'planned_arrival': '2026-12-11 00:00:00',
            'planned_departure': '2026-12-11 05:00:00'})
        self.assertFalse(call.actual_arrival)
        with self.assertRaises(AccessError), self.cr.savepoint():
            call.write({'actual_departure': '2026-12-11 05:00:00'})
        with self.assertRaises(UserError), self.cr.savepoint():
            call.action_arrive()

    def test_approved_plan_freezes_and_actual_clocks_are_independent(self):
        first = self._call()
        second = self._call(sequence=20, planned_arrival='2026-12-12 00:00:00',
                            planned_departure='2026-12-12 05:00:00')
        self.voyage.action_submit()
        self.voyage.with_user(self.approver).action_approve()
        with self.assertRaises(UserError), self.cr.savepoint():
            first.write({'sequence': 15})
        with self.assertRaises(UserError), self.cr.savepoint():
            self._call(sequence=30, planned_arrival='2026-12-13 00:00:00',
                       planned_departure='2026-12-13 05:00:00')
        # Isolate the clock transition tests from the existing vessel readiness
        # fixture. Production callers must use the public voyage lifecycle.
        self.voyage._transition('in_progress', {'approved'})
        with self.assertRaises(UserError), self.cr.savepoint():
            second.action_arrive()
        with self.assertRaises(UserError), self.cr.savepoint():
            first.action_depart()
        first.action_arrive()
        self.assertEqual(first.call_state, 'arrived')
        self.assertEqual(first.arrival_actor_id, self.env.user)
        with self.assertRaises(UserError), self.cr.savepoint():
            first.action_arrive()
        first.action_depart()
        self.assertEqual(first.call_state, 'departed')
        second.action_arrive()
        self.assertEqual(second.call_state, 'arrived')
        self.assertTrue(self.voyage._approval_is_valid())
