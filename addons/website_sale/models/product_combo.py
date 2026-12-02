# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class ProductCombo(models.Model):
    _inherit = "product.combo"

    def _get_max_quantity(self, website, sale_order, **kwargs):
        """Return the max quantity of a combo.
        A combo choice can be filled with any mix of its combo items (not just several units of
        the same one), so the combo's max quantity is the combined max quantity of all its combo
        items, divided by the included quantity. If one of the combo items has no max quantity,
        then the combo also has no max quantity.

        Note: self.ensure_one()

        :param website website: The website for which to compute the max quantity.
        :return: The max quantity of the combo.
        :rtype: float | None
        """
        self.ensure_one()
        max_quantities = [
            item.product_id._get_max_quantity(website, sale_order, **kwargs)
            for item in self.combo_item_ids
        ]
        if None in max_quantities:
            return None
        if not max_quantities:
            return 0
        included_qty = self.included_qty or 1
        return int(sum(max_quantities) // included_qty)
