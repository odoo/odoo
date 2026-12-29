# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime, timedelta
from collections import defaultdict, deque
from typing import NamedTuple

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.tools import OrderedSet, SQL, split_every

from odoo.addons.stock_account.models.stock_move import ValuedMove


class FifoCandidate(NamedTuple):
    quantity: float
    value: float
    out_move: ValuedMove | None = None


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    cost_method = fields.Selection(
        selection_add=[('fifo', "First In First Out (FIFO)")],
    )
    lot_valuated = fields.Boolean(
        string="Valuation by Lot/Serial",
        compute='_compute_lot_valuated', store=True, readonly=False,
        help="If checked, the valuation will be specific by Lot/Serial number.",
    )

    @api.depends('tracking', 'is_storable')
    def _compute_lot_valuated(self):
        for product in self:
            if product.tracking not in ['lot', 'serial']:
                product.lot_valuated = False

    def write(self, vals):
        product_ids_to_update = set()
        lot_ids_to_update = set()
        if 'categ_id' in vals:
            category = self.env['product.category'].browse(vals['categ_id'])
            cost_method = category.property_cost_method if category else self.env.company.cost_method
            for product in self:
                if product.cost_method != cost_method:
                    product_ids_to_update.update(product.product_variant_ids.ids)

        if 'lot_valuated' in vals:
            if vals.get('lot_valuated'):
                products_to_enable = self.filtered(lambda p: not p.lot_valuated)
                if products_to_enable:
                    problematic_quants = self.env['stock.quant'].search([
                        ('product_id', 'in', products_to_enable.product_variant_ids.ids),
                        ('lot_id', '=', False),
                        ('quantity', '!=', 0),
                        ('location_id.is_valued', '=', True),
                    ])
                    if problematic_quants:
                        raise UserError(self.env._(
                            "You cannot enable lot valuation because the following products have"
                            " on-hand quantities without a lot/serial number:\n%s",
                            problematic_quants.product_id.mapped('display_name'),
                        ))
            for product in self:
                if product.lot_valuated != vals.get('lot_valuated', product.lot_valuated):
                    product_ids_to_update.update(product.product_variant_ids.ids)

        products_to_update = self.env['product.product'].browse(product_ids_to_update)
        lot_ids_to_update.update(self.env['stock.lot'].sudo().search([
            ('product_id', 'in', products_to_update.filtered(lambda p: p.lot_valuated).ids),
        ]).ids)

        res = super().write(vals)
        if 'lot_valuated' in vals:
            lot_ids_to_update.update(self.env['stock.lot'].sudo().search([
                ('product_id', 'in', self.product_variant_ids.ids),
            ]).ids)
        if product_ids_to_update:
            self.env['product.product'].browse(product_ids_to_update)._update_standard_price()
        if lot_ids_to_update:
            self.env['stock.lot'].browse(lot_ids_to_update).sudo()._update_standard_price()
        return res


