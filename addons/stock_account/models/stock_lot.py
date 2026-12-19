# Part of Odoo. See LICENSE file for full copyright and licensing details.
from collections import defaultdict

from odoo import _, api, fields, models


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
        is_valued_qty_cache_local = 'valued_qty_by_move_cache' not in self.env.cr.cache
        if is_valued_qty_cache_local:
            self.env.cr.cache['valued_qty_by_move_cache'] = {}
        for company in self.env.companies:
            lots = self.with_company(company.id).with_context(allowed_company_ids=company.ids)
            lots = lots._with_valuation_context()
            avco_lots_ids, fifo_lots_ids = [], []
            for lot in lots:
                if lot.lot_valuated:
                    if lot.product_id.cost_method == 'average':
                        avco_lots_ids.append(lot.id)
                    elif lot.product_id.cost_method not in ('standard', 'average'):
                        fifo_lots_ids.append(lot.id)
            avco_lots = lots.env['stock.lot'].browse(avco_lots_ids).with_context(warehouse_id=False)._origin
            fifo_lots = lots.env['stock.lot'].browse(fifo_lots_ids).with_context(warehouse_id=False)._origin
            _, _, _, value_by_lot_id = avco_lots.product_id._run_average_batch_lot(
                at_date=at_date,
                force_recompute=True,
                lots=avco_lots,
            )
            fifo_lots._fields['product_qty'].compute_value(fifo_lots)
            fifo_value_by_lot = fifo_lots.product_id._get_fifo_cost_by_stock_item(
                fifo_lots,
                {lot: lot.product_qty for lot in fifo_lots},
                at_date,
            ) if fifo_lots else {}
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
                    fifo_value = fifo_value_by_lot.get(lot, 0.0)
                    total_value = fifo_value * qty_valued / qty_available
                    total_value_by_lot_id[lot.id] += company.currency_id._convert(total_value, self.env.company.currency_id)
                    valued_quantity_by_lot_id[lot.id] += qty_valued

        for lot in self:
            lot.total_value = total_value_by_lot_id[lot.id]
            quantity = valued_quantity_by_lot_id[lot.id]
            lot.avg_cost = total_value_by_lot_id[lot.id] / quantity if quantity else 0

        # Verify cache ownership: The cursor cache might have been initialized
        # by an upstream caller (e.g., `_compute_value` on `product.product`).
        # We must confirm this method actually introduced the cache before proceeding.
        if is_valued_qty_cache_local:
            self.env.cr.cache.pop('valued_qty_by_move_cache')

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
