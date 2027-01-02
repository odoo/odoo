from odoo import api, fields, models, _


class PurchaseSectionTemplate(models.Model):
    _name = 'purchase.section.template'
    _description = "Purchase Section Template"

    name = fields.Char(
        string='Purchase Section Template', copy=False, readonly=True, required=True,
        default=lambda self: _('New'))
    line_ids = fields.One2many('purchase.section.template.line', 'template_id', string="Lines", copy=True)

    def prepare_order_lines(test):
        pass


class PurchaseSectionTemplateLine(models.Model):
    _name = 'purchase.section.template.line'
    _description = "Purchase Section Template Line"
    _order = 'sequence, id'

    sequence = fields.Integer(string='Sequence', default=10)
    template_id = fields.Many2one(
        'purchase.section.template', string="Section Template",
        required=True, ondelete='cascade', index=True)
    name = fields.Text(string="Description")
    product_id = fields.Many2one('product.product', string="Product")
    product_qty = fields.Float(string="Quantity", digits='Product Unit', default=1.0)
    uom_id = fields.Many2one(
        'uom.uom', string="Unit",
        compute='_compute_uom_id', store=True, readonly=False, precompute=True)

    @api.depends('product_id')
    def _compute_uom_id(self):
        for line in self:
            line.uom_id = line.product_id.uom_id