class ProductProduct(models.Model):
    _inherit = 'product.product'

    avg_cost = fields.Monetary(
        string="Average Cost", compute='_compute_value',
        compute_sudo=True, currency_field='company_currency_id')
    total_value = fields.Monetary(
        string="Total Value", compute='_compute_value',
        compute_sudo=True, currency_field='company_currency_id')
    company_currency_id = fields.Many2one(
        'res.currency', 'Valuation Currency', compute='_compute_value', compute_sudo=True,
        help="Technical field to correctly show the currently selected company's currency that corresponds "
             "to the totaled value of the product's valuation layers")

    @api.depends_context('to_date', 'company', 'allowed_company_ids', 'warehouse_id')
    @api.depends('cost_method', 'stock_move_ids.value', 'standard_price')
    def _compute_value(self):
        company_id = self.env.company
        self.company_currency_id = company_id.currency_id
        # PERF: Pre-compute:the sum of 'total_value' of lots per product in go
        std_price_by_company_id = {}
        total_value_by_company_id = {}
        lot_valuated_products_ids = {p.id for p in self if p.lot_valuated}

        at_date = self.env.company._to_datetime_upper_bound(self.env.context.get('to_date'))

        for company in self.env.companies:
            std_price_by_product_id = defaultdict(float)
            total_value_by_product_id = defaultdict(float)

            products = self.with_company(company.id).with_context(allowed_company_ids=company.ids)
            products = products._with_valuation_context()
            if at_date:
                products = products.with_context(at_date=at_date, to_date=at_date)

            env = products.env

            if lot_valuated_products_ids:
                domain = Domain([('product_id', 'in', lot_valuated_products_ids)])
                if not at_date and not self.env.context.get('warehouse_id'):
                    domain &= Domain([('product_qty', '!=', 0)])
                lots_by_product = env['stock.lot']._read_group(
                    domain,
                    groupby=['product_id'],
                    aggregates=['id:recordset']
                )
                # Collect all lots and trigger batch computation of total_value
                env['stock.lot'].browse(
                        lot.id
                        for _, lots in lots_by_product
                        for lot in lots
                ).mapped('total_value')
                for product, lots in lots_by_product:
                    value = sum(lots.mapped('total_value'))
                    std_price_by_product_id[product.id] = value / product.qty_available if product.qty_available else product.standard_price
                    total_value_by_product_id[product.id] = value

            product_ids_grouped_by_cost_method = defaultdict(set)
            ratio_by_product_id = {}
            for product in products:
                if product.lot_valuated:
                    continue
                product_whole_company_context = product
                if 'warehouse_id' in self.env.context:
                    product_whole_company_context = product.with_context(warehouse_id=False)
                if product.uom_id.is_zero(product.qty_available):
                    total_value_by_product_id[product.id] = 0
                    std_price_by_product_id[product.id] = product.standard_price
                    continue
                if product.uom_id.is_zero(product_whole_company_context.qty_available):
                    total_value_by_product_id[product.id] = product.standard_price * product.qty_available
                    std_price_by_product_id[product.id] = product.standard_price
                    continue
                if product.uom_id.compare(product.qty_available, product_whole_company_context.qty_available) != 0:
                    ratio = product.qty_available / product_whole_company_context.qty_available
                    ratio_by_product_id[product.id] = ratio

                product_ids_grouped_by_cost_method[product.cost_method].add(product.id)

            for cost_method, product_ids in product_ids_grouped_by_cost_method.items():
                products_to_value = products.env['product.product'].browse(product_ids).with_context(warehouse_id=False)
                # To remove once price_unit isn't truncate in sql anymore (no need of force_recompute)
                if cost_method == 'standard':
                    std_prices, total_values = products_to_value._run_standard(at_date=at_date)
                elif cost_method == 'average':
                    std_prices, total_values = products_to_value._run_avco(at_date=at_date)
                else:
                    std_prices, total_values = products_to_value._run_fifo(at_date=at_date)

                std_price_by_product_id.update(std_prices)
                total_value_by_product_id.update(total_values)

            for product in products:
                total_value = total_value_by_product_id.get(product.id, 0)
                total_value_by_product_id[product.id] = total_value * ratio_by_product_id.get(product.id, 1)

            std_price_by_company_id[company.id] = std_price_by_product_id
            total_value_by_company_id[company.id] = total_value_by_product_id

        # PERF: get the valuation context once, as it searches the valued locations
        for product, valued_product in zip(self, self._with_valuation_context()):
            product.total_value = sum(c.currency_id._convert(total_value_by_company_id[c.id].get(product.id, 0), self.env.company.currency_id) for c in self.env.companies)
            valued_qty = valued_product.qty_available
            product.avg_cost = product.total_value / valued_qty if valued_qty else std_price_by_company_id[self.env.company.id].get(product.id, product.standard_price)

    @api.model_create_multi
    def create(self, vals_list):
        products = super().create(vals_list)
        products._change_standard_price({product: 0 for product in products if product.standard_price}, valuation_date=datetime.min)
        return products

    def write(self, vals):
        old_price = False
        if 'standard_price' in vals and not self.env.context.get('disable_auto_revaluation'):
            old_price = {product: product.standard_price for product in self}
        if 'lot_valuated' in vals:
            # lot_valuated must be updated from the ProductTemplate
            self.product_tmpl_id.write({'lot_valuated': vals.pop('lot_valuated')})
        res = super().write(vals)
        if old_price:
            self._change_standard_price(old_price)
        return res

    # -------------------------------------------------------------------------
    # Private
    # -------------------------------------------------------------------------

    def _change_standard_price(self, old_price, valuation_date=None):
        product_values = []
        product_ids_lot_valuated = set()
        date = valuation_date or fields.Datetime.now()
        for product in self:
            old_value = old_price.get(product)
            value = product.standard_price
            if not product.is_storable or product.cost_method == 'fifo' or value == old_value:
                continue

            if product.lot_valuated:
                product_ids_lot_valuated.add(product.id)

            quantity = product.with_context(to_date=date).sudo().qty_available
            product_values.append({
                'product_id': product.id,
                'quantity': quantity,
                'old_cost': old_value,
                'new_cost': value,
                'old_value': (old_value or 0) * quantity,
                'new_value': value * quantity,
                'value': value,
                'company_id': product.company_id.id or self.env.company.id,
                'date': date,
                'description': self.env._('Cost update from %(old_value)s to %(new_value)s for %(quantity)s by %(user)s',
                    old_value=old_value, new_value=value, quantity=quantity, user=self.env.user.name)
            })
        self.env['product.value'].sudo().create(product_values)
        if product_ids_lot_valuated:
            for (product, lots) in self.env['stock.lot']._read_group(
                    [('product_id', 'in', product_ids_lot_valuated)], ['product_id'], ['id:recordset']):
                lots.with_context(disable_auto_revaluation=True).standard_price = product.standard_price
        return

    def _correct_inventory_valuation(self, from_date):
        boundary = from_date - timedelta(seconds=1) if from_date != datetime.min else from_date
        valued_products = self.filtered(lambda product: product.cost_method != 'standard')
        moves_by_product = valued_products._get_stock_moves_with_valuation_by_product(boundary)
        moves_out = self.env['stock.move'].concat(moves_by_product.values()).filtered('is_out')
        old_values = {move.id: move.value for move in moves_out}

        lot_valuated = valued_products.filtered('lot_valuated')
        for cost_method, products in lot_valuated.grouped('cost_method').items():
            moves = self.env['stock.move'].concat(moves_by_product[product] for product in products if product in moves_by_product)
            moves.filtered('is_out').value = 0.0
            if not (lots := moves.move_line_ids.lot_id):
                continue
            if cost_method == 'average':
                products._replay_avco(lots=lots, at_date=from_date, correction=True)
            else:
                products._replay_fifo(lots=lots, at_date=from_date, correction=True)

        for cost_method, products in (self - lot_valuated).grouped('cost_method').items():
            if cost_method == 'standard':
                products._run_standard(at_date=from_date, correction=True)
            elif cost_method == 'average':
                products._run_avco(at_date=from_date, correction=True)
            else:
                products._run_fifo(at_date=from_date, correction=True)

        replayed_moves = self.env['stock.move'].browse(list(old_values))
        return replayed_moves.filtered(lambda move: move.value != old_values[move.id])

    def _get_stock_moves_with_valuation_by_product(self, from_date, lot=False):
        domain = self._get_valued_moves_domain(lots=lot or None) & Domain('date', '>', from_date)
        return self.env['stock.move'].search(domain, order='product_id, date, id').grouped('product_id')

    def _get_valued_moves_domain(self, lots=None):
        domain = Domain([
            ('product_id', 'in', self.ids),
            ('company_id', '=', self.env.company.id),
            '|', ('is_in', '=', True), ('is_out', '=', True),
        ])
        if lots is not None:
            domain &= Domain('move_line_ids.lot_id', 'in', lots.ids)
        return domain

    def _get_std_price_history_by_product(self, from_date):
        return self.env['product.value'].sudo().search([
            ('product_id', 'in', self.ids), ('move_id', '=', False), ('date', '>', from_date),
            ('company_id', '=', self.env.company.id),
        ], order='product_id, date, id').grouped('product_id')

    def _get_next_cost_changes(self, from_date, lots=None):
        """ Return the `(date, cost)` of the manual cost changes done after `from_date`, the
        next one being the last of the list, by product id or by lot id if `lots` is given.
        """
        changes_by_product = {
            product: [(change.date, change.value) for change in reversed(changes)]
            for product, changes in self._get_std_price_history_by_product(from_date).items()
        }
        return {
            record.id: list(changes_by_product.get(record if lots is None else record.product_id, []))
            for record in (self if lots is None else lots)
        }

    def _get_last_product_value(self, date=None, lot=False):
        """ Return the last manual cost of each product, or the one that applies to `lot`. """
        if lot:
            return {pv.product_id: pv for pv in self._get_last_product_value_by_lot(lot, date).values()}
        return self._search_last_product_value('product_id', Domain('lot_id', '=', False), date)

    def _get_last_product_value_by_lot(self, lots, date=None):
        """ Return the last manual cost of each lot: its own one or the one of its product. """
        value_by_lot = self._search_last_product_value('lot_id', Domain('lot_id', 'in', lots.ids), date)
        value_by_product = self._get_last_product_value(date)
        res = {}
        for lot in lots:
            candidates = [pv for pv in (value_by_lot.get(lot), value_by_product.get(lot.product_id)) if pv]
            if candidates:
                res[lot] = max(candidates, key=lambda pv: (pv.date, pv.id))
        return res

    def _search_last_product_value(self, key, domain, date=None):
        domain &= Domain([
            ('product_id', 'in', self.ids),
            ('move_id', '=', False),
            ('company_id', '=', self.env.company.id),
        ])
        if date:
            domain &= Domain([('date', '<=', date)])
        if self.env.context.get('exclude_min_valuation_date'):
            domain &= Domain([('date', '!=', datetime.min)])

        query = self.env['product.value'].sudo()._search(domain)
        table = query.table
        query.order = SQL("%s, %s DESC, %s DESC", table[key], table.date, table.id)
        rows = self.env.execute_query(query.select(SQL("DISTINCT ON (%s) %s", table[key], table.id)))
        product_values = self.env['product.value'].browse(id_ for id_, in rows)
        product_values.sudo().fetch(['product_id', 'lot_id', 'value', 'date'])
        return {pv[key]: pv for pv in product_values}

    def _get_last_in(self, date=None):
        last_in_domain = Domain([('is_in', '=', True), ('product_id', '=', self.id), ('company_id', '=', self.env.company.id)])
        if date:
            last_in_domain &= Domain([('date', '<=', date)])
        last_in = self.env['stock.move'].search(last_in_domain, order='date desc, id desc', limit=1)
        return last_in

    def _get_last_in_by_product(self, date=None):
        """ Same as `_get_last_in()` for all the products of `self`. """
        domain = Domain([('is_in', '=', True), ('product_id', 'in', self.ids), ('company_id', '=', self.env.company.id)])
        if date:
            domain &= Domain('date', '<=', date)
        query = self.env['stock.move']._search(domain)
        table = query.table
        query.order = SQL("%s, %s DESC, %s DESC", table.product_id, table.date, table.id)
        rows = self.env.execute_query(query.select(SQL("DISTINCT ON (%s) %s", table.product_id, table.id)))
        return {move.product_id: move for move in self.env['stock.move'].browse(id_ for id_, in rows)}

    def _with_valuation_context(self):
        valued_locations = self.env['stock.location'].with_context(active_test=False).search([('is_valued', '=', True)])
        return self.with_context(location=valued_locations.ids, strict=True, owners=[False, self.env.company.partner_id.id])

    def _get_remaining_moves(self):
        lots_by_product = {}
        for product in self.filtered('lot_valuated'):
            lots = product.stock_quant_ids.filtered(
                lambda q: q.lot_id and q.company_id == self.env.company and q.location_id.is_valued and q.quantity > 0
            ).lot_id
            if lots:
                lots_by_product[product] = lots

        products = self.filtered(lambda product: product not in lots_by_product)
        qty_by_product = {p.id: p.qty_available for p in products._with_valuation_context().with_context(to_date=None)}
        stack_by_product = products._get_fifo_stacks(qty_by_product, allow_negative=True)
        lots = self.env['stock.lot'].concat(lots_by_product.values())
        stack_by_lot = {}
        if lots:
            stack_by_lot = self._get_fifo_stacks({lot.id: lot.product_qty for lot in lots}, lots=lots, allow_negative=True)

        move_ids = OrderedSet(
            move.id
            for stacks in (stack_by_product, stack_by_lot)
            for stack, __ in stacks.values()
            for move, __ in stack
        )
        move_by_id = {move.id: move for move in self.env['stock.move'].browse(move_ids)}
        moves_qty_by_product = {}
        for product in self:
            if product in lots_by_product:
                stacks = [stack_by_lot[lot.id] for lot in lots_by_product[product]]
            else:
                stacks = [stack_by_product[product.id]]
            qty_by_move = defaultdict(float)
            for stack, remaining_qty in stacks:
                if not stack:
                    continue
                first_move = stack[0][0]
                sign = -1 if first_move.is_out else 1
                qty_by_move[move_by_id[first_move.id]] += remaining_qty
                for move, qty in stack[1:]:
                    qty_by_move[move_by_id[move.id]] += sign * qty
            if qty_by_move:
                moves_qty_by_product[product] = qty_by_move
        return moves_qty_by_product

    def _run_standard(self, at_date=None, lot=None, correction=False):
        if at_date and correction and at_date != datetime.min:
            at_date = at_date - timedelta(seconds=1)
        std_price_by_product_id = {product.id: product.standard_price for product in self}
        if at_date:
            product_value_by_product = self.with_context(exclude_min_valuation_date=not correction)._get_last_product_value(at_date, lot=lot)
            std_price_by_product_id = {
                product.id: product_value_by_product[product].value if product in product_value_by_product else product.standard_price
                for product in self
            }
        value_by_product_id = {p.id: p.qty_available * std_price_by_product_id.get(p.id, 0) for p in self}
        if not correction:
            return std_price_by_product_id, value_by_product_id

        moves_by_product = self._get_stock_moves_with_valuation_by_product(at_date)
        std_price_history_by_product = self._get_std_price_history_by_product(at_date)

        edited_move_ids = OrderedSet()
        for product in self:
            std_price = std_price_by_product_id.get(product.id, product.standard_price)
            price_changes = iter(std_price_history_by_product.get(product, self.env['product.value']))
            next_change = next(price_changes, None)
            for move in moves_by_product.get(product, self.env['stock.move']):
                while next_change and next_change.date <= move.date:
                    std_price = next_change.value
                    next_change = next(price_changes, None)
                if move.is_in:
                    continue
                new_value = move._get_valued_qty(signed=True) * std_price
                if move.value != new_value:
                    move.value = new_value
                    edited_move_ids.add(move.id)

        self.env['stock.move'].browse(edited_move_ids)._update_accounting_entries()
        return std_price_by_product_id, value_by_product_id

    def _run_avco(self, at_date=None, lot=None, force_recompute=None, correction=False):
        if not at_date and not force_recompute:
            std_price_by_product_id = {p.id: p.standard_price for p in self}
            value_by_product_id = {p.id: p.qty_available * std_price_by_product_id.get(p.id, 0) for p in self}
            return std_price_by_product_id, value_by_product_id

        std_prices, values = self._replay_avco(lots=lot or None, at_date=at_date, correction=correction)
        if lot:
            return tuple(
                defaultdict(float, {lot.product_id.id: res[lot.id]} if lot.id in res else {})
                for res in (std_prices, values)
            )
        return std_prices, values

    def _replay_avco(self, lots=None, at_date=None, correction=False):
        """ Replay the moves of all the products at once with the average cost method.

        :param lots: if given, value these lots of the products instead of the products
        :param at_date: date of the valuation, or date from which the moves are corrected
        :param correction: update the value of the outgoing moves done from `at_date`
        :return: the average cost and the value, by product id or by lot id if `lots` is given
        """
        if at_date and correction and at_date != datetime.min:
            at_date = at_date - timedelta(seconds=1)
        by_lot = lots is not None
        records = lots if by_lot else self
        record_ids = set(records.ids)
        std_prices = defaultdict(float)
        values = defaultdict(float)
        quantities = {}

        # Start from the last manual cost
        last_manual_values = self._get_last_product_value_by_lot(lots, at_date) if by_lot else self._get_last_product_value(at_date)
        start_dates = {record.id: manual_value.date for record, manual_value in last_manual_values.items()}
        opening_quantities = self._get_opening_quantities(records, start_dates)
        for record, manual_value in last_manual_values.items():
            quantity = opening_quantities[record.id]
            std_prices[record.id] = manual_value.value
            quantities[record.id] = quantity
            values[record.id] = manual_value.value * quantity

        moves_domain = self._get_valued_moves_domain(lots=lots)
        if at_date and not correction:
            moves_domain &= Domain('date', '<=', at_date)
        if start_dates and len(start_dates) == len(record_ids):
            moves_domain &= Domain('date', '>=', min(start_dates.values()))
        moves = self.env['stock.move'].search_fetch(moves_domain, ['id'], order='date, id')

        next_changes = self._get_next_cost_changes(at_date, lots=lots) if correction else {}
        new_values = {}
        round_value = self.env.company.currency_id.round
        for move in moves._iter_valued_moves(by_lot=by_lot):
            for record_id, qty in (move.qty_by_lot.items() if by_lot else ((move.product_id, move.qty),)):
                if record_id not in record_ids:
                    continue
                if record_id in start_dates and move.date <= start_dates[record_id]:
                    continue
                quantity = quantities.get(record_id, 0.0)
                value = values.get(record_id, 0.0)
                if record_id in std_prices:
                    average_cost = std_prices[record_id]
                elif move.qty:
                    average_cost = move.value / (move.qty if move.is_in else -move.qty)
                else:
                    average_cost = 0
                changes = next_changes.get(record_id)
                while changes and changes[-1][0] <= move.date:
                    average_cost = changes.pop()[1]
                    value = average_cost * quantity
                if move.is_in:
                    in_value = move.value
                    if by_lot:
                        in_value = in_value * qty / move.qty if move.qty else 0
                    previous_qty = quantity
                    quantity += qty
                    if previous_qty > 0:
                        value += in_value
                        average_cost = value / quantity
                    else:
                        average_cost = in_value / qty if qty else average_cost
                        value = average_cost * quantity
                if move.is_out:
                    out_value = qty * average_cost
                    if correction and move.date > at_date:
                        if by_lot:
                            # The value of the move is the sum of the values of its lots
                            new_values[move.id] = round_value(new_values.get(move.id, move.value) - out_value)
                        elif move.value != -out_value:
                            new_values[move.id] = -out_value
                    value -= out_value
                    quantity -= qty

                quantities[record_id] = quantity
                std_prices[record_id] = average_cost
                values[record_id] = value

        if correction:
            self.env['stock.move']._set_replayed_values(new_values)
        return std_prices, values

    def _get_opening_quantities(self, records, date_by_record_id):
        """ Return the quantity of each product or lot of `records` at its own date. """
        ids_by_date = defaultdict(list)
        for record_id, date in date_by_record_id.items():
            ids_by_date[date].append(record_id)
        qty_fname = 'product_qty' if records._name == 'stock.lot' else 'qty_available'
        quantities = {}
        for date, record_ids in ids_by_date.items():
            # scope the opening qty to the current company, like the replayed moves
            for record in records.browse(record_ids).with_context(to_date=date, allowed_company_ids=self.env.company.ids):
                quantities[record.id] = record[qty_fname]
        return quantities

    def _run_fifo(self, at_date=None, lot=None, correction=False):
        std_prices, values = self._replay_fifo(lots=lot or None, at_date=at_date, correction=correction)
        if lot:
            return {lot.product_id.id: std_prices[lot.id]}, {lot.product_id.id: values[lot.id]}
        return std_prices, values

    def _replay_fifo(self, lots=None, at_date=None, correction=False):
        """ Value all the products at once with the FIFO method.

        :param lots: if given, value these lots of the products instead of the products
        :param at_date: date of the valuation, or date from which the moves are corrected
        :param correction: replay the moves done from `at_date`, and update the value of the
            outgoing ones
        :return: the unit cost and the value, by product id or by lot id if `lots` is given
        """
        by_lot = lots is not None
        products = self.sudo()._with_valuation_context()
        records = lots if by_lot else products
        if at_date:
            if correction and at_date != datetime.min:
                at_date = at_date - timedelta(seconds=1)
            records = records.with_context(to_date=at_date)
        quantities = {record.id: record.product_qty if by_lot else record.qty_available for record in records}
        products_by_record_id = {record.id: products.browse(record.product_id.id if by_lot else record.id) for record in records}

        oversold_ids = {id_ for id_, qty in quantities.items() if products_by_record_id[id_].uom_id.compare(qty, 0) < 0}
        last_ins = {}
        if at_date and oversold_ids:
            last_ins = products.browse({products_by_record_id[id_].id for id_ in oversold_ids})._get_last_in_by_product(at_date)
        fifo_stacks = products._get_fifo_stacks(
            {id_: qty for id_, qty in quantities.items() if id_ not in oversold_ids}, lots=lots, at_date=at_date)

        std_prices = {}
        values = {}
        stacks = defaultdict(deque)
        for record in records:
            quantity = quantities[record.id]
            std_price = record.standard_price
            if record.id in oversold_ids:
                if last_in := last_ins.get(products_by_record_id[record.id]):
                    std_price = last_in._get_price_unit()
                std_prices[record.id] = std_price
                values[record.id] = quantity * std_price
                stacks[record.id].append(FifoCandidate(quantity, quantity * std_price))
                continue

            value = 0
            fifo_stack, qty_on_first_move = fifo_stacks[record.id]
            for index, (move, qty) in enumerate(fifo_stack):
                is_partial = index == 0 and qty_on_first_move
                valued_qty = qty_on_first_move if is_partial else qty
                valued_value = move.value
                if is_partial or by_lot:
                    valued_value = move.value * valued_qty / move.qty if move.qty else 0
                value += valued_value
                stacks[record.id].append(FifoCandidate(valued_qty, valued_value))
            std_prices[record.id] = value / quantity if quantity else std_price
            values[record.id] = value

        if correction:
            self._correct_fifo_moves(std_prices, values, stacks, at_date, lots=lots)
        return std_prices, values

    def _correct_fifo_moves(self, std_prices, values, stacks, from_date, lots=None):
        """ Replay the moves done after `from_date` on the given stacks, in order to update the
        value of the outgoing ones. `std_prices` and `values` are updated accordingly.
        """
        by_lot = lots is not None
        next_changes = self._get_next_cost_changes(from_date, lots=lots)
        new_values = {}
        round_value = self.env.company.currency_id.round
        moves_domain = self._get_valued_moves_domain(lots=lots) & Domain('date', '>', from_date)
        moves = self.env['stock.move'].search_fetch(moves_domain, ['id'], order='date, id')
        for move in moves._iter_valued_moves(by_lot=by_lot):
            for record_id, qty in (move.qty_by_lot.items() if by_lot else ((move.product_id, move.qty),)):
                if record_id not in std_prices:
                    continue
                stack = stacks[record_id]
                unit_price = std_prices[record_id]
                changes = next_changes.get(record_id)
                while changes and changes[-1][0] <= move.date:
                    unit_price = changes.pop()[1]
                    stack = stacks[record_id] = deque(FifoCandidate(m.quantity, m.quantity * unit_price, m.out_move) for m in stack)

                if move.is_in:
                    unit_price = move.value / move.qty if move.qty else unit_price
                    while qty > 0 and stack and stack[0].quantity < 0:
                        shortage = stack.popleft()
                        filled = min(-shortage.quantity, qty)
                        if out_move := shortage.out_move:
                            old_unit = shortage.value / shortage.quantity
                            old_value = new_values.get(out_move.id, out_move.value)
                            new_value = round_value(old_value + filled * (old_unit - unit_price))
                            if new_value != old_value:
                                new_values[out_move.id] = new_value
                        qty -= filled
                        remaining_qty = shortage.quantity + filled
                        if remaining_qty < 0:
                            stack.appendleft(FifoCandidate(remaining_qty, remaining_qty * unit_price, out_move))
                    if qty > 0:
                        stack.append(FifoCandidate(qty, qty * unit_price))
                elif move.is_out:
                    out_value = 0
                    while qty > 0 and stack and stack[0].quantity > 0:
                        candidate = stack.popleft()
                        if candidate.quantity > qty:
                            consumed_value = candidate.value * qty / candidate.quantity
                            stack.appendleft(FifoCandidate(candidate.quantity - qty, candidate.value - consumed_value))
                            out_value += consumed_value
                            qty = 0
                        else:
                            out_value += candidate.value
                            qty -= candidate.quantity
                    if qty > 0:
                        out_value += qty * unit_price
                        stack.append(FifoCandidate(-qty, -qty * unit_price, move))
                    if by_lot:
                        # The value of the move is the sum of the values of its lots
                        new_values[move.id] = round_value(new_values.get(move.id, move.value) - out_value)
                    elif move.value != -out_value:
                        new_values[move.id] = round_value(-out_value)
                std_prices[record_id] = unit_price

        for record_id in std_prices:
            values[record_id] = sum(candidate.value for candidate in stacks[record_id])
        self.env['stock.move']._set_replayed_values(new_values)

    def _get_fifo_value(self, quantity, lot=None, stack_size_extra_qty=0):
        """ Returns the value for the next outgoing product base on the qty give as argument."""
        self.ensure_one()
        if self.uom_id.compare(quantity, 0) <= 0:
            std_price = lot.standard_price if lot else self.standard_price
            return quantity * std_price

        fifo_cost = 0
        fifo_stack, qty_on_first_move = self._get_fifo_stack(lot=lot, stack_size_extra_qty=stack_size_extra_qty)
        last_move = False
        # Going up to get the quantity in the argument
        while quantity > 0 and fifo_stack:
            move = fifo_stack.pop(0)
            last_move = move
            move_value = move.value
            if qty_on_first_move:
                valued_qty = move._get_valued_qty()
                in_qty = qty_on_first_move
                in_value = move_value * in_qty / valued_qty
                qty_on_first_move = 0
            else:
                in_qty = move._get_valued_qty(lot=lot)
                in_value = move_value
                if lot:
                    valued_qty = move._get_valued_qty()
                    in_value = in_value * in_qty / valued_qty if valued_qty else 0
            if in_qty > quantity:
                in_value = in_value * quantity / in_qty
                in_qty = quantity
            fifo_cost += in_value
            quantity -= in_qty
        # When we required more quantity than available we extrapolate with the last known price
        if quantity > 0:
            if last_move and last_move.quantity:
                fifo_cost += quantity * (last_move.value / last_move.quantity)
            else:
                fifo_cost += quantity * self.standard_price
        return fifo_cost

    def _get_fifo_stack(self, lot=None, at_date=None, allow_negative=False, stack_size_extra_qty=0):
        """ :param allow_negative: when the on hand is negative (oversold), build a stack of
            the outgoing moves that make up that shortage instead of returning an empty
            one. Only the re-costing/replay paths want this; a plain consumption does not,
            as it has nothing on hand to consume and extrapolates the price instead.
        :param stack_size_extra_qty: quantity to add to the on-hand stack size, for when
            ``qty_available`` no longer reflects the valuation moment (e.g. out moves
            valued once done, or several moves validated together).
        """
        if lot:
            fifo_stack_size = lot.product_qty
        else:
            fifo_stack_size = self._with_valuation_context().with_context(to_date=at_date).qty_available
        record = lot or self
        stack, qty_on_first_move = self._get_fifo_stacks(
            {record.id: fifo_stack_size + stack_size_extra_qty}, lots=lot or None, at_date=at_date, allow_negative=allow_negative,
        )[record.id]
        return list(self.env['stock.move'].browse(move.id for move, __ in stack)), qty_on_first_move

    def _get_fifo_stacks(self, quantities, lots=None, at_date=None, allow_negative=False):
        """ Build the stacks of several products or lots at once, see `_get_fifo_stack()`.

        A positive on hand is covered by incoming moves; a negative one (oversold) is
        made of the outgoing moves whose delivered quantity was not in stock. In the
        latter case the stack holds those out moves and their remaining quantity is
        negative, so a later incoming move can find them and re-cost them.

        :param quantities: quantity on hand by product id, or by lot id if `lots` is given
        :param lots: if given, build the stacks of these lots instead of those of the products
        :return: for each id of `quantities`, the list of `(ValuedMove, valued quantity)` and
            the quantity remaining on the first move
        """
        by_lot = lots is not None
        uoms = {record.id: (record.product_id if by_lot else record).uom_id for record in (lots if by_lot else self)}
        stacks = {id_: [] for id_ in quantities}
        first_quantities = dict.fromkeys(quantities, 0)

        for sign, is_valued_fname in ((1, 'is_in'), (-1, 'is_out')):
            if sign < 0 and not allow_negative:
                # Nothing on hand to consume; leave the stack empty so the caller extrapolates.
                continue
            to_build = [id_ for id_, qty in quantities.items() if uoms[id_].compare(qty, 0) == sign]
            # Limit the memory usage since a stack is a small part of the moves that are read
            for ids in split_every(1000, to_build):
                remaining = {id_: abs(quantities[id_]) for id_ in ids}
                # Arbitrary limit as we can't guess how many moves correspond to the quantity
                offset, limit = 0, 10
                while remaining:
                    ranked_moves = self._get_ranked_moves(is_valued_fname, list(remaining), by_lot, at_date, offset, limit)
                    moves = self.env['stock.move'].browse(OrderedSet(move_id for __, move_id in ranked_moves))
                    move_by_id = {move.id: move for move in moves._iter_valued_moves(by_lot=by_lot)}
                    count = defaultdict(int)
                    for id_, move_id in ranked_moves:
                        count[id_] += 1
                        if id_ not in remaining:
                            continue
                        move = move_by_id[move_id]
                        qty = move.qty_by_lot[id_] if by_lot else move.qty
                        stacks[id_].append((move, qty))
                        first_quantities[id_] = sign * min(qty, remaining[id_])
                        remaining[id_] -= qty
                        if uoms[id_].compare(remaining[id_], 0) <= 0:
                            del remaining[id_]
                    remaining = {id_: qty for id_, qty in remaining.items() if count[id_] == limit}
                    offset += limit
                    limit *= 10

        return {id_: (stack[::-1], first_quantities[id_]) for id_, stack in stacks.items()}

    def _get_ranked_moves(self, is_valued_fname, ids, by_lot, at_date, offset, limit):
        """ Return the `(product or lot id, move id)` of the last valued moves of each product
        or lot, from the most recent one.
        """
        domain = Domain([('company_id', '=', self.env.company.id), (is_valued_fname, '=', True)])
        domain &= Domain('product_id', 'in', self.ids if by_lot else ids)
        if at_date:
            domain &= Domain('date', '<=', at_date)
        query = self.env['stock.move']._search(domain)
        move = query.table
        key = move.product_id
        if by_lot:
            line_query = self.env['stock.move.line']._search([('lot_id', 'in', ids)], bypass_access=True)
            line = line_query.table
            line_query.groupby = SQL("%s, %s", line.move_id, line.lot_id)
            query.add_join('JOIN', 'lot_move', line_query.subselect(
                SQL("%s AS move_id", line.move_id), SQL("%s AS lot_id", line.lot_id),
            ), SQL("lot_move.move_id = %s", move.id))
            key = SQL.identifier('lot_move', 'lot_id')
        ranked = query.subselect(
            SQL("%s AS key_id", key),
            SQL("%s AS move_id", move.id),
            SQL("ROW_NUMBER() OVER (PARTITION BY %s ORDER BY %s DESC, %s DESC) AS rank", key, move.date, move.id),
        )
        return self.env.execute_query(SQL(
            "SELECT key_id, move_id FROM %s ranked WHERE rank > %s AND rank <= %s ORDER BY key_id, rank",
            ranked, offset, offset + limit,
        ))

    def _update_standard_price(self, extra_value=None, extra_quantity=None):
        if extra_value is not None or extra_quantity is not None:
            super()._update_standard_price(extra_value=extra_value, extra_quantity=extra_quantity)
        products_by_cost_method = defaultdict(set)
        self_ctx = self.with_context(disable_auto_revaluation=True, mail_notrack=True)
        for product in self_ctx:
            if product.lot_valuated and product.cost_method != 'standard':
                product.sudo().standard_price = product.with_context(allowed_company_ids=self.env.company.ids).avg_cost
                continue
            products_by_cost_method[product.cost_method].add(product.id)
        for cost_method, product_ids in products_by_cost_method.items():
            products = self_ctx.env['product.product'].browse(product_ids)
            if cost_method == 'standard':
                continue
            if cost_method == 'fifo':
                last_in_by_product = products._get_last_in_by_product()
                for product, valued_product in zip(products, products._with_valuation_context()):
                    qty_available = valued_product.qty_available
                    if product.uom_id.compare(qty_available, 0) > 0:
                        product.sudo().standard_price = product.total_value / qty_available
                    elif last_in := last_in_by_product.get(product):
                        if last_in_price_unit := last_in._get_price_unit():
                            product.sudo().standard_price = last_in_price_unit
                continue
            if cost_method == 'average':
                new_standard_price_by_product = products._run_avco(force_recompute=True)[0]
                for product in products:
                    if product.id in new_standard_price_by_product:
                        product.sudo().standard_price = new_standard_price_by_product[product.id]


