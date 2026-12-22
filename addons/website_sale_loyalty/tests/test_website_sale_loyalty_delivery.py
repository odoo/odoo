# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from odoo.addons.base.tests.common import DISABLED_MAIL_CREATE_CONTEXT
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon
from odoo.addons.website_sale_loyalty.controllers.cart import Cart
from odoo.addons.website_sale_loyalty.controllers.delivery import WebsiteSaleLoyaltyDelivery


@tagged("post_install", "-at_install")
class TestWebsiteSaleDelivery(HttpCase, WebsiteSaleCommon):
    _test_user_groups = (
        "base.group_user",
        "product.group_product_manager",
        "sales_team.group_sale_manager",  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = "Test Sales & Product Manager"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Controller = WebsiteSaleLoyaltyDelivery()

        # Disable mail logic
        cls.env = cls.env["base"].with_context(**DISABLED_MAIL_CREATE_CONTEXT).env
        # Disable existing pricelists
        cls.env["product.pricelist"].with_context(active_test=False).search([]).unlink()
        # Disable existing reward programs
        cls.env["loyalty.program"].search([]).active = False
        # Remove taxes completely during the following tests.
        cls.env.companies.account_sale_tax_id = False

        cls.user_admin = cls.env.ref("base.user_admin")
        cls.partner_admin = cls.user_admin.partner_id
        cls.partner_admin.write(cls.dummy_partner_address_values)

        cls.website2 = cls.env["website"].create({"name": "website 2"})

        cls.product_plumbus = cls.env["product.product"].create({
            "name": "Plumbus",
            "list_price": 100.0,
            "type": "consu",
            "website_published": True,
        })

        cls.product_gift_card = cls.env["product.product"].create({
            "name": "TEST - Gift Card",
            "list_price": 50,
            "type": "service",
            "is_published": True,
        })

        gift_card_program = cls.env["loyalty.program"].create({
            "name": "Gift Cards",
            "program_type": "gift_card",
            "applies_on": "future",
            "trigger": "auto",
            "rule_ids": [
                Command.create({
                    "reward_point_amount": 1,
                    "reward_point_mode": "money",
                    "reward_point_split": True,
                    "product_ids": cls.product_gift_card.ids,
                })
            ],
            "reward_ids": [
                Command.create({
                    "reward_type": "discount",
                    "discount_mode": "per_point",
                    "discount": 1,
                    "discount_applicability": "order",
                    "required_points": 1,
                    "description": "PAY WITH GIFT CARD",
                })
            ],
        })

        # Create a gift card to be used
        cls.gift_card = cls.env["loyalty.card"].create({
            "program_id": gift_card_program.id,
            "code": "123456",
        })
        cls.gift_card._adjust_points({cls.gift_card: 50000}, "Initial balance")

        # Create a 50% discount on order code
        cls.promo_discount_code = cls.env["loyalty.program"].create({
            "name": "50% discount code",
            "program_type": "promo_code",
            "trigger": "with_code",
            "applies_on": "current",
            "rule_ids": [Command.create({"code": "test-50pc"})],
            "reward_ids": [
                Command.create({
                    "reward_type": "discount",
                    "discount": 50.0,
                    "discount_mode": "percent",
                    "discount_applicability": "order",
                })
            ],
        })

        ewallet_program = cls.env["loyalty.program"].create({
            "name": "eWallet",
            "program_type": "ewallet",
            "applies_on": "future",
            "trigger": "auto",
            "reward_ids": [
                Command.create({
                    "description": "Pay with eWallet",
                    "reward_type": "discount",
                    "discount_mode": "per_point",
                    "discount": 1,
                })
            ],
        })

        cls.ewallet = cls.env["loyalty.card"].create({
            "program_id": ewallet_program.id,
            "partner_id": cls.partner_admin.id,
        })
        cls.ewallet._adjust_points({cls.ewallet: 1000000}, "Initial balance")

        delivery_product1, delivery_product2 = cls.env["product.product"].create([
            {"name": "Delivery 1", "invoice_policy": "order", "type": "service"},
            {"name": "Delivery 2", "invoice_policy": "order", "type": "service"},
        ])

        cls.normal_delivery, cls.normal_delivery2 = cls.env["delivery.carrier"].create([
            {
                "name": "delivery1",
                "fixed_price": 5,
                "delivery_type": "in_house",
                "website_published": True,
                "product_id": delivery_product1.id,
            },
            {
                "name": "delivery2",
                "fixed_price": 10,
                "delivery_type": "in_house",
                "website_published": True,
                "product_id": delivery_product2.id,
            },
        ])

    def create_program_with_code(self, code, website_id):
        return self.env["loyalty.program"].create({
            "name": "Discount delivery",
            "program_type": "promo_code",
            "website_id": website_id.id,
            "rule_ids": [Command.create({"code": code, "minimum_amount": 0})],
        })

    def test_shop_sale_gift_card_keep_delivery(self):
        # Get admin user and set his preferred delivery method to normal delivery
        # This test also tests that we can indeed pay delivery fees with gift cards/ewallet
        self.partner_admin.sudo().property_delivery_carrier_id = self.normal_delivery
        self.start_tour(
            self.product_plumbus.website_url,
            "website_sale_loyalty.delivery_with_gift_card",
            login="admin",
        )

    def test_shipping_discount(self):
        """Check display of shipping discount promotion on checkout, combined with another reward
        (eWallet).
        """
        self.env["loyalty.program"].create({
            "name": "Buy 3, get up to $6 discount on shipping!",
            "program_type": "promotion",
            "applies_on": "current",
            "trigger": "auto",
            "rule_ids": [Command.create({"minimum_qty": 3.0})],
            "reward_ids": [Command.create({"reward_type": "shipping", "discount_max_amount": 6.0})],
        })
        self.start_tour(
            self.product_plumbus.website_url,
            "website_sale_loyalty.check_shipping_discount",
            login="admin",
        )

    def test_update_shipping_after_discount(self):
        """Verify that after applying a discount code, any `free_over` shipping gets
        recalculated.
        """
        self.free_delivery.action_archive()
        self.normal_delivery.write({"free_over": True, "amount": 75.0})
        self.start_tour(
            self.product_plumbus.website_url,
            "website_sale_loyalty.update_shipping_after_discount",
            login=self.user_admin.login,
        )

    def test_express_checkout_shipping_discount(self):
        """Check display of shipping discount promotion in express checkout form by ensuring is
        present in the values returned to the form.
        """
        # Create a discount code
        program = (
            self
            .env["loyalty.program"]
            .sudo()
            .create({
                "name": "Free Shipping",
                "program_type": "promo_code",
                "rule_ids": [Command.create({"code": "FREE", "minimum_amount": 0})],
                "reward_ids": [
                    Command.create({"reward_type": "shipping", "discount_max_amount": 6.0})
                ],
            })
        )

        # Apply discount
        self.cart._try_apply_code("FREE")
        self.cart._apply_program_reward(program.reward_ids, program.coupon_ids)

        with self.mock_request(sale_order_id=self.cart.id):
            result = self.Controller.shop_set_delivery_method(self.normal_delivery2.id)
        self.assertEqual(result["delivery_discount_minor_amount"], -600)

    def test_express_checkout_shipping_discount_uses_provider_decimals(self):
        """Test that the shipping discount of the express checkout form is converted with the
        decimals of the provider.
        """
        self.env["payment.provider"].sudo().create({
            "name": "Express Provider",
            "code": "none",
            "is_published": True,
            "allow_express_checkout": True,
        })
        program = (
            self
            .env["loyalty.program"]
            .sudo()
            .create({
                "name": "Free Shipping",
                "program_type": "promo_code",
                "rule_ids": [Command.create({"code": "FREE", "minimum_amount": 0})],
                "reward_ids": [
                    Command.create({"reward_type": "shipping", "discount_max_amount": 6.0})
                ],
            })
        )
        self.cart._try_apply_code("FREE")
        self.cart._apply_program_reward(program.reward_ids, program.coupon_ids)

        with (
            patch(
                "odoo.addons.payment.models.payment_provider.PaymentProvider"
                "._get_currency_decimals",
                autospec=True,
                side_effect=lambda provider, _currency: 3 if provider else 2,
            ),
            self.mock_request(sale_order_id=self.cart.id),
        ):
            result = self.Controller.shop_set_delivery_method(self.normal_delivery2.id)

        self.assertEqual(result["delivery_discount_minor_amount"], -6000)

    def test_express_checkout_does_not_count_delivery_discount_in_payment_values(self):
        """Test that the amount to pay does not include the free delivery amount in express
        checkout.
        """
        program = (
            self
            .env["loyalty.program"]
            .sudo()
            .create({
                "name": "Discount delivery",
                "program_type": "promo_code",
                "rule_ids": [Command.create({"code": "FREE", "minimum_amount": 0})],
                "reward_ids": [
                    Command.create({"reward_type": "shipping", "discount_max_amount": 2.0})
                ],
            })
        )
        amount_without_delivery = self.env["payment.provider"]._to_minor_currency_units(
            self.cart.amount_total, self.cart.currency_id
        )
        self.cart.set_delivery_line(self.normal_delivery, self.normal_delivery.fixed_price)
        self.cart._try_apply_code("FREE")
        self.cart._apply_program_reward(program.reward_ids, program.coupon_ids)
        with self.mock_request(sale_order_id=self.cart.id):
            payment_values = Cart()._get_express_shop_payment_values(self.cart)

        self.assertEqual(payment_values["minor_amount"], amount_without_delivery)

    def test_prevent_unarchive_when_conflicting_active_program_exists_on_same_website(self):
        """Unarchiving a program should fail if another active program already has the same
        rule code on the same website.
        """
        program = self.create_program_with_code("FREE", self.website)
        program.action_archive()
        self.create_program_with_code("FREE", self.website)

        with self.assertRaises(ValidationError):
            program.action_unarchive()

    def test_unarchive_when_conflicting_active_program_exists_on_different_website(self):
        """Unarchiving a program should succeed when another active program already has the
        same rule code on a different website.
        """
        program = self.create_program_with_code("FREE", self.website)
        program.action_archive()

        self.create_program_with_code("FREE", self.website2)
        program.action_unarchive()

    def test_prevent_unarchive_when_batch_contains_duplicate_codes_on_same_website(self):
        """Unarchiving multiple programs at once should fail if they share the same rule code
        on the same website.
        """
        program1 = self.create_program_with_code("FREE", self.website)
        program1.action_archive()
        program2 = self.create_program_with_code("FREE", self.website)
        program2.action_archive()

        with self.assertRaises(ValidationError):
            (program1 + program2).action_unarchive()
