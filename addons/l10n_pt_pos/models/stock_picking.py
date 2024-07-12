from odoo import api, models


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    @api.model
    def _create_picking_from_pos_order_lines(self, location_dest_id, lines, picking_type, partner=False):
        # For `_l10n_pt_documented_elsewhere`: the picking is linked to its order only once validated.
        pickings = super(StockPicking, self.with_context(l10n_pt_pos_sale=True))._create_picking_from_pos_order_lines(
            location_dest_id, lines, picking_type, partner=partner,
        )
        return pickings.with_env(self.env)

    def _l10n_pt_documented_elsewhere(self):
        # A PoS sale is documented by its receipt or invoice.
        if self.env.context.get('l10n_pt_pos_sale'):
            return self
        return super()._l10n_pt_documented_elsewhere() | self.filtered(lambda p: p.pos_order_id or p.pos_session_id)
