from odoo import models, fields


class ProductProduct(models.Model):
    _inherit = 'product.product'

    ns_pid = fields.Char('NS-PID', help="Non-standardised manufacturer product identifier assigned by a manufacturer, producer or product supplier")
