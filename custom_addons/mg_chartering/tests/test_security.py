"""Whole-fixture scopes must also cover native Sales, CRM, RPC and files."""
import base64
import json
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger
from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from .common import CharterFixture


@tagged('post_install', '-at_install')
class TestCharterSecurity(CharterFixture, AccountTestInvoicingCommon):
    def test_partial_vessel_scope_hides_fixture_native_sales_lines_and_opportunity(self):
        lead = self._lead()
        quote = self._quote(lead=lead)
        shared = self._fixture(quote=quote, lead_id=lead.id, vessels=self.vessel | self.vessel_b)
        for record, field in ((shared, 'name'), (quote, 'amount_total'),
                              (quote.order_line, 'price_unit'), (lead, 'name')):
            with self.subTest(model=record._name):
                scoped = self._as(record, self.scoped)
                self.assertFalse(scoped.browse().search([('id', 'in', record.ids)]))
                with self.assertRaises(AccessError):
                    scoped.read([field])
        with self.assertRaises(AccessError):
            self._as(quote, self.scoped).action_confirm()
        with self.assertRaises(AccessError):
            self._as(shared, self.scoped).action_open_sale_order()

    def test_accumulated_native_sale_manager_role_does_not_widen_vessel_access(self):
        fixture = self._fixture(vessels=self.vessel | self.vessel_b)
        self.scoped.write({'group_ids': [Command.link(self.env.ref('sales_team.group_sale_manager').id)]})
        for record in (fixture, fixture.sale_order_id, fixture.sale_order_id.order_line):
            with self.assertRaises(AccessError):
                self._as(record, self.scoped).read(['id'])
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set((self.vessel | self.vessel_b).ids)]})
        self.assertEqual(self._as(fixture, self.scoped).read(['id'])[0]['id'], fixture.id)
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set(self.vessel.ids)]})
        with self.assertRaises(AccessError):
            self._as(fixture.sale_order_id, self.scoped).read(['id'])

    def test_archiving_hidden_vessel_never_makes_shared_fixture_visible(self):
        fixture = self._fixture(vessels=self.vessel | self.vessel_b)
        self.vessel_b.write({'active': False})
        for record in (fixture, fixture.sale_order_id, fixture.sale_order_id.order_line):
            with self.assertRaises(AccessError):
                self._as(record, self.scoped).read(['id'])

    def test_approval_evidence_and_decisions_preserve_entire_vessel_scope(self):
        fixture = self._approve_fixture(self._fixture(vessels=self.vessel | self.vessel_b))
        request = fixture.approval_request_id
        self.assertEqual(request.mg_charter_fixture_id, fixture)
        self.assertFalse(request.source_vessel_id)
        for record in (request, request.decision_ids):
            with self.assertRaises(AccessError):
                self._as(record, self.scoped).read(['id'])
            self.assertFalse(self._as(record.browse(), self.scoped).search([('id', 'in', record.ids)]))

    def test_visible_fixture_cannot_be_extended_or_rebound_to_hidden_vessel(self):
        fixture = self._fixture()
        with self.assertRaises(AccessError):
            self._as(fixture, self.scoped).write({
                'vessel_ids': [Command.set((self.vessel | self.vessel_b).ids)]})
        self.assertEqual(fixture.vessel_ids, self.vessel)
        shared = self._fixture(vessels=self.vessel | self.vessel_b)
        with self.assertRaises(AccessError):
            self._as(fixture, self.scoped).write({'agreement_id': shared.agreement_id.id})

    def test_company_boundary_applies_to_native_quote_and_contract_relations(self):
        fixture = self._fixture()
        self.assertFalse(self._as(self.env['mg.charter.fixture'], self.scoped).search([
            ('company_id', '=', self.foreign_company.id)]))
        self.maker.write({'company_ids': [Command.link(self.foreign_company.id)]})
        foreign_quote = self.env['sale.order'].with_company(self.foreign_company).create({
            'partner_id': self.partner.id, 'company_id': self.foreign_company.id,
            'user_id': self.maker.id})
        with self.assertRaises(AccessError):
            self._as(foreign_quote).read(['id'])
        with self.assertRaises(UserError), self.cr.savepoint():
            self._as(self.env['mg.charter.fixture']).with_context(
                allowed_company_ids=(self.company | self.foreign_company).ids).create({
                    'sale_order_id': foreign_quote.id, 'company_id': self.company.id,
                    'vessel_ids': [Command.set(self.vessel.ids)],
                    'laycan_from': self.laycan_from, 'laycan_to': self.laycan_to})
        self.assertEqual(fixture.company_id, self.company)

    def test_shared_fixture_document_remains_private_and_source_authorized(self):
        fixture = self._fixture(vessels=self.vessel | self.vessel_b)
        attachment = self._as(self.env['ir.attachment']).create({
            'name': 'SP04 fixture evidence.txt', 'company_id': self.company.id,
            'res_model': fixture._name, 'res_id': fixture.id,
            'datas': base64.b64encode(b'SP04 private commercial fixture')})
        with self.assertRaises(AccessError):
            self._as(attachment, self.scoped).read(['datas'])
        for values in ({'public': True}, {'access_token': 'sp04-unapproved-public-token'}):
            with self.assertRaises(AccessError):
                attachment.write(values)
        fixture.action_submit()
        with self.assertRaises(AccessError):
            attachment.write({'datas': base64.b64encode(b'Retrospective commercial terms')})
        with self.assertRaises(AccessError):
            attachment.unlink()

    def test_ordinary_native_crm_user_can_create_edit_and_move_unbound_opportunity(self):
        lead = self._lead(user=self.native_sales)
        lead.write({'name': 'Ordinary CRM opportunity revised', 'description': 'Native CRM remains available.'})
        self.native_sales.write({'company_ids': [Command.link(self.foreign_company.id)]})
        lead = lead.with_context(allowed_company_ids=(self.company | self.foreign_company).ids)
        lead.write({'company_id': self.foreign_company.id})
        self.assertEqual(lead.company_id, self.foreign_company)
        lead.write({'company_id': False})
        self.assertFalse(lead.company_id)
        self.assertEqual(lead.name, 'Ordinary CRM opportunity revised')
        with self.assertRaises(AccessError):
            lead.read(['mg_vessel_ids'])

    def test_crm_maritime_scope_rejects_hidden_vessels_and_embedded_asset_edits(self):
        lead = self._as(self.env['crm.lead'], self.scoped).create({
            'name': 'Scoped maritime inquiry', 'user_id': self.scoped.id,
            'mg_maritime_inquiry': True, 'mg_vessel_ids': [Command.set(self.vessel.ids)]})
        self.assertEqual(lead.company_id, self.company)
        for commands in ([Command.link(self.vessel_b.id)],
                         [Command.set((self.vessel | self.vessel_b).ids)]):
            with self.subTest(commands=commands), self.assertRaises(AccessError):
                lead.write({'mg_vessel_ids': commands})
        for commands in ([Command.update(self.vessel.id, {'name': 'Unapproved asset rewrite'})],
                         [Command.create({'name': 'Embedded asset', 'code': 'SP04-EMBEDDED'})]):
            with self.subTest(commands=commands), self.assertRaises(UserError):
                lead.write({'mg_vessel_ids': commands})
        self.assertEqual(lead.mg_vessel_ids, self.vessel)
        self.assertEqual(self.vessel.name, 'SP04 vessel A')

    def test_crm_maritime_legal_entity_cannot_be_removed_or_mixed_with_vessel_company(self):
        lead = self._as(self.env['crm.lead']).create({
            'name': 'Explicit legal entity maritime inquiry', 'user_id': self.maker.id,
            'mg_maritime_inquiry': True, 'mg_vessel_ids': [Command.set(self.vessel.ids)]})
        with self.assertRaises(UserError), self.cr.savepoint():
            lead.write({'company_id': False})
        with self.assertRaises(UserError), self.cr.savepoint():
            lead.write({'company_id': self.foreign_company.id})
        self.assertEqual(lead.company_id, self.company)

    def test_bound_crm_company_stays_fixed_while_routine_opportunity_work_remains_native(self):
        lead = self._lead()
        fixture = self._fixture(quote=self._quote(lead=lead))
        for company_id in (False, self.foreign_company.id):
            with self.subTest(company=company_id), self.assertRaises(UserError):
                lead.write({'company_id': company_id})
        lead.write({'name': 'Revised opportunity title', 'description': 'Commercial follow-up'})
        self.assertEqual(fixture.lead_id, lead)
        self.assertEqual(lead.fixture_count, 1)
        self.assertEqual(lead.company_id, self.company)

    def test_vessel_360_counts_and_drilldown_use_the_complete_fixture_scope(self):
        visible = self._fixture()
        hidden = self._fixture(vessels=self.vessel | self.vessel_b)
        manager_vessel = self._as(self.vessel, self.manager)
        self.assertEqual(manager_vessel.mg_fixture_count, 2)
        scoped_vessel = self._as(self.vessel, self.scoped)
        self.assertEqual(scoped_vessel.mg_fixture_count, 1)
        action = scoped_vessel.action_mg_charter_fixtures()
        sources = self._as(self.env['mg.charter.fixture'], self.scoped).search(action['domain'])
        self.assertEqual(sources, visible)
        self.assertNotIn(hidden, sources)
        with self.assertRaises(AccessError):
            self._as(self.vessel_b, self.scoped).action_mg_charter_fixtures()