class ProductCategory(models.Model):
    _inherit = 'product.category'

    property_cost_method = fields.Selection(
        selection_add=[('fifo', "First In First Out (FIFO)")],
        ondelete={'fifo': 'set default'},
    )
    anglo_saxon_accounting = fields.Boolean(
        string="Use Anglo-Saxon Accounting", compute="_compute_anglo_saxon_accounting",
        help="If checked, the product will be valued using the Anglo-Saxon accounting method.")

    @api.depends_context('company')
    def _compute_anglo_saxon_accounting(self):
        self.anglo_saxon_accounting = self.env.company.anglo_saxon_accounting

    def write(self, vals):
        products_to_update = self.env['product.product']
        if 'property_cost_method' in vals:
            updated_categories = self.filtered(lambda c: c.property_cost_method != vals['property_cost_method'])
            if updated_categories:
                products_to_update = self.env['product.product'].search([('categ_id', 'in', updated_categories.ids)])
        res = super().write(vals)
        if products_to_update:
            products_to_update._correct_inventory_valuation(self.env.company._get_last_closing_date())
            products_to_update._update_standard_price()
        products_lot_valuated = products_to_update.filtered(lambda p: p.lot_valuated)
        if products_lot_valuated:
            self.env['stock.lot'].sudo().search([('product_id', 'in', products_lot_valuated.ids)])._update_standard_price()
        return res
