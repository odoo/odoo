"""Operational authority and physical execution invariants on native voyages."""
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged

from .common import VoyageFixture


@tagged('post_install', '-at_install')
class TestVoyageControl(VoyageFixture, TransactionCase):
    def test_adjacent_plans_do_not_authorize_two_physical_executions(self):
        first = self._ready(self._voyage())
        second = self._ready(self._voyage(planned_start=first.planned_end,
            planned_end=first.planned_end + timedelta(days=2)))
        first.action_start()
        first_start = first.actual_start
        with self.assertRaises(UserError), self.cr.savepoint():
            second.action_start()
        self.assertEqual(second.state, 'ready')
        self.assertFalse(second.actual_start)
        first.action_suspend()
        with self.assertRaises(UserError), self.cr.savepoint():
            second.action_start()
        self.assertEqual(first.actual_start, first_start)
        self.assertEqual(first.state, 'suspended')

    def test_one_batch_cannot_start_two_adjacent_voyages_on_the_same_vessel(self):
        first = self._ready(self._voyage())
        second = self._ready(self._voyage(planned_start=first.planned_end,
            planned_end=first.planned_end + timedelta(days=2)))
        with self.assertRaises(UserError), self.cr.savepoint():
            (first | second).action_start()
        self.assertEqual((first | second).mapped('state'), ['ready', 'ready'])
        self.assertFalse(first.actual_start)
        self.assertFalse(second.actual_start)

    def test_one_batch_can_start_independent_vessels(self):
        first = self._ready(self._voyage())
        second = self._ready(self._voyage(vessel_id=self.vessel_b.id))
        (first | second).action_start()
        self.assertEqual((first | second).mapped('state'), ['in_progress', 'in_progress'])
        self.assertTrue(first.actual_start)
        self.assertTrue(second.actual_start)

    def test_operational_completion_releases_execution_without_rewriting_plans(self):
        first = self._start(self._voyage())
        second = self._ready(self._voyage(planned_start=first.planned_end,
            planned_end=first.planned_end + timedelta(days=2)))
        scheduled_end, departed = first.planned_end, first.actual_start
        first.action_complete()
        self.assertTrue(first.actual_end)
        second.action_start()
        self.assertEqual(second.state, 'in_progress')
        self.assertEqual(first.planned_end, scheduled_end)
        self.assertEqual(first.actual_start, departed)
        self.assertTrue(second.actual_start)

    def test_started_identity_cannot_be_reset_and_reassigned_through_planning(self):
        voyage = self._start(self._voyage())
        start, identity, vessel = voyage.actual_start, voyage.name, voyage.vessel_id
        voyage.action_suspend()
        for action in ('action_replan', 'action_reset_approval'):
            with self.subTest(action=action), self.assertRaises(UserError), self.cr.savepoint():
                getattr(voyage, action)()
        for values in ({'vessel_id': self.vessel_b.id}, {'name': 'Rewritten operational identity'},
                       {'planned_start': voyage.planned_start - timedelta(days=20)}):
            with self.subTest(values=values), self.assertRaises(UserError), self.cr.savepoint():
                voyage.write(values)
        self.assertEqual(voyage.actual_start, start)
        self.assertEqual(voyage.name, identity)
        self.assertEqual(voyage.vessel_id, vessel)
        self.assertEqual(voyage.state, 'suspended')

    def test_resume_rechecks_current_readiness_and_preserves_original_departure(self):
        voyage = self._start(self._voyage())
        start, digest = voyage.actual_start, voyage.approval_snapshot_hash
        voyage.action_suspend()
        self.vessel.write({'operational_state': 'maintenance'})
        with self.assertRaises(UserError), self.cr.savepoint():
            voyage.action_resume()
        self.assertEqual(voyage.state, 'suspended')
        self.vessel.write({'operational_state': 'available'})
        voyage.action_resume()
        self.assertEqual(voyage.state, 'in_progress')
        self.assertEqual(voyage.actual_start, start)
        self.assertEqual(voyage.approval_snapshot_hash, digest)

    def test_voyage_distance_rejects_nonfinite_values_on_create_and_edit(self):
        for value in (float('nan'), float('inf'), -float('inf'), -1):
            with self.subTest(value=value), self.assertRaises(UserError), self.cr.savepoint():
                self._voyage(distance_nm=value)
        voyage = self._voyage()
        for value in (float('nan'), float('inf')):
            with self.subTest(value=value), self.assertRaises(UserError), self.cr.savepoint():
                voyage.write({'distance_nm': value})
        self.assertEqual(voyage.distance_nm, 120)

    def test_ballast_readiness_does_not_require_invented_customer_cargo(self):
        ballast = self._voyage(with_cargo=False, voyage_type='ballast')
        self._ready(ballast)
        self.assertFalse(ballast.cargo_ids)
        laden = self._approve(self._voyage(vessel_id=self.vessel_b.id, with_cargo=False))
        with self.assertRaises(UserError), self.cr.savepoint():
            laden.action_ready()
        self.assertEqual(laden.state, 'approved')

    def test_leg_execution_is_independent_and_does_not_reapprove_planned_terms(self):
        voyage = self._start(self._voyage())
        leg = voyage.leg_ids
        snapshot, digest = voyage.approval_request_id.snapshot, voyage.approval_snapshot_hash
        self.assertEqual(leg.state, 'planned')
        leg.action_start()
        self.assertEqual(leg.state, 'sailing')
        self.assertTrue(leg.actual_start)
        self.assertFalse(leg.actual_end)
        with self.assertRaises(UserError), self.cr.savepoint():
            voyage.action_complete()
        with self.assertRaises(UserError), self.cr.savepoint():
            leg.write({'distance_nm': 500})
        voyage.action_suspend()
        leg.action_complete()
        self.assertEqual(leg.state, 'completed')
        self.assertGreaterEqual(leg.actual_end, leg.actual_start)
        self.assertEqual(voyage.state, 'suspended')
        self.assertTrue(voyage.approval_valid)
        self.assertEqual(voyage.approval_snapshot_hash, digest)
        self.assertEqual(voyage.approval_request_id.snapshot, snapshot)
        voyage.action_resume()
        voyage.action_complete()
        self.assertEqual(voyage.state, 'completed')

    def test_port_call_actuals_and_parent_completion_remain_independent(self):
        voyage = self._voyage()
        call = self._port_call(voyage)
        self._start(voyage)
        digest = voyage.approval_snapshot_hash
        call.action_arrive()
        self.assertEqual(call.state, 'arrived')
        self.assertTrue(call.actual_arrival)
        with self.assertRaises(UserError), self.cr.savepoint():
            voyage.action_complete()
        voyage.action_suspend()
        call.action_depart()
        self.assertEqual(call.state, 'departed')
        self.assertGreaterEqual(call.actual_departure, call.actual_arrival)
        self.assertEqual(voyage.state, 'suspended')
        self.assertEqual(voyage.approval_snapshot_hash, digest)
        voyage.action_resume()
        voyage.action_complete()

    def test_port_schedule_rejects_outside_parent_and_overlaps_but_accepts_adjacency(self):
        voyage = self._voyage()
        first = self._port_call(voyage)
        with self.assertRaises(UserError), self.cr.savepoint():
            self._port_call(voyage, planned_start=voyage.planned_start - timedelta(hours=1))
        with self.assertRaises(UserError), self.cr.savepoint():
            self._port_call(voyage, planned_start=first.planned_start + timedelta(minutes=30),
                planned_end=first.planned_end + timedelta(minutes=30))
        adjacent = self._port_call(voyage, port_id=self.destination.id,
            planned_start=first.planned_end, planned_end=first.planned_end + timedelta(hours=1))
        self.assertTrue(adjacent)

    def test_leg_and_port_workflow_and_actual_timestamps_are_server_controlled(self):
        voyage = self._voyage()
        call = self._port_call(voyage)
        for record, values in ((voyage.leg_ids, {'state': 'sailing'}),
                (voyage.leg_ids, {'actual_start': fields.Datetime.now()}),
                (call, {'state': 'arrived'}), (call, {'actual_departure': fields.Datetime.now()})):
            with self.subTest(model=record._name), self.assertRaises(UserError), self.cr.savepoint():
                record.with_context(mg_skip_approval=True, mg_operational_internal=True).write(values)
        forged = self._as(self.env['mg.voyage.port.call']).with_context(
            default_state='departed', default_actual_departure=fields.Datetime.now()).create({
                'voyage_id': voyage.id, 'port_id': self.destination.id,
                'planned_start': call.planned_end, 'planned_end': call.planned_end + timedelta(hours=1)})
        self.assertEqual(forged.state, 'planned')
        self.assertFalse(forged.actual_departure)

    def test_typed_leg_and_port_actions_require_an_active_parent(self):
        voyage = self._voyage()
        call = self._port_call(voyage)
        for record, action in ((voyage.leg_ids, 'action_start'), (call, 'action_arrive')):
            with self.subTest(action=action), self.assertRaises(UserError), self.cr.savepoint():
                getattr(record, action)()
        self.assertEqual(voyage.state, 'draft')
        self.assertEqual(call.state, 'planned')

    def test_draft_legal_entity_cannot_move_even_with_all_foreign_targets_rebound(self):
        voyage = self._voyage(with_legs=False, with_cargo=False)
        evidence_action = voyage.action_inspect_readiness()
        evidence = self.env['mg.voyage.readiness'].browse(evidence_action['res_id'])
        foreign_type = self.env['mg.vessel.type'].create({
            'name': 'SP05 foreign operational type', 'company_id': self.foreign_company.id,
            'block_critical_maintenance': False})
        foreign_vessel = self.env['mg.vessel'].create({
            'name': 'SP05 foreign operational vessel', 'code': 'SP05-FOREIGN-OPS',
            'company_id': self.foreign_company.id, 'vessel_type_id': foreign_type.id,
            'operational_state': 'available'})
        ports = self.env['mg.location'].create([
            {'name': 'SP05 foreign origin', 'code': 'SP05-FOR-ORIG', 'kind': 'port',
             'company_id': self.foreign_company.id, 'country_id': self.env.ref('base.my').id},
            {'name': 'SP05 foreign destination', 'code': 'SP05-FOR-DEST', 'kind': 'port',
             'company_id': self.foreign_company.id, 'country_id': self.env.ref('base.tr').id},
        ])
        self.manager.write({'company_ids': [Command.link(self.foreign_company.id)]})
        source = voyage.with_user(self.manager).with_context(
            allowed_company_ids=(self.company | self.foreign_company).ids)
        with self.assertRaisesRegex(UserError, 'legal entity is permanent'), self.cr.savepoint():
            source.write({'company_id': self.foreign_company.id,
                'vessel_id': foreign_vessel.id, 'origin_id': ports[0].id,
                'destination_id': ports[1].id, 'partner_id': False})
        self.assertEqual(voyage.company_id, self.company)
        self.assertEqual(voyage.vessel_id, self.vessel)
        self.assertEqual(evidence.company_id, self.company)
        self.assertEqual(evidence.voyage_id, voyage)
