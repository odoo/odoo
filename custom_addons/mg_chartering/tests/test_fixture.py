"""Charter approval protects the real quotation across all native Sales paths."""
from datetime import timedelta
from math import inf, nan

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from .common import CharterFixture


@tagged('post_install', '-at_install')
class TestCharterFixture(CharterFixture, AccountTestInvoicingCommon):
    def test_real_opportunity_quote_and_contract_reach_native_sale_confirmation(self):
        lead = self._lead()
        quote = self._quote(lead=lead)
        fixture = self._fixture(quote=quote, lead_id=lead.id)
        self.assertEqual(fixture.amount, 200)
        self.assertEqual(fixture.currency_id, quote.currency_id)
        self.assertEqual(fixture.partner_id, quote.partner_id)
        self.assertEqual(quote.opportunity_id, lead)
        self.assertEqual(quote.mg_charter_fixture_id, fixture)
        self._fix_fixture(fixture)
        self.assertEqual(quote.state, 'sale')
        self.assertEqual(fixture.approval_request_id.status, 'approved')
        self.assertTrue(fixture.approval_request_id.decision_ids)
        self.assertFalse(quote.invoice_ids, 'Fixing a fixture must not create a second invoice path.')

    def test_submit_and_fix_require_explicit_independent_authority(self):
        fixture = self._fixture()
        fixture.action_submit()
        with self.assertRaises(UserError):
            fixture.action_approve()
        self.assertEqual(fixture.state, 'pending')
        self._as(fixture, self.approver).action_approve()
        with self.assertRaises(AccessError):
            fixture.action_fix()
        self.assertEqual(fixture.sale_order_id.state, 'draft')
        self._as(fixture, self.manager).action_fix()
        self.assertEqual(fixture.sale_order_id.state, 'sale')

    def test_no_policy_never_defaults_to_commercial_authority(self):
        fixture = self._fixture()
        self.env['mg.approval.policy'].search([
            ('model_id.model', '=', 'mg.charter.fixture'), ('company_id', '=', self.company.id)
        ]).write({'active': False})
        with self.assertRaises(UserError):
            fixture.action_submit()
        self.assertEqual(fixture.state, 'draft')

    def test_unapproved_quote_cannot_confirm_through_native_sale_action(self):
        fixture = self._fixture()
        with self.assertRaises(UserError):
            self._as(fixture.sale_order_id, self.manager).action_confirm()
        self.assertEqual(fixture.sale_order_id.state, 'draft')
        self.assertEqual(fixture.state, 'draft')

    def test_native_sale_confirmation_requires_manager_even_after_approval(self):
        fixture = self._approve_fixture(self._fixture())
        with self.assertRaises(AccessError):
            fixture.sale_order_id.action_confirm()
        self._as(fixture.sale_order_id, self.manager).action_confirm()
        self.assertEqual(fixture.sale_order_id.state, 'sale')
        self.assertEqual(fixture.state, 'fixed')

    def test_native_sale_state_write_and_import_cannot_manufacture_confirmation(self):
        fixture = self._approve_fixture(self._fixture())
        quote = self._as(fixture.sale_order_id, self.manager).with_context(
            mg_skip_approval=True, mg_charter_confirmation=True, mg_charter_internal=True)
        with self.assertRaises(UserError):
            quote.write({'state': 'sale'})
        result = quote.browse().load(['id', 'state'], [[str(quote.id), 'sale']])
        self.assertTrue(result['messages'], 'The native import must report the protected state error.')
        self.assertEqual(quote.state, 'draft')
        self.assertEqual(fixture.state, 'approved')

    def test_fixture_workflow_and_context_defaults_cannot_forge_approval(self):
        quote = self._quote()
        fixture = self._as(self.env['mg.charter.fixture']).with_context(
            default_state='fixed', default_approval_valid=True,
            default_approval_vote_user_ids=[self.approver.id]).create({
                'sale_order_id': quote.id, 'vessel_ids': [Command.set(self.vessel.ids)],
                'laycan_from': self.laycan_from, 'laycan_to': self.laycan_to})
        self.assertEqual(fixture.state, 'draft')
        self.assertFalse(fixture.approval_valid)
        for values in ({'state': 'fixed'}, {'approval_valid': True}, {'approval_revision': 200}):
            with self.assertRaises(AccessError):
                self._as(fixture, self.manager).with_context(mg_skip_approval=True).write(values)
        with self.assertRaises(UserError):
            self._as(fixture, self.manager).action_fix()

    def test_customer_change_invalidates_quote_snapshot_and_preserves_old_decision(self):
        fixture = self._approve_fixture(self._fixture())
        request = fixture.approval_request_id
        snapshot, digest = request.snapshot, request.snapshot_hash
        new_customer = self.env['res.partner'].create({'name': 'SP04 revised charterer'})
        fixture.sale_order_id.write({'partner_id': new_customer.id})
        self.assertEqual(fixture.state, 'draft')
        self.assertFalse(fixture.approval_valid)
        self.assertEqual(request.status, 'invalidated')
        self.assertEqual(request.snapshot, snapshot)
        self.assertEqual(request.snapshot_hash, digest)
        self.assertTrue(request.decision_ids)
        self.assertEqual(fixture.partner_id, new_customer)
        with self.assertRaises(UserError):
            self._as(fixture, self.manager).action_fix()

    def test_quote_commercial_headers_are_part_of_the_authorized_snapshot(self):
        for values in ({'client_order_ref': 'Revised customer instruction'},
                       {'note': 'Revised freight terms'},
                       {'validity_date': self.laycan_to + timedelta(days=1)},
                       {'payment_term_id': self.pay_terms_b.id}):
            with self.subTest(field=next(iter(values))):
                fixture = self._approve_fixture(self._fixture())
                request = fixture.approval_request_id
                fixture.sale_order_id.write(values)
                self.assertEqual(fixture.state, 'draft')
                self.assertEqual(request.status, 'invalidated')

    def test_price_quantity_uom_discount_and_tax_edits_each_invalidate_approval(self):
        for values in ({'price_unit': 150}, {'product_uom_qty': 3},
                       {'product_uom_id': self.uom_dozen.id}, {'discount': 10},
                       {'tax_ids': [Command.set(self.company_data['default_tax_sale'].ids)]}):
            with self.subTest(field=next(iter(values))):
                fixture = self._approve_fixture(self._fixture())
                request = fixture.approval_request_id
                fixture.sale_order_id.order_line.write(values)
                self.assertEqual(fixture.state, 'draft')
                self.assertFalse(fixture.approval_valid)
                self.assertEqual(request.status, 'invalidated')

    def test_create_and_delete_native_quote_lines_invalidate_pending_authority(self):
        fixture = self._fixture()
        fixture.action_submit()
        original_request = fixture.approval_request_id
        line = self._as(self.env['sale.order.line']).create({
            'order_id': fixture.sale_order_id.id, 'product_id': self.product.id,
            'product_uom_qty': 1, 'price_unit': 10, 'tax_ids': [Command.clear()]})
        self.assertEqual(fixture.state, 'draft')
        self.assertEqual(original_request.status, 'invalidated')
        self._approve_fixture(fixture)
        second_request = fixture.approval_request_id
        line.unlink()
        self.assertEqual(fixture.state, 'draft')
        self.assertEqual(second_request.status, 'invalidated')

    def test_reapproval_uses_revised_quote_and_retains_original_submission(self):
        fixture = self._approve_fixture(self._fixture())
        previous = fixture.approval_request_id
        fixture.sale_order_id.order_line.write({'price_unit': 120})
        self._approve_fixture(fixture)
        current = fixture.approval_request_id
        self.assertNotEqual(previous, current)
        self.assertGreater(current.revision, previous.revision)
        self.assertNotEqual(current.snapshot_hash, previous.snapshot_hash)
        self.assertEqual(previous.status, 'invalidated')
        self.assertEqual(current.status, 'approved')
        self.assertEqual(fixture.amount, 240)
        self._as(fixture, self.manager).action_fix()

    def test_quote_binding_is_unique_and_cannot_be_reassigned_or_copied(self):
        fixture = self._fixture()
        other = self._quote()
        with self.assertRaises(UserError), self.cr.savepoint():
            self._fixture(quote=fixture.sale_order_id, agreement=False)
        with self.assertRaises(UserError):
            fixture.write({'sale_order_id': other.id})
        with self.assertRaises(UserError):
            fixture.copy()
        for quote in (fixture.sale_order_id, other):
            with self.assertRaises(AccessError):
                self._as(quote, self.manager).write({'mg_charter_fixture_id': fixture.id})
        copied = self._as(fixture.sale_order_id, self.manager).copy()
        self.assertFalse(copied.mg_charter_fixture_id)
        self.assertEqual(copied.state, 'draft')

    def test_sale_creation_cannot_forge_bridge_even_with_default_context(self):
        fixture = self._fixture()
        copied = self._as(self.env['sale.order'], self.manager).with_context(
            default_mg_charter_fixture_id=fixture.id).create({'partner_id': self.partner.id})
        self.assertFalse(copied.mg_charter_fixture_id)
        with self.assertRaises(AccessError):
            self._as(self.env['sale.order'], self.manager).create({
                'partner_id': self.partner.id, 'mg_charter_fixture_id': fixture.id})

    def test_native_sales_without_maritime_roles_keeps_standard_order_lifecycle(self):
        self.native_sales.write({'group_ids': [Command.link(self.env.ref('account.group_account_invoice').id)]})
        quote = self._quote(user=self.native_sales)
        quote.write({'note': 'Ordinary native quotation'})
        quote.action_confirm()
        self.assertEqual(quote.state, 'sale')
        invoice = quote._create_invoices()
        self.assertEqual(invoice.invoice_line_ids.sale_line_ids.order_id, quote)
        self.assertEqual(invoice.amount_total, 200)
        quote.action_cancel()
        self.assertEqual(quote.state, 'cancel')
        self.assertFalse(quote.read(['id'])[0].get('error'))

    def test_bound_line_cannot_be_reparented_to_a_different_native_quote(self):
        fixture = self._fixture()
        other_quote = self._quote()
        line = fixture.sale_order_id.order_line
        with self.assertRaises(UserError):
            line.write({'order_id': other_quote.id})
        self.assertEqual(line.order_id, fixture.sale_order_id)

    def test_fix_requires_activated_contract_covering_all_vessels_and_laycan(self):
        for values in ({'agreement_id': False},
                       {'laycan_from': self.end + timedelta(days=1),
                        'laycan_to': self.end + timedelta(days=2)},
                       {'vessel_ids': [Command.set((self.vessel | self.vessel_b).ids)]}):
            with self.subTest(changed=next(iter(values))):
                fixture = self._fixture()
                fixture.write(values)
                self._approve_fixture(fixture)
                with self.assertRaises(UserError):
                    self._as(fixture, self.manager).action_fix()
                self.assertEqual(fixture.sale_order_id.state, 'draft')

    def test_invalid_laycan_and_nonfinite_or_negative_cargo_are_rejected(self):
        quote = self._quote()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._fixture(quote=quote, agreement=False,
                laycan_from=self.laycan_to, laycan_to=self.laycan_from)
        for value in (-1, inf, nan):
            with self.subTest(cargo=value), self.assertRaises(ValidationError), self.cr.savepoint():
                self._fixture(quote=quote, agreement=False, cargo_tonnes=value)

    def test_financial_source_fields_are_readonly_to_import_and_orm_clients(self):
        fixture = self._fixture()
        for values in ({'amount': 1}, {'currency_id': self.company.currency_id.id},
                       {'partner_id': self.partner_b.id}, {'company_id': self.foreign_company.id}):
            with self.subTest(field=next(iter(values))), self.assertRaises(UserError):
                self._as(fixture, self.manager).write(values)
        self.assertEqual(fixture.amount, fixture.sale_order_id.amount_total)
        self.assertEqual(fixture.company_id, fixture.sale_order_id.company_id)

    def test_fixed_terms_and_native_commercial_lines_cannot_rewrite_approved_contract(self):
        fixture = self._fix_fixture(self._fixture())
        for record, values in ((fixture, {'cargo_tonnes': 900}),
                               (fixture.sale_order_id, {'partner_id': self.partner_b.id}),
                               (fixture.sale_order_id.order_line, {'price_unit': 1})):
            with self.subTest(model=record._name), self.assertRaises(UserError):
                self._as(record, self.manager).write(values)
        with self.assertRaises(UserError):
            self._as(fixture, self.manager).action_reset_approval()
        self.assertEqual(fixture.sale_order_id.state, 'sale')

    def test_cancel_requires_manager_and_is_terminal_for_quote_and_fixture(self):
        fixture = self._fix_fixture(self._fixture())
        with self.assertRaises(AccessError):
            fixture.sale_order_id.action_cancel()
        self._as(fixture, self.manager).action_cancel()
        self.assertEqual(fixture.state, 'cancelled')
        self.assertEqual(fixture.sale_order_id.state, 'cancel')
        with self.assertRaises(UserError):
            self._as(fixture, self.manager).action_reset_approval()
        with self.assertRaises(UserError):
            self._as(fixture.sale_order_id, self.manager).action_draft()
        with self.assertRaises(UserError):
            self._as(fixture, self.manager).action_fix()

    def test_native_invoice_generation_remains_single_authoritative_sales_path(self):
        fixture = self._fix_fixture(self._fixture())
        self.manager.write({'group_ids': [Command.link(self.env.ref('account.group_account_invoice').id)]})
        quote = self._as(fixture.sale_order_id, self.manager)
        invoices = quote._create_invoices()
        self.assertEqual(len(invoices), 1)
        self.assertEqual(invoices.invoice_line_ids.sale_line_ids.order_id, quote)
        self.assertEqual(invoices.amount_total, fixture.amount)
        with self.assertRaises(UserError):
            quote._create_invoices()
        self.assertEqual(quote.invoice_ids, invoices)

    def test_native_opportunity_is_captured_without_a_second_manual_link(self):
        lead = self._lead()
        fixture = self._fixture(quote=self._quote(lead=lead))
        self.assertEqual(fixture.lead_id, lead)
        self.assertEqual(fixture.sale_order_id.opportunity_id, lead)
        self.assertEqual(fixture.sale_order_id.action_mg_charter_fixture()['res_id'], fixture.id)

    def test_fixture_cannot_bind_a_different_or_shared_company_opportunity(self):
        lead, other = self._lead(), self._lead()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._fixture(quote=self._quote(lead=lead), lead_id=other.id)
        shared = self._lead()
        shared.write({'company_id': False})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._fixture(quote=self._quote(lead=shared))
        fixture = self._fixture(quote=self._quote(lead=lead))
        with self.assertRaises(UserError):
            fixture.write({'lead_id': other.id})
        with self.assertRaises(ValidationError):
            fixture.sale_order_id.write({'opportunity_id': other.id})
        self.assertEqual(fixture.lead_id, lead)

    def test_bound_native_invoice_counters_and_relations_cannot_be_forged(self):
        fixture = self._fix_fixture(self._fixture())
        self.manager.write({'group_ids': [Command.link(self.env.ref('account.group_account_invoice').id)]})
        quote = self._as(fixture.sale_order_id, self.manager)
        invoice = quote._create_invoices()
        line = quote.order_line
        for values in ({'qty_invoiced': 0}, {'qty_to_invoice': 2},
                       {'invoice_lines': [Command.clear()]}, {'qty_invoiced_posted': 0},
                       {'invoice_status': 'to invoice'}, {'untaxed_amount_invoiced': 0}):
            with self.subTest(field=next(iter(values))), self.assertRaises(AccessError):
                line.with_context(mg_charter_internal=True, sale_write_from_compute=True).write(values)
        for values in ({'invoice_ids': [Command.clear()]}, {'invoice_status': 'to invoice'},
                       {'amount_invoiced': 0}):
            with self.subTest(field=next(iter(values))), self.assertRaises(AccessError):
                quote.write(values)
        with self.assertRaises(UserError):
            quote._create_invoices()
        self.assertEqual(quote.invoice_ids, invoice)
        self.assertEqual(line.qty_invoiced, line.product_uom_qty)

    def test_binding_recomputes_native_counters_instead_of_trusting_prior_client_values(self):
        quote = self._quote()
        quote.order_line.write({'qty_invoiced': 999, 'qty_to_invoice': 999})
        fixture = self._fix_fixture(self._fixture(quote=quote))
        self.assertEqual(quote.order_line.qty_invoiced, 0)
        self.manager.write({'group_ids': [Command.link(self.env.ref('account.group_account_invoice').id)]})
        invoice = self._as(quote, self.manager)._create_invoices()
        self.assertEqual(invoice.invoice_line_ids.quantity, quote.order_line.product_uom_qty)
        self.assertEqual(invoice.amount_total, fixture.amount)

    def test_tax_master_change_after_fix_blocks_billing_under_stale_authority(self):
        quote = self._quote()
        tax = self.company_data['default_tax_sale'].copy({'name': 'SP04 changeable billing tax', 'amount': 10})
        quote.order_line.write({'tax_ids': [Command.set(tax.ids)]})
        fixture = self._fix_fixture(self._fixture(quote=quote))
        tax.write({'amount': 20})
        with self.assertRaises(UserError):
            self._as(quote, self.manager)._create_invoices()
        self.assertFalse(quote.invoice_ids)
        self.assertEqual(fixture.state, 'fixed')
        self.assertFalse(fixture._approval_is_valid())

    def test_post_fix_extra_tax_data_is_frozen_and_down_payment_fails_closed(self):
        fixture = self._fix_fixture(self._fixture())
        quote = self._as(fixture.sale_order_id, self.manager)
        with self.assertRaises(UserError):
            quote.order_line.write({'extra_tax_data': {'computation_key': 'unapproved'}})
        wizard = self._as(self.env['sale.advance.payment.inv'], self.manager).create({
            'sale_order_ids': [Command.set(quote.ids)],
            'advance_payment_method': 'percentage', 'amount': 25})
        original_lines = quote.order_line
        with self.assertRaises(UserError), self.cr.savepoint():
            wizard.with_context(mg_charter_internal=True, mg_allow_downpayment=True).create_invoices()
        self.assertEqual(quote.order_line, original_lines)
        self.assertFalse(quote.invoice_ids)

    def test_native_partial_billing_tracks_remaining_quantity_without_duplicate_full_invoice(self):
        fixture = self._fix_fixture(self._fixture())
        self.manager.write({'group_ids': [Command.link(self.env.ref('account.group_account_invoice').id)]})
        quote = self._as(fixture.sale_order_id, self.manager)
        first = quote._create_invoices()
        self._as(first.invoice_line_ids, self.manager).write({'quantity': 1})
        self.assertEqual(quote.order_line.qty_invoiced, 1)
        self.assertEqual(quote.order_line.qty_to_invoice, 1)
        second = quote._create_invoices()
        self.assertEqual(second.invoice_line_ids.quantity, 1)
        self.assertEqual((first | second).mapped('invoice_line_ids.sale_line_ids'), quote.order_line)
        self.assertEqual(sum((first | second).mapped('amount_total')), fixture.amount)
        with self.assertRaises(UserError):
            quote._create_invoices()

    def test_delivery_policy_does_not_expand_approved_contractual_billing_quantity(self):
        self.product.write({'invoice_policy': 'delivery'})
        fixture = self._fix_fixture(self._fixture())
        self.manager.write({'group_ids': [Command.link(self.env.ref('account.group_account_invoice').id)]})
        quote = self._as(fixture.sale_order_id, self.manager)
        quote.order_line.write({'qty_delivered': 3})
        self.assertEqual(quote.order_line.qty_to_invoice, 3)
        with self.assertRaises(UserError):
            quote._create_invoices()
        self.assertFalse(quote.invoice_ids)
        quote.order_line.write({'qty_delivered': 1})
        invoice = quote._create_invoices()
        self.assertEqual(invoice.invoice_line_ids.quantity, 1)
        quote.order_line.write({'qty_delivered': 0})
        with self.assertRaisesRegex(UserError, 'credit-note'):
            quote._create_invoices(final=True)
        quote.order_line.write({'qty_delivered': -1})
        with self.assertRaises(UserError):
            quote._create_invoices(final=True)
        self.assertEqual(quote.invoice_ids, invoice)

    def test_existing_invoice_history_cannot_receive_retrospective_fixture_authority(self):
        self.native_sales.write({'group_ids': [Command.link(self.env.ref('account.group_account_invoice').id)]})
        quote = self._quote(user=self.native_sales)
        quote.action_confirm()
        invoice = quote._create_invoices()
        quote.action_cancel()
        quote.action_draft()
        self.assertEqual(quote.state, 'draft')
        self.assertTrue(quote.order_line.invoice_lines)
        with self.assertRaisesRegex(UserError, 'without existing invoice history'), self.cr.savepoint():
            self._fixture(quote=quote, user=self.manager, agreement=False)
        self.assertEqual(quote.order_line.invoice_lines.move_id, invoice)

    def test_native_fiscal_refund_detection_rolls_back_the_draft_move_completely(self):
        self.product.write({'invoice_policy': 'delivery'})
        credit_product = self.env['product.product'].create({
            'name': 'SP04 approved commercial credit line', 'type': 'service',
            'invoice_policy': 'order', 'taxes_id': [Command.clear()],
            'property_account_income_id': self.company_data['default_account_revenue'].id,
            'property_account_expense_id': self.company_data['default_account_expense'].id})
        quote = self._quote()
        quote.write({'order_line': [Command.create({
            'name': credit_product.name, 'product_id': credit_product.id,
            'product_uom_id': credit_product.uom_id.id, 'product_uom_qty': 1,
            'price_unit': -50, 'tax_ids': [Command.clear()]})]})
        fixture = self._fix_fixture(self._fixture(quote=quote))
        self.manager.write({'group_ids': [Command.link(self.env.ref('account.group_account_invoice').id)]})
        with self.assertRaisesRegex(UserError, 'credit-note'):
            self._as(quote, self.manager)._create_invoices(final=True)
        self.assertFalse(quote.invoice_ids)
        self.assertFalse(quote.order_line.invoice_lines)
        self.assertEqual(sum(quote.order_line.mapped('qty_invoiced')), 0)
        self.assertEqual(fixture.state, 'fixed')


    def test_default_sequence_works_in_another_company_and_missing_configuration_fails_closed(self):
        installation_company = self.env.ref('base.main_company')
        self.assertNotEqual(self.company, installation_company)
        default_sequence = self.env.ref('mg_chartering.sequence_mg_charter_fixture')
        self.assertFalse(default_sequence.company_id)
        first = self._fixture(agreement=False)
        second = self._fixture(agreement=False)
        for fixture in (first, second):
            self.assertEqual(fixture.company_id, self.company)
            self.assertRegex(fixture.name, r'^FIX/%s/\d{5,}$' % fields.Date.today().year)
        self.assertNotEqual(first.name, second.name)
        # Configuration changes exist only inside this rolled-back test. Do not
        # disable unrelated standard Sales or other application sequences.
        quote = self._quote()
        with self.cr.savepoint():
            sequences = self.env['ir.sequence'].sudo().search([
                ('code', '=', 'mg.charter.fixture'),
                ('company_id', 'in', [False, self.company.id])])
            self.assertIn(default_sequence, sequences)
            sequences.write({'active': False})
            with self.assertRaisesRegex(UserError, 'Configure an available charter fixture sequence'):
                self._fixture(quote=quote, agreement=False)
            self.assertFalse(quote.mg_charter_fixture_id)
            self.assertFalse(self._as(self.env['mg.charter.fixture']).search([
                ('sale_order_id', '=', quote.id)]))
