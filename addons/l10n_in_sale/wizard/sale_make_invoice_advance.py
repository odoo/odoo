# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

from odoo import api, fields, models
from odoo.tools import float_compare


class SaleAdvancePaymentInv(models.TransientModel):
    _inherit = "sale.advance.payment.inv"

    l10n_in_warning = fields.Json(compute='_compute_l10n_in_warning')

    @api.depends(
        'sale_order_ids',
        'advance_payment_method',
        'deduct_down_payments',
        'consolidated_billing',
        'invoice_overages',
    )
    def _compute_l10n_in_warning(self):
        for wizard in self:
            warning = {}
            if flagged_orders := wizard._l10n_in_get_mixed_tax_orders(wizard.sale_order_ids._origin):
                if wizard.count > 1:
                    warning['l10n_in_mixed_tax_supply'] = {
                        'message': self.env._(
                            "Some of the selected orders contain both taxable and non-taxable items. Please create"
                            " separate invoices for the non-taxable items.",
                        ),
                        'level': 'warning',
                        'action_text': self.env._("View Sales Orders"),
                        'action': {
                            'type': 'ir.actions.act_window',
                            'name': self.env._("Sales Orders"),
                            'res_model': 'sale.order',
                            'views': [(False, 'list'), (False, 'form')],
                            'domain': [('id', 'in', flagged_orders.ids)],
                            'target': 'current',
                        },
                    }
                else:
                    warning['l10n_in_mixed_tax_supply'] = {
                        'message': self.env._(
                            "Taxable and non-taxable items cannot be combined in the same invoice for a registered"
                            " customer. Please create a separate invoice for the non-taxable items.",
                        ),
                        'level': 'warning',
                    }
            wizard.l10n_in_warning = warning

    def _l10n_in_get_mixed_tax_orders(self, orders):
        """ Return the orders whose future invoice would mix GST-taxable and exempt / nil rated / non-GST
        lines for a GST-registered customer.

        :param orders: the sale.order records to invoice (real records, not NewIds).
        :return: a sale.order recordset, subset of orders.
        """
        self.ensure_one()
        if self.advance_payment_method == 'downpayment' and len(orders) > 1:
            return self.env['sale.order']
        regular_gst_orders = orders.filtered(lambda order: (
                order.country_code == 'IN'
                and order.company_id.l10n_in_gst_registration_type == 'regular'
        ))
        # Only the customers of these orders are checked: the GSTIN check is not free.
        # SEZ supplies are left out: account.move._get_base_document_title titles an SEZ invoice "Tax Invoice"
        # even when it has exempt lines.
        b2b_treatments = set(self.env['account.move']._l10n_in_get_b2b_gst_treatments()) - {'special_economic_zone'}
        b2b_partners = regular_gst_orders.partner_invoice_id.filtered(
            lambda partner: partner._l10n_in_get_gst_treatment() in b2b_treatments,
        )
        eligible_orders = regular_gst_orders.filtered(lambda order: order.partner_invoice_id in b2b_partners)

        if not eligible_orders:
            return self.env['sale.order']

        order_lines = eligible_orders.order_line
        order_lines.fetch(['product_id', 'tax_ids'])
        if self.advance_payment_method == 'delivered':
            # Only read to skip combo parent lines: 'downpayment' mode does not use the product type.
            order_lines.product_id.fetch(['type'])

        kind_by_taxes = {}
        kinds_by_order = {}
        for order in eligible_orders:
            kinds = set()
            for taxes in self._l10n_in_get_invoice_tax_sets(order):
                # Classify each distinct set of taxes once for all the orders.
                if taxes not in kind_by_taxes:
                    kind_by_taxes[taxes] = taxes._l10n_in_classify_gst_supply()
                kinds.add(kind_by_taxes[taxes])
            kinds.discard(False)
            if kinds:
                kinds_by_order[order] = kinds

        if not {'taxable', 'exempt'} <= set().union(*kinds_by_order.values()):
            return self.env['sale.order']

        if self.advance_payment_method == 'delivered' and self.consolidated_billing and len(orders) > 1:
            # Group the orders as sale.order._create_invoices merges their invoices.
            grouping_keys = orders._get_invoice_grouping_keys()
            orders_by_key = defaultdict(lambda: self.env['sale.order'])
            for order in kinds_by_order:
                invoice_vals = order.with_company(order.company_id)._prepare_invoice()
                orders_by_key[tuple(invoice_vals.get(key) for key in grouping_keys)] |= order
            invoice_groups = orders_by_key.values()
        else:
            invoice_groups = list(kinds_by_order)

        mixed_orders = self.env['sale.order']
        for group_orders in invoice_groups:
            group_kinds = set().union(*(kinds_by_order[order] for order in group_orders))
            if {'taxable', 'exempt'} <= group_kinds:
                mixed_orders |= group_orders
        return mixed_orders

    def _l10n_in_get_invoice_tax_sets(self, order):
        """ Return the distinct sets of taxes of the invoice lines this wizard would create for the order.
        Display lines and combo parent lines (they become sections on the invoice) are left out.
        """
        self.ensure_one()
        if self.advance_payment_method == 'downpayment':
            return self._l10n_in_get_down_payment_tax_sets(order)

        return {
            line.tax_ids
            for line in self._l10n_in_get_invoiceable_lines(order)
            if not line.display_type and line.product_id.type != 'combo'
        }

    def _l10n_in_get_invoiceable_lines(self, order):
        """ Return the lines sale.order._get_invoiceable_lines will return for the order once the dialog's
        invoice_overages value is written on it (core only writes it when the dialog is saved).

        The order's invoice_overages and the quantities to invoice of its overage lines are replaced in the
        cache only, for the time of the call, so that core and the modules extending _get_invoiceable_lines
        (e.g. sale_subscription, which reads invoice_overages) still decide which lines are invoiced.
        Nothing is written on the order.
        """
        self.ensure_one()
        final = self.deduct_down_payments
        if not order.has_overages or self.invoice_overages == order.invoice_overages:
            return order._get_invoiceable_lines(final=final)

        # A cached value can only be replaced when it has no pending write.
        order.flush_recordset(['invoice_overages'])
        order.order_line.flush_recordset(['qty_to_invoice'])
        qty_by_line = self._l10n_in_get_overage_qty_to_invoice(order)
        overages_field = order._fields['invoice_overages']
        qty_field = self.env['sale.order.line']._fields['qty_to_invoice']
        current_overages = order.invoice_overages
        current_qty_by_line = {line: line.qty_to_invoice for line in qty_by_line}
        try:
            overages_field._update_cache(order, self.invoice_overages)
            for line, qty in qty_by_line.items():
                qty_field._update_cache(line, qty)
            return order._get_invoiceable_lines(final=final)
        finally:
            overages_field._update_cache(order, current_overages)
            for line, qty in current_qty_by_line.items():
                qty_field._update_cache(line, qty)

    def _l10n_in_get_overage_qty_to_invoice(self, order):
        """ Return the quantity to invoice of the overage lines of the order with the dialog's
        invoice_overages value instead of the order's one.

        Mirrors the overage branch of sale.order.line._compute_qty_to_invoice. A line whose current quantity
        to invoice differs from this rule (another module computes it differently) is left out.

        :return: a dict {sale.order.line: quantity to invoice}.
        """
        self.ensure_one()
        precision = self.env['decimal.precision'].precision_get('Product Unit')
        qty_by_line = {}
        for line in order.order_line:
            if (
                    line.state != 'sale'
                    or line.display_type
                    or line.product_id.type == 'combo'
                    or line.invoice_policy != 'order'
                    or not line.qty_overage
            ):
                continue
            current_base = line.qty_delivered if order.invoice_overages else line.product_uom_qty
            if float_compare(line.qty_to_invoice, current_base - line.qty_invoiced, precision_digits=precision):
                continue
            new_base = line.qty_delivered if self.invoice_overages else line.product_uom_qty
            qty_by_line[line] = new_base - line.qty_invoiced
        return qty_by_line

    def _l10n_in_get_down_payment_tax_sets(self, order):
        """ Return the sets of taxes of the down payment lines this wizard would create for the order.

        Same computation as in _create_invoices: one down payment line per set of taxes with a non-zero
        amount, without the taxes that cannot be discounted. The share does not change the sets of taxes,
        so the down payment is computed for 100 %.
        """
        self.ensure_one()
        company = order.company_id
        AccountTax = self.env['account.tax'].with_company(company)
        base_lines = [
            line._prepare_base_line_for_taxes_computation(quantity=line.product_uom_qty or line.qty_delivered)
            for line in order.order_line.filtered(lambda line: not line.display_type)
        ]
        AccountTax._add_tax_details_in_base_lines(base_lines, company)
        AccountTax._round_base_lines_tax_details(base_lines, company)
        down_payment_lines = AccountTax._prepare_down_payment_lines(
            base_lines=base_lines,
            company=company,
            amount_type='percent',
            amount=100.0,
            computation_key='l10n_in_down_payment',
        )
        return {base_line['tax_ids'] for base_line in down_payment_lines}

    def _prepare_invoice_values(self, order, so_line, accounts):
        res = super()._prepare_invoice_values(order, so_line, accounts)
        if order.l10n_in_reseller_partner_id:
            res['l10n_in_reseller_partner_id'] = order.l10n_in_reseller_partner_id
        return res
