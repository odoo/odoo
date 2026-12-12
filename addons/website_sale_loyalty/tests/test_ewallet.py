# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import http
from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from odoo.addons.payment_loyalty.tests.common import publish_loyalty_provider
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon
from odoo.addons.website_sale_loyalty.controllers.cart import Cart
from odoo.addons.website_sale_loyalty.controllers.main import WebsiteSale


@tagged("post_install", "-at_install")
class TestEwallet(HttpCase, WebsiteSaleCommon):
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
        cls.WebsiteSaleCartController = Cart()

        cls.product.write({"taxes_id": [Command.clear()]})

        cls.topup = cls.env["product.product"].create({
            "name": "Ewallet Top up",
            "list_price": 50.0,
            "website_published": True,
        })

        cls.ewallet_program = cls.env["loyalty.program"].create([
            {
                "name": "E-wallet Card Program",
                "program_type": "ewallet",
                "trigger": "auto",
                "applies_on": "future",
                "rule_ids": [
                    Command.create({
                        "reward_point_mode": "money",
                        "reward_point_amount": 10,
                        "product_ids": cls.topup,
                    })
                ],
            }
        ])

        cls.ewallet_provider = publish_loyalty_provider(cls.env, "ewallet", cls.env.company)

        installed_modules = set(
            cls.env["ir.module.module"].search([("state", "=", "installed")]).mapped("name")
        )
        for _ in http.routing_map._generate_routing_rules(installed_modules, nodb_only=False):
            pass

    def _create_ewallet(self, balance=10, partner=None):
        self.env["loyalty.generate.wizard"].create({
            "program_id": self.ewallet_program.id,
            "coupon_qty": 1,
            "points_granted": balance,
        }).generate_coupons()
        ewallet = self.ewallet_program.coupon_ids[-1]
        ewallet.partner_id = partner or self.env.user.partner_id
        return ewallet

    def _add_product_to_cart(self, request):
        """Add the product (20) to the cart."""
        self.WebsiteSaleCartController.add_to_cart(
            product_template_id=self.product.product_tmpl_id, product_id=self.product.id, quantity=1
        )
        return request.cart

    def _use_ewallet(self, request, ewallet):
        """Add the product (20) to the cart and press "Use" on the eWallet."""
        order = self._add_product_to_cart(request)
        self.WebsiteSaleController.use_ewallet(str(ewallet.id))
        return order

    def test_cart_offers_ewallet_of_customer(self):
        ewallet = self._create_ewallet()
        with self.mock_request(user=self.env.user) as request:
            order = self._add_product_to_cart(request)
            self.assertIn(ewallet, order._get_spendable_ewallets())

    def test_cart_does_not_offer_ewallet_of_other_contact(self):
        contact = self.env["res.partner"].create({
            "name": "Colleague",
            "parent_id": self.env.user.partner_id.id,
        })
        ewallet = self._create_ewallet(partner=contact)
        with self.mock_request(user=self.env.user) as request:
            order = self._add_product_to_cart(request)
            self.assertNotIn(ewallet, order._get_spendable_ewallets())

    def test_cart_does_not_offer_ewallet_of_program_not_on_website(self):
        self.ewallet_program.ecommerce_ok = False
        ewallet = self._create_ewallet()
        with self.mock_request(user=self.env.user) as request:
            order = self._add_product_to_cart(request)
            self.assertNotIn(ewallet, order._get_spendable_ewallets())

    def test_using_ewallet_of_other_partner_holds_nothing(self):
        ewallet = self._create_ewallet(partner=self.env["res.partner"].create({"name": "Other"}))
        with self.mock_request(user=self.env.user) as request:
            order = self._use_ewallet(request, ewallet)
            self.assertFalse(order._get_gift_card_holds())

    def test_cart_fully_paid_by_ewallet_stays_in_session(self):
        ewallet = self._create_ewallet(balance=50)
        with self.mock_request(user=self.env.user) as request:
            order = self._use_ewallet(request, ewallet)
            self.assertEqual(self.website._get_and_cache_current_cart(), order)

    def test_ewallet_without_provider_does_not_discount_order(self):
        self.ewallet_provider.sudo().is_published = False
        ewallet = self._create_ewallet()
        with self.mock_request(user=self.env.user) as request:
            order = self._use_ewallet(request, ewallet)
            self.assertEqual(order.amount_total, 20)

    def test_using_ewallet_keeps_order_total(self):
        ewallet = self._create_ewallet()
        with self.mock_request(user=self.env.user) as request:
            order = self._use_ewallet(request, ewallet)
            self.assertEqual(order.amount_total, 20)

    def test_using_ewallet_holds_its_balance(self):
        ewallet = self._create_ewallet()
        with self.mock_request(user=self.env.user) as request:
            order = self._use_ewallet(request, ewallet)
            self.assertEqual(order._get_gift_card_holds().loyalty_card_id, ewallet)

    def test_using_ewallet_pays_part_of_order(self):
        ewallet = self._create_ewallet()
        with self.mock_request(user=self.env.user) as request:
            order = self._use_ewallet(request, ewallet)
            self.assertEqual(order.amount_paid, 10)

    def test_used_ewallet_is_no_longer_offered(self):
        ewallet = self._create_ewallet()
        with self.mock_request(user=self.env.user) as request:
            order = self._use_ewallet(request, ewallet)
            self.assertNotIn(ewallet, order._get_spendable_ewallets())

    def test_using_one_of_several_ewallets_holds_the_chosen_one(self):
        chosen_ewallet = self._create_ewallet()
        self._create_ewallet()
        with self.mock_request(user=self.env.user) as request:
            order = self._use_ewallet(request, chosen_ewallet)
            self.assertEqual(order._get_gift_card_holds().loyalty_card_id, chosen_ewallet)

    def test_removing_ewallet_payment_offers_it_again(self):
        ewallet = self._create_ewallet()
        with self.mock_request(user=self.env.user) as request:
            order = self._use_ewallet(request, ewallet)
            self.WebsiteSaleController.remove_gift_card(order._get_gift_card_holds().id)
            self.assertIn(ewallet, order._get_spendable_ewallets())
