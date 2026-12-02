# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import new_test_user, tagged

from odoo.addons.sale_loyalty.tests.common import TestSaleCouponCommon


@tagged("at_install", "-post_install")  # LEGACY at_install
class TestProgramWithoutCodeOperations(TestSaleCouponCommon):
    # Test some basic operation (create, write, unlink) on an immediate coupon program on which we
    # should apply or remove the reward automatically, as there's no program code.

    _test_user_groups = None  # FIXME list needed groups

    def test_immediate_program_basic_operation(self):

        # 2 products A are needed
        self.immediate_promotion_program.rule_ids.write({"minimum_qty": 2.0})
        # Test case 1 (1 A): Assert that no reward is given, as the product B is missing
        order = self._create_so(
            order_line=[
                Command.create({
                    "product_id": self.product_A.id,
                    "name": "1 Product A",
                    "product_uom_qty": 1.0,
                })
            ]
        )
        order._update_programs_and_rewards()
        self._claim_reward(order, self.immediate_promotion_program)
        self.assertEqual(
            len(order.order_line.ids),
            1,
            "The promo offer shouldn't have been applied as the product B isn't in the order",
        )

        # Test case 2 (1 A 1 B): Assert that no reward is given, as the product A is not present in
        # the correct quantity.
        order.write({
            "order_line": [
                Command.create({
                    "product_id": self.product_B.id,
                    "name": "2 Product B",
                    "product_uom_qty": 1.0,
                })
            ]
        })
        order._update_programs_and_rewards()
        self._claim_reward(order, self.immediate_promotion_program)
        self.assertEqual(
            len(order.order_line.ids),
            2,
            "The promo offer shouldn't have been applied as 2 product A aren't in the order",
        )

        # Test case 3 (2 A 1 B): Assert that the reward is given as the product B is now in the
        # order.
        order.write({
            "order_line": [Command.update(order.order_line[0].id, {"product_uom_qty": 2.0})]
        })
        order._update_programs_and_rewards()
        self._claim_reward(order, self.immediate_promotion_program)
        self.assertEqual(
            len(order.order_line.ids),
            3,
            "The promo offer should have been applied, the discount is not created",
        )

        # Test case 4 (1 A 1 B): Assert that the reward is removed as we don't buy 2 products B
        # anymore.
        order.write({
            "order_line": [Command.update(order.order_line[0].id, {"product_uom_qty": 1.0})]
        })
        order._update_programs_and_rewards()
        self._claim_reward(order, self.immediate_promotion_program)
        self.assertEqual(
            len(order.order_line.ids),
            2,
            "The promo reward should have been removed as the rules are not matched anymore",
        )
        self.assertEqual(
            order.order_line[0].product_id.id, self.product_A.id, "The wrong line has been removed"
        )
        self.assertEqual(
            order.order_line[1].product_id.id, self.product_B.id, "The wrong line has been removed"
        )

        # Test case 5 (1 B): Assert that the reward is removed when the order is modified and
        # doesn't match the rules anymore.
        order.write({"order_line": [Command.delete(order.order_line[0].id)]})
        order._update_programs_and_rewards()
        self._claim_reward(order, self.immediate_promotion_program)
        self.assertEqual(
            len(order.order_line.ids),
            1,
            "The promo reward should have been removed as the rules are not matched anymore",
        )
        self.assertEqual(
            order.order_line.product_id.id, self.product_B.id, "The wrong line has been removed"
        )

    def test_duplicate_order_applies_auto_promotions(self):
        """The reward lines of a duplicated order are not copied: the valid ones are applied again
        automatically."""
        program = self.immediate_promotion_program
        order = self._create_so(order_line=[Command.create({"product_id": self.product_A.id})])
        order._auto_update_loyalty()
        self.assertEqual(order.order_line.reward_id, program.reward_ids)

        new_order = order.copy()

        self.assertEqual(
            new_order.order_line.reward_id,
            program.reward_ids,
            "The auto-applied promotion should be applied on the duplicated order",
        )
        self.assertEqual(
            len(new_order.order_line.filtered("is_reward_line")),
            1,
            "The reward line should not be duplicated",
        )

    def test_duplicate_order_keeps_removed_auto_rewards_disabled(self):
        """A reward removed by the user from an order is not applied again on its duplicates."""
        program = self.immediate_promotion_program
        order = self._create_so(order_line=[Command.create({"product_id": self.product_A.id})])
        order._auto_update_loyalty()
        reward_line = order.order_line.filtered("is_reward_line")
        order.disabled_auto_rewards = program.reward_ids  # What the onchange does on removal
        reward_line.unlink()
        order._auto_update_loyalty()
        self.assertFalse(order.order_line.reward_id)

        new_order = order.copy()

        self.assertEqual(new_order.disabled_auto_rewards, program.reward_ids)
        self.assertFalse(
            new_order.order_line.reward_id,
            "The reward removed by the user should not be applied on the duplicated order",
        )

    def test_claiming_reward_from_wizard_enables_auto_apply_again(self):
        """Claiming a reward the user removed before makes it auto-applicable again."""
        program = self.immediate_promotion_program
        order = self._create_so(order_line=[Command.create({"product_id": self.product_A.id})])
        order._auto_update_loyalty()
        order.disabled_auto_rewards = program.reward_ids  # What the onchange does on removal
        order.order_line.filtered("is_reward_line").unlink()
        order._auto_update_loyalty()
        self.assertFalse(order.order_line.reward_id)

        wizard = (
            self.env["sale.loyalty.reward.wizard"]
            .with_context(active_id=order.id)
            .create({"selected_reward_ids": program.reward_ids.ids})
        )
        wizard.action_apply()

        self.assertEqual(order.order_line.reward_id, program.reward_ids)
        self.assertFalse(order.disabled_auto_rewards)

    def test_auto_update_keeps_prepayment_percent_valid(self):
        """The prepayment amount sent by the form is converted to a percentage before the update
        of the loyalty changes the total of the order."""
        self.env["loyalty.program"].create({
            "name": "10% on your order",
            "program_type": "promotion",
            "applies_on": "current",
            "trigger": "auto",
            "rule_ids": [Command.create({"reward_point_amount": 1, "reward_point_mode": "order"})],
            "reward_ids": [
                Command.create({
                    "reward_type": "discount",
                    "discount_mode": "percent",
                    "discount": 10,
                    "discount_applicability": "order",
                    "required_points": 1,
                })
            ],
        })
        order = self._create_so(order_line=[Command.create({"product_id": self.product_A.id})])
        order.prepayment_percent = 1.0
        amount_total = order.amount_total

        order.write({"prepayment_amount": amount_total, "loyalty_update_needed": True})

        self.assertLess(order.amount_total, amount_total, "The discount should be applied")
        self.assertEqual(order.prepayment_percent, 1.0)

    def test_wizard_skips_unmatched_reward_until_applied(self):
        """A selected reward that no coupon gives doesn't raise when computing the description, only
        when applying."""
        order = self._create_so(order_line=[Command.create({"product_id": self.product_A.id})])
        reward = self.immediate_promotion_program.reward_ids
        wizard = (
            self.env["sale.loyalty.reward.wizard"]
            .with_context(active_id=order.id)
            .create({"selected_reward_ids": reward.ids})
        )
        self.assertFalse(order._get_claimable_rewards(), "The reward is not claimable yet")

        self.assertFalse(wizard.applied_reward_description)
        with self.assertRaises(ValidationError):
            wizard.action_apply()

    def test_salesperson_changes_gift_card_quantity(self):
        """A salesperson can't create or write the coupons, but the update of the order does."""
        salesperson = new_test_user(
            self.env, login="loyalty_salesperson", groups="sales_team.group_sale_salesman"
        )
        order = self._create_so(
            user_id=salesperson.id,
            order_line=[Command.create({"product_id": self.product_gift_card.id})],
        ).with_user(salesperson)
        order.write({"loyalty_update_needed": True})
        self.assertEqual(len(order.coupon_point_ids), 1)

        order.write({
            "order_line": [Command.update(order.order_line.id, {"product_uom_qty": 3})],
            "loyalty_update_needed": True,
        })
        self.assertEqual(len(order.coupon_point_ids), 3, "Coupons should be created")

        order.write({
            "order_line": [Command.update(order.order_line.id, {"product_uom_qty": 1})],
            "loyalty_update_needed": True,
        })
        self.assertEqual(len(order.coupon_point_ids), 1, "Coupons should be removed")
