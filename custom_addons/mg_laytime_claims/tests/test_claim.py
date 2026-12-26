"""Independent ordinary actors and real native ledger facts, never bank evidence."""
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, tagged
from odoo.addons.mg_voyage_control.tests.common import VoyageFixture
from .test_statement import TestLaytimeStatement


@tagged('post_install', '-at_install')
class TestMaritimeClaim(VoyageFixture, TransactionCase):
    _statement = TestLaytimeStatement._statement

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        manager = cls.env.ref('mg_laytime_claims.group_laytime_manager')
        for user in (cls.maker, cls.approver, cls.manager, cls.scoped):
            user.write({'group_ids': [Command.link(manager.id)]})
        cls.manager.write({'group_ids': [
            Command.link(cls.env.ref('mg_laytime_claims.group_claim_finance').id),
            Command.link(cls.env.ref('account.group_account_manager').id)]})
        cls.owner, cls.payer, cls.operator_partner = cls.env['res.partner'].create([
            {'name': name, 'company_id': cls.company.id}
            for name in ('Claim test owner', 'Claim test payer', 'Claim test operator')])
        cls.category = cls.env['mg.reference.type'].create({'name': 'Claim synthetic VOYEX',
            'code': 'CLAIM-VOYEX', 'kind': 'cost', 'company_id': cls.company.id})
        cls.start = fields.Date.today() - timedelta(days=60)
        cls.end = fields.Date.today() + timedelta(days=365)
        for model in ('mg.vessel.agreement', 'mg.charter.fixture', 'mg.laytime.case',
                'mg.maritime.claim', 'mg.maritime.claim.agreement'):
            cls.env['mg.approval.policy'].create({
                'name': 'Claim explicit isolated test authority', 'company_id': cls.company.id,
                'model_id': cls.env['ir.model']._get_id(model), 'minimum_amount': 0,
                'approver_ids': [Command.set(cls.approver.ids)], 'quorum': 1})
        Account = cls.env['account.account'].with_company(cls.company)
        cls.receivable, cls.payable, cls.revenue, cls.expense, cls.offset = Account.create([
            {'name': label, 'code': code, 'account_type': kind, 'reconcile': reconcile,
             'company_ids': [Command.set(cls.company.ids)]}
            for label, code, kind, reconcile in (
                ('Synthetic claim receivable', 'CLREC', 'asset_receivable', True),
                ('Synthetic claim payable', 'CLPAY', 'liability_payable', True),
                ('Synthetic claim revenue', 'CLREV', 'income', False),
                ('Synthetic claim expense', 'CLEXP', 'expense', False),
                ('Synthetic nonbank ledger offset', 'CLOFF', 'equity', False))])
        customer = cls.customer.with_company(cls.company)
        customer.write({'property_account_receivable_id': cls.receivable.id,
                        'property_account_payable_id': cls.payable.id})
        cls.sale_journal, cls.purchase_journal, cls.offset_journal = cls.env['account.journal'].create([
            {'name': name, 'code': code, 'type': kind, 'company_id': cls.company.id,
             'default_account_id': account.id}
            for name, code, kind, account in (
                ('Synthetic claim sales', 'CLSL', 'sale', cls.revenue),
                ('Synthetic claim purchases', 'CLPU', 'purchase', cls.expense),
                ('Synthetic nonbank clearing', 'CLNB', 'general', cls.offset))])

    def _claim(self, direction='receivable', voyage=None, **extra):
        voyage = voyage or self._voyage(with_cargo=False)
        vals = {'voyage_id': voyage.id, 'claim_kind': 'freight', 'direction': direction,
            'partner_id': self.customer.id, 'currency_id': self.company.currency_id.id,
            'amount': 200, 'contract_reference': 'Synthetic contractual clause 11',
            'basis': 'Actual filed commercial facts for isolated testing'}
        vals.update(extra)
        return self._as(self.env['mg.maritime.claim']).create(vals)

    def _prepare(self, claim):
        claim.action_submit()
        self._as(claim, self.approver).action_approve()
        claim.action_prepare()
        return claim

    def _submitted(self, **extra):
        claim = self._prepare(self._claim(**extra))
        claim.action_send_claim('Actual external filing reference TEST-SUBMITTED')
        return claim

    def _agreement(self, claim, amount=200):
        result = claim.action_propose_agreement(amount, 'Actual agreement reference TEST-AGREED')
        agreement = self._as(self.env['mg.maritime.claim.agreement'].browse(result['res_id']))
        agreement.action_submit()
        self._as(agreement, self.approver).action_approve()
        claim.action_agree(agreement.id)
        return agreement

    def _agreed(self, **extra):
        claim = self._submitted(**extra)
        self._agreement(claim)
        return claim

    def _invoice(self, claim, posted=True, **extra):
        payable = claim.direction == 'payable'
        vals = {'company_id': self.company.id, 'partner_id': claim.partner_id.id,
            'currency_id': claim.currency_id.id, 'move_type': 'in_invoice' if payable else 'out_invoice',
            'journal_id': (self.purchase_journal if payable else self.sale_journal).id,
            'invoice_date': fields.Date.today(), 'invoice_line_ids': [Command.create({
                'name': 'Synthetic independently issued native claim invoice',
                'account_id': (self.expense if payable else self.revenue).id,
                'quantity': 1, 'price_unit': claim.agreed_amount, 'tax_ids': [Command.clear()]})]}
        vals.update(extra)
        invoice = self._as(self.env['account.move'], self.manager).create(vals)
        if posted:
            invoice.action_post()
        return invoice

    def _recognize(self, claim, invoice=None):
        invoice = invoice or self._invoice(claim)
        self._as(claim, self.manager).action_recognize(invoice.id, 'Independent whole invoice review')
        return invoice

    def _clear(self, invoice):
        """Explicit synthetic NONBANK offset; exercises Odoo reconciliation only."""
        line = invoice.line_ids.filtered(lambda rec: rec.account_id.account_type in
            ('asset_receivable', 'liability_payable'))
        self.assertEqual(len(line), 1)
        entry = self._as(self.env['account.move'], self.manager).create({
            'company_id': self.company.id, 'journal_id': self.offset_journal.id,
            'date': fields.Date.today(), 'ref': 'SYNTHETIC NONBANK OFFSET — no payment or bank execution',
            'line_ids': [
                Command.create({'name': 'Synthetic nonbank clearing', 'account_id': line.account_id.id,
                    'partner_id': invoice.partner_id.id, 'debit': line.credit, 'credit': line.debit}),
                Command.create({'name': 'Synthetic nonbank offset', 'account_id': self.offset.id,
                    'debit': line.debit, 'credit': line.credit})]})
        entry.action_post()
        counterpart = entry.line_ids.filtered(lambda rec: rec.account_id == line.account_id)
        self._as(line | counterpart, self.manager).reconcile()
        self.assertTrue(invoice.currency_id.is_zero(invoice.amount_residual))
        return line

    def test_receivable_full_lifecycle_uses_native_accounting_and_independent_actors(self):
        before = self.env['account.move'].search_count([])
        claim = self._agreed()
        self.assertEqual(self.env['account.move'].search_count([]), before)
        invoice = self._recognize(claim)
        self.assertEqual(claim.stage, 'recognized')
        self.assertEqual(claim.invoice_id, invoice)
        self.assertEqual(self._as(claim.review_id, self.manager).actor_id, self.manager)
        self.assertTrue(self._as(claim, self.manager).financial_current)
        with self.assertRaises(UserError):
            self._as(claim, self.manager).action_settle('Not cleared')
        self._clear(invoice)
        self._as(claim, self.manager).action_settle('Native nonbank reconciliation checked')
        self._as(claim, self.manager).action_close_claim('Native ledger close')
        self.assertEqual(claim.stage, 'closed')
        self.assertFalse(claim.bank_execution_certified)
        self.assertEqual(claim.event_ids.mapped('stage'),
            ['prepared', 'submitted', 'agreed', 'recognized', 'settled', 'closed'])

    def test_payable_path_checks_native_bill_not_customer_invoice(self):
        claim = self._agreed(direction='payable')
        invoice = self._recognize(claim)
        self.assertEqual(invoice.move_type, 'in_invoice')
        self._clear(invoice)
        self._as(claim, self.manager).action_settle('Native payable cleared')
        self._as(claim, self.manager).action_close_claim('Payable checked')
        self.assertEqual(claim.stage, 'closed')
        self.assertFalse(claim.bank_execution_certified)

    def test_zero_waiver_preserves_original_review_exposure_without_invoice(self):
        claim = self._submitted()
        before = self.env['account.move'].search_count([])
        agreement = self._agreement(claim, 0)
        self.assertEqual(agreement.amount, claim.amount)
        self._as(claim, self.manager).action_close_waiver('Independent waiver and no accounting recognition')
        self.assertEqual(claim.stage, 'closed')
        self.assertFalse(claim.invoice_id)
        self.assertEqual(self.env['account.move'].search_count([]), before)

    def test_preparation_and_agreement_self_approval_are_denied(self):
        claim = self._claim()
        claim.action_submit()
        with self.assertRaises((AccessError, UserError)):
            claim.action_approve()
        self._as(claim, self.approver).action_approve()
        claim.action_prepare()
        claim.action_send_claim('Actual submission')
        proposal = claim.action_propose_agreement(200, 'Actual agreement')
        agreement = self._as(self.env['mg.maritime.claim.agreement'].browse(proposal['res_id']))
        agreement.action_submit()
        with self.assertRaises((AccessError, UserError)):
            agreement.action_approve()

    def test_raw_state_and_provenance_cannot_be_forged_even_with_defaults(self):
        claim = self._claim()
        for values in ({'state': 'approved'}, {'stage': 'closed'}, {'sealed': True},
                {'invoice_id': False}, {'review_id': False}, {'amount': 1},
                {'partner_id': self.owner.id}, {'captured_vessel_ids': [Command.clear()]}):
            with self.assertRaises(AccessError), self.cr.savepoint():
                claim.write(values)
        for defaults in ({'default_stage': 'closed'}, {'default_sealed': True},
                {'default_invoice_id': 1}, {'default_captured_vessel_ids': [Command.clear()]}):
            with self.assertRaises(AccessError), self.cr.savepoint():
                self._as(self.env['mg.maritime.claim']).with_context(**defaults).create({
                    'voyage_id': claim.voyage_id.id})
        with self.assertRaises(AccessError):
            claim.unlink()

    def test_nonfinite_negative_and_context_default_amounts_fail_closed(self):
        voyage = self._voyage(with_cargo=False)
        for value in (float('nan'), float('inf'), -1, True):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                self._claim(voyage=voyage, amount=value)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._as(self.env['mg.maritime.claim']).with_context(default_amount=float('nan')).create({
                'voyage_id': voyage.id, 'claim_kind': 'port', 'direction': 'receivable',
                'partner_id': self.customer.id, 'currency_id': self.company.currency_id.id,
                'contract_reference': 'Actual clause', 'basis': 'Actual facts'})

    def test_laytime_requires_reviewed_result_exact_terms_and_unique_aggregate(self):
        case = self._statement()
        with self.assertRaises(UserError), self.cr.savepoint():
            self._claim(voyage=case.voyage_id, claim_kind='demurrage', laytime_case_id=case.id)
        case.action_calculate()
        case.action_submit()
        self._as(case, self.approver).action_approve()
        claim = self._claim(voyage=case.voyage_id, claim_kind='demurrage', laytime_case_id=case.id)
        self.assertEqual(claim.amount, case.demurrage_amount)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._claim(voyage=case.voyage_id, claim_kind='despatch', amount=1, laytime_case_id=case.id)
        from psycopg2 import IntegrityError
        with self.assertRaises((ValidationError, IntegrityError)), self.cr.savepoint():
            self._claim(voyage=case.voyage_id, claim_kind='demurrage', laytime_case_id=case.id)

    def test_original_all_vessel_scope_and_archive_history_are_preserved(self):
        case = self._statement(vessels=self.vessel | self.vessel_b)
        case.action_calculate()
        case.action_submit()
        self._as(case, self.approver).action_approve()
        claim = self._claim(voyage=case.voyage_id, claim_kind='demurrage', laytime_case_id=case.id)
        self._prepare(claim)
        self.vessel_b.active = False
        for record in (claim, claim.event_ids, claim.approval_request_id):
            self.assertFalse(self._as(record, self.scoped).search([('id', 'in', record.ids)]))
        claim.active = False
        with self.assertRaises(UserError):
            self._as(claim.voyage_id, self.manager).write({'vessel_id': self.vessel_b.id})
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set((self.vessel | self.vessel_b).ids)]})
        self.assertTrue(self._as(claim, self.scoped).with_context(active_test=False).search([('id', '=', claim.id)]))

    def test_foreign_company_claim_hidden_even_for_accumulated_roles(self):
        claim = self._claim()
        self.scoped.write({'company_ids': [Command.link(self.foreign_company.id)]})
        visible = claim.with_user(self.scoped).with_context(allowed_company_ids=self.foreign_company.ids)
        self.assertFalse(visible.search([('id', '=', claim.id)]))
        with self.assertRaises(AccessError):
            visible.read(['basis'])

    def test_recognition_needs_finance_role_independence_and_native_invoice_access(self):
        claim = self._agreed()
        invoice = self._invoice(claim)
        with self.assertRaises(AccessError):
            claim.action_recognize(invoice.id, 'Commercial actor')
        self.maker.write({'group_ids': [
            Command.link(self.env.ref('mg_laytime_claims.group_claim_finance').id)]})
        with self.assertRaises(AccessError):
            claim.action_recognize(invoice.id, 'Creator also finance')

    def test_native_hidden_invoice_cannot_be_selected_as_candidate(self):
        claim = self._agreed()
        invoice = self._invoice(claim)
        self.env['ir.rule'].create({
            'name': 'Synthetic global native invoice exclusion',
            'model_id': self.env['ir.model']._get_id('account.move'),
            'domain_force': "[('id','!=',%d)]" % invoice.id})
        self.assertFalse(self._as(invoice, self.manager).has_access('read'))
        with self.assertRaises(AccessError):
            self._as(claim, self.manager).action_recognize(invoice.id, 'Hidden source')
        with self.assertRaises(AccessError):
            claim.write({'invoice_candidate_id': invoice.id})

    def test_draft_wrong_gross_or_wrong_direction_invoice_rejected(self):
        claim = self._agreed()
        draft = self._invoice(claim, posted=False)
        with self.assertRaises(ValidationError):
            self._as(claim, self.manager).action_recognize(draft.id, 'Draft')
        draft.invoice_line_ids.price_unit = 199
        draft.action_post()
        with self.assertRaises(ValidationError):
            self._as(claim, self.manager).action_recognize(draft.id, 'Wrong gross')
        bill = self._invoice(claim, move_type='in_invoice', journal_id=self.purchase_journal.id)
        with self.assertRaises(ValidationError):
            self._as(claim, self.manager).action_recognize(bill.id, 'Wrong direction')

    def test_invoice_deduplication_includes_archived_claims(self):
        first = self._agreed()
        invoice = self._recognize(first)
        first.active = False
        second = self._agreed()
        with self.assertRaises(UserError):
            self._as(second, self.manager).action_recognize(invoice.id, 'Already associated')

    def test_events_reviews_and_approved_agreements_are_immutable(self):
        claim = self._agreed()
        self._recognize(claim)
        for record in (claim.event_ids[:1], self._as(claim.review_id, self.manager)):
            with self.assertRaises(AccessError):
                record.write({'reference' if record._name.endswith('review') else 'note': 'Changed'})
            with self.assertRaises(AccessError):
                record.unlink()
        for model in ('mg.maritime.claim.event', 'mg.maritime.claim.review'):
            with self.assertRaises(AccessError):
                self._as(self.env[model], self.manager).create({'claim_id': claim.id})
        with self.assertRaises(UserError):
            claim.agreement_id.write({'settlement_amount': 1})
        with self.assertRaises(UserError):
            claim.agreement_id.action_reset_approval()

    def test_accounting_correction_requires_reasoned_reopen_and_new_review(self):
        claim = self._agreed()
        invoice = self._recognize(claim)
        original_review = self._as(claim.review_id, self.manager)
        with self.assertRaises(UserError):
            invoice.write({'ref': 'Changed after recognition'})
        self._as(claim, self.manager).action_reopen_accounting('Audited native correction')
        invoice.write({'ref': 'Corrected actual invoice reference'})
        self._as(claim, self.manager).action_recognize(invoice.id, 'Rechecked correction')
        self.assertNotEqual(claim.review_id, original_review)
        self.assertEqual(original_review.snapshot['invoice_id'], invoice.id)
        self.assertNotEqual(self._as(claim.review_id, self.manager).snapshot_hash, original_review.snapshot_hash)
        self.assertEqual(claim.invoice_id, invoice)

    def test_forged_native_residual_before_or_after_recognition_cannot_settle(self):
        claim = self._agreed()
        invoice = self._invoice(claim)
        invoice.write({'amount_residual': 0})
        self._recognize(claim, invoice)
        self.assertGreater(invoice.amount_residual, 0)
        with self.assertRaises(UserError):
            invoice.write({'amount_residual': 0})
        line = invoice.line_ids.filtered(lambda rec: rec.account_id == self.receivable)
        with self.assertRaises(UserError):
            line.write({'amount_residual': 0, 'amount_residual_currency': 0, 'reconciled': True})
        with self.assertRaises(UserError):
            self._as(claim, self.manager).action_settle('Forged zero rejected')

    def test_settled_partial_and_full_reconcile_history_cannot_be_mutated(self):
        claim = self._agreed()
        invoice = self._recognize(claim)
        line = self._clear(invoice)
        self._as(claim, self.manager).action_settle('Native clearing')
        partial = line.matched_credit_ids | line.matched_debit_ids
        full = line.full_reconcile_id
        self.assertTrue(partial)
        self.assertTrue(full)
        for action in (
                lambda: partial.write({'amount': partial.amount / 2}),
                partial.unlink, full.unlink,
                lambda: full.write({'reconciled_line_ids': [Command.clear()]}),
                lambda: line.write({'full_reconcile_id': False})):
            with self.assertRaises(UserError), self.cr.savepoint():
                action()
        self._as(claim, self.manager).action_reopen_accounting('Audited unreconciliation')
        self._as(line, self.manager).remove_move_reconcile()
        self.assertGreater(invoice.amount_residual, 0)
        self.assertEqual(claim.stage, 'agreed')

    def test_native_empty_reconciliation_operations_keep_standard_noop_behavior(self):
        for name in ('account.partial.reconcile', 'account.full.reconcile'):
            empty = self._as(self.env[name])
            empty.write({})
            empty.unlink()
        claim = self._agreed()
        invoice = self._recognize(claim)
        invoice.write({})
        self.assertEqual(claim.stage, 'recognized')

    def test_time_bar_requires_actual_owner_clause_and_single_activity(self):
        now = fields.Datetime.now()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._claim(time_bar_at=now)
        claim = self._claim(time_bar_at=now + timedelta(days=1),
            time_bar_reference='Actual contract clause 15, explicit deadline',
            time_bar_responsible_id=self.maker.id, time_bar_alert_days=2)
        Claim = self._as(self.env['mg.maritime.claim'])
        Claim._cron_time_bars()
        Claim._cron_time_bars()
        self.assertTrue(claim.time_bar_notified_at)
        self.assertEqual(len(claim.activity_ids), 1)
        self.assertEqual(claim.activity_ids.user_id, self.maker)
        cancelled = self._claim(time_bar_at=now - timedelta(days=1),
            time_bar_reference='Explicit cancelled deadline',
            time_bar_responsible_id=self.maker.id, time_bar_alert_days=0)
        cancelled.action_cancel()
        Claim._cron_time_bars()
        self.assertFalse(cancelled.activity_ids)
        self.assertFalse(cancelled.time_bar_overdue)

    def test_material_repreparation_invalidates_previous_agreement_authority(self):
        claim = self._agreed()
        old = claim.agreement_id
        with self.assertRaises(UserError):
            claim.write({'basis': 'Changed without reopen'})
        claim.action_reopen_preparation('New material facts')
        claim.write({'basis': 'Materially revised actual facts'})
        self._prepare(claim)
        claim.action_send_claim('New actual submission')
        with self.assertRaises(UserError):
            claim.action_agree(old.id)
        self._agreement(claim)
        self.assertNotEqual(claim.agreement_id, old)
        self.assertEqual(old.settlement_amount, 200)

    def test_agreement_batch_versions_are_serial_and_conservative(self):
        claim = self._submitted()
        Agreements = self._as(self.env['mg.maritime.claim.agreement'])
        records = Agreements.create([
            {'claim_id': claim.id, 'settlement_amount': 0, 'reference': 'First actual proposal'},
            {'claim_id': claim.id, 'settlement_amount': 250, 'reference': 'Second actual proposal'}])
        self.assertEqual(records.mapped('version'), [1, 2])
        self.assertEqual(records.mapped('amount'), [200, 250])
        self.assertFalse(any(records.mapped('sealed')))

    def test_native_new_claim_form_has_generated_identity_and_real_company(self):
        voyage = self._voyage(with_cargo=False)
        with Form(self._as(self.env['mg.maritime.claim'])) as form:
            form.voyage_id = voyage
            form.claim_kind = 'freight'
            form.direction = 'receivable'
            form.amount = 200
            form.contract_reference = 'Actual contractual clause'
            form.basis = 'Actual filed facts'
            claim = form.save()
        self.assertNotEqual(claim.name, 'New')
        self.assertEqual(claim.company_id, self.company)
        self.assertEqual(claim.partner_id, self.customer)

    def test_counterparty_commercial_root_is_never_a_reviewer(self):
        claim = self._claim()
        claim.action_submit()
        self.approver.partner_id.parent_id = self.customer
        with self.assertRaises(AccessError):
            self._as(claim, self.approver).action_approve()

    def test_attachments_cannot_forge_commercial_evidence_or_rebind_history(self):
        claim = self._claim()
        Attachment = self._as(self.env['ir.attachment'])
        with self.assertRaises(AccessError):
            Attachment.create({'name': 'Unsigned invented claim evidence', 'type': 'binary',
                'datas': 'dGVzdA==', 'res_model': claim._name, 'res_id': claim.id})
        loose = Attachment.create({'name': 'Loose synthetic file', 'type': 'binary', 'datas': 'dGVzdA=='})
        with self.assertRaises(AccessError):
            loose.write({'res_model': claim._name, 'res_id': claim.id})

    def test_approval_context_reaches_independent_agreement_snapshot(self):
        department = self.env['hr.department'].create({'name': 'Synthetic claim department',
            'company_id': self.company.id})
        claim = self._agreed(approval_department_id=department.id, approval_risk_level='high',
            approval_budget_reference='Explicit synthetic review budget')
        agreement = claim.agreement_id
        self.assertEqual(agreement.approval_department_id, department)
        self.assertEqual(agreement.approval_risk_level, 'high')
        self.assertEqual(agreement.approval_budget_reference, claim.approval_budget_reference)
        self.assertEqual(agreement.approval_snapshot['approval_risk_level'], 'high')
