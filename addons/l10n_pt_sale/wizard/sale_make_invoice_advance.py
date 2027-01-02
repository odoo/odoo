from odoo import models


class SaleAdvancePaymentInv(models.TransientModel):
    _inherit = 'sale.advance.payment.inv'

    def _create_invoices(self, sale_orders):
        # EXTENDS sale
        # Down payments do not go through `sale.order._create_invoices`, which issues the orders.
        if self.advance_payment_method != 'delivered':
            sale_orders.filtered(lambda so: so.state == 'sale')._l10n_pt_issue()
        return super()._create_invoices(sale_orders)

    def _prepare_down_payment_invoice_values(self, order, so_lines):
        # EXTENDS sale
        # A share of the discounted order: the invoice states no discount of its own.
        values = super()._prepare_down_payment_invoice_values(order, so_lines)
        if order.country_code == 'PT':
            values['l10n_pt_global_discount'] = 0.0
        return values
