from odoo import models


class ProductProduct(models.Model):
    _inherit = 'product.product'

    def _get_kit_product_quantities(self, sol):
        """Return the remaining kit quantities per product for the user's warehouse,
        based on sale order lines and pending stock moves."""
        kit_products = self.filtered('is_kits')
        kit_sale_lines = sol.filtered(lambda line: line.product_id in kit_products)
        if not kit_sale_lines:
            return {}
        kit_boms = dict(self.bom_ids._bom_find(products=kit_products))
        warehouse = self.env.user.with_company(sol.order_id.company_id.id)._get_default_warehouse_id()
        kit_moves = kit_sale_lines.move_ids.filtered(lambda m: m.warehouse_id == warehouse and m.state != 'done')
        sale_lines_by_product = kit_sale_lines.grouped('product_id')
        move_filters = kit_sale_lines._get_incoming_outgoing_moves_filter()
        return {
            kit_product.id: kit_moves._compute_kit_quantities(
                kit_product, sale_lines.product_uom_qty, bom, move_filters,
            )
            for kit_product, bom in kit_boms.items()
            if (sale_lines := sale_lines_by_product.get(kit_product))
        }
