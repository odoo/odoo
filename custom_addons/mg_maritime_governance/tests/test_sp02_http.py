"""Exercise the actual authenticated web RPC boundary, including native import."""
import json
from datetime import timedelta

from odoo import fields
from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger

from .test_sp02_workflow import SP02Fixtures


@tagged('post_install', '-at_install')
class TestSP02HTTP(SP02Fixtures, HttpCase):
    def test_json2_bearer_api_enforces_workflow_and_private_boundary(self):
        voyage = self._voyage()
        key = self.env['res.users.apikeys'].with_user(self.maker)._generate(
            'rpc', 'Disposable SP02 JSON2 test', fields.Datetime.now() + timedelta(hours=1))
        headers = {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key,
            'X-Odoo-Database': self.env.cr.dbname}
        context = {'allowed_company_ids': self.company.ids, 'mg_skip_approval': True}
        with mute_logger('odoo.http'):
            read = self.url_open('/json/2/mg.voyage/read', headers=headers,
                data=json.dumps({'ids': voyage.ids, 'fields': ['state'], 'context': context}))
            self.assertEqual(read.status_code, 200, read.text)
            self.assertEqual(read.json()[0]['state'], 'draft')
            forged = self.url_open('/json/2/mg.voyage/write', headers=headers,
                data=json.dumps({'ids': voyage.ids, 'vals': {'state': 'approved'}, 'context': context}))
            self.assertEqual(forged.status_code, 403, forged.text)
            private = self.url_open('/json/2/mg.voyage/_transition', headers=headers,
                data=json.dumps({'ids': voyage.ids, 'new_state': 'approved', 'allowed_from': ['draft'], 'context': context}))
            self.assertEqual(private.status_code, 403, private.text)
            submit = self.url_open('/json/2/mg.voyage/action_submit', headers=headers,
                data=json.dumps({'ids': voyage.ids, 'context': context}))
            self.assertEqual(submit.status_code, 200, submit.text)
        voyage.invalidate_recordset()
        self.assertEqual(voyage.state, 'pending')
        self.assertTrue(voyage.approval_request_id)
        self.assertFalse(voyage.approval_valid)

    def _rpc(self, model, method, args=None, kwargs=None):
        with mute_logger('odoo.http'):
            response = self.url_open('/web/dataset/call_kw',
                headers={'Content-Type': 'application/json'},
                data=json.dumps({'jsonrpc': '2.0', 'method': 'call', 'params': {
                    'model': model, 'method': method, 'args': args or [],
                    'kwargs': kwargs or {},
                }}))
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_authenticated_rpc_cannot_write_state_or_call_private_transition(self):
        voyage = self._voyage()
        self.authenticate(self.maker.login, self.maker.login)
        for model, method, args in (
            ('mg.voyage', 'write', [[voyage.id], {'state': 'approved'}]),
            ('mg.voyage', '_transition', [[voyage.id], 'approved', ['draft']]),
            ('mg.voyage', 'write', [[voyage.id], {'approval_valid': True}]),
        ):
            result = self._rpc(model, method, args, {'context': {
                'allowed_company_ids': self.company.ids, 'mg_skip_approval': True}})
            self.assertIn('error', result)
        voyage.invalidate_recordset()
        self.assertEqual(voyage.state, 'draft')
        self.assertFalse(voyage.approval_valid)

    def test_rpc_cannot_append_request_or_decision_and_import_cannot_approve(self):
        voyage = self._voyage()
        self.env['ir.model.data'].create({'module': 'mms_sp02_fixture', 'name': 'rpc_voyage',
            'model': 'mg.voyage', 'res_id': voyage.id})
        voyage.action_submit()
        self.authenticate(self.maker.login, self.maker.login)
        for model, values in (
            ('mg.approval.request', {'company_id': self.company.id,
                'source_model': 'mg.voyage', 'source_id': voyage.id}),
            ('mg.approval.decision', {'request_id': voyage.approval_request_id.id,
                'principal_id': self.first.id, 'actor_id': self.maker.id}),
        ):
            result = self._rpc(model, 'create', [values], {'context': {
                'allowed_company_ids': self.company.ids, 'default_status': 'approved'}})
            self.assertIn('error', result)
        result = self._rpc('mg.voyage', 'load', [
            ['id', 'state'], [['mms_sp02_fixture.rpc_voyage', 'approved']]],
            {'context': {'allowed_company_ids': self.company.ids}})
        self.assertNotIn('error', result)
        self.assertTrue(result['result']['messages'])
        self.assertTrue(any(message.get('type') == 'error' for message in result['result']['messages']))
        voyage.invalidate_recordset()
        self.assertEqual(voyage.state, 'pending')
        self.assertFalse(voyage.approval_valid)

    def test_internal_user_without_operations_cannot_invoke_approval(self):
        voyage = self._voyage()
        voyage.action_submit()
        ordinary = new_test_user(self.env, login='sp02_http_unprivileged', groups='base.group_user',
            company_id=self.company.id)
        self.authenticate(ordinary.login, ordinary.login)
        result = self._rpc('mg.voyage', 'action_approve', [[voyage.id]],
            {'context': {'allowed_company_ids': self.company.ids}})
        self.assertIn('error', result)
        voyage.invalidate_recordset()
        self.assertEqual(voyage.state, 'pending')
        self.assertFalse(voyage.approval_valid)
