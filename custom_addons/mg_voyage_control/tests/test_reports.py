"""Daily operational facts, immutable filing and authenticated replay semantics."""
from datetime import timedelta, timezone
from uuid import UUID, uuid4
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged

from .common import VoyageFixture


@tagged('post_install', '-at_install')
class TestVoyageDailyReports(VoyageFixture, TransactionCase):
    def _report_payload(self, voyage, **overrides):
        values = {
            'reported_at': fields.Datetime.to_string(voyage.actual_start or fields.Datetime.now()),
            'issued_at': fields.Datetime.to_string(voyage.actual_start or fields.Datetime.now()),
            'report_type': 'noon', 'position_reported': True, 'latitude': 12.5, 'longitude': 42.25,
            'sailing_hours': 1, 'distance_nm': 10, 'fuel_consumed_tonnes': 1,
            'average_speed': 10, 'running_hours': 1, 'remaining_on_board_tonnes': 25,
            'weather': 'Synthetic clear weather', 'equipment_status': 'Synthetic normal operation',
            'updated_eta': fields.Datetime.to_string(voyage.planned_end),
            'remarks': 'Synthetic SP05 vessel report',
        }
        values.update(overrides)
        return values

    def _ingest(self, voyage, payload=None, message_uuid=None, user=None):
        model = self._as(self.env['mg.voyage.noon.report'], user)
        identifier = model.ingest(voyage.id, message_uuid or str(uuid4()),
            payload or self._report_payload(voyage))
        self.assertIs(type(identifier), int)
        return model.browse(identifier)

    def test_uuid_replay_returns_one_filed_report_without_revising_approved_voyage(self):
        voyage = self._start(self._voyage())
        request = voyage.approval_request_id
        approval = (voyage.approval_snapshot_hash, request.id, request.snapshot_hash,
            request.decision_ids.ids, voyage.approval_content_revision)
        message_uuid = str(uuid4())
        payload = self._report_payload(voyage)
        first = self._ingest(voyage, payload, message_uuid)
        second = self._ingest(voyage, dict(reversed(list(payload.items()))), message_uuid.upper())
        self.assertEqual(first, second)
        self.assertEqual(first.state, 'filed')
        self.assertEqual(str(UUID(first.source_uuid)), message_uuid)
        self.assertRegex(first.payload_digest, r'^[0-9a-f]{64}$')
        self.assertEqual(self._as(self.env['mg.voyage.noon.report']).search_count([
            ('company_id', '=', self.company.id), ('source_uuid', '=', message_uuid)]), 1)
        self.assertEqual((voyage.approval_snapshot_hash, request.id, request.snapshot_hash,
            request.decision_ids.ids, voyage.approval_content_revision), approval)
        self.assertTrue(voyage.approval_valid)
        self.assertEqual(voyage.state, 'in_progress')

    def test_duplicate_uuid_cannot_change_payload_or_rebind_to_another_voyage(self):
        voyage = self._start(self._voyage())
        message_uuid = str(uuid4())
        payload = self._report_payload(voyage)
        report = self._ingest(voyage, payload, message_uuid)
        digest = report.payload_digest
        with self.assertRaises(UserError), self.cr.savepoint():
            self._ingest(voyage, dict(payload, remarks='Different retransmitted facts'), message_uuid)
        other = self._voyage(vessel_id=self.vessel_b.id)
        with self.assertRaises(UserError), self.cr.savepoint():
            self._ingest(other, payload, message_uuid)
        self.assertEqual(report.payload_digest, digest)
        self.assertEqual(report.remarks, payload['remarks'])
        self.assertEqual(report.voyage_id, voyage)

    def test_distinct_report_types_can_share_the_same_event_clock(self):
        voyage = self._start(self._voyage())
        payload = self._report_payload(voyage)
        noon = self._ingest(voyage, payload)
        bunker = self._ingest(voyage, dict(payload, report_type='bunker'))
        self.assertNotEqual(noon, bunker)
        self.assertEqual(noon.reported_at, bunker.reported_at)
        self.assertEqual(noon.report_type, 'noon')
        self.assertEqual(bunker.report_type, 'bunker')
        self.assertEqual(noon.state, 'filed')
        self.assertEqual(bunker.state, 'filed')

    def test_source_issue_registration_and_receipt_clocks_preserve_delayed_events(self):
        now = fields.Datetime.now()
        voyage = self._voyage()
        with patch.object(fields.Datetime, 'now', return_value=now - timedelta(hours=2)):
            self._start(voyage)
        event_at = now - timedelta(hours=1)
        issued_at = now - timedelta(minutes=30)
        before = fields.Datetime.now()
        report = self._ingest(voyage, self._report_payload(voyage,
            reported_at=fields.Datetime.to_string(event_at),
            issued_at=fields.Datetime.to_string(issued_at)))
        after = fields.Datetime.now()
        self.assertEqual(report.reported_at, event_at)
        self.assertEqual(report.issued_at, issued_at)
        self.assertGreaterEqual(report.received_at, before)
        self.assertLessEqual(report.received_at, after)
        self.assertEqual(report.recorded_at, report.create_date)
        self.assertGreater(report.received_at, report.issued_at)
        self.assertGreater(report.issued_at, report.reported_at)

    def test_filed_facts_are_immutable_and_correction_retains_original_evidence(self):
        voyage = self._start(self._voyage())
        original = self._ingest(voyage)
        original_values = original.read(['reported_at', 'remarks', 'payload_digest',
            'source_uuid', 'received_at', 'revision_number'])[0]
        for values in ({'remarks': 'Retrospectively replaced facts'}, {'reported_at': fields.Datetime.now()},
                       {'remaining_on_board_tonnes': 999}, {'state': 'draft'}):
            with self.subTest(values=values), self.assertRaises(UserError):
                original.write(values)
        with self.assertRaises(UserError):
            original.unlink()
        action = original.action_create_correction('Correct the recorded distance')
        self.assertEqual(action['res_model'], 'mg.voyage.noon.report')
        revised = self._as(self.env['mg.voyage.noon.report']).browse(action['res_id'])
        self.assertEqual(revised.state, 'draft')
        self.assertEqual(revised.previous_report_id, original)
        self.assertEqual(revised.revision_number, 2)
        self.assertEqual(revised.correction_reason, 'Correct the recorded distance')
        revised.write({'distance_nm': 11, 'remarks': 'Revised distance from verified log'})
        revised.action_file()
        self.assertEqual(revised.state, 'filed')
        self.assertNotEqual(revised.payload_digest, original.payload_digest)
        self.assertEqual(original.read(list(original_values.keys() - {'id'}))[0], original_values)
        with self.assertRaises(UserError), self.cr.savepoint():
            original.action_create_correction('A competing second correction')

    def test_clocks_identity_and_filing_authority_cannot_be_supplied_by_create_or_context(self):
        voyage = self._start(self._voyage())
        model = self._as(self.env['mg.voyage.noon.report'])
        business = dict(self._report_payload(voyage), voyage_id=voyage.id, company_id=self.company.id)
        for values in ({'state': 'filed'}, {'received_at': '1999-01-01 00:00:00'},
                       {'source_uuid': str(uuid4())}, {'payload_digest': '0' * 64},
                       {'revision_number': 7}, {'previous_report_id': 1}):
            with self.subTest(values=values), self.assertRaises(UserError), self.cr.savepoint():
                model.create(dict(business, **values))
        forged_uuid = str(uuid4())
        before = fields.Datetime.now()
        report = model.with_context(default_state='filed', default_source_uuid=forged_uuid,
            default_payload_digest='0' * 64, default_revision_number=7,
            default_received_at='1999-01-01 00:00:00').create(business)
        self.assertEqual(report.state, 'draft')
        self.assertEqual(report.revision_number, 1)
        self.assertFalse(report.previous_report_id)
        self.assertNotEqual(report.source_uuid, forged_uuid)
        self.assertGreaterEqual(report.received_at, before)
        with self.assertRaises(UserError):
            report.write({'received_at': '1999-01-01 00:00:00'})
        with self.assertRaises(UserError):
            report.write({'source_uuid': str(uuid4())})

    def test_filing_operational_reports_remains_available_after_financial_authority_expires(self):
        voyage = self._start(self._voyage())
        payload = self._report_payload(voyage, report_type='technical', remarks='Late technical status')
        after_expiry = voyage.approval_deadline + timedelta(seconds=1)
        with patch.object(fields.Datetime, 'now', return_value=after_expiry):
            with self.assertRaises(UserError):
                voyage._require_approved()
            report = self._ingest(voyage, payload)
            self.assertEqual(report.state, 'filed')
        self.assertEqual(voyage.state, 'in_progress')
        self.assertEqual(report.remarks, 'Late technical status')

    def test_locked_voyage_accepts_only_authenticated_identical_replay(self):
        voyage = self._start(self._voyage())
        payload = self._report_payload(voyage)
        message_uuid = str(uuid4())
        report = self._ingest(voyage, payload, message_uuid)
        voyage.action_complete()
        voyage.action_financial_review()
        self.assertEqual(voyage.state, 'financial_review')
        self.assertEqual(self._ingest(voyage, payload, message_uuid), report)
        with self.assertRaises(UserError), self.cr.savepoint():
            self._ingest(voyage, dict(payload, report_type='technical'), str(uuid4()))
        self.assertEqual(voyage.state, 'financial_review')
        self.assertEqual(report.state, 'filed')

    def test_replay_checks_source_access_before_disclosing_an_existing_identifier(self):
        hidden = self._start(self._voyage(vessel_id=self.vessel_b.id))
        payload = self._report_payload(hidden)
        message_uuid = str(uuid4())
        report = self._ingest(hidden, payload, message_uuid)
        with self.assertRaises(AccessError):
            self._ingest(hidden, payload, message_uuid, self.scoped)
        self.assertFalse(self._as(self.env['mg.voyage.noon.report'], self.scoped).search([
            ('id', '=', report.id)]))
        with self.assertRaises(AccessError):
            self._as(report, self.scoped).read(['remarks'])

    def test_nonfinite_operational_values_and_unknown_payload_fields_fail_without_new_reports(self):
        voyage = self._start(self._voyage())
        model = self._as(self.env['mg.voyage.noon.report'])
        before = model.search_count([('voyage_id', '=', voyage.id)])
        for name in ('latitude', 'longitude', 'distance_nm', 'fuel_consumed_tonnes',
                     'average_speed', 'running_hours', 'remaining_on_board_tonnes'):
            for value in (float('nan'), float('inf'), -float('inf')):
                with self.subTest(field=name, value=value), self.assertRaises(UserError), self.cr.savepoint():
                    self._ingest(voyage, self._report_payload(voyage, **{name: value}))
        for values in ({'company_id': self.foreign_company.id}, {'state': 'filed'},
                       {'received_at': '1999-01-01 00:00:00'}, {'unexpected_field': 1}):
            with self.subTest(values=values), self.assertRaises(UserError), self.cr.savepoint():
                self._ingest(voyage, dict(self._report_payload(voyage), **values))
        for message_uuid, payload in ((str(uuid4()), {}), ('not-a-valid-uuid', self._report_payload(voyage))):
            with self.subTest(message_uuid=message_uuid, payload=payload), self.assertRaises(UserError), self.cr.savepoint():
                model.ingest(voyage.id, message_uuid, payload)
        self.assertEqual(model.search_count([('voyage_id', '=', voyage.id)]), before)

    def test_report_cannot_link_to_another_voyages_leg_or_port_call(self):
        voyage = self._start(self._voyage())
        other = self._voyage(vessel_id=self.vessel_b.id)
        other_port = self._port_call(other)
        for values in ({'leg_id': other.leg_ids.id}, {'port_call_id': other_port.id}):
            with self.subTest(values=values), self.assertRaises(UserError), self.cr.savepoint():
                self._ingest(voyage, self._report_payload(voyage, **values))

    def test_correction_requires_a_filed_source_and_a_documented_reason(self):
        voyage = self._start(self._voyage())
        draft = self._as(self.env['mg.voyage.noon.report']).create(dict(
            self._report_payload(voyage), voyage_id=voyage.id, company_id=self.company.id))
        with self.assertRaises(UserError):
            draft.action_create_correction('This source was never filed')
        draft.action_file()
        for reason in ('', '   '):
            with self.subTest(reason=reason), self.assertRaises(UserError), self.cr.savepoint():
                draft.action_create_correction(reason)

    def test_unknown_position_does_not_assert_zero_coordinates_and_correction_preserves_provenance(self):
        voyage = self._start(self._voyage())
        payload = self._report_payload(voyage)
        for name in ('position_reported', 'latitude', 'longitude'):
            payload.pop(name)
        original = self._ingest(voyage, payload)
        self.assertFalse(original.position_reported)
        self.assertEqual((original.latitude, original.longitude), (0.0, 0.0))
        self.assertFalse(original._report_business_payload()['position_reported'])
        action = original.action_create_correction('Position verified against the vessel log')
        correction = original.browse(action['res_id'])
        self.assertFalse(correction.position_reported)
        correction.write({'position_reported': True, 'latitude': 0.0, 'longitude': 0.0})
        correction.action_file()
        self.assertTrue(correction.position_reported)
        self.assertEqual((correction.latitude, correction.longitude), (0.0, 0.0))
        self.assertFalse(original.position_reported)
        self.assertEqual(correction.previous_report_id, original)

    def test_explicit_observed_zero_coordinates_are_a_valid_reported_position(self):
        voyage = self._start(self._voyage())
        report = self._ingest(voyage, self._report_payload(voyage,
            position_reported=True, latitude=0.0, longitude=0.0))
        self.assertEqual(report.state, 'filed')
        self.assertTrue(report.position_reported)
        self.assertEqual((report.latitude, report.longitude), (0.0, 0.0))

    def test_position_presence_requires_boolean_and_observed_coordinates_require_a_valid_pair(self):
        voyage = self._start(self._voyage())
        model = self._as(self.env['mg.voyage.noon.report'])
        before = model.search_count([('voyage_id', '=', voyage.id)])
        for value in (None, 0, 1, 'false', 'true', [], {}):
            with self.subTest(value=value), self.assertRaises(UserError), self.cr.savepoint():
                self._ingest(voyage, self._report_payload(voyage, position_reported=value))
        for values in ({'latitude': 90.01}, {'longitude': -180.01},
                       {'latitude': None}, {'longitude': False}):
            with self.subTest(values=values), self.assertRaises(UserError), self.cr.savepoint():
                self._ingest(voyage, self._report_payload(voyage, **values))
        incomplete = self._report_payload(voyage)
        incomplete.pop('longitude')
        with self.assertRaises(UserError), self.cr.savepoint():
            self._ingest(voyage, incomplete)
        self.assertEqual(model.search_count([('voyage_id', '=', voyage.id)]), before)

    def test_future_actual_events_cannot_be_received_or_written_over_known_receipt(self):
        voyage = self._start(self._voyage())
        model = self._as(self.env['mg.voyage.noon.report'])
        before = model.search_count([('voyage_id', '=', voyage.id)])
        future = fields.Datetime.now() + timedelta(days=1)
        with self.assertRaisesRegex(UserError, 'event time'), self.cr.savepoint():
            self._ingest(voyage, self._report_payload(voyage,
                reported_at=fields.Datetime.to_string(future)))
        self.assertEqual(model.search_count([('voyage_id', '=', voyage.id)]), before)
        report = model.create(dict(self._report_payload(voyage), voyage_id=voyage.id))
        original_event = report.reported_at
        original_receipt = report.received_at
        with self.assertRaisesRegex(UserError, 'event time'), self.cr.savepoint():
            report.write({'reported_at': original_receipt + timedelta(seconds=1)})
        self.assertEqual(report.reported_at, original_event)
        self.assertEqual(report.received_at, original_receipt)
        report.action_file()
        self.assertEqual(report.state, 'filed')

    def test_timezone_aware_report_clocks_normalize_to_utc_before_receipt_validation(self):
        voyage = self._start(self._voyage())
        event_at = fields.Datetime.now() - timedelta(hours=1)
        source_zone = timezone(timedelta(hours=3))
        event_source = event_at.replace(tzinfo=timezone.utc).astimezone(source_zone).isoformat()
        issue_source = (event_at + timedelta(minutes=30)).replace(tzinfo=timezone.utc).astimezone(source_zone).isoformat()
        report = self._ingest(voyage, self._report_payload(voyage,
            reported_at=event_source, issued_at=issue_source))
        self.assertEqual(report.reported_at, event_at)
        self.assertEqual(report.issued_at, event_at + timedelta(minutes=30))
        self.assertLess(report.reported_at, report.received_at)
        self.assertEqual(report.state, 'filed')

    def test_unfiled_report_documents_lock_at_financial_handover(self):
        import base64
        voyage = self._start(self._voyage())
        report = self._as(self.env['mg.voyage.noon.report']).create(dict(
            self._report_payload(voyage), voyage_id=voyage.id))
        files = self._as(self.env['ir.attachment'])
        values = {'name': 'Draft operational evidence.txt',
            'res_model': report._name, 'res_id': report.id,
            'company_id': self.company.id,
            'datas': base64.b64encode(b'Actual draft evidence')}
        attachment = files.create(values)
        self.assertIn(attachment, report.attachment_ids)
        voyage.action_complete()
        voyage.action_financial_review()
        for action in (lambda: attachment.write({'datas': base64.b64encode(b'Late replacement')}),
                       lambda: attachment.unlink(), lambda: files.create(values)):
            with self.assertRaises(AccessError), self.cr.savepoint():
                action()
        self.assertEqual(attachment.raw, b'Actual draft evidence')
