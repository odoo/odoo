# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.fields import Command


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _has_pending_payment_program_points(self):
        """Whether this order has any gift card / eWallet coupon with points left to spend."""
        self.ensure_one()
        return bool(
            self.coupon_point_ids.filtered(
                lambda pe: pe.points > 0 and pe.coupon_id.program_id.is_payment_program
            ).coupon_id
        )

    # delivery overrides

    def _compute_amount_total_without_delivery(self):
        res = super()._compute_amount_total_without_delivery()
        return res - sum(
            self.order_line.filtered(
                lambda line: line.coupon_id and line.coupon_id.program_id.is_payment_program
            ).mapped("price_unit")
        )

    # sale_loyalty overrides

    def _get_no_effect_on_threshold_lines(self):
        res = super()._get_no_effect_on_threshold_lines()
        return res + self.order_line.filtered(
            lambda line: line.is_delivery or line.reward_id.reward_type == "shipping"
        )

    def _get_reward_values_free_shipping(self, reward, coupon, **_kwargs):
        delivery_line = self.order_line.filtered(lambda line: line.is_delivery)[:1]
        taxes = self._get_mapped_product_taxes(delivery_line.product_id)
        max_discount = reward.discount_max_amount or float("inf")
        return [
            {
                "name": self.env._("Free Shipping - %s", reward.description),
                "reward_id": reward.id,
                "coupon_id": coupon.id,
                "points_cost": reward.required_points
                if not reward.clear_wallet
                else self._get_real_points_for_coupon(coupon),
                "product_id": reward.discount_line_product_id.id,
                "price_unit": -min(max_discount, delivery_line.price_unit or 0),
                "product_uom_qty": 1,
                "order_id": self.id,
                "sequence": max(
                    self.order_line.filtered(lambda x: not x.is_reward_line).mapped("sequence"),
                    default=10,
                )
                + 1,
                "tax_ids": [Command.clear()] + [Command.link(tax.id) for tax in taxes],
            }
        ]

    def _get_reward_line_values(self, reward, coupon, **kwargs):
        self.ensure_one()
        if reward.reward_type == "shipping":
            order = self.with_context(lang=self._get_lang())
            reward = reward.with_context(lang=self._get_lang())
            return order._get_reward_values_free_shipping(reward, coupon, **kwargs)
        return super()._get_reward_line_values(reward, coupon, **kwargs)

    def _get_claimable_rewards(self, forced_coupons=None):
        res = super()._get_claimable_rewards(forced_coupons)
        if any(reward.reward_type == "shipping" for reward in self.order_line.reward_id):
            # Allow only one reward of type shipping at the same time
            filtered_res = {}
            for coupon, rewards in res.items():
                filtered_rewards = rewards.filtered(lambda r: r.reward_type != "shipping")
                if filtered_rewards:
                    filtered_res[coupon] = filtered_rewards
            res = filtered_res
        return res
