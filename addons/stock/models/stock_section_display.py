from odoo import api, fields, models
from odoo.fields import Command


class StockSectionDisplay(models.Model):
    _name = 'stock.section.display'
    _description = 'Instantiated Section'
    _order = 'sequence, id'

    template_id = fields.Many2one('stock.section.template', groups='stock.group_stock_user')
    name = fields.Char('Name')
    section_qty = fields.Float('Quantity', digits='Product Unit', default=1.0)
    sequence = fields.Integer('Sequence')

    _section_qty_positive = models.Constraint(
        'CHECK (section_qty>=0)',
        'All section quantities must be greater or equal to 0.\nSections with 0 quantities can be used as optional sections, but product ratio will be lost.',
    )

    def _get_section_lines(self):
        return NotImplemented

    def action_save_as_template(self):
        self.ensure_one()
        lines = self._get_section_lines().sorted(lambda line: (line.sequence, line.id))
        template = self.env['stock.section.template'].create({
            'name': self.name,
            'company_id': lines.company_id[:1].id if lines else self.env.company.id,
            'product_qty': self.section_qty,
            'line_ids': [
                Command.create(line._prepare_stock_section_template_line_values())
                for line in lines
            ],
        })
        self.template_id = template
        return template.id


class StockSectionDisplayLineMixin(models.AbstractModel):
    '''Mixin for Line Models
    '''
    _name = 'stock.section.display.line.mixin'
    _description = 'Mixin for Template Section Models'

    stock_section_display_id = fields.Many2one(
        'stock.section.display', string='Template Section',
        compute='_compute_stock_section_display_id', store=True, index='btree_not_null')

    def _compute_stock_section_display_id(self):
        for line in self:
            sections = line._get_document_sections().sorted(lambda s: (s.sequence, s.id))
            line.stock_section_display_id = sections.filtered(lambda s: s.sequence <= line.sequence)[-1:]

    def _get_document_sections(self):
        return NotImplemented

    @api.model
    def get_product_qty_field(self):
        if 'product_qty' in self._fields:
            return 'product_qty'
        return NotImplemented

    @api.model
    def get_product_uom_field(self):
        if 'uom_id' in self._fields:
            return 'uom_id'
        return NotImplemented

    def _prepare_stock_section_template_line_values(self):
        self.ensure_one()
        return {
            'sequence': self.sequence,
            'product_id': self.product_id.id,
            'product_qty': self[self.get_product_qty_field()],
            'uom_id': self[self.get_product_uom_field()].id,
        }
