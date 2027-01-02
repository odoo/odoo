from odoo import api, fields, models


class StockSectionTemplate(models.Model):
    _name = 'stock.section.template'
    _description = 'Saved Section'
    _order = 'name, id'
    _check_company_auto = True

    name = fields.Char('Section Name', required=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, index=True)
    product_qty = fields.Float('Quantity', digits='Product Unit', default=1.0, required=True)
    line_ids = fields.One2many('stock.section.template.line', 'template_id', 'Components', copy=True)
    line_count = fields.Integer('# Components', compute='_compute_line_count')

    _product_qty_positive = models.Constraint(
        'CHECK (product_qty>=0)',
        'All section quantities must be greater or equal to 0.\nSections with 0 quantities can be used as optional sections, but product ratio will be lost.',
    )

    @api.depends('line_ids')
    def _compute_line_count(self):
        for template in self:
            template.line_count = len(template.line_ids)


class StockSectionTemplateLine(models.Model):
    _name = 'stock.section.template.line'
    _description = 'Component of a Saved Section'
    _order = 'sequence, id'
    _check_company_auto = True

    template_id = fields.Many2one('stock.section.template', required=True, index=True, ondelete='cascade')
    company_id = fields.Many2one(related='template_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    product_id = fields.Many2one('product.product', 'Component', required=True, check_company=True)
    product_qty = fields.Float(
        'Quantity', digits='Product Unit', default=1.0,
        compute='_compute_product_qty', store=True, readonly=False)
    template_qty = fields.Float(
        digits='Product Unit', compute='_compute_product_qty', store=True, readonly=False)
    uom_id = fields.Many2one(
        'uom.uom', 'Unit', required=True,
        compute='_compute_uom_id', store=True, readonly=False, precompute=True)

    @api.depends('product_id')
    def _compute_uom_id(self):
        for line in self:
            if line.product_id and not line.uom_id:
                line.uom_id = line.product_id.uom_id

    @api.depends('template_id.product_qty')
    def _compute_product_qty(self):
        for line in self:
            new_qty = line.template_id.product_qty
            old_qty = line.template_qty
            line.product_qty *= new_qty / old_qty if new_qty and old_qty else 1
            line.template_qty = new_qty or old_qty

    @api.onchange('template_id')
    def _onchange_template_id(self):
        self.template_qty = self.template_id.product_qty

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if 'product_qty' in vals and 'template_qty' not in vals and vals.get('template_id'):
                vals['template_qty'] = self.env['stock.section.template'].browse(vals['template_id']).product_qty
        return super().create(vals_list)

    def write(self, vals):
        if 'product_qty' not in vals or 'template_qty' in vals:
            return super().write(vals)
        for template, lines in self.grouped('template_id').items():
            template = self.env['stock.section.template'].browse(vals.get('template_id', template.id))
            super(StockSectionTemplateLine, lines).write({**vals, 'template_qty': template.product_qty})
        return True
