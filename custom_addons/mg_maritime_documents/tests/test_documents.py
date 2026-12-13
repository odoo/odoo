"""Real native QWeb PDF issuance, immutable revisions and original-actor access."""
from hashlib import sha256

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, TransactionCase, tagged
from odoo.addons.mg_voyage_control.tests.common import VoyageFixture


@tagged('post_install', '-at_install')
class TestControlledDocuments(VoyageFixture, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('ar_001')
        group = cls.env.ref('mg_maritime_documents.group_document_manager')
        for user in (cls.maker, cls.approver, cls.manager, cls.scoped):
            user.write({'group_ids': [Command.link(group.id)]})
        cls.authority = cls.env['mg.maritime.document.type'].create({
            'name': 'SP07 synthetic manifest authority', 'code': 'SP07-MANIFEST',
            'company_id': cls.company.id, 'kind': 'manifest',
            'authority_reference': 'Synthetic test-only authority; no legal authority is seeded',
            'issuer_ids': [Command.set(cls.manager.ids)], 'effective_from': fields.Date.today()})
        cls.env['mg.approval.policy'].create({
            'name': 'SP07 explicit independent document approval', 'company_id': cls.company.id,
            'model_id': cls.env['ir.model']._get_id('mg.maritime.document'), 'minimum_amount': 0,
            'approver_ids': [Command.set(cls.approver.ids)], 'quorum': 1})

    def _document(self, shipment=False, **extra):
        voyage = self._voyage(with_cargo=shipment)
        values = {'type_id': self.authority.id, 'vessel_id': self.vessel.id, 'voyage_id': voyage.id,
            'title': 'Synthetic general cargo manifest', 'content': 'SP07 reviewed cargo statement\nCustomer-owned cargo: 100 tonnes.',
            'shipment_id': self.shipment.id if shipment else False}
        values.update(extra)
        return self._as(self.env['mg.maritime.document']).create(values)

    def _approved_document(self, **extra):
        record = self._document(**extra)
        record.action_submit()
        self._as(record, self.approver).action_approve()
        self.assertTrue(record.sealed)
        return record

    def _issued_document(self, **extra):
        record = self._approved_document(**extra)
        self._as(record, self.manager).action_issue()
        self.assertEqual(record.state, 'issued')
        return record

    def test_native_pdf_and_single_shipment_artifact(self):
        record = self._issued_document(shipment=True)
        self.assertTrue(record.artifact_id.raw.startswith(b'%PDF-'))
        self.assertEqual(record.artifact_sha256, sha256(record.artifact_id.raw).hexdigest())
        self.assertEqual(record.issued_by_id, self.manager)
        self.assertTrue(record.artifact_id.mg_controlled_frozen)
        projection = self._as(self.env['mg.shipment.document']).search([('controlled_document_id', '=', record.id)])
        self.assertEqual(len(projection), 1)
        self.assertEqual(projection.attachment_id, record.artifact_id)
        self.assertEqual(projection.shipment_id, self.shipment)
        self.assertIn('/web/content/%s' % record.artifact_id.id, record.action_download()['url'])

    def test_native_new_document_form_preserves_server_generated_fields(self):
        form = Form(self._as(self.env['mg.maritime.document']), view='mg_maritime_documents.document_form')
        form.vessel_id = self.vessel
        form.type_id = self.authority
        form.title = 'Native form reviewed shipping document'
        form.content = 'Actual native draft content entry'
        record = form.save()
        self.assertEqual(record.state, 'draft')
        self.assertEqual(record.company_id, self.company)
        self.assertTrue(record.name.startswith('MD/'))
        self.assertFalse(record.artifact_id)

    def test_issued_bytes_and_bindings_permanent(self):
        record = self._issued_document()
        for values in ({'raw': b'forged'}, {'name': 'forged.pdf'}, {'res_id': 0}, {'public': True},
                       {'mg_controlled_frozen': False}, {'create_uid': self.approver.id}):
            with self.assertRaises(AccessError), self.cr.savepoint():
                record.artifact_id.write(values)
        with self.assertRaises(AccessError):
            record.artifact_id.unlink()
        with self.assertRaises(UserError):
            record.write({'content': 'Rewritten approved content'})
        with self.assertRaises(AccessError):
            self._as(record, self.manager).action_issue()

    def test_revision_retains_predecessor_until_new_issue(self):
        previous = self._issued_document()
        original = previous.artifact_id.raw
        action = self._as(previous, self.manager).action_new_revision('Correct the reviewed cargo wording')
        successor = self._as(self.env['mg.maritime.document']).browse(action['res_id'])
        self.assertEqual(successor.previous_id, previous)
        self.assertEqual(successor.name, previous.name)
        self.assertEqual(successor.revision, 2)
        self.assertEqual(previous.state, 'issued')
        successor.write({'content': 'SP07 revised authorized cargo wording'})
        successor.action_submit()
        self._as(successor, self.approver).action_approve()
        # The successor maker cannot issue its own content, even though it is
        # the configured issuer. This type has only one issuer, so it fails
        # closed until a separately configured authority version is used.
        with self.assertRaises(AccessError):
            self._as(successor, self.manager).action_issue()
        self.assertEqual(previous.artifact_id.raw, original)
        with self.assertRaises(UserError):
            self._as(previous, self.manager).action_new_revision('Duplicate successor')

    def test_independent_successor_replaces_old_version(self):
        # Include a second actual issuer in explicit test-only configuration.
        self.authority.write({'issuer_ids': [Command.set((self.manager | self.approver).ids)]})
        previous = self._issued_document()
        original = previous.artifact_id.raw
        action = self._as(previous, self.manager).action_new_revision('Independently review revised wording')
        successor = self._as(self.env['mg.maritime.document'], self.manager).browse(action['res_id'])
        successor.write({'content': 'SP07 independent corrected version'})
        successor.action_submit()
        self._as(successor, self.approver).action_approve()
        self._as(successor, self.approver).action_issue()
        self.assertEqual(previous.state, 'replaced')
        self.assertEqual(successor.state, 'issued')
        self.assertEqual(previous.artifact_id.raw, original)
        self.assertNotEqual(previous.artifact_sha256, successor.artifact_sha256)

    def test_maker_and_unconfigured_issuer_denied(self):
        record = self._approved_document()
        for user in (self.maker, self.approver):
            with self.assertRaises(AccessError):
                self._as(record, user).action_issue()

    def test_beneficiary_related_issuer_denied(self):
        record = self._approved_document(partner_id=self.customer.id)
        self.manager.partner_id.parent_id = self.customer
        with self.assertRaises(AccessError):
            self._as(record, self.manager).action_issue()

    def test_public_issue_state_provenance_and_default_flags_denied(self):
        record = self._document()
        for values in ({'state': 'issued'}, {'rendering': True}, {'revision': 5},
                       {'issued_by_id': self.manager.id}, {'artifact_id': False}, {'create_uid': self.approver.id}, {'approval_voyage_id': False}):
            with self.assertRaises(AccessError):
                record.write(values)
        with self.assertRaises(AccessError):
            self._as(self.env['mg.maritime.document']).with_context(default_rendering=True).create({
                'type_id': self.authority.id, 'vessel_id': self.vessel.id, 'title': 'Forged issuance', 'content': 'No authority'})

    def test_policy_voyage_is_actual_document_source_and_revision_keeps_language(self):
        record = self._document(document_language='ar_001')
        policy = self.env['mg.approval.policy'].search([('company_id', '=', self.company.id),
            ('model_id', '=', self.env['ir.model']._get_id(record._name))])
        policy.write({'voyage_id': record.voyage_id.id})
        self.assertEqual(record.approval_voyage_id, record.voyage_id)
        record.action_submit()
        self._as(record, self.approver).action_approve()
        self._as(record, self.manager).action_issue()
        successor = self._as(self.env['mg.maritime.document']).browse(
            self._as(record, self.manager).action_new_revision('Retain original language')['res_id'])
        self.assertEqual(successor.document_language, 'ar_001')
        self.assertEqual(successor.approval_voyage_id, record.voyage_id)

    def test_direct_native_report_cannot_rerender_issued_document(self):
        record = self._issued_document()
        with self.assertRaises(AccessError):
            self._as(self.env['ir.actions.report'], self.manager)._render_qweb_html(
                'mg_maritime_documents.action_document_pdf', docids=record.ids)

    def test_authority_used_in_submission_is_versioned(self):
        record = self._document()
        record.action_submit()
        with self.assertRaises(UserError):
            self.authority.write({'authority_reference': 'Retroactively changed authority'})

    def test_cancellation_preserves_original_artifact(self):
        record = self._issued_document()
        original = record.artifact_id.raw
        self._as(record, self.manager).write({'cancellation_note': 'Synthetic issuer cancellation with retained original'})
        self._as(record, self.manager).action_cancel()
        self.assertEqual(record.state, 'cancelled')
        self.assertEqual(record.artifact_id.raw, original)
        self.assertEqual(record.cancelled_by_id, self.manager)
        with self.assertRaises(UserError):
            record.write({'cancellation_note': 'Rewrite original reason'})

    def test_scope_revocation_hides_source_projection_report_and_bytes(self):
        record = self._issued_document(shipment=True)
        self.assertEqual(self._as(record, self.scoped).artifact_id, record.artifact_id)
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set(self.vessel_b.ids)]})
        self.assertFalse(self._as(self.env['mg.maritime.document'], self.scoped).search([('id', '=', record.id)]))
        self.assertFalse(self._as(self.env['ir.attachment'], self.scoped).search([('id', '=', record.artifact_id.id)]))
        self.assertFalse(self._as(self.env['mg.shipment.document'], self.scoped).search([('controlled_document_id', '=', record.id)]))
        with self.assertRaises(AccessError):
            self._as(record, self.scoped).action_download()

    def test_unissued_document_rejects_uploaded_counterfeit_artifact(self):
        record = self._document()
        with self.assertRaises(AccessError):
            self._as(self.env['ir.attachment']).create({'name': 'Forged.pdf', 'raw': b'%PDF-forged',
                'res_model': record._name, 'res_id': record.id})
        file = self._as(self.env['ir.attachment']).create({'name': 'Unbound.pdf', 'raw': b'%PDF-not-issued'})
        with self.assertRaises(AccessError):
            file.write({'res_model': record._name, 'res_id': record.id})

    def test_arabic_pdf_keeps_approved_unicode_and_language(self):
        record = self._issued_document(title='بيان حمولة بحري', content='بضائع عامة مملوكة للعميل',
            document_language='ar_001')
        self.assertEqual(record.issue_payload['title'], 'بيان حمولة بحري')
        self.assertEqual(record.issue_payload['document_language'], 'ar_001')
        self.assertTrue(record.artifact_id.raw.startswith(b'%PDF-'))

    def test_captured_source_changes_invalidate_preissue_authority(self):
        record = self._approved_document()
        self.vessel.write({'name': 'SP07 renamed source vessel after approval'})
        with self.assertRaises(UserError):
            self._as(record, self.manager).action_issue()
        self.assertFalse(record.rendering)
        self.assertFalse(record.artifact_id)
