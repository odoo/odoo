# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

from odoo import _, api, fields, models
from odoo.exceptions import UserError


SPLIT_METHOD = [
    ('equal', 'Equal'),
    ('by_quantity', 'By Quantity'),
    ('by_current_cost_price', 'By Current Cost'),
    ('by_weight', 'By Weight'),
    ('by_volume', 'By Volume'),
]


class StockLandedCost(models.Model):
    _name = 'stock.landed.cost'
    _description = 'Stock Landed Cost'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    def _default_account_journal_id(self):
        """Take the journal configured in the company, else fallback on the stock journal."""
        ProductCategory = self.env['product.category']
        return self.env.company.lc_journal_id or ProductCategory._fields['property_stock_journal'].get_company_dependent_fallback(ProductCategory)

    name = fields.Char(
        'Name', default=lambda self: _('New'),
        copy=False, readonly=True, tracking=True)
    date = fields.Date(
        'Date', default=fields.Date.context_today,
        copy=False, required=True, tracking=True)
    target_model = fields.Selection(
        [('picking', 'Transfers')], string="Apply On",
        required=True, default='picking',
        copy=False)
    picking_ids = fields.Many2many(
        'stock.picking', string='Transfers',
        copy=False)
    pickings_count = fields.Integer(compute='_compute_pickings_count')
    cost_lines = fields.One2many(
        'stock.landed.cost.lines', 'cost_id', 'Cost Lines',
        copy=True)
    valuation_adjustment_lines = fields.One2many(
        'stock.valuation.adjustment.lines', 'cost_id', 'Valuation Adjustments',)
    description = fields.Text(
        'Item Description')
    amount_total = fields.Monetary(
        'Total', compute='_compute_total_amount',
        store=True, tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('done', 'Posted'),
        ('cancel', 'Cancelled')], 'State', default='draft',
        copy=False, readonly=True, tracking=True)
    account_move_id = fields.Many2one(
        'account.move', 'Journal Entry',
        index='btree_not_null',
        copy=False, readonly=True)
    account_journal_id = fields.Many2one(
        'account.journal', 'Account Journal',
        required=True, default=lambda self: self._default_account_journal_id())
    company_id = fields.Many2one('res.company', string="Company", required=True, index=True, default=lambda self: self.env.company)
    vendor_bill_id = fields.Many2one(
        'account.move', 'Vendor Bill', copy=False, domain=[('move_type', '=', 'in_invoice')], index='btree_not_null')
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id')
    allowed_product_ids = fields.Many2many('product.product', compute='_compute_allowed_product_ids')

    @api.depends('cost_lines.price_unit')
    def _compute_total_amount(self):
        for cost in self:
            cost.amount_total = sum(line.price_unit for line in cost.cost_lines)

    @api.depends('picking_ids')
    def _compute_pickings_count(self):
        for cost in self:
            cost.pickings_count = len(cost.picking_ids)

    @api.depends('picking_ids')
    def _compute_allowed_product_ids(self):
        for cost in self:
            cost.allowed_product_ids = cost._get_targeted_move_ids().product_id

    @api.onchange('target_model')
    def _onchange_target_model(self):
        if self.target_model != 'picking':
            self.picking_ids = False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('stock.landed.cost')
        return super().create(vals_list)

    def unlink(self):
        self.button_cancel()
        return super().unlink()

    def _track_log_get_default_subtype(self, track_init_values):
        if 'state' in track_init_values and self.state == 'done':
            return self.env.ref('stock_landed_costs.mt_stock_landed_cost_open')
        return super()._track_log_get_default_subtype(track_init_values)

    def button_cancel(self):
        if any(cost.state == 'done' for cost in self):
            raise UserError(
                _('Validated landed costs cannot be cancelled, but you could create negative landed costs to reverse them'))
        return self.write({'state': 'cancel'})

    def button_validate(self):
        self._check_can_validate()
        cost_without_adjustment_lines = self.filtered(lambda c: not c.valuation_adjustment_lines)
        if cost_without_adjustment_lines:
            action = cost_without_adjustment_lines.compute_landed_cost()
            if isinstance(action, dict):
                action['context']['stock_landed_cost_caller'] = 'button_validate'
                return action
        if not self._check_sum():
            raise UserError(_('Cost and adjustments lines do not match. You should maybe recompute the landed costs.'))

        for cost in self:
            cost = cost.with_company(cost.company_id)
            move = self.env['account.move']
            move_vals = {
                'journal_id': cost.account_journal_id.id,
                'date': cost.date,
                'ref': cost.name,
                'line_ids': [],
                'move_type': 'entry',
            }
            for line in cost.valuation_adjustment_lines.filtered(lambda line: line.move_id):
                product = line.move_id.product_id
                # Products with manual inventory valuation are ignored because they do not need to create journal entries.
                if product.valuation != "real_time":
                    continue
                move_vals['line_ids'] += line._create_accounting_entries(line.move_id.remaining_qty)

            # batch standard price computation avoid recompute quantity_svl at each iteration

            # products = self.env['product.product'].browse(p.id for p in cost_to_add_byproduct.keys()).with_company(cost.company_id)
            # for product in products:  # iterate on recordset to prefetch efficiently quantity_svl
            #     if not product.uom_id.is_zero(product.quantity_svl):
            #         product.sudo().with_context(disable_auto_svl=True).standard_price += cost_to_add_byproduct[product] / product.quantity_svl
            #     if product.lot_valuated:
            #         for lot, value in cost_to_add_bylot[product].items():
            #             if product.uom_id.is_zero(lot.quantity_svl):
            #                 continue
            #             lot.sudo().with_context(disable_auto_svl=True).standard_price += value / lot.quantity_svl

            # We will only create the accounting entry when there are defined lines (the lines will be those linked to products of real_time valuation category).
            cost_vals = {'state': 'done'}
            if move_vals.get("line_ids"):
                move = move.create(move_vals)
                cost_vals.update({'account_move_id': move.id})
            cost.write(cost_vals)
            if cost.account_move_id:
                move._post()
            # This cost is already done but not yet part of the moves' value.
            cost.valuation_adjustment_lines.move_id.with_context(
                landed_cost_in_progress=cost.id)._set_value()
        return True

    def get_valuation_lines(self):
        self.ensure_one()
        move_values = []

        for move in self._get_targeted_move_ids():
            if move.state == 'cancel' or not move.quantity:
                continue
            qty = move.uom_id._compute_quantity(move.quantity, move.product_id.uom_id)

            vals = {
                'product_id': move.product_id.id,
                'move_id': move.id,
                'quantity': qty,
                'former_cost': move._get_value(),
                'weight': move.product_id.weight * qty,
                'volume': move.product_id.volume * qty,
            }
            move_values.append(vals)

        if not move_values:
            return []

        valuation_line_values = []
        for cost_line in self.cost_lines:
            apply_on_product_ids = set(cost_line.apply_on_product_ids.ids)
            total_qty = total_weight = total_volume = total_cost = total_line = 0.0
            for move_value in move_values:
                if apply_on_product_ids and move_value['product_id'] not in apply_on_product_ids:
                    continue
                total_qty += move_value['quantity']
                total_weight += move_value['weight']
                total_volume += move_value['volume']
                total_cost += self.currency_id.round(move_value['former_cost'])
                total_line += 1

            if not total_line:
                continue

            cost_line_valuation_values = []
            allocated_cost = 0.0
            for move_value in move_values:
                if apply_on_product_ids and move_value['product_id'] not in apply_on_product_ids:
                    continue
                additional_cost = 0.0
                if cost_line.split_method == 'by_quantity' and total_qty:
                    unit_cost = (cost_line.price_unit / total_qty)
                    additional_cost = move_value['quantity'] * unit_cost
                elif cost_line.split_method == 'by_weight' and total_weight:
                    unit_cost = (cost_line.price_unit / total_weight)
                    additional_cost = move_value['weight'] * unit_cost
                elif cost_line.split_method == 'by_volume' and total_volume:
                    unit_cost = (cost_line.price_unit / total_volume)
                    additional_cost = move_value['volume'] * unit_cost
                elif cost_line.split_method == 'equal':
                    additional_cost = (cost_line.price_unit / total_line)
                elif cost_line.split_method == 'by_current_cost_price' and total_cost:
                    unit_cost = (cost_line.price_unit / total_cost)
                    additional_cost = move_value['former_cost'] * unit_cost
                else:
                    additional_cost = (cost_line.price_unit / total_line)

                additional_cost = self.currency_id.round(additional_cost)
                allocated_cost += additional_cost
                cost_line_valuation_values.append({
                    **move_value,
                    'cost_id': self.id,
                    'cost_line_id': cost_line.id,
                    'additional_landed_cost': additional_cost,
                })

            rounding_diff = self.currency_id.round(cost_line.price_unit - allocated_cost)
            if not self.currency_id.is_zero(rounding_diff):
                cost_line_valuation_values[-1]['additional_landed_cost'] += rounding_diff
            valuation_line_values.extend(cost_line_valuation_values)

        return valuation_line_values

    def compute_landed_cost(self):
        if not self.env.context.get('stock_landed_cost_skip_check'):
            action = self._check_can_compute()
            if isinstance(action, dict):
                action['context']['stock_landed_cost_caller'] = 'compute_landed_cost'
                return action

        AdjustementLines = self.env['stock.valuation.adjustment.lines']
        AdjustementLines.search([('cost_id', 'in', self.ids)]).unlink()

        for cost in self:
            if not cost.cost_lines or not cost._get_targeted_move_ids():
                continue
            cost = cost.with_company(cost.company_id)
            if valuation_line_values := cost.get_valuation_lines():
                AdjustementLines.create(valuation_line_values)
        return True

    def action_view_pickings(self):
        self.ensure_one()
        action = {
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking',
            'view_mode': 'list,form',
        }
        if len(self.picking_ids) == 1:
            action['res_id'] = self.picking_ids.id
            action['view_mode'] = 'form'
        elif self.picking_ids:
            action['name'] = self.env._("Transfers")
            action['domain'] = [('id', 'in', self.picking_ids.ids)]
        return action

    def _get_targeted_move_ids(self):
        return self.picking_ids.move_ids

    def _check_can_validate(self):
        if any(cost.state != 'draft' for cost in self):
            raise UserError(_('Only draft landed costs can be validated'))
        for cost in self:
            if not cost._get_targeted_move_ids():
                target_model_descriptions = dict(self._fields['target_model']._description_selection(self.env))
                raise UserError(_('Please define %s on which those additional costs should apply.', target_model_descriptions[cost.target_model]))

    def _check_sum(self):
        """ Check if each cost line its valuation lines sum to the correct amount
        and if the overall total amount is correct also """
        for landed_cost in self:
            total_amount = sum(landed_cost.valuation_adjustment_lines.mapped('additional_landed_cost'))
            if not landed_cost.currency_id.is_zero(total_amount - landed_cost.amount_total):
                return False

            val_to_cost_lines = defaultdict(lambda: 0.0)
            for val_line in landed_cost.valuation_adjustment_lines:
                val_to_cost_lines[val_line.cost_line_id] += val_line.additional_landed_cost
            if any(not landed_cost.currency_id.is_zero(cost_line.price_unit - val_amount)
                   for cost_line, val_amount in val_to_cost_lines.items()):
                return False
        return True

    def _check_can_compute(self):
        product_zero_weight_ids = set()
        product_zero_volume_ids = set()
        for cost in self:
            products = cost._get_targeted_move_ids().filtered(lambda m: m.state != 'cancel' and m.quantity).product_id
            for cost_line in cost.cost_lines:
                cost_line_products = products & (cost_line.apply_on_product_ids or products)
                if (cost_line.split_method == 'by_weight' and any(cost_line_products.mapped('weight'))):
                    product_zero_weight_ids.update(p.id for p in cost_line_products if not p.weight)
                elif (cost_line.split_method == 'by_volume' and any(cost_line_products.mapped('volume'))):
                    product_zero_volume_ids.update(p.id for p in cost_line_products if not p.volume)

        msg = []
        metrics = []
        if product_zero_volume_ids:
            msg.append(self.env._("Products %s don't have any volume defined yet.",
                self.env['product.product'].browse(product_zero_volume_ids).mapped('display_name')))
            metrics.append(self.env._("Volume"))
        if product_zero_weight_ids:
            msg.append(self.env._("Products %s don't have any weight defined yet.",
                self.env['product.product'].browse(product_zero_weight_ids).mapped('display_name')))
            metrics.append(self.env._("Weight"))
        if msg:
            msg = ' '.join(msg)
            return {
                'name': self.env._('Zero %s Warning', metrics),
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'res_model': 'stock.landed.cost.confirmation',
                'views': [(False, 'form')],
                'target': 'new',
                'context': {'default_warning_msg': msg, 'default_landed_cost_ids': self.ids, 'dialog_size': 'medium'},
            }
        return None


