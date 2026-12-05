# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class StockMove(models.Model):
    _inherit = "stock.move"

    def _l10n_in_get_product_price_unit(self):
        self.ensure_one()
        if line_id := self.purchase_line_id:
            if qty := line_id.product_qty:
                company_id = line_id.company_id
                price = (
                    line_id.price_total if any(tax.price_include for tax in line_id.tax_ids.flatten_taxes_hierarchy())
                    else line_id.price_subtotal
                )
                price_unit = self._l10n_in_get_kit_component_price_unit(
                    line_id.product_id, qty, line_id.product_uom_id, price
                )
                if price_unit is None:
                    price_unit = line_id.product_uom_id._compute_price(price / qty, self.product_uom)
                return line_id.currency_id._convert(
                    price_unit,
                    company_id.currency_id,
                    company_id,
                    self.date,
                    round=False
                )
            return 0.00
        return super()._l10n_in_get_product_price_unit()

    def _l10n_in_get_product_tax(self):
        self.ensure_one()
        if line_id := self.purchase_line_id:
            return {
                'is_from_order': True,
                'taxes': line_id.tax_ids
            }
        return super()._l10n_in_get_product_tax()
