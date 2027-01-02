"""Immutable operational observations and independently approved planning bases."""
import json
from datetime import timedelta
from hashlib import sha256

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.mg_voyage_estimation.tests.common import EstimateFixture

from .common import VoyageFixture


HISTORY_MODELS = ('mg.voyage.readiness', 'mg.voyage.close',
                  'mg.voyage.budget', 'mg.voyage.forecast')


def _json_copy(value):
    return json.loads(json.dumps(value, sort_keys=True))


@tagged('post_install', '-at_install')
class TestVoyageReadinessEvidence(VoyageFixture, TransactionCase):
    def test_actual_configured_readiness_failures_are_recorded_without_granting_authority(self):
        voyage = self._voyage(with_legs=False, with_cargo=False)
        action = voyage.action_inspect_readiness()
        evidence = self._as(self.env[action['res_model']].browse(action['res_id']))
        self.assertEqual(evidence._name, 'mg.voyage.readiness')
        self.assertEqual(evidence.result, 'blocked')
        self.assertEqual(evidence.stage, 'check')
        self.assertTrue(evidence.snapshot['errors'])
        self.assertEqual(evidence.voyage_id, voyage)
        self.assertEqual(evidence.vessel_id, voyage.vessel_id)
        self.assertEqual(evidence.company_id, voyage.company_id)
        self.assertEqual(evidence.actor_id, self.maker)
        self.assertEqual(voyage.state, 'draft')
        self.assertFalse(voyage.approval_valid)
        serialized = json.dumps(evidence.snapshot, sort_keys=True, separators=(',', ':'),
                                ensure_ascii=False, allow_nan=False)
        self.assertEqual(evidence.snapshot_hash, sha256(serialized.encode()).hexdigest())
        self.assertTrue(evidence.recorded_at)

    def test_readiness_history_retains_approved_departure_facts_when_current_condition_changes(self):
        voyage = self._start(self._voyage())
        request = voyage.approval_request_id
        initial_snapshot = _json_copy(request.snapshot)
        initial_hash = request.snapshot_hash
        departure = voyage.readiness_ids.filtered(lambda row: row.stage == 'start')
        self.assertEqual(len(departure), 1)
        old_snapshot, old_hash = _json_copy(departure.snapshot), departure.snapshot_hash
        self.assertEqual(departure.result, 'passed')
        self.assertEqual(departure.snapshot['errors'], [])
        self.vessel.write({'operational_state': 'maintenance'})
        action = voyage.action_inspect_readiness()
        current = self._as(self.env['mg.voyage.readiness'].browse(action['res_id']))
        self.assertEqual(current.result, 'blocked')
        self.assertTrue(current.snapshot['errors'])
        self.assertEqual(departure.snapshot, old_snapshot)
        self.assertEqual(departure.snapshot_hash, old_hash)
        self.assertEqual(request.snapshot, initial_snapshot)
        self.assertEqual(request.snapshot_hash, initial_hash)
        self.assertEqual(voyage.state, 'in_progress')

    def test_readiness_snapshot_retains_the_mutable_certificate_and_policy_facts(self):
        voyage = self._voyage()
        kind = self.env['mg.marine.certificate.type'].create({
            'name': 'SP05 factual readiness certificate', 'code': 'SP05-FACT',
            'company_id': self.company.id})
        self.vessel_type.write({'certificate_type_ids': [Command.link(kind.id)]})
        first_date = voyage.planned_start.date() - timedelta(days=20)
        last_date = voyage.planned_end.date() + timedelta(days=20)
        certificate = self.env['mg.vessel.certificate'].create({
            'vessel_id': self.vessel.id, 'company_id': self.company.id,
            'certificate_type_id': kind.id, 'reference': 'SP05-FACT-001',
            'valid_from': first_date, 'valid_until': last_date})
        action = voyage.action_inspect_readiness()
        original = self._as(self.env['mg.voyage.readiness'].browse(action['res_id']))
        self.assertEqual(original.result, 'passed')
        before = _json_copy(original.snapshot)
        self.assertEqual(before['configured_requirements']['minimum_crew'], 0)
        self.assertEqual(before['configured_requirements']['certificate_type_ids'], kind.ids)
        self.assertEqual(before['vessel_operational_state'], 'available')
        self.assertEqual(before['certificate_facts'], [{
            'id': certificate.id, 'certificate_type_id': kind.id,
            'valid_from': fields.Date.to_string(first_date),
            'valid_until': fields.Date.to_string(last_date), 'covers_period': True}])
        certificate.write({'valid_until': voyage.planned_start.date() - timedelta(days=1)})
        self.vessel_type.write({'minimum_crew': 2})
        self.vessel.write({'operational_state': 'maintenance'})
        action = voyage.action_inspect_readiness()
        current = self._as(self.env['mg.voyage.readiness'].browse(action['res_id']))
        self.assertEqual(current.result, 'blocked')
        self.assertEqual(current.snapshot['configured_requirements']['minimum_crew'], 2)
        self.assertEqual(current.snapshot['vessel_operational_state'], 'maintenance')
        self.assertFalse(current.snapshot['certificate_facts'][0]['covers_period'])
        self.assertEqual(original.snapshot, before)

    def test_public_crud_and_parent_relation_commands_cannot_manufacture_or_rewrite_history(self):
        voyage = self._voyage()
        action = voyage.action_inspect_readiness()
        record = self._as(self.env['mg.voyage.readiness'].browse(action['res_id']))
        original = _json_copy(record.snapshot)
        for model_name in HISTORY_MODELS:
            with self.subTest(model=model_name), self.assertRaises(AccessError):
                self._as(self.env[model_name]).with_context(
                    mg_operational_internal=True, default_actor_id=self.manager.id,
                    default_snapshot={'errors': []}, default_result='passed').create({
                        'voyage_id': voyage.id, 'company_id': voyage.company_id.id})
        for values in ({'snapshot': {'errors': []}}, {'result': 'blocked'},
                       {'actor_id': self.manager.id}, {'snapshot_hash': 'forged'}):
            with self.subTest(values=values), self.assertRaises(AccessError):
                record.write(values)
        with self.assertRaises(AccessError):
            record.unlink()
        with self.assertRaises(AccessError):
            voyage.write({'readiness_ids': [Command.clear()]})
        self.assertEqual(record.snapshot, original)

    def test_stored_vessel_scope_protects_historical_assessment_after_draft_reallocation(self):
        voyage = self._voyage()
        action = voyage.action_inspect_readiness()
        record = self._as(self.env['mg.voyage.readiness'].browse(action['res_id']))
        voyage.write({'vessel_id': self.vessel_b.id})
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set(self.vessel_b.ids)]})
        self.assertEqual(self._as(voyage, self.scoped).read(['id'])[0]['id'], voyage.id)
        with self.assertRaises(AccessError):
            self._as(record, self.scoped).read(['snapshot'])
        self.assertFalse(self._as(record.browse(), self.scoped).search([('id', '=', record.id)]))
        self.assertEqual(record.vessel_id, self.vessel)
        self.assertEqual(record.snapshot['vessel_id'], self.vessel.id)

    def test_source_access_is_checked_before_any_new_readiness_capture(self):
        voyage = self._voyage(vessel_id=self.vessel_b.id)
        before = self.env['mg.voyage.readiness'].search_count([('voyage_id', '=', voyage.id)])
        with self.assertRaises(AccessError), self.cr.savepoint():
            self._as(voyage, self.scoped).action_inspect_readiness()
        self.assertEqual(self.env['mg.voyage.readiness'].search_count([('voyage_id', '=', voyage.id)]), before)


