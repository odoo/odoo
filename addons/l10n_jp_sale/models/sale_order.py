# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    l10n_jp_closing_date = fields.Date(
        string="Closing Date",
        compute='_compute_l10n_jp_closing_date',
        store=True,
        init_storage=lambda model: None,
        help="Date from which this order is billed on the summary invoice of its customer.",
    )
    l10n_jp_missed_closing = fields.Boolean(
        string="Missed Closing",
        compute='_compute_l10n_jp_closing_warnings',
        help="This order is still to invoice, although a closing date of its customer has passed since its own.",
    )
    l10n_jp_delivered_after_closing = fields.Boolean(
        string="Delivered After Closing",
        compute='_compute_l10n_jp_closing_warnings',
        help="Part of this order was delivered after the last closing date of its customer, and is left for the next summary invoice.",
    )

    @api.depends(
        'country_code', 'date_order', 'state', 'invoice_status', 'order_line.qty_to_invoice',
        # Dates that can be corrected afterwards: 'delivery_date' follows the transfers in 'sale_stock'.
        'delivery_date', 'order_line.analytic_line_ids.date',
        'partner_invoice_id.commercial_partner_id.l10n_jp_closing_day_ids',
    )
    def _compute_l10n_jp_closing_date(self):
        today = fields.Date.context_today(self.with_context(tz='Asia/Tokyo'))
        for order in self:
            if order.country_code != 'JP' or order.state == 'cancel' or order.invoice_status == 'invoiced':
                continue
            date_order = fields.Date.context_today(order.with_context(tz='Asia/Tokyo'), order.date_order)
            partner = order.partner_invoice_id.commercial_partner_id
            next_date = max(date_order, today)
            closing_date = min((date for date in partner._l10n_jp_get_closing_dates(next_date) if date >= next_date), default=False)
            # Go back to the first closing date by which something could be invoiced, like 'invoice_status' in core.
            lines = order.order_line.filtered(lambda line: line.qty_to_invoice and not line.is_downpayment)
            lines = lines.filtered(lambda line: line._can_be_invoiced_alone()) or lines
            while closing_date and order.invoice_status == 'to invoice':
                previous_date = max(date for date in partner._l10n_jp_get_closing_dates(closing_date) if date < closing_date)
                if previous_date < date_order or not any(line._l10n_jp_get_qty_to_invoice(previous_date) for line in lines):
                    break
                closing_date = previous_date
            order.l10n_jp_closing_date = closing_date

    @api.depends('l10n_jp_closing_date', 'invoice_status', 'order_line.qty_to_invoice')
    def _compute_l10n_jp_closing_warnings(self):
        for order in self:
            last_closing_date = order.invoice_status == 'to invoice' and order._l10n_jp_get_last_closing_date()
            order.l10n_jp_missed_closing = last_closing_date and order.l10n_jp_closing_date < last_closing_date
            order.l10n_jp_delivered_after_closing = last_closing_date and any(
                line.qty_to_invoice != line._l10n_jp_get_qty_to_invoice(last_closing_date) for line in order.order_line
            )

    def _l10n_jp_get_last_closing_date(self):
        """Return the last closing date of the customer up to today, or False if this order isn't closed yet."""
        self.ensure_one()
        today = fields.Date.context_today(self.with_context(tz='Asia/Tokyo'))
        if not self.l10n_jp_closing_date or self.l10n_jp_closing_date > today:
            return False
        closing_dates = self.partner_invoice_id.commercial_partner_id._l10n_jp_get_closing_dates(today)
        return max((date for date in closing_dates if date <= today), default=False)

    def _create_invoices(self, final=False, grouped=False):
        # EXTENDS 'sale'
        # Core would merge the orders closed by now with the others of the same customer.
        orders_by_closing_date = self.grouped(lambda order: order._l10n_jp_get_last_closing_date())
        open_orders = orders_by_closing_date.pop(False, self.browse())
        start_date = self.env.context.get('timesheet_start_date')
        end_date = self.env.context.get('timesheet_end_date')
        # In sudo like the invoices of core, which a salesperson can post.
        moves = self.env['account.move'].sudo()
        for closing_date, orders in orders_by_closing_date.items():
            for line in orders.order_line:
                line.qty_to_invoice = line._l10n_jp_get_qty_to_invoice(closing_date)
            # A timesheet period picked by the user stops at the closing date too.
            period_end = min(end_date or closing_date, closing_date)
            if start_date or end_date:
                orders.order_line._recompute_qty_to_invoice(start_date, period_end)
            closed_orders = orders.with_context(raise_if_nothing_to_invoice=False, timesheet_end_date=period_end)
            moves += super(SaleOrder, closed_orders)._create_invoices(final=final, grouped=grouped)
        open_orders = open_orders.with_context(raise_if_nothing_to_invoice=not moves and self.env.context.get('raise_if_nothing_to_invoice', True))
        moves += super(SaleOrder, open_orders)._create_invoices(final=final, grouped=grouped)
        # What the closing date or the timesheet period left out is still to invoice.
        self.filtered('l10n_jp_closing_date').order_line._compute_qty_to_invoice()
        return moves

    def _prepare_invoice(self):
        """
        Core dates an invoice when it is posted and sends it to the delivery address of its order.
        A Japanese summary invoice (締め請求書) is dated at the closing date of its period, as payment
        terms count from it, and bills the orders delivered to any address of the customer.
        """
        # EXTENDS 'sale'
        invoice_vals = super()._prepare_invoice()
        if closing_date := self._l10n_jp_get_last_closing_date():
            invoice_vals.update({
                'invoice_date': closing_date,
                'partner_shipping_id': self.partner_invoice_id.id,
            })
        return invoice_vals
