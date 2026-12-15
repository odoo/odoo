from odoo import models


class ProductProduct(models.Model):
    _inherit = 'product.product'

    def _get_kit_product_quantities(self, sol):
        return {}
