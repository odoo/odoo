from odoo import api, fields, models


class PosPackOperationLot(models.Model):
    _name = 'pos.pack.operation.lot'
    _description = "Specify product lot/serial number in pos order line"
    _rec_name = "lot_name"
    _inherit = ['pos.load.mixin']

    pos_order_line_id = fields.Many2one('pos.order.line', index='btree_not_null')
    order_id = fields.Many2one('pos.order', related="pos_order_line_id.order_id", readonly=False)
    lot_name = fields.Char('Lot Name')
    qty = fields.Float(
        'Quantity', digits='Product Unit',
        help="Quantity taken from this lot. Empty: the whole line, or one unit for a serial number.")
    product_id = fields.Many2one('product.product', related='pos_order_line_id.product_id', readonly=False)

    @api.model
    def _load_pos_data_domain(self, data):
        return [('pos_order_line_id', 'in', data['pos.order.line'].ids)]

    @api.model
    def _load_pos_data_dependencies(self):
        return ['pos.order.line']

    @api.model
    def _load_pos_data_fields(self, config):
        return ['lot_name', 'qty', 'pos_order_line_id', 'write_date']