@tagged('post_install', '-at_install')
class TestCharterHTTP(CharterFixture, AccountTestInvoicingCommon, HttpCase):
    def _rpc(self, model, method, args, context=None):
        with mute_logger('odoo.http'):
            response = self.url_open('/web/dataset/call_kw',
                headers={'Content-Type': 'application/json'},
                data=json.dumps({'jsonrpc': '2.0', 'method': 'call', 'params': {
                    'model': model, 'method': method, 'args': args,
                    'kwargs': {'context': dict({'allowed_company_ids': self.company.ids,
                        'mg_skip_approval': True, 'mg_charter_confirmation': True,
                        'mg_charter_internal': True}, **(context or {}))}}}))
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_real_rpc_blocks_workflow_bridge_and_native_confirmation_bypasses(self):
        fixture = self._fixture()
        self.authenticate(self.manager.login, self.manager.login)
        for model, method, args in (
            ('mg.charter.fixture', 'write', [fixture.ids, {'state': 'fixed'}]),
            ('mg.charter.fixture', 'write', [fixture.ids, {'approval_valid': True}]),
            ('sale.order', 'write', [fixture.sale_order_id.ids, {'state': 'sale'}]),
            ('sale.order', 'write', [fixture.sale_order_id.ids, {'mg_charter_fixture_id': False}]),
            ('sale.order', 'action_confirm', [fixture.sale_order_id.ids]),
            ('mg.charter.fixture', 'action_fix', [fixture.ids]),
            ('mg.charter.fixture', '_mg_mark_fixed', [fixture.ids]),
        ):
            with self.subTest(model=model, method=method):
                self.assertIn('error', self._rpc(model, method, args))
        fixture.invalidate_recordset()
        fixture.sale_order_id.invalidate_recordset()
        self.assertEqual(fixture.state, 'draft')
        self.assertEqual(fixture.sale_order_id.state, 'draft')

    def test_native_http_download_and_rpc_deny_partially_assigned_fixture(self):
        lead = self._lead()
        fixture = self._fixture(quote=self._quote(lead=lead), lead_id=lead.id,
            vessels=self.vessel | self.vessel_b)
        attachment = self._as(self.env['ir.attachment']).create({
            'name': 'SP04 HTTP fixture evidence.txt', 'company_id': self.company.id,
            'res_model': fixture._name, 'res_id': fixture.id,
            'datas': base64.b64encode(b'SP04 confidential fixture HTTP bytes')})
        self.authenticate(self.scoped.login, self.scoped.login)
        for record in (fixture, fixture.sale_order_id, fixture.sale_order_id.order_line, lead):
            with self.subTest(model=record._name):
                self.assertIn('error', self._rpc(record._name, 'read', [record.ids, ['id']]))
        with mute_logger('odoo.http'):
            response = self.url_open('/web/content/%s?download=true' % attachment.id)
        self.assertIn(response.status_code, (403, 404))
        self.assertNotIn(b'SP04 confidential fixture HTTP bytes', response.content)


    def test_native_json2_write_keeps_vals_signature_and_rejects_bound_forgery(self):
        ordinary = self._quote(user=self.native_sales)
        fixture = self._fixture()
        keys = {}
        for actor in (self.native_sales, self.manager):
            keys[actor.id] = self.env['res.users.apikeys'].with_user(actor)._generate(
                'rpc', 'Disposable SP04 native Sales API test',
                fields.Datetime.now() + timedelta(hours=1))
        context = {'allowed_company_ids': self.company.ids,
                   'mg_charter_internal': True, 'sale_write_from_compute': True}
        requests = (
            (self.native_sales, ordinary, {'note': 'Native JSON-2 vals contract'}, 200),
            (self.native_sales, ordinary.order_line, {'price_unit': 125}, 200),
            (self.manager, fixture.sale_order_id, {'state': 'sale'}, 403),
            (self.manager, fixture.sale_order_id, {'amount_total': 1}, 403),
            (self.manager, fixture.sale_order_id.order_line, {'qty_invoiced': 0}, 403),
        )
        for actor, record, values, expected_status in requests:
            with self.subTest(model=record._name, field=next(iter(values))), mute_logger('odoo.http'):
                response = self.url_open('/json/2/%s/write' % record._name,
                    headers={'Content-Type': 'application/json',
                             'Authorization': 'Bearer ' + keys[actor.id],
                             'X-Odoo-Database': self.env.cr.dbname},
                    data=json.dumps({'ids': record.ids, 'vals': values, 'context': context}))
                self.assertEqual(response.status_code, expected_status, response.text)
        ordinary.invalidate_recordset()
        ordinary.order_line.invalidate_recordset()
        self.assertIn('Native JSON-2 vals contract', ordinary.note)
        self.assertEqual(ordinary.order_line.price_unit, 125)
        fixture.invalidate_recordset()
        self.assertEqual(fixture.state, 'draft')
        self.assertEqual(fixture.sale_order_id.state, 'draft')

    def test_native_json2_crm_and_attachment_vals_keep_native_writes_and_evidence_guards(self):
        ordinary = self._lead(user=self.native_sales)
        ordinary_file = self._as(self.env['ir.attachment'], self.native_sales).create({
            'name': 'Ordinary native CRM document.txt', 'res_model': ordinary._name,
            'res_id': ordinary.id, 'datas': base64.b64encode(b'Native CRM attachment')})
        shared_lead = self._lead()
        fixture = self._fixture(quote=self._quote(lead=shared_lead),
            vessels=self.vessel | self.vessel_b)
        evidence = self._as(self.env['ir.attachment']).create({
            'name': 'Submitted fixture document.txt', 'company_id': self.company.id,
            'res_model': fixture._name, 'res_id': fixture.id,
            'datas': base64.b64encode(b'Immutable commercial evidence')})
        fixture.action_submit()
        keys = {}
        for actor in (self.native_sales, self.manager, self.scoped):
            keys[actor.id] = self.env['res.users.apikeys'].with_user(actor)._generate(
                'rpc', 'Disposable SP04 native CRM and attachment API test',
                fields.Datetime.now() + timedelta(hours=1))
        requests = (
            (self.native_sales, ordinary, {'name': 'Native CRM vals revision'}, 200),
            (self.native_sales, ordinary_file, {'name': 'Native attachment vals revision.txt'}, 200),
            (self.manager, evidence, {'datas': base64.b64encode(b'Rewritten evidence').decode()}, 403),
            (self.manager, evidence, {'public': True}, 403),
            (self.manager, evidence, {'mg_commercial_evidence_frozen': False}, 403),
            (self.manager, shared_lead, {'mg_charter_fixture_ids': [Command.link(fixture.id)]}, 403),
            (self.scoped, shared_lead, {'description': 'Unauthorized shared-source edit'}, 403),
            (self.scoped, evidence, {'name': 'Unauthorized evidence edit.txt'}, 403),
        )
        for actor, record, values, expected_status in requests:
            with self.subTest(model=record._name, field=next(iter(values))), mute_logger('odoo.http'):
                response = self.url_open('/json/2/%s/write' % record._name,
                    headers={'Content-Type': 'application/json',
                             'Authorization': 'Bearer ' + keys[actor.id],
                             'X-Odoo-Database': self.env.cr.dbname},
                    data=json.dumps({'ids': record.ids, 'vals': values,
                        'context': {'allowed_company_ids': self.company.ids,
                            'mg_skip_approval': True, 'mg_charter_internal': True}}))
                self.assertEqual(response.status_code, expected_status, response.text)
        ordinary.invalidate_recordset()
        ordinary_file.invalidate_recordset()
        evidence.invalidate_recordset()
        fixture.invalidate_recordset()
        self.assertEqual(ordinary.name, 'Native CRM vals revision')
        self.assertEqual(ordinary_file.name, 'Native attachment vals revision.txt')
        self.assertEqual(evidence.raw, b'Immutable commercial evidence')
        self.assertTrue(evidence.mg_commercial_evidence_frozen)
        self.assertFalse(evidence.public)
        self.assertEqual(fixture.state, 'pending')
