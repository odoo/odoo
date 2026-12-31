# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _create_invoices(self, *args, **kwargs):
        """ Set the created customer invoices as the related invoice of the deliveries they are issued for, which
        do not have one yet:
        - the delivered goods, for the quantities invoiced on delivery
        - the goods delivered or still to deliver, for the quantities invoiced on order, as the invoice can be
          issued before the delivery (the backorders then keep it)
        """
        invoices = super()._create_invoices(*args, **kwargs)
        for invoice in invoices.filtered(lambda move: move.move_type == 'out_invoice' and move.country_code == 'IN'):
            stock_moves = invoice.invoice_line_ids.sale_line_ids.move_ids.filtered(
                lambda stock_move: stock_move.location_dest_id.usage == 'customer' and (
                    stock_move.state == 'done'
                    or stock_move.state != 'cancel' and stock_move.sale_line_id.invoice_policy == 'order'
                )
            )
            stock_moves.picking_id.filtered(
                lambda picking: (
                    not picking.l10n_in_related_invoice_id
                    or picking.l10n_in_related_invoice_id.state == "cancel"
                ),
            ).l10n_in_related_invoice_id = invoice
        return invoices
