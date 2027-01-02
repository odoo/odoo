"""Critical filed-fact, effective correction and whole-batch cargo bounds."""
import base64
from datetime import timedelta
from hashlib import sha256
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged, TransactionCase

from .common import CargoFixture


@tagged('post_install', '-at_install')
class TestCargoTally(CargoFixture, TransactionCase):
    def _executing_cargo(self):
        voyage = self._start(self._cargo_voyage())
        return voyage, self._as(voyage.cargo_ids)

    def _correction(self, record, reason='Synthetic documented observation correction'):
        action = record.action_create_correction(reason)
        return record.browse(action['res_id'])

    def _port_call(self, voyage, sequence=10, start_hours=12, end_hours=6):
        return self._as(self.env['mg.voyage.port.call']).create({
            'voyage_id': voyage.id, 'company_id': voyage.company_id.id,
            'port_id': voyage.destination_id.id, 'sequence': sequence,
            'planned_start': voyage.planned_end - timedelta(hours=start_hours),
            'planned_end': voyage.planned_end - timedelta(hours=end_hours),
            'terminal_name': 'Synthetic cargo observation terminal'})

    def test_file_load_and_discharge_retain_separate_effective_observations(self):
        voyage, cargo = self._executing_cargo()
        original_authority = voyage.approval_snapshot_hash
        load = self._tally(cargo, weight_tonnes=60, package_count=12)
        load.action_file()
        discharge = self._tally(cargo, event_type='discharging', weight_tonnes=20, package_count=4)
        discharge.action_file()
        self.assertEqual((cargo.loaded_weight_tonnes, cargo.discharged_weight_tonnes,
                          cargo.onboard_weight_tonnes), (60, 20, 40))
        self.assertEqual((cargo.loaded_package_count, cargo.discharged_package_count,
                          cargo.onboard_package_count), (12, 4, 8))
        self.assertTrue(cargo.has_filed_tally)
        self.assertEqual(load.filed_by_id, self.maker)
        self.assertTrue(load.filed_at and load.snapshot_hash)
        self.assertEqual(load.snapshot['allocation_snapshot']['planned_weight_tonnes'], 100)
        self.assertEqual(load.snapshot['allocation_snapshot']['hold_id'], self.hold.id)
        self.assertEqual(voyage.approval_snapshot_hash, original_authority)
        self.assertTrue(voyage.approval_valid)

    def test_optional_port_provenance_retains_known_facts_and_rejects_another_voyage(self):
        voyage = self._cargo_voyage()
        port_call = self._port_call(voyage)
        other = self._cargo_voyage(vessel_id=self.vessel_b.id)
        other_call = self._port_call(other)
        self._start(voyage)
        cargo = self._as(voyage.cargo_ids)
        tally = self._tally(cargo, port_call_id=port_call.id)
        survey = self._survey(cargo, port_call_id=port_call.id,
                              surveyor_id=self.customer.id)
        for record in (tally, survey):
            with self.subTest(model=record._name):
                with self.assertRaises(ValidationError), self.cr.savepoint():
                    record.write({'port_call_id': other_call.id})
                record.action_file()
                self.assertEqual(record.port_call_id, port_call)
                self.assertEqual(record.snapshot['port_call_id'], port_call.id)
                self.assertEqual(record.snapshot['port_call_snapshot']['port_id'], self.destination.id)
                self.assertEqual(record.snapshot['port_call_snapshot']['state'], 'planned')
                self.assertFalse(record.snapshot['port_call_snapshot']['actual_arrival'])
        self.assertEqual(survey.snapshot['surveyor_id'], self.customer.id)
        for create in (self._tally, self._survey):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                create(cargo, port_call_id=other_call.id)

    def test_tally_and_survey_corrections_keep_their_original_port_provenance(self):
        voyage = self._cargo_voyage()
        first_call = self._port_call(voyage)
        second_call = self._port_call(voyage, sequence=20, start_hours=6, end_hours=0)
        self._start(voyage)
        cargo = self._as(voyage.cargo_ids)
        for source in (self._tally(cargo, port_call_id=first_call.id),
                       self._survey(cargo, port_call_id=first_call.id)):
            source.action_file()
            correction = self._correction(source)
            with self.subTest(model=source._name):
                self.assertEqual(correction.port_call_id, first_call)
                with self.assertRaises(ValidationError), self.cr.savepoint():
                    correction.write({'port_call_id': second_call.id})
                with self.assertRaises(ValidationError), self.cr.savepoint():
                    correction.write({'port_call_id': False})
                correction.action_file()
                self.assertEqual(correction.snapshot['port_call_id'], first_call.id)
                self.assertEqual(source.snapshot['port_call_id'], first_call.id)

    def test_whole_filing_batch_cannot_evade_planned_weight_or_package_limits(self):
        _, cargo = self._executing_cargo()
        first = self._tally(cargo, weight_tonnes=60, package_count=12)
        second = self._tally(cargo, weight_tonnes=50, package_count=10)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            (first | second).action_file()
        self.assertEqual(first.state, 'draft')
        self.assertEqual(second.state, 'draft')
        self.assertFalse(cargo.has_filed_tally)
        second.write({'weight_tonnes': 40, 'package_count': 8})
        (first | second).action_file()
        self.assertEqual(cargo.loaded_weight_tonnes, 100)
        self.assertEqual(cargo.loaded_package_count, 20)
        extra = self._tally(cargo, weight_tonnes=1, package_count=0)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            extra.action_file()

    def test_discharging_cannot_precede_or_exceed_effective_loading(self):
        _, cargo = self._executing_cargo()
        discharge = self._tally(cargo, event_type='discharging', weight_tonnes=30, package_count=6)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            discharge.action_file()
        # Keep the load event within the clock already known by the earlier
        # received discharge. Creating it with a later wall clock must not
        # require rewriting that discharge beyond its immutable receipt time.
        load = self._tally(cargo, weight_tonnes=25, package_count=5,
                           occurred_at=discharge.occurred_at)
        load.action_file()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            discharge.action_file()
        discharge.write({'weight_tonnes': 25, 'package_count': 5,
                         'occurred_at': load.occurred_at})
        discharge.action_file()
        self.assertEqual(cargo.onboard_weight_tonnes, 0)
        self.assertEqual(cargo.onboard_package_count, 0)

    def test_draft_correction_retains_old_balance_until_filed_then_replaces_once(self):
        _, cargo = self._executing_cargo()
        original = self._tally(cargo, weight_tonnes=60, package_count=12)
        original.action_file()
        original_facts = original.read(['occurred_at', 'received_at', 'filed_at', 'filed_by_id',
            'weight_tonnes', 'package_count', 'snapshot', 'snapshot_hash'])[0]
        correction = self._correction(original)
        correction.write({'weight_tonnes': 40, 'package_count': 8})
        self.assertEqual(cargo.loaded_weight_tonnes, 60)
        self.assertEqual(cargo._effective_tallies(), original)
        correction.action_file()
        self.assertEqual(cargo.loaded_weight_tonnes, 40)
        self.assertEqual(cargo.loaded_package_count, 8)
        self.assertEqual(cargo._effective_tallies(), correction)
        self.assertEqual(correction.previous_id, original)
        self.assertEqual(correction.revision_number, 2)
        self.assertEqual(original.read(list(original_facts.keys() - {'id'}))[0], original_facts)
        latest = self._correction(correction)
        latest.write({'weight_tonnes': 50, 'package_count': 10})
        latest.action_file()
        self.assertEqual(cargo._effective_tallies(), latest)
        self.assertEqual(cargo.loaded_weight_tonnes, 50)

    def test_loading_correction_cannot_make_existing_discharge_impossible(self):
        _, cargo = self._executing_cargo()
        load = self._tally(cargo, weight_tonnes=60, package_count=12)
        load.action_file()
        discharge = self._tally(cargo, event_type='discharging', weight_tonnes=50, package_count=10)
        discharge.action_file()
        correction = self._correction(load)
        correction.write({'weight_tonnes': 40, 'package_count': 8})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            correction.action_file()
        self.assertEqual(correction.state, 'draft')
        self.assertEqual(cargo.loaded_weight_tonnes, 60)
        self.assertEqual(cargo.onboard_weight_tonnes, 10)
        correction.write({'weight_tonnes': 70, 'package_count': 14})
        correction.action_file()
        self.assertEqual(cargo.onboard_weight_tonnes, 20)

    def test_correction_lineage_requires_filed_latest_source_reason_and_fixed_event(self):
        _, cargo = self._executing_cargo()
        source = self._tally(cargo)
        with self.assertRaises(UserError), self.cr.savepoint():
            source.action_create_correction('Not yet filed')
        source.action_file()
        for reason in (False, '', '   ', 5):
            with self.subTest(reason=reason), self.assertRaises(UserError), self.cr.savepoint():
                source.action_create_correction(reason)
        correction = self._correction(source)
        for values in ({'event_type': 'discharging'},
                       {'occurred_at': source.occurred_at - timedelta(hours=1)}):
            with self.subTest(values=values), self.assertRaises(ValidationError), self.cr.savepoint():
                correction.write(values)
        with self.assertRaises(UserError), self.cr.savepoint():
            self._correction(source)
        with self.assertRaises(UserError), self.cr.savepoint():
            correction.unlink()
        with self.assertRaises(UserError), self.cr.savepoint():
            source.copy()

    def test_filed_facts_and_binary_evidence_remain_permanent_across_correction(self):
        _, cargo = self._executing_cargo()
        source = self._tally(cargo)
        content = b'Synthetic immutable tally sheet bytes'
        attachment = self._as(self.env['ir.attachment']).create({
            'name': 'SP06 tally sheet.txt', 'res_model': source._name, 'res_id': source.id,
            'company_id': self.company.id, 'datas': base64.b64encode(content)})
        source.action_file()
        self.assertEqual(source.filed_evidence[0]['id'], attachment.id)
        self.assertEqual(source.filed_evidence[0]['checksum'], attachment.checksum)
        digest = sha256(content).hexdigest()
        for action in (lambda: source.write({'weight_tonnes': 30}), lambda: source.unlink(),
                       lambda: attachment.write({'datas': base64.b64encode(b'replacement')}),
                       lambda: attachment.unlink()):
            with self.assertRaises(UserError), self.cr.savepoint():
                action()
        correction = self._correction(source)
        self.assertFalse(correction.attachment_ids)
        correction.action_file()
        self.assertEqual(sha256(attachment.raw).hexdigest(), digest)
        self.assertEqual(source.weight_tonnes, 25)

    def test_receipt_clock_is_server_factual_and_events_normalize_to_utc(self):
        _, cargo = self._executing_cargo()
        now = fields.Datetime.now()
        event = now - timedelta(hours=2)
        offset_text = (event + timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M:%S') + '+03:00'
        record = self._tally(cargo, occurred_at=offset_text)
        self.assertEqual(record.occurred_at, event)
        self.assertGreaterEqual(record.received_at, now)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._tally(cargo, occurred_at=now + timedelta(days=1))
        with self.assertRaises(ValidationError), self.cr.savepoint():
            record.write({'occurred_at': record.received_at + timedelta(seconds=1)})
        record.action_file()
        self.assertEqual(record.snapshot['occurred_at'], fields.Datetime.to_string(event))
        self.assertEqual(record.recorded_at, record.create_date)

    def test_filing_is_operational_not_dependent_on_unexpired_financial_authority(self):
        voyage, cargo = self._executing_cargo()
        after_expiry = voyage.approval_deadline + timedelta(seconds=1)
        with patch.object(fields.Datetime, 'now', return_value=after_expiry):
            with self.assertRaises(UserError):
                voyage._require_approved()
            tally = self._tally(cargo)
            tally.action_file()
            survey = self._survey(cargo)
            survey.action_file()
        self.assertEqual(tally.state, 'filed')
        self.assertEqual(survey.state, 'filed')
        self.assertEqual(voyage.state, 'in_progress')

    def test_before_departure_drafts_cannot_be_filed_and_handover_freezes_remaining_drafts(self):
        voyage = self._cargo_voyage()
        cargo = self._as(voyage.cargo_ids)
        tally = self._tally(cargo)
        with self.assertRaises(UserError), self.cr.savepoint():
            tally.action_file()
        self._start(voyage)
        tally.action_file()
        draft = self._survey(cargo)
        self._tally(cargo, event_type='discharging').action_file()
        voyage.action_complete()
        voyage.action_financial_review()
        for action in (lambda: draft.write({'description': 'Late rewrite'}),
                       lambda: draft.action_file(), lambda: draft.unlink(),
                       lambda: self._tally(cargo), lambda: tally.action_create_correction('Late correction')):
            with self.assertRaises(UserError), self.cr.savepoint():
                action()
        self.assertEqual(tally.state, 'filed')
        self.assertEqual(draft.state, 'draft')

    def test_nonfinite_negative_fractional_or_boolean_cargo_quantities_are_rejected(self):
        _, cargo = self._executing_cargo()
        for values in ({'weight_tonnes': float('nan')}, {'weight_tonnes': float('inf')},
                       {'weight_tonnes': -1}, {'weight_tonnes': True},
                       {'package_count': -1}, {'package_count': 1.5}, {'package_count': True}):
            with self.subTest(values=values), self.assertRaises(ValidationError), self.cr.savepoint():
                self._tally(cargo, **values)


@tagged('post_install', '-at_install')
class TestCargoSurvey(CargoFixture, TransactionCase):
    def test_survey_filing_and_correction_preserve_findings_without_altering_tally_balances(self):
        voyage = self._start(self._cargo_voyage())
        cargo = self._as(voyage.cargo_ids)
        survey = self._survey(cargo, survey_type='damage', description='Initial reported minor damage',
                              weight_tonnes=2, package_count=1)
        survey.action_file()
        before = survey.read(['description', 'weight_tonnes', 'package_count', 'snapshot', 'snapshot_hash'])[0]
        action = survey.action_create_correction('Additional physical inspection findings')
        corrected = survey.browse(action['res_id'])
        corrected.write({'description': 'Corrected factual observation', 'weight_tonnes': 1})
        corrected.action_file()
        self.assertEqual(corrected.revision_number, 2)
        self.assertEqual(survey.read(list(before.keys() - {'id'}))[0], before)
        self.assertFalse(cargo.has_filed_tally)
        self.assertEqual(cargo.loaded_weight_tonnes, 0)
        self.assertEqual(corrected.snapshot['description'], 'Corrected factual observation')

    def test_survey_requires_findings_and_affected_quantities_within_source_allocation(self):
        voyage = self._start(self._cargo_voyage())
        cargo = self._as(voyage.cargo_ids)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._survey(cargo, description=' ')
        for values in ({'weight_tonnes': 101}, {'package_count': 21}):
            record = self._survey(cargo, survey_type='shortage', **values)
            with self.subTest(values=values), self.assertRaises(ValidationError), self.cr.savepoint():
                record.action_file()
            self.assertEqual(record.state, 'draft')

    def test_fixed_correction_dialogs_route_to_their_actual_sources(self):
        voyage = self._start(self._cargo_voyage())
        cargo = self._as(voyage.cargo_ids)
        tally = self._tally(cargo)
        survey = self._survey(cargo)
        for source, model, target in ((tally, 'mg.cargo.tally.correction', 'tally_id'),
                                      (survey, 'mg.cargo.survey.correction', 'survey_id')):
            source.action_file()
            action = source.action_correction()
            self.assertEqual(action['res_model'], model)
            self.assertEqual(action['context']['default_' + target], source.id)
            wizard = self._as(self.env[model]).create({target: source.id, 'reason': 'Synthetic correction dialog'})
            correction = source.browse(wizard.action_create()['res_id'])
            self.assertEqual(correction.previous_id, source)
            self.assertEqual(correction.correction_reason, 'Synthetic correction dialog')
