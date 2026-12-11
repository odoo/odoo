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
