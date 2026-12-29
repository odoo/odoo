# Part of Odoo. See LICENSE file for full copyright and licensing details.
from collections import defaultdict

from odoo import api, fields, models


class StockLot(models.Model):
    _inherit = 'stock.lot'

    lot_valuated = fields.Boolean(related='product_id.lot_valuated', readonly=True, store=False)
    avg_cost = fields.Monetary(string="Average Cost", compute='_compute_value', compute_sudo=True, readonly=True, currency_field='company_currency_id')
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
        lots = self.with_context(owners=[False, self.env.company.partner_id.id])
        total_value_by_lot_id = defaultdict(float)
        valued_quantity_by_lot_id = defaultdict(float)

        for company in self.env.companies:
            lots = lots.with_company(company.id).with_context(allowed_company_ids=company.ids)

            qty_by_lot = {}
            lot_ids_by_cost_method = defaultdict(list)
            total_values = {}
            for lot, whole_company_lot in zip(lots, lots.with_context(warehouse_id=False)):
                if not lot.lot_valuated:
                    continue
                product = lot.product_id
                qty_valued = lot.product_qty
                qty_available = whole_company_lot.product_qty
                if product.uom_id.is_zero(qty_valued):
                    continue
                qty_by_lot[lot.id] = qty_valued
                if product.cost_method == 'standard' or product.uom_id.is_zero(qty_available):
                    total_values[lot.id] = lot.standard_price * qty_valued
                else:
                    lot_ids_by_cost_method[product.cost_method].append(lot.id)

            for cost_method, lot_ids in lot_ids_by_cost_method.items():
                lots_to_value = lots.browse(lot_ids).with_context(warehouse_id=False)
                products = lots_to_value.product_id
                if cost_method == 'average':
                    values = products._replay_avco(lots=lots_to_value, at_date=at_date)[1]
                else:
                    values = products._replay_fifo(lots=lots_to_value, at_date=at_date)[1]
                for lot in lots_to_value:
                    total_values[lot.id] = values.get(lot.id, 0) * qty_by_lot[lot.id] / lot.product_qty

            for lot_id, total_value in total_values.items():
                total_value_by_lot_id[lot_id] += company.currency_id._convert(total_value, self.env.company.currency_id)
                valued_quantity_by_lot_id[lot_id] += qty_by_lot[lot_id]

        for lot in self:
            lot.total_value = total_value_by_lot_id[lot.id]
            quantity = valued_quantity_by_lot_id[lot.id]
            lot.avg_cost = total_value_by_lot_id[lot.id] / quantity if quantity else 0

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
        lots = self.with_context(owners=[False, self.env.company.partner_id.id], disable_auto_revaluation=True)
        lots = lots.filtered(lambda lot: lot.product_id.lot_valuated)
        for cost_method, lots_to_update in lots.grouped(lambda lot: lot.product_id.cost_method).items():
            if cost_method == 'standard':
                for lot in lots_to_update:
                    if not lot.standard_price:
                        lot.standard_price = lot.product_id.standard_price
                continue
            products = lots_to_update.product_id
            if cost_method == 'average':
                std_prices = products._replay_avco(lots=lots_to_update)[0]
            else:
                std_prices = products._replay_fifo(lots=lots_to_update)[0]
            for lot in lots_to_update:
                lot.standard_price = std_prices.get(lot.id, 0)

    def _change_standard_price(self, old_price):
        """Helper to create the stock valuation layers and the account moves
        after an update of standard price.

        :param new_price: new standard price
        """
        product_values = []
        now = fields.Datetime.now()
        for lot in self:
            product = lot.product_id
            old_value = old_price.get(lot)
            value = lot.standard_price
            if product.cost_method != 'average' or value == old_value:
                continue
            quantity = lot.product_qty
            product_values.append({
                'product_id': product.id,
                'lot_id': lot.id,
                'quantity': quantity,
                'old_cost': old_value,
                'new_cost': value,
                'old_value': old_value * quantity,
                'new_value': value * quantity,
                'value': value,
                'company_id': product.company_id.id or self.env.company.id,
                'date': now,
                'description': self.env._('%(lot)s cost update from %(old_value)s to %(new_value)s for %(quantity)s by %(user)s',
                    lot=lot.name, old_value=old_value, new_value=value, quantity=quantity, user=self.env.user.name)
            })
        self.env['product.value'].sudo().create(product_values)
