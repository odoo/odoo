# Part of Odoo. See LICENSE file for full copyright and licensing details

from odoo import Command, http
from odoo.tests import tagged

from odoo.addons.website_sale.tests.common import WebsiteSaleCommon
from odoo.addons.website_sale_loyalty.controllers.main import WebsiteSale


@tagged("post_install", "-at_install")
class TestClaimReward(WebsiteSaleCommon):
    _test_user_groups = (
        "base.group_user",
        "product.group_product_manager",
        "sales_team.group_sale_manager",  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = "Test Sales & Product Manager"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.WebsiteSaleController = WebsiteSale()

        cls.user_portal = cls._create_new_portal_user()
        cls.partner_portal = cls.user_portal.partner_id

        cls.env["product.pricelist"].search([]).action_archive()

        tag = cls.env["product.tag"].create({"name": "multi reward"})
        cls.product1, cls.product2 = cls.env["product.product"].create([
            {"name": "Test Product", "list_price": 10.0, "taxes_id": False, "product_tag_ids": tag},
            {
                "name": "Test Product 2",
                "list_price": 20.0,
                "taxes_id": False,
                "product_tag_ids": tag,
            },
        ])

        cls.promo_program, cls.coupon_program = cls.env["loyalty.program"].create([
            {
                "name": "Free Products",
                "program_type": "promotion",
                "applies_on": "current",
                "trigger": "auto",
                "rule_ids": [
                    Command.create({
                        "minimum_qty": 1,
                        "minimum_amount": 0.00,
                        "reward_point_amount": 3,
                    })
                ],
                "reward_ids": [
                    Command.create({
                        "reward_type": "product",
                        "reward_product_tag_id": tag.id,
                        "reward_product_qty": 1,
                        "required_points": 1,
                    })
                ],
            },
            {
                "name": "Multi-reward coupons",
                "program_type": "coupons",
                "applies_on": "current",
                "trigger": "with_code",
                "reward_ids": [
                    Command.create({
                        "reward_type": "product",
                        "reward_product_tag_id": tag.id,
                        "reward_product_qty": 1,
                        "required_points": 1,
                        "discount": None,
                    }),
                    Command.create({
                        "reward_type": "discount",
                        "discount": 10.0,
                        "discount_mode": "percent",
                        "required_points": 1,
                    }),
                ],
                "coupon_ids": [Command.create({})],
            },
        ])
        cls.coupon = cls.coupon_program.coupon_ids
        cls.coupon._adjust_points({cls.coupon: 1}, "Initial balance")

        installed_modules = set(
            cls.env["ir.module.module"].search([("state", "=", "installed")]).mapped("name")
        )
        for _ in http.routing_map._generate_routing_rules(installed_modules, nodb_only=False):
            pass

    def test_claim_reward_with_multi_products(self):
        product1, product2 = self.product2, self.product2
        order = self._create_so(order_line=[Command.create({"product_id": product1.id})])
        order._update_programs_and_rewards()
        with self.mock_request(sale_order_id=order.id):
            self.WebsiteSaleController.claim_reward(
                self.promo_program.reward_ids.id, product_id=str(product2.id)
            )
            self.assertEqual(len(order.order_line), 2, "reward line should be added to order")
            self.assertEqual(
                order.order_line[1].product_id,
                product2,
                "added reward line should should contain product 2",
            )

    def test_claim_reward_with_multi_products_missing_product_id(self):
        """Claiming a multi-product reward without picking a product must not silently claim an
        arbitrary one, it must simply not be claimed (regression test for a missing `return`).
        """
        order = self._create_so(order_line=[Command.create({"product_id": self.product1.id})])
        order._update_programs_and_rewards()
        with self.mock_request(sale_order_id=order.id):
            self.WebsiteSaleController.claim_reward(self.promo_program.reward_ids.id)
            self.assertEqual(
                len(order.order_line),
                1,
                "No reward line should be added when no product was chosen",
            )

    def test_apply_coupon_with_multiple_rewards_claim_discount(self):
        cart = self._create_so(
            partner_id=self.partner_portal.id,
            order_line=[Command.create({"product_id": self.product1.id})],
        )
        cart._update_programs_and_rewards()
        discount_reward = self.coupon_program.reward_ids.filtered("discount")

        with self.mock_request(user=self.user_portal, sale_order_id=cart.id):
            self.WebsiteSaleController.pricelist(promo=self.coupon.code)
            self.assertFalse(cart.order_line.reward_id)

            self.WebsiteSaleController.claim_reward(discount_reward.id, code=self.coupon.code)
            self.assertTrue(cart.order_line.reward_id)
            self.assertEqual(
                discount_reward,
                cart.order_line.reward_id,
                "Discount reward should be added to order",
            )
            self.assertAlmostEqual(
                cart.amount_untaxed,
                self.product1.list_price * 0.9,
                delta=cart.currency_id.rounding,
                msg="10% discount should be applied",
            )

    def test_apply_coupon_with_multiple_rewards_claim_multiproduct(self):
        cart = self._create_so(
            partner_id=self.partner_portal.id,
            order_line=[Command.create({"product_id": self.product1.id})],
        )
        cart._update_programs_and_rewards()
        multiproduct_reward = self.coupon_program.reward_ids.filtered("reward_product_tag_id")

        with self.mock_request(user=self.user_portal, sale_order_id=cart.id):
            self.WebsiteSaleController.pricelist(promo=self.coupon.code)
            self.assertFalse(cart.order_line.reward_id)

            self.WebsiteSaleController.claim_reward(
                multiproduct_reward.id, code=self.coupon.code, product_id=str(self.product1.id)
            )
            self.assertEqual(
                multiproduct_reward, cart.order_line.reward_id, "Product reward should be added"
            )
            self.assertIn(
                self.product1,
                cart.order_line.product_id,
                "Chosen reward product should be added to order",
            )

    def test_apply_multiple_different_rewards_from_same_coupon(self):
        """Test applying both a discount reward and a free product reward from the
        same coupon program when the coupon has sufficient points.
        """
        self.coupon.points = 2
        self.cart._update_programs_and_rewards()
        discount_reward = self.coupon_program.reward_ids.filtered("discount")
        multiproduct_reward = self.coupon_program.reward_ids.filtered("reward_product_tag_id")

        with self.mock_request(user=self.user_portal, sale_order_id=self.cart.id):
            self.WebsiteSaleController.pricelist(promo=self.coupon.code)
            self.assertFalse(self.cart.order_line.reward_id)

            self.WebsiteSaleController.claim_reward(discount_reward.id, code=self.coupon.code)
            self.assertIn(
                discount_reward,
                self.cart.order_line.reward_id,
                "Discount reward should be added to order",
            )

            self.WebsiteSaleController.claim_reward(
                multiproduct_reward.id, code=self.coupon.code, product_id=str(self.product1.id)
            )
            self.assertIn(
                multiproduct_reward,
                self.cart.order_line.reward_id,
                "Product reward should also be added to order",
            )
