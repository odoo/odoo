# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class LoyaltyReward(models.Model):
    _inherit = "loyalty.reward"

    def _get_discount_product_values(self):
        res = super()._get_discount_product_values()
        for vals in res:
            vals.update({"invoice_policy": "order"})
        return res

    def unlink(self):
        # FIX: archive rewards still referenced by (existing) sale order lines instead of hard
        # deleting them (`reward_id` is `ondelete="restrict"`), whatever the size of the batch -
        # the previous `len(self) == 1` guard meant a batch of >1 rewards where only some were
        # still in use fell through to `super().unlink()` and hit that restrict constraint for the
        # whole batch instead of archiving the ones in use and deleting the rest.
        in_use = self.browse(
            reward.id
            for (reward,) in self
            .env["sale.order.line"]
            .sudo()
            ._read_group(
                domain=[("reward_id", "in", self.ids)], groupby=["reward_id"], aggregates=()
            )
        )
        if in_use:
            in_use.action_archive()
        return super(LoyaltyReward, self - in_use).unlink()
