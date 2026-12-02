"""SP02 acceptance through real maritime documents, never a fake approval model."""
from copy import deepcopy
from datetime import timedelta

from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged


class SP02Fixtures:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'SP02 isolated approval fixture'})
        user_values = {'company_id': cls.company.id, 'company_ids': [Command.set(cls.company.ids)]}
        operator = 'mg_maritime_governance.group_maritime_operator'
        cls.maker = new_test_user(cls.env, login='sp02_document_maker', groups=operator, **user_values)
        cls.first = new_test_user(cls.env, login='sp02_first_approver', groups=operator, **user_values)
        cls.second = new_test_user(cls.env, login='sp02_second_approver', groups=operator, **user_values)
        cls.delegate = new_test_user(cls.env, login='sp02_proxy_approver', groups=operator, **user_values)
        cls.officer = new_test_user(cls.env, login='sp02_grant_preparer',
            groups='mg_maritime_governance.group_governance_officer', **user_values)
        cls.reviewer = new_test_user(cls.env, login='sp02_grant_reviewer',
            groups='mg_maritime_governance.group_governance_officer', **user_values)
        cls.customer = cls.env['res.partner'].create({'name': 'SP02 fixture customer'})
        cls.department = cls.env['hr.department'].create({'name': 'SP02 Marine Operations', 'company_id': cls.company.id})
        cls.other_department = cls.env['hr.department'].create({'name': 'SP02 Technical', 'company_id': cls.company.id})
        cls.vessel_type = cls.env['mg.vessel.type'].create({
            'name': 'SP02 fixture type', 'company_id': cls.company.id, 'block_critical_maintenance': False})
        cls.vessel = cls.env['mg.vessel'].create({
            'name': 'SP02 fixture vessel', 'code': 'SP02-WORKFLOW', 'company_id': cls.company.id,
            'vessel_type_id': cls.vessel_type.id, 'operational_state': 'available'})
        cls.origin, cls.destination = cls.env['mg.location'].create([
            {'name': 'SP02 origin', 'code': 'SP02-ORIGIN', 'company_id': cls.company.id,
             'country_id': cls.env.ref('base.tr').id, 'kind': 'port'},
            {'name': 'SP02 destination', 'code': 'SP02-DESTINATION', 'company_id': cls.company.id,
             'country_id': cls.env.ref('base.my').id, 'kind': 'port'},
        ])
        cls.policy = cls.env['mg.approval.policy'].create({
            'name': 'SP02 two independent approvals', 'company_id': cls.company.id,
            'model_id': cls.env['ir.model']._get_id('mg.voyage'), 'minimum_amount': 0,
            'approver_ids': [Command.set((cls.first | cls.second).ids)], 'quorum': 2,
        })

    def _voyage(self, user=None, context=None, **extra):
        sequence = getattr(self, '_voyage_sequence', 0) + 1
        self._voyage_sequence = sequence
        start = fields.Datetime.now() + timedelta(days=30 + sequence * 10)
        values = {'company_id': self.company.id, 'currency_id': self.company.currency_id.id,
            'partner_id': self.customer.id, 'vessel_id': self.vessel.id,
            'origin_id': self.origin.id, 'destination_id': self.destination.id,
            'planned_start': start, 'planned_end': start + timedelta(days=2), 'amount': 100}
        values.update(extra)
        create_context = {'allowed_company_ids': self.company.ids}
        create_context.update(context or {})
        return self.env['mg.voyage'].with_user(user or self.maker).with_context(create_context).create(values)

    def _grant(self, principal, delegate=None, **extra):
        values = {'company_id': self.company.id, 'principal_id': principal.id,
            'delegate_id': (delegate or self.delegate).id,
            'date_start': fields.Datetime.now() - timedelta(hours=1),
            'date_end': fields.Datetime.now() + timedelta(hours=1),
            'model_id': self.env['ir.model']._get_id('mg.voyage'), 'policy_id': self.policy.id}
        values.update(extra)
        grant = self.env['mg.approval.delegation'].with_user(self.officer).with_context(
            allowed_company_ids=self.company.ids).create(values)
        grant.with_user(self.reviewer).action_activate()
        return grant