class StockLandedCostLines(models.Model):
    _name = 'stock.landed.cost.lines'
    _description = 'Stock Landed Cost Line'

    name = fields.Char('Description')
    cost_id = fields.Many2one(
        'stock.landed.cost', 'Landed Cost',
        required=True, index=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', 'Product', required=True)
    price_unit = fields.Monetary('Cost', required=True)
    split_method = fields.Selection(
        SPLIT_METHOD,
        string='Split Method',
        required=True,
        help="Equal: Cost will be equally divided.\n"
             "By Quantity: Cost will be divided according to product's quantity.\n"
             "By Current cost: Cost will be divided according to product's current cost.\n"
             "By Weight: Cost will be divided depending on its weight.\n"
             "By Volume: Cost will be divided depending on its volume.")
    account_id = fields.Many2one('account.account', 'Account')
    currency_id = fields.Many2one('res.currency', related='cost_id.currency_id')
    apply_on_product_ids = fields.Many2many('product.product', string="Apply On",
        compute='_compute_apply_on_product_ids', readonly=False, store=True,
        help="The landed cost is by default applied only on these products, if they are included in the transfer.\n"
             "Even if landed costs can be applied on all goods, only products valued using the AVCO or FIFO methods will have their calculated value affected by landed costs.")

    @api.onchange('product_id')
    def onchange_product_id(self):
        self.name = self.product_id.name or ''
        self.split_method = self.product_id.product_tmpl_id.split_method_landed_cost or self.split_method or 'equal'
        self.price_unit = self.product_id.standard_price or 0.0
        accounts_data = self.product_id.product_tmpl_id.get_product_accounts()
        self.account_id = accounts_data['expense']

    @api.depends('product_id', 'cost_id.allowed_product_ids')
    def _compute_apply_on_product_ids(self):
        for line in self:
            line.apply_on_product_ids = (
                line.apply_on_product_ids._origin | line.product_id.landed_cost_on_product_ids
            ) & line.cost_id.allowed_product_ids._origin


class StockValuationAdjustmentLines(models.Model):
    _name = 'stock.valuation.adjustment.lines'
    _description = 'Valuation Adjustment Line'

    name = fields.Char(
        'Description', compute='_compute_name', store=True)
    cost_id = fields.Many2one(
        'stock.landed.cost', 'Landed Cost',
        ondelete='cascade', required=True, index=True)
    cost_line_id = fields.Many2one(
        'stock.landed.cost.lines', 'Cost Line', readonly=True, index=True)
    move_id = fields.Many2one('stock.move', 'Stock Move', readonly=True)
    product_id = fields.Many2one('product.product', 'Product', required=True, index=True)
    quantity = fields.Float(
        'Quantity', default=1.0,
        digits=0, required=True)
    weight = fields.Float(
        'Weight', default=1.0,
        digits='Stock Weight')
    volume = fields.Float(
        'Volume', default=1.0, digits='Volume')
    former_cost = fields.Monetary(
        'Original Value')
    additional_landed_cost = fields.Monetary(
        'Additional Landed Cost')
    final_cost = fields.Monetary(
        'New Value', compute='_compute_final_cost',
        store=True)
    currency_id = fields.Many2one('res.currency', related='cost_id.company_id.currency_id')

    @api.depends('cost_line_id.name', 'product_id.code', 'product_id.name')
    def _compute_name(self):
        for line in self:
            name = '%s - ' % (line.cost_line_id.name if line.cost_line_id else '')
            line.name = name + (line.product_id.code or line.product_id.name or '')

    @api.depends('former_cost', 'additional_landed_cost')
    def _compute_final_cost(self):
        for line in self:
            line.final_cost = line.former_cost + line.additional_landed_cost

    def _create_accounting_entries(self, remaining_qty):
        # `remaining_qty` to be removed in master
        # TDE CLEANME: product chosen for computation ?
        cost_product = self.cost_line_id.product_id
        if not cost_product:
            return False
        accounts = self.product_id.product_tmpl_id.get_product_accounts()

        debit_account_id = (accounts.get('stock_valuation') and accounts['stock_valuation'].id) or False
        credit_account_id = self.cost_line_id.account_id.id or cost_product._get_product_accounts()['expense'].id

        if not credit_account_id:
            raise UserError(_('Please configure Stock Expense Account for product: %s.', cost_product.name))

        return self._create_account_move_line(credit_account_id, debit_account_id, remaining_qty)

    def _prepare_account_move_line_values(self):
        return {
            'name': self.name,
            'product_id': self.product_id.id,
            'quantity': 0,
        }

    def _create_account_move_line(self, credit_account_id, debit_account_id, remaining_qty):
        """ In real time the vendor bill for landed costs only balance the COGS account.
        We should credit the full landed cost and debit the stock valuation account.
        """
        # `remaining_qty` to be removed in master
        AccountMoveLine = []
        base_line = self._prepare_account_move_line_values()
        debit_line = dict(base_line, account_id=debit_account_id)
        credit_line = dict(base_line, account_id=credit_account_id)
        diff = self.additional_landed_cost
        if diff > 0:
            debit_line['debit'] = diff
            credit_line['credit'] = diff
        else:
            # negative cost, reverse the entry
            debit_line['credit'] = -diff
            credit_line['debit'] = -diff
        AccountMoveLine.append([0, 0, debit_line])
        AccountMoveLine.append([0, 0, credit_line])

        return AccountMoveLine
