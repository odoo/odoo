# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    expense_id = fields.Many2one('hr.expense', string='Expense')
    expense_ids = fields.One2many(
        comodel_name='hr.expense',
        inverse_name='sale_order_line_id',
        string='Expenses',
        readonly=True,
    )

    @api.depends('is_expense')
    def _compute_purchase_price(self):
        expense_lines = self.filtered('expense_id')
        for line in expense_lines:
            expense = line.expense_id
            product_cost = expense.untaxed_amount_currency
            if expense.product_id.reinvoice_policy != 'cost':
                product_cost /= (expense.quantity or 1.0)
            line.purchase_price = line._convert_to_sol_currency(product_cost, expense.currency_id)

        return super(SaleOrderLine, self - expense_lines)._compute_purchase_price()

    def _prepare_qty_delivered(self):
        # EXTENDS sale
        expense_lines = self.filtered(
            lambda line: (
                line.is_expense
                and line.product_id.reinvoice_policy == 'cost'
                and line.analytic_line_ids.move_line_id.expense_id
            )
        )
        delivered_qties = super(SaleOrderLine, self - expense_lines)._prepare_qty_delivered()

        for line in expense_lines:
            delivered_qties[line] = 1.0 if line.product_uom_qty else 0.0
        return delivered_qties
