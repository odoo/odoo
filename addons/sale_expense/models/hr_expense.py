# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command, api, fields, models


class HrExpense(models.Model):
    _inherit = "hr.expense"

    sale_order_id = fields.Many2one(
        'sale.order',
        string='Reinvoice to',
        compute='_compute_sale_order_id',
        store=True,
        readonly=False,
        index='btree_not_null',
        tracking=True,
        # NOTE: only confirmed SO can be selected, but this domain in activated throught the name search with the `sale_expense_all_order`
        # context key. So, this domain is not the one applied.
        ui_domain="[('state', '=', 'sale')]",
        check_company=True,
        help="If the category has an expense policy, it will be reinvoiced on this sales order")
    sale_order_line_id = fields.Many2one(
        comodel_name='sale.order.line',
        compute='_compute_sale_order_id',
        store=True,
        readonly=True,
        index='btree_not_null',
    )
    can_be_reinvoiced = fields.Boolean("Can be reinvoiced", compute='_compute_can_be_reinvoiced')
    attach_receipts_to_invoice = fields.Boolean(
        string="Attach receipts to future customer invoices",
        copy=False,
        help="Attach the expense receipts to customer invoices generated later from the related sales order",
    )

    @api.depends('product_id.reinvoice_policy')
    def _compute_can_be_reinvoiced(self):
        for expense in self:
            expense.can_be_reinvoiced = expense.product_id.reinvoice_policy in ['sales_price', 'cost']

    @api.depends('can_be_reinvoiced')
    def _compute_sale_order_id(self):
        for expense in self.filtered(lambda e: not e.can_be_reinvoiced):
            expense.sale_order_id = False
            expense.sale_order_line_id = False

    @api.onchange('sale_order_id')
    def _onchange_sale_order_id(self):
        to_reset = self.filtered(lambda line: not self.env.is_protected(self._fields['analytic_distribution'], line))
        to_reset.invalidate_recordset(['analytic_distribution'])
        self.env.add_to_compute(self._fields['analytic_distribution'], to_reset)

    def _sale_expense_reset_sol_quantities(self):
        """
        Resets the quantity of a SOL created by a reinvoiced expense to 0 when the expense or its move is reset to an unfinished state

        Note: Resetting the qty_delivered will raise if the product is a storable product and sale_stock is installed,
              but it's fine as it doesn't make much sense to have a stored product in an expense.
        """
        self.check_access('write')
        # If we can edit the expense, we may not be able to edit the sol without sudoing.
        self.sudo().sale_order_line_id.write({
            'qty_delivered': 0.0,
            'product_uom_qty': 0.0,
            'expense_ids': [Command.clear()],
        })

    def _get_split_values(self):
        # EXTENDS hr_expense
        vals = super()._get_split_values()
        for split_value in vals:
            split_value['sale_order_id'] = self.sale_order_id.id
        return vals

    def _do_approve(self):
        # EXTENDS hr_expense
        # When posting expense, we need the analytic entries to be generated, because reinvoicing uses analytic accounts.
        # We then ensure the proper analytic acocunt is given in the distribution and if not,
        # we create an account and set the distribution to it.
        expenses_without_distribution = self.filtered(lambda expense: expense.sale_order_id and not expense.analytic_distribution)
        for sale_order, expenses in expenses_without_distribution.grouped('sale_order_id').items():
            # Sudo as approvers may neither read the sale orders nor create analytic accounts
            analytic_account_sudo = self.env['account.analytic.account'].sudo().create(sale_order.sudo()._prepare_analytic_account_data())
            expenses.analytic_distribution = {analytic_account_sudo.id: 100}
        return super()._do_approve()

    def _create_reinvoice_sale_order_line(self):
        expenses = self.filtered(lambda e: e.sale_order_id and not e.sale_order_line_id)
        virtual_lines = self.env['account.move.line']
        for expense in expenses:
            virtual_lines |= self.env['account.move.line'].new({
                'move_id': expense.account_move_id.id,
                'name': expense._get_move_line_name(),
                'product_id': expense.product_id.id,
                'product_uom_id': expense.product_uom_id.id,
                'quantity': 1.0,
                'balance': expense.untaxed_amount,
                'analytic_distribution': expense.analytic_distribution,
                'expense_id': expense.id,
            })
        analytic_line_vals = []
        for move_line in virtual_lines:
            analytic_line_vals += move_line._prepare_analytic_lines()
        if analytic_line_vals:
            self.check_access('write')
            self.env['account.analytic.line'].sudo().with_context(
                skip_analytic_sync=True
            ).create(analytic_line_vals)

    def action_open_sale_order(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'sale.order',
            'views': [(self.env.ref("sale.view_order_form").id, 'form')],
            'view_mode': 'form',
            'target': 'current',
            'name': self.sale_order_id.display_name,
            'res_id': self.sale_order_id.id,
        }
