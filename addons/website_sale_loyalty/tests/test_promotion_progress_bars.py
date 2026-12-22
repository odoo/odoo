# Part of Odoo. See LICENSE file for full copyright and licensing details

from odoo import Command
from odoo.tests import tagged

from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged("post_install", "-at_install")
class TestPromotionProgressBars(WebsiteSaleCommon):
    _test_user_groups = (
        "base.group_user",
        "product.group_product_manager",
        "sales_team.group_sale_manager",
    )

    def test_progress_bar_counts_non_payment_discount_towards_other_programs_threshold(self):
        """A non-payment (e.g. regular promotion) discount genuinely reduces how much was bought,
        so it must count towards another program's minimum-amount threshold - unlike a gift
        card/eWallet discount, which represents spending an already-owned balance, not a real
        price reduction.
        """
        product = self.env["product.product"].create({
            "name": "Product",
            "list_price": 100.0,
            "taxes_id": False,
        })
        applied_program, pending_program = self.env["loyalty.program"].create([
            {
                "name": "Applied 10% off",
                "program_type": "promotion",
                "applies_on": "current",
                "trigger": "auto",
                "rule_ids": [
                    Command.create({
                        "product_ids": [product.id],
                        "minimum_qty": 1,
                        "minimum_amount": 0,
                        "reward_point_amount": 1,
                    })
                ],
                "reward_ids": [
                    Command.create({
                        "reward_type": "discount",
                        "discount": 10,
                        "discount_mode": "percent",
                        "discount_applicability": "specific",
                        "discount_product_ids": [product.id],
                        "required_points": 1,
                    })
                ],
            },
            {
                "name": "Pending free shipping",
                "program_type": "promotion",
                "applies_on": "current",
                "trigger": "auto",
                "rule_ids": [Command.create({"minimum_qty": 0, "minimum_amount": 150})],
                "reward_ids": [Command.create({"reward_type": "shipping", "required_points": 1})],
            },
        ])
        order = self._create_so(order_line=[Command.create({"product_id": product.id})])
        order._update_programs_and_rewards()
        order._auto_apply_rewards()

        self.assertIn(applied_program, order._get_applied_programs())
        self.assertNotIn(pending_program, order._get_applied_programs())

        bars = {b["program_id"]: b for b in order._get_promotion_progress_bars()}
        self.assertIn(pending_program.id, bars)
        # 90 (100 - 10% discount) / 150 minimum, not 100 / 150: the already-applied discount is
        # a real price reduction and must count towards the still-pending program's threshold.
        self.assertAlmostEqual(bars[pending_program.id]["progress"], 60.0)
