# Part of Odoo. See LICENSE file for full copyright and licensing details.
from collections import defaultdict

from odoo import _, api, fields, models
from odoo.tools import SQL


class StockLot(models.Model):
    _inherit = 'stock.lot'

    lot_valuated = fields.Boolean(related='product_id.lot_valuated', readonly=True, store=False)
    avg_cost = fields.Monetary(string="Average Cost", compute='_compute_value', compute_sudo=True, store=False, readonly=True, currency_field='company_currency_id')
    total_value = fields.Monetary(string="Total Value", compute='_compute_value', compute_sudo=True, currency_field='company_currency_id')
    company_currency_id = fields.Many2one('res.currency', 'Valuation Currency', compute='_compute_value', compute_sudo=True)
    standard_price = fields.Float(
        "Cost", company_dependent=True,
        min_display_digits='Product Price', groups="base.group_user",
        help="""Value of the lot (automatically computed in AVCO).
        Used to value the product when the purchase cost is not known (e.g. inventory adjustment).
        Used to compute margins on sale orders."""
    )

    @api.depends('product_id.lot_valuated', 'product_id.product_tmpl_id.lot_valuated', 'product_id.stock_move_ids.value', 'standard_price')
    @api.depends_context('to_date', 'company', 'warehouse_id', 'allowed_company_ids')
    def _compute_value(self):
        """Compute totals of multiple svl related values"""
        company_id = self.env.company
        self.company_currency_id = company_id.currency_id
        at_date = fields.Datetime.to_datetime(self.env.context.get('to_date'))
        total_value_by_lot_id = defaultdict(float)
        valued_quantity_by_lot_id = defaultdict(float)
        valued_qty_by_move = {}
        for company in self.env.companies:
            lots = self.with_company(company.id).with_context(allowed_company_ids=company.ids)
            lots = lots._with_valuation_context()
            avco_lots = lots.filtered(
            lambda l: l.lot_valuated and l.product_id.cost_method == 'average').with_context(
                warehouse_id=False)._origin
            _, _, _, value_by_lot_id = avco_lots.product_id._run_average_batch_lot(
                at_date=at_date,
                force_recompute=True,
                lots=avco_lots,
            )
            # PERF: fetch the incoming moves of all fifo lots at once instead of one search per lot
            fifo_lots = lots.filtered(lambda l: l.lot_valuated and l.product_id.cost_method == 'fifo' and not l.product_id.uom_id.is_zero(l.product_qty))
            fifo_moves_by_lot = {}
            if fifo_lots:
                domain = [
                    ('product_id', 'in', fifo_lots.product_id.ids),
                    ('company_id', '=', company.id),
                    ('move_line_ids.lot_id', 'in', fifo_lots.ids),
                    ('is_in', '=', True),
                ]
                if at_date:
                    domain.append(('date', '<=', at_date))
                lots.env['stock.move'].flush_model(['date'])
                # Only the latest moves of a lot are needed to fill its fifo stack, _run_fifo_get_stack pages past them
                rows = lots.env.execute_query(SQL("""
                    SELECT lot_id, ARRAY_AGG(move_id ORDER BY rn)
                      FROM (SELECT ml.lot_id, m.id AS move_id,
                                   ROW_NUMBER() OVER (PARTITION BY ml.lot_id ORDER BY m.date DESC, m.id DESC) AS rn
                              FROM (SELECT DISTINCT lot_id, move_id FROM stock_move_line WHERE lot_id IN %s) ml
                              JOIN stock_move m ON m.id = ml.move_id
                             WHERE m.id IN %s) moves
                     WHERE rn <= 100
                  GROUP BY lot_id
                """, tuple(fifo_lots.ids), lots.env['stock.move']._search(domain).subselect()))
                fifo_moves_by_lot = {lot_id: lots.env['stock.move'].browse(ids) for lot_id, ids in rows}
                moves = lots.env['stock.move'].browse({move_id for _, ids in rows for move_id in ids})
                moves.fetch(['state', 'is_in', 'value', 'move_line_ids'])
                moves.move_line_ids.fetch(['company_id', 'location_id', 'location_dest_id', 'lot_id', 'owner_id', 'picked', 'quantity_product_uom'])
            for lot in lots:
                if not lot.lot_valuated:
                    continue
                valuated_product = lot.product_id
                qty_valued = lot.product_qty
                qty_available = lot.with_context(warehouse_id=False).product_qty
                if valuated_product.uom_id.is_zero(qty_valued):
                    continue
                elif valuated_product.cost_method == 'standard' or valuated_product.uom_id.is_zero(qty_available):
                    total_value = lot.standard_price * qty_valued
                    total_value_by_lot_id[lot.id] += company.currency_id._convert(total_value, self.env.company.currency_id)
                    valued_quantity_by_lot_id[lot.id] += qty_valued
                elif valuated_product.cost_method == 'average':
                    total_value = value_by_lot_id.get(lot.id, 0.0) * qty_valued / qty_available
                    total_value_by_lot_id[lot.id] += company.currency_id._convert(total_value, self.env.company.currency_id)
                    valued_quantity_by_lot_id[lot.id] += qty_valued
                else:
                    fifo_value = valuated_product.with_context(warehouse_id=False, valued_qty_by_move=valued_qty_by_move, fifo_moves_by_lot=fifo_moves_by_lot)._run_fifo(qty_available, at_date=at_date, lot=lot.with_context(warehouse_id=False))
                    total_value = fifo_value * qty_valued / qty_available
                    total_value_by_lot_id[lot.id] += company.currency_id._convert(total_value, self.env.company.currency_id)
                    valued_quantity_by_lot_id[lot.id] += qty_valued

        for lot in self:
            lot.total_value = total_value_by_lot_id[lot.id]
            quantity = valued_quantity_by_lot_id[lot.id]
            lot.avg_cost = total_value_by_lot_id[lot.id] / quantity if quantity else 0

    # TODO: remove avg cost column in master and merge the two compute methods
    def _compute_avg_cost(self):
        # DEPRECATED: This method is no longer used.
        self.avg_cost = 0.0

    @api.model_create_multi
    def create(self, vals_list):
        lots = super().create(vals_list)
        for product, lots_by_product in lots.grouped('product_id').items():
            if product.lot_valuated:
                lots_by_product.filtered(lambda lot: not lot.standard_price).with_context(disable_auto_revaluation=True).write({
                    'standard_price': product.standard_price,
                })
        return lots

    def write(self, vals):
        old_price = False
        if 'standard_price' in vals and not self.env.context.get('disable_auto_revaluation'):
            old_price = {lot: lot.standard_price for lot in self}
        res = super().write(vals)
        if old_price:
            self._change_standard_price(old_price)
        return res

    def _update_standard_price(self):
        # TODO: Add extra value and extra quantity kwargs to avoid total recomputation
        lots = self.with_context(allowed_company_ids=self.env.company.ids)._with_valuation_context()
        avco_lots = lots.filtered(
            lambda l: l.lot_valuated and l.product_id.cost_method == 'average').with_context(
                warehouse_id=False, disable_auto_revaluation=True)
        _, _, std_price_by_lot_id, _ = avco_lots.product_id._run_average_batch_lot(
            lots=avco_lots,
            force_recompute=True,
        )
        for lot in lots:
            lot = lot.with_context(disable_auto_revaluation=True)
            if not lot.product_id.lot_valuated:
                continue
            if lot.product_id.cost_method == 'standard':
                if not lot.standard_price:
                    lot.standard_price = lot.product_id.standard_price
                continue
            elif lot.product_id.cost_method == 'average':
                lot.standard_price = std_price_by_lot_id.get(lot.id, 0.0)
            else:
                lot.standard_price = lot.product_id._run_fifo_batch(lot=lot)[0].get(lot.product_id.id, lot.standard_price)

    def _change_standard_price(self, old_price):
        """Helper to create the stock valuation layers and the account moves
        after an update of standard price.

        :param new_price: new standard price
        """
        product_values = []
        for lot in self:
            if lot.product_id.cost_method != 'average' or lot.standard_price == old_price:
                continue
            product = lot.product_id
            product_values.append({
                'product_id': product.id,
                'lot_id': lot.id,
                'value': lot.standard_price,
                'company_id': product.company_id.id or self.env.company.id,
                'date': fields.Datetime.now(),
                'description': _('%(lot)s price update from %(old_price)s to %(new_price)s by %(user)s',
                    lot=lot.name, old_price=old_price, new_price=lot.standard_price, user=self.env.user.name)
            })
        self.env['product.value'].sudo().create(product_values)

    def _with_valuation_context(self):
        return self.with_context(self.env['product.product']._with_valuation_context().env.context)
