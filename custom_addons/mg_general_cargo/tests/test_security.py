"""Full customer-cargo authority reaches native ORM, import and file delivery."""
import base64
from datetime import timedelta
import json

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.tools import mute_logger

from .common import CargoFixture


@tagged('post_install', '-at_install')
class TestGeneralCargoSecurity(CargoFixture, TransactionCase):
    def _fixed_source_fixture(self, vessels):
        """Consume a real independently activated contract and native sale."""
        for model in ('mg.vessel.agreement', 'mg.charter.fixture'):
            self.env['mg.approval.policy'].create({
                'name': 'SP06 explicit capture source authority', 'company_id': self.company.id,
                'model_id': self.env['ir.model']._get_id(model), 'minimum_amount': 0,
                'approver_ids': [Command.set(self.approver.ids)], 'quorum': 1})
        category = self.env['mg.reference.type'].create({
            'name': 'SP06 capture cost', 'code': 'SP06-CAPTURE', 'kind': 'cost',
            'company_id': self.company.id})
        agreement = self._as(self.env['mg.vessel.agreement'], self.manager).create({
            'name': 'SP06 capture source agreement', 'reference': 'SP06-CAPTURE-AG',
            'company_id': self.company.id, 'partner_id': self.customer.id,
            'currency_id': self.company.currency_id.id, 'amount': 100,
            'agreement_type': 'managed', 'vessel_ids': [Command.set(vessels.ids)],
            'effective_from': fields.Date.today() - timedelta(days=365),
            'effective_until': fields.Date.today() + timedelta(days=365)})
        for vessel in vessels:
            self._as(self.env['mg.vessel.agreement.party'], self.manager).create({
                'agreement_id': agreement.id, 'company_id': self.company.id,
                'vessel_id': vessel.id, 'role': 'legal_owner', 'partner_id': self.customer.id})
            self._as(self.env['mg.vessel.responsibility'], self.manager).create({
                'agreement_id': agreement.id, 'company_id': self.company.id,
                'vessel_id': vessel.id, 'cost_category_id': category.id,
                'responsible_partner_id': self.customer.id, 'cost_bearer_id': self.customer.id,
                'payer_id': self.customer.id, 'revenue_beneficiary_id': self.customer.id})
        agreement.action_submit()
        self._as(agreement, self.approver).action_approve()
        agreement.action_activate()
        fixture = self._fixture(vessels)
        fixture.write({'agreement_id': agreement.id})
        fixture.action_submit()
        self._as(fixture, self.approver).action_approve()
        self._as(fixture, self.manager).action_fix()
        self.assertEqual(fixture.state, 'fixed')
        self.assertEqual(fixture.sale_order_id.state, 'sale')
        return fixture

    def _private_file(self, record, content=b'SP06 private customer cargo evidence'):
        return self._as(self.env['ir.attachment']).create({
            'name': 'SP06 private cargo observation.txt', 'res_model': record._name,
            'res_id': record.id, 'company_id': record.company_id.id,
            'datas': base64.b64encode(content)})

    def _shared_cargo(self):
        shipment = self._cargo_shipment()
        first = self._cargo_voyage(shipment=shipment)
        second = self._cargo_voyage(shipment=shipment, vessel_id=self.vessel_b.id)
        return shipment, first, second

    def test_shared_customer_cargo_hides_every_source_and_native_file(self):
        shipment, first, second = self._shared_cargo()
        package = self._package(shipment)
        tally = self._tally(first.cargo_ids)
        survey = self._survey(first.cargo_ids)
        event = self._as(self.env['mg.shipment.event']).create({
            'shipment_id': shipment.id, 'name': 'SP06 private shipment milestone'})
        leg = self._as(self.env['mg.shipment.leg']).create({
            'shipment_id': shipment.id, 'name': 'SP06 shared sea leg', 'mode': 'sea',
            'origin_id': self.origin.id, 'destination_id': self.destination.id})
        attachment = self._private_file(tally)
        shipment_attachment = self._private_file(shipment)
        document = self._as(self.env['mg.shipment.document']).create({
            'shipment_id': shipment.id, 'name': 'SP06-CUSTOMER-DOCUMENT',
            'document_type': 'packing', 'attachment_id': shipment_attachment.id})
        for record in (shipment, shipment.line_ids, first, second, first.cargo_ids,
                       second.cargo_ids, package, tally, survey, event, leg,
                       document, attachment, shipment_attachment):
            with self.subTest(model=record._name):
                scoped = self._as(record, self.scoped)
                self.assertFalse(scoped.browse().search([('id', 'in', record.ids)]))
                with self.assertRaises(AccessError):
                    scoped.read(['id'])
        self.assertFalse(attachment.public)
        self.assertFalse(attachment.access_token)

    def test_new_hidden_allocation_revokes_cached_voyage_and_approval_history(self):
        shipment = self._cargo_shipment()
        first = self._cargo_voyage(shipment=shipment)
        self._approve(first)
        request = first.approval_request_id
        readiness_action = first.action_inspect_readiness()
        readiness = self._as(self.env['mg.voyage.readiness'].browse(readiness_action['res_id']))
        self.assertEqual(self._as(shipment, self.scoped).read(['id'])[0]['id'], shipment.id)
        self.assertEqual(self._as(request, self.scoped).read(['id'])[0]['id'], request.id)
        self.assertEqual(self._as(readiness, self.scoped).read(['id'])[0]['id'], readiness.id)
        self.assertTrue(self._as(request.decision_ids, self.scoped).read(['id']))
        self._cargo_voyage(shipment=shipment, vessel_id=self.vessel_b.id)
        for record in (first, shipment, first.cargo_ids, readiness, request, request.decision_ids):
            with self.subTest(model=record._name):
                with self.assertRaises(AccessError):
                    self._as(record, self.scoped).read(['id'])
                self.assertFalse(self._as(record.browse(), self.scoped).search([('id', 'in', record.ids)]))

    def test_legacy_unclassified_customer_cargo_still_uses_all_allocated_vessels(self):
        first = self._voyage()
        second = self._voyage(vessel_id=self.vessel_b.id)
        self.assertFalse(self.shipment.maritime_cargo)
        self.assertFalse(first.cargo_ids.shipment_line_id)
        for record in (self.shipment, first, second, first.cargo_ids, second.cargo_ids):
            with self.assertRaises(AccessError):
                self._as(record, self.scoped).read(['id'])
        self.assertFalse(self.shipment.maritime_cargo)

    def test_archived_vessel_and_accumulated_native_groups_do_not_widen_cargo_access(self):
        shipment, first, second = self._shared_cargo()
        self.scoped.write({'group_ids': [
            Command.link(self.env.ref('sales_team.group_sale_manager').id),
            Command.link(self.env.ref('mg_logistics_core.group_logistics_manager').id)]})
        self.vessel_b.write({'active': False})
        for record in (shipment, shipment.line_ids, first, second.cargo_ids):
            with self.assertRaises(AccessError):
                self._as(record, self.scoped).read(['id'])
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set((self.vessel | self.vessel_b).ids)]})
        self.assertEqual(self._as(shipment, self.scoped).read(['id'])[0]['id'], shipment.id)
        self.assertEqual(self._as(first, self.scoped).read(['id'])[0]['id'], first.id)

    def test_archived_managed_shipment_retains_authorized_operations_history_and_files(self):
        voyage = self._start(self._cargo_voyage())
        cargo = voyage.cargo_ids
        shipment = cargo.shipment_id
        tally = self._tally(cargo)
        attachment = self._private_file(tally)
        tally.action_file()
        request = voyage.approval_request_id
        records = (shipment, shipment.line_ids, voyage, cargo, tally,
                   voyage.readiness_ids, request, request.decision_ids, attachment)
        for record in records:
            self.assertTrue(self._as(record, self.scoped).read(['id']))
        shipment.write({'active': False})
        self.assertFalse(shipment.active)
        for record in records:
            with self.subTest(model=record._name):
                scoped = self._as(record, self.scoped).with_context(active_test=False)
                self.assertEqual(set(scoped.browse().search([('id', 'in', record.ids)]).ids), set(record.ids))
                self.assertEqual({row['id'] for row in scoped.read(['id'])}, set(record.ids))
        self.assertEqual(self._as(attachment, self.scoped).raw, attachment.raw)

    def test_shared_commercial_fixture_scope_also_protects_customer_cargo(self):
        fixture = self._fixture(self.vessel | self.vessel_b)
        shipment = self._cargo_shipment(fixture_id=fixture.id)
        voyage = self._cargo_voyage(shipment=shipment, fixture_id=fixture.id)
        package = self._package(shipment)
        for record in (shipment, shipment.line_ids, package, voyage, voyage.cargo_ids):
            with self.assertRaises(AccessError):
                self._as(record, self.scoped).read(['id'])
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set((self.vessel | self.vessel_b).ids)]})
        self.assertTrue(self._as(shipment, self.scoped).read(['id']))

    def test_readiness_keeps_captured_commercial_scope_after_source_clear_and_archive(self):
        fixture = self._fixture(self.vessel | self.vessel_b)
        shipment = self._cargo_shipment(fixture_id=fixture.id, freight_terms='Private A+B terms')
        voyage = self._cargo_voyage(shipment=shipment)
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set((self.vessel | self.vessel_b).ids)]})
        action = self._as(voyage, self.scoped).action_inspect_readiness()
        readiness = self.env['mg.voyage.readiness'].browse(action['res_id'])
        captured_hash = readiness.snapshot_hash
        self.assertEqual(set(readiness.mg_cargo_scope_vessel_ids.ids), {self.vessel.id, self.vessel_b.id})
        # Seed a private test artifact on this immutable history source. Normal
        # operators cannot upload to readonly evidence records themselves.
        attachment = self.env['ir.attachment'].create({
            'name': 'SP06 readiness private history.txt', 'res_model': readiness._name,
            'res_id': readiness.id, 'company_id': self.company.id,
            'datas': base64.b64encode(b'Private captured A+B readiness')})
        self.assertTrue(self._as(readiness, self.scoped).read(['snapshot']))
        self.assertTrue(self._as(attachment, self.scoped).raw)
        shipment.write({'fixture_id': False, 'freight_terms': 'Current A terms'})
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set(self.vessel.ids)]})
        self.assertTrue(self._as(voyage, self.scoped).read(['id']))
        for record in (readiness, attachment):
            with self.assertRaises(AccessError):
                self._as(record, self.scoped).read(['id'])
            self.assertFalse(self._as(record.browse(), self.scoped).search([('id', '=', record.id)]))
        self.vessel_b.write({'active': False})
        with self.assertRaises(AccessError):
            self._as(readiness, self.scoped).read(['snapshot'])
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set((self.vessel | self.vessel_b).ids)]})
        self.assertTrue(self._as(readiness, self.scoped).read(['snapshot']))
        self.assertEqual(readiness.snapshot_hash, captured_hash)
        with self.assertRaises(AccessError):
            readiness.with_user(self.manager).write({'mg_cargo_scope_vessel_ids': [Command.clear()]})

    def test_request_and_decisions_keep_captured_scope_after_replan_and_source_clear(self):
        fixture = self._fixed_source_fixture(self.vessel | self.vessel_b)
        shipment = self._cargo_shipment(fixture_id=fixture.id, freight_terms='Private approved A+B terms')
        voyage = self._approve(self._cargo_voyage(shipment=shipment))
        request = voyage.approval_request_id
        source_hash = request.snapshot_hash
        self.assertEqual(set(request.mg_cargo_scope_vessel_ids.ids), {self.vessel.id, self.vessel_b.id})
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set((self.vessel | self.vessel_b).ids)]})
        self.assertTrue(self._as(request, self.scoped).read(['snapshot']))
        self.assertTrue(self._as(request.decision_ids, self.scoped).read(['id']))
        voyage.action_replan()
        shipment.write({'fixture_id': False, 'freight_terms': 'Current A-only terms'})
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set(self.vessel.ids)]})
        self.assertTrue(self._as(voyage, self.scoped).read(['id']))
        for record in (request, request.decision_ids):
            with self.assertRaises(AccessError):
                self._as(record, self.scoped).read(['id'])
            self.assertFalse(self._as(record.browse(), self.scoped).search([('id', 'in', record.ids)]))
        self.assertEqual(request.snapshot_hash, source_hash)
        with self.assertRaises(AccessError):
            request.write({'mg_cargo_scope_vessel_ids': [Command.clear()]})
        # Current-source editing/resubmission remains possible without granting
        # access to the detached historical commercial terms.
        current = self._as(voyage, self.scoped)
        current.write({'amount': current.amount + 1})
        current.action_plan()
        current.action_submit()
        self.assertNotEqual(current.approval_request_id, request)
        self.assertEqual(current.approval_request_id.mg_cargo_scope_vessel_ids, self.vessel)
        with self.assertRaises(AccessError):
            self._as(request, self.scoped).read(['snapshot'])

    def test_provided_cargo_fixture_requires_live_fixed_authority_for_voyage_commitment(self):
        fixture = self._fixture()
        shipment = self._cargo_shipment(fixture_id=fixture.id)
        voyage = self._cargo_voyage(shipment=shipment)
        voyage.action_plan()
        with self.assertRaisesRegex(UserError, 'Fix provided cargo'), self.cr.savepoint():
            voyage.action_submit()
        self._as(fixture, self.manager).action_cancel()
        with self.assertRaisesRegex(UserError, 'Fix provided cargo'), self.cr.savepoint():
            voyage.action_submit()
        # Explicitly uncontracted/internal cargo remains possible. No fixture
        # is invented and no default financial policy is seeded by the addon.
        shipment.write({'fixture_id': False})
        self._approve(voyage)
        self.assertTrue(voyage.approval_valid)

    def test_archiving_fixed_cargo_approval_policy_revokes_its_operational_authority(self):
        fixture = self._fixed_source_fixture(self.vessel)
        voyage = self._cargo_voyage(shipment=self._cargo_shipment(fixture_id=fixture.id))
        self._as(fixture.approval_policy_id, self.manager).write({'active': False})
        voyage.action_plan()
        with self.assertRaises(UserError), self.cr.savepoint():
            voyage.action_submit()

    def test_hidden_destination_cannot_receive_visible_packages_or_observations(self):
        visible = self._cargo_voyage(user=self.scoped)
        hidden = self._cargo_voyage(vessel_id=self.vessel_b.id)
        package = self._package(visible.cargo_ids.shipment_id)
        tally = self._tally(visible.cargo_ids)
        survey = self._survey(visible.cargo_ids)
        targets = ((package, {'shipment_line_id': hidden.cargo_ids.shipment_line_id.id}),
                   (tally, {'cargo_id': hidden.cargo_ids.id}),
                   (survey, {'cargo_id': hidden.cargo_ids.id}),
                   (visible.cargo_ids, {'shipment_id': hidden.cargo_ids.shipment_id.id,
                                        'shipment_line_id': hidden.cargo_ids.shipment_line_id.id}))
        for record, values in targets:
            with self.subTest(model=record._name), self.assertRaises(UserError), self.cr.savepoint():
                self._as(record, self.scoped).write(values)
        self.assertEqual(package.shipment_id, visible.cargo_ids.shipment_id)
        self.assertEqual(tally.cargo_id, visible.cargo_ids)
        self.assertEqual(survey.cargo_id, visible.cargo_ids)

    def test_source_derived_company_cannot_be_spoofed(self):
        voyage = self._cargo_voyage()
        shipment = voyage.cargo_ids.shipment_id
        for model, values in (
            ('mg.cargo.package', {'shipment_line_id': shipment.line_ids.id,
                                  'reference': 'SP06-FOREIGN', 'piece_count': 1}),
            ('mg.cargo.tally', {'cargo_id': voyage.cargo_ids.id, 'occurred_at': fields.Datetime.now(),
                               'event_type': 'loading', 'weight_tonnes': 1}),
            ('mg.cargo.survey', {'cargo_id': voyage.cargo_ids.id, 'occurred_at': fields.Datetime.now(),
                                'survey_type': 'condition', 'description': 'SP06 company attack'})):
            with self.subTest(model=model), self.assertRaises(UserError), self.cr.savepoint():
                self._as(self.env[model]).create(dict(values, company_id=self.foreign_company.id))
        for record in (self._package(shipment), self._tally(voyage.cargo_ids),
                       self._survey(voyage.cargo_ids)):
            with self.assertRaises(UserError), self.cr.savepoint():
                record.write({'company_id': self.foreign_company.id})
            self.assertEqual(record.company_id, self.company)

    def test_filing_metadata_and_snapshot_cannot_be_injected_from_values_or_defaults(self):
        voyage = self._cargo_voyage()
        for model, values in (
            ('mg.cargo.tally', {'cargo_id': voyage.cargo_ids.id, 'occurred_at': fields.Datetime.now(),
                               'event_type': 'loading', 'weight_tonnes': 1}),
            ('mg.cargo.survey', {'cargo_id': voyage.cargo_ids.id, 'occurred_at': fields.Datetime.now(),
                                'survey_type': 'condition', 'description': 'SP06 observation'})):
            for injected in ({'state': 'filed'}, {'filed_by_id': self.maker.id},
                             {'received_at': fields.Datetime.now()}, {'revision_number': 99},
                             {'snapshot': {'authority': 'forged'}}, {'snapshot_hash': '0' * 64}):
                with self.subTest(model=model, injected=injected), self.assertRaises(AccessError), self.cr.savepoint():
                    self._as(self.env[model]).create(dict(values, **injected))
            with self.assertRaises(AccessError), self.cr.savepoint():
                self._as(self.env[model]).with_context(default_state='filed',
                    default_filed_by_id=self.maker.id, mg_operational_internal=True).create(values)

    def test_filed_evidence_remains_private_nontransferable_and_frozen(self):
        voyage = self._start(self._cargo_voyage())
        tally = self._tally(voyage.cargo_ids)
        attachment = self._private_file(tally)
        original = attachment.raw
        tally.action_file()
        target = self._tally(voyage.cargo_ids)
        attacks = ({'datas': base64.b64encode(b'rewritten SP06 evidence')}, {'public': True},
                   {'access_token': 'SP06-unauthorized-token'}, {'res_id': target.id},
                   {'company_id': self.foreign_company.id})
        for values in attacks:
            with self.subTest(values=values), self.assertRaises(AccessError), self.cr.savepoint():
                attachment.write(values)
        with self.assertRaises(AccessError):
            attachment.unlink()
        with self.assertRaises(AccessError):
            self._private_file(tally, b'late evidence must use a correction')
        self.assertEqual(attachment.raw, original)
        self.assertFalse(attachment.public)
        self.assertFalse(attachment.access_token)

    def test_revoked_scope_blocks_filing_corrections_and_new_file_upload(self):
        voyage = self._start(self._cargo_voyage(user=self.scoped))
        tally = self._tally(voyage.cargo_ids, user=self.scoped)
        tally.action_file()
        pending = self._survey(voyage.cargo_ids, user=self.scoped)
        self.scoped.write({'mg_allowed_vessel_ids': [Command.clear()]})
        with self.assertRaises(AccessError):
            self._as(pending, self.scoped).action_file()
        with self.assertRaises(AccessError):
            self._as(tally, self.scoped).action_create_correction('SP06 unauthorized correction')
        with self.assertRaises(AccessError):
            self._as(self.env['ir.attachment'], self.scoped).create({
                'name': 'SP06 unauthorized evidence', 'res_model': pending._name, 'res_id': pending.id,
                'datas': base64.b64encode(b'SP06 denied private bytes')})


