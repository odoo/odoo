# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    is_reward_line = fields.Boolean(
        string="Is a program reward line", compute="_compute_is_reward_line"
    )
    reward_id = fields.Many2one(comodel_name="loyalty.reward", ondelete="restrict", readonly=True)
    coupon_id = fields.Many2one(comodel_name="loyalty.card", ondelete="restrict", readonly=True)
    reward_identifier_code = fields.Char(
        help="Technical field used to link multiple reward lines from the same reward together."
    )
    points_cost = fields.Float(help="How many points this reward costs on the reward card.")

    def _compute_name(self):
        # Avoid computing the name for reward lines
        reward = self.filtered("reward_id")
        super(SaleOrderLine, self - reward)._compute_name()

    def _compute_discount(self):
        rewards = self.filtered("reward_id")
        return super(SaleOrderLine, self - rewards)._compute_discount()

    @api.depends("reward_id")
    def _compute_is_reward_line(self):
        for line in self:
            line.is_reward_line = bool(line.reward_id)

    def _compute_tax_ids(self):
        reward_lines = self.filtered("is_reward_line")
        super(SaleOrderLine, self - reward_lines)._compute_tax_ids()
        # Discount reward line is split per tax, the discount is set on the line but not on the
        # product as the product is the generic discount line.
        # In case of a free product, retrieving the tax on the line instead of the product won't
        # affect the behavior.
        for line in reward_lines:
            company_line = line.with_company(line.company_id)
            fpos = (
                company_line.order_id.fiscal_position_id
                or company_line.order_id.fiscal_position_id._get_fiscal_position(
                    company_line.order_partner_id
                )
            )
            # If company_id is set, always filter taxes by the company
            taxes = company_line.tax_ids.filtered(
                lambda r: not company_line.company_id or r.company_id == company_line.company_id
            )
            company_line.tax_ids = fpos.map_tax(taxes)

    def _prepare_base_line_for_taxes_computation(self, **kwargs):
        """Override to add the special_type on coupon lines."""
        self.ensure_one()
        if self.reward_id and self.reward_id.sudo().reward_type == "discount":
            kwargs["special_type"] = "loyalty_discount"
        return super()._prepare_base_line_for_taxes_computation(**kwargs)

    def _get_display_price(self):
        # A product created from a promotion does not have a list_price.
        # The price_unit of a reward order line is computed by the promotion, so it can be used
        # directly.
        if self.is_reward_line and self.reward_id.reward_type != "product":
            return self.price_unit
        return super()._get_display_price()

    def _can_be_invoiced_alone(self):
        return super()._can_be_invoiced_alone() and not self.is_reward_line

    def _is_discount_line(self):
        return super()._is_discount_line() or self.reward_id.sudo().reward_type == "discount"

    def _reset_loyalty(self, complete=False):
        """Reset the line(s) to a state which does not impact reward computation.

        If complete is set to True we also remove the coupon and reward from the line(s).
        This option should be used when the line will be unlinked.

        Returns self
        """
        vals = {"points_cost": 0, "price_unit": 0, "technical_price_unit": 0}
        if complete:
            vals.update({"coupon_id": False, "reward_id": False})
        self.update(vals)
        return self

    def _coupon_history_pairs(self):
        """Return the (order, coupon) pairs among `self` whose consumption history may need
        recomputing: a line whose points_cost is 0 can't have changed its coupon's cost sum, so
        it's never worth recomputing for.
        """
        return {
            (line.order_id, line.coupon_id)
            for line in self
            if line.coupon_id and line.points_cost and line.state == "sale"
        }

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        # Rebuild the consumption history if the order is in a confirmed state
        pairs = res._coupon_history_pairs()
        if pairs:
            self.env["sale.order"]._recompute_loyalty_history(pairs)
        return res

    def write(self, vals):
        cost_in_vals = "points_cost" in vals
        if cost_in_vals:
            previous_vals = {line: (line.points_cost, line.coupon_id) for line in self}
        res = super().write(vals)
        if cost_in_vals:
            # Rebuild the consumption history if the order is in a confirmed state
            pairs = set()
            for line, (previous_cost, previous_coupon) in previous_vals.items():
                if line.state != "sale":
                    continue
                if line.points_cost != previous_cost or line.coupon_id != previous_coupon:
                    if previous_coupon:
                        pairs.add((line.order_id, previous_coupon))
                    if line.coupon_id and line.coupon_id != previous_coupon:
                        pairs.add((line.order_id, line.coupon_id))
            if pairs:
                self.env["sale.order"]._recompute_loyalty_history(pairs)
        return res

    def unlink(self):
        # TODO(claude): low-severity/theoretical: `related_lines` below is matched only by
        # (reward_id, coupon_id, reward_identifier_code), not scoped per-order, so if `self` spans
        # several orders this searches `self.order_id.order_line` (the union of all those orders'
        # lines) for matches. `reward_identifier_code` is `str(random.getrandbits(32))`
        # (`_generate_random_reward_code` in sale_loyalty/models/sale_order.py) - not scoped per
        # order either - so a same-coupon reward on a different order with the exact same random
        # code (~1 in 4 billion) would be incorrectly swept into this unlink. Negligible in
        # practice, noting for completeness.
        # Remove related reward lines
        reward_coupon_set = {
            (line.reward_id, line.coupon_id, line.reward_identifier_code)
            for line in self
            if line.reward_id
        }
        related_lines = self.env["sale.order.line"]
        related_lines |= self.order_id.order_line.filtered(
            lambda line: (
                (line.reward_id, line.coupon_id, line.reward_identifier_code) in reward_coupon_set
            )
        )
        # Remove the line's coupon from order if it is the last line using that coupon
        coupons_to_unlink = self.env["loyalty.card"]
        for line in self:
            if line.coupon_id:
                # 2 cases:
                #  case 1: coupon has been applied directly
                #  case 2: coupon was created from a program
                if line.coupon_id in line.order_id.applied_coupon_ids:
                    line.order_id.applied_coupon_ids -= line.coupon_id
                elif (
                    line.coupon_id.order_id == line.order_id
                    and line.coupon_id.program_id.applies_on == "current"
                    and not any(
                        other_line.coupon_id == line.coupon_id and other_line not in related_lines
                        for other_line in line.order_id.order_line
                    )
                ):
                    # ondelete='restrict' would prevent deletion of the coupon unlink after
                    # unlinking lines.
                    coupons_to_unlink |= line.coupon_id
                    line.order_id.code_enabled_rule_ids = (
                        line.order_id.code_enabled_rule_ids.filtered(
                            lambda r: r.program_id != line.coupon_id.program_id
                        )
                    )
        # Give back the points if the order is confirmed, points are given back if the
        # order is canceled too, but in that case _action_cancel handles it directly by
        # deleting the whole order's history.
        pairs = related_lines._coupon_history_pairs()
        res = super(SaleOrderLine, self | related_lines).unlink()
        if pairs:
            self.env["sale.order"]._recompute_loyalty_history(pairs)
        coupons_to_unlink.sudo().unlink()
        return res

    def _sellable_lines_domain(self):
        return super()._sellable_lines_domain() + [("reward_id", "=", False)]

    # === TOOLING ===#

    def _can_be_edited_on_portal(self):
        return super()._can_be_edited_on_portal() and not self.is_reward_line
