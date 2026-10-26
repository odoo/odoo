from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    ns_pid = fields.Char('NS-PID', compute="_compute_manufacturing_pid", inverse="_inverse_manufacturing_pid", help="Non-standardised manufacturer product identifier assigned by a manufacturer, producer or product supplier")

    def _compute_manufacturing_pid(self):
        for template in self:
            if template.product_variant_count == 1:
                template.manufacturing_pid = template.product_variant_id.manufacturing_pid
            else:
                template.manufacturing_pid = False

    def _inverse_manufacturing_pid(self):
        for template in self:
            if template.product_variant_count == 1:
                template.product_variant_id.manufacturing_pid = template.manufacturing_pid
