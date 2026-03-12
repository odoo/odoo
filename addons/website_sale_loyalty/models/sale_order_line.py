# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

from odoo import models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    # === CRUD METHODS === #

    def unlink(self):
        if self.env.context.get("website_sale_loyalty_delete", False):
            disabled_rewards_per_order = defaultdict(lambda: self.env["loyalty.reward"])
            for line in self:
                if line.reward_id:
                    disabled_rewards_per_order[line.order_id] |= line.reward_id
            for order, rewards in disabled_rewards_per_order.items():
                order.disabled_auto_rewards += rewards
        return super().unlink()

    # === BUSINESS METHODS === #

    def _get_line_header(self):
        if self.is_reward_line:
            return self.name
        return super()._get_line_header()

    def _is_reorder_allowed(self):
        # Hide all types of rewards from reorder
        return not self.reward_id and super()._is_reorder_allowed()

    def _should_show_strikethrough_price(self):
        """Override of `website_sale` to hide the strikethrough price for rewards."""
        return super()._should_show_strikethrough_price() and not self.is_reward_line

    def _is_sellable(self):
        """Override of `website_sale` to flag reward lines as not sellable.

        :return: Whether the line is sellable or not.
        :rtype: bool
        """
        return super()._is_sellable() and (
            not self.is_reward_line or self.reward_id.reward_type == "product"
        )

    def _is_invalid_line(self):
        """Override of `website_sale` to keep reward lines, whose products aren't published."""
        return super()._is_invalid_line() and not self.is_reward_line

    def _get_cart_line_data(self) -> dict:
        line_data = super()._get_cart_line_data()

        if self.is_reward_line:
            line_data["reward_type"] = self.reward_id.reward_type

            if (
                (coupon := self.coupon_id)
                and self.order_id != coupon.order_id
                and not coupon.program_id.is_nominative
            ):
                line_data.update({
                    "show_coupon_code": True,
                    "coupon_code": coupon.code,
                    "coupon_expiration_date": coupon.expiration_date,
                })

        return line_data
