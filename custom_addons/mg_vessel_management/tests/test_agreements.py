"""Contract terms, independent authority and historical effective responsibility."""
from copy import deepcopy
from datetime import timedelta

from freezegun import freeze_time
from psycopg2 import IntegrityError

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from .common import AgreementFixture


@tagged('post_install', '-at_install')
class TestVesselAgreements(AgreementFixture, TransactionCase):
    def test_cancelled_version_cannot_be_reopened_or_reused(self):
        original = self._activate(self._agreement())
        cancelled = self._amend(original)
        cancelled.action_cancel()
        replacement = self._amend(original)
        with self.assertRaises(UserError):
            cancelled.action_reset_approval()
        with self.assertRaises(UserError):
            cancelled.action_submit()
        self.assertEqual(cancelled.state, 'cancelled')
        self.assertEqual(cancelled.version_number, 2)
        self.assertEqual(replacement.version_number, 3)
        self.assertEqual(replacement.previous_version_id, original)

    def test_contract_type_never_supplies_default_parties_or_cost_allocation(self):
        agreement = self._agreement(agreement_type='bareboat', populate=False)
        self.assertFalse(agreement.party_ids)
        self.assertFalse(agreement.responsibility_ids)
        self._approve(agreement)
        with self.assertRaises(UserError):
            self._as(agreement, self.manager).action_activate()
        self.assertEqual(agreement.state, 'approved')

    def test_independent_approval_and_manager_activation_are_separate_controls(self):
        agreement = self._agreement()
        with self.assertRaises(UserError):
            self._as(agreement, self.manager).action_activate()
        agreement.action_submit()
        with self.assertRaises(AccessError):
            agreement.action_approve()
        self._as(agreement, self.approver).action_approve()
        with self.assertRaises(AccessError):
            agreement.action_activate()
        self._as(agreement, self.manager).action_activate()
        self.assertEqual(agreement.activated_by_id, self.manager)
        self.assertTrue(agreement.activated_at)

    def test_direct_create_write_and_context_cannot_forge_version_or_authority(self):
        agreement = self._agreement(context={'default_state': 'active', 'default_version_number': 99,
            'default_previous_version_id': 999999, 'default_activated_by_id': self.manager.id,
            'default_activated_at': '2000-01-01 00:00:00', 'default_superseded_on': '2000-01-01'})
        self.assertEqual(agreement.state, 'draft')
        self.assertEqual(agreement.version_number, 1)
        self.assertFalse(agreement.previous_version_id)
        self.assertFalse(agreement.activated_at)
        self.assertFalse(agreement.activated_by_id)
        self.assertFalse(agreement.superseded_on)
        for values in ({'state': 'active'}, {'version_number': 9},
                       {'previous_version_id': agreement.id}, {'superseded_on': fields.Date.today()}):
            with self.assertRaises(AccessError):
                agreement.with_context(mg_skip_approval=True).write(values)
        with self.assertRaises(AccessError):
            self._agreement(version_number=99)

    def test_submission_snapshots_children_and_pending_terms_are_frozen(self):
        agreement = self._agreement()
        agreement.action_submit()
        snapshot = deepcopy(agreement.approval_request_id.snapshot)
        self.assertIn('party_ids', snapshot)
        self.assertIn('responsibility_ids', snapshot)
        self.assertIn('vessel_ids', snapshot)
        for record, values in ((agreement, {'amount': 200}),
                               (agreement.party_ids, {'partner_id': self.payer.id}),
                               (agreement.responsibility_ids, {'payer_id': self.owner.id})):
            with self.assertRaises(UserError):
                record.write(values)
        with self.assertRaises(UserError):
            agreement.responsibility_ids.unlink()
        self.assertEqual(agreement.approval_request_id.snapshot, snapshot)
        agreement.action_revise_draft()
        self.assertEqual(agreement.state, 'draft')
        self.assertFalse(agreement.approval_valid)
        agreement.responsibility_ids.write({'payer_id': self.owner.id})
        self.assertEqual(agreement.responsibility_ids.payer_id, self.owner)

    def test_activated_terms_cannot_be_rewritten_or_reset_through_approval_actions(self):
        agreement = self._activate(self._agreement())
        snapshot = deepcopy(agreement.approval_request_id.snapshot)
        for operation in (lambda: agreement.write({'effective_until': fields.Date.today()}),
                          lambda: agreement.party_ids.write({'partner_id': self.payer.id}),
                          lambda: agreement.action_revise_draft(),
                          lambda: agreement.action_cancel(),
                          lambda: agreement.action_reset_approval()):
            with self.assertRaises(UserError):
                operation()
        self.assertEqual(agreement.state, 'active')
        self.assertEqual(agreement.approval_request_id.snapshot, snapshot)

    def test_resolver_returns_only_explicit_contractual_parties(self):
        agreement = self._activate(self._agreement(agreement_type='time_charter_in'))
        result = self._resolve(agreement)
        self.assertEqual(result['agreement_id'], agreement.id)
        self.assertEqual(result['version_number'], 1)
        self.assertEqual(result['responsible_partner_id'], self.operator_partner.id)
        self.assertEqual(result['cost_bearer_id'], self.owner.id)
        self.assertEqual(result['payer_id'], self.payer.id)
        self.assertEqual(result['revenue_beneficiary_id'], self.customer.id)
        self.assertFalse(result['rebillable'])
        self.assertFalse(result['rebill_to_id'])

    def test_ambiguous_concurrent_contracts_require_explicit_series_selection(self):
        first = self._activate(self._agreement())
        second = self._agreement(agreement_type='commercial_management')
        second.responsibility_ids.write({'payer_id': self.owner.id})
        self._activate(second)
        with self.assertRaises(UserError):
            self._resolve()
        self.assertEqual(self._resolve(first)['payer_id'], self.payer.id)
        self.assertEqual(self._resolve(second)['payer_id'], self.owner.id)

    def test_effective_dates_are_inclusive_and_missing_period_fails_closed(self):
        agreement = self._activate(self._agreement())
        self.assertEqual(self._resolve(agreement, on_date=self.start)['agreement_id'], agreement.id)
        self.assertEqual(self._resolve(agreement, on_date=self.end)['agreement_id'], agreement.id)
        for date in (self.start - timedelta(days=1), self.end + timedelta(days=1)):
            with self.assertRaises(UserError):
                self._resolve(agreement, on_date=date)

    def test_amendment_preserves_original_terms_and_resolves_at_cutover(self):
        original = self._activate(self._agreement(vessels=self.a | self.b))
        old_snapshot = deepcopy(original.approval_request_id.snapshot)
        old_dates = original.effective_from, original.effective_until
        cutover = fields.Date.today() + timedelta(days=5)
        amended = self._amend(original, effective_from=cutover)
        self.assertEqual(amended.reference, original.reference)
        self.assertEqual(amended.version_number, 2)
        self.assertEqual(amended.previous_version_id, original)
        self.assertEqual(amended.state, 'draft')
        self.assertFalse(amended.approval_request_id)
        self.assertEqual(amended.vessel_ids, original.vessel_ids)
        self.assertEqual(len(amended.party_ids), 2)
        self.assertEqual(len(amended.responsibility_ids), 2)
        amended.responsibility_ids.write({'payer_id': self.owner.id})
        self._activate(amended)
        self.assertEqual(original.state, 'superseded')
        self.assertEqual(original.superseded_on, cutover)
        self.assertEqual((original.effective_from, original.effective_until), old_dates)
        self.assertEqual(original.approval_request_id.snapshot, old_snapshot)
        self.assertEqual(self._resolve(original, on_date=cutover - timedelta(days=1))['payer_id'], self.payer.id)
        self.assertEqual(self._resolve(original, on_date=cutover)['payer_id'], self.owner.id)
        self.assertEqual(self._resolve(amended, on_date=cutover)['version_number'], 2)

    def test_only_latest_active_version_can_start_another_amendment(self):
        original = self._activate(self._agreement())
        amended = self._amend(original)
        with self.assertRaises(UserError):
            self._amend(original)
        self._activate(amended)
        with self.assertRaises(UserError):
            self._amend(original, effective_from=fields.Date.today() + timedelta(days=1))
        next_version = self._amend(amended, effective_from=fields.Date.today() + timedelta(days=1))
        self.assertEqual(next_version.version_number, 3)

    def test_approval_expiry_after_activation_does_not_erase_binding_terms(self):
        agreement = self._activate(self._agreement())
        with freeze_time(agreement.approval_deadline + timedelta(days=1)):
            self.assertFalse(agreement._approval_is_valid())
            self.assertEqual(self._resolve(agreement)['agreement_id'], agreement.id)

    def test_expired_approval_cannot_activate_a_contract(self):
        agreement = self._approve(self._agreement())
        with freeze_time(agreement.approval_deadline + timedelta(seconds=1)):
            with self.assertRaises(UserError):
                self._as(agreement, self.manager).action_activate()
        self.assertEqual(agreement.state, 'approved')

    def test_rebillable_cost_requires_an_explicit_recipient(self):
        agreement = self._agreement()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            agreement.responsibility_ids.write({'rebillable': True, 'rebill_to_id': False})
        agreement.responsibility_ids.write({'rebillable': True, 'rebill_to_id': self.customer.id})
        self._activate(agreement)
        self.assertEqual(self._resolve(agreement)['rebill_to_id'], self.customer.id)

    def test_cost_rules_require_cost_classification_and_same_vessel_scope(self):
        agreement = self._agreement()
        noncost = self.env['mg.reference.type'].create({'company_id': self.company.id,
            'name': 'SP03 non-cost type', 'code': 'SP03-SERVICE', 'kind': 'service'})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            agreement.responsibility_ids.write({'cost_category_id': noncost.id})
        with self.assertRaises(UserError), self.cr.savepoint():
            agreement.responsibility_ids.write({'vessel_id': self.b.id})

    def test_foreign_company_relations_and_direct_series_duplication_are_rejected(self):
        foreign_partner = self.env['res.partner'].create({'name': 'SP03 foreign party',
            'company_id': self.foreign_company.id})
        agreement = self._agreement()
        with self.assertRaises(UserError), self.cr.savepoint():
            agreement.responsibility_ids.write({'payer_id': foreign_partner.id})
        with self.assertRaises(UserError), self.cr.savepoint():
            agreement.write({'company_id': self.foreign_company.id})
        with self.assertRaises(UserError), self.cr.savepoint():
            self._agreement(reference=agreement.reference)
