# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_round, groupby


class StockMove(models.Model):
    _inherit = 'stock.move'

    @api.depends('bom_line_id')
    def _compute_packaging_uom_id(self):
        super()._compute_packaging_uom_id()
        for move in self:
            if move.bom_line_id and move.bom_line_id.bom_id.type == 'phantom':
                move.packaging_uom_id = move.product_uom

    def _get_exploded_kit_lines(self, kit, kit_qty, kit_uom):
        """ Explode ``kit_qty`` ``kit`` and return the rows of the exploded BoM this move stands for.

        A sub-kit used twice gives several rows of this move's bom line with the same cost share, and
        the receipt merges their moves into one. The move is then one of these rows before that merge,
        or all of them after it.
        """
        self.ensure_one()
        bom = self.bom_line_id.bom_id
        if bom.product_id == kit or (not bom.product_id and bom.product_tmpl_id == kit.product_tmpl_id):
            # The bom line is directly in the kit bom, so it gives the only row of this move
            factor = kit_uom._compute_quantity(kit_qty, bom.product_uom_id, round=False) / bom.product_qty
            qty = self.bom_line_id.product_uom_id.round(self.bom_line_id.product_qty * factor, rounding_method='UP')
            return [{'qty': qty, 'line_cost_share': self.cost_share}]
        kit_bom = self.env['mrp.bom']._bom_find(kit, company_id=self.company_id.id, bom_type='phantom')[kit]
        if not kit_bom:
            return []
        factor = kit_uom._compute_quantity(kit_qty, kit_bom.product_uom_id, round=False) / kit_bom.product_qty
        _dummy, exploded_lines = kit_bom.explode(kit, factor)
        rows = [line_data for bom_line, line_data in exploded_lines if bom_line == self.bom_line_id]
        share_groups = groupby(rows, key=lambda row: float_round(row['line_cost_share'], precision_digits=6))
        for row_share, same_share_rows in share_groups:
            group_share = sum(row['line_cost_share'] for row in same_share_rows)
            if (
                float_compare(self.cost_share, row_share, precision_digits=6) == 0
                or float_compare(self.cost_share, group_share, precision_digits=6) == 0
            ):
                return same_share_rows
        return []

    def _get_component_qty_in_kits(self, kit, kit_qty, kit_uom):
        """ Return the quantity of this move's component needed for ``kit_qty`` ``kit``, in the
        product unit, or None if no matching line is found in the kit BoM """
        kit_lines = self._get_exploded_kit_lines(kit, kit_qty, kit_uom)
        if not kit_lines:
            return None
        component_qty = sum(line_data['qty'] for line_data in kit_lines)
        return self.bom_line_id.product_uom_id._compute_quantity(component_qty, self.product_id.uom_id, round=False)

    def _is_bill_candidate(self, move):
        res = super()._is_bill_candidate(move)
        if self.bom_line_id.bom_id.type == "phantom" and self.purchase_line_id.product_id != self.product_id:
            # Billed quantities of kit components are allocated per bom line and cost share
            return (
                res
                and move.bom_line_id == self.bom_line_id
                and float_compare(move.cost_share, self.cost_share, precision_digits=6) == 0
            )
        return res

    def _get_cost_ratio(self, quantity):
        self.ensure_one()
        if self.bom_line_id.bom_id.type == "phantom" and self.purchase_line_id.product_id != self.product_id:
            line = self.purchase_line_id
            component_qty = self._get_component_qty_in_kits(line.product_id, line.product_qty, line.product_uom_id)
            if component_qty:
                purchase_qty = line.product_uom_id._compute_quantity(line.product_qty, line.product_id.uom_id, round=False)
                return (self.cost_share / 100) * purchase_qty * quantity / component_qty
            uom_quantity = self.product_uom._compute_quantity(self.quantity, self.product_id.uom_id)
            if not self.product_id.uom_id.is_zero(uom_quantity):
                unit_kit_purchase = 1
                if self.purchase_line_id:
                    # A same component may be exploded by several bom lines: only the moves
                    # sharing this move's bom line and cost share carry the same demand.
                    active_moves = self.purchase_line_id.move_ids.filtered(lambda m:
                        m.state != 'cancel'
                        and m.product_id == self.product_id
                        and m.picking_id != self.picking_id
                        and m.bom_line_id == self.bom_line_id
                        and float_compare(m.cost_share, self.cost_share, precision_digits=6) == 0,
                    )
                    active_quantity = quantity + sum(
                        move.product_uom._compute_quantity(move.quantity, self.product_id.uom_id)
                        for move in active_moves
                    )
                    if active_quantity:
                        purchase_qty = self.purchase_line_id.product_uom_id._compute_quantity(
                            self.purchase_line_id.product_qty,
                            self.purchase_line_id.product_id.uom_id,
                        )
                        unit_kit_purchase = (quantity / active_quantity) * purchase_qty
                return (self.cost_share / 100) * (quantity / uom_quantity) * unit_kit_purchase
        return super()._get_cost_ratio(quantity)

    def _get_value_from_bill(self, aml):
        value = super()._get_value_from_bill(aml)
        if self.bom_line_id.bom_id.type == "phantom" and self.purchase_line_id.product_id != self.product_id:
            value *= (self.cost_share / 100)
        return value

    def _get_quantity_from_bill(self, aml, quantity):
        self.ensure_one()
        if self.bom_line_id.bom_id.type == "phantom" and self.purchase_line_id.product_id != self.product_id:
            if aml.product_uom_id.is_zero(aml.quantity):
                return 0.0
            component_qty = self._get_component_qty_in_kits(aml.product_id, aml.quantity, aml.product_uom_id)
            if component_qty is not None:
                return component_qty
            return aml.product_uom_id._compute_quantity(quantity, self.product_id.uom_id)
        return super()._get_quantity_from_bill(aml, quantity)

    def _prepare_phantom_move_values(self, bom_line, product_qty, quantity_done):
        vals = super()._prepare_phantom_move_values(bom_line, product_qty, quantity_done)
        if self.purchase_line_id:
            vals['purchase_line_id'] = self.purchase_line_id.id
        return vals

    def _merge_moves_fields(self):
        res = super()._merge_moves_fields()
        if not self.env.context.get('merge_extra'):
            res['cost_share'] = sum(self.mapped('cost_share'))
            kit = self.purchase_line_id.product_id
            if self.bom_line_id.bom_id.type == 'phantom' and kit and kit != self.product_id:
                # A cost share is a percentage of one kit and does not add up over more kits.
                # Only the lines of one exploded kit with this bom line and cost share are summed.
                kit_lines = self[0]._get_exploded_kit_lines(kit, 1, kit.uom_id)
                if kit_lines:
                    res['cost_share'] = sum(line_data['line_cost_share'] for line_data in kit_lines)
        return res

    def _get_valuation_price_and_qty(self, related_aml, to_curr):
        valuation_price_unit_total, valuation_total_qty = super()._get_valuation_price_and_qty(related_aml, to_curr)
        boms = self.env['mrp.bom']._bom_find(related_aml.product_id, company_id=related_aml.company_id.id, bom_type='phantom')
        if related_aml.product_id in boms:
            kit_bom = boms[related_aml.product_id]
            order_qty = related_aml.product_id.uom_id._compute_quantity(related_aml.quantity, kit_bom.product_uom_id)
            filters = {
                'incoming_moves': lambda m: m.location_id.usage == 'supplier' and (not m.origin_returned_move_id or (m.origin_returned_move_id and m.to_refund)),
                'outgoing_moves': lambda m: m.location_id.usage != 'supplier' and m.to_refund
            }
            valuation_total_qty = self._compute_kit_quantities(related_aml.product_id, order_qty, kit_bom, filters)
            valuation_total_qty = kit_bom.product_uom_id._compute_quantity(valuation_total_qty, related_aml.product_id.uom_id)
            if related_aml.product_uom_id.rounding or related_aml.product_id.uom_id.is_zero(valuation_total_qty):
                raise UserError(_('Odoo is not able to generate the anglo saxon entries. The total valuation of %s is zero.', related_aml.product_id.display_name))
        return valuation_price_unit_total, valuation_total_qty

    def _get_qty_received_without_self(self):
        line = self.purchase_line_id
        if line and line.qty_received_method == 'stock_moves' and line.state != 'cancel' and any(move.product_id != line.product_id for move in line.move_ids):
            kit_bom = self.env['mrp.bom']._bom_find(line.product_id, company_id=line.company_id.id, bom_type='phantom').get(line.product_id)
            if kit_bom:
                return line._compute_kit_quantities_from_moves(line.move_ids - self, kit_bom)
        return super()._get_qty_received_without_self()
