from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    ns_pid = fields.Char('NS-PID', compute="_compute_ns_pid", inverse="_inverse_ns_pid", help="Non-standardised manufacturer product identifier assigned by a manufacturer, producer or product supplier")

    def _compute_ns_pid(self):
        for template in self:
            if template.product_variant_count == 1:
                template.ns_pid = template.product_variant_id.ns_pid
            else:
                template.ns_pid = False

    def _inverse_ns_pid(self):
        for template in self:
            if template.product_variant_count == 1:
                template.product_variant_id.ns_pid = template.ns_pid
