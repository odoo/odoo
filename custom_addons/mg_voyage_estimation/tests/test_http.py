"""Authenticated JSON-2 and web import boundaries for estimate authority."""
import json
from datetime import timedelta

from odoo import fields
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from .common import EstimateFixture


@tagged('post_install', '-at_install')
class TestVoyageEstimationHTTP(EstimateFixture, AccountTestInvoicingCommon, HttpCase):
    def test_json2_cannot_forge_approval_price_capture_or_cost_authority(self):
        estimate = self._estimate()
        key = self.env['res.users.apikeys'].with_user(self.maker)._generate(
            'rpc', 'Disposable SP04 estimate API test',
            fields.Datetime.now() + timedelta(hours=1))
        headers = {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key,
            'X-Odoo-Database': self.env.cr.dbname}
        context = {'allowed_company_ids': self.company.ids,
            'mg_skip_approval': True, 'mg_estimate_internal': True}
        with mute_logger('odoo.http'):
            read = self.url_open('/json/2/mg.voyage.estimate/read', headers=headers,
                data=json.dumps({'ids': estimate.ids,
                    'fields': ['state', 'operating_result', 'amount'], 'context': context}))
            self.assertEqual(read.status_code, 200, read.text)
            self.assertEqual(read.json()[0]['state'], 'draft')
            self.assertEqual(read.json()[0]['operating_result'], 30000)
            for model, record, values in (
                ('mg.voyage.estimate', estimate, {'state': 'approved'}),
                ('mg.voyage.estimate', estimate, {'approval_valid': True}),
                ('mg.voyage.estimate', estimate, {'amount': 1}),
                ('mg.voyage.estimate', estimate, {'actual_result': 999999}),
                ('mg.voyage.estimate', estimate, {'estimate_kind': 'forecast'}),
                ('mg.voyage.estimate.line', estimate.line_ids[:1], {'fx_rate': 999}),
            ):
                response = self.url_open('/json/2/%s/write' % model, headers=headers,
                    data=json.dumps({'ids': record.ids, 'values': values, 'context': context}))
                self.assertEqual(response.status_code, 403, response.text)
        estimate.invalidate_recordset()
        self.assertEqual(estimate.state, 'draft')
        self.assertFalse(estimate.approval_valid)
        self.assertEqual(estimate.amount, 21000)

    def test_authenticated_import_cannot_manufacture_approved_estimate(self):
        estimate = self._estimate()
        self.env['ir.model.data'].create({
            'module': 'mms_sp04_fixture', 'name': 'import_estimate',
            'model': 'mg.voyage.estimate', 'res_id': estimate.id,
        })
        self.authenticate(self.maker.login, self.maker.login)
        with mute_logger('odoo.http'):
            response = self.url_open('/web/dataset/call_kw',
                headers={'Content-Type': 'application/json'},
                data=json.dumps({'jsonrpc': '2.0', 'method': 'call', 'params': {
                    'model': 'mg.voyage.estimate', 'method': 'load',
                    'args': [['id', 'state'], [['mms_sp04_fixture.import_estimate', 'approved']]],
                    'kwargs': {'context': {'allowed_company_ids': self.company.ids,
                        'mg_skip_approval': True, 'mg_estimate_internal': True}},
                }}))
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertNotIn('error', payload)
        self.assertTrue(any(message.get('type') == 'error'
            for message in payload['result']['messages']))
        estimate.invalidate_recordset()
        self.assertEqual(estimate.state, 'draft')
        self.assertFalse(estimate.approval_valid)
