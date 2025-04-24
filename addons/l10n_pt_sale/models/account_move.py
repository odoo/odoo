from odoo import models


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    def _l10n_pt_takes_global_discount(self):
        # EXTENDS l10n_pt_certification
        # A down payment, or its deduction, is a share of order lines already discounted.
        return super()._l10n_pt_takes_global_discount() and not self.is_downpayment

    def _l10n_pt_is_labelled(self):
        # EXTENDS l10n_pt_certification
        # A down payment is described in words ("Down payment of ...").
        return super()._l10n_pt_is_labelled() and not self.is_downpayment

    def _l10n_pt_get_non_positive_lines(self):
        # EXTENDS l10n_pt_certification
        # A final invoice deducts the down payments invoiced before as negative lines.
        return super()._l10n_pt_get_non_positive_lines().filtered(lambda line: not line.is_downpayment)


class AccountMove(models.Model):
    _inherit = "account.move"

    def _post(self, soft=True):
        # The down payment invoices a final invoice deducts have to be issued.
        final_invoices = self.filtered(lambda m: m._l10n_pt_country_ok() and m.move_type == 'out_invoice')
        deductions = final_invoices.invoice_line_ids.filtered(lambda line: line.is_downpayment and line.quantity < 0)
        (deductions._get_downpayment_lines().move_id - self)._l10n_pt_ensure_issued(self.env._("A final invoice"))
        # For `_l10n_pt_ensure_issued`: core reconciles the orders' online payments while posting.
        posted = super(AccountMove, self.with_context(l10n_pt_posting_move_ids=self.ids))._post(soft)
        return posted.with_env(self.env)

    def _l10n_pt_ensure_issued(self, needed_by):
        # EXTENDS l10n_pt_certification
        # An invoice reconciled by its own posting is settled by an online payment, which needs it issued.
        posting_ids = self.env.context.get('l10n_pt_posting_move_ids', ())
        self.filtered(lambda m: m.id in posting_ids and m.state == 'posted')._l10n_pt_issue()
        return super()._l10n_pt_ensure_issued(needed_by)

    def _l10n_pt_is_paid_at_issue(self):
        # EXTENDS l10n_pt_certification
        # An invoice-receipt is issued at the moment of payment (FAQ 0899): only when the online payment being
        # processed posts the invoice and covers it.
        if super()._l10n_pt_is_paid_at_issue():
            return True
        if not self.env.context.get('l10n_pt_issue_automatically'):
            return False
        # The payment of the transaction being processed is not created yet; one with a payment is older.
        transactions = self.transaction_ids.filtered(lambda tx: tx.state == 'done' and not tx.payment_id)
        total_paid = sum(
            tx.currency_id._convert(tx.amount, self.currency_id, self.company_id, self._l10n_pt_get_document_date())
            for tx in transactions
        )
        return bool(transactions) and self.currency_id.compare_amounts(total_paid, self.amount_total) >= 0