@tagged('post_install', '-at_install')
class TestVoyagePlanningEvidence(EstimateFixture, AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vessel.write({'operational_state': 'available'})
        cls.manager.write({'group_ids': [Command.link(cls.env.ref('account.group_account_readonly').id)]})
        cls.origin, cls.destination = cls.env['mg.location'].create([
            {'name': 'SP05 evidence loading port', 'code': 'SP05-EV-LOAD', 'kind': 'port',
             'country_id': cls.env.ref('base.tr').id, 'company_id': cls.company.id},
            {'name': 'SP05 evidence discharge port', 'code': 'SP05-EV-DISCH', 'kind': 'port',
             'country_id': cls.env.ref('base.my').id, 'company_id': cls.company.id},
        ])
        cls.env['mg.approval.policy'].create({
            'name': 'SP05 explicit administrative voyage authority', 'company_id': cls.company.id,
            'model_id': cls.env['ir.model']._get_id('mg.voyage'), 'minimum_amount': 0,
            'approver_ids': [Command.set(cls.approver.ids)], 'quorum': 1})

    def _voyage(self, estimate=None):
        start = fields.Datetime.now() - timedelta(days=1)
        values = {'company_id': self.company.id, 'currency_id': self.company.currency_id.id,
            'vessel_id': self.vessel.id, 'partner_id': self.partner.id,
            'origin_id': self.origin.id, 'destination_id': self.destination.id,
            'planned_start': start, 'planned_end': start + timedelta(days=3),
            'distance_nm': 120, 'voyage_type': 'ballast', 'amount': 100}
        if estimate:
            values.update(fixture_id=estimate.fixture_id.id, estimate_id=estimate.id)
        voyage = self._as(self.env['mg.voyage']).create(values)
        self._as(self.env['mg.voyage.leg']).create({
            'voyage_id': voyage.id, 'company_id': self.company.id,
            'origin_id': self.origin.id, 'destination_id': self.destination.id,
            'planned_start': voyage.planned_start, 'planned_end': voyage.planned_end,
            'distance_nm': 120})
        return voyage

    def _approved_study(self, vessels=None):
        fixture = self._fix_fixture(self._fixture(vessels=vessels))
        return self._approve_estimate(self._estimate(fixture=fixture))

    def _capture(self, voyage, study, kind='budget', actor=None, reason=None):
        action = getattr(self._as(voyage, actor or self.manager), 'action_capture_' + kind)(
            estimate_id=study.id, reason='SP05 explicit approved-estimate planning capture' if reason is None else reason)
        return self._as(self.env[action['res_model']].browse(action['res_id']), actor or self.manager)

    def _complete_operations(self, voyage):
        voyage.action_plan()
        voyage.action_submit()
        self._as(voyage, self.approver).action_approve()
        voyage.action_ready()
        voyage.action_start()
        voyage.action_complete()
        self.assertEqual(voyage.state, 'completed')
        return voyage

    def _legacy_close_evidence(self, voyage):
        # Only the preserved legacy mixed profile adds this requirement. Use
        # actual native posted items there; do not forge a passed close gate.
        if 'mg_voyage_id' not in self.env['account.move']._fields:
            return
        entry = self.env['account.move'].create({
            'date': fields.Date.today(), 'journal_id': self.company_data['default_journal_misc'].id,
            'mg_voyage_id': voyage.id,
            'line_ids': [
                Command.create({'name': 'SP05 test recognized freight',
                    'account_id': self.company_data['default_account_revenue'].id, 'credit': 100}),
                Command.create({'name': 'SP05 test voyage service',
                    'account_id': self.company_data['default_account_expense'].id, 'debit': 100}),
            ]})
        entry.action_post()
        self.assertEqual(entry.state, 'posted')

    def test_planning_capture_uses_the_approved_estimate_without_creating_an_accounting_balance(self):
        study = self._approved_study()
        voyage = self._voyage(study)
        journal_count = self.env['account.move'].search_count([('company_id', '=', self.company.id)])
        budget = self._capture(voyage, study)
        forecast = self._capture(voyage, study, 'forecast')
        for record in (budget, forecast):
            with self.subTest(model=record._name):
                self.assertEqual(record.source_estimate_id, study)
                self.assertEqual(record.source_request_id, study.approval_request_id)
                self.assertEqual(record.currency_id, study.currency_id)
                self.assertEqual(record.estimated_revenue, 51000)
                self.assertEqual(record.estimated_cost, 21000)
                self.assertEqual(record.estimated_contribution, 35000)
                self.assertEqual(record.estimated_operating_result, 30000)
                self.assertEqual(record.estimated_tce, 7000)
                self.assertEqual(record.snapshot['approval_snapshot_hash'], study.approval_snapshot_hash)
                self.assertEqual(record.actor_id, self.manager)
                self.assertEqual(record.version_number, 1)
        self.assertEqual(voyage.state, 'draft')
        self.assertFalse(voyage.approval_valid)
        self.assertEqual(self.env['account.move'].search_count([('company_id', '=', self.company.id)]), journal_count)

    def test_new_approved_forecast_creates_another_planning_version_and_keeps_original_snapshot(self):
        original = self._approved_study()
        voyage = self._voyage(original)
        baseline = self._capture(voyage, original)
        first_snapshot, first_hash = _json_copy(baseline.snapshot), baseline.snapshot_hash
        revised = self._revision(original, kind='forecast', fuel_price_factor=1.10)
        self._approve_estimate(revised)
        second = self._capture(voyage, revised)
        self.assertEqual(second.version_number, 2)
        self.assertEqual(second.previous_id, baseline)
        self.assertEqual(second.source_estimate_id, revised)
        self.assertEqual(second.estimated_cost, 22200)
        self.assertEqual(baseline.estimated_cost, 21000)
        self.assertEqual(baseline.snapshot, first_snapshot)
        self.assertEqual(baseline.snapshot_hash, first_hash)
        self.assertEqual(original.total_expenses, 21000)

    def test_planning_capture_requires_explicit_manager_and_live_independent_estimate_authority(self):
        study = self._approved_study()
        voyage = self._voyage(study)
        with self.assertRaises(AccessError), self.cr.savepoint():
            self._capture(voyage, study, actor=self.maker)
        draft = self._estimate(fixture=study.fixture_id)
        with self.assertRaises(UserError), self.cr.savepoint():
            self._capture(voyage, draft)
        baseline = self._capture(voyage, study)
        snapshot = _json_copy(baseline.snapshot)
        self.estimate_policy.write({'minimum_amount': 999999})
        with self.assertRaises(UserError), self.cr.savepoint():
            self._capture(voyage, study)
        self.assertEqual(len(voyage.budget_ids), 1)
        self.assertEqual(baseline.snapshot, snapshot)

    def test_planning_source_must_match_company_vessel_fixture_and_reason(self):
        study = self._approved_study()
        voyage = self._voyage(study)
        for reason in ('', '   '):
            with self.subTest(reason=reason), self.assertRaises(ValidationError), self.cr.savepoint():
                self._capture(voyage, study, reason=reason)
        unrelated = self._approved_study()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._capture(voyage, unrelated)
        self.assertFalse(voyage.budget_ids)

    def test_planning_snapshots_and_parent_links_cannot_be_rewritten_or_deleted(self):
        study = self._approved_study()
        voyage = self._voyage(study)
        record = self._capture(voyage, study)
        snapshot, digest = _json_copy(record.snapshot), record.snapshot_hash
        for values in ({'estimated_cost': 1}, {'source_request_id': False},
                       {'version_number': 99}, {'company_id': self.foreign_company.id}):
            with self.subTest(values=values), self.assertRaises(AccessError):
                record.with_context(mg_operational_internal=True).write(values)
        with self.assertRaises(AccessError):
            record.unlink()
        with self.assertRaises(AccessError):
            self._as(voyage, self.manager).write({'budget_ids': [Command.clear()]})
        self.assertEqual(record.snapshot, snapshot)
        self.assertEqual(record.snapshot_hash, digest)

    def test_shared_fixture_scope_covers_planning_snapshot_reads_and_capture(self):
        study = self._approved_study(self.vessel | self.vessel_b)
        voyage = self._voyage(study)
        record = self._capture(voyage, study)
        with self.assertRaises(AccessError):
            self._as(record, self.scoped).read(['estimated_cost', 'snapshot'])
        with self.assertRaises(AccessError), self.cr.savepoint():
            self._capture(voyage, study, actor=self.scoped)
        self.assertFalse(self._as(record.browse(), self.scoped).search([('id', '=', record.id)]))

    def test_planning_history_keeps_full_source_scope_after_draft_anchors_are_cleared(self):
        study = self._approved_study(vessels=self.vessel | self.vessel_b)
        voyage = self._voyage(study)
        budget = self._capture(voyage, study)
        forecast = self._capture(voyage, study, 'forecast')
        voyage.write({'fixture_id': False, 'estimate_id': False})
        # The current operational source is now visible on vessel A alone;
        # old commercial snapshots still contain the shared A+B study terms.
        self.assertEqual(self._as(voyage, self.scoped).read(['id'])[0]['id'], voyage.id)
        for record in (budget, forecast):
            with self.subTest(model=record._name):
                with self.assertRaises(AccessError):
                    self._as(record, self.scoped).read(['snapshot'])
                self.assertFalse(self._as(record.browse(), self.scoped).search([
                    ('id', '=', record.id)]))
                self.assertEqual(self._as(record, self.manager).read(['id'])[0]['id'], record.id)

    def test_financial_handover_and_closed_voyages_reject_new_planning_captures(self):
        study = self._approved_study()
        voyage = self._complete_operations(self._voyage(study))
        voyage.write({'financial_review_note': 'SP05 review handover only', 'close_note': 'SP05 administrative completion'})
        voyage.action_financial_review()
        for kind in ('budget', 'forecast'):
            with self.subTest(kind=kind), self.assertRaises(UserError), self.cr.savepoint():
                self._capture(voyage, study, kind)
        self._legacy_close_evidence(voyage)
        self._as(voyage, self.manager).action_close()
        for kind in ('budget', 'forecast'):
            with self.subTest(kind=kind), self.assertRaises(UserError), self.cr.savepoint():
                self._capture(voyage, study, kind)
        self.assertEqual(voyage.state, 'closed')

    def test_actual_administrative_close_and_reopen_append_independent_immutable_reviews(self):
        voyage = self._complete_operations(self._voyage())
        original_request = voyage.approval_request_id
        original_snapshot, original_hash = _json_copy(original_request.snapshot), original_request.snapshot_hash
        voyage.write({'financial_review_note': 'Invoices and expenses handed over for later financial control',
                      'close_note': 'Operations reviewed; this is not financial certification'})
        voyage.action_financial_review()
        self._legacy_close_evidence(voyage)
        self._as(voyage, self.manager).action_close()
        closing = voyage.close_ids.filtered(lambda row: row.kind == 'administrative_close')
        self.assertEqual(len(closing), 1)
        self.assertEqual(closing.source_request_id, original_request)
        self.assertEqual(closing.snapshot['approval_snapshot'], original_snapshot)
        self.assertEqual(closing.snapshot['approval_snapshot_hash'], original_hash)
        self.assertEqual(closing.snapshot['review_scope'], 'administrative_handover_only')
        self.assertTrue(closing.snapshot['actual_start'])
        self.assertTrue(closing.snapshot['actual_end'])
        snapshot, digest = _json_copy(closing.snapshot), closing.snapshot_hash
        with self.assertRaises(AccessError):
            closing.write({'note': 'Retrospective approval'})
        with self.assertRaises(AccessError):
            closing.unlink()
        voyage.write({'reopen_reason': 'Additional review of recorded operational evidence'})
        self._as(voyage, self.manager).action_reopen()
        reopening = voyage.close_ids.filtered(lambda row: row.kind == 'reopen')
        self.assertEqual(len(reopening), 1)
        self.assertEqual(reopening.note, voyage.reopen_reason)
        self.assertEqual(reopening.source_request_id, original_request)
        self.assertEqual(closing.snapshot, snapshot)
        self.assertEqual(closing.snapshot_hash, digest)
        self.assertEqual(original_request.snapshot, original_snapshot)
        self.assertEqual(original_request.snapshot_hash, original_hash)
        self.assertEqual(voyage.state, 'financial_review')
