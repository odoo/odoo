"""Whole-contract scope, approval bridges and real native RPC/content boundaries."""
import base64
import json

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.tools import mute_logger

from .common import AgreementFixture


@tagged('post_install', '-at_install')
class TestAgreementSecurity(AgreementFixture, TransactionCase):
    def test_existing_amendment_wizard_loses_access_when_vessel_scope_is_revoked(self):
        shared = self._activate(self._agreement(vessels=self.a | self.b))
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set((self.a | self.b).ids)]})
        wizard = self._as(self.env['mg.vessel.agreement.amendment'], self.scoped).create({
            'agreement_id': shared.id, 'effective_from': self.start,
            'effective_until': self.end, 'reason': 'Draft awaiting independent review'})
        self.assertEqual(wizard.read(['agreement_id'])[0]['agreement_id'][0], shared.id)
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set(self.a.ids)]})
        with self.assertRaises(AccessError):
            wizard.read(['agreement_id', 'reason'])
        with self.assertRaises(AccessError):
            wizard.action_create()

    def test_agreement_evidence_rejects_external_urls_and_keeps_uploaded_bytes(self):
        agreement = self._agreement()
        attachments = self._as(self.env['ir.attachment'])
        with self.assertRaises(ValidationError):
            attachments.create({'name': 'Unfrozen external document', 'type': 'url',
                'url': 'https://example.invalid/contract.pdf',
                'res_model': agreement._name, 'res_id': agreement.id})
        external = attachments.create({'name': 'Ordinary unrelated URL', 'type': 'url',
            'url': 'https://example.invalid/ordinary-reference'})
        with self.assertRaises(ValidationError):
            external.write({'res_model': agreement._name, 'res_id': agreement.id})
        self.assertNotEqual(external.res_model, agreement._name)
        uploaded = attachments.create({'name': 'Uploaded contract.pdf',
            'res_model': agreement._name, 'res_id': agreement.id,
            'datas': base64.b64encode(b'SP03 locally stored agreement file')})
        with self.assertRaises(ValidationError):
            uploaded.write({'type': 'url', 'url': 'https://example.invalid/replacement.pdf'})
        agreement.action_submit()
        self.assertTrue(uploaded.mg_agreement_evidence_frozen)
        evidence = agreement.approval_snapshot['agreement_evidence']
        self.assertEqual([item['id'] for item in evidence], uploaded.ids)
        self.assertEqual(evidence[0]['checksum'], uploaded.checksum)
        self.assertEqual(base64.b64decode(uploaded.datas), b'SP03 locally stored agreement file')

    def test_multi_vessel_contract_cannot_leak_through_partial_assignment(self):
        shared = self._agreement(vessels=self.a | self.b)
        restricted = self._as(shared, self.scoped)
        self.assertFalse(self._as(self.env['mg.vessel.agreement'], self.scoped).search([
            ('id', '=', shared.id)]))
        with self.assertRaises(AccessError):
            restricted.read(['reference', 'party_ids', 'responsibility_ids'])
        for child in shared.party_ids:
            with self.assertRaises(AccessError):
                self._as(child, self.scoped).read(['partner_id'])
        with self.assertRaises(AccessError):
            self._as(shared.responsibility_ids.filtered(lambda row: row.vessel_id == self.a),
                self.scoped).read(['payer_id'])
        own = self._agreement(user=self.scoped)
        self.assertEqual(self._as(own, self.scoped).read(['reference'])[0]['reference'], own.reference)

    def test_archiving_an_excluded_vessel_does_not_widen_contract_scope(self):
        shared = self._agreement(vessels=self.a | self.b)
        self.b.write({'active': False})
        with self.assertRaises(AccessError):
            self._as(shared, self.scoped).read(['reference'])
        self.assertFalse(self._as(self.env['mg.vessel.agreement'], self.scoped).search([
            ('id', '=', shared.id)]))

    def test_approval_request_and_decisions_follow_whole_contract_scope(self):
        shared = self._approve(self._agreement(vessels=self.a | self.b))
        request = shared.approval_request_id
        self.assertEqual(request.mg_vessel_agreement_id, shared)
        self.assertFalse(request.source_vessel_id)
        self.assertTrue(request.decision_ids)
        for record in (request, request.decision_ids):
            with self.assertRaises(AccessError):
                self._as(record, self.scoped).read(['id'])
            self.assertFalse(self._as(record.browse(), self.scoped).search([('id', 'in', record.ids)]))

    def test_scope_revocation_and_explicit_fleet_override_change_contract_access(self):
        shared = self._agreement(vessels=self.a | self.b)
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set((self.a | self.b).ids)]})
        self.assertEqual(self._as(shared, self.scoped).read(['id'])[0]['id'], shared.id)
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set(self.a.ids)]})
        with self.assertRaises(AccessError):
            self._as(shared, self.scoped).read(['id'])
        self.scoped.write({'group_ids': [Command.link(
            self.env.ref('mg_maritime_security.group_fleet_wide').id)]})
        self.assertEqual(self._as(shared, self.scoped).read(['id'])[0]['id'], shared.id)

    def test_target_vessel_and_parent_rebinding_cannot_bypass_scope(self):
        own = self._agreement(user=self.scoped)
        other = self._agreement(vessels=self.b)
        with self.assertRaises(AccessError):
            self._as(own, self.scoped).write({'vessel_ids': [Command.set((self.a | self.b).ids)]})
        with self.assertRaises(UserError):
            self._as(own.party_ids, self.scoped).write({'vessel_id': self.b.id})
        with self.assertRaises(UserError):
            self._as(own.responsibility_ids, self.scoped).write({'agreement_id': other.id})
        self.assertEqual(own.vessel_ids, self.a)

    def test_hidden_matching_contract_never_causes_automatic_visible_rule_selection(self):
        visible = self._activate(self._agreement())
        hidden = self._activate(self._agreement(vessels=self.a | self.b))
        with self.assertRaises(UserError):
            self._resolve(user=self.scoped)
        self.assertEqual(self._resolve(visible, user=self.scoped)['agreement_id'], visible.id)
        with self.assertRaises(AccessError):
            self._resolve(hidden, user=self.scoped)

    def test_evidence_is_private_source_authorized_and_immutable_after_submission(self):
        agreement = self._agreement(vessels=self.a | self.b)
        attachment = self._as(self.env['ir.attachment']).create({
            'name': 'SP03 private contract evidence.txt', 'company_id': self.company.id,
            'res_model': agreement._name, 'res_id': agreement.id,
            'datas': base64.b64encode(b'SP03 contract evidence bytes')})
        for values in ({'public': True}, {'access_token': 'SP03-disallowed-public-token'},
                       {'res_model': 'res.partner', 'res_id': self.customer.id}):
            with self.assertRaises(AccessError):
                attachment.write(values)
        with self.assertRaises(AccessError):
            self._as(attachment, self.scoped).read(['datas'])
        with self.assertRaises(AccessError):
            self._as(self.env['ir.binary'], self.scoped)._find_record(
                res_model='ir.attachment', res_id=attachment.id, field='raw')
        agreement.action_submit()
        with self.assertRaises(AccessError):
            attachment.write({'datas': base64.b64encode(b'SP03 altered evidence')})
        with self.assertRaises(AccessError):
            attachment.unlink()
        self.assertEqual(base64.b64decode(attachment.datas), b'SP03 contract evidence bytes')
        agreement.action_revise_draft()
        self.assertEqual(agreement.state, 'draft')
        with self.assertRaises(AccessError):
            attachment.write({'datas': base64.b64encode(b'SP03 retrospective replacement')})
        replacement = self._as(self.env['ir.attachment']).create({
            'name': 'SP03 new revision evidence.txt', 'company_id': self.company.id,
            'res_model': agreement._name, 'res_id': agreement.id,
            'datas': base64.b64encode(b'SP03 explicitly new evidence')})
        self.assertNotEqual(replacement.id, attachment.id)


