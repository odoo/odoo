# Part of Odoo. See LICENSE file for full copyright and licensing details.

from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', '-at_install', 'post_install')
class TestJPSummaryInvoice(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('jp')
    def setUpClass(cls):
        cls.startClassPatcher(freeze_time('2026-11-17'))
        super().setUpClass()
        cls.env.user.group_ids |= cls.env.ref('sales_team.group_sale_salesman')
        cls.product_a.invoice_policy = 'order'
        cls.partner_a.l10n_jp_closing_day_ids = cls.env.ref('l10n_jp_sale.closing_day_15') + cls.env.ref('l10n_jp_sale.closing_day_end_of_month')
        cls.partner_b.l10n_jp_closing_day_ids = cls.env.ref('l10n_jp_sale.closing_day_25')

    def _create_orders(self, *dates_order, partner=None, **values):
        orders = self.env['sale.order']
        for date_order in dates_order:
            with freeze_time(date_order):
                order = self.env['sale.order'].create({
                    'partner_id': (partner or self.partner_a).id,
                    'order_line': [Command.create({'product_id': self.product_a.id})],
                    **values,
                })
                order.action_confirm()
            orders += order
        return orders

    def test_closing_date(self):
        self.env.user.tz = 'Europe/Brussels'
        orders = self._create_orders(
            '2026-11-10',
            '2026-11-15',
            # Still the 15th in Brussels, already the 16th in Japan.
            '2026-11-15 15:30:00',
        )
        self.assertRecordValues(orders, [
            {'l10n_jp_closing_date': fields.Date.to_date('2026-11-15')},
            {'l10n_jp_closing_date': fields.Date.to_date('2026-11-15')},
            {'l10n_jp_closing_date': fields.Date.to_date('2026-11-30')},
        ])

    def test_closing_date_foreign_company(self):
        self.env.company.account_fiscal_country_id = self.env.ref('base.be')
        self.assertFalse(self._create_orders('2026-11-10').l10n_jp_closing_date)

    def test_missed_closing(self):
        orders = (
            self._create_orders('2026-10-10', '2026-10-10', '2026-11-10', '2026-11-16')
            + self._create_orders('2026-10-20', partner=self.partner_b)
        )
        missed_order, invoiced_order = orders[:2]
        invoiced_order._create_invoices()
        self.assertEqual(orders.filtered('l10n_jp_missed_closing'), missed_order)

    def test_missed_closing_undated_quantity(self):
        # Core has no date for a typed delivered quantity: it is billed in full, and what is typed later isn't missed.
        service = self.env['product.product'].create({'name': "Service", 'type': 'service', 'invoice_policy': 'delivery', 'service_type': 'manual'})
        order = self._create_orders('2026-10-10', order_line=[Command.create({'product_id': service.id, 'product_uom_qty': 3})])
        order.order_line.qty_delivered = 2
        self.assertTrue(order.l10n_jp_missed_closing)
        invoice = order._create_invoices()
        self.assertRecordValues(invoice, [{'invoice_date': fields.Date.to_date('2026-11-15')}])
        self.assertEqual(invoice.invoice_line_ids.quantity, 2)
        order.order_line.qty_delivered = 3
        self.assertRecordValues(order, [{'l10n_jp_closing_date': fields.Date.to_date('2026-11-30'), 'l10n_jp_missed_closing': False}])

    def test_missed_closing_expenses(self):
        # Core has no delivery date for expenses either.
        self.product_a.invoice_policy = 'delivery'
        order = self._create_orders('2026-11-10', order_line=[Command.create({'product_id': self.product_a.id, 'is_expense': True})])
        plan = self.env['account.analytic.plan'].sudo().create({'name': "Plan"})
        expense = self.env['account.analytic.line'].sudo().create({
            'name': "Expense",
            plan._column_name(): plan.env['account.analytic.account'].create({'name': "Account", 'plan_id': plan.id}).id,
            'so_line': order.order_line.id,
            'unit_amount': 1,
            'product_uom_id': self.product_a.uom_id.id,
        })
        self.assertRecordValues(order._create_invoices(), [{'invoice_date': fields.Date.to_date('2026-11-15')}])
        expense.copy()
        self.assertRecordValues(order, [{
            'invoice_status': 'to invoice',
            'l10n_jp_closing_date': fields.Date.to_date('2026-11-30'),
            'l10n_jp_missed_closing': False,
        }])

    def test_summary_invoice(self):
        payment_term = self.env.ref(f'account.{self.env.company.id}_l10n_jp_payment_term_2nd_following_month_5')
        delivery_address = self.env['res.partner'].create({'name': "Delivery address", 'type': 'delivery', 'parent_id': self.partner_a.id})
        service = self.env['product.product'].create({'name': "Service", 'type': 'service', 'invoice_policy': 'delivery', 'service_type': 'manual'})
        orders = (
            self._create_orders('2026-10-10', payment_term_id=payment_term.id)
            + self._create_orders('2026-11-10', payment_term_id=payment_term.id, partner_shipping_id=delivery_address.id, order_line=[
                Command.create({'product_id': self.product_a.id}),
                Command.create({'product_id': service.id, 'product_uom_qty': 3}),
                Command.create({'name': "Free text", 'display_type': 'line_note'}),
            ])
        )
        orders.order_line.filtered(lambda line: line.product_id == service).qty_delivered = 1
        invoice = orders._create_invoices()
        self.assertRecordValues(invoice, [{'invoice_date': fields.Date.to_date('2026-11-15'), 'invoice_date_due': fields.Date.to_date('2027-01-05')}])
        self.assertEqual(invoice.invoice_line_ids.sale_line_ids, orders.order_line)
        self.assertEqual(invoice.invoice_line_ids.filtered(lambda line: line.product_id == service).quantity, 1)

    def test_summary_invoice_excludes_open_orders(self):
        closed_order, open_order = self._create_orders('2026-11-10', '2026-11-16')
        invoices = (closed_order + open_order)._create_invoices()
        self.assertEqual(invoices.filtered('invoice_date').invoice_line_ids.sale_line_ids.order_id, closed_order)
        # Only one of the two groups has something left to invoice.
        closed_order.order_line.product_uom_qty = 2
        self.assertEqual((closed_order + open_order)._create_invoices().invoice_line_ids.sale_line_ids.order_id, closed_order)
        open_order.order_line.product_uom_qty = 2
        self.assertEqual((closed_order + open_order)._create_invoices().invoice_line_ids.sale_line_ids.order_id, open_order)
        with self.assertRaises(UserError):
            (closed_order + open_order)._create_invoices()

    def test_summary_invoice_partial_and_reinvoice(self):
        order = self._create_orders('2026-11-10')
        with freeze_time('2026-11-12'):
            invoice_before_closing = order._create_invoices()
        self.assertFalse(invoice_before_closing.invoice_date)

        self.partner_a.l10n_jp_closing_day_ids = self.env.ref('l10n_jp_sale.closing_day_20')
        self.assertEqual(order.l10n_jp_closing_date, fields.Date.to_date('2026-11-15'))
        order.order_line.product_uom_qty = 2
        self.assertEqual(order.l10n_jp_closing_date, fields.Date.to_date('2026-11-20'))

        # After the new closing date
        with freeze_time('2026-11-21'):
            invoice_after_closing = order._create_invoices()
        self.assertEqual(invoice_after_closing.invoice_date, fields.Date.to_date('2026-11-20'))

    def test_summary_invoice_after_credit_note(self):
        order = self._create_orders('2026-11-10')
        invoice = order._create_invoices()
        invoice.action_post()
        invoice._reverse_moves(cancel=True)
        self.assertRecordValues(order._create_invoices(), [{'invoice_date': fields.Date.to_date('2026-11-15')}])

    def test_summary_invoice_down_payment(self):
        order = self._create_orders('2026-11-10')
        self._create_down_payment(order)
        self.assertEqual(order.invoice_ids.invoice_date, fields.Date.to_date('2026-11-15'))
        invoice = order._create_invoices(final=True)
        self.assertRecordValues(invoice, [{'invoice_date': fields.Date.to_date('2026-11-15'), 'amount_total': order.amount_total - 10}])

    def test_summary_invoice_line_without_product(self):
        order = self._create_orders('2026-11-10', order_line=[Command.create({'name': "Free text", 'price_unit': 100})])
        self.assertRecordValues(order._create_invoices(), [{'invoice_date': fields.Date.to_date('2026-11-15')}])

    def _create_down_payment(self, order):
        self.env['sale.advance.payment.inv'].with_context(active_model='sale.order', active_ids=order.ids).create({
            'advance_payment_method': 'downpayment',
            'amount': 10,
        }).create_invoices()
        order.invoice_ids.action_post()

    def _deliver(self, order, *dates):
        """Deliver one unit of the order on each of the given dates."""
        if self.env['ir.module.module']._get('sale_stock').state != 'installed':
            self.skipTest("sale_stock is not installed")
        for date in dates:
            with freeze_time(date):
                picking = order.sudo().picking_ids.filtered(lambda picking: picking.state != 'done')
                picking.move_ids.quantity = 1
                picking.with_context(skip_backorder=True).button_validate()

    def test_summary_invoice_deliveries(self):
        self.product_a.write({'type': 'consu', 'invoice_policy': 'delivery'})
        self.product_b.invoice_policy = 'order'
        delivered_after, delivered_across, monthly, ordered_and_delivered, other_customer = orders = (
            self._create_orders('2026-11-10')
            + self._create_orders('2026-11-10', order_line=[Command.create({'product_id': self.product_a.id, 'product_uom_qty': 2})])
            + self._create_orders('2026-10-20', order_line=[Command.create({'product_id': self.product_a.id, 'product_uom_qty': 3})])
            + self._create_orders('2026-11-10', order_line=[Command.create({'product_id': product.id}) for product in self.product_a + self.product_b])
            + self._create_orders('2026-10-20', partner=self.partner_b, order_line=[Command.create({'product_id': self.product_a.id, 'product_uom_qty': 2})])
        )
        self._deliver(monthly, '2026-10-25')
        with freeze_time('2026-11-01'):
            monthly._create_invoices()
        self._deliver(delivered_after, '2026-11-16')
        self._deliver(delivered_across, '2026-11-14', '2026-11-16')
        # Still the 15th in Brussels, already the 16th in Japan.
        self._deliver(monthly, '2026-11-14', '2026-11-15 15:30:00')
        self._deliver(ordered_and_delivered, '2026-11-16')
        self._deliver(other_customer, '2026-10-25', '2026-11-10')
        self.assertRecordValues(orders, [
            {'l10n_jp_closing_date': fields.Date.to_date('2026-11-30'), 'l10n_jp_delivered_after_closing': False},
            {'l10n_jp_closing_date': fields.Date.to_date('2026-11-15'), 'l10n_jp_delivered_after_closing': True},
            {'l10n_jp_closing_date': fields.Date.to_date('2026-11-15'), 'l10n_jp_delivered_after_closing': True},
            {'l10n_jp_closing_date': fields.Date.to_date('2026-11-15'), 'l10n_jp_delivered_after_closing': True},
            {'l10n_jp_closing_date': fields.Date.to_date('2026-10-25'), 'l10n_jp_delivered_after_closing': True},
        ])

        invoices = (orders - delivered_after)._create_invoices()
        self.assertRecordValues(invoices.sorted('invoice_date'), [
            {'partner_id': self.partner_b.id, 'invoice_date': fields.Date.to_date('2026-10-25')},
            {'partner_id': self.partner_a.id, 'invoice_date': fields.Date.to_date('2026-11-15')},
        ])
        ordered_line = ordered_and_delivered.order_line.filtered(lambda line: line.product_id == self.product_b)
        self.assertEqual(invoices.invoice_line_ids.sale_line_ids, (delivered_across + monthly + other_customer).order_line + ordered_line)
        self.assertEqual(set(invoices.invoice_line_ids.mapped('quantity')), {1})

        # What is left is on the next summary invoice, once.
        with freeze_time('2026-12-01'):
            self.env.invalidate_all()
            self.assertEqual(orders.mapped('invoice_status'), ['to invoice'] * 5)
            self.assertFalse(orders.filtered('l10n_jp_missed_closing'))
            invoices = orders._create_invoices()
            self.assertRecordValues(invoices.sorted('invoice_date'), [
                {'partner_id': self.partner_b.id, 'invoice_date': fields.Date.to_date('2026-11-25')},
                {'partner_id': self.partner_a.id, 'invoice_date': fields.Date.to_date('2026-11-30')},
            ])
            self.assertEqual(invoices.invoice_line_ids.sale_line_ids, orders.order_line - ordered_line)
            self.assertEqual(set(invoices.invoice_line_ids.mapped('quantity')), {1})
            with self.assertRaises(UserError):
                orders._create_invoices()

    def test_summary_invoice_corrected_delivery_date(self):
        self.product_a.write({'type': 'consu', 'invoice_policy': 'delivery'})
        order = self._create_orders('2026-11-10')
        self._deliver(order, '2026-11-16')
        self.assertEqual(order.l10n_jp_closing_date, fields.Date.to_date('2026-11-30'))
        # Core caches the quantity delivered at a date, which only depends on the delivered quantity.
        self.env.invalidate_all()
        order.sudo().picking_ids.date_done = '2026-11-14'
        self.assertEqual(order.l10n_jp_closing_date, fields.Date.to_date('2026-11-15'))

    def test_summary_invoice_lines_not_invoiced_alone(self):
        self.product_a.write({'type': 'consu', 'invoice_policy': 'delivery'})
        self.env.company.sale_discount_product_id = self.product_b
        self.product_b.write({'type': 'service', 'invoice_policy': 'order'})
        order = self._create_orders('2026-11-10', order_line=[
            Command.create({'product_id': self.product_a.id}),
            Command.create({'product_id': self.product_b.id, 'price_unit': -10}),
        ])
        with freeze_time('2026-11-16'):
            self._create_down_payment(order)
        self.assertEqual(order.invoice_ids.invoice_date, fields.Date.to_date('2026-11-16'))
        self._deliver(order, '2026-11-16')
        self.assertEqual(order.l10n_jp_closing_date, fields.Date.to_date('2026-11-30'))

    def test_summary_invoice_combo(self):
        self.product_a.write({'type': 'consu', 'invoice_policy': 'delivery'})
        combo = self.env['product.combo'].create({'name': "Combo", 'combo_item_ids': [Command.create({'product_id': self.product_a.id})]})
        combo_product = self.env['product.product'].create({'name': "Combo", 'type': 'combo', 'combo_ids': combo.ids})
        with freeze_time('2026-11-10'):
            order = self.env['sale.order'].create({'partner_id': self.partner_a.id, 'order_line': [Command.create({'product_id': combo_product.id})]})
            order.order_line = [Command.create({
                'product_id': self.product_a.id,
                'combo_item_id': combo.combo_item_ids.id,
                'linked_line_id': order.order_line.id,
            })]
            order.action_confirm()
        self._deliver(order, '2026-11-16')
        self.assertEqual(order.l10n_jp_closing_date, fields.Date.to_date('2026-11-30'))

    def test_summary_invoice_return(self):
        self.product_a.write({'type': 'consu', 'invoice_policy': 'delivery'})
        order = self._create_orders('2026-11-10')
        self._deliver(order, '2026-11-14')
        order._create_invoices()
        return_picking = order.sudo().picking_ids._create_return()  # noqa: OLS03028
        return_picking.move_ids.product_uom_qty = 1
        return_picking.action_assign()
        return_picking.button_validate()
        self.assertRecordValues(order, [{'invoice_status': 'to invoice', 'l10n_jp_closing_date': fields.Date.to_date('2026-11-30')}])
        with freeze_time('2026-12-01'):
            self.assertRecordValues(order._create_invoices(final=True), [{'move_type': 'out_refund', 'invoice_date': fields.Date.to_date('2026-11-30')}])

    def test_summary_invoice_timesheets(self):
        if self.env['ir.module.module']._get('sale_timesheet').state != 'installed':
            self.skipTest("sale_timesheet is not installed")
        project = self.env['project.project'].sudo().create({'name': "Project", 'allow_billable': True})  # noqa: OLS03001
        service = self.env['product.product'].create({
            'name': "Service",
            'type': 'service',
            'service_policy': 'delivered_timesheet',
            'service_tracking': 'task_global_project',
            'project_id': project.id,
            # Core then reads analytic lines, which a salesperson has no access to.
            'reinvoice_policy': 'cost',
        })
        salesperson = new_test_user(self.env, 'salesperson', groups='sales_team.group_sale_salesman')
        order, order_with_start, order_with_period = orders = self._create_orders(*['2026-11-10'] * 3, order_line=[Command.create({'product_id': service.id, 'product_uom_qty': 9})])
        other_order = self._create_orders('2026-11-10')
        (orders + other_order).sudo().user_id = salesperson
        employee = self.env['hr.employee'].sudo().create({'name': "Employee"})  # noqa: OLS03001
        self.env['account.analytic.line'].sudo().create([
            {'task_id': line.task_id.id, 'employee_id': employee.id, 'date': date, 'unit_amount': hours}
            for line in orders.order_line.sudo()
            for date, hours in (('2026-11-12', 1), ('2026-11-14', 2), ('2026-11-16', 4))
        ])

        self.env.invalidate_all()
        self.assertEqual(orders.with_user(salesperson).mapped('l10n_jp_delivered_after_closing'), [True, True, True])

        def create_invoice(order, **values):
            order = order.with_user(salesperson)
            wizard = order.env['sale.advance.payment.inv'].with_context(active_model='sale.order', active_ids=order.ids).create(values)
            invoice = wizard._create_invoices(order)
            return invoice.invoice_line_ids.quantity, sum(invoice.sudo().timesheet_ids.mapped('unit_amount'))

        # What the period picked by the user leaves out stays due.
        self.assertEqual(create_invoice(
            order + other_order,
            date_start_invoice_timesheet='2026-11-13',
            date_end_invoice_timesheet='2026-11-13',
        ), (1, 0))
        self.assertRecordValues(order, [{'l10n_jp_closing_date': fields.Date.to_date('2026-11-15')}])
        self.assertEqual(create_invoice(order), (3, 3))
        # The period stops at the closing date.
        self.assertEqual(create_invoice(order_with_start, date_start_invoice_timesheet='2026-11-13'), (2, 2))
        self.assertEqual(create_invoice(
            order_with_period,
            date_start_invoice_timesheet='2026-11-13',
            date_end_invoice_timesheet='2026-11-16',
        ), (2, 2))
        with freeze_time('2026-12-01'):
            self.assertEqual(create_invoice(order), (4, 4))
            self.assertEqual(create_invoice(order_with_period), (5, 5))

    def test_summary_invoice_milestones(self):
        if self.env['ir.module.module']._get('sale_project').state != 'installed':
            self.skipTest("sale_project is not installed")
        service = self.env['product.product'].create({'name': "Service", 'type': 'service', 'service_policy': 'delivered_milestones'})
        order = self._create_orders('2026-11-10', order_line=[Command.create({'product_id': service.id, 'product_uom_qty': 4})])
        project = self.env['project.project'].sudo().create({'name': "Project", 'allow_billable': True})  # noqa: OLS03001
        for date, percentage in (('2026-11-14', 0.25), ('2026-11-16', 0.5)):
            with freeze_time(date):
                self.env['project.milestone'].sudo().create({  # noqa: OLS03001
                    'name': "Milestone",
                    'project_id': project.id,
                    'sale_line_id': order.order_line.id,
                    'quantity_percentage': percentage,
                    'is_reached': True,
                })
                self.env.flush_all()
        self.assertRecordValues(order, [{'l10n_jp_closing_date': fields.Date.to_date('2026-11-15'), 'l10n_jp_delivered_after_closing': True}])
        invoice = order._create_invoices()
        self.assertRecordValues(invoice, [{'invoice_date': fields.Date.to_date('2026-11-15')}])
        self.assertEqual(invoice.invoice_line_ids.quantity, 1)
        self.assertRecordValues(order, [{'l10n_jp_closing_date': fields.Date.to_date('2026-11-30'), 'l10n_jp_missed_closing': False}])
        with freeze_time('2026-12-01'):
            self.assertEqual(order._create_invoices().invoice_line_ids.quantity, 2)
