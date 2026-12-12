from odoo import api, fields, models

class StockSectionDisplay(models.Model):
    _inherit = 'stock.section.display'

    production_id = fields.Many2one('mrp.production', 'Manufacturing Order', index=True, ondelete='cascade')
    # TODO : Move stock.move O2M in stock and give a neutral name to be reused by other modules?
    production_line_ids = fields.One2many('stock.move', 'stock_section_display_id', copy=True)

    bom_id = fields.Many2one('mrp.bom', 'Bill of Materials', index=True, ondelete='cascade')
    bom_line_ids = fields.One2many('mrp.bom.line', 'stock_section_display_id', copy=True)

    def _get_section_lines(self):
        if self.production_id:
            return self.production_line_ids
        if self.bom_id:
            return self.bom_line_ids
        return super()._get_section_lines()

    def _prepare_section_values(self):
        self.ensure_one()
        return {
            'name': self.name,
            'sequence': self.sequence,
            'section_qty': self.section_qty,
            'template_id': self.template_id.id,
        }
