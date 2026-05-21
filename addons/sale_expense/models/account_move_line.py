# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models, Command


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    def _sale_can_be_reinvoice(self):
        """ determine if the generated analytic line should be reinvoiced or not.
            For Expense flow, if the product has a 'reinvoice policy' and a Sales Order is set on the expense, then we will reinvoice the AAL
        """
        self.ensure_one()
        if self.expense_id:  # expense flow is different from vendor bill reinvoice flow
            return (
                self.expense_id.product_id.reinvoice_policy in {'sales_price', 'cost'}
                and self.expense_id.sale_order_id
                and self.display_type == 'product'
            )
        return super()._sale_can_be_reinvoice()

    def _get_so_mapping_from_expense(self):
        mapping_from_expense = {}
        for move_line in self.filtered(lambda move_line: move_line.expense_id):
            mapping_from_expense[move_line.id] = move_line.expense_id.sale_order_id or None
        return mapping_from_expense

    def _sale_determine_order(self):
        # EXTENDS sale
        # For move lines created from expense, we override the normal behavior.
        mapping_from_invoice = super()._sale_determine_order()
        mapping_from_invoice.update(self._get_so_mapping_from_expense())
        return mapping_from_invoice

    def _sale_prepare_sale_line_values(self, order, price):
        # EXTENDS sale
        # Force cost-based reinvoiced expenses to a quantity of 1, unit price represents the full expense amount.
        res = super()._sale_prepare_sale_line_values(order, price)
        if self.expense_id:
            res.update({
                'name': self.name,
                'expense_id': self.expense_id.id,
                'expense_ids': [Command.set(self.expense_id.ids)],
                'analytic_distribution': self.analytic_distribution,
            })
            if self.expense_id.product_id.reinvoice_policy == 'cost':
                price_unit = self.company_currency_id._convert(
                    self.balance,
                    order.currency_id,
                    order.company_id,
                    self.date,
                )
                res.update({
                    'product_uom_qty': 1,
                    'price_unit': price_unit,
                    'purchase_price': price_unit,
                })
            elif self.expense_id.product_id.reinvoice_policy == 'sales_price' and self.expense_id.product_id.standard_price:
                res.update({
                    'product_uom_qty': self.expense_id.quantity,
                })
        return res

    def _sale_create_reinvoice_sale_line(self):
        # EXTENDS sale
        # We force each reinvoiced expense to be on their own sale order line,
        # else we cannot properly edit the quantities if the user manually override anything
        expensed_lines = self.filtered('expense_id')
        res = super(AccountMoveLine, self - expensed_lines)._sale_create_reinvoice_sale_line()
        res.update(super(AccountMoveLine, expensed_lines.with_context({'force_split_lines': True}))._sale_create_reinvoice_sale_line())
        return res
