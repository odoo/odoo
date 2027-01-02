from datetime import timedelta
from freezegun import freeze_time
from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from .test_sp02_workflow import SP02Fixtures


@tagged('post_install', '-at_install')
class TestSP02Routes(SP02Fixtures, TransactionCase):
    def test_currency_normalization_and_delegation_cap_use_company_currency(self):
        foreign = self.env.ref('base.EUR')
        if foreign == self.company.currency_id:
            foreign = self.env.ref('base.USD')
        self.env['res.currency.rate'].create([
            {'company_id': self.company.id, 'currency_id': self.company.currency_id.id,
             'name': fields.Date.today(), 'rate': 1},
            {'company_id': self.company.id, 'currency_id': foreign.id,
             'name': fields.Date.today(), 'rate': 2}])
        self.policy.write({'maximum_amount': 75, 'quorum': 1})
        self.env['mg.approval.policy'].create({'name': 'Higher company-currency band',
            'company_id': self.company.id, 'model_id': self.env['ir.model']._get_id('mg.voyage'),
            'minimum_amount': 76, 'approver_ids': [Command.set(self.second.ids)], 'quorum': 1})
        self._grant(self.first, limit_enabled=True, maximum_amount=49)
        voyage = self._voyage(amount=100, currency_id=foreign.id)
        voyage.action_submit()
        self.assertEqual(voyage.approval_policy_id, self.policy)
        self.assertEqual(voyage.approval_request_id.amount_company, 50)
        with self.assertRaises(AccessError):
            voyage.with_user(self.delegate).action_approve()
        voyage.with_user(self.first).action_approve()
        self.assertTrue(voyage._approval_is_valid())

    def test_ongoing_reapproval_preserves_execution_and_safety_suspension(self):
        voyage = self._voyage()
        self.env['mg.voyage.leg'].create({'company_id': self.company.id, 'voyage_id': voyage.id,
            'origin_id': self.origin.id, 'destination_id': self.destination.id,
            'planned_start': voyage.planned_start, 'planned_end': voyage.planned_end})
        shipment = self.env['mg.shipment'].create({'company_id': self.company.id,
            'currency_id': self.company.currency_id.id, 'partner_id': self.customer.id,
            'origin_id': self.origin.id, 'destination_id': self.destination.id})
        self.env['mg.voyage.cargo'].create({'company_id': self.company.id, 'voyage_id': voyage.id,
            'shipment_id': shipment.id, 'description': 'Reapproval fixture', 'weight_tonnes': 1})
        voyage.action_submit()
        voyage.with_user(self.first).action_approve()
        voyage.with_user(self.second).action_approve()
        voyage.action_ready()
        voyage.action_start()
        actual_start = voyage.actual_start
        old_request = voyage.approval_request_id
        self.policy.write({'valid_days': 8})
        self.assertFalse(voyage._approval_is_valid())
        with self.assertRaises(AccessError):
            voyage.action_request_reapproval()
        voyage.with_user(self.officer).action_request_reapproval()
        self.assertEqual(voyage.state, 'in_progress')
        self.assertEqual(old_request.status, 'invalidated')
        self.assertEqual(voyage.approval_request_id.requested_by_id, self.officer)
        self.assertFalse(voyage._approval_is_valid())
        with self.assertRaises(UserError):
            voyage.action_complete()
        voyage.action_suspend()
        voyage.with_user(self.first).action_approve()
        self.assertEqual(voyage.state, 'suspended')
        voyage.with_user(self.second).action_approve()
        self.assertEqual(voyage.state, 'suspended')
        self.assertFalse(voyage.approval_resume_state)
        self.assertTrue(voyage._approval_is_valid())
        self.assertEqual(voyage.actual_start, actual_start)
        voyage.action_resume()
        voyage.action_complete()

    def test_actual_submitter_cannot_approve_anothers_document(self):
        self.policy.write({'quorum': 1})
        voyage = self._voyage()
        voyage.with_user(self.first).action_submit()
        with self.assertRaises(AccessError):
            voyage.with_user(self.first).action_approve()
        voyage.with_user(self.second).action_approve()
        self.assertTrue(voyage._approval_is_valid())

    def test_rejected_ongoing_reapproval_never_resets_operational_state(self):
        voyage = self._voyage()
        voyage.action_submit()
        voyage.with_user(self.first).action_approve()
        voyage.with_user(self.second).action_approve()
        voyage.with_user(self.officer).action_request_reapproval()
        voyage.with_user(self.first).action_reject()
        self.assertEqual(voyage.state, 'approved')
        self.assertEqual(voyage.approval_request_id.status, 'rejected')
        self.assertFalse(voyage._approval_is_valid())
        voyage.with_user(self.officer).action_request_reapproval()
        voyage.with_user(self.first).action_approve()
        voyage.with_user(self.second).action_approve()
        self.assertTrue(voyage._approval_is_valid())

    def test_exclusive_and_sequential_routes_have_distinct_quorum(self):
        self.policy.write({'approval_mode': 'exclusive', 'quorum': 1})
        exclusive = self._voyage()
        exclusive.action_submit()
        exclusive.with_user(self.first).action_approve()
        self.assertEqual(exclusive.state, 'approved')
        with self.assertRaises(UserError):
            exclusive.with_user(self.second).action_approve()
        self.policy.write({'approval_mode': 'sequential', 'quorum': 2})
        sequential = self._voyage()
        sequential.action_submit()
        with self.assertRaises(AccessError):
            sequential.with_user(self.second).action_approve()
        sequential.with_user(self.first).action_approve()
        self.assertEqual(sequential.state, 'pending')
        sequential.with_user(self.second).action_approve()
        self.assertEqual(sequential.state, 'approved')

    def test_emergency_route_still_requires_independent_approval_and_readiness(self):
        self.policy.write({'emergency_enabled': True, 'emergency_quorum': 1,
            'emergency_approver_ids': [Command.set(self.delegate.ids)]})
        voyage = self._voyage(approval_emergency_reason='Fixture urgent service interruption')
        with self.assertRaises(AccessError):
            voyage.action_submit_emergency()
        self.maker.write({'group_ids': [Command.link(self.env.ref('mg_maritime_governance.group_emergency_requester').id)]})
        voyage.action_submit_emergency()
        self.assertTrue(voyage.approval_request_id.emergency)
        self.assertEqual(voyage.state, 'pending')
        with self.assertRaises(AccessError):
            voyage.action_approve()
        voyage.with_user(self.delegate).action_approve()
        self.assertEqual(voyage.state, 'approved')
        with self.assertRaises(UserError):
            voyage.action_ready()

    def test_related_transactions_use_aggregate_amount_without_recursive_double_count(self):
        self.policy.write({'maximum_amount': 150, 'anti_split_hours': 24})
        high = self.env['mg.approval.policy'].create({'name': 'Higher aggregate authority',
            'company_id': self.company.id, 'model_id': self.env['ir.model']._get_id('mg.voyage'),
            'minimum_amount': 151, 'maximum_amount': 0, 'anti_split_hours': 24,
            'approver_ids': [Command.set(self.second.ids)], 'quorum': 1})
        first = self._voyage(amount=100)
        first.action_submit()
        self.assertEqual(first.approval_policy_id, self.policy)
        second = self._voyage(amount=100)
        second.action_submit()
        self.assertEqual(second.approval_policy_id, high)
        self.assertEqual(second.approval_request_id.sudo().effective_amount, 200)
        first.action_cancel()
        third = self._voyage(amount=100)
        third.action_submit()
        self.assertEqual(third.approval_request_id.sudo().effective_amount, 200)

    def test_policy_validity_is_checked_at_consumption_with_server_date(self):
        self.policy.write({'effective_until': fields.Date.today()})
        voyage = self._voyage()
        voyage.action_submit()
        voyage.with_user(self.first).action_approve()
        voyage.with_user(self.second).action_approve()
        with freeze_time(fields.Datetime.now() + timedelta(days=1)):
            self.assertFalse(voyage.with_context(tz='Pacific/Honolulu')._approval_is_valid())
            with self.assertRaises(UserError):
                voyage._require_approved()

    def test_escalation_notifies_without_granting_or_changing_authority(self):
        self.policy.write({'escalation_after_hours': 1, 'escalation_user_ids': [Command.set(self.officer.ids)]})
        voyage = self._voyage()
        voyage.action_submit()
        request = voyage.approval_request_id
        with self.assertRaises(AccessError):
            request.with_user(self.first).action_escalate()
        with freeze_time(fields.Datetime.now() + timedelta(hours=2)):
            request.with_user(self.officer).action_escalate()
            self.assertTrue(request.escalated_at)
            self.assertEqual(request.status, 'pending')
            self.assertFalse(request.decision_ids)
            self.assertEqual(voyage.state, 'pending')
            self.assertTrue(self.env['mail.activity'].search_count([('res_model', '=', 'mg.voyage'),
                ('res_id', '=', voyage.id), ('user_id', '=', self.officer.id)]))
            with self.assertRaises(UserError):
                request.with_user(self.officer).action_escalate()

    def test_delegation_chains_overlaps_and_term_edits_are_blocked(self):
        grant = self._grant(self.first)
        with self.assertRaises(UserError):
            grant.with_user(self.officer).write({'maximum_amount': 100000})
        with self.assertRaises(ValidationError):
            self._grant(self.first)
        with self.assertRaises(ValidationError):
            self._grant(self.delegate, self.second, policy_id=False)
        with self.assertRaises(AccessError):
            grant.with_context(mg_skip_approval=True).write({'state': 'active'})