@tagged('post_install', '-at_install')
class TestGeneralCargoHTTP(CargoFixture, HttpCase):
    def _headers(self, actor):
        key = self.env['res.users.apikeys'].with_user(actor)._generate(
            'rpc', 'Disposable SP06 cargo security test', fields.Datetime.now() + timedelta(hours=1))
        return {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key,
                'X-Odoo-Database': self.env.cr.dbname}

    def _json2(self, model, method, body, actor=None):
        with mute_logger('odoo.http'):
            return self.url_open('/json/2/%s/%s' % (model, method),
                headers=self._headers(actor or self.maker), data=json.dumps(body))

    def test_json2_and_native_download_reject_hidden_customer_cargo(self):
        shipment = self._cargo_shipment()
        visible_asset = self._cargo_voyage(shipment=shipment)
        self._cargo_voyage(shipment=shipment, vessel_id=self.vessel_b.id)
        package = self._package(shipment)
        tally = self._tally(visible_asset.cargo_ids)
        survey = self._survey(visible_asset.cargo_ids)
        secret = b'SP06 hidden customer cargo native HTTP bytes'
        attachment = self._as(self.env['ir.attachment']).create({
            'name': 'SP06 private HTTP cargo evidence.txt', 'res_model': tally._name,
            'res_id': tally.id, 'company_id': self.company.id, 'datas': base64.b64encode(secret)})
        for record in (shipment, shipment.line_ids, visible_asset, visible_asset.cargo_ids,
                       package, tally, survey):
            response = self._json2(record._name, 'read', {'ids': record.ids, 'fields': ['id'],
                'context': {'allowed_company_ids': self.company.ids}}, self.scoped)
            self.assertEqual(response.status_code, 403, response.text)
        self.authenticate(self.scoped.login, self.scoped.login)
        with mute_logger('odoo.http'):
            response = self.url_open('/web/content/%s?download=true' % attachment.id)
        self.assertIn(response.status_code, (403, 404))
        self.assertNotIn(secret, response.content)

    def test_json2_cannot_forge_filed_state_or_history_through_context(self):
        voyage = self._cargo_voyage()
        tally = self._tally(voyage.cargo_ids)
        context = {'allowed_company_ids': self.company.ids, 'mg_skip_approval': True,
                   'mg_operational_internal': True, 'default_state': 'filed'}
        for values in ({'state': 'filed'}, {'filed_by_id': self.maker.id},
                       {'snapshot': {'passed': True}}, {'received_at': '2026-01-01 00:00:00'}):
            response = self._json2(tally._name, 'write',
                {'ids': tally.ids, 'vals': values, 'context': context})
            self.assertEqual(response.status_code, 403, response.text)
        response = self._json2('mg.cargo.tally', 'create', {'vals_list': [{
            'cargo_id': voyage.cargo_ids.id, 'occurred_at': fields.Datetime.to_string(fields.Datetime.now()),
            'event_type': 'loading', 'weight_tonnes': 1}], 'context': context})
        self.assertEqual(response.status_code, 403, response.text)
        tally.invalidate_recordset()
        self.assertEqual(tally.state, 'draft')
        self.assertFalse(tally.filed_by_id)
        self.assertFalse(tally.snapshot_hash)

    def test_native_import_cannot_manufacture_filed_cargo_evidence(self):
        tally = self._tally(self._cargo_voyage().cargo_ids)
        self.env['ir.model.data'].create({'module': 'sp06_test_fixture',
            'name': 'tally_import', 'model': tally._name, 'res_id': tally.id})
        self.authenticate(self.maker.login, self.maker.login)
        with mute_logger('odoo.http'):
            response = self.url_open('/web/dataset/call_kw', headers={'Content-Type': 'application/json'},
                data=json.dumps({'jsonrpc': '2.0', 'method': 'call', 'params': {
                    'model': tally._name, 'method': 'load',
                    'args': [['id', 'state'], [['sp06_test_fixture.tally_import', 'filed']]],
                    'kwargs': {'context': {'allowed_company_ids': self.company.ids,
                        'mg_operational_internal': True, 'mg_skip_approval': True}}}}))
        data = response.json()
        self.assertNotIn('error', data)
        self.assertTrue(any(m.get('type') == 'error' for m in data['result']['messages']))
        tally.invalidate_recordset()
        self.assertEqual(tally.state, 'draft')
        self.assertFalse(tally.filed_at)
