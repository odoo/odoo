"""Company and complete-source scope apply to native operational consumers."""
import base64
import json
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.tools import mute_logger

from .common import VoyageFixture


@tagged('post_install', '-at_install')
class TestVoyageControlSecurity(VoyageFixture, TransactionCase):
    def test_partial_fixture_scope_hides_voyage_children_and_approval_history(self):
        shared = self._fixture(self.vessel | self.vessel_b)
        voyage = self._voyage()
        call = self._port_call(voyage)
        report = self._as(self.env['mg.voyage.noon.report']).create({
            'voyage_id': voyage.id, 'reported_at': fields.Datetime.now(),
            'distance_nm': 15, 'sailing_hours': 1})
        event = self._as(self.env['mg.voyage.event']).create({
            'voyage_id': voyage.id, 'event_type': 'delay', 'name': 'SP05 hidden operational fact'})
        self._approve(voyage)
        request = voyage.approval_request_id
        self.assertEqual(request.mg_control_voyage_id, voyage)
        self.assertEqual(self._as(request, self.scoped).read(['id'])[0]['id'], request.id)
        self.assertTrue(self._as(request.decision_ids, self.scoped).read(['id']))
        voyage.action_replan()
        voyage.write({'fixture_id': shared.id})
        self.assertEqual(request.status, 'invalidated')
        for record in (voyage, voyage.leg_ids, voyage.cargo_ids, call, report,
                       event, request, request.decision_ids):
            with self.subTest(model=record._name):
                scoped = self._as(record, self.scoped)
                self.assertFalse(scoped.browse().search([('id', 'in', record.ids)]))
                with self.assertRaises(AccessError):
                    scoped.read(['id'])
        self.scoped.write({'group_ids': [Command.link(self.env.ref('sales_team.group_sale_manager').id)]})
        with self.assertRaises(AccessError):
            self._as(voyage, self.scoped).read(['id'])
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set((self.vessel | self.vessel_b).ids)]})
        self.assertEqual(self._as(voyage, self.scoped).read(['id'])[0]['id'], voyage.id)
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set(self.vessel.ids)]})
        self.vessel_b.write({'active': False})
        with self.assertRaises(AccessError):
            self._as(call, self.scoped).read(['id'])

    def test_hidden_commercial_voyage_still_reserves_the_visible_vessel(self):
        hidden = self._voyage(fixture_id=self._fixture(self.vessel | self.vessel_b).id)
        hidden.action_plan()
        # A separate source isolates the reservation check from whole-shipment
        # confidentiality when the general-cargo extension is installed.
        self.shipment = self.shipment.copy()
        visible = self._voyage(user=self.scoped)
        with self.assertRaises(UserError) as error, self.cr.savepoint():
            visible.action_plan()
        self.assertNotIn(hidden.name, str(error.exception))
        self.assertEqual(visible.state, 'draft')
        adjacent = self._voyage(user=self.scoped, planned_start=hidden.planned_end,
            planned_end=hidden.planned_end + timedelta(days=1))
        adjacent.action_plan()
        self.assertEqual(adjacent.state, 'planned')

    def test_destination_links_cannot_rebind_a_visible_operation_to_hidden_sources(self):
        hidden = self._voyage(vessel_id=self.vessel_b.id)
        self.shipment = self.shipment.copy()
        visible = self._voyage(user=self.scoped)
        call = self._port_call(visible)
        shared = self._fixture(self.vessel | self.vessel_b)
        for record, values in ((visible, {'fixture_id': shared.id}),
                               (call, {'voyage_id': hidden.id}),
                               (visible.leg_ids, {'voyage_id': hidden.id})):
            with self.subTest(model=record._name), self.assertRaises(UserError), self.cr.savepoint():
                self._as(record, self.scoped).write(values)
        self.assertFalse(visible.fixture_id)
        self.assertEqual(call.voyage_id, visible)

    def test_operational_evidence_attachment_uses_full_source_authority(self):
        voyage = self._voyage(fixture_id=self._fixture(self.vessel | self.vessel_b).id)
        call = self._port_call(voyage)
        attachment = self._as(self.env['ir.attachment']).create({
            'name': 'SP05 private port evidence.txt', 'company_id': self.company.id,
            'res_model': call._name, 'res_id': call.id,
            'datas': base64.b64encode(b'SP05 confidential operation evidence')})
        self.assertFalse(attachment.public)
        with self.assertRaises(AccessError):
            self._as(attachment, self.scoped).read(['datas'])
        with self.assertRaises(AccessError):
            attachment.write({'public': True})
        with self.assertRaises(AccessError):
            attachment.write({'access_token': 'SP05-not-an-authorized-share'})

    def test_readiness_evidence_cannot_be_supplied_or_rewritten_as_user_data(self):
        voyage = self._voyage()
        action = voyage.action_inspect_readiness()
        self.assertEqual(action['res_model'], 'mg.voyage.readiness')
        record = self._as(self.env['mg.voyage.readiness'].browse(action['res_id']))
        self.assertEqual(record.voyage_id, voyage)
        self.assertEqual(record.vessel_id, self.vessel)
        self.assertEqual(record.actor_id, self.maker)
        self.assertTrue(record.recorded_at)
        self.assertEqual(len(record.snapshot_hash), 64)
        for values in ({'snapshot': {'passed': True}}, {'voyage_id': self._voyage(vessel_id=self.vessel_b.id).id}):
            with self.assertRaises(AccessError):
                record.write(values)
        with self.assertRaises(AccessError):
            record.unlink()
        with self.assertRaises(AccessError):
            self._as(self.env['mg.voyage.readiness']).create({
                'voyage_id': voyage.id, 'company_id': self.company.id,
                'vessel_id': self.vessel.id, 'actor_id': self.maker.id,
                'recorded_at': fields.Datetime.now(), 'snapshot': {'passed': True}})

    def test_existing_operation_loses_access_when_parent_scope_is_revoked(self):
        voyage = self._voyage(user=self.scoped)
        call = self._port_call(voyage)
        report = self._as(self.env['mg.voyage.noon.report'], self.scoped).create({
            'voyage_id': voyage.id, 'reported_at': fields.Datetime.now()})
        self.scoped.write({'mg_allowed_vessel_ids': [Command.clear()]})
        for record, action in ((voyage, 'action_inspect_readiness'),
                               (call, 'action_arrive'), (report, 'action_file')):
            with self.subTest(model=record._name), self.assertRaises(AccessError):
                getattr(self._as(record, self.scoped), action)()


