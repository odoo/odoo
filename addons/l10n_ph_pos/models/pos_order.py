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
            payment.payment_method_id.type == 'bank'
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
        # The cashier may have no access to accounting.
        payment_groups = [payment['metadata']['payments'].sudo()._l10n_ph_filter_can_withhold() for payment in payments]
        withholding_vals_list = self.sudo()._l10n_ph_prepare_withholding_vals(move, payment_groups)
        for extra_vals, pos_payments, withholding_lines in zip(extra_vals_list, payment_groups, withholding_vals_list):
            if withholding_lines:
                extra_vals.update({
                    'withhold': 'withhold_pay',
                    'withholding_line_ids': [Command.create(vals) for vals in withholding_lines],
                    'invoice_ids': [Command.set(move.ids)],
                    'l10n_ph_pos_payment_ids': [Command.set(pos_payments.ids)],
                })
        return extra_vals_list

    def _l10n_ph_get_withholding_bases(self, move):
        """ Compute the withholding taxes of each order, leaving out the ones of the products exchanged for other
        ones: nothing is paid back for them, so they don't reverse a withholding.

        The products refunded reverse no more than the share of their sale which was withheld.

        :param move: The invoice or session receipt being paid, giving its sign to the amounts.
        :return:     A tuple <base amount of each withholding tax of each order, highest base their payments can
                     withhold, base lines of these taxes, whether products were exchanged>.
        """
        AccountTax = self.env['account.tax']
        move_sign = 1 if move.is_inbound() else -1
        bases = {}
        limits = {}
        withholding_base_lines = []
        has_exchanged_taxes = False
        for order in self:
            lines = order.lines._l10n_ph_filter_withholding()
            base_lines = lines.with_context(pos_invoice_group_move_type=move.move_type)._prepare_base_lines_for_taxes_computation()
            for base_line in base_lines:
                base_line['calculate_withholding_taxes'] = True
            AccountTax._add_tax_details_in_base_lines(base_lines, order.company_id)
            order_bases = defaultdict(float)
            withheld_bases = defaultdict(float)
            for base_line in base_lines:
                refunded_order = base_line['record'].refunded_orderline_id.order_id
                withheld_share = refunded_order._l10n_ph_get_withheld_share(move) if refunded_order else 1.0
                for tax_data in base_line['tax_details']['taxes_data']:
                    if tax_data['tax'].is_withholding_tax:
                        order_bases[tax_data['tax']] += tax_data['raw_base_amount_currency']
                        withheld_bases[tax_data['tax']] += tax_data['raw_base_amount_currency'] * withheld_share

            order_amount = order.currency_id.round(sum(order.payment_ids.mapped('amount')))
            bases[order] = {tax: base for tax, base in order_bases.items() if base * move_sign * order_amount > 0}
            limits[order] = {tax: min(abs(base), abs(withheld_bases[tax])) for tax, base in bases[order].items()}
            exchanged_taxes = AccountTax.union(order_bases.keys() - bases[order].keys())
            if exchanged_taxes:
                has_exchanged_taxes = True
                for base_line in base_lines:
                    base_line['tax_ids'] = base_line['tax_ids'].flatten_taxes_hierarchy() - exchanged_taxes
            withholding_base_lines += base_lines
        return bases, limits, withholding_base_lines, has_exchanged_taxes

    def _l10n_ph_get_withholding_totals(self, base_lines, company):
        """ Return the withholding line values of the base lines for each of their withholding taxes. The
        lines of a tax booked on several accounts are merged on the account of the highest one, as each
        tax is split between the payments as a whole.
        """
        commands = self.env['account.payment.withholding.line']._prepare_withholding_lines_commands(
            base_lines=base_lines,
            company=company,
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

    def _l10n_ph_get_withheld_share(self, move):
        """ Return the share of the order paid by payments which withheld, or are to withhold when it's accounted.

        :param move: The invoice or session receipt being paid, already set or not on its orders.
        """
        self.ensure_one()
        payments = self.payment_ids.filtered('l10n_ph_withholding_payment_id')
        if self.account_move in (self.env['account.move'], move):
            payments |= self.payment_ids._l10n_ph_filter_can_withhold()
        order_amount = sum(self.payment_ids.mapped('amount'))
        return sum(payments.mapped('amount')) / order_amount if order_amount else 0.0

    def _l10n_ph_prepare_withholding_vals(self, move, payment_groups):
        """ Split the withholding taxes of the move between groups of PoS payments, each payment
        carrying the share of the withholding of its own order matching the share of the order it pays.

        The shares are rounded on the cumulative amount, so that they add up to the withholding of the
        move once all its orders are fully paid by these payments, and by the ones which already
        withheld on it.

        The payments opposite to the move, e.g. of a refund consolidated in an invoice, reverse a withholding:
        their amounts are positive too, their direction being the one of the payment.

        :param move:           The invoice or session receipt of the orders.
        :param payment_groups: A list of pos.payment recordsets.
        :return:               A list of withholding line values lists, one per group.
        """
        result = [[] for _group in payment_groups]
        currency = move.currency_id
        if move.country_code != 'PH' or currency != move.company_currency_id:
            return result

        bases, limits, base_lines, has_exchanged_taxes = self._l10n_ph_get_withholding_bases(move)
        if not any(bases.values()):
            return result

        order_amounts = {order: currency.round(sum(order.payment_ids.mapped('amount'))) for order in self}
        move_sign = 1 if move.is_inbound() else -1
        total_bases = defaultdict(float)
        for order_bases in bases.values():
            for tax, base in order_bases.items():
                total_bases[tax] += base
        if not has_exchanged_taxes:
            # The exchanged products are netted from the lines of the move: only use these lines without any.
            base_lines, _tax_lines = move._get_rounded_base_and_tax_lines()
        totals = self._l10n_ph_get_withholding_totals(base_lines, move.company_id)

        # Go on from the shares already withheld on the move, e.g. transferred from the receipt of another session.
        withheld_payments = self.payment_ids.filtered(lambda payment: move in payment.l10n_ph_withholding_payment_id.invoice_ids)
        withheld_lines = withheld_payments.l10n_ph_withholding_payment_id.withholding_line_ids
        payment_type = 'inbound' if move_sign > 0 else 'outbound'
        already_allocated = {
            tax: {
                fname: sum(line[fname] if line.payment_id.payment_type == payment_type else -line[fname] for line in lines)
                for fname in ('base_amount', 'amount')
            }
            for tax, lines in withheld_lines.grouped('tax_id').items()
        }

        paid_amounts = defaultdict(float)
        cumulated_bases = defaultdict(float)
        allocated = defaultdict(lambda: {'base_amount': 0.0, 'amount': 0.0}, already_allocated)
        for group, lines in zip([withheld_payments, *payment_groups], [None, *result]):
            for order, payments in group.grouped('pos_order_id').items():
                previous_amount = paid_amounts[order]
                paid_amounts[order] += sum(payments.mapped('amount'))
                for tax, base in bases[order].items():
                    # A payment above the amount of the order, its change given in cash, withholds no more than due.
                    previous_base, new_base = (
                        min(abs(base) * amount / order_amounts[order], limits[order][tax])
                        for amount in (previous_amount, paid_amounts[order])
                    )
                    paid_base = new_base - previous_base
                    cumulated_bases[tax] += paid_base if base > 0 else -paid_base

            if lines is None:
                continue
            sign = move_sign if sum(group.mapped('amount')) > 0 else -move_sign
            for tax, vals in totals.items():
                shares = {
                    fname: currency.round(vals[fname] * cumulated_bases[tax] / total_bases[tax]) - allocated[tax][fname]
                    for fname in ('base_amount', 'amount')
                }
                # Left to the next payments when too small to be withheld, or opposite to the payment.
                if currency.compare_amounts(sign * shares['base_amount'], 0.0) <= 0:
                    continue
                for fname, share in shares.items():
                    allocated[tax][fname] += share
                lines.append({**vals, **{fname: currency.round(sign * share) for fname, share in shares.items()}})
        return result
