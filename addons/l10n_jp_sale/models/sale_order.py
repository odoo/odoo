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
        compute='_compute_l10n_jp_missed_closing',
        help="This order is still to invoice, although a closing date of its customer has passed since its own.",
    )

    @api.depends('country_code', 'date_order', 'partner_invoice_id.commercial_partner_id.l10n_jp_closing_day_ids')
    def _compute_l10n_jp_closing_date(self):
        for order in self:
            if order.country_code != 'JP' or order.state == 'cancel' or order.invoice_status == 'invoiced':
                continue
            date_order = fields.Date.context_today(order.with_context(tz='Asia/Tokyo'), order.date_order)
            closing_dates = order.partner_invoice_id.commercial_partner_id._l10n_jp_get_closing_dates(date_order)
            order.l10n_jp_closing_date = min((date for date in closing_dates if date >= date_order), default=False)

    @api.depends('l10n_jp_closing_date', 'invoice_status')
    def _compute_l10n_jp_missed_closing(self):
        today = fields.Date.context_today(self.with_context(tz='Asia/Tokyo'))
        for order in self:
            closing_dates = order.partner_invoice_id.commercial_partner_id._l10n_jp_get_closing_dates(today)
            order.l10n_jp_missed_closing = order.invoice_status == 'to invoice' and order.l10n_jp_closing_date and any(
                order.l10n_jp_closing_date < date <= today for date in closing_dates
            )

    def _create_invoices(self, final=False, grouped=False):
        # EXTENDS 'sale'
        # Core would merge the orders closed by now with the others of the same customer.
        today = fields.Date.context_today(self.with_context(tz='Asia/Tokyo'))
        closed_orders, open_orders = self.partitioned(lambda order: order.l10n_jp_closing_date and order.l10n_jp_closing_date <= today)
        if not closed_orders or not open_orders:
            return super()._create_invoices(final=final, grouped=grouped)
        moves = super(SaleOrder, closed_orders.with_context(raise_if_nothing_to_invoice=False))._create_invoices(final=final, grouped=grouped)
        open_orders = open_orders.with_context(raise_if_nothing_to_invoice=not moves and self.env.context.get('raise_if_nothing_to_invoice', True))
        return moves + super(SaleOrder, open_orders)._create_invoices(final=final, grouped=grouped)

    def _prepare_invoice(self):
        """
        Core dates an invoice when it is posted and sends it to the delivery address of its order.
        A Japanese summary invoice (締め請求書) is dated at the closing date of its period, as payment
        terms count from it, and bills the orders delivered to any address of the customer.
        """
        # EXTENDS 'sale'
        invoice_vals = super()._prepare_invoice()
        today = fields.Date.context_today(self.with_context(tz='Asia/Tokyo'))
        if self.l10n_jp_closing_date and self.l10n_jp_closing_date <= today:
            closing_dates = self.partner_invoice_id.commercial_partner_id._l10n_jp_get_closing_dates(today)
            invoice_vals.update({
                'invoice_date': max(date for date in closing_dates if date <= today),
                'partner_shipping_id': self.partner_invoice_id.address_get(['delivery'])['delivery'],
            })
        return invoice_vals
