# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, models

from odoo.addons.l10n_my_edi.tools.ubl_format import MYINVOIS_UBL


class AccountEdiXmlUBLMyInvoisMY(models.AbstractModel):
    """ The document of a `myinvois.document`, exported by MYINVOIS_UBL (see tools/ubl_format.py).

    * MyInvois API formats doc: https://sdk.myinvois.hasil.gov.my/documents
    """
    _name = 'account.edi.xml.ubl_myinvois_my'
    _inherit = 'account.edi.ubl'
    _description = "Malaysian implementation of ubl for the MyInvois portal"

    def _xml_format(self):
        return MYINVOIS_UBL

    def _export_myinvois_document(self, myinvois_document):
        """ The UBL document of `myinvois_document` and the errors preventing to send it. """
        fmt = self._xml_format()
        xml_content, ctx = self._xml_export(fmt, myinvois_document)
        return xml_content, {error for error in fmt.check(ctx).values() if error}

    # ----------------
    # Business methods
    # ----------------

    @api.model
    def _l10n_my_edi_get_refund_details(self, invoices):
        """
        Helper which returns the refunded document in case of out_refund/in_refund.
        In some cases, such as PoS, we could need a different logic than from the regular flow.
        :param invoices: The credit note for which we want to get the refunded document.
        :return: A tuple, where the first parameter indicates if this credit note is a refund and the second the credited/refunded document.
        """
        # We consider a credit note a refund if it is paid and fully reconciled with a payment or bank transaction.
        payment_terms = invoices.line_ids.filtered(lambda aml: aml.display_type == 'payment_term')
        counterpart_amls = payment_terms.reconciled_lines_ids
        counterpart_move_type = 'out_invoice' if invoices[0].move_type == 'out_refund' else 'in_invoice'
        has_payments = bool(counterpart_amls.move_id.filtered(lambda move: move.move_type != counterpart_move_type))
        # In practice, as a check on this is done when separating invoices for consolidation, checking all of them this way would be enough.
        is_paid = all(invoice.payment_state in ('in_payment', 'paid', 'reversed') for invoice in invoices)

        refunded_document = invoices.reversed_entry_id._get_active_myinvois_document()
        is_refund = is_paid and has_payments
        return is_refund, refunded_document

    @api.model
    def _l10n_my_edi_get_prepaid_amount(self, invoice):
        """ Compute the amount of the invoice that was genuinely paid in advance.

        LHDN only recognizes a reconciled payment as a deposit/prepayment if it was made strictly before the
        invoice date; a payment made on or after the invoice date is a regular settlement, not a prepayment.
        Additionally, LHDN never accepts a PayableAmount of 0, so a 100% advance payment must not be reported
        as a prepayment either: in that case, the full invoice amount is reported as payable instead.
        Credit/debit notes reconciled against the invoice are not prepayments.
        """
        if not invoice.invoice_date:
            return 0.0

        invoice_partials, exchange_diff_moves = invoice._get_reconciled_invoices_partials()
        prepaid_amount = sum(
            amount
            for partial, amount, aml in invoice_partials
            if (
                aml.move_id.id not in exchange_diff_moves
                and aml.move_id.move_type not in ('out_refund', 'in_refund')
                and aml.date and aml.date < invoice.invoice_date
            )
        )
        if invoice.currency_id.compare_amounts(prepaid_amount, invoice.amount_total) >= 0:
            return 0.0
        return prepaid_amount
