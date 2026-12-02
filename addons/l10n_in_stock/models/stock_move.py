# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

from odoo import models


class StockMove(models.Model):
    _inherit = "stock.move"

    def _l10n_in_get_product_price_unit(self):
        self.ensure_one()
        return self.product_id.uom_id._compute_price(
            self.product_id.with_company(self.company_id).standard_price, self.product_uom
        )

    def _l10n_in_get_kit_component_price_unit(self, kit_product, kit_qty, kit_uom, kit_price):
        """ Return the share of a kit order line price that goes to this component move.

        The kit price is split between the components weighted by their cost (quantity in
        the kit x standard price), or evenly between the components when none has a cost.

        :param kit_product: the kit product of the order line
        :param kit_qty: the quantity of the order line, in ``kit_uom``
        :param kit_uom: the UoM of the order line
        :param kit_price: the total price of the order line
        :return: the unit price in the move UoM, or None if the move is not a component of the kit
        """
        self.ensure_one()
        if 'bom_line_id' not in self._fields or not self.bom_line_id or kit_product == self.product_id:
            return None
        bom = self.env['mrp.bom']._bom_find(kit_product, company_id=self.company_id.id, bom_type='phantom')[kit_product]
        if not bom:
            return None
        bom_qty = kit_uom._compute_quantity(kit_qty, bom.product_uom_id, round=False) / bom.product_qty
        _boms_done, lines_done = bom.explode(kit_product, bom_qty)
        component_qties = defaultdict(float)
        for bom_line, line_vals in lines_done:
            component_qties[bom_line] += bom_line.product_uom_id._compute_quantity(
                line_vals['qty'], bom_line.product_id.uom_id, round=False
            )
        if self.bom_line_id not in component_qties:
            return None
        component_costs = {
            bom_line: qty * bom_line.product_id.with_company(self.company_id).standard_price
            for bom_line, qty in component_qties.items()
        }
        if total_cost := sum(component_costs.values()):
            share = component_costs[self.bom_line_id] / total_cost
        else:
            share = 1 / len(component_qties)
        move_qty = self.product_id.uom_id._compute_quantity(
            component_qties[self.bom_line_id], self.product_uom, round=False
        )
        return kit_price * share / move_qty if move_qty else 0.0

    def _l10n_in_get_product_tax(self):
        self.ensure_one()
        return {
            'is_from_order': False,
            'taxes': (
                self.picking_code == "incoming" and
                self.product_id.supplier_taxes_id or self.product_id.taxes_id
            ),
        }
