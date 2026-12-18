# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.sale_loyalty.tests.common import TestSaleCouponCommon


@tagged("post_install", "-at_install")
class TestSaleCouponMultiCompany(TestSaleCouponCommon):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.company_a = cls.env.company
        cls.company_b = cls.add_class_company("base.test_company_template", {"name": "TEST"})
        if cls.company_a == cls.company_b:
            msg = "The promotion needs a separate company"
            raise AssertionError(msg)

        cls.immediate_promotion_program_c2 = cls.env["loyalty.program"].create({
            "name": "Buy A + 1 B, 1 B are free",
            "trigger": "auto",
            "program_type": "promotion",
            "applies_on": "current",
            "company_id": cls.company_b.id,
            "rule_ids": [
                Command.create({
                    "product_ids": cls.product_A,
                    "reward_point_amount": 1,
                    "reward_point_mode": "order",
                })
            ],
            "reward_ids": [
                Command.create({
                    "reward_type": "product",
                    "reward_product_id": cls.product_B.id,
                    "reward_product_qty": 1,
                    "required_points": 1,
                })
            ],
        })

    def _get_applicable_programs(self, order):
        return self.env["loyalty.program"].browse(
            p.id for p in order._get_applicable_program_points()
        )

    def test_applicable_programs(self):

        order = self._create_so(
            order_line=[
                Command.create({
                    "product_id": self.product_A.id,
                    "name": "1 Product A",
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

        self.assertNotIn(self.immediate_promotion_program_c2, self._get_applicable_programs(order))
        self.assertNotIn(self.immediate_promotion_program_c2, order._get_applied_programs())

        order_b = self.env["sale.order"].create({
            "company_id": self.company_b.id,
            "partner_id": order.partner_id.id,
        })
        order_b.write({
            "order_line": [
                Command.create({
                    "product_id": self.product_A.id,
                    "name": "1 Product A",
                    "product_uom_qty": 1.0,
                }),
                Command.create({
                    "product_id": self.product_B.id,
                    "name": "2 Product B",
                    "product_uom_qty": 1.0,
                }),
            ]
        })
        self.assertNotIn(self.immediate_promotion_program, self._get_applicable_programs(order_b))
        order_b._update_programs_and_rewards()
        self.assertIn(self.immediate_promotion_program_c2, order_b._get_applied_programs())
        self.assertNotIn(self.immediate_promotion_program, order_b._get_applied_programs())

    def test_applicable_programs_on_branch_of_branch(self):
        # A program defined on the root company must still apply on an order placed on a
        # grandchild branch, regardless of how many levels of nesting are in between.
        branch_a = self.env["res.company"].create({
            "name": "Branch A",
            "parent_id": self.company_a.id,
        })
        branch_a_a = self.env["res.company"].create({
            "name": "Branch A.A",
            "parent_id": branch_a.id,
        })

        order = self.env["sale.order"].create({
            "order_line": [
                Command.create({
                    "product_id": self.product_A.id,
                    "name": "1 Product A",
                    "product_uom_qty": 1.0,
                }),
                Command.create({
                    "product_id": self.product_B.id,
                    "name": "2 Product B",
                    "product_uom_qty": 1.0,
                }),
            ],
            "company_id": branch_a_a.id,
            "partner_id": self.partner.id,
        })

        order._update_programs_and_rewards()
        self.assertIn(self.immediate_promotion_program, order._get_applied_programs())

    def test_applicable_programs_on_branch(self):
        # create a branch
        branch_a = self.env["res.company"].create({
            "name": "Branch A",
            "parent_id": self.company_a.id,
        })

        # create an order
        order = self.env["sale.order"].create({
            "order_line": [
                Command.create({
                    "product_id": self.product_A.id,
                    "name": "1 Product A",
                    "product_uom_qty": 1.0,
                }),
                Command.create({
                    "product_id": self.product_B.id,
                    "name": "2 Product B",
                    "product_uom_qty": 1.0,
                }),
            ],
            "company_id": branch_a.id,
            "partner_id": self.partner.id,
        })

        order._update_programs_and_rewards()
        self.assertIn(self.immediate_promotion_program, order._get_applied_programs())

    def test_applicable_programs_confirm_on_branch(self):
        # create a branch
        self.env["loyalty.program"].search([]).write({"active": False})
        branch_a = self.env["res.company"].create({
            "name": "Branch A",
            "parent_id": self.company_a.id,
        })

        LoyaltyProgram = self.env["loyalty.program"]
        LoyaltyProgram.create(LoyaltyProgram._get_template_values()["loyalty"])

        self.sale_user.write({"company_ids": [Command.set((branch_a + self.company_a).ids)]})

        # create an order
        order = self._create_so(
            order_line=[Command.create({"product_id": self.product_A.id})],
            company_id=branch_a.id,
            user_id=self.sale_user.id,
        )

        order.with_user(self.sale_user).with_company(branch_a.id).sudo(False).action_confirm()
        self.assertEqual(order.state, "sale")
