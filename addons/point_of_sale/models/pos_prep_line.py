from odoo import fields, models, api
from uuid import uuid4


class PosPrepLine(models.Model):
    _name = 'pos.prep.line'
    _description = 'Pos Preparation Line'
    _parent_name = 'combo_parent_id'
    _inherit = ['pos.load.mixin']

    prep_order_id = fields.Many2one('pos.prep.order', string='Preparation Order', ondelete='cascade', index='btree_not_null')
    pos_order_line_id = fields.Many2one('pos.order.line', string="Original pos order line", index='btree_not_null')
    quantity = fields.Float('Quantity', required=True)
    uuid = fields.Char(string='Uuid', readonly=True, default=lambda self: str(uuid4()), copy=False)
    cancelled = fields.Float("Quantity of cancelled product", default=0)
    combo_line_ids = fields.One2many('pos.prep.line', 'combo_parent_id')
    product_id = fields.Many2one('product.product', string="Product ID")
    attribute_value_ids = fields.Many2many('product.template.attribute.value', 'pos_prep_line_product_template_attribute_value_rel', string="Selected Attributes")

    # PoS orderline computed fields, we cannot use related fields because the pos line can be deleted
    combo_parent_id = fields.Many2one('pos.prep.line', compute="_compute_combo_fields", store=True, index='btree_not_null')

    @api.depends('pos_order_line_id', 'pos_order_line_id.combo_line_ids', 'pos_order_line_id.combo_parent_id')
    def _compute_combo_fields(self):
        for line in self:
            pos_line = line.pos_order_line_id
            if not pos_line.exists():
                continue
            if pos_line.combo_parent_id:
                line.combo_parent_id = pos_line.combo_parent_id.prep_line_ids.filtered(
                    lambda pl: pl.prep_order_id == line.prep_order_id
                )

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.prep_order_id.pos_order_id._mark_early_preparations_pending()
        return lines

    @api.model
    def _load_pos_data_domain(self, data):
        return [('prep_order_id', 'in', data['pos.prep.order'].ids)]
