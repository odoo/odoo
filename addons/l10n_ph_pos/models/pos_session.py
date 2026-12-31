# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import Command, models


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
                # Posting the reversal may have matched it with the customer account payments left open on the receipt.
                if payment['metadata']['payment_method_id'].type == 'bank' and not line.reconciled:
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
        reversed_lines = self.env['account.move.line'].sudo()
        if not pos_payments:
            return reversed_lines
        groups = pos_payments.grouped(lambda payment: payment.l10n_ph_withholding_payment_id.partner_id)
        withholding_vals_list = invoice.pos_order_ids._l10n_ph_prepare_withholding_vals(invoice, list(groups.values()))

        receivable = invoice.partner_id.property_account_receivable_id
        journal = self.env['account.journal'].sudo().search([
            *self.env['account.journal']._check_company_domain(invoice.company_id),
            ('type', '=', 'general'),
        ], limit=1)
        for (partner, partner_payments), withholding_lines in zip(groups.items(), withholding_vals_list):
            if not withholding_lines:
                continue
            is_refund = sum(partner_payments.mapped('amount')) < 0
            common_vals = {
                'withhold': 'withhold',
                'amount': sum(vals['amount'] for vals in withholding_lines),
                'currency_id': invoice.currency_id.id,
                'company_id': invoice.company_id.id,
                'journal_id': journal.id,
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
            # Net the withholding of the refunds consolidated in the invoice before paying it.
            withholding_moves = invoice.matched_payment_ids.filtered(lambda payment: payment.withhold == 'withhold').move_id
            for moves in (withholding_moves, withheld.move_id | invoice):
                moves.line_ids.filtered(
                    lambda line: line.account_id == receivable and not line.reconciled,
                ).with_context(skip_invoice_sync=True).reconcile()
            reversed_lines |= reversed_withheld.move_id.line_ids.filtered(lambda line: line.account_id == receivable)
        return reversed_lines