@tagged('post_install', '-at_install')
class TestSP02Workflow(SP02Fixtures, TransactionCase):
    def test_request_snapshot_is_immutable_and_material_edit_starts_new_revision(self):
        voyage = self._voyage()
        voyage.action_submit()
        request = voyage.approval_request_id
        self.assertTrue(request)
        snapshot = deepcopy(request.snapshot)
        digest = request.snapshot_hash
        self.assertTrue(snapshot)
        self.assertEqual(len(digest), 64)
        self.assertEqual(voyage.approval_snapshot, snapshot)
        self.assertEqual(voyage.approval_snapshot_hash, digest)
        voyage.with_user(self.first).action_approve()
        self.assertEqual(voyage.state, 'pending')
        voyage.with_user(self.second).action_approve()
        self.assertTrue(voyage._approval_is_valid())
        decisions = self.env['mg.approval.decision'].search([('request_id', '=', request.id)])
        self.assertEqual(set(decisions.actor_id.ids), set((self.first | self.second).ids))
        with self.assertRaises(AccessError):
            request.with_user(self.maker).write({'snapshot': {'amount': 1}})
        with self.assertRaises(AccessError):
            decisions.with_user(self.maker).unlink()
        voyage.write({'amount': 250})
        self.assertEqual(voyage.state, 'draft')
        self.assertFalse(voyage.approval_valid)
        self.assertEqual(request.status, 'invalidated')
        self.assertEqual(request.snapshot, snapshot)
        self.assertEqual(request.snapshot_hash, digest)
        voyage.action_submit()
        self.assertNotEqual(voyage.approval_request_id, request)
        self.assertGreater(voyage.approval_request_id.revision, request.revision)

    def test_context_and_external_record_creation_cannot_forge_approval(self):
        voyage = self._voyage()
        with self.assertRaises(AccessError):
            voyage.with_context(mg_skip_approval=True, skip_approval=True).write({'state': 'approved'})
        with self.assertRaises(AccessError):
            voyage.write({'approval_snapshot': {'forged': True}})
        forged = self._voyage(context={'default_state': 'approved',
            'default_approval_valid': True, 'default_approval_request_id': 123456789,
            'default_approval_snapshot': {'forged': True}, 'default_approval_snapshot_hash': '0' * 64})
        self.assertEqual(forged.state, 'draft')
        self.assertFalse(forged.approval_request_id)
        voyage.action_submit()
        request = voyage.approval_request_id
        with self.assertRaises(AccessError):
            self.env['mg.approval.request'].with_user(self.maker).with_context(
                default_status='approved').create({'company_id': self.company.id,
                    'source_model': 'mg.voyage', 'source_id': voyage.id})
        with self.assertRaises(AccessError):
            self.env['mg.approval.decision'].with_user(self.maker).create({
                'request_id': request.id, 'principal_id': self.first.id, 'actor_id': self.maker.id})
        with self.assertRaises(AccessError):
            request.with_user(self.maker).write({'status': 'approved'})

    def test_policy_version_change_revokes_authority_without_rewriting_history(self):
        voyage = self._voyage()
        original = self.policy.current_version_id
        original_snapshot = deepcopy(original.snapshot)
        original_revision = self.policy.governance_revision
        voyage.action_submit()
        voyage.with_user(self.first).action_approve()
        voyage.with_user(self.second).action_approve()
        request_snapshot = deepcopy(voyage.approval_request_id.snapshot)
        self.policy.write({'maximum_amount': 5000})
        self.assertGreater(self.policy.governance_revision, original_revision)
        self.assertNotEqual(self.policy.current_version_id, original)
        self.assertEqual(original.snapshot, original_snapshot)
        self.assertEqual(voyage.approval_request_id.snapshot, request_snapshot)
        self.assertFalse(voyage._approval_is_valid())
        with self.assertRaises(UserError):
            voyage._require_approved()
        with self.assertRaises(AccessError):
            original.with_user(self.maker).write({'snapshot': {}})

    def test_department_vessel_risk_and_budget_conditions_are_enforced(self):
        self.policy.write({'department_id': self.department.id, 'vessel_id': self.vessel.id,
                           'risk_level': 'high', 'budget_reference': 'SP02-BUDGET'})
        voyage = self._voyage(approval_department_id=self.other_department.id,
            approval_risk_level='normal', approval_budget_reference='OTHER')
        with self.assertRaises(UserError):
            voyage.action_submit()
        voyage.write({'approval_department_id': self.department.id})
        with self.assertRaises(UserError):
            voyage.action_submit()
        voyage.write({'approval_risk_level': 'high'})
        with self.assertRaises(UserError):
            voyage.action_submit()
        voyage.write({'approval_budget_reference': 'SP02-BUDGET'})
        voyage.action_submit()
        self.assertEqual(voyage.approval_policy_id, self.policy)
        self.assertEqual(voyage.state, 'pending')

    def test_expired_authority_fails_at_consumption(self):
        voyage = self._voyage()
        voyage.action_submit()
        voyage.with_user(self.first).action_approve()
        voyage.with_user(self.second).action_approve()
        with freeze_time(voyage.approval_deadline + timedelta(seconds=1)):
            self.assertFalse(voyage._approval_is_valid())
            with self.assertRaises(UserError):
                voyage._require_approved()

    def test_structural_child_writes_are_locked_after_submission(self):
        voyage = self._voyage()
        leg = self.env['mg.voyage.leg'].with_user(self.maker).with_context(
            allowed_company_ids=self.company.ids).create({'voyage_id': voyage.id,
                'origin_id': self.origin.id, 'destination_id': self.destination.id,
                'planned_start': voyage.planned_start, 'planned_end': voyage.planned_end})
        voyage.action_submit()
        frozen = deepcopy(voyage.approval_request_id.snapshot)
        with self.assertRaises(UserError):
            leg.write({'distance_nm': 123})
        with self.assertRaises(UserError):
            leg.unlink()
        with self.assertRaises(UserError):
            self.env['mg.voyage.leg'].with_user(self.maker).with_context(
                allowed_company_ids=self.company.ids, default_voyage_id=voyage.id).create({
                    'origin_id': self.origin.id, 'destination_id': self.destination.id,
                    'planned_start': voyage.planned_start, 'planned_end': voyage.planned_end})
        self.assertEqual(voyage.approval_request_id.snapshot, frozen)

    def test_delegated_actor_can_fill_only_one_quorum_seat(self):
        self._grant(self.first)
        self._grant(self.second)
        voyage = self._voyage()
        voyage.action_submit()
        voyage.with_user(self.delegate).action_approve()
        request = voyage.approval_request_id
        decisions = self.env['mg.approval.decision'].search([('request_id', '=', request.id)])
        self.assertEqual(len(decisions), 1)
        self.assertEqual(decisions.actor_id, self.delegate)
        self.assertIn(decisions.principal_id, self.first | self.second)
        self.assertEqual(voyage.state, 'pending')
        with self.assertRaises(AccessError):
            voyage.with_user(self.delegate).action_approve()
        remaining = (self.first | self.second) - decisions.principal_id
        voyage.with_user(remaining).action_approve()
        self.assertEqual(voyage.state, 'approved')

    def test_delegation_cannot_launder_requestor_or_beneficiary_seat(self):
        self.policy.write({'approver_ids': [Command.set((self.maker | self.first).ids)], 'quorum': 1})
        self._grant(self.maker)
        voyage = self._voyage()
        voyage.action_submit()
        with self.assertRaises(AccessError):
            voyage.with_user(self.delegate).action_approve()
        self.assertFalse(self.env['mg.approval.decision'].search([('request_id', '=', voyage.approval_request_id.id)]))

    def test_delegation_cannot_launder_beneficiary_seat(self):
        self.policy.write({'quorum': 1})
        self._grant(self.first)
        voyage = self._voyage(partner_id=self.first.partner_id.id)
        voyage.action_submit()
        with self.assertRaises(AccessError):
            voyage.with_user(self.delegate).action_approve()
        voyage.with_user(self.second).action_approve()
        self.assertEqual(voyage.state, 'approved')

    def test_document_maker_cannot_vote_through_another_principal(self):
        self._grant(self.first)
        voyage = self._voyage(user=self.delegate)
        voyage.action_submit()
        with self.assertRaises(AccessError):
            voyage.action_approve()
        self.assertEqual(voyage.state, 'pending')

    def test_sequential_policy_uses_principal_order(self):
        self.policy.write({'approval_mode': 'sequential'})
        voyage = self._voyage()
        voyage.action_submit()
        with self.assertRaises(AccessError):
            voyage.with_user(self.second).action_approve()
        voyage.with_user(self.first).action_approve()
        self.assertEqual(voyage.state, 'pending')
        voyage.with_user(self.second).action_approve()
        self.assertEqual(voyage.state, 'approved')

    def test_exclusive_policy_closes_after_one_independent_vote(self):
        self.policy.write({'approval_mode': 'exclusive', 'quorum': 1})
        voyage = self._voyage()
        voyage.action_submit()
        voyage.with_user(self.second).action_approve()
        self.assertEqual(voyage.state, 'approved')
        with self.assertRaises(UserError):
            voyage.with_user(self.first).action_approve()
        self.assertEqual(len(self.env['mg.approval.decision'].search([
            ('request_id', '=', voyage.approval_request_id.id)])), 1)

    def test_expired_delegation_does_not_allow_pending_vote(self):
        grant = self._grant(self.first)
        voyage = self._voyage()
        voyage.action_submit()
        with freeze_time(grant.date_end + timedelta(seconds=1)):
            with self.assertRaises(AccessError):
                voyage.with_user(self.delegate).action_approve()

    def test_split_transactions_select_aggregate_authority(self):
        self.policy.write({'maximum_amount': 149, 'quorum': 1,
            'approver_ids': [Command.set(self.first.ids)], 'anti_split_hours': 24})
        high = self.env['mg.approval.policy'].create({
            'name': 'SP02 aggregate higher authority', 'company_id': self.company.id,
            'model_id': self.env['ir.model']._get_id('mg.voyage'), 'minimum_amount': 150,
            'maximum_amount': 0, 'approver_ids': [Command.set(self.second.ids)],
            'quorum': 1, 'anti_split_hours': 24})
        first = self._voyage(amount=100)
        first.action_submit()
        self.assertEqual(first.approval_policy_id, self.policy)
        second = self._voyage(amount=100)
        second.action_submit()
        self.assertEqual(second.approval_policy_id, high)
