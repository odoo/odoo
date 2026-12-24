from odoo import models


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _get_cogs_lines_vals(self):
        # Session closing moves get their COGS from the stock moves, see pos.session
        if self.pos_session_ids:
            return []
        return super()._get_cogs_lines_vals()

    def _get_invoiced_lot_values(self):
        self.ensure_one()

        lot_values = super()._get_invoiced_lot_values()

        if self.state == 'draft':
            return lot_values

        # user may not have access to POS orders, but it's ok if they have
        # access to the invoice
        for order in self.sudo().pos_order_ids:
            for line in order.lines:
                pack_lots_by_name = line.pack_lot_ids.grouped('lot_name')
                sign = -1 if line.product_id.tracking == 'lot' and line.qty < 0 else 1
                for lot_name, qty in line._get_qty_by_lot_name().items():
                    lot = pack_lots_by_name[lot_name][:1]
                    stock_lot = self._get_stock_lot_from_pos_lot(lot)
                    lot_values.append({
                        'product_name': lot.product_id.name,
                        'quantity': sign * qty,
                        'uom_name': line.product_uom_id.name,
                        'lot_name': lot.lot_name,
                        'pos_lot_id': lot.id,
                        'lot_id': stock_lot.id,
                    } | (self._extract_extra_invoiced_lot_values(stock_lot) if stock_lot else {}))

        return lot_values

    def _get_stock_lot_from_pos_lot(self, pos_lot):
        """Return the stock lot matching a POS lot name.

        POS order lines store lot/serial numbers in ``pos.pack.operation.lot``.
        Extra invoice lot values, however, are computed from ``stock.lot``.
        """
        self.ensure_one()
        pos_lot.ensure_one()

        if not pos_lot.lot_name:
            return self.env['stock.lot']
        company = pos_lot.order_id.company_id or self.company_id
        return self.env['stock.lot'].sudo().search([
            '|', ('company_id', '=', False), ('company_id', '=', company.id),
            ('product_id', '=', pos_lot.product_id.id),
            ('name', '=', pos_lot.lot_name),
        ], limit=1)
