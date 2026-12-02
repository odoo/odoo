# Part of Odoo. See LICENSE file for full copyright and licensing details.

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class SaleLoyaltyRewardWizard(models.TransientModel):
    _name = "sale.loyalty.reward.wizard"
    _description = "Sale Loyalty - Reward Selection Wizard"

    order_id = fields.Many2one(
        "sale.order", default=lambda self: self.env.context.get("active_id"), required=True
    )

    coupon_code = fields.Char()
    applied_reward_description = fields.Html(compute="_compute_applied_reward_description")
    reward_ids = fields.Many2many("loyalty.reward", compute="_compute_claimable_reward_ids")
    # Claimable rewards grouped by program, to display them under a title with the points
    reward_groups = fields.Json(compute="_compute_claimable_reward_ids")
    selected_reward_ids = fields.Many2many(
        "loyalty.reward",
        relation="sale_loyalty_reward_wizard_selected_reward_rel",
    )
    selected_product_ids = fields.Many2many("product.product")
    applied_coupon_ids = fields.Many2many("loyalty.card")

    @api.depends("order_id", "applied_coupon_ids")
    def _compute_claimable_reward_ids(self):
        """Compute the claimable rewards of the order, and their groups by program for display."""
        for wizard in self:
            order = wizard.order_id
            claimable_rewards = order._get_claimable_rewards() if order else {}
            rewards = self.env["loyalty.reward"].union(claimable_rewards.values())
            wizard.reward_ids = rewards.sorted("id")
            wizard.reward_groups = [
                {
                    "coupon_id": coupon.id,
                    "program_name": coupon.program_id.name,
                    # Points are only meaningful for loyalty cards
                    "points": coupon.program_id.program_type == "loyalty"
                    and "(%s)"
                    % coupon._format_points(wizard.order_id._get_real_points_for_coupon(coupon)),
                    "options": [
                        option
                        for reward in rewards.sorted("id")
                        for option in self._get_reward_options(coupon, reward)
                    ],
                }
                for coupon, rewards in claimable_rewards.items()
                if coupon not in wizard.applied_coupon_ids._origin
            ]

    @api.depends("selected_reward_ids", "selected_product_ids", "applied_coupon_ids")
    def _compute_applied_reward_description(self):
        """Compute the summary of the selected rewards, shown next to the footer buttons."""
        for wizard in self:
            claimable_rewards = wizard.order_id._get_claimable_rewards()
            names = []
            for coupon, reward in wizard._get_selected_coupon_rewards(claimable_rewards):
                product = wizard._get_selected_product(reward) or reward.reward_product_ids[:1]
                name = self._get_reward_name(reward, product)
                if detail := wizard._get_reward_coupon_detail(coupon):
                    name = Markup('%s <span class="text-success text-opacity-75">(%s)</span>') % (
                        name,
                        detail,
                    )
                names.append(name)
            description = Markup(" + ").join(names)
            wizard.applied_reward_description = (
                description and Markup("<span>%s</span>") % description
            )

    def action_apply(self):
        """Apply the entered code, if any, then claim all the selected rewards at once.

        :return: The action to display the wizard again if the code gives rewards to choose from,
            else True.
        :raise ValidationError: If no reward is selected or a reward can't be applied.
        """
        self.ensure_one()
        if self.coupon_code and self._verify_coupon_code():
            # The code gives several rewards: let the user choose, as the verification does
            return self._get_reopen_action()
        if not self.selected_reward_ids:
            raise ValidationError(self.env._("No reward selected."))
        claimable_rewards = self.order_id._get_claimable_rewards()
        coupon_rewards = self._get_selected_coupon_rewards(claimable_rewards)
        if unmatched_rewards := self.selected_reward_ids - self.env["loyalty.reward"].union(
            reward for _coupon, reward in coupon_rewards
        ):
            raise ValidationError(
                self.env._(
                    "Coupon not found while trying to add the following reward: %s",
                    unmatched_rewards[0].description,
                )
            )
        claimed_rewards = self.env["loyalty.reward"]
        for coupon, reward in coupon_rewards:
            status = self.order_id._apply_program_reward(
                reward, coupon, product=self._get_selected_product(reward)
            )
            if "error" in status:
                raise ValidationError(status["error"])
            claimed_rewards |= reward
        # Claiming a reward again lets it be applied automatically again
        self.order_id.disabled_auto_rewards -= claimed_rewards
        self._unlink_unused_coupon_ids()
        self.order_id._update_programs_and_rewards()
        return True

    def action_cancel(self):
        """Discard the wizard and remove the coupons created for the order but not claimed."""
        self.ensure_one()
        self._unlink_unused_coupon_ids()
        self._remove_unused_codes()

    def action_verify_coupon(self):
        """Apply the entered code on the order and display the wizard again with its rewards."""
        self.ensure_one()
        self._verify_coupon_code()
        return self._get_reopen_action()

    def _verify_coupon_code(self):
        """Apply the coupon code on the order and select its reward if there is no choice to make.

        :return: Whether the code gives rewards the user still has to choose from.
        :rtype: bool
        :raise ValidationError: If the code can't be applied on the order.
        """
        self.ensure_one()
        if not self.order_id:
            raise ValidationError(self.env._("Invalid sales order."))
        claimable_coupons = self.env["loyalty.card"].union(self.order_id._get_claimable_rewards())
        status = self.order_id._try_apply_code(self.coupon_code)
        if "error" in status:
            raise ValidationError(status["error"])
        self.coupon_code = False
        # Select the reward when there is no choice to make, without showing its program
        choice_to_make = False
        for coupon, rewards in status.items():
            if coupon in claimable_coupons:
                continue
            if len(rewards) == 1 and not rewards.multi_product:
                self.applied_coupon_ids |= coupon
                self.selected_reward_ids |= rewards
            elif rewards:
                choice_to_make = True
        return choice_to_make

    def _get_reopen_action(self):
        """Return the action to display the wizard again."""
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id(
            "sale_loyalty.sale_loyalty_reward_wizard_action"
        )
        action["res_id"] = self.id
        return action

    def _get_selected_product(self, reward):
        """Return the product chosen for the reward if it lets choose among several products."""
        self.ensure_one()
        if not reward.multi_product:
            return self.env["product.product"]
        return (self.selected_product_ids._origin & reward.reward_product_ids)[:1]

    def _get_reward_options(self, coupon, reward):
        """Return the options to claim the reward with: one per product it lets choose from."""
        # Points are only meaningful for loyalty cards
        points = coupon.program_id.program_type == "loyalty" and " (%s)" % coupon._format_points(
            reward.required_points
        )
        return [
            {
                "reward_id": reward.id,
                "product_id": reward.multi_product and product.id,
                "label": "%s%s" % (self._get_reward_name(reward, product), points or ""),
            }
            for product in reward.reward_product_ids or [self.env["product.product"]]
        ]

    def _get_reward_coupon_detail(self, coupon):
        """Return the detail to display next to a reward claimed with the given coupon.

        :param loyalty.card coupon: The coupon the reward is claimed with.
        :return: The balance of a gift card, or the code entered for a coupon or a discount code,
                 if any.
        :rtype: str
        """
        self.ensure_one()
        program = coupon.program_id
        if program.program_type == "gift_card":
            return coupon._format_points(self.order_id._get_real_points_for_coupon(coupon))
        if program.program_type in {"coupons", "promo_code"}:
            # The discount code entered for the program, or the code of the coupon itself
            rule = program.rule_ids & self.order_id.code_enabled_rule_ids
            return rule[:1].code or coupon.code
        return ""

    def _get_selected_coupon_rewards(self, claimable_rewards):
        """Return the (coupon, reward) pairs to claim, among the claimable rewards per coupon.

        A reward is not enough to know the coupon to claim it with: coupons of the same program
        give the same reward, e.g. two gift cards. Each coupon applied from the wizard is thus
        claimed with its own selected rewards, and the others with the first coupon giving them.
        The selected rewards that no coupon gives are skipped.
        """
        self.ensure_one()
        Reward = self.env["loyalty.reward"]
        selected_rewards = self.selected_reward_ids._origin
        applied_coupons = self.applied_coupon_ids._origin
        pairs = [
            (coupon, reward)
            for coupon in applied_coupons
            for reward in claimable_rewards.get(coupon, Reward) & selected_rewards
        ]
        covered_rewards = Reward.union(reward for _coupon, reward in pairs)
        for reward in selected_rewards - covered_rewards:
            if coupon := self._get_reward_coupon(claimable_rewards, reward):
                pairs.append((coupon, reward))
        return pairs

    def _get_reward_coupon(self, claimable_rewards, reward):  # ruff: ignore[no-self-use]
        """Return the coupon to claim the reward with, among the claimable rewards per coupon."""
        return next(
            (coupon for coupon, rewards in claimable_rewards.items() if reward in rewards), None
        )

    def _get_reward_name(self, reward, product):  # ruff: ignore[no-self-use]
        """Return the name of the reward, or only of its free product if it gives one."""
        if product:
            return product.with_context(display_default_code=False).display_name
        return reward.description

    def _unlink_unused_coupon_ids(self):
        """Remove the coupons of the current programs that are not used by any reward line."""
        reward_coupons = self.order_id.order_line.coupon_id
        self.order_id.coupon_point_ids.filtered(
            lambda points: (
                points.coupon_id.program_id.applies_on == "current"
                and points.coupon_id not in reward_coupons
            )
        ).coupon_id.sudo().unlink()

    def _remove_unused_codes(self):
        """Remove from the order the codes entered that are not used by any reward line.

        - The promo codes are disabled again.
        - The gift cards and coupons exist before the order, unlike the coupons of the current
          programs: they are only detached from the order, not deleted.
        """
        order = self.order_id
        reward_programs = order.order_line.reward_id.program_id
        order.code_enabled_rule_ids -= order.code_enabled_rule_ids.filtered(
            lambda rule: rule.program_id not in reward_programs
        )
        reward_coupons = order.order_line.coupon_id
        # Loyalty cards and eWallets are loaded automatically: they can't be applied with a code
        order.applied_coupon_ids -= order.applied_coupon_ids.filtered(
            lambda coupon: (
                coupon.program_id.program_type not in {"loyalty", "ewallet"}
                and coupon not in reward_coupons
            )
        )
