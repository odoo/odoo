"""MyInvois with the PoS: the consolidated invoices of PoS orders, the e-invoices of single PoS orders.

The lines of a consolidated invoice of PoS orders are grouped by `myinvois.document` (see
`_get_rounded_base_lines`): only the amount paid in advance changes.
"""
from odoo.addons.l10n_my_edi.tools.ubl_format import (
    MYINVOIS_UBL,
    MyInvoisMonetaryTotal,
    MyInvoisPreparation,
)


class PosMyInvoisPreparation(MyInvoisPreparation):

    def _add_paid_amount_vals(self, builder, vals):
        """ A consolidated invoice of PoS orders is paid by the orders. """
        super()._add_paid_amount_vals(builder, vals)
        pos_orders = vals['myinvois_document'].pos_order_ids
        if pos_orders:
            vals.update({
                'total_paid_amount': sum(order.amount_paid / order.currency_rate for order in pos_orders),
                'total_paid_amount_currency': sum(pos_orders.mapped('amount_paid')),
            })


class PosMyInvoisMonetaryTotal(MyInvoisMonetaryTotal):

    def _amount_paid(self, ctx):
        """ The e-invoice of a PoS order has no prepayment: the order is paid at the point of sale, the
        PayableAmount is the full amount of the invoice.
        """
        myinvois_document = ctx.vals['myinvois_document']
        if not myinvois_document._is_consolidated_invoice() and myinvois_document.invoice_ids.pos_order_ids:
            return 0
        return super()._amount_paid(ctx)


MYINVOIS_POS_UBL = MYINVOIS_UBL.derive(
    code='myinvois_my_pos',
    sections={'monetary_total': PosMyInvoisMonetaryTotal()},
    preparation=PosMyInvoisPreparation(),
)
