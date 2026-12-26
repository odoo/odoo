from odoo import models


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _get_lot_line_qty(self, line, move, lines_data, pack_lot):
        qty = super()._get_lot_line_qty(line, move, lines_data, pack_lot)
        if move.bom_line_id:
            qty = move.product_qty
        return qty
