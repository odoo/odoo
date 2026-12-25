# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import Command, fields, models


class PosSession(models.Model):
    _inherit = 'pos.session'

    def _reconcile_partial_reversal_move(self, order, invoice, reversal_move):
        """ The receipt of the session closing already withheld the withholding taxes of the orders:
        move them to their invoice, and to its partner on the SAWT.
        """
        # EXTENDS point_of_sale
        reversed_withholding_lines = self._l10n_ph_transfer_withholding_to_invoice(order, invoice, reversal_move)
        if reversed_withholding_lines:
            # Only the bank payments withheld: the rest of the reversal must stay whole for super().
            reversal_lines = reversal_move.line_ids.filtered(
                lambda line: line.display_type == 'payment_term' and line.account_id == reversed_withholding_lines.account_id,
            ).sorted('id')
            # Reversal lines are created in the same order as the payments
            payments = order._prepare_account_move_line_data_for_payments(order.partner_id)
            for line, payment in zip(reversal_lines, payments):
                if payment['metadata']['payment_method_id'].type == 'bank':
                    reversed_withholding_lines |= line
            reversed_withholding_lines.with_context(skip_invoice_sync=True).reconcile()
        super()._reconcile_partial_reversal_move(order, invoice, reversal_move)

    def _l10n_ph_transfer_withholding_to_invoice(self, orders, invoice, reversal_move):
        """ Withhold on the invoice what the receipt withheld for the orders, and reverse it on the
        partner of the receipt.

        :return: The receivable lines of the reversed withholding, to reconcile with the reversal move.
        """
        # The cashier may have no access to accounting.
        pos_payments = orders.sudo().payment_ids.filtered('l10n_ph_withholding_payment_id').sorted('id')
        groups = pos_payments.grouped(lambda payment: payment.l10n_ph_withholding_payment_id.partner_id)
        withholding_lines_list = invoice.pos_order_ids._l10n_ph_prepare_withholding_lines(invoice, list(groups.values()))

        receivable = invoice.partner_id.property_account_receivable_id
        is_refund = invoice.move_type == 'out_refund'
        reversed_lines = self.env['account.move.line'].sudo()
        for (partner, partner_payments), withholding_lines in zip(groups.items(), withholding_lines_list):
            if not withholding_lines:
                continue
            common_vals = {
                'withhold': 'withhold',
                'partner_type': 'customer',
                'amount': sum(vals['amount'] for vals in withholding_lines),
                'currency_id': invoice.currency_id.id,
                'company_id': invoice.company_id.id,
                'journal_id': self._l10n_ph_get_withholding_journal(invoice.company_id).id,
                'date': fields.Date.context_today(self),
                'destination_account_id': receivable.id,
                'memo': reversal_move.ref,
                'withholding_line_ids': [Command.create(vals) for vals in withholding_lines],
            }
            withheld, reversed_withheld = self.env['account.payment'].sudo().create([
                {
                    **common_vals,
                    'payment_type': 'outbound' if is_refund else 'inbound',
                    'partner_id': invoice.partner_id.id,
                    'invoice_ids': [Command.set(invoice.ids)],
                    'l10n_ph_pos_payment_ids': [Command.set(partner_payments.ids)],
                },
                {
                    **common_vals,
                    'payment_type': 'inbound' if is_refund else 'outbound',
                    'partner_id': partner.id,
                    'invoice_ids': [Command.set(reversal_move.reversed_entry_id.ids)],
                },
            ])
            (withheld | reversed_withheld).action_post()
            (withheld.move_id | invoice).line_ids.filtered(
                lambda line: line.account_id == receivable and not line.reconciled,
            ).with_context(skip_invoice_sync=True).reconcile()
            reversed_lines |= reversed_withheld.move_id.line_ids.filtered(lambda line: line.account_id == receivable)
        return reversed_lines

    def _l10n_ph_get_withholding_journal(self, company):
        # The cashier may have no access to accounting.
        return self.env['account.journal'].sudo().search([
            *self.env['account.journal']._check_company_domain(company),
            ('type', '=', 'general'),
        ], limit=1)