@tagged('post_install', '-at_install')
class TestAgreementHTTP(AgreementFixture, HttpCase):
    def _rpc(self, method, args):
        with mute_logger('odoo.http'):
            response = self.url_open('/web/dataset/call_kw',
                headers={'Content-Type': 'application/json'},
                data=json.dumps({'jsonrpc': '2.0', 'method': 'call', 'params': {
                    'model': 'mg.vessel.agreement', 'method': method, 'args': args,
                    'kwargs': {'context': {'allowed_company_ids': self.company.ids,
                                           'mg_skip_approval': True}},
                }}))
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_real_rpc_cannot_forge_state_version_or_call_private_amendment(self):
        agreement = self._agreement()
        self.authenticate(self.maker.login, self.maker.login)
        for method, args in (
            ('write', [agreement.ids, {'state': 'active'}]),
            ('write', [agreement.ids, {'version_number': 99}]),
            ('_create_amendment', [agreement.ids, '2027-01-01', False, 'Forged RPC']),
        ):
            self.assertIn('error', self._rpc(method, args))
        agreement.invalidate_recordset()
        self.assertEqual(agreement.state, 'draft')
        self.assertEqual(agreement.version_number, 1)

    def test_native_http_download_denies_partially_assigned_contract(self):
        agreement = self._agreement(vessels=self.a | self.b)
        attachment = self.env['ir.attachment'].create({
            'name': 'SP03 HTTP protected contract.txt', 'company_id': self.company.id,
            'res_model': agreement._name, 'res_id': agreement.id,
            'datas': base64.b64encode(b'SP03 HTTP protected bytes')})
        self.authenticate(self.scoped.login, self.scoped.login)
        response = self.url_open('/web/content/%s?download=true' % attachment.id)
        self.assertIn(response.status_code, (403, 404))
        self.assertNotIn(b'SP03 HTTP protected bytes', response.content)
