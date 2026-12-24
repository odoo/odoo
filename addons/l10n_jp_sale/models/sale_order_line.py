# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def _l10n_jp_get_qty_to_invoice(self, closing_date):
        """Return the part of the quantity to invoice that was delivered by the given closing date."""
        self.ensure_one()
        if self.is_downpayment:
            return self.qty_to_invoice
        if self.product_id.type == 'combo':
            combo_items = self.linked_line_ids.filtered('combo_item_id')
            return self.qty_to_invoice if any(item._l10n_jp_get_qty_to_invoice(closing_date) for item in combo_items) else 0
        # A salesperson may not have access to analytic lines, nor to the invoices of their colleagues.
        line_sudo = self.sudo()
        if self.invoice_policy == 'order' or self.qty_delivered_method not in ('stock_move', 'timesheet', 'milestones'):
            # No delivery date: what is left after an invoice of this closing date came later.
            is_billed = line_sudo.invoice_lines.move_id.filtered_domain([
                ('move_type', '=', 'out_invoice'),
                ('state', '!=', 'cancel'),
                ('payment_state', '!=', 'reversed'),
                ('invoice_date', '>=', closing_date),
            ])
            return 0 if is_billed else self.qty_to_invoice
        qty_delivered = line_sudo.with_context(accrual_entry_date=closing_date, tz='Asia/Tokyo').qty_delivered_at_date
        # Between nothing and what core would invoice, which is negative after a return.
        return self.product_uom_id.round(sorted((0, self.qty_to_invoice, qty_delivered - self.qty_invoiced))[1])
