# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from odoo.addons.payment_loyalty.tests.common import publish_loyalty_provider
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged("post_install", "-at_install")
class TestShopGiftCardPaymentUi(HttpCase, WebsiteSaleCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["loyalty.program"].search([]).active = False
        cls.env.ref("website_sale.reduction_code").active = True

        cls.partner_admin = cls.env.ref("base.user_admin").partner_id
        cls.partner_admin.write(cls.dummy_partner_address_values)

        # A service skips the delivery step
        cls.service = cls.env["product.product"].create({
            "name": "Gift Card Payment Service",
            "type": "service",
            "list_price": 100.0,
            "taxes_id": [Command.clear()],
            "website_published": True,
        })

        publish_loyalty_provider(cls.env, "gift_card", cls.env.company)
        publish_loyalty_provider(cls.env, "ewallet", cls.env.company)
        cls.gift_card_program = cls.env["loyalty.program"].create({
            "name": "Gift Cards",
            "program_type": "gift_card",
        })
        cls.ewallet_program = cls.env["loyalty.program"].create({
            "name": "eWallets",
            "program_type": "ewallet",
        })

    def _create_gift_card(self, code, balance):
        return (
            self
            .env["loyalty.card"]
            .sudo()
            .create({"program_id": self.gift_card_program.id, "code": code, "points": balance})
        )

    def _enable_demo_provider(self):
        if self.env["ir.module.module"]._get("payment_demo").state != "installed":
            self.skipTest("The Demo provider is not installed")
        self.env.ref("payment.payment_provider_demo").sudo().write({
            "company_id": self.env.company.id,
            "is_published": True,
        })

    def _start_tour(self, tour_name):
        self.start_tour(self.service.website_url, tour_name, login="admin")

    def test_gift_card_and_demo_payment_debit_gift_card(self):
        self._enable_demo_provider()
        gift_card = self._create_gift_card("GIFT-40", 40)
        self._start_tour("website_sale_loyalty.gift_card_partial_payment")
        gift_card.invalidate_recordset(["points"])
        self.assertEqual(gift_card.points, 0)

    def test_gift_card_covering_cart_confirms_order(self):
        self._create_gift_card("GIFT-200", 200)
        self._start_tour("website_sale_loyalty.gift_card_full_payment")
        order = (
            self
            .env["sale.order.line"]
            .sudo()
            .search([("product_id", "=", self.service.id)])
            .order_id
        )
        self.assertEqual(order.state, "sale")

    def test_ewallet_and_demo_payment_debit_ewallet(self):
        self._enable_demo_provider()
        ewallet = (
            self
            .env["loyalty.card"]
            .sudo()
            .create({
                "program_id": self.ewallet_program.id,
                "partner_id": self.partner_admin.id,
                "points": 30,
            })
        )
        self._start_tour("website_sale_loyalty.ewallet_partial_payment")
        ewallet.invalidate_recordset(["points"])
        self.assertEqual(ewallet.points, 0)
