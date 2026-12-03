# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command, http
from odoo.tests import tagged

from odoo.addons.base.tests.common import HttpCaseWithUserPortal
from odoo.addons.website_sale.controllers.checkout.address import Address
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon
from odoo.addons.website_sale_loyalty.controllers.cart import Cart
from odoo.addons.website_sale_loyalty.controllers.pricelist import WebsiteSaleLoyaltyPricelist


@tagged("post_install", "-at_install")
class TestFreeProductReward(HttpCaseWithUserPortal, WebsiteSaleCommon):
    _test_user_groups = (
        "base.group_user",
        "product.group_product_manager",
        "sales_team.group_sale_manager",  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = "Test Sales & Product Manager"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.WebsiteSaleAddress = Address()
        cls.WebsiteSaleCartController = Cart()
        cls.WebsiteSaleController = WebsiteSaleLoyaltyPricelist()

        cls.website = cls.website.with_user(cls.user_portal)

        cls.sofa, cls.carpet = cls.env["product.product"].create([
            {"name": "Test Sofa", "list_price": 2950.0, "website_published": True},
            {"name": "Test Carpet", "list_price": 500.0, "website_published": True},
        ])

        # Disable any other program
        cls.program = cls.env["loyalty.program"].search([]).write({"active": False})

        cls.program = cls.env["loyalty.program"].create({
            "name": "Get a product for free",
            "program_type": "promotion",
            "applies_on": "current",
            "trigger": "auto",
            "rule_ids": [
                Command.create({
                    "minimum_qty": 1,
                    "minimum_amount": 0.00,
                    "reward_point_amount": 1,
                    "reward_point_mode": "order",
                    "product_ids": cls.sofa,
                })
            ],
            "reward_ids": [
                Command.create({
                    "reward_type": "product",
                    "reward_product_id": cls.carpet.id,
                    "reward_product_qty": 1,
                    "required_points": 1,
                })
            ],
        })

        installed_modules = cls.env["ir.module.module"].search([("state", "=", "installed")])
        for _ in http.routing_map._generate_routing_rules(
            installed_modules.mapped("name"), nodb_only=False
        ):
            pass

    def test_add_product_to_cart_when_it_exist_as_free_product(self):
        # This test the flow when we claim a reward in the cart page and then we
        # want to add the product again
        with self.mock_request() as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.sofa.product_tmpl_id, product_id=self.sofa.id, quantity=1
            )
            order = request.cart
            self.WebsiteSaleController.claim_reward(self.program.reward_ids[0].id)
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.carpet.product_tmpl_id,
                product_id=self.carpet.id,
                quantity=1,
            )
            sofa_line = order.order_line.filtered(lambda line: line.product_id.id == self.sofa.id)
            carpet_reward_line = order.order_line.filtered(
                lambda line: line.product_id.id == self.carpet.id and line.is_reward_line
            )
            carpet_line = order.order_line.filtered(
                lambda line: line.product_id.id == self.carpet.id and not line.is_reward_line
            )
            self.assertEqual(sofa_line.product_uom_qty, 1, "Should have only 1 qty of Sofa")
            self.assertEqual(
                carpet_reward_line.product_uom_qty,
                1,
                "Should have only 1 qty for the carpet as reward",
            )
            self.assertEqual(
                carpet_line.product_uom_qty, 1, "Should have only 1 qty for carpet as non reward"
            )

    def test_get_claimable_free_shipping(self):
        cart = self._create_so(order_line=[])
        self.program.write({
            "program_type": "next_order_coupons",
            "applies_on": "future",
            "coupon_ids": [Command.clear(), Command.create({"partner_id": cart.partner_id.id})],
            "reward_ids": [
                Command.update(
                    self.program.reward_ids.id,
                    {"reward_type": "shipping", "reward_product_id": None},
                )
            ],
        })
        self.program.coupon_ids._adjust_points({self.program.coupon_ids: 100}, "Initial balance")
        coupon = self.program.coupon_ids

        with self.mock_request(sale_order_id=cart.id):
            self.assertDictEqual(
                cart._get_claimable_and_showable_rewards(), {coupon: self.program.reward_ids}
            )
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.sofa.product_tmpl_id, product_id=self.sofa.id, quantity=1
            )
            self.WebsiteSaleController.claim_reward(self.program.reward_ids.id, code=coupon.code)
            self.assertTrue(cart.order_line.reward_id)
            self.assertFalse(
                cart._get_claimable_and_showable_rewards(),
                "Rewards should no longer be claimable if already claimed",
            )

    def test_remove_free_product_reward(self):
        order = self._create_so(order_line=[])
        with self.mock_request(sale_order_id=order.id):
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.sofa.product_tmpl_id, product_id=self.sofa.id, quantity=1
            )
            self.WebsiteSaleController.claim_reward(self.program.reward_ids[0].id)
            free_product_line = order.order_line.filtered(
                lambda line: line.product_id.id == self.carpet.id and line.is_reward_line
            )
            self.assertTrue(free_product_line)

            self.WebsiteSaleCartController.update_cart(line_id=free_product_line.id, quantity=0)

            free_product_line = order.order_line.filtered(
                lambda line: line.product_id.id == self.carpet.id and line.is_reward_line
            )
            self.assertFalse(free_product_line)

    def test_zero_priced_reward_line_does_not_block_checkout(self):
        """
        A reward line priced at 0 (e.g. a free gift whose product has no sale price) must not be
        treated as a forbidden zero-priced product when `prevent_zero_price_sale` is set.
        """
        self.website.sudo().prevent_sale = True

        with self.mock_request():
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.sofa.product_tmpl_id, product_id=self.sofa.id, quantity=1
            )
            self.WebsiteSaleController.claim_reward(self.program.reward_ids.id)

            response = self.WebsiteSaleAddress.shop_address()

        self.assertEqual(
            response.status_code,
            200,
            msg="The free gift must not be flagged as a zero-priced product and prevent checkout.",
        )
