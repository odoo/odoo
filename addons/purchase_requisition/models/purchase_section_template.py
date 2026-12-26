# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class PurchaseSectionTemplate(models.Model):
    _name = 'purchase.section.template'
    _description = "Purchase Section Template"
    _order = 'id desc'

    name = fields.Char(string="Name", required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', string="Company", default=lambda self: self.env.company)
    line_ids = fields.One2many('purchase.section.template.line', 'template_id', string="Lines", copy=True)

    def prepare_order_lines(self, order_changes, fields_spec):
        """Return `purchase.order.line` values for each line of the template, computed with
        onchange in the context of the given (possibly unsaved) order.

        The product onchange replaces the quantity and unit with the vendor's suggestion, so the
        template's own quantity and unit are returned next to the values, for the client to set
        afterwards (which recomputes the price for that quantity).

        :return: list of {'values': dict, 'product_qty': float, 'uom_id': dict} (the last two
            only for product lines)
        """
        self.ensure_one()
        result = []
        for line in self.line_ids:
            values = self.env['purchase.order.line'].onchange(
                {**line._prepare_order_line_values(), **order_changes}, [], fields_spec,
            ).get('value', {})
            item = {'values': values}
            if not line.display_type:
                item['product_qty'] = line.product_qty
                item['uom_id'] = {'id': line.uom_id.id, 'display_name': line.uom_id.display_name}
            result.append(item)
        return result
