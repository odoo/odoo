# Copyright 2023 Tecnativa - Ernesto Tejeda
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).
from odoo import api, fields, models
from odoo.exceptions import UserError


class StockQuant(models.Model):
    _inherit = "stock.quant"

    discrepancy_percent = fields.Float(
        string="Discrepancy percent (%)",
        compute="_compute_discrepancy",
        digits=(3, 2),
        help="The discrepancy expressed in percent with theoretical quantity as basis",
        aggregator="avg",
        store=True,
        compute_sudo=True,
    )
    discrepancy_threshold = fields.Float(
        string="Threshold (%)",
        digits=(3, 2),
        help="Maximum Discrepancy Rate Threshold",
        compute="_compute_discrepancy_threshold",
    )
    has_over_discrepancy = fields.Boolean(
        compute="_compute_has_over_discrepancy", search="_search_has_over_discrepancy"
    )

    def _search_has_over_discrepancy(self, operator, value):
        if operator not in ["=", "!="]:
            raise UserError(self.env._("This operator is not supported"))
        if value == "True":
            value = True
        elif value == "False":
            value = False
        if not isinstance(value, bool):
            raise UserError(self.env._("Value should be True or False (not %s)", value))
        ids = []
        for quant in self.search([]):  # pylint: disable=W8163
            has_over_discrepancy = (
                quant.discrepancy_percent > quant.discrepancy_threshold
            )
            if (operator == "=" and has_over_discrepancy == value) or (
                operator == "!=" and has_over_discrepancy != value
            ):
                ids.append(quant.id)
        return [("id", "in", ids)]

    @api.depends(
        "quantity",
        "inventory_quantity",
        "inventory_quantity_set",
        "inventory_diff_quantity",
    )
    def _compute_discrepancy(self):
        for quant in self:
            if not quant.quantity or not quant.inventory_quantity_set:
                quant.discrepancy_percent = 0
            else:
                quant.discrepancy_percent = abs(
                    100 * (quant.inventory_diff_quantity) / quant.quantity
                )

    @api.depends(
        "location_id.discrepancy_threshold",
        "location_id.warehouse_id.discrepancy_threshold",
    )
    def _compute_discrepancy_threshold(self):
        for quant in self:
            whs = quant.location_id.warehouse_id
            if quant.location_id.discrepancy_threshold > 0.0:
                quant.discrepancy_threshold = quant.location_id.discrepancy_threshold
            elif whs.discrepancy_threshold > 0.0:
                quant.discrepancy_threshold = whs.discrepancy_threshold
            else:
                quant.discrepancy_threshold = False

    @api.depends("discrepancy_percent", "discrepancy_threshold")
    def _compute_has_over_discrepancy(self):
        for rec in self:
            rec.has_over_discrepancy = (
                rec.discrepancy_percent > rec.discrepancy_threshold
            )

    def action_apply_inventory(self, date=None):
        if self.env.context.get("skip_exceeded_discrepancy", False):
            return super().action_apply_inventory(date=date)
        if not self.env.company.inventory_discrepancy_enable:
            return super().action_apply_inventory(date=date)
        over_discrepancy = self.filtered(lambda r: r.has_over_discrepancy)
        if over_discrepancy:
            action = self.env["ir.actions.act_window"]._for_xml_id(
                "stock_inventory_discrepancy.confirm_discrepancy_action"
            )
            action["context"] = dict(
                self.env.context.copy(),
                discrepancy_quant_ids=over_discrepancy.ids,
                active_ids=self.ids,
            )
            return action
        return super().action_apply_inventory(date=date)

    def _apply_inventory(self, date=None):
        if (
            not self.env.user.has_group("stock.group_stock_manager")
            and not self.env.user.has_group(
                "stock_inventory_discrepancy.group_stock_inventory_validation"
            )
            and not self.env.user.has_group(
                "stock_inventory_discrepancy.group_stock_inventory_validation_always"
            )
        ):
            raise UserError(
                self.env._("Only a stock manager can validate an inventory adjustment.")
            )
        # Allow to write last_inventory_date on stock.location
        self = self.sudo().with_context(from_apply_inventory=True)
        return super()._apply_inventory(date=date)
