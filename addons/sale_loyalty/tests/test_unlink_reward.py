# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta

from freezegun import freeze_time

from odoo.fields import Command, Date
from odoo.tests.common import tagged

from odoo.addons.sale_loyalty.tests.common import TestSaleCouponCommon


@tagged("-at_install", "post_install")
class TestUnlinkReward(TestSaleCouponCommon):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.promotion_program = cls.env["loyalty.program"].create({
            "name": "Buy A + 1 B, 1 B are free",
            "program_type": "promotion",
            "applies_on": "current",
            "company_id": cls.env.company.id,
            "trigger": "auto",
            "rule_ids": [
                Command.create({
                    "product_ids": cls.product_A,
                    "reward_point_amount": 1,
                    "reward_point_mode": "order",
                    "minimum_qty": 1,
                })
            ],
        })
        cls.reward = cls.env["loyalty.reward"].create({
            "program_id": cls.promotion_program.id,
            "reward_type": "discount",
        })

    def test_sale_unlink_reward(self):
        order = self._create_so(
            order_line=[
                Command.create({
                    "product_id": self.product_A.id,
                    "name": "Ordinary Product A",
                    "product_uom_qty": 1.0,
                }),
                Command.create({
                    "product_id": self.product_B.id,
                    "name": "2 Product B",
                    "product_uom_qty": 1.0,
                }),
            ]
        )
        order._update_programs_and_rewards()
        self._claim_reward(order, self.promotion_program)
        self.reward.unlink()

        # Check that the reward is archived and not deleted
        self.assertTrue(self.reward.exists())
        self.assertFalse(self.reward.active)

    def test_batch_unlink_reward_mixed_usage(self):
        """Unlinking several rewards at once must archive the ones still in use and actually
        delete the ones that aren't, regardless of batch size (regression test: previously only a
        single-record unlink got the archive-instead-of-delete fallback).
        """
        unused_program = self.env["loyalty.program"].create({
            "name": "Unused promotion",
            "program_type": "promotion",
            "applies_on": "current",
            "company_id": self.env.company.id,
            "trigger": "auto",
            "rule_ids": [Command.create({"reward_point_amount": 1, "reward_point_mode": "order"})],
        })
        # The program needs a reward to spare (`loyalty.program` requires at least one), the
        # unused one is the one actually unlinked below.
        kept_reward, unused_reward = self.env["loyalty.reward"].create([
            {"program_id": unused_program.id, "reward_type": "discount", "discount": 5},
            {"program_id": unused_program.id, "reward_type": "discount", "discount": 10},
        ])

        order = self._create_so(
            order_line=[
                Command.create({
                    "product_id": self.product_A.id,
                    "name": "Ordinary Product A",
                    "product_uom_qty": 1.0,
                }),
                Command.create({
                    "product_id": self.product_B.id,
                    "name": "2 Product B",
                    "product_uom_qty": 1.0,
                }),
            ]
        )
        order._update_programs_and_rewards()
        self._claim_reward(order, self.promotion_program)

        (self.reward | unused_reward).unlink()

        self.assertTrue(self.reward.exists(), "The reward still in use should be archived")
        self.assertFalse(self.reward.active)
        self.assertFalse(unused_reward.exists(), "The unused reward should have been deleted")
        self.assertTrue(kept_reward.exists(), "Rewards not part of the unlink should be untouched")

    def test_unlink_expired_coupon_line(self):
        """Ensure that lines linked to expired coupons get unlinked from the order."""
        order = self._create_so(order_line=[Command.create({"product_id": self.product_A.id})])
        coupon_program = self.code_promotion_program
        self.env["loyalty.generate.wizard"].with_context(active_id=coupon_program.id).create({
            "coupon_qty": 1,
            "points_granted": 1,
        }).generate_coupons()
        coupon = coupon_program.coupon_ids
        self._apply_promo_code(order, coupon.code)
        self.assertTrue(order.order_line.coupon_id)
        with freeze_time(Date.today() - timedelta(days=1)):
            coupon.expiration_date = Date.today()
        order._update_programs_and_rewards()
        self.assertFalse(order.order_line.coupon_id)
