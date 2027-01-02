from odoo import fields, models, api


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    cogs_origin_id = fields.Many2one(  # technical field used to keep track in the originating line of the anglo-saxon lines
        comodel_name="account.move.line",
        copy=False,
        index="btree_not_null",
    )

    def _compute_account_id(self):
        super()._compute_account_id()
        for line in self:
            if not line.move_id.is_purchase_document():
                continue
            if not line._eligible_for_stock_account():
                continue
            fiscal_position = line.move_id.fiscal_position_id
            accounts = line.with_company(line.company_id).product_id.product_tmpl_id.get_product_accounts(fiscal_pos=fiscal_position)

            if line.product_id.valuation == 'real_time' and accounts['stock_valuation']:
                line.account_id = accounts['stock_valuation']

    @api.onchange('product_id')
    def _inverse_product_id(self):
        super(AccountMoveLine, self.filtered(lambda l: l.display_type != 'cogs'))._inverse_product_id()

    def _eligible_for_stock_account(self):
        self.ensure_one()
        if not self.product_id.is_storable:
            return False
        moves = self.sudo()._get_stock_moves()
        return all(not m._is_dropshipped() for m in moves)

    def _get_gross_unit_price(self):
        if self.product_uom_id.is_zero(self.quantity):
            return self.price_unit

        if self.discount != 100:
            if not any(t.price_include for t in self.tax_ids) and self.discount:
                price_unit = self.price_unit * (1 - self.discount / 100)
            else:
                price_unit = self.price_subtotal / self.quantity
        else:
            price_unit = self.price_unit

        return -price_unit if self.move_id.move_type == 'in_refund' else price_unit

    def _get_cogs_value(self):
        """ Get the COGS price unit in the product's default unit of measure.
        """
        self.ensure_one()

        # Use original invoice price_unit if there is one and product is not fifo
        if self.product_id.cost_method in ['standard', 'average']:
            original_lines = self._get_lines_from_original_invoice()
            original_line = original_lines and original_lines[0]
            if original_line:
                return original_line.price_unit

        if not self.product_id or self.product_uom_id.is_zero(self.quantity):
            return self.price_unit

        cogs_qty = self._get_cogs_qty()
        if moves := self._get_stock_moves().filtered(lambda m: m.state == 'done'):
            price_unit = moves._get_cogs_price_unit(cogs_qty)
        else:
            if self.product_id.cost_method in ['standard', 'average']:
                price_unit = self.product_id.standard_price
            else:
                price_unit = self.product_id._run_fifo(cogs_qty) / cogs_qty if cogs_qty else 0
        line_quantity_uom = self.product_uom_id._compute_quantity(self.quantity, self.product_id.uom_id)
        cogs_value = (price_unit * cogs_qty - self._get_posted_cogs_value()) / line_quantity_uom
        # The COGS of a credit note is signed when its lines are created
        return -cogs_value if self.move_id.move_type == 'out_refund' else cogs_value

    def _get_stock_moves(self):
        return self.env['stock.move']

    def _get_cogs_qty(self):
        self.ensure_one()
        return (
            self.product_uom_id._compute_quantity(self.quantity, self.product_id.uom_id)
            * (-1 if self.move_id.move_type == "out_refund" else 1)
        )

    def _get_posted_cogs_value(self):
        self.ensure_one()
        return 0

    def _filter_cogs_valuation_lines(self, cogs_lines):
        self.ensure_one()
        if not cogs_lines:
            return cogs_lines
        product_tmpl = self.product_id.product_tmpl_id
        result = self.env['account.move.line']
        for move, lines in cogs_lines.grouped('move_id').items():
            accounts = product_tmpl.with_company(move.company_id).get_product_accounts(fiscal_pos=move.fiscal_position_id)
            val_lines = lines.filtered(lambda line: line.account_id == accounts['stock_valuation'])
            if val_lines:
                result |= val_lines
                continue
            expense_account = accounts['expense'] or move.journal_id.default_account_id
            non_exp_lines = lines.filtered(lambda line: line.account_id != expense_account)
            if non_exp_lines and len(non_exp_lines) < len(lines):
                result |= non_exp_lines
                continue
            non_exp_group_lines = lines.filtered(lambda line: line.account_id.internal_group != 'expense')
            if non_exp_group_lines and len(non_exp_group_lines) < len(lines):
                result |= non_exp_group_lines
        return result

    def _get_lines_from_original_invoice(self):
        return self._filter_cogs_valuation_lines(
            self.move_id.reversed_entry_id.line_ids.filtered(
                lambda line: line.display_type == 'cogs' and line.product_id == self.product_id and
                line.product_uom_id == self.product_uom_id
            )
        )
