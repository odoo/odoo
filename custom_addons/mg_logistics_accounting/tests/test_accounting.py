from copy import deepcopy
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestLogisticsAccounting(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids += cls.env.ref('mg_logistics_core.group_logistics_manager')
        cls.env.user.group_ids += cls.env.ref('sales_team.group_sale_manager')
        cls.env.user.group_ids += cls.env.ref('purchase.group_purchase_manager')
        cls.origin = cls.env['mg.location'].create({
            'name': 'Accounting Origin', 'code': 'AC-OR', 'country_id': cls.env.ref('base.tr').id,
        })
        cls.destination = cls.env['mg.location'].create({
            'name': 'Accounting Destination', 'code': 'AC-DS', 'country_id': cls.env.ref('base.tr').id,
        })
        cls.shipment = cls.env['mg.shipment'].create({
            'partner_id': cls.partner_a.id, 'origin_id': cls.origin.id,
            'destination_id': cls.destination.id,
        })
        cls.other_shipment = cls.shipment.copy()

    def _entry(self, shipment=None):
        return self.env['account.move'].create({
            'date': fields.Date.today(), 'journal_id': self.company_data['default_journal_misc'].id,
            'mg_shipment_id': (shipment or self.shipment).id,
            'line_ids': [
                Command.create({'name': 'Freight revenue', 'account_id': self.company_data['default_account_revenue'].id, 'credit': 200}),
                Command.create({'name': 'Trip service', 'account_id': self.company_data['default_account_expense'].id, 'debit': 60}),
                Command.create({'name': 'Counterpart', 'account_id': self.company_data['default_account_receivable'].id, 'partner_id': self.partner_a.id, 'debit': 140}),
            ],
        })

    def test_report_uses_only_posted_pnl_and_preserves_line_allocation(self):
        posted = self._entry()
        cost_line = posted.line_ids.filtered(lambda line: line.account_id.account_type.startswith('expense'))
        cost_line.mg_shipment_id = self.other_shipment
        posted.action_post()
        draft = self._entry()
        wizard = self.env['mg.logistics.profitability'].create({'company_id': self.env.company.id})
        report = wizard.action_open_report()
        lines = self.env['account.move.line'].search(report['domain'])
        self.assertEqual(lines.move_id, posted)
        self.assertNotIn(draft, lines.move_id)
        self.assertEqual(sum(lines.mapped('mg_revenue')), 200)
        self.assertEqual(sum(lines.mapped('mg_cost')), 60)
        self.assertEqual(sum(lines.mapped('mg_margin')), 140)
        self.assertEqual(cost_line.mg_shipment_id, self.other_shipment)
        self.assertFalse(posted.line_ids.filtered(lambda line: line.account_id.account_type == 'asset_receivable').mg_shipment_id)

    def test_posted_dimensions_and_derived_measures_cannot_be_forged(self):
        move = self._entry()
        move.action_post()
        with self.assertRaises(UserError):
            move.write({'mg_shipment_id': self.other_shipment.id})
        with self.assertRaises(UserError):
            move.line_ids[:1].write({'mg_shipment_id': self.other_shipment.id})
        with self.assertRaises(AccessError):
            move.line_ids[:1].write({'mg_margin': 999999})

    def test_operations_role_does_not_grant_accounting_access(self):
        operator = new_test_user(self.env, login='mg_accounting_operator', groups='mg_logistics_core.group_logistics_user')
        with self.assertRaises(AccessError):
            self.env['mg.logistics.profitability'].with_user(operator).create({'company_id': self.env.company.id})
        with self.assertRaises(AccessError):
            self.env['account.move.line'].with_user(operator).search([])

    def test_sale_grouping_and_line_metadata_use_standard_invoice_paths(self):
        self.product_a.invoice_policy = 'order'
        order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id, 'mg_shipment_id': self.shipment.id,
            'order_line': [Command.create({'product_id': self.product_a.id, 'product_uom_qty': 1, 'price_unit': 200})],
        })
        self.assertIn('mg_shipment_id', order._get_invoice_grouping_keys())
        self.assertEqual(order._prepare_invoice()['mg_shipment_id'], self.shipment.id)
        self.assertEqual(order.order_line._prepare_invoice_line()['mg_shipment_id'], self.shipment.id)
        order.action_confirm()
        invoices = order._create_invoices()
        self.assertEqual(len(invoices), 1)
        self.assertEqual(invoices.mg_shipment_id, self.shipment)
        self.assertEqual(invoices.invoice_line_ids.mg_shipment_id, self.shipment)
        with self.assertRaises(UserError):
            order._create_invoices()
        self.assertEqual(order.invoice_ids, invoices)

    def test_purchase_line_keeps_its_source_dimension_in_consolidation(self):
        self.product_a.purchase_method = 'purchase'
        order = self.env['purchase.order'].create({
            'partner_id': self.partner_a.id, 'mg_shipment_id': self.shipment.id,
            'order_line': [Command.create({'product_id': self.product_a.id, 'product_qty': 1, 'price_unit': 60})],
        })
        self.assertEqual(order.order_line._prepare_account_move_line()['mg_shipment_id'], self.shipment.id)
        # PO header grouping remains standard; each resulting bill line is tagged.
        self.assertNotIn('mg_shipment_id', order._prepare_invoice())
        other_order = order.copy({'mg_shipment_id': self.other_shipment.id})
        orders = order | other_order
        orders.button_confirm()
        orders.action_create_invoice()
        self.assertEqual(len(orders.invoice_ids), 1)
        invoice = orders.invoice_ids
        self.assertFalse(invoice.mg_shipment_id)
        self.assertEqual(invoice.invoice_line_ids.mg_shipment_id, self.shipment | self.other_shipment)

    def test_cross_company_dimension_is_rejected_even_for_multi_company_user(self):
        company = self.env['res.company'].create({'name': 'MG Accounting Other Company'})
        self.env.user.company_ids += company
        foreign_origin = self.env['mg.location'].with_company(company).create({
            'name': 'Other Origin', 'code': 'OTHER-OR', 'company_id': company.id,
            'country_id': self.env.ref('base.tr').id,
        })
        foreign_destination = self.env['mg.location'].with_company(company).create({
            'name': 'Other Destination', 'code': 'OTHER-DS', 'company_id': company.id,
            'country_id': self.env.ref('base.tr').id,
        })
        foreign_shipment = self.env['mg.shipment'].with_company(company).create({
            'company_id': company.id, 'partner_id': self.partner_a.id,
            'origin_id': foreign_origin.id, 'destination_id': foreign_destination.id,
        })
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env['purchase.order'].with_context(allowed_company_ids=[self.env.company.id, company.id]).create({
                'partner_id': self.partner_a.id, 'company_id': self.env.company.id,
                'mg_shipment_id': foreign_shipment.id,
            })

    def test_sp05_voyage_close_requires_posted_gl_and_preserves_review_history(self):
        # This module also supports the standalone legacy logistics profile;
        # the extra integration assertion applies when the maritime bridge is
        # actually installed, rather than introducing a reverse dependency.
        if 'mg.voyage.close' not in self.env:
            self.skipTest('SP05 voyage control is not installed in this profile.')
        company = self.env.company
        vessel_type = self.env['mg.vessel.type'].create({
            'name': 'Accounting closure vessel type', 'company_id': company.id,
            'minimum_crew': 0, 'block_critical_maintenance': False})
        vessel = self.env['mg.vessel'].create({
            'name': 'SP05 accounting closure vessel', 'code': 'SP05-GL-CLOSE',
            'company_id': company.id, 'vessel_type_id': vessel_type.id,
            'operational_state': 'available'})
        start = fields.Datetime.now() - timedelta(days=1)
        voyage = self.env['mg.voyage'].create({
            'company_id': company.id, 'currency_id': company.currency_id.id,
            'vessel_id': vessel.id, 'origin_id': self.origin.id,
            'destination_id': self.destination.id,
            'planned_start': start, 'planned_end': start + timedelta(days=5),
            'voyage_type': 'ballast'})
        leg = self.env['mg.voyage.leg'].create({
            'voyage_id': voyage.id, 'origin_id': self.origin.id,
            'destination_id': self.destination.id,
            'planned_start': voyage.planned_start, 'planned_end': voyage.planned_end})
        approver = new_test_user(self.env, login='sp05_gl_approver',
            groups='mg_logistics_core.group_logistics_user', company_id=company.id,
            company_ids=[Command.set(company.ids)])
        self.env['mg.approval.policy'].create({
            'name': 'SP05 accounting closure approval', 'company_id': company.id,
            'model_id': self.env['ir.model']._get_id('mg.voyage'), 'minimum_amount': 0,
            'approver_ids': [Command.set(approver.ids)]})
        voyage.action_plan()
        voyage.action_submit()
        voyage.with_user(approver).action_approve()
        voyage.action_ready()
        voyage.action_start()
        departure = voyage.actual_start
        leg.action_start()
        leg.action_complete()
        voyage.action_complete()
        voyage.action_financial_review()
        voyage.write({'financial_review_note': 'Native GL reviewed',
                      'close_note': 'Synthetic operational review complete'})
        self.env.user.group_ids += self.env.ref('account.group_account_readonly')
        with self.assertRaisesRegex(UserError, 'posted income or expense'), self.cr.savepoint():
            voyage.action_close()
        self.assertEqual(voyage.state, 'financial_review')
        self.assertFalse(voyage.close_ids)
        move = self.env['account.move'].create({
            'date': fields.Date.today(),
            'journal_id': self.company_data['default_journal_misc'].id,
            'mg_voyage_id': voyage.id,
            'line_ids': [
                Command.create({'name': 'Synthetic voyage revenue',
                    'account_id': self.company_data['default_account_revenue'].id,
                    'credit': 200}),
                Command.create({'name': 'Synthetic voyage cost',
                    'account_id': self.company_data['default_account_expense'].id,
                    'debit': 200}),
            ]})
        with self.assertRaisesRegex(UserError, 'draft journal entries'), self.cr.savepoint():
            voyage.action_close()
        self.assertFalse(voyage.close_ids)
        move.action_post()
        self.assertEqual(move.state, 'posted')
        voyage.action_close()
        self.assertEqual(voyage.state, 'closed')
        closed = voyage.close_ids
        self.assertEqual(len(closed), 1)
        self.assertEqual(closed.kind, 'administrative_close')
        self.assertEqual(closed.actor_id, self.env.user)
        self.assertEqual(closed.source_request_id, voyage.approval_request_id)
        original_snapshot = deepcopy(closed.snapshot)
        original_hash = closed.snapshot_hash
        voyage.write({'reopen_reason': 'Synthetic follow-up review'})
        voyage.action_reopen()
        self.assertEqual(voyage.state, 'financial_review')
        records = self.env['mg.voyage.close'].search([('voyage_id', '=', voyage.id)])
        reopened = records.filtered(lambda record: record.kind == 'reopen')
        self.assertEqual(len(records), 2)
        self.assertEqual(len(reopened), 1)
        self.assertEqual(records[:1], reopened)
        self.assertGreater(reopened.id, closed.id)
        self.assertEqual(reopened.actor_id, self.env.user)
        self.assertEqual(reopened.note, 'Synthetic follow-up review')
        self.assertEqual(records.filtered(lambda record: record.kind == 'administrative_close'), closed)
        self.assertEqual(closed.snapshot, original_snapshot)
        self.assertEqual(closed.snapshot_hash, original_hash)
        self.assertEqual(voyage.actual_start, departure)
        self.assertEqual(move.state, 'posted')