@tagged('post_install', '-at_install')
class TestVoyageControlHTTP(VoyageFixture, HttpCase):
    def _key_headers(self, user=None):
        actor = user or self.maker
        key = self.env['res.users.apikeys'].with_user(actor)._generate(
            'rpc', 'Disposable SP05 operations API test', fields.Datetime.now() + timedelta(hours=1))
        return {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key,
            'X-Odoo-Database': self.env.cr.dbname}

    def _json2(self, model, method, body, user=None):
        with mute_logger('odoo.http'):
            return self.url_open('/json/2/%s/%s' % (model, method),
                headers=self._key_headers(user), data=json.dumps(body))

    def test_json2_cannot_forge_voyage_execution_or_readiness_evidence(self):
        voyage = self._voyage()
        context = {'allowed_company_ids': self.company.ids,
            'mg_skip_approval': True, 'mg_operational_internal': True}
        read = self._json2('mg.voyage', 'read', {'ids': voyage.ids,
            'fields': ['name', 'state', 'actual_start'], 'context': context})
        self.assertEqual(read.status_code, 200, read.text)
        for values in ({'state': 'in_progress'}, {'actual_start': '2026-01-01 00:00:00'}):
            response = self._json2('mg.voyage', 'write',
                {'ids': voyage.ids, 'vals': values, 'context': context})
            self.assertEqual(response.status_code, 403, response.text)
        response = self._json2('mg.voyage.readiness', 'create', {
            'vals_list': [{'voyage_id': voyage.id, 'snapshot': {'passed': True},
                'company_id': self.company.id, 'vessel_id': self.vessel.id}], 'context': context})
        self.assertEqual(response.status_code, 403, response.text)
        voyage.invalidate_recordset()
        self.assertEqual(voyage.state, 'draft')
        self.assertFalse(voyage.actual_start)

    def test_json2_and_native_download_reject_hidden_linked_voyage(self):
        voyage = self._voyage(fixture_id=self._fixture(self.vessel | self.vessel_b).id)
        call = self._port_call(voyage)
        attachment = self._as(self.env['ir.attachment']).create({
            'name': 'SP05 protected HTTP port evidence.txt', 'company_id': self.company.id,
            'res_model': call._name, 'res_id': call.id,
            'datas': base64.b64encode(b'SP05 port operation confidential HTTP bytes')})
        for record in (voyage, voyage.leg_ids, voyage.cargo_ids, call):
            response = self._json2(record._name, 'read', {'ids': record.ids,
                'fields': ['id'], 'context': {'allowed_company_ids': self.company.ids}}, self.scoped)
            self.assertEqual(response.status_code, 403, response.text)
        self.authenticate(self.scoped.login, self.scoped.login)
        with mute_logger('odoo.http'):
            response = self.url_open('/web/content/%s?download=true' % attachment.id)
        self.assertIn(response.status_code, (403, 404))
        self.assertNotIn(b'SP05 port operation confidential HTTP bytes', response.content)

    def test_native_import_cannot_manufacture_executed_voyage(self):
        voyage = self._voyage()
        self.env['ir.model.data'].create({'module': 'sp05_test_fixture',
            'name': 'voyage_import', 'model': 'mg.voyage', 'res_id': voyage.id})
        self.authenticate(self.maker.login, self.maker.login)
        with mute_logger('odoo.http'):
            response = self.url_open('/web/dataset/call_kw',
                headers={'Content-Type': 'application/json'}, data=json.dumps({
                    'jsonrpc': '2.0', 'method': 'call', 'params': {
                        'model': 'mg.voyage', 'method': 'load',
                        'args': [['id', 'state'], [['sp05_test_fixture.voyage_import', 'in_progress']]],
                        'kwargs': {'context': {'allowed_company_ids': self.company.ids,
                            'mg_skip_approval': True}}}}))
        payload = response.json()
        self.assertNotIn('error', payload)
        self.assertTrue(any(message.get('type') == 'error' for message in payload['result']['messages']))
        voyage.invalidate_recordset()
        self.assertEqual(voyage.state, 'draft')
        self.assertFalse(voyage.actual_start)
