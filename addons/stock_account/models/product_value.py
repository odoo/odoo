from datetime import datetime

from odoo import api, Command, fields, models


class ProductValue(models.Model):
    """ This model represents the history of manual update of a value.
    The potential update could be:
        - Modification of the product standard price
        - Modification of the lot standard price
        - Modification of the move value
    In case of modification of:
        - standard price, value contains the new standard price (by unit).
        - a move value: value contains the global value of the move.
    """
    _name = 'product.value'
    _description = 'Product Value'

    product_id = fields.Many2one('product.product', string='Product', index=True, ondelete='cascade')
    product_tracking = fields.Selection(related='product_id.tracking')
    lot_id = fields.Many2one('stock.lot', string='Lot', ondelete='cascade')
    move_id = fields.Many2one('stock.move', string='Move', index='btree_not_null', ondelete='cascade', readonly=True)

    quantity = fields.Float('Quantity', digits='Product Unit', readonly=True)
    old_cost = fields.Float('Old Unit Cost', min_display_digits='Product Price', readonly=True)
    new_cost = fields.Float('New Unit Cost', min_display_digits='Product Price')
    old_value = fields.Monetary(string='Old Value', currency_field='currency_id', default=0.0, compute="_compute_old_value", store=True, readonly=True)
    new_value = fields.Monetary(string='New Value', currency_field='currency_id', default=0.0, compute="_compute_new_value", store=True, readonly=True)
    adjustment = fields.Monetary(string='Adjustment', currency_field='currency_id', compute="_compute_adjustment", readonly=True)
    value = fields.Monetary(string='Value', currency_field='currency_id', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', compute='_compute_company_id',
        store=True, required=True, index=True, precompute=True, readonly=False)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', string='Currency')
    date = fields.Datetime(string='Date', default=fields.Datetime.now, required=True)
    user_id = fields.Many2one('res.users', string='User', default=lambda self: self.env.user, required=True, readonly=True)

    description = fields.Char(string='Description')

    # User Display Fields
    current_value = fields.Monetary(
        string='Current Value', currency_field='currency_id',
        related='move_id.value')
    current_value_details = fields.Char(string='Current Value Details', compute="_compute_current_value_details")
    current_value_description = fields.Text(string='Current Value Description', compute="_compute_value_description")
    computed_value_description = fields.Text(string='Computed Value Description', compute="_compute_value_description")

    account_move_id = fields.Many2one('account.move', string='Account Move', copy=False, index="btree_not_null")

    @api.depends('move_id', 'lot_id', 'product_id')
    def _compute_company_id(self):
        for product_value in self:
            if product_value.move_id:
                product_value.company_id = product_value.move_id.company_id
            elif product_value.lot_id:
                product_value.company_id = product_value.lot_id.company_id
            elif product_value.product_id:
                product_value.company_id = product_value.product_id.company_id
            else:
                product_value.company_id = self.env.company

    def _compute_current_value_details(self):
        for product_value in self:
            if not (product_value.move_id and product_value.move_id.quantity):
                product_value.current_value_details = False
                continue
            move = product_value.move_id
            quantity = move.quantity
            uom = move.uom_id.name
            price_unit = move.value / move.quantity
            product_value.current_value_details = self.env._("For %(quantity)s %(uom)s (%(price_unit)s per %(uom)s)",
                quantity=quantity, uom=uom, price_unit=price_unit)

    def _compute_value_description(self):
        for product_value in self:
            if not product_value.move_id:
                product_value.current_value_description = False
                product_value.computed_value_description = False
                continue
            product_value.current_value_description = product_value.move_id.value_justification
            product_value.computed_value_description = product_value.move_id.value_computed_justification

    @api.depends('old_cost', 'quantity')
    def _compute_old_value(self):
        for product_value in self:
            product_value.old_value = (product_value.old_cost or 0) * product_value.quantity

    @api.depends('new_cost', 'quantity')
    def _compute_new_value(self):
        for product_value in self:
            product_value.new_value = product_value.new_cost * product_value.quantity

    @api.depends('new_value', 'old_value', 'new_cost', 'old_cost', "quantity")
    def _compute_adjustment(self):
        for product_value in self:
            if product_value.move_id:
                product_value.adjustment = product_value.new_value - product_value.old_value
            else:
                product_value.adjustment = (product_value.new_cost - product_value.old_cost) * product_value.quantity

    @api.model_create_multi
    def create(self, vals_list):

        for vals in vals_list:
            if vals.get('move_id'):
                move = self.env['stock.move'].browse(vals['move_id'])
                vals['product_id'] = move.product_id.id
                vals['old_cost'] = move.value / (move.quantity or 1)
                vals['new_cost'] = vals['value'] / (move.quantity or 1)
                vals['quantity'] = move.remaining_qty
                vals['description'] = self.env._('%(move)s cost update from %(old_value)s to %(new_value)s for %(quantity)s by %(user)s',
                    move=move.reference, old_value=move.value, new_value=vals['value'], quantity=move.quantity, user=self.env.user.name)

        product_values = super().create(vals_list)

        move_ids, products_to_correct = set(), dict()
        for pv in product_values:
            if pv.date == datetime.min:
                continue
            if pv.move_id:
                move_ids.add(pv.move_id.id)
            elif pv.product_id.cost_method == 'standard':
                products_to_correct[pv.product_id] = min(products_to_correct.get(pv.product_id, pv.date), pv.date)
            else:
                moves, _first_move_remaining_qty = pv.product_id._get_fifo_stack(pv.lot_id, pv.date)
                if moves:
                    move_ids.update(self.env['stock.move'].concat(moves).ids)
        if move_ids:
            moves = self.env['stock.move'].browse(move_ids)
            moves._set_value(recompute_date=min(moves.mapped('date')))
        for product, date in products_to_correct.items():
            product._correct_inventory_valuation(date)

        product_values.action_create_or_update_account_moves()

        return product_values

    def write(self, vals):

        date = min(self.mapped('date'), default=fields.Datetime.now())

        res = super().write(vals)

        if 'date' in vals or 'new_cost' in vals:
            move_ids, products_to_correct = set(), dict()
            for pv in self:
                if pv.move_id:
                    if 'new_cost' in vals:
                        pv.value = pv.quantity * pv.new_cost
                    move_ids.add(pv.move_id.id)
                else:
                    if 'new_cost' in vals:
                        pv.value = pv.new_cost
                    if pv.product_id.cost_method == 'standard':
                        products_to_correct[pv.product_id] = min(products_to_correct.get(pv.product_id, date), pv.date)
                    else:
                        moves, _first_move_remaining_qty = pv.product_id._get_fifo_stack(pv.lot_id, pv.date)
                        if moves:
                            move_ids.update(self.env['stock.move'].concat(moves).ids)
                date = min(date, pv.date)
            if move_ids:
                moves = self.env['stock.move'].browse(move_ids)
                moves._set_value(recompute_date=min(moves.mapped('date') + [date]))
            for product, date in products_to_correct.items():
                product._correct_inventory_valuation(date)

        self.action_create_or_update_account_moves()

        return res

    def unlink(self):

        move_ids, products_to_correct = set(), dict()
        for pv in self:
            if pv.move_id:
                move_ids.add(pv.move_id.id)
                domain = [
                    ('move_id', '=', pv.move_id.id),
                    ('date', '>', pv.date),
                    ('id', 'not in', self._ids),
                ]
                if next_pv := self.env['product.value'].search(domain, order="date", limit=1):
                    next_pv.old_cost = pv.old_cost
            elif pv.product_id.cost_method == 'standard':
                products_to_correct[pv.product_id] = min(products_to_correct.get(pv.product_id, pv.date), pv.date)
            else:
                moves, _first_move_remaining_qty = pv.product_id._get_fifo_stack(pv.lot_id, pv.date)
                move_ids.update(self.env['stock.move'].concat(moves).ids)
            if pv.account_move_id:
                pv.account_move_id.button_draft()
                pv.account_move_id.unlink()

        res = super().unlink()

        if move_ids:
            moves = self.env['stock.move'].browse(move_ids)
            moves._set_value(recompute_date=min(moves.mapped('date')))
        for product, date in products_to_correct.items():
            product._correct_inventory_valuation(date)

        return res

    def action_create_or_update_account_moves(self):
        accounts = {product.id: product.product_tmpl_id.get_product_accounts() for product in self.product_id}
        am_vals_list = []
        for pv in self:
            pv_accounts = accounts[pv.product_id.id]
            if not pv_accounts.get('stock_variation') or not pv_accounts.get('stock_valuation'):
                continue
            if pv.account_move_id:
                if pv.account_move_id.date == pv.date.date() and pv.currency_id.compare_amounts(pv.account_move_id.amount_total, abs(pv.adjustment)) == 0:
                    continue
                pv.account_move_id.button_draft()
                pv.account_move_id.write({
                    'date': pv.date.date(),
                    'line_ids': [Command.update(
                        line.id, {
                            'balance': pv.adjustment if line.account_id == pv_accounts['stock_valuation'] else -pv.adjustment,
                        }
                    ) for line in pv.account_move_id.line_ids],
                })
                pv.account_move_id.action_post()
                continue
            if pv.product_id.valuation != 'real_time':
                continue
            if pv.currency_id.is_zero(pv.adjustment):
                continue
            am_vals_list.append(pv._prepare_am_vals(pv_accounts))
        if account_moves := self.env['account.move'].sudo().create(am_vals_list):
            account_moves._post()

    def _prepare_am_vals(self, accounts):
        self.ensure_one()
        return {
            'journal_id': accounts['stock_journal'].id,
            'company_id': self.company_id.id,
            'date': self.date.date(),
            'ref': self.product_id.default_code,
            'move_type': 'entry',
            'line_ids': [Command.create({
                'name': self.description,
                'account_id': accounts['stock_valuation'].id if self.adjustment > 0 else accounts['stock_variation'].id,
                'balance': self.adjustment,
                'product_id': self.product_id.id,
            }), Command.create({
                'name': self.description,
                'account_id': accounts['stock_valuation'].id if self.adjustment < 0 else accounts['stock_variation'].id,
                'balance': -self.adjustment,
                'product_id': self.product_id.id,
            })],
            'product_value_id': [Command.link(self.id)],
        }

    def action_open_account_move(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Journal Entry'),
            'res_model': 'account.move',
            'res_id': self.account_move_id.id,
            'view_mode': 'form',
        }
