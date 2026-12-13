"""Real fixed contract, immutable port facts and original-actor review paths."""
from datetime import timedelta
from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, tagged
from odoo.addons.mg_voyage_control.tests.common import VoyageFixture
from odoo.addons.mg_chartering.tests.common import CharterFixture


@tagged('post_install', '-at_install')
class TestLaytimeStatement(VoyageFixture, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        group = cls.env.ref('mg_laytime_claims.group_laytime_manager')
        for user in (cls.maker, cls.approver, cls.manager, cls.scoped):
            user.write({'group_ids': [Command.link(group.id)]})
        cls.owner, cls.payer, cls.operator_partner = cls.env['res.partner'].create([
            {'name': name, 'company_id': cls.company.id}
            for name in ('SP08 contractual owner', 'SP08 contractual payer', 'SP08 responsible operator')])
        cls.category = cls.env['mg.reference.type'].create({'name': 'SP08 contractual cost class',
            'code': 'SP08-COST', 'kind': 'cost', 'company_id': cls.company.id})
        cls.start = fields.Date.today() - timedelta(days=60)
        cls.end = fields.Date.today() + timedelta(days=365)
        for model in ('mg.vessel.agreement', 'mg.charter.fixture', 'mg.laytime.case'):
            cls.env['mg.approval.policy'].create({'name': 'SP08 explicit synthetic independent authority',
                'company_id': cls.company.id, 'model_id': cls.env['ir.model']._get_id(model),
                'minimum_amount': 0, 'approver_ids': [Command.set(cls.approver.ids)], 'quorum': 1})

    def _statement(self, vessels=None):
        vessels = self.vessel if vessels is None else vessels
        agreement = CharterFixture._agreement(self, vessels=vessels)
        fixture = self._fixture(vessels=vessels)
        fixture.write({'agreement_id': agreement.id})
        fixture.action_submit()
        self._as(fixture, self.approver).action_approve()
        self._as(fixture, self.manager).action_fix()
        voyage = self._voyage(fixture_id=fixture.id, with_cargo=False)
        call = self._port_call(voyage)
        start = fields.Datetime.now() - timedelta(days=3)
        def event(kind, hour):
            return self._as(self.env['mg.voyage.event']).create({'name': 'SP08 actual ' + kind,
                'agency_event_kind': kind, 'agency_reference': 'Filed source SOF/NOR',
                'port_call_id': call.id, 'occurred_at': start + timedelta(hours=hour)})
        nor, first, last = event('nor', 0), event('cargo_handling', 2), event('sof', 14)
        return self._as(self.env['mg.laytime.case']).create({'voyage_id': voyage.id,
            'contract_reference': 'Synthetic reviewed contract clause 8', 'terms_confirmed': True,
            'commencement': 'operation', 'counting_mode': 'continuous', 'dst_policy': 'reject',
            'exception_mode': 'override', 'despatch_basis': 'working', 'pooling': 'separate',
            'demurrage_rate': 2400, 'despatch_rate': 1200,
            'operation_ids': [Command.create({'port_call_id': call.id, 'operation': 'loading',
                'reference': 'Filed loading SOF', 'nor_event_id': nor.id,
                'start_event_id': first.id, 'end_event_id': last.id, 'allowed_hours': 10})]})

    def test_actual_fixed_source_calculation_and_independent_review(self):
        statement = self._statement()
        statement.action_calculate()
        self.assertEqual(statement.demurrage_amount, 200)
        self.assertEqual(statement.despatch_amount, 0)
        self.assertEqual(statement.approval_voyage_id, statement.voyage_id)
        statement.action_submit()
        with self.assertRaises(UserError):
            statement.action_approve()
        self._as(statement, self.approver).action_approve()
        self.assertTrue(statement.sealed)
        self.assertTrue(statement._approval_is_valid())
        self.assertEqual(statement.calculation_id.actor_id, self.maker)

    def test_calculation_cannot_create_accounting_or_stock(self):
        statement = self._statement()
        models = ('account.move', 'account.move.line', 'account.payment', 'stock.move')
        before = {name: self.env[name].search_count([]) for name in models}
        statement.action_calculate()
        self.assertEqual(before, {name: self.env[name].search_count([]) for name in models})

    def test_snapshots_are_immutable_and_recalculation_is_idempotent(self):
        statement = self._statement()
        statement.action_calculate(); old = statement.calculation_id
        statement.action_calculate()
        self.assertEqual(statement.calculation_id, old)
        for action in (lambda: old.write({'demurrage_amount': 0}), old.unlink,
                lambda: self._as(self.env['mg.laytime.result']).create({'case_id': statement.id})):
            with self.assertRaises(AccessError):
                action()
        statement.write({'demurrage_rate': 4800})
        with self.assertRaises(UserError):
            statement.action_submit()
        statement.action_calculate()
        self.assertEqual(statement.demurrage_amount, 400)
        self.assertEqual(len(statement.result_ids), 2)
        self.assertEqual(old.demurrage_amount, 200)

    def test_raw_state_and_derived_source_forgery_denied(self):
        statement = self._statement()
        for values in ({'state': 'approved'}, {'sealed': True}, {'amount': 0}, {'calculation_id': False},
                {'approval_voyage_id': False}, {'create_uid': self.approver.id}, {'captured_vessel_ids': [Command.clear()]}):
            with self.assertRaises(AccessError), self.cr.savepoint():
                statement.write(values)
        with self.assertRaises(AccessError), self.cr.savepoint():
            self._as(self.env['mg.laytime.case']).with_context(default_sealed=True).create({'voyage_id': statement.voyage_id.id})

    def test_source_must_be_genuinely_fixed(self):
        voyage = self._voyage(with_cargo=False)
        with self.assertRaises(UserError):
            self._as(self.env['mg.laytime.case']).create({'voyage_id': voyage.id})

    def test_native_new_form_uses_generated_identity_and_actual_related_source(self):
        original = self._statement()
        with Form(self._as(self.env['mg.laytime.case'])) as form:
            form.voyage_id = original.voyage_id
            form.contract_reference = 'Separately reviewed contract interpretation'
            form.commencement = 'operation'
            form.counting_mode = 'continuous'
            form.dst_policy = 'reject'
            form.exception_mode = 'override'
            form.despatch_basis = 'working'
            form.pooling = 'separate'
            statement = form.save()
        self.assertNotEqual(statement.name, 'New')
        self.assertEqual(statement.company_id, original.company_id)
        self.assertEqual(statement.partner_id, original.partner_id)
        self.assertEqual(statement.currency_id, original.currency_id)

    def test_missing_confirmation_or_current_calculation_fails_closed(self):
        statement = self._statement()
        with self.assertRaises(UserError): statement.action_submit()
        statement.write({'terms_confirmed': False})
        with self.assertRaises(UserError): statement.action_calculate()

    def test_approved_inputs_cannot_be_changed_and_revision_keeps_original(self):
        statement = self._statement(); statement.action_calculate(); statement.action_submit()
        self._as(statement, self.approver).action_approve()
        original_hash = statement.calculation_id.output_hash
        for action in (lambda: statement.write({'demurrage_rate': 1}),
                lambda: statement.operation_ids.write({'allowed_hours': 99}), statement.action_reset_approval):
            with self.assertRaises(UserError): action()
        result = self._as(statement, self.manager).action_new_revision('New independently checked contract interpretation')
        child = self._as(self.env['mg.laytime.case'].browse(result['res_id']))
        self.assertEqual(child.previous_id, statement)
        self.assertEqual(child.revision, 2)
        self.assertFalse(child.sealed)
        self.assertFalse(child.calculation_id)
        self.assertEqual(statement.calculation_id.output_hash, original_hash)

    def test_beneficiary_commercial_root_cannot_review(self):
        statement = self._statement(); statement.action_calculate(); statement.action_submit()
        self.approver.partner_id.parent_id = self.customer
        with self.assertRaises(AccessError): self._as(statement, self.approver).action_approve()

    def test_whole_fixture_asset_scope_hides_result_and_request(self):
        statement = self._statement(vessels=self.vessel | self.vessel_b)
        statement.action_calculate(); statement.action_submit()
        for record in (statement, statement.calculation_id, statement.operation_ids, statement.approval_request_id):
            self.assertFalse(self._as(record, self.scoped).search([('id', 'in', record.ids)]))
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set((self.vessel | self.vessel_b).ids)]})
        self.assertTrue(self._as(statement, self.scoped).search([('id', '=', statement.id)]))

    def test_unsigned_upload_and_rebind_to_statement_denied(self):
        statement = self._statement()
        Attachment = self._as(self.env['ir.attachment'])
        with self.assertRaises(AccessError):
            Attachment.create({'name': 'Counterfeit evidence', 'type': 'binary', 'raw': b'unsigned',
                'res_model': statement._name, 'res_id': statement.id})
        file = Attachment.create({'name': 'Unbound upload', 'type': 'binary', 'raw': b'unsigned'})
        with self.assertRaises(AccessError): file.write({'res_model': statement._name, 'res_id': statement.id})

    def test_source_operation_cannot_be_rebound_or_use_wrong_event_kind(self):
        statement = self._statement(); row = statement.operation_ids
        with self.assertRaises(AccessError): row.write({'case_id': statement.id})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            row.write({'nor_event_id': row.start_event_id.id})
        with self.assertRaises(ValidationError), self.cr.savepoint(): row.write({'allowed_hours': float('inf')})

    def test_voyage_source_cannot_rebind_around_permanent_statement(self):
        statement = self._statement()
        with self.assertRaises(UserError):
            statement.voyage_id.write({'fixture_id': False})
        statement.write({'active': False})
        with self.assertRaises(UserError):
            statement.voyage_id.write({'fixture_id': False})
        self.assertEqual(statement.voyage_id.fixture_id, statement.fixture_id)

    def test_retained_port_plan_cannot_rebind_around_source_events(self):
        statement = self._statement()
        with self.assertRaises(UserError):
            statement.operation_ids.port_call_id.write({'port_id': self.destination.id})
        self.assertEqual(statement.operation_ids.port_call_id.port_id, self.origin)
