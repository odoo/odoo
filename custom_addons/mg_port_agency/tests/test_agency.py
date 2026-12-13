"""Real ORM workflows on retained voyage and native financial identities."""
from datetime import timedelta
from psycopg2 import IntegrityError

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, tagged
from odoo.tools import mute_logger
from odoo.addons.mg_voyage_control.tests.common import VoyageFixture


@tagged('post_install', '-at_install')
class TestAgency(VoyageFixture, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        groups = cls.env.ref('mg_port_agency.group_agency_manager') | cls.env.ref('mg_port_agency.group_agency_finance')
        for user in (cls.maker, cls.approver, cls.manager, cls.scoped):
            user.write({'group_ids': [Command.link(group.id) for group in groups]})
        cls.agent = cls.env['res.partner'].create({'name': 'SP07 synthetic appointed agent', 'company_id': cls.company.id})
        Account = cls.env['account.account'].with_company(cls.company)
        cls.expense = Account.create({'name': 'SP07 test port expense', 'code': 'SP07EXP',
            'account_type': 'expense', 'company_ids': [Command.set(cls.company.ids)]})
        cls.payable = Account.create({'name': 'SP07 test payable', 'code': 'SP07PAY',
            'account_type': 'liability_payable', 'reconcile': True, 'company_ids': [Command.set(cls.company.ids)]})
        cls.agent.with_company(cls.company).property_account_payable_id = cls.payable
        cls.purchase_journal = cls.env['account.journal'].create({'name': 'SP07 native vendor bills',
            'code': 'S7B', 'type': 'purchase', 'company_id': cls.company.id, 'default_account_id': cls.expense.id})
        for model in ('mg.port.agency.appointment', 'mg.port.pda', 'mg.port.fda'):
            cls.env['mg.approval.policy'].create({
                'name': 'SP07 explicit test authority ' + model,
                'company_id': cls.company.id, 'model_id': cls.env['ir.model']._get_id(model),
                'minimum_amount': 0, 'approver_ids': [Command.set(cls.approver.ids)], 'quorum': 1})

    def _appointment(self, activate=False, **extra):
        voyage = self._voyage(with_cargo=False)
        call = self._port_call(voyage, agent_id=self.agent.id)
        values = {'port_call_id': call.id, 'partner_id': self.agent.id,
            'contract_reference': 'SP07 test agency instructions', 'effective_from': fields.Date.today()}
        values.update(extra)
        record = self._as(self.env['mg.port.agency.appointment']).create(values)
        if activate:
            self._agency_approve(record)
            self._as(record, self.manager).action_activate()
        return record

    def _agency_approve(self, record):
        record.action_submit()
        self._as(record, self.approver).action_approve()
        self.assertEqual(record.state, 'approved')
        self.assertTrue(record.sealed)
        return record

    def _pda(self, approve=False, amount=100):
        appointment = self._appointment(activate=True)
        record = self._as(self.env['mg.port.pda']).create({
            'appointment_id': appointment.id, 'contract_reference': 'SP07 agent quotation',
            'line_ids': [Command.create({'description': 'Quoted port service', 'quantity': 2, 'unit_price': amount / 2})]})
        return self._agency_approve(record) if approve else record

    def _fda(self, approve=False, amount=100):
        pda = self._pda(approve=True)
        record = self._as(self.env['mg.port.fda']).create({
            'pda_id': pda.id, 'contract_reference': 'SP07 agent final claim',
            'variance_reason': 'Explicit synthetic service variation' if amount != pda.amount else False,
            'line_ids': [Command.create({'description': 'Actual claimed port service', 'quantity': 1, 'unit_price': amount})]})
        return self._agency_approve(record) if approve else record

    def test_appointment_approval_and_activation(self):
        record = self._appointment(activate=True)
        self.assertEqual(record.state, 'in_progress')
        self.assertEqual(record.vessel_id, self.vessel)
        self.assertEqual(record.activated_by_id, self.manager)
        self.assertTrue(record._approval_is_valid())
        self.assertTrue(record.port_call_id.mg_agency_revision)

    def test_appointment_self_approval_denied(self):
        record = self._appointment()
        record.action_submit()
        with self.assertRaises(UserError):
            record.action_approve()

    def test_agent_related_contact_cannot_approve_appointment(self):
        record = self._appointment()
        self.approver.partner_id.parent_id = self.agent
        record.action_submit()
        with self.assertRaises(AccessError):
            self._as(record, self.approver).action_approve()

    def test_public_state_and_provenance_denied(self):
        record = self._appointment()
        for values in ({'state': 'approved'}, {'sealed': True}, {'activated_by_id': self.maker.id},
                       {'create_uid': self.approver.id}, {'approval_voyage_id': False}, {'captured_vessel_ids': [Command.clear()]}):
            with self.assertRaises(AccessError), self.cr.savepoint():
                record.write(values)
        with self.assertRaises(AccessError), self.cr.savepoint():
            self._appointment(create_uid=self.approver.id)

    def test_policy_voyage_is_derived_from_actual_port_source(self):
        record = self._appointment()
        policy = self.env['mg.approval.policy'].search([('company_id', '=', self.company.id),
            ('model_id', '=', self.env['ir.model']._get_id(record._name))])
        policy.write({'voyage_id': record.voyage_id.id})
        self.assertEqual(record.approval_voyage_id, record.voyage_id)
        self._agency_approve(record)
        with self.assertRaises(AccessError):
            self._appointment(approval_voyage_id=False)

    def test_approved_terms_permanent(self):
        record = self._appointment(activate=True)
        with self.assertRaises(UserError):
            record.write({'contract_reference': 'Changed economic instructions'})
        with self.assertRaises(UserError):
            record.action_reset_approval()
        with self.assertRaises(UserError):
            record.unlink()

    def test_pda_requires_current_appointment(self):
        record = self._appointment()
        with self.assertRaises(UserError):
            self._as(self.env['mg.port.pda']).create({'appointment_id': record.id, 'contract_reference': 'No authority'})

    def test_pda_totals_and_financial_snapshot(self):
        record = self._pda(approve=True, amount=125.50)
        self.assertEqual(record.amount, 125.50)
        self.assertEqual(record.approval_fx_rate, 1)
        self.assertEqual(record.approval_fx_date, fields.Date.today())
        with self.assertRaises(UserError):
            record.line_ids.write({'unit_price': 200})
        self.assertEqual(self.env['account.move'].search_count([('company_id', '=', self.company.id)]), 0)

    def test_native_new_pda_form_saves_derived_identity_and_charges(self):
        appointment = self._appointment(activate=True)
        form = Form(self._as(self.env['mg.port.pda']).with_context(default_appointment_id=appointment.id),
            view='mg_port_agency.pda_form')
        form.contract_reference = 'Native new quotation form'
        with form.line_ids.new() as line:
            line.description = 'Native form port service'
            line.quantity = 2
            line.unit_price = 25
        record = form.save()
        self.assertEqual(record.amount, 50)
        self.assertEqual(record.partner_id, self.agent)
        self.assertEqual(record.company_id, self.company)

    def test_fda_variance_is_explained(self):
        record = self._fda(amount=120)
        self.assertEqual(record.variance, 20)
        record.write({'variance_reason': False})
        with self.assertRaises(UserError):
            record.action_submit()

    def test_fda_cannot_change_source_or_currency(self):
        record = self._fda()
        for values in ({'pda_id': record.pda_id.id}, {'currency_id': self.env.ref('base.EUR').id},
                       {'appointment_id': record.appointment_id.id}):
            with self.assertRaises(AccessError):
                record.write(values)

    def test_scope_intersects_company_and_vessel(self):
        record = self._appointment()
        self.assertEqual(self._as(record, self.scoped).search([('id', '=', record.id)]), record)
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set(self.vessel_b.ids)]})
        self.assertFalse(self._as(record, self.scoped).search([('id', '=', record.id)]))
        with self.assertRaises(AccessError):
            self._as(record, self.scoped).read(['contract_reference'])
        with self.assertRaises(AccessError):
            record.with_user(self.maker).with_context(
                allowed_company_ids=self.foreign_company.ids).search([('id', '=', record.id)])

    def test_evidence_bytes_frozen_after_submission(self):
        record = self._appointment()
        with self.assertRaises(AccessError):
            self._as(self.env['ir.attachment']).create({'name': 'Forged creator.txt', 'raw': b'No forged actor',
                'res_model': record._name, 'res_id': record.id, 'create_uid': self.approver.id})
        file = self._as(self.env['ir.attachment']).create({'name': 'Agent instructions.txt',
            'raw': b'SP07 immutable agency evidence', 'res_model': record._name, 'res_id': record.id})
        record.action_submit()
        self.assertTrue(file.mg_agency_frozen)
        with self.assertRaises(AccessError):
            file.write({'raw': b'Changed'})
        with self.assertRaises(AccessError):
            file.write({'create_uid': self.approver.id})
        with self.assertRaises(AccessError):
            file.unlink()

    def test_archived_source_evidence_keeps_original_scope(self):
        record = self._appointment()
        file = self._as(self.env['ir.attachment']).create({'name': 'Archived source.txt',
            'raw': b'SP07 archived evidence', 'res_model': record._name, 'res_id': record.id})
        record.action_submit()
        record.write({'active': False})
        visible = self._as(self.env['ir.attachment'], self.scoped)
        self.assertEqual(visible.search([('id', '=', file.id)]), file)
        self.assertEqual(self._as(file, self.scoped).raw, b'SP07 archived evidence')
        self.scoped.write({'mg_allowed_vessel_ids': [Command.set(self.vessel_b.ids)]})
        self.assertFalse(visible.search([('id', '=', file.id)]))
        with self.assertRaises(AccessError):
            self._as(file, self.scoped).read(['raw'])

    def test_pda_cannot_cancel_appointment(self):
        record = self._pda()
        with self.assertRaises(UserError):
            record.appointment_id.action_cancel()

    def test_expired_appointment_cannot_activate(self):
        record = self._appointment(effective_from=fields.Date.today() - timedelta(days=3),
            effective_until=fields.Date.today() - timedelta(days=1))
        self._agency_approve(record)
        with self.assertRaises(UserError):
            self._as(record, self.manager).action_activate()

    def _native_bill(self, amount=100, post=True):
        bill = self.env['account.move'].with_company(self.company).create({
            'company_id': self.company.id, 'partner_id': self.agent.id,
            'move_type': 'in_invoice', 'journal_id': self.purchase_journal.id,
            'invoice_date': fields.Date.today(), 'currency_id': self.company.currency_id.id,
            'invoice_line_ids': [Command.create({'name': 'SP07 native port services',
                'quantity': 1, 'price_unit': amount, 'account_id': self.expense.id,
                'tax_ids': [Command.clear()]})]})
        if post:
            bill.action_post()
        return bill

    def _bill_reference(self, fda, bill):
        return self._as(self.env['mg.port.invoice.reference'], self.manager).create({
            'fda_id': fda.id, 'invoice_id': bill.id, 'reference_reason': 'Original native agent supplier bill'})

    def test_native_bill_review_and_case_closure(self):
        fda = self._fda(approve=True)
        bill = self._native_bill()
        before = self.env['account.move'].search_count([('company_id', '=', self.company.id)])
        ref = self._bill_reference(fda, bill)
        self.assertEqual(ref.snapshot['amount_total'], 100)
        reviewed = self._as(fda, self.manager)
        reviewed.action_record_accounting_review('Checked original posted vendor bill')
        self.assertEqual(fda.state, 'financial_review')
        review = reviewed.review_ids
        self.assertEqual(review.invoice_ids, bill)
        self.assertFalse(review.snapshot['bank_execution_certified'])
        self.assertFalse(review.snapshot['financial_ledger_created'])
        reviewed.action_close()
        self.assertEqual(fda.state, 'closed')
        self.assertEqual(self.env['account.move'].search_count([('company_id', '=', self.company.id)]), before)
        with self.assertRaises(AccessError):
            review.write({'snapshot_hash': 'forged'})
        with self.assertRaises(AccessError):
            review.unlink()

    def test_review_requires_exact_posted_bill_total(self):
        fda = self._fda(approve=True)
        self._bill_reference(fda, self._native_bill(amount=90))
        with self.assertRaises(UserError):
            self._as(fda, self.manager).action_record_accounting_review('Discrepant original total')
        self.assertEqual(fda.state, 'approved')
        self.assertFalse(fda.review_ids)

    def test_draft_bill_and_wrong_agent_rejected(self):
        fda = self._fda(approve=True)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._bill_reference(fda, self._native_bill(post=False))
        bill = self._native_bill(post=False)
        bill.partner_id = self.customer
        self.customer.with_company(self.company).property_account_payable_id = self.payable
        bill.action_post()
        with self.assertRaises(ValidationError):
            self._bill_reference(fda, bill)

    def test_maker_cannot_review_own_claim(self):
        fda = self._fda(approve=True)
        self._bill_reference(fda, self._native_bill())
        with self.assertRaises(AccessError):
            fda.action_record_accounting_review('Maker attempting independent review')

    def test_native_bill_change_requires_new_review(self):
        fda = self._fda(approve=True)
        bill = self._native_bill()
        self._bill_reference(fda, bill)
        reviewer = self._as(fda, self.manager)
        reviewer.action_record_accounting_review('Original posted native facts')
        bill.button_draft()
        with self.assertRaises(ValidationError):
            reviewer.action_close()
        self.assertEqual(fda.state, 'financial_review')

    def test_charge_rejects_nonfinite_and_boolean(self):
        pda = self._pda()
        for value in (True, float('nan'), float('inf')):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                pda.line_ids.write({'quantity': value})

    def test_charge_cannot_bind_an_unreadable_native_product(self):
        pda = self._pda()
        self.env['ir.rule'].create({'name': 'SP07 hidden native product',
            'model_id': self.env['ir.model']._get_id('product.product'),
            'domain_force': "[('id', '!=', %s)]" % self.product.id})
        self.assertFalse(self.product.with_user(self.maker).has_access('read'))
        with self.assertRaises(AccessError), self.cr.savepoint():
            pda.line_ids.write({'product_id': self.product.id})

    def test_source_port_agent_binding_cannot_change_after_approval(self):
        appointment = self._appointment(activate=True)
        with self.assertRaises(UserError):
            appointment.port_call_id.write({'agent_id': self.customer.id})

    def _native_payment(self, post=True):
        bank = self.env['account.journal'].create({'name': 'SP07 test native bank register',
            'code': 'S7N', 'type': 'bank', 'company_id': self.company.id})
        outstanding = self.env['account.account'].with_company(self.company).create({
            'name': 'SP07 test outstanding supplier payments', 'code': 'SP07OUT',
            'account_type': 'asset_current', 'reconcile': True, 'company_ids': [Command.set(self.company.ids)]})
        bank.outbound_payment_method_line_ids.payment_account_id = outstanding
        payment = self.env['account.payment'].with_company(self.company).create({
            'company_id': self.company.id, 'journal_id': bank.id, 'partner_id': self.agent.id,
            'payment_type': 'outbound', 'partner_type': 'supplier',
            'amount': 30, 'currency_id': self.company.currency_id.id})
        if post:
            payment.action_post()
        return payment

    def test_registered_advance_retains_native_facts_without_bank_claim(self):
        pda = self._pda(approve=True)
        payment = self._native_payment()
        ref = self._as(self.env['mg.port.agent.advance'], self.manager).create({
            'pda_id': pda.id, 'payment_id': payment.id, 'reference_reason': 'Native registered agent advance'})
        self.assertEqual(ref.snapshot['amount'], 30)
        self.assertFalse(ref.snapshot['bank_execution_certified'])
        self.assertEqual(ref.payment_id, payment)
        with self.assertRaises(AccessError):
            ref.unlink()

    def test_draft_payment_not_accepted_as_registered_advance(self):
        pda = self._pda(approve=True)
        payment = self._native_payment(post=False)
        with self.assertRaises(ValidationError):
            self._as(self.env['mg.port.agent.advance'], self.manager).create({
                'pda_id': pda.id, 'payment_id': payment.id, 'reference_reason': 'Unregistered payment'})

    def test_whole_native_bill_cannot_be_counted_in_two_claims(self):
        fda = self._fda(approve=True)
        bill = self._native_bill()
        self._bill_reference(fda, bill)
        another = self._as(self.env['mg.port.fda']).create({'pda_id': fda.pda_id.id,
            'contract_reference': 'SP07 second claim',
            'line_ids': [Command.create({'description': 'Second claimed service', 'quantity': 1, 'unit_price': 100})]})
        self._agency_approve(another)
        with self.assertRaises(IntegrityError), self.cr.savepoint(), mute_logger('odoo.sql_db'):
            self._bill_reference(another, bill)

    def test_independent_finance_cannot_review_hidden_native_bill(self):
        fda = self._fda(approve=True)
        bill = self._native_bill()
        ref = self._bill_reference(fda, bill)
        self.env['ir.rule'].create({'name': 'SP07 test hidden vendor bill',
            'model_id': self.env['ir.model']._get_id('account.move'),
            'domain_force': "[('id', '!=', %s)]" % bill.id})
        self.assertFalse(self._as(self.env['mg.port.invoice.reference'], self.manager).search([('id', '=', ref.id)]))
        with self.assertRaises(AccessError):
            self._as(fda, self.manager).action_record_accounting_review('Must not omit hidden posted bills')

    def test_financial_review_does_not_require_receivable_collection(self):
        fda = self._fda(approve=True)
        bill = self._native_bill()
        self.assertNotEqual(bill.payment_state, 'paid')
        self._bill_reference(fda, bill)
        self._as(fda, self.manager).action_record_accounting_review('Native payable remains outstanding')
        self._as(fda, self.manager).action_close()
        self.assertEqual(fda.state, 'closed')

    def test_port_service_fact_uses_retained_event_without_financial_approval(self):
        appointment = self._appointment()
        call = appointment.port_call_id
        now = fields.Datetime.now()
        event = self._as(self.env['mg.voyage.event']).create({
            'name': 'Actual pilot on board', 'port_call_id': call.id,
            'agency_event_kind': 'pilotage', 'agency_reference': 'Synthetic pilot statement',
            'occurred_at': now - timedelta(hours=1), 'service_end_at': now})
        self.assertEqual(event.voyage_id, call.voyage_id)
        self.assertEqual(event.location_id, call.port_id)
        self.assertEqual(event.create_uid, self.maker)
        self.assertEqual(appointment.state, 'draft')
        with self.assertRaises(AccessError):
            event.write({'note': 'Rewritten actual service'})
        with self.assertRaises(AccessError):
            event.unlink()

    def test_nor_fact_and_service_time_order(self):
        call = self._appointment().port_call_id
        now = fields.Datetime.now()
        event = self._as(self.env['mg.voyage.event']).create({'name': 'NOR tendered',
            'port_call_id': call.id, 'agency_event_kind': 'nor', 'agency_reference': 'Actual NOR reference',
            'occurred_at': now})
        self.assertEqual(event.event_type, 'nor')
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._as(self.env['mg.voyage.event']).create({'name': 'Invalid towage clock',
                'port_call_id': call.id, 'agency_event_kind': 'towage', 'agency_reference': 'Clock discrepancy',
                'occurred_at': now, 'service_end_at': now - timedelta(hours=1)})
