# Part of Odoo. See LICENSE file for full copyright and licensing details.
from collections import defaultdict

from odoo import Command, models


class PosOrder(models.Model):
    _inherit = 'pos.order'

    def _get_payment_line_partner(self, payment, partner=None):
        # EXTENDS point_of_sale
        # The SAWT identifies the payor by its TIN: keep it on the payments of the session receipt.
        order = payment.pos_order_id
        if (
            not partner
            and payment.payment_method_id.type == 'bank'
            and order.company_id.country_code == 'PH'
            and order.partner_id.commercial_partner_id.vat
            and order.lines._l10n_ph_filter_withholding()
        ):
            return order.partner_id
        return super()._get_payment_line_partner(payment, partner)

    def _prepare_extra_payment_vals(self, move, payments):
        """ In the Philippines, the bank payments withhold and pay the withholding taxes of the orders
        they pay, so that they land on the SAWT.
        """
        # EXTENDS point_of_sale
        extra_vals_list = super()._prepare_extra_payment_vals(move, payments)
        no_payment = self.env['pos.payment']
        payment_groups = [
            payment['metadata']['payments']
            if payment['metadata']['payment_method_id'].type == 'bank' and not payment['metadata']['foreign_currency_id']
            else no_payment
            for payment in payments
        ]
        withholding_lines_list = self._l10n_ph_prepare_withholding_lines(move, payment_groups)
        for extra_vals, pos_payments, withholding_lines in zip(extra_vals_list, payment_groups, withholding_lines_list):
            if withholding_lines:
                extra_vals.update({
                    'withhold': 'withhold_pay',
                    'withholding_line_ids': [Command.create(vals) for vals in withholding_lines],
                    'invoice_ids': [Command.set(move.ids)],
                    'l10n_ph_pos_payment_ids': [Command.set(pos_payments.ids)],
                })
        return extra_vals_list

    def _l10n_ph_get_withholding_bases(self, move):
        """ Return the base amount of each withholding tax of each order, signed like the move. """
        AccountTax = self.env['account.tax']
        bases = {}
        for order in self:
            lines = order.lines._l10n_ph_filter_withholding()
            base_lines = lines.with_context(pos_invoice_group_move_type=move.move_type)._prepare_base_lines_for_taxes_computation()
            for base_line in base_lines:
                base_line['calculate_withholding_taxes'] = True
            AccountTax._add_tax_details_in_base_lines(base_lines, order.company_id)
            bases[order] = defaultdict(float)
            for base_line in base_lines:
                for tax_data in base_line['tax_details']['taxes_data']:
                    if tax_data['tax'].is_withholding_tax:
                        bases[order][tax_data['tax']] += tax_data['raw_base_amount_currency']
        return bases

    def _l10n_ph_get_withholding_totals(self, move):
        """ Return the withholding line values of the whole move for each of its withholding taxes. The
        lines of a tax booked on several accounts are merged on the account of the highest one, as each
        tax is split between the payments as a whole.
        """
        base_lines, _tax_lines = move._get_rounded_base_and_tax_lines()
        commands = self.env['account.payment.withholding.line']._prepare_withholding_lines_commands(
            base_lines=base_lines,
            company=move.company_id,
        )
        vals_per_tax = defaultdict(list)
        for _command, _record_id, vals in commands:
            vals_per_tax[self.env['account.tax'].browse(vals['tax_id'])].append(vals)

        totals = {}
        for tax, vals_list in vals_per_tax.items():
            main_vals = max(vals_list, key=lambda vals: vals['source_base_amount_currency'])
            totals[tax] = {
                'tax_id': tax.id,
                'name': main_vals['name'],
                'account_id': main_vals['account_id'],
                'analytic_distribution': main_vals['analytic_distribution'] if len(vals_list) == 1 else False,
                'base_amount': sum(vals['source_base_amount_currency'] for vals in vals_list),
                'amount': sum(vals['source_tax_amount_currency'] for vals in vals_list),
            }
        return totals

    def _l10n_ph_get_withholding_share_limit(self, move):
        """ Return the highest share of the order its payments can withhold: a refund doesn't reverse more
        than what the payments of the refunded order withheld, less what its previous refunds reversed.

        :param move: The invoice or session receipt being paid, already set or not on its orders.
        """
        self.ensure_one()
        refunded_order = self.refunded_order_id
        amount = sum(self.payment_ids.mapped('amount'))
        if not refunded_order or amount >= 0:
            return 1.0

        def get_withheld_amount(orders):
            # The orders not accounted yet are to withhold when they are.
            payments = orders.payment_ids.filtered(lambda payment: (
                payment.l10n_ph_withholding_payment_id
                or (payment.pos_order_id.account_move in (self.env['account.move'], move) and payment._l10n_ph_can_withhold())
            ))
            return abs(sum(payments.mapped('amount')))

        previous_refunds = refunded_order.lines.refund_orderline_ids.order_id.filtered(
            lambda order: order.id < self.id and order.state not in ('draft', 'cancel'),
        )
        withheld_amount = min(get_withheld_amount(refunded_order), abs(sum(refunded_order.payment_ids.mapped('amount'))))
        remaining_amount = max(withheld_amount - get_withheld_amount(previous_refunds), 0.0)
        return min(remaining_amount / abs(amount), 1.0)

    def _l10n_ph_prepare_withholding_lines(self, move, payment_groups):
        """ Split the withholding taxes of the move between groups of PoS payments, each payment
        carrying the share of the withholding of its own order matching the share of the order it pays.

        The shares are rounded on the cumulative amount, so that they add up to the withholding of the
        move once all its orders are fully paid by these payments, and by the ones which already
        withheld on it.

        :param move:           The invoice or session receipt of the orders.
        :param payment_groups: A list of pos.payment recordsets.
        :return:               A list of withholding line values lists, one per group.
        """
        result = [[] for _group in payment_groups]
        currency = move.currency_id
        if (
            move.country_code != 'PH'
            or currency != move.company_currency_id
            or currency.is_zero(move.withholding_total_amount_currency)
            or not any(payment_groups)
        ):
            return result

        # The cashier may have no access to accounting.
        orders = self.sudo()
        bases = orders._l10n_ph_get_withholding_bases(move)
        total_bases = defaultdict(float)
        for order_bases in bases.values():
            for tax, base in order_bases.items():
                total_bases[tax] += base
        totals = {
            tax: vals
            for tax, vals in orders._l10n_ph_get_withholding_totals(move.sudo()).items()
            if currency.compare_amounts(vals['base_amount'], 0.0) > 0 and total_bases[tax] > 0
        }

        # Go on from the shares already withheld on the move, e.g. transferred from the receipt of another session.
        withheld_payments = orders.payment_ids.filtered(lambda payment: move in payment.l10n_ph_withholding_payment_id.invoice_ids)
        withheld_lines = withheld_payments.l10n_ph_withholding_payment_id.withholding_line_ids
        already_allocated = {
            tax: {fname: sum(lines.mapped(fname)) for fname in ('base_amount', 'amount')}
            for tax, lines in withheld_lines.grouped('tax_id').items()
        }

        share_limits = {order: order._l10n_ph_get_withholding_share_limit(move) for order in orders}
        order_amounts = {order: sum(order.payment_ids.mapped('amount')) for order in orders}
        paid_amounts = defaultdict(float)
        cumulated_bases = defaultdict(float)
        allocated = defaultdict(lambda: {'base_amount': 0.0, 'amount': 0.0}, already_allocated)
        for group, lines in zip([withheld_payments, *payment_groups], [None, *result]):
            for order, payments in group.sudo().grouped('pos_order_id').items():
                if currency.is_zero(order_amounts[order]):
                    continue
                # A payment above the amount of the order, its change given in cash, withholds no more than due.
                share_before = min(paid_amounts[order] / order_amounts[order], share_limits[order])
                paid_amounts[order] += sum(payments.mapped('amount'))
                share_after = min(paid_amounts[order] / order_amounts[order], share_limits[order])
                for tax, base in bases[order].items():
                    cumulated_bases[tax] += base * (share_after - share_before)

            if lines is None:
                continue
            for tax, vals in totals.items():
                shares = {
                    fname: currency.round(vals[fname] * cumulated_bases[tax] / total_bases[tax]) - allocated[tax][fname]
                    for fname in ('base_amount', 'amount')
                }
                # Left to the next payments when too small to be withheld.
                if currency.compare_amounts(shares['base_amount'], 0.0) <= 0:
                    continue
                for fname, share in shares.items():
                    allocated[tax][fname] += share
                lines.append({**vals, **{fname: currency.round(share) for fname, share in shares.items()}})
        return result
