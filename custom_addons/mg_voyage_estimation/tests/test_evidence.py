"""Commercial study decisions retain the exact private document bytes reviewed."""
import base64
from hashlib import sha1

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from .common import EstimateFixture


@tagged('post_install', '-at_install')
class TestVoyageEstimateEvidence(EstimateFixture, AccountTestInvoicingCommon):
    def _upload(self, source, content=b'SP04 private study document', **values):
        data = {
            'name': 'SP04 commercial evidence.txt', 'company_id': self.company.id,
            'res_model': source._name, 'res_id': source.id,
            'datas': base64.b64encode(content),
        }
        data.update(values)
        return self._as(self.env['ir.attachment']).create(data)

    def test_submit_captures_header_and_assumption_document_bytes(self):
        estimate = self._estimate()
        sources = [estimate, estimate.line_ids[:1], estimate.fuel_ids]
        uploads = self.env['ir.attachment']
        expected = {}
        for number, source in enumerate(sources):
            content = ('SP04 approved input document %s' % number).encode()
            attachment = self._upload(source, content)
            uploads |= attachment
            expected[attachment.id] = {
                'id': attachment.id, 'checksum': sha1(content).hexdigest(),
                'type': 'binary', 'url': False, 'res_model': source._name, 'res_id': source.id,
            }
            self.assertFalse(attachment.public)
            self.assertFalse(attachment.access_token)
            self.assertFalse(attachment.mg_commercial_evidence_frozen)
        estimate.action_submit()
        request = estimate.approval_request_id
        self.assertEqual(request.snapshot['commercial_evidence'],
            [expected[key] for key in sorted(expected)])
        self.assertTrue(all(uploads.mapped('mg_commercial_evidence_frozen')))
        self._as(estimate, self.approver).action_approve()
        estimate._require_approved()
        self.assertEqual(estimate.state, 'approved')
        self.assertEqual(request.snapshot['commercial_evidence'],
            [expected[key] for key in sorted(expected)])
        self.assertEqual(estimate.total_expenses, 21000)
        self.assertEqual(estimate.fixture_id.sale_order_id.state, 'draft')

    def test_returning_pending_study_to_draft_keeps_submitted_documents_immutable(self):
        estimate = self._estimate()
        assumption = estimate.line_ids[:1]
        fuel = estimate.fuel_ids
        header = self._upload(estimate, b'Original header terms')
        line_evidence = self._upload(assumption, b'Original costing evidence')
        fuel_evidence = self._upload(fuel, b'Original bunker quotation')
        uploads = header | line_evidence | fuel_evidence
        estimate.action_submit()
        request = estimate.approval_request_id
        snapshot = request.snapshot
        snapshot_hash = request.snapshot_hash
        estimate.action_revise_draft()
        self.assertEqual(estimate.state, 'draft')
        self.assertNotEqual(request.status, 'pending')
        for attachment in uploads:
            with self.subTest(attachment=attachment.id):
                with self.assertRaises(AccessError):
                    attachment.write({'datas': base64.b64encode(b'Retrospective replacement')})
                with self.assertRaises(AccessError):
                    attachment.write({'name': 'Rewritten document description'})
                with self.assertRaises(AccessError):
                    attachment.unlink()
        for source in (assumption, fuel):
            with self.subTest(source=source._name), self.assertRaises(AccessError):
                source.unlink()
        # A draft can acquire a separately identified revision without altering
        # what the earlier approver reviewed or dropping historical source links.
        new_document = self._upload(estimate, b'Additional evidence for renewed review')
        estimate.action_submit()
        self.assertEqual(request.snapshot, snapshot)
        self.assertEqual(request.snapshot_hash, snapshot_hash)
        self.assertIn(new_document.id,
            [entry['id'] for entry in estimate.approval_request_id.snapshot['commercial_evidence']])
        self.assertTrue(assumption.exists())
        self.assertTrue(fuel.exists())
        self.assertEqual(header.raw, b'Original header terms')
        self.assertEqual(line_evidence.raw, b'Original costing evidence')
        self.assertEqual(fuel_evidence.raw, b'Original bunker quotation')

    def test_external_links_and_empty_uploads_cannot_be_approved_as_stored_evidence(self):
        estimate = self._estimate()
        for source in (estimate, estimate.line_ids[:1], estimate.fuel_ids):
            with self.subTest(source=source._name), self.assertRaises(ValidationError):
                self._upload(source, type='url', url='https://example.invalid/revisable-costs')
        empty = self._upload(estimate, b'')
        with self.assertRaises(ValidationError), self.cr.savepoint():
            estimate.action_submit()
        self.assertEqual(estimate.state, 'draft')
        self.assertFalse(estimate.approval_request_id)
        self.assertFalse(empty.mg_commercial_evidence_frozen)
        empty.write({'datas': base64.b64encode(b'Complete stored evidence')})
        estimate.action_submit()
        entry = estimate.approval_request_id.snapshot['commercial_evidence'][0]
        self.assertEqual(entry['checksum'], sha1(b'Complete stored evidence').hexdigest())
        self.assertEqual(empty.raw, b'Complete stored evidence')
        self.assertTrue(empty.mg_commercial_evidence_frozen)

    def test_context_or_public_writes_cannot_forge_or_remove_evidence_freeze(self):
        estimate = self._estimate()
        model = self._as(self.env['ir.attachment']).with_context(
            default_res_model=estimate._name, default_res_id=estimate.id,
            default_mg_commercial_evidence_frozen=True, mg_skip_approval=True)
        attachment = model.create({'name': 'SP04 context-bound evidence.txt',
            'datas': base64.b64encode(b'Initially editable evidence')})
        self.assertFalse(attachment.mg_commercial_evidence_frozen)
        attachment.write({'datas': base64.b64encode(b'Actually reviewed evidence')})
        with self.assertRaises(AccessError):
            self._upload(estimate, mg_commercial_evidence_frozen=True)
        with self.assertRaises(AccessError):
            attachment.write({'mg_commercial_evidence_frozen': True})
        estimate.action_submit()
        with self.assertRaises(AccessError):
            attachment.with_context(default_mg_commercial_evidence_frozen=False,
                mg_skip_approval=True).write({'mg_commercial_evidence_frozen': False})
        with self.assertRaises(AccessError):
            attachment.write({'public': True})
        with self.assertRaises(AccessError):
            attachment.write({'access_token': 'SP04 unapproved sharing token'})
        self.assertTrue(attachment.mg_commercial_evidence_frozen)
        self.assertEqual(attachment.raw, b'Actually reviewed evidence')

    def test_forecast_documents_do_not_rewrite_original_approved_evidence(self):
        original = self._estimate()
        original_document = self._upload(original, b'Original commercial estimate terms')
        self._approve_estimate(original)
        old_request = original.approval_request_id
        old_hash = old_request.snapshot_hash
        forecast = self._revision(original)
        self.assertFalse(forecast._mg_commercial_bound_evidence())
        forecast_document = self._upload(forecast, b'Revised forecast assumptions')
        forecast.action_submit()
        self.assertEqual([entry['id'] for entry in forecast.approval_request_id.snapshot['commercial_evidence']],
            forecast_document.ids)
        self.assertEqual([entry['id'] for entry in old_request.snapshot['commercial_evidence']],
            original_document.ids)
        self.assertEqual(old_request.snapshot_hash, old_hash)
        self.assertEqual(original_document.raw, b'Original commercial estimate terms')
        self.assertEqual(forecast_document.raw, b'Revised forecast assumptions')
        self.assertTrue(original_document.mg_commercial_evidence_frozen)
        self.assertTrue(forecast_document.mg_commercial_evidence_frozen)

    def test_child_documents_inherit_whole_fixture_scope_and_source_company(self):
        fixture = self._fixture(vessels=self.vessel | self.vessel_b)
        estimate = self._estimate(fixture=fixture)
        attachment = self._upload(estimate.line_ids[:1])
        with self.assertRaises(AccessError):
            self._as(attachment, self.scoped).read(['datas'])
        with self.assertRaises(ValidationError):
            self._upload(estimate.fuel_ids, company_id=self.foreign_company.id)
        self.assertEqual(attachment.company_id, estimate.company_id)
        self.assertFalse(attachment.public)
        self.assertFalse(attachment.access_token)
