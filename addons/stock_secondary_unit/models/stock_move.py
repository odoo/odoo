# Copyright 2018 Tecnativa - Sergio Teruel
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, fields, models


class StockMove(models.Model):
    _inherit = ["stock.move", "product.secondary.unit.mixin"]
    _name = "stock.move"
    _secondary_unit_fields = {
        "qty_field": "product_uom_qty",
        "uom_field": "product_uom",
    }

    product_uom_qty = fields.Float(
        store=True,
        readonly=False,
        compute="_compute_product_uom_qty",
        copy=True,
        precompute=True,
    )
    secondary_uom_qty = fields.Float(copy=False)

    @api.depends("secondary_uom_qty", "secondary_uom_id")
    def _compute_product_uom_qty(self):
        self._compute_helper_target_field_qty()

    @api.onchange("product_uom")
    def onchange_product_uom_for_secondary(self):
        self._onchange_helper_product_uom_for_secondary()

    @api.model
    def _prepare_merge_moves_distinct_fields(self):
        """Don't merge moves with distinct secondary units"""
        distinct_fields = super()._prepare_merge_moves_distinct_fields()
        distinct_fields += ["secondary_uom_id"]
        return distinct_fields

    def _recompute_state(self):
        # Override when creating backorder
        # to update secondary unit quantities
        res = super()._recompute_state()
        for move in self:
            move.onchange_product_uom_for_secondary()
        return res


class StockMoveLine(models.Model):
    _inherit = ["stock.move.line", "product.secondary.unit.mixin"]
    _name = "stock.move.line"
    _secondary_unit_fields = {"qty_field": "quantity", "uom_field": "product_uom_id"}

    quantity = fields.Float(
        store=True, readonly=False, compute="_compute_quantity", precompute=True
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            move = self.env["stock.move"].browse(vals.get("move_id", False))
            if move.secondary_uom_id:
                vals["secondary_uom_id"] = move.secondary_uom_id.id
        return super().create(vals_list)

    @api.depends("secondary_uom_id", "secondary_uom_qty")
    def _compute_quantity(self):
        super()._compute_quantity()
        self._compute_helper_target_field_qty()

    def _get_aggregated_properties(self, move_line=False, move=False):
        properties = super()._get_aggregated_properties(move_line=move_line, move=move)
        secondary_uom = (
            move_line.secondary_uom_id if move_line else move.secondary_uom_id
        )
        # Keep the move key as a prefix of its packaged move line keys.
        properties["line_key"] = f"{secondary_uom.id}_{properties['line_key']}"
        properties.update(secondary_uom_id=secondary_uom, secondary_uom_qty=0.0)
        return properties

    def _get_aggregated_product_quantities(self, **kwargs):
        aggregated_move_lines = super()._get_aggregated_product_quantities(**kwargs)
        for move_line in self:
            if kwargs.get("except_package") and move_line.result_package_id:
                continue
            line_key = self._get_aggregated_properties(move_line=move_line)["line_key"]
            aggregated_move_lines[line_key]["secondary_uom_qty"] += (
                move_line.secondary_uom_qty
            )

        return aggregated_move_lines
