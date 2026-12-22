# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class PurchaseSectionTemplateLine(models.Model):
    _name = 'purchase.section.template.line'
    _description = "Purchase Section Template Line"
    _order = 'template_id, sequence, id'

    template_id = fields.Many2one(
        'purchase.section.template', string="Section Template",
        required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='template_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    display_type = fields.Selection([
        ('line_section', "Section"),
        ('line_subsection', "Subsection"),
        ('line_note', "Note"),
    ], default=False)
    name = fields.Text(string="Description")
    product_id = fields.Many2one('product.product', string="Product", domain=[('purchase_ok', '=', True)])
    product_qty = fields.Float(string="Quantity", digits='Product Unit', default=1.0)
    uom_id = fields.Many2one(
        'uom.uom', string="Unit",
        compute='_compute_uom_id', store=True, readonly=False, precompute=True)

    @api.depends('product_id')
    def _compute_uom_id(self):
        for line in self:
            line.uom_id = line.product_id.uom_id

    def _prepare_order_line_values(self):
        self.ensure_one()
        if self.display_type:
            return {'display_type': self.display_type, 'name': self.name}
        vals = {
            'product_id': self.product_id.id,
            'product_qty': self.product_qty,
            'uom_id': self.uom_id.id,
        }
        if self.name:
            vals['name'] = self.name
        return vals
