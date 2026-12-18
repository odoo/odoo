# Part of Odoo. See LICENSE file for full copyright and licensing details.

import itertools
import random
from collections import defaultdict
from functools import partial
from zoneinfo import ZoneInfo

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command, Domain
from odoo.tools import SQL, float_round, lazy


def _generate_random_reward_code():
    return str(random.getrandbits(32))


class SaleOrder(models.Model):
    _inherit = "sale.order"

    # Contains how much points should be given to a coupon upon validating the order
    applied_coupon_ids = fields.Many2many(
        string="Manually Applied Coupons", comodel_name="loyalty.card", copy=False
    )
    code_enabled_rule_ids = fields.Many2many(
        string="Manually Triggered Rules", comodel_name="loyalty.rule", copy=False
    )
    coupon_point_ids = fields.One2many(
        comodel_name="sale.order.coupon.points", inverse_name="order_id", copy=False
    )
    reward_amount = fields.Float(
        help="Total value of the rewards applied to the order, always negative or zero.",
        compute="_compute_reward_total",
    )

    # Display Fields
    gift_card_count = fields.Integer(compute="_compute_gift_card_count")

    @api.depends("order_line")
    def _compute_reward_total(self):
        for order in self:
            reward_amount = 0
            for line in order.order_line:
                if not line.reward_id:
                    continue
                if line.reward_id.reward_type != "product":
                    reward_amount += line.price_subtotal
                else:
                    # Free product are 'regular' product lines with a price_unit of 0, so use
                    # what the order's pricelist would otherwise have charged for it.
                    # `_get_pricelist_price` (not `_get_display_price`, which deliberately
                    # returns the pre-discount price for plain percentage pricelist rules, so
                    # that it can be shown separately in the `discount` field) is the actual net
                    # price the pricelist computes.
                    reward_amount -= line._get_pricelist_price() * line.product_uom_qty
            order.reward_amount = reward_amount

    def _compute_extra_total_fields(self):
        super()._compute_extra_total_fields()

        for order in self:
            loyalty_data = order._get_loyalty_data()
            if not loyalty_data:
                continue

            groups = order.extra_total_fields
            groups.append({
                "sequence": 3,
                "name": "loyalty",
                "lines": [
                    {
                        "label": self.env._(
                            "%(points_name)s Issued", points_name=loyalty_data["point_name"] or ""
                        ),
                        "value": loyalty_data["issued"],
                        "is_not_monetary": True,
                    },
                    {
                        "label": self.env._(
                            "%(points_name)s Used", points_name=loyalty_data["point_name"] or ""
                        ),
                        "value": loyalty_data["cost"],
                        "is_not_monetary": True,
                    },
                ],
            })
            order.extra_total_fields = groups

    def _compute_gift_card_count(self):
        gift_card_data = {}
        if self.env["loyalty.card"].has_access("read"):
            gift_card_data = dict(
                self.env["loyalty.card"]._read_group(
                    domain=[("order_id", "in", self.ids), ("program_type", "=", "gift_card")],
                    groupby=["order_id"],
                    aggregates=["__count"],
                )
            )
        for order in self:
            order.gift_card_count = gift_card_data.get(order, 0)

    def _add_loyalty_history_lines(self):
        self.ensure_one()
        point_breakdown_per_coupon = defaultdict(partial(defaultdict, int))
        for coupon_point in self.coupon_point_ids:
            point_breakdown_per_coupon[coupon_point.coupon_id]["issued"] = coupon_point.points
        for line in self.order_line:
            if not line.coupon_id:
                continue
            point_breakdown_per_coupon[line.coupon_id]["cost"] += line.points_cost

        base_values = {
            "order_id": self.id,
            "order_model": self._name,
            "description": self.env._("Order %s", self.display_name),
        }
        # Award before consuming: the consumed points are drawn from the awarded ones, so
        # the awarding lines must exist before the consuming ones are computed.
        LoyaltyHistory = self.env["loyalty.history"]
        for points_field, sign in (("issued", 1), ("cost", -1)):
            LoyaltyHistory.create([
                line_values
                for coupon, point_dict in point_breakdown_per_coupon.items()
                for line_values in LoyaltyHistory._get_history_lines_values(
                    coupon, base_values, sign * point_dict.get(points_field, 0.0)
                )
            ])

    @api.model
    def _recompute_loyalty_history(self, pairs):
        """Recompute the consumption history for the given pairs.

        :param set pairs: (order, coupon) pairs to recompute the consumption history for
        """
        LoyaltyHistory = self.env["loyalty.history"].sudo()
        pairs = [(order, coupon) for order, coupon in pairs if coupon]
        if not pairs:
            return
        # Drop the previous consumption first, so that the new one is matched against the
        # awards it really draws from. Each pair is matched as a whole: a card can be used on
        # several orders and an order can use several cards, so matching the cards and the
        # orders separately would also catch combinations that are not in `pairs`.
        LoyaltyHistory.search(
            Domain.OR([
                Domain("card_id", "=", card.id)
                & Domain("order_model", "=", self._name)
                & Domain("order_id", "=", order.id)
                for order, card in pairs
            ])
            & Domain("used", ">", 0)
        ).unlink()
        create_vals = []
        for order, coupon in pairs:
            coupon_lines = order.order_line.filtered(lambda line: line.coupon_id == coupon)
            create_vals += LoyaltyHistory._get_history_lines_values(
                coupon,
                {
                    "order_id": order.id,
                    "order_model": self._name,
                    "description": self.env._("Order %s", order.display_name),
                },
                -sum(coupon_lines.mapped("points_cost")),
            )
        LoyaltyHistory.create(create_vals)

    # TODO(loti): this method can probably do more. In sale_loyalty, there should already be lines
    # which have no effect on the min amount threshold, unless the doc comment is incorrect and this
    # method is used for different kinds of thresholds?
    def _get_no_effect_on_threshold_lines(self):
        """Return the lines that have no effect on the minimum amount to reach."""
        self.ensure_one()
        return self.env["sale.order.line"]

    def _get_threshold_lines(self):
        """Return the order lines that count towards the minimum amount to reach."""
        return self.order_line - self._get_no_effect_on_threshold_lines()

    def _get_loyalty_data(self):
        self.ensure_one()

        if self.state != "sale" or not self._origin.id:
            return False

        loyalty_history_data = (
            self
            .env["loyalty.history"]
            .sudo()
            ._read_group(
                domain=[("order_id", "=", self._origin.id), ("order_model", "=", self._name)],
                groupby=["order_id"],
                aggregates=["issued:sum", "used:sum"],
            )
        )

        if not loyalty_history_data:
            return False

        _id, issued, cost = loyalty_history_data[0]

        coupons = self.sudo().coupon_point_ids.coupon_id
        point_name = coupons.point_name if len(coupons) == 1 else self.env._("Points")

        return {"point_name": point_name, "issued": issued, "cost": cost}

    def copy(self, default=None):
        new_orders = super().copy(default)
        reward_lines = new_orders.order_line.filtered("is_reward_line")
        if reward_lines:
            reward_lines.unlink()
        return new_orders

    def action_confirm(self):
        """Override to validate and update coupon rewards.

        If called with one SO, check if there are any rewards that are available but not claimed,
        and if so return a notification action.

        :raises ValidationError: A coupon gave a negative amount of points.
        :return: True or a notification action
        :rtype: bool | dict
        """
        for order in self:
            programs = order.code_enabled_rule_ids.program_id
            for program in programs:
                if program.once_per_user and order.partner_id in program.partner_ids:
                    raise UserError(order.env._("This promo code can only be used once."))
            all_coupons = (
                order.applied_coupon_ids
                | order.coupon_point_ids.coupon_id
                | order.order_line.coupon_id
            )
            if any(order._get_real_points_for_coupon(coupon) < 0 for coupon in all_coupons):
                raise ValidationError(
                    order.env._(
                        "One or more rewards on the sale order are invalid. Please check them."
                    )
                )
            order._update_programs_and_rewards()
        has_claimable_rewards = len(self) == 1 and bool(self._get_claimable_rewards())

        self._unlink_unclaimed_current_program_coupons()
        # Validate there are enough points for the changes about to be applied to our coupons
        for coupon, change in (
            self.filtered(lambda s: s.state != "sale")._get_point_changes().items()
        ):
            if change < 0 and abs(change) > coupon.points:
                raise ValidationError(
                    self.env._(
                        "You don't have enough coupon points to proceed. Please check your applied"
                        " rewards and coupon balance. "
                    )
                )
        for order in self:
            order._add_loyalty_history_lines()
        res = super().action_confirm()
        self._add_users_to_program()
        # Prioritize any action from super()
        if isinstance(res, bool) and has_claimable_rewards:
            res = {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "type": "info",
                    "title": self.env._("Rewards Available"),
                    "message": self.env._("There are available rewards not added to this order."),
                    "next": {"type": "ir.actions.act_window_close"},
                },
            }
        self._send_reward_coupon_mail()
        return res

    def _unlink_unclaimed_current_program_coupons(self):
        """Remove any coupon from a 'current' program that doesn't claim any reward.

        This is to avoid ghost coupons that are lost forever. Claiming a reward for that program
        will require either an automated check or a manual input again.
        """
        reward_coupons = self.order_line.coupon_id
        self.coupon_point_ids.filtered(
            lambda pe: (
                pe.coupon_id.program_id.applies_on == "current"
                and pe.coupon_id not in reward_coupons
            )
        ).coupon_id.sudo().unlink()

    def _action_cancel(self):
        previously_confirmed = self.filtered(lambda s: s.state == "sale")
        res = super()._action_cancel()

        order_history_lines = self.env["loyalty.history"].search([
            ("order_model", "=", self._name),
            ("order_id", "in", previously_confirmed.ids),
        ])
        if order_history_lines:
            order_history_lines.sudo().unlink()
        previously_confirmed._remove_users_from_single_use_programs()

        # Remove any rewards
        self.order_line.filtered(lambda line: line.is_reward_line).unlink()
        self.coupon_point_ids.coupon_id.sudo().filtered(
            # TODO(loti): never delete ewallets and loyalty cards without letting the customer
            # know. If the card was used, we can't delete it since it will have negative points
            # which need to be compensated.
            lambda c: not c.program_id.is_nominative and c.order_id in self and not c.use_count
        ).unlink()
        self.coupon_point_ids.sudo().unlink()
        return res

    def action_open_reward_wizard(self):
        self.ensure_one()
        self._update_programs_and_rewards()
        claimable_rewards = self._get_claimable_rewards()
        if len(claimable_rewards) == 1:
            coupon = next(iter(claimable_rewards))
            rewards = claimable_rewards[coupon]
            if len(rewards) == 1 and not rewards.multi_product:
                self._apply_program_reward(claimable_rewards[coupon], coupon)
                return True
        elif not claimable_rewards:
            return True
        return self.env["ir.actions.actions"]._for_xml_id(
            "sale_loyalty.sale_loyalty_reward_wizard_action"
        )

    def action_view_gift_cards(self):
        self.ensure_one()
        return {
            "name": self.env._("Gift Cards"),
            "type": "ir.actions.act_window",
            "view_mode": "list,form",
            "res_model": "loyalty.card",
            "domain": [("order_id", "=", self.id), ("program_type", "=", "gift_card")],
            "context": {"create": False},
        }

    def _add_users_to_program(self):
        for order in self:
            order.code_enabled_rule_ids.program_id.filtered("once_per_user").sudo().write({
                "partner_ids": [Command.link(order.partner_id.id)]
            })

    def _remove_users_from_single_use_programs(self):
        """Let the customers of the given (cancelled) orders use their single-use codes again."""
        for order in self:
            order.code_enabled_rule_ids.program_id.filtered("once_per_user").sudo().write({
                "partner_ids": [Command.unlink(order.partner_id.id)]
            })

    def _send_reward_coupon_mail(self):
        coupons = self.env["loyalty.card"]
        for order in self:
            coupons |= order._get_reward_coupons()
        if coupons:
            coupons._send_creation_communication(force_send=True)

    def _get_applied_global_discount_lines(self):
        """Return the first line of the currently applied global discount or False."""
        self.ensure_one()
        return self.order_line.filtered(lambda line: line.reward_id.is_global_discount)

    def _get_applied_global_discount(self):
        """Return the currently applied global discount reward or False."""
        return self._get_applied_global_discount_lines().reward_id

    def _get_mapped_product_taxes(self, product):
        return self.fiscal_position_id.map_tax(
            product.taxes_id._filter_taxes_by_company(self.company_id)
        )

    def _get_reward_values_product(self, reward, coupon, product=None, **_kwargs):
        """Return an array of dict containing the values required for the reward lines."""
        self.ensure_one()
        assert reward.reward_type == "product"

        reward_products = reward.reward_product_ids
        product = product or reward_products[:1]
        if not product or product not in reward_products:
            raise UserError(self.env._("Invalid product to claim."))
        taxes = self._get_mapped_product_taxes(product)
        cost = (
            self._get_real_points_for_coupon(coupon)
            if reward.clear_wallet
            else reward.required_points
        )
        return [
            {
                "name": reward.description,
                "product_id": product.id,
                "discount": 100,
                "product_uom_qty": reward.reward_product_qty,
                "reward_id": reward.id,
                "coupon_id": coupon.id,
                "points_cost": cost,
                "reward_identifier_code": _generate_random_reward_code(),
                "sequence": max(
                    self.order_line.filtered(lambda x: not x.is_reward_line).mapped("sequence"),
                    default=10,
                )
                + 1,
                "tax_ids": [Command.clear()] + [Command.link(tax.id) for tax in taxes],
            }
        ]

    def _get_non_fixed_taxes(self, taxes):
        return taxes.filtered(lambda t: t.amount_type != "fixed")

    def _discountable_amount(self, rewards_to_ignore):
        """Compute the `discountable` amount for the current order, ignoring the provided rewards.

        :param rewards_to_ignore: the rewards to ignore from the total amount (if they were already
            applied on the order)
        :type rewards_to_ignore: `loyalty.reward` recordset

        :return: The discountable amount
        :rtype: float
        """
        self.ensure_one()

        discountable = 0

        for line in self._get_threshold_lines():
            if rewards_to_ignore and line.reward_id in rewards_to_ignore:
                # Ignore the existing reward line if it was already applied
                continue
            if not line.product_uom_qty or not line.price_unit:
                # Ignore lines whose amount will be 0 (bc of empty qty or 0 price)
                continue
            tax_data = line.tax_ids.compute_all(
                line.price_unit,
                currency=line.currency_id,
                quantity=line.product_uom_qty,
                product=line.product_id,
                partner=line.order_partner_id,
            )
            # To compute the discountable amount we get the subtotal and add
            # non-fixed tax totals. This way fixed taxes will not be discounted
            taxes = self._get_non_fixed_taxes(line.tax_ids)
            discountable += tax_data["total_excluded"] + sum(
                tax["amount"] for tax in tax_data["taxes"] if tax["id"] in taxes.ids
            )
        return discountable

    def _discountable_order(self, reward):
        """Compute the `discountable` amount (and amounts per tax group) for the current order.

        :param reward: if provided, the reward whose discountable amounts must be computed.
            It must be applicable at the order level.
        :type reward: `loyalty.reward` record, can be empty to compute the amounts regardless of the
            program configuration

        :return: A tuple with the first element being the total discountable amount of the order,
            and the second a dictionary mapping each non-fixed taxes group to its corresponding
            total untaxed amount of the eligible order lines.
        :rtype: tuple(float, dict(account.tax: float))
        """
        self.ensure_one()
        reward.ensure_one()
        assert reward.discount_applicability == "order"

        lines = self.order_line.filtered(lambda line: not line.display_type)
        if not reward.program_id.is_payment_program:
            # Gift cards and eWallets are applied on the total order amount
            # Other types of programs are not expected to apply on delivery lines
            lines -= self._get_no_effect_on_threshold_lines()
        else:
            # Prevent paying for a payment program's own top-up product using that
            # same program (e.g. topping up an eWallet by paying with the eWallet).
            top_up_products = reward.program_id.trigger_product_ids
            lines -= lines.filtered(lambda line: line.product_id in top_up_products)

        discountable = 0
        discountable_per_tax = defaultdict(float)

        AccountTax = self.env["account.tax"]
        base_lines = []
        for line in lines:
            base_line = line._prepare_base_line_for_taxes_computation()
            taxes = base_line["tax_ids"]
            discountable_taxes = base_line["tax_ids"].flatten_taxes_hierarchy()
            if not reward.program_id.is_payment_program:
                # To compute the discountable amount we get the subtotal and add
                # non-fixed tax totals. This way fixed taxes will not be discounted
                # This does not apply to Gift Cards and e-Wallet, where the total
                # order amount may be paid with the card balance
                taxes = self._get_non_fixed_taxes(taxes)
                discountable_taxes = self._get_non_fixed_taxes(discountable_taxes)
            base_line["discount_taxes"] = taxes
            base_line["discountable_taxes"] = discountable_taxes
            base_lines.append(base_line)
        AccountTax._add_tax_details_in_base_lines(base_lines, self.company_id)
        AccountTax._round_base_lines_tax_details(base_lines, self.company_id)

        def grouping_function(base_line, tax_data):
            if not tax_data:
                return None
            return {
                "taxes": base_line["discount_taxes"],
                "skip": (
                    tax_data["tax"] not in base_line["discountable_taxes"]
                    or base_line["record"] not in lines
                ),
            }

        base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(
            base_lines, grouping_function
        )
        values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(
            base_lines_aggregated_values
        )
        for grouping_key, values in values_per_grouping_key.items():
            if grouping_key and grouping_key["skip"]:
                continue

            taxes = grouping_key["taxes"] if grouping_key else self.env["account.tax"]
            discountable += values["raw_base_amount_currency"] + values["raw_tax_amount_currency"]
            discountable_per_tax[taxes] += values["raw_base_amount_currency"] + sum(
                tax_data["raw_tax_amount_currency"]
                for base_line, taxes_data in values["base_line_x_taxes_data"]
                for tax_data in taxes_data
                if tax_data["tax"].price_include
            )
        return discountable, discountable_per_tax

    def _cheapest_line(self, reward):
        self.ensure_one()
        cheapest_line = False
        cheapest_line_price_unit = False
        domain = reward._get_discount_product_domain()
        empty_domain = domain.is_true()
        for line in self._get_threshold_lines():
            line_price_unit = self._get_order_line_price(line, "price_unit")
            if (
                line.reward_id
                or line.combo_item_id
                or not line.product_uom_qty
                or not line_price_unit
                or not (empty_domain or line.product_id.filtered_domain(domain))
            ):
                continue
            if not cheapest_line or cheapest_line_price_unit > line_price_unit:
                cheapest_line = line._get_lines_with_price()
                cheapest_line_price_unit = line_price_unit
        return cheapest_line

    def _discountable_cheapest(self, reward):
        """Return the discountable and discountable_per_tax for a discount that applies to the
        cheapest line.
        """
        self.ensure_one()
        assert reward.discount_applicability == "cheapest"

        cheapest_line = self._cheapest_line(reward)
        if not cheapest_line:
            return False, False

        discountable = 0
        discountable_per_tax = defaultdict(int)
        for line in cheapest_line:
            discountable += line.price_total / line.product_uom_qty
            taxes = self._get_non_fixed_taxes(line.tax_ids)
            discountable_per_tax[taxes] += line.price_unit * (1 - (line.discount or 0) / 100)

        return discountable, discountable_per_tax

    def _get_specific_discountable_lines(self, reward):
        """Return all lines to which `reward` can apply."""
        self.ensure_one()
        assert reward.discount_applicability == "specific"

        discountable_lines = self.env["sale.order.line"]
        for line in self._get_threshold_lines():
            domain = reward._get_discount_product_domain()
            if (
                not line.reward_id
                and not line.combo_item_id
                and (domain.is_true() or line.product_id.filtered_domain(domain))
            ):
                discountable_lines |= line._get_lines_with_price()
        return discountable_lines

    def _discountable_specific(self, reward):
        """Compute the discountable for 'specific' types of discounts.

        The goal of this function is to make sure that applying a 5$ discount on an order with a 5$
        product and a 5% discount does not make the order go below 0.

        Returns the discountable and discountable_per_tax for a discount that only applies to
        specific products.
        """
        self.ensure_one()
        assert reward.discount_applicability == "specific"

        lines_to_discount = self._get_specific_discountable_lines(reward).filtered(
            lambda line: bool(line.product_uom_qty and line.price_total)
        )
        discount_lines = defaultdict(lambda: self.env["sale.order.line"])
        order_lines = self._get_threshold_lines()
        remaining_amount_per_line = defaultdict(int)
        for line in order_lines:
            if not line.product_uom_qty or not line.price_total:
                continue
            remaining_amount_per_line[line] = line.price_total
            if line.reward_id.reward_type == "discount":
                discount_lines[line.reward_identifier_code] |= line

        order_lines -= self.order_line.filtered("reward_id")
        cheapest_line = False
        for lines in discount_lines.values():
            line_reward = lines.reward_id
            discounted_lines = order_lines
            if line_reward.discount_applicability == "cheapest":
                # get the discounted cheapest line applicable for given reward domain
                cheapest_line = cheapest_line or self._cheapest_line(line_reward)
                discounted_lines = cheapest_line
            elif line_reward.discount_applicability == "specific":
                discounted_lines = self._get_specific_discountable_lines(line_reward)
            if not discounted_lines:
                continue
            common_lines = discounted_lines & lines_to_discount
            if line_reward.discount_mode == "percent":
                for line in discounted_lines:
                    if line_reward.discount_applicability == "cheapest":
                        remaining_amount_per_line[line] *= (
                            1 - line_reward.discount / 100 / line.product_uom_qty
                        )
                    else:
                        remaining_amount_per_line[line] *= 1 - line_reward.discount / 100
            else:
                non_common_lines = discounted_lines - lines_to_discount
                # Fixed prices are per tax
                discounted_amounts = defaultdict(
                    int,
                    {self._get_non_fixed_taxes(sol.tax_ids): abs(sol.price_total) for sol in lines},
                )
                for line in itertools.chain(non_common_lines, common_lines):
                    # For gift card and eWallet programs we have no tax, but we can consume the
                    # amount completely.
                    if lines.reward_id.program_id.is_payment_program:
                        discounted_amount = discounted_amounts[
                            self._get_non_fixed_taxes(lines.tax_ids)
                        ]
                    else:
                        discounted_amount = discounted_amounts[
                            self._get_non_fixed_taxes(line.tax_ids)
                        ]
                    if discounted_amount == 0:
                        continue
                    remaining = remaining_amount_per_line[line]
                    consumed = min(remaining, discounted_amount)
                    if lines.reward_id.program_id.is_payment_program:
                        discounted_amounts[self._get_non_fixed_taxes(lines.tax_ids)] -= consumed
                    else:
                        discounted_amounts[self._get_non_fixed_taxes(line.tax_ids)] -= consumed
                    remaining_amount_per_line[line] -= consumed

        discountable = 0
        discountable_per_tax = defaultdict(int)
        for line in lines_to_discount:
            discountable += remaining_amount_per_line[line]
            line_discountable = (
                line.price_unit * line.product_uom_qty * (1 - (line.discount or 0.0) / 100.0)
            )
            # line_discountable is the same as in an 'order' discount
            # but first multiplied by a factor for the taxes to apply
            # and then multiplied by another factor coming from the discountable
            taxes = self._get_non_fixed_taxes(line.tax_ids)
            discountable_per_tax[taxes] += line_discountable * (
                remaining_amount_per_line[line] / line.price_total
            )
        return discountable, discountable_per_tax

    def _get_reward_values_discount(self, reward, coupon, **_kwargs):
        self.ensure_one()
        assert reward.reward_type == "discount"

        reward_applies_on = reward.discount_applicability
        reward_product = reward.discount_line_product_id
        reward_program = reward.program_id
        reward_currency = reward.currency_id
        sequence = (
            max(
                self.order_line.filtered(lambda x: not x.is_reward_line).mapped("sequence"),
                default=10,
            )
            + 1
        )
        base_reward_line_values = {
            "product_id": reward_product.id,
            "product_uom_qty": 1.0,
            "tax_ids": [Command.clear()],
            "name": reward.description,
            "reward_id": reward.id,
            "coupon_id": coupon.id,
            "sequence": sequence,
            "reward_identifier_code": _generate_random_reward_code(),
        }

        discountable = 0
        discountable_per_tax = defaultdict(int)
        if reward_applies_on == "order":
            discountable, discountable_per_tax = self._discountable_order(reward)
        elif reward_applies_on == "specific":
            discountable, discountable_per_tax = self._discountable_specific(reward)
        elif reward_applies_on == "cheapest":
            discountable, discountable_per_tax = self._discountable_cheapest(reward)

        if not discountable:
            if not reward_program.is_payment_program and any(
                line.reward_id.program_id.is_payment_program for line in self.order_line
            ):
                return [
                    {
                        **base_reward_line_values,
                        "name": self.env._("TEMPORARY DISCOUNT LINE"),
                        "price_unit": 0,
                        "product_uom_qty": 0,
                        "points_cost": 0,
                    }
                ]
            raise UserError(self.env._("There is nothing to discount"))

        max_discount = reward_currency._convert(
            reward.discount_max_amount, self.currency_id, self.company_id
        ) or float("inf")
        # discount should never surpass the order's current total amount
        max_discount = min(self.amount_total, max_discount)
        if reward.discount_mode == "per_point":
            points = self._get_real_points_for_coupon(coupon)
            if not reward_program.is_payment_program:
                # Rewards cannot be partially offered to customers
                points = points // reward.required_points * reward.required_points
            max_discount = min(
                max_discount,
                reward_currency._convert(
                    reward.discount * points, self.currency_id, self.company_id
                ),
            )
        elif reward.discount_mode == "per_order":
            max_discount = min(
                max_discount,
                reward_currency._convert(reward.discount, self.currency_id, self.company_id),
            )
        elif reward.discount_mode == "percent":
            max_discount = min(max_discount, discountable * (reward.discount / 100))

        # Discount per taxes
        point_cost = (
            reward.required_points
            if not reward.clear_wallet
            else self._get_real_points_for_coupon(coupon)
        )
        if reward.discount_mode == "per_point" and not reward.clear_wallet:
            # Calculate the actual point cost if the cost is per point
            converted_discount = self.currency_id._convert(
                min(max_discount, discountable), reward_currency, self.company_id
            )
            point_cost = coupon.currency_id.round(converted_discount / reward.discount)

        if reward_program.is_payment_program:  # Gift card / eWallet
            reward_line_values = {
                **base_reward_line_values,
                "price_unit": -min(max_discount, discountable),
                "points_cost": point_cost,
            }

            if reward_program.program_type == "gift_card":
                # For gift cards, the SOL should consider the discount product taxes
                taxes_to_apply = reward_product.taxes_id._filter_taxes_by_company(self.company_id)
                if taxes_to_apply:
                    mapped_taxes = self.fiscal_position_id.map_tax(taxes_to_apply)
                    price_incl_taxes = mapped_taxes.filtered("price_include")
                    tax_res = mapped_taxes.with_context(
                        force_price_include=True, round=False, round_base=False
                    ).compute_all(reward_line_values["price_unit"], currency=self.currency_id)
                    new_price = tax_res["total_excluded"]
                    new_price += sum(
                        tax_data["amount"]
                        for tax_data in tax_res["taxes"]
                        if tax_data["id"] in price_incl_taxes.ids
                    )
                    reward_line_values.update({
                        "price_unit": new_price,
                        "tax_ids": [Command.set(mapped_taxes.ids)],
                    })
            return [reward_line_values]

        discount_factor = min(1, (max_discount / discountable)) if discountable else 1
        reward_dict = {}
        for tax, price in discountable_per_tax.items():
            if not price:
                continue
            mapped_taxes = self.fiscal_position_id.map_tax(tax)
            tax_desc = ""
            if len(discountable_per_tax) > 1 and any(t.name for t in mapped_taxes):
                tax_desc = self.env._(
                    " - On products with the following taxes: %(taxes)s",
                    taxes=", ".join(mapped_taxes.mapped("name")),
                )
            reward_dict[tax] = {
                **base_reward_line_values,
                "name": self.env._(
                    "Discount %(desc)s%(tax_str)s", desc=reward.description, tax_str=tax_desc
                )
                if mapped_taxes
                else reward.description,
                "price_unit": -(price * discount_factor),
                "points_cost": 0,
                "tax_ids": [Command.clear()] + [Command.link(tax.id) for tax in mapped_taxes],
            }
        # We only assign the point cost to one line to avoid counting the cost multiple times
        if reward_dict:
            reward_dict[next(iter(reward_dict))]["points_cost"] = point_cost
        # Returning .values() directly does not return a subscribable list
        return list(reward_dict.values())

    def _get_programs_sale_ok_domain(self, prefix=""):
        """Return the domain clause enforcing that a program is available for sale."""
        return [(f"{prefix}sale_ok", "=", True)]

    def _get_programs_base_domain(self, prefix=""):
        """Return the base domain that all programs (optionally accessed through `prefix`) must
        comply to.
        """
        self.ensure_one()
        today = self._get_confirmed_tx_create_date()
        return Domain.AND([
            [("active", "=", True)],
            self._get_programs_sale_ok_domain(prefix),
            # `parent_ids` includes the company itself and its full ancestor chain, so a program
            # defined on any ancestor branch applies here too, regardless of nesting depth.
            self.env["loyalty.program"]._check_company_domain(self.company_id.parent_ids.ids),
            Domain.OR([
                [(f"{prefix}pricelist_ids", "=", False)],
                [(f"{prefix}pricelist_ids", "in", [self.pricelist_id.id])],
            ]),
            Domain.OR([
                [(f"{prefix}date_from", "=", False)],
                [(f"{prefix}date_from", "<=", today)],
            ]),
            Domain.OR([[(f"{prefix}date_to", "=", False)], [(f"{prefix}date_to", ">=", today)]]),
        ])

    def _get_program_domain(self):
        """Return the base domain that all programs have to comply to."""
        return self._get_programs_base_domain()

    def _get_trigger_domain(self):
        """Return the base domain that all triggers have to comply to."""
        return self._get_programs_base_domain(prefix="program_id.")

    def _get_program_timezone(self):
        """Get the timezone to be used for loyalty date checking on the current order."""
        self.ensure_one()
        return (
            self.company_id.partner_id.tz
            or self.env["ir.config_parameter"].sudo().get_str("loyalty.timezone")
            or "UTC"
        )

    def _get_confirmed_tx_create_date(self):
        """Return the creation date of the earliest confirmed transaction to check which loyalty
        programs are applicable. If no transactions are confirmed, return the current day, using
        the company's time zone.
        """
        self.ensure_one()
        order_tz = self._get_program_timezone()
        confirmed_txs_dates = (
            self
            .sudo()
            .transaction_ids.filtered(lambda tx: tx.state in ("done", "authorized"))
            .mapped("create_date")
        )
        if confirmed_txs_dates:
            # If order is getting confirmed, use the earliest finalized transaction's create date
            tx_date = min(confirmed_txs_dates)
            return tx_date.astimezone(ZoneInfo(order_tz)).date()
        return fields.Date.context_today(self.with_context(tz=order_tz))

    def _get_applicable_program_points(self, domain=None):
        """Return a dict with the points per program for each (automatic) program that is
        applicable.
        """
        self.ensure_one()
        if not domain:
            domain = [("trigger", "=", "auto")]
        # Make sure domain always complies with the order's domain rules
        domain = Domain.AND([self._get_program_domain(), domain])
        # No other way than to test all programs to the order
        programs = self.env["loyalty.program"].search(domain)
        all_status = self._program_check_compute_points(programs)
        return {p: status["points"][0] for p, status in all_status.items() if "points" in status}

    def _get_points_programs(self):
        """Return all programs that give points on the current order."""
        self.ensure_one()
        return self.coupon_point_ids.filtered("points").coupon_id.program_id

    def _get_reward_programs(self):
        """Return all programs that are being used for rewards."""
        self.ensure_one()
        return self.order_line.reward_id.program_id

    def _get_reward_coupons(self):
        """Return all coupons that are a reward."""
        self.ensure_one()
        return self.coupon_point_ids.filtered("points").coupon_id.filtered(
            lambda c: c.program_id.applies_on == "future"
        )

    def _get_applied_programs(self):
        """Return all applied programs on current order.

        Applied programs is the combination of both new points for your order and the programs
        linked to rewards.
        """
        self.ensure_one()
        return self._get_points_programs() | self._get_reward_programs()

    def _recompute_prices(self):
        """Recompute coupons/promotions after pricelist prices reset."""
        super()._recompute_prices()
        for order in self:
            if any(line.is_reward_line for line in order.order_line):
                order._update_programs_and_rewards()

    def _get_point_changes(self):
        """Return the changes in points per coupon as a dict.

        Used when validating/cancelling an order.
        """
        points_per_coupon = defaultdict(lambda: 0)
        for coupon_point in self.coupon_point_ids:
            points_per_coupon[coupon_point.coupon_id] += coupon_point.points
        for line in self.order_line:
            if not line.reward_id or not line.coupon_id:
                continue
            points_per_coupon[line.coupon_id] -= line.points_cost
        return points_per_coupon

    def _get_real_points_for_coupon(self, coupon, post_confirm=False):  # noqa: ARG002
        """Return the actual points usable for this coupon for this order.

        This is calculated by taking the points on the coupon, the points the order will give to the
        coupon (if applicable) and removing the points taken by already applied rewards.
        """
        self.ensure_one()
        points = coupon.points
        # FIX: `done` was never a valid sale.order state (only draft/sent/sale/cancel), this
        # condition was equivalent to `self.state != "sale"` already, just less obvious about it.
        if self.state != "sale":
            if coupon.program_id.applies_on != "future":
                # Points that will be given by the order upon confirming the order
                points += self.coupon_point_ids.filtered(lambda p: p.coupon_id == coupon).points
            # Points already used by rewards
            points -= sum(
                self.order_line.filtered(lambda line: line.coupon_id == coupon).mapped(
                    "points_cost"
                )
            )
        if any(rule.reward_point_mode == "money" for rule in coupon.program_id.rule_ids):
            points = coupon.currency_id.round(points)
        return points

    def _add_points_for_coupon(self, coupon_points):
        """Update (or create) an entry in coupon_point_ids for the given coupons.

        :param dict coupon_points: {loyalty.card: new total points for this order}
        """
        self.ensure_one()
        if self.state == "sale":
            LoyaltyHistory = self.env["loyalty.history"].sudo()
            base_values = {
                "order_id": self.id,
                "order_model": self._name,
                "description": self.env._("Order %s", self.display_name),
            }
            LoyaltyHistory.create([
                line_values
                for coupon, points in coupon_points.items()
                for line_values in LoyaltyHistory._get_history_lines_values(
                    coupon, base_values, points
                )
            ])
        for pe in self.coupon_point_ids.sudo():
            if pe.coupon_id in coupon_points:
                pe.points = coupon_points.pop(
                    pe.coupon_id
                )  # TODO(loti): if there's already a "points" rec for the coupon, update it.
        if coupon_points:
            self.sudo().coupon_point_ids = [
                # TODO(loti): if there's no "points" rec for the coupon, create it.
                Command.create({"coupon_id": coupon.id, "points": points})
                for coupon, points in coupon_points.items()
            ]

    def _remove_program_from_points(self, programs):
        self.coupon_point_ids.filtered(lambda p: p.coupon_id.program_id in programs).sudo().unlink()

    def _get_reward_line_values(self, reward, coupon, **kwargs):
        self.ensure_one()
        order = self.with_context(lang=self._get_lang())
        reward = reward.with_context(lang=self._get_lang())
        if reward.reward_type == "discount":
            return order._get_reward_values_discount(reward, coupon, **kwargs)
        if reward.reward_type == "product":
            return order._get_reward_values_product(reward, coupon, **kwargs)

    def _write_vals_from_reward_vals(self, reward_vals, old_lines, delete=True):
        """Update, create new reward line and delete old lines in one write on `order_line`.

        Return the untouched old lines.
        """
        self.ensure_one()
        command_list = []
        for vals, line in zip(reward_vals, old_lines):
            if vals["product_id"] == line.product_id.id:
                vals["name"] = line.name  # Preserve custom description
            command_list.append(Command.update(line.id, vals))
        if len(reward_vals) > len(old_lines):
            command_list.extend(Command.create(vals) for vals in reward_vals[len(old_lines) :])
        elif len(reward_vals) < len(old_lines) and delete:
            command_list.extend(Command.delete(line.id) for line in old_lines[len(reward_vals) :])
        self.order_line = command_list
        return self.env["sale.order.line"] if delete else old_lines[len(reward_vals) :]

    def _best_global_discount_already_applied(self, current_reward, new_reward, discountable=None):
        """Determine whether current_reward is better than new_reward.

        This function compares the discount amount of two rewards to determine whether the current
        one is better than another one.

        Notes
        -----
            If the discount amounts of both the current and the new rewards exceed the order total,
            the reward with the smaller discount amount is considered the best.
            This is to ensure that the most advantageous discount is applied for the customer,
            who will keep the most important voucher, having saved the same amount in the end.

        :param loyalty.reward current_reward: The reward currently applied on the sale order.
        :param loyalty.reward new_reward: The reward to compare with.
        :param float discountable: The total discountable amount of the sale order.
            If not provided, it will be calculated on the fly.
        :return: True if current_reward is considered better than new_reward.
        :rtype: bool
        """
        self.ensure_one()
        current_reward.ensure_one()
        new_reward.ensure_one()

        if current_reward == new_reward:
            return True

        if discountable is None:  # Only recompute if discountable is not given, not if its zero
            discountable = self._discountable_amount(current_reward)

        discount_current_reward = self._get_discount_amount(current_reward, discountable)
        discount_new_reward = self._get_discount_amount(new_reward, discountable)

        discount_current_bigger_than_discountable = (
            self.currency_id.compare_amounts(amount1=discount_current_reward, amount2=discountable)
            >= 0
        )
        discount_new_bigger_than_discountable = (
            self.currency_id.compare_amounts(amount1=discount_new_reward, amount2=discountable) >= 0
        )
        compare_current_and_new_reward = self.currency_id.compare_amounts(
            amount1=discount_current_reward, amount2=discount_new_reward
        )

        if discount_current_bigger_than_discountable and discount_new_bigger_than_discountable:
            # If both discounts are greater than the discountable amount, the lower discount
            # is better as it reduces the discount amount 'spent' by the customer.
            return compare_current_and_new_reward <= 0

        # Return True only if the discount of the new reward is greater than the current reward
        # discount.
        return compare_current_and_new_reward >= 0

    def _get_discount_amount(self, reward, discountable):
        """Compute the discount amount for the given reward, w.r.t. the discountable amount.

        :param loyalty.reward reward: The reward for which to calculate the maximum discount.
        :param float discountable: The total discountable amount of the sale order.
        :return: The maximum discount amount.
        :rtype: float
        """
        if reward.discount_mode == "per_order":
            return reward.currency_id._convert(
                from_amount=reward.discount, to_currency=self.currency_id, company=self.company_id
            )
        if reward.discount_mode == "percent":
            return discountable * (reward.discount / 100)

    def _apply_program_reward(self, reward, coupon, **kwargs):
        """Apply the reward to the order provided the given coupon has enough points.

        This method does not check for program rules.

        This method also assumes the points added by the program triggers have already been
        computed. The temporary points are used if the program is applicable to the current order.

        Returns a dict containing the error message or empty if everything went correctly.
        NOTE: A call to `_update_programs_and_rewards` is expected to reorder the discounts.
        """
        self.ensure_one()
        # Use the old lines before creating new ones. These should already be in a 'reset' state.
        old_reward_lines = kwargs.get("old_lines", self.env["sale.order.line"])
        if reward.is_global_discount:
            global_discount_reward_lines = self._get_applied_global_discount_lines()
            global_discount_reward = global_discount_reward_lines.reward_id
            if (
                global_discount_reward
                and global_discount_reward != reward
                and self._best_global_discount_already_applied(global_discount_reward, reward)
            ):
                return {"error": self.env._("A better global discount is already applied.")}
            if global_discount_reward and global_discount_reward != reward:
                # Invalidate the old global discount as it may impact the new discount to apply
                global_discount_reward_lines._reset_loyalty(True)
                old_reward_lines |= global_discount_reward_lines
        if (
            # TODO(loti): why exclude nominative? Probably because we reuse the same card across
            # order, so even if we get some points with this order, and it applies on future
            # orders, we may still want to claim rewards for the existing points, although we may
            # want to prevent using the points granted in the current order (or is that automatic?
            # - Yes).
            not reward.program_id.is_nominative
            and reward.program_id.applies_on == "future"
            and coupon in self.coupon_point_ids.coupon_id
        ):
            return {"error": self.env._("The coupon can only be claimed on future orders.")}
        if self._get_real_points_for_coupon(coupon) < reward.required_points:
            return {
                "error": self.env._(
                    "The coupon does not have enough points for the selected reward."
                )
            }
        reward_vals = self._get_reward_line_values(reward, coupon, **kwargs)
        self._write_vals_from_reward_vals(reward_vals, old_reward_lines)
        return {}

    def _get_claimable_rewards(self, forced_coupons=None):
        """Fetch all rewards that are currently claimable from all concerned coupons, meaning
        coupons from applied programs and applied rewards or the coupons given as parameter.

        Returns a dict containing all claimable rewards grouped by coupon.
        Coupons that can't claim any rewards are not contained in the result.
        """
        self.ensure_one()
        result = defaultdict(lambda: self.env["loyalty.reward"])

        check_date = self._get_confirmed_tx_create_date()

        all_coupons = forced_coupons or (
            self.coupon_point_ids.coupon_id | self.order_line.coupon_id | self.applied_coupon_ids
        )
        if not all_coupons:
            return result

        has_payment_reward = any(
            line.reward_id.program_id.is_payment_program for line in self.order_line
        )
        global_discount_reward = self._get_applied_global_discount()
        # Only "product" rewards can be made unclaimable by an inactive product; moved here from
        # `loyalty.reward._get_active_products_domain()` since this was its only caller.
        active_products_domain = Domain.OR([
            [("reward_type", "!=", "product")],
            Domain.AND([
                [("reward_type", "=", "product")],
                Domain.OR([
                    Domain.AND([
                        [("reward_product_tag_id", "=", False)],
                        [("reward_product_id.active", "=", True)],
                    ]),
                    Domain.AND([
                        [("reward_product_tag_id", "!=", False)],
                        [("reward_product_ids.active", "=", True)],
                    ]),
                ]),
            ]),
        ])

        # Only evaluate discountable amount if needed
        discountable = lazy(lambda: self._discountable_amount(global_discount_reward))
        total_is_zero = lazy(lambda: self.currency_id.is_zero(discountable))

        for coupon in all_coupons:
            # Skip coupons generated by this order that only apply on future orders
            if coupon.program_id.applies_on == "future" and coupon.order_id == self:
                continue
            if coupon.expiration_date and coupon.expiration_date < check_date:
                continue
            points = self._get_real_points_for_coupon(coupon)
            for reward in coupon.program_id.reward_ids:
                if (
                    reward.is_global_discount
                    and global_discount_reward
                    and self._best_global_discount_already_applied(
                        global_discount_reward, reward, discountable
                    )
                ):
                    continue
                # Discounts are not allowed if the total is zero unless there is a payment reward,
                # in which case we allow discounts.
                # If the total is 0 again without the payment reward it will be removed.
                is_discount = reward.reward_type == "discount"
                is_payment_program = reward.program_id.is_payment_program
                if is_discount and total_is_zero and (not has_payment_reward or is_payment_program):
                    continue
                # Skip discount that has already been applied if not part of a payment program
                if is_discount and not is_payment_program and reward in self.order_line.reward_id:
                    continue
                if reward.reward_type == "product" and not reward.filtered_domain(
                    active_products_domain
                ):
                    continue
                if points >= reward.required_points:
                    result[coupon] |= reward
        return result

    def _allow_nominative_programs(self):
        """Whether this order may use nominative programs."""
        self.ensure_one()
        return True

    def _update_programs_and_rewards(self):
        """Update applied programs' given points with the current state of the order.

        Checks automatic programs for applicability.
        Updates applied rewards using the new points and the current state of the order (for example
        with % discounts).
        """
        self.ensure_one()

        # +===================================================+
        # |       STEP 1: Retrieve all applicable programs    |
        # +===================================================+

        (
            points_programs,
            coupon_programs,
            automatic_programs,
            all_coupons,
            domain_matching_programs,
            all_programs_status,
        ) = self._get_applicable_programs()
        lines_to_unlink, point_entries_to_unlink, points_per_program = (
            self._sync_coupon_point_entries()
        )
        # TODO(loti): I don't really like that we call loyalty.card records "coupons". It's
        # misleading IMO.
        coupons_to_unlink = self.env["loyalty.card"]

        # +==========================================+
        # |       STEP 2: Update applied programs    |
        # +==========================================+

        all_coupons, lines_to_unlink, coupons_to_unlink, point_entries_to_unlink = (
            self._update_applied_programs(
                points_programs,
                coupon_programs,
                domain_matching_programs,
                all_programs_status,
                points_per_program,
                all_coupons,
                lines_to_unlink,
                coupons_to_unlink,
                point_entries_to_unlink,
            )
        )

        # +==========================================+
        # |       STEP 3: Update reward lines        |
        # +==========================================+

        lines_to_unlink |= self._update_reward_lines(domain_matching_programs, all_coupons)

        # +==========================================+
        # |       STEP 4: Apply new programs         |
        # +==========================================+

        for program in automatic_programs:
            program_status = all_programs_status[program]
            if "error" in program_status:
                continue
            self.__try_apply_program(program, False, program_status)

        # +==========================================+
        # |       STEP 5: Cleanup                    |
        # +==========================================+

        # Delay all unlinks to this point since they cause a full cache invalidation
        order_line_update = [Command.delete(line.id) for line in lines_to_unlink]
        if order_line_update:
            self.order_line = order_line_update
        if coupons_to_unlink:
            coupons_to_unlink.sudo().unlink()
        if point_entries_to_unlink:
            point_entries_to_unlink.sudo().unlink()

    def _get_applicable_programs(self):
        """Determine which programs currently apply to the order and their status.

        Returns a tuple:
        - points_programs: programs applied to the order that are not tied to a coupon
        - coupon_programs: programs applied to the order through a coupon
        - automatic_programs: automatic programs not yet applied, candidates to be applied
        - all_coupons: coupons (loyalty.card) currently relevant to the order
        - domain_matching_programs: programs among the above that still match the base program
          domain (e.g. still active)
        - all_programs_status: per-program applicability/points status, see
          `_program_check_compute_points`
        """
        self.ensure_one()
        # Automatically load in eWallet and loyalty cards coupons with previously received points
        if self._allow_nominative_programs():
            loyalty_cards = self.env["loyalty.card"].search(
                Domain.AND([
                    [
                        ("id", "not in", self.applied_coupon_ids.ids),
                        ("partner_id", "=", self.partner_id.id),
                        ("points", ">", 0),
                    ],
                    [("program_id.program_type", "in", ("ewallet", "loyalty"))],
                    [("program_id.applies_on", "!=", "current")],
                ])
            )
            if loyalty_cards:
                self.applied_coupon_ids += loyalty_cards
        # Programs that are applied to the order and count points
        points_programs = self._get_points_programs()
        # Coupon programs that require the program's rules to match but do not count for points
        coupon_programs = self.applied_coupon_ids.program_id
        # Programs that are automatic and not yet applied
        program_domain = self._get_program_domain()
        domain = Domain.AND([
            program_domain,
            [
                ("id", "not in", points_programs.ids),
                ("trigger", "=", "auto"),
                (
                    "rule_ids.mode",
                    "=",
                    "auto",
                ),  # TODO(loti): why can both programs and rules have auto/code triggers?
            ],
        ])
        automatic_programs = (
            self
            .env["loyalty.program"]
            .search(domain)
            .filtered(lambda p: not p.limit_usage or p.total_order_count < p.max_usage)
        )

        all_programs_to_check = points_programs | coupon_programs | automatic_programs
        all_coupons = self.coupon_point_ids.coupon_id | self.applied_coupon_ids
        # First basic check using the program_domain -> for example if a program gets archived
        # mid-quotation.
        domain_matching_programs = all_programs_to_check.filtered_domain(program_domain)
        # Programs that don't even match the base domain (e.g. archived mid-quotation): every
        # consumer only checks for the presence of the "error" key, never its value.
        all_programs_status = {
            p: {"error": True} for p in all_programs_to_check - domain_matching_programs
        }
        # Compute applicability and points given for all programs that passed the domain check
        # Note that points are computed with reward lines present
        all_programs_status.update(self._program_check_compute_points(domain_matching_programs))
        return (
            points_programs,
            coupon_programs,
            automatic_programs,
            all_coupons,
            domain_matching_programs,
            all_programs_status,
        )

    def _sync_coupon_point_entries(self):
        """Drop expired coupons and point entries that no longer belong to the order's customer.

        Returns a tuple:
        - lines_to_unlink: order lines tied to a coupon that was just removed for being expired
        - point_entries_to_unlink: point entries tied to a coupon that changed customer
        - points_per_program: the remaining point entries, grouped by program
        """
        self.ensure_one()
        lines_to_unlink = self.env["sale.order.line"]
        # TODO(loti): why "entries"?
        point_entries_to_unlink = self.env["sale.order.coupon.points"]
        # Remove any coupons that are expired
        if initial_coupons := self.applied_coupon_ids:
            check_date = self._get_confirmed_tx_create_date()
            self.applied_coupon_ids = initial_coupons.filtered(
                lambda c: not c.expiration_date or c.expiration_date >= check_date
            )
            removed = initial_coupons - self.applied_coupon_ids
            lines_to_unlink |= self.order_line.filtered(lambda sol: sol.coupon_id in removed)
        points_per_program = defaultdict(lambda: self.env["sale.order.coupon.points"])
        for pe in self.coupon_point_ids:
            # Update coupons that were created for Public User
            if pe.coupon_id.partner_id.is_public and not self.partner_id.is_public:
                pe.coupon_id.partner_id = self.partner_id
            # Remove any point entry for a coupon that does not belong to the customer
            if pe.coupon_id.partner_id and pe.coupon_id.partner_id != self.partner_id:
                pe.points = 0
                point_entries_to_unlink |= pe
            else:
                points_per_program[pe.coupon_id.program_id] |= pe
        return lines_to_unlink, point_entries_to_unlink, points_per_program

    def _update_applied_programs(
        self,
        points_programs,
        coupon_programs,
        domain_matching_programs,
        all_programs_status,
        points_per_program,
        all_coupons,
        lines_to_unlink,
        coupons_to_unlink,
        point_entries_to_unlink,
    ):
        """Update coupons/points/reward lines for programs already applied to the order.

        Drops programs/coupons that are no longer applicable and updates the point entries of
        the ones that are.

        Returns the updated (all_coupons, lines_to_unlink, coupons_to_unlink,
        point_entries_to_unlink).
        """
        self.ensure_one()
        # Programs that were not applied via a coupon
        for program in points_programs:
            status = all_programs_status[program]
            program_point_entries = points_per_program[program]
            if "error" in status:
                # Program is not applicable anymore
                coupons_from_order = program_point_entries.coupon_id.filtered(
                    lambda c: c.order_id == self
                )
                all_coupons -= coupons_from_order
                # Invalidate those lines so that they don't impact anything further down the line
                program_reward_lines = self.order_line.filtered(
                    lambda line: line.coupon_id in coupons_from_order
                )
                program_reward_lines._reset_loyalty(True)
                lines_to_unlink |= program_reward_lines
                # Delete coupon created by this order for this program if it is not nominative
                # TODO(loti): I guess because nominative programs reuse the same "coupon"
                # throughout orders? I guess we _could_ still delete it if it wasn't used in any
                # other order in the meantime. But that might be needlessly complex.
                if not program.is_nominative:
                    coupons_to_unlink |= coupons_from_order
                else:
                    # Only remove the coupon_point_id
                    point_entries_to_unlink |= program_point_entries
                    point_entries_to_unlink.points = 0
                # Remove the code activated rules
                self.code_enabled_rule_ids -= program.rule_ids
            else:
                # Program stays applicable, update our points
                all_point_changes = [p for p in status["points"] if p]
                if not all_point_changes and program.is_nominative:
                    # TODO(loti): this forces the inclusion of the program in the point entries,
                    # even if empty
                    all_point_changes = [0]
                for pe, points in zip(program_point_entries.sudo(), all_point_changes):
                    # TODO(loti): this reassigns the points at random on the point entry records.
                    # I guess this is ok, but feels a bit weird. I'd rather remove all points and
                    # coupons and reassign new ones.
                    pe.points = points
                if len(program_point_entries) < len(
                    all_point_changes
                ):  # TODO(loti): a bit ugly to do it like this.
                    new_coupon_points = all_point_changes[len(program_point_entries) :]
                    # next_order_coupons should be linked to the order's partner
                    # TODO(loti): I kind of expect ewallets and loyalty cards to be linked to the
                    # order's partner as well, but I guess they must be manually created?
                    partner_id = program.program_type == "next_order_coupons" and self.partner_id.id
                    # NOTE: Maybe we could batch the creation of coupons across multiple programs
                    # but this really only applies to gift cards.
                    new_coupons = (
                        self
                        .env["loyalty.card"]
                        .with_context(loyalty_no_mail=True)
                        .create([
                            {
                                "program_id": program.id,
                                "partner_id": partner_id,
                                "order_id": self.id,
                            }
                            for _ in new_coupon_points
                        ])
                    )
                    self._add_points_for_coupon(
                        dict(zip(new_coupons, new_coupon_points))
                    )  # TODO(loti): this API can probably be simplified/improved.
                elif len(program_point_entries) > len(all_point_changes):
                    point_ids_to_unlink = program_point_entries[len(all_point_changes) :]
                    all_coupons -= point_ids_to_unlink.coupon_id
                    coupons_to_unlink |= point_ids_to_unlink.coupon_id
                    point_ids_to_unlink.points = 0  # TODO(loti): why not, but is this necessary?
                    # Probably yes, because we may call _get_real_points_for_coupon before unlinking

        # Programs applied using a coupon
        applied_coupon_per_program = defaultdict(lambda: self.env["loyalty.card"])
        for coupon in self.applied_coupon_ids:
            applied_coupon_per_program[coupon.program_id] |= (
                coupon  # TODO(loti): can probably be done by some sort of grouping.
            )
        for program in coupon_programs:
            if program not in domain_matching_programs or (
                program.applies_on == "current" and "error" in all_programs_status[program]
            ):
                program_reward_lines = self.order_line.filtered(
                    lambda line: line.coupon_id in applied_coupon_per_program[program]
                )
                program_reward_lines._reset_loyalty(True)
                lines_to_unlink |= program_reward_lines
                self.applied_coupon_ids -= applied_coupon_per_program[program]
                all_coupons -= applied_coupon_per_program[program]
        return all_coupons, lines_to_unlink, coupons_to_unlink, point_entries_to_unlink

    def _update_reward_lines(self, domain_matching_programs, all_coupons):
        """Recompute the value of every current reward line, keeping existing lines where possible.

        Returns the reward lines that are no longer applicable and should be removed.
        """
        self.ensure_one()
        # We will reuse these lines as much as possible, this resets the order in a reward-less
        # state.
        # TODO(loti): I'd rather remove them all, but that might be slower and cause some
        # reordering.
        reward_line_pool = self.order_line.filtered(
            lambda line: line.reward_id and line.coupon_id
        )._reset_loyalty()
        seen_rewards = set()
        line_rewards = []
        # gift_card and ewallet are considered as payments and should always be applied last.
        payment_rewards = []
        for line in self.order_line:
            if (
                line.reward_identifier_code in seen_rewards
                or not line.reward_id
                or not line.coupon_id
            ):
                continue
            seen_rewards.add(line.reward_identifier_code)
            reward_info = (
                line.reward_id,
                line.coupon_id,
                line.reward_identifier_code,
                line.product_id,
            )
            if line.reward_id.program_id.is_payment_program:
                payment_rewards.append(reward_info)
            else:
                line_rewards.append(reward_info)

        for reward_info in itertools.chain(line_rewards, payment_rewards):
            coupon = reward_info[1]
            reward = reward_info[0]
            program = reward.program_id
            points = self._get_real_points_for_coupon(coupon)
            if (
                coupon not in all_coupons
                or points < reward.required_points
                or program not in domain_matching_programs
            ):
                # Reward is not applicable anymore, the reward lines will simply be removed at the
                # end of this function.
                continue
            try:
                values_list = self._get_reward_line_values(reward, coupon, product=reward_info[3])
            except UserError:
                # It could happen that we have nothing to discount after changing the order.
                values_list = []
            reward_line_pool = self._write_vals_from_reward_vals(
                values_list, reward_line_pool, delete=False
            )
        return reward_line_pool

    def _get_not_rewarded_order_lines(self):
        return self.order_line.filtered(
            lambda line: line._is_product_line() and not line.reward_id and not line.combo_item_id
        )

    def _get_order_line_price(self, order_line, price_type):
        return sum(order_line._get_lines_with_price().mapped(price_type))

    def _program_check_compute_points(self, programs):
        """Check the program validity from the order lines as well as computing the number of points
        to add.

        Returns a dict containing the error message or the points that will be given with the keys
        'points'.
        """
        self.ensure_one()
        products_qties, products_per_rule, productless_order_lines_per_rule = (
            self._get_program_check_quantities(programs)
        )
        so_products_per_rule, lines_per_rule = self._get_program_check_amounts(
            programs, productless_order_lines_per_rule
        )
        return {
            program: self._compute_program_points(
                program,
                products_qties,
                products_per_rule,
                productless_order_lines_per_rule,
                so_products_per_rule,
                lines_per_rule,
            )
            for program in programs
        }

    def _get_program_check_quantities(self, programs):
        """Compute how much of each ordered product (ignoring already-rewarded lines) is on the
        order, and which products/lines each of `programs`' rules can apply to.

        Returns a tuple:
        - products_qties: ordered quantity per product, rewarded lines excluded
        - products_per_rule: valid products per rule, among the ordered (non-rewarded) products
        - productless_order_lines_per_rule: order lines with no product, per rule they trigger
        """
        self.ensure_one()
        order_lines = self._get_not_rewarded_order_lines()
        productless_order_lines = order_lines.filtered(lambda line: not line.product_id)
        products = order_lines.product_id
        products_qties = dict.fromkeys(products, 0)
        for line in order_lines - productless_order_lines:
            product_qty = line.product_uom_id._compute_quantity(
                line.product_uom_qty, line.product_id.uom_id
            )
            products_qties[line.product_id] += product_qty
        # Contains the products that can be applied per rule
        products_per_rule = programs._get_valid_products(products)
        productless_order_lines_per_rule = {
            rule: productless_order_lines
            for rule in programs.rule_ids
            if rule._get_valid_product_domain().is_true() and rule.program_type != "gift_card"
        }
        return products_qties, products_per_rule, productless_order_lines_per_rule

    def _get_program_check_amounts(self, programs, productless_order_lines_per_rule):
        """Group order lines (and their price) per rule of `programs` they count towards, for the
        purpose of checking the rule's minimum amount to reach.

        Returns a tuple:
        - so_products_per_rule: valid products per rule, among every order line's product
        - lines_per_rule: order lines (with a non-zero price) that count towards each rule
        """
        self.ensure_one()
        so_products_per_rule = programs._get_valid_products(self.order_line.product_id)
        lines_per_rule = defaultdict(lambda: self.env["sale.order.line"])
        # Skip lines that have no effect on the minimum amount to reach.
        for line in self._get_threshold_lines():
            if line.combo_item_id:
                continue
            is_discount = line.reward_id.reward_type == "discount"
            reward_program = line.reward_id.program_id
            # FIX: gift card / eWallet discounts represent paying with an already-owned balance,
            # not a real price reduction, so they must never count towards any program's
            # threshold. Any other discount (global or not) genuinely reduces how much was
            # actually bought, so excluding it from every program's threshold - not just the ones
            # it actually competes with - let a second, unrelated automatic promotion wrongly
            # trigger on the pre-discount (gross) amount instead of the real (net) one.
            if is_discount and reward_program.is_payment_program:
                continue
            for program in programs:
                # Skip a program's own reward lines (discount or free product): nothing a
                # program rewards should count towards re-triggering its own threshold,
                # regardless of reward type (free product lines happen to be priced at 0 today,
                # but that's not a reason to only guard against this for discounts).
                if reward_program == program:
                    continue
                # A global discount competes with every other automatic global discount for the
                # single "only one applies" slot (see `_best_global_discount_already_applied`),
                # so all global-discount candidates need comparing against the same (gross)
                # baseline - it's excluded from the threshold of any OTHER program that could
                # itself produce a competing global discount too (e.g. a "10%+ at $1500, 15%+ at
                # $1750, ..." tier ladder). A program that can't produce a global discount isn't
                # competing for that slot, so the already-applied global discount counts as a
                # real reduction towards its threshold instead.
                if (
                    is_discount
                    and line.reward_id.is_global_discount
                    and program.reward_ids.filtered("is_global_discount")
                ):
                    continue
                for rule in program.rule_ids:
                    # Skip lines to which the rule doesn't apply.
                    if line.product_id in so_products_per_rule.get(
                        rule, []
                    ) or line in productless_order_lines_per_rule.get(rule, []):
                        lines_per_rule[rule] |= line._get_lines_with_price()
        return so_products_per_rule, lines_per_rule

    def _compute_program_points(
        self,
        program,
        products_qties,
        products_per_rule,
        productless_order_lines_per_rule,
        so_products_per_rule,
        lines_per_rule,
    ):
        """Check whether `program` is applicable to the order and compute the points it gives.

        Returns a dict with either an 'error' key (the reason the program can't apply) or a
        'points' key (the list of point batches the program's rules give - usually a single
        value, but some rules split their points, e.g. gift cards: 2x50$ must result in two 50$
        codes).
        """
        self.ensure_one()
        # Used for error messages
        # By default False, but True if no rules and applies_on current -> misconfigured coupons
        # program.
        # Stays false if all triggers have a code and none have been activated.
        code_matched = not bool(program.rule_ids) and program.applies_on == "current"
        minimum_amount_matched = code_matched
        product_qty_matched = code_matched
        points = 0
        # Some rules may split their points per unit / money spent
        #  (i.e. gift cards 2x50$ must result in two 50$ codes)
        rule_points = []
        program_result = {}
        for rule in program.rule_ids:
            # Prevent bottomless ewallet spending: without a trigger product, the rule would
            # otherwise grant points on any purchase. Gift cards don't need the same guard: a
            # gift_card rule with no product restriction is already excluded entirely by
            # `_get_valid_products()`/`_get_program_check_amounts()` (see loyalty_program.py).
            if program.program_type == "ewallet" and not program.trigger_product_ids:
                break
            if rule.mode == "with_code" and rule not in self.code_enabled_rule_ids:
                continue
            code_matched = True
            rule_amount = rule._compute_amount(self.currency_id)
            untaxed_amount = sum(lines_per_rule[rule].mapped("price_subtotal"))
            tax_amount = sum(lines_per_rule[rule].mapped("price_tax"))
            if rule_amount > (
                (rule.minimum_amount_tax_mode == "incl" and (untaxed_amount + tax_amount))
                or untaxed_amount
            ):
                continue
            minimum_amount_matched = True
            rule_products = products_per_rule.get(rule, self.env["product.product"])
            rule_productless_lines = productless_order_lines_per_rule.get(
                rule, self.env["sale.order.line"]
            )
            if not rule_products and not rule_productless_lines:
                continue
            ordered_rule_products_qty = sum(
                products_qties[product] for product in rule_products
            ) + sum(rule_productless_lines.mapped("product_uom_qty"))
            if ordered_rule_products_qty < rule.minimum_qty:
                continue
            product_qty_matched = True
            if not rule.reward_point_amount:
                continue
            # Count all points separately if the order is for the future and the split option is
            # enabled.
            if (
                program.applies_on == "future"
                and rule.reward_point_split
                and rule.reward_point_mode != "order"
            ):
                if rule.reward_point_mode == "unit":
                    rule_points.extend(
                        rule.reward_point_amount for _ in range(int(ordered_rule_products_qty))
                    )
                elif rule.reward_point_mode == "money":
                    # NOTE(claude): investigated and empirically verified - not a bug. Despite
                    # iterating the full `self.order_line`, the filter right below already
                    # scopes correctly to this rule's own products (`rule_products`/
                    # `rule_productless_lines`), plus the reward/combo exclusions that are
                    # needed regardless (a reward line can share a product_id with a regular
                    # eligible line). Iterating a pre-filtered line set instead would be more
                    # efficient/readable, but produces the exact same result.
                    for line in self.order_line:
                        if (
                            line.is_reward_line
                            or line.combo_item_id
                            or (
                                line.product_id not in rule_products
                                and line not in rule_productless_lines
                            )
                            or line.product_uom_qty <= 0
                        ):
                            continue
                        line_price_total = self._get_order_line_price(line, "price_total")
                        points_per_unit = float_round(
                            (rule.reward_point_amount * line_price_total / line.product_uom_qty),
                            precision_rounding=program.currency_id.rounding,
                            rounding_method="DOWN",
                        )
                        if not points_per_unit:
                            continue
                        # TODO(loti): this isn't really a split per unit (since unit is money
                        # and not uom_qty). Is this intended?
                        rule_points.extend([points_per_unit] * int(line.product_uom_qty))
            # TODO(loti): this comment seems oddly placed...
            # All checks have been passed we can now compute the points to give
            elif rule.reward_point_mode == "order":
                points += rule.reward_point_amount
            elif rule.reward_point_mode == "money":
                # Compute amount paid for rule
                # NOTE: this accounts for discounts -> 1 point per $ * (100$ - 30%) will
                # result in 70 points
                amount_paid = 0.0
                # TODO(claude): shadows the `rule_products` assigned above (from
                # `products_per_rule`, i.e. `_get_not_rewarded_order_lines().product_id`) with
                # a different source (`so_products_per_rule`, i.e. the unfiltered
                # `self.order_line.product_id`, reward/combo lines included). Harmless today -
                # this branch and the split "money" one above are mutually exclusive, and
                # `rule_products` gets reassigned fresh at the top of every rule iteration
                # anyway - but reusing the same name for a different value is confusing.
                rule_products = so_products_per_rule.get(rule, [])
                for line in self._get_threshold_lines():
                    reward_program = line.reward_id.program_id
                    if line.combo_item_id or (
                        # TODO(loti): ignore EW and GC because they're not really "free" since
                        # you've already paid for them. They're more like payment methods.
                        reward_program.is_payment_program
                        or reward_program.program_type == program.program_type
                    ):
                        continue
                    line_price_total = self._get_order_line_price(line, "price_total")
                    amount_paid += (
                        line_price_total
                        if line.product_id in rule_products or line in rule_productless_lines
                        else 0.0
                    )

                points += float_round(
                    rule.reward_point_amount * amount_paid,
                    precision_rounding=program.currency_id.rounding,
                    rounding_method="DOWN",
                )
            elif rule.reward_point_mode == "unit":
                points += rule.reward_point_amount * ordered_rule_products_qty
        # NOTE: for programs that are nominative, we always allow the program to be "applied" on
        # the order with 0 points so that `_get_claimable_rewards` returns the rewards
        # associated with those programs.
        if not program.is_nominative:
            if not code_matched:
                program_result["error"] = self.env._("This program requires a code to be applied.")
            elif not minimum_amount_matched:
                program_result["error"] = self.env._(
                    "To take advantage of this offer, your order must include at least"
                    " %(amount)s %(currency)s of the eligible products.",
                    amount=min(program.rule_ids.mapped("minimum_amount")),
                    currency=program.currency_id.name,
                )
            elif not product_qty_matched:
                program_result["error"] = self.env._(
                    "You don't have the required product quantities on your sales order."
                )
        # TODO(loti): the `is_public` check should be in `_allow_nominative_programs` IMO
        elif self.partner_id.is_public and not self._allow_nominative_programs():
            program_result["error"] = self.env._("This program is not available for public users.")
        if "error" not in program_result:
            program_result["points"] = [points] + rule_points
        return program_result

    def __try_apply_program(self, program, coupon, status):
        self.ensure_one()
        all_points = status["points"]
        points = all_points[0]
        coupons = coupon or self.env["loyalty.card"]
        if coupon:
            if program.is_nominative:
                self._add_points_for_coupon({coupon: points})
        else:
            # If the program only applies on the current order it does not make sense to fetch
            # already existing coupons.
            if program.is_nominative:
                coupon = self.env["loyalty.card"].search(
                    [("partner_id", "=", self.partner_id.id), ("program_id", "=", program.id)],
                    limit=1,
                )
                # Do not apply 'nominative' programs if no point is given and no coupon exists
                # TODO(loti): not sure if an error is warranted. We could just skip this case.
                if not points and not coupon:
                    return {
                        "error": self.env._(
                            "No card found for this loyalty program and no points will be given"
                            " with this order."
                        )
                    }
                if coupon:
                    self._add_points_for_coupon({coupon: points})
                coupons = coupon
            if not coupon:
                all_points = [p for p in all_points if p]
                partner = False
                # Loyalty programs and ewallets are nominative
                if program.is_nominative or program.program_type == "next_order_coupons":
                    partner = self.partner_id.id
                coupons = (
                    self
                    .env["loyalty.card"]
                    .sudo()
                    .with_context(loyalty_no_mail=True)
                    .create([
                        {"program_id": program.id, "partner_id": partner, "order_id": self.id}
                        for _ in all_points
                    ])
                )
                self._add_points_for_coupon(dict(zip(coupons, all_points)))
        return {"coupon": coupons}

    def _try_apply_program(self, program, coupon=None):
        """Try to apply a program using the coupon if provided.

        This function provides the full routine to apply a program, it will check for applicability
        aswell as creating the necessary coupons and co-models to give the points to the customer.

        This function does not apply any reward to the order, rewards have to be given manually.

        Returns a dict containing the error message or containing the associated coupon(s).
        """
        self.ensure_one()
        # Basic checks
        if not program.filtered_domain(self._get_program_domain()):
            return {"error": self.env._("The program is not available for this order.")}
        if program in self._get_applied_programs():
            return {
                "error": self.env._("This program is already applied to this order."),
                "already_applied": True,
            }
        if program.reward_ids:
            global_rewards = program.reward_ids.filtered("is_global_discount")
            applied_global_reward = self._get_applied_global_discount()
            best_global_rewards = (
                max(
                    global_rewards,
                    key=lambda reward: self._get_discount_amount(
                        reward, self._discountable_amount(applied_global_reward)
                    ),
                )
                if len(global_rewards) > 1
                else global_rewards
            )
            if (
                best_global_rewards
                and applied_global_reward
                and self._best_global_discount_already_applied(
                    applied_global_reward, best_global_rewards
                )
            ):
                return {
                    "error": self.env._(
                        "This discount (%(discount)s) is not compatible with"
                        ' "%(other_discount)s". Please remove it in order to apply this one.',
                        discount=best_global_rewards.description,
                        other_discount=applied_global_reward.description,
                    )
                }
        # Check for applicability from the program's triggers/rules.
        # This step should also compute the amount of points to give for that program on that order.
        status = self._program_check_compute_points(program)[program]
        if "error" in status:
            return status
        return self.__try_apply_program(program, coupon, status)

    def _try_apply_code(self, code):
        """Try to apply a promotional code to the sales order.

        It can be either from a coupon or a program rule.

        Returns a dict with the following possible keys:
        - 'not_found': Populated with True if the code did not yield any result.
        - 'error': Any error message that could occur.
        OR The result of `_get_claimable_rewards` with the found or newly created coupon, it will be
        empty if the coupon was consumed completely.
        """
        self.ensure_one()

        base_domain = self._get_trigger_domain()
        domain = Domain.AND([base_domain, [("mode", "=", "with_code"), ("code", "=", code)]])
        rule = self.env["loyalty.rule"].search(domain)
        program = rule.program_id
        coupon = False
        check_date = self._get_confirmed_tx_create_date()

        if program.once_per_user and self.env.user._is_public():
            return {
                "error": self.env._(
                    "<span>You must "
                    "<a href='/web/login?redirect=/shop/checkout'>"
                    "login</a> to use this code</span>"
                )
            }
        if program.once_per_user and self.partner_id in program.partner_ids:
            return {"error": self.env._("This promo code can only be used once.")}
        if (
            rule in self.code_enabled_rule_ids
            and program in self.order_line.filtered("is_reward_line").reward_id.program_id
        ):
            return {"error": self.env._("This promo code is already applied.")}

        # No trigger was found from the code, try to find a coupon
        if not program:
            coupon = self.env["loyalty.card"].search([("code", "=", code)])
            if (
                not coupon
                or not coupon.program_id.active
                or not coupon.program_id.reward_ids
                or not coupon.program_id.filtered_domain(self._get_program_domain())
            ):
                return {"error": self.env._("This code is invalid (%s).", code), "not_found": True}
            if coupon.expiration_date and coupon.expiration_date < check_date:
                return {"error": self.env._("This coupon is expired.")}
            if coupon.points < min(coupon.program_id.reward_ids.mapped("required_points")):
                return {"error": self.env._("This coupon has already been used.")}
            program = coupon.program_id

        if not program or not program.active:
            return {"error": self.env._("This code is invalid (%s).", code), "not_found": True}
        if program.program_type in ("loyalty", "ewallet"):
            return {"error": self.env._("This program cannot be applied with code.")}

        # Lock the loyalty program row to block several processes that try to
        # read it at the same time. We also use NOWAIT to make sure we trigger a
        # serialization error when the processes don't have the lock and thus,
        # trigger a retry of the transaction.
        self.env.cr.execute(
            SQL("SELECT id FROM loyalty_program WHERE id = %s FOR UPDATE NOWAIT", program.id)
        )

        if program.limit_usage and program.total_order_count >= program.max_usage:
            return {"error": self.env._("This code is expired (%s).", code)}

        # Rule will count the next time the points are updated
        if rule:
            self.code_enabled_rule_ids |= rule
        is_points_program_applied = program in self._get_points_programs()
        is_reward_program_applied = program in self._get_reward_programs()
        # Condition that need to apply program (if not applied yet):
        # current -> always
        # future -> if no coupon
        # nominative -> non blocking if card exists with points
        if coupon and coupon in self.applied_coupon_ids and is_reward_program_applied:
            if claimable_rewards := self._get_claimable_rewards(forced_coupons=coupon):
                return claimable_rewards
        elif coupon:
            self.applied_coupon_ids += coupon
        if is_points_program_applied:
            # Update the points for our programs, this will take the new trigger in account
            self._update_programs_and_rewards()
        elif program.applies_on != "future" or not coupon:
            # TODO(loti): I don't get this condition. Also, I think it can be written differently
            # If no coupon -> we got a rule. But rules with codes are only possible for current
            # orders, so it doesn't make much sense to check this.
            # And it kind of makes sense to only use "current" for rules with codes since we can't
            # really apply a rule for a future order
            apply_result = self._try_apply_program(program, coupon)
            if "error" in apply_result and (
                not program.is_nominative or (program.is_nominative and not coupon)
                # TODO(loti): not sure this code is reachable if nominative and no coupon, because
                # nominative programs can't be rule-enabled afaik, and we would have returned an
                # error if neither rule nor coupon exist.
            ):
                if rule:
                    self.code_enabled_rule_ids -= rule
                if coupon and not apply_result.get("already_applied", False):
                    self.applied_coupon_ids -= coupon
                return apply_result
            coupon = apply_result.get("coupon", self.env["loyalty.card"])
        return self._get_claimable_rewards(forced_coupons=coupon)

    def _validate_order(self):
        """Override of sale to create invoice for zero amount order. If the order total is zero and
        automatic invoicing is enabled, it creates and posts an invoice.

        :return: None
        """
        super()._validate_order()
        if self.amount_total or not self.reward_amount:
            return
        if self.company_id.sale_automatic_invoice:
            # create an invoice for order with zero total amount and automatic invoice enabled
            self._force_lines_to_invoice_policy_order()
            invoice = self._create_invoices(final=True)
            invoice.action_post()

            if invoice._is_ready_to_be_sent():
                send_context = {"allow_raising": False, "allow_fallback_pdf": True}

                default_template_param = (
                    self
                    .env["ir.config_parameter"]
                    .sudo()
                    .get_int("sale.default_invoice_email_template")
                )

                if default_template_param:
                    mail_template = self.env["mail.template"].sudo().browse(default_template_param)
                    if mail_template.exists():
                        send_context["mail_template"] = mail_template

                self.env["account.move.send"]._generate_and_send_invoices_post_commit(
                    invoice, **send_context
                )
