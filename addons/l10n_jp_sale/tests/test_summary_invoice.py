# Part of Odoo. See LICENSE file for full copyright and licensing details.

from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import tagged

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
