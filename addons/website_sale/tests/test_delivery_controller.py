# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.payment.tests.common import PaymentCommon
from odoo.addons.website_sale.controllers.delivery import Delivery
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged("post_install", "-at_install")
class TestWebsiteSaleDeliveryController(PaymentCommon, WebsiteSaleCommon):
    _test_user_groups = (
        "base.group_user",
        "product.group_product_manager",
        "sales_team.group_sale_manager",  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = "Test Sales & Product Manager"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Controller = Delivery()
        cls.empty_cart = cls._create_so(order_line=[])

    # test that changing the delivery method while there is a pending transaction raises an error
    def test_controller_change_carrier_when_transaction(self):
        self.empty_cart.sudo().transaction_ids = self._create_transaction(
            flow="redirect", state="pending"
        )
        with (
            self.mock_request(sale_order_id=self.empty_cart.id) as request,
            self.assertRaises(UserError),
        ):
            request.cart = self.empty_cart
            self.Controller.shop_set_delivery_method(dm_id=self.free_delivery.id)

    # test that changing the delivery method while there is a draft transaction is successful
    def test_controller_change_carrier_when_draft_transaction(self):
        self.empty_cart.sudo().transaction_ids = self._create_transaction(
            flow="redirect", state="draft"
        )
        with self.mock_request(sale_order_id=self.empty_cart.id):
            self.Controller.shop_set_delivery_method(dm_id=self.free_delivery.id)

    def test_available_methods(self):
        self.env["delivery.carrier"].search([]).action_archive()
        self.product_delivery_poste = self.env["product.product"].create({
            "name": "The Poste",
            "type": "service",
            "categ_id": self.env.ref("delivery.product_category_deliveries").id,
            "sale_ok": False,
            "purchase_ok": False,
            "list_price": 20.0,
        })
        self.env["delivery.carrier"].create([
            {
                "name": "Over 300",
                "delivery_type": "in_house",
                "product_id": self.product_delivery_poste.id,
                "website_published": True,
                "price_rule_ids": [
                    Command.create({"operator": ">=", "max_value": 300, "variable": "price"})
                ],
            },
            {
                "name": "Under 300",
                "delivery_type": "in_house",
                "product_id": self.product_delivery_poste.id,
                "website_published": True,
                "price_rule_ids": [
                    Command.create({"operator": "<", "max_value": 300, "variable": "price"})
                ],
            },
            {
                "name": "No rules",
                "delivery_type": "in_house",
                "product_id": self.product_delivery_poste.id,
                "website_published": True,
            },
            {
                "name": "Fixed",
                "product_id": self.product_delivery_poste.id,
                "website_published": True,
            },
        ])

        self.assertEqual(
            self.empty_cart._get_delivery_methods().mapped("name"),
            ["Over 300", "Under 300", "No rules", "Fixed"],
            "Methods should stay available when no pricing rule matches.",
        )

    def test_recompute_cart_recomputes_delivery_rate(self):
        delivery_product = self.env["product.product"].create({
            "name": "Delivery Fee",
            "type": "service",
            "sale_ok": False,
            "purchase_ok": False,
        })
        carrier = self.env["delivery.carrier"].create({
            "name": "Free over 15",
            "delivery_type": "in_house",
            "product_id": delivery_product.id,
            "website_published": True,
            "price_rule_ids": [
                Command.create({
                    "operator": ">=",
                    "max_value": 15,
                    "variable": "price",
                    "list_base_price": 0,
                }),
                Command.create({
                    "operator": "<",
                    "max_value": 15,
                    "variable": "price",
                    "list_base_price": 10,
                }),
            ],
        })
        order = self.empty_cart
        order.order_line = [Command.create({"product_id": self.product.id, "product_uom_qty": 1.0})]
        order.partner_id.write(self.dummy_partner_address_values)
        with self.mock_request(sale_order_id=order.id) as request:
            order = request.cart
            order._set_delivery_method(carrier)
            self.assertEqual(order.amount_delivery, 0.0)

            self.product.list_price = 10.0
            order._update_cart_taxes_and_prices()

        self.assertEqual(order.amount_delivery, 10.0)

    def _enable_user_choice_delivery_estimate(self, carrier):
        carrier.write({
            "delivery_estimate_mode": "user_choice",
            "delivery_estimate_min_days": 1,
            "delivery_estimate_max_days": 90,
            "delivery_calendar_id": self.env["resource.calendar"].search([], limit=1).id,
        })
        return carrier._get_delivery_estimate_dates()

    def test_user_choice_mode_keeps_customer_chosen_date(self):
        """The delivery date that the customer picks at checkout is kept."""
        delivery_estimate_dates = self._enable_user_choice_delivery_estimate(self.free_delivery)
        with self.mock_request(sale_order_id=self.cart.id) as request:
            order = request.cart
            order._set_delivery_method(self.free_delivery)
            # The customer picks a date, as `/website_sale/set_delivery_date` does
            order.commitment_date = delivery_estimate_dates[-1]

            order._update_cart_taxes_and_prices()

        self.assertEqual(order.commitment_date.date().isoformat(), delivery_estimate_dates[-1])

    def test_user_choice_mode_resets_date_no_longer_offered(self):
        delivery_estimate_dates = self._enable_user_choice_delivery_estimate(self.free_delivery)
        with self.mock_request(sale_order_id=self.cart.id) as request:
            order = request.cart
            order._set_delivery_method(self.free_delivery)
            order.commitment_date = "2020-01-01"

            order._update_cart_taxes_and_prices()

        self.assertEqual(order.commitment_date.date().isoformat(), delivery_estimate_dates[0])

    def test_order_summary_values_render_line_prices(self):
        self.website.sudo().show_line_subtotals_tax_selection = "tax_included"
        fiscal_position = self.env["account.fiscal.position"].sudo().create({"name": "Foreign"})
        tax_21, tax_20 = (
            self
            .env["account.tax"]
            .sudo()
            .create([
                {"name": "Tax 21%", "amount": 21},
                {"name": "Tax 20%", "amount": 20, "fiscal_position_ids": fiscal_position.ids},
            ])
        )
        tax_20.original_tax_ids = tax_21
        product = self._create_product(list_price=100.0, taxes_id=tax_21.ids)
        order = self._create_so(order_line=[Command.create({"product_id": product.id})])
        order.fiscal_position_id = fiscal_position
        order._recompute_taxes()

        with self.mock_request(sale_order_id=order.id):
            summary_content = self.Controller._order_summary_values(order)[
                "website_sale.cart_summary_content"
            ]

        self.assertIn("120.00", summary_content)

    def test_order_summary_values_include_cash_rounding(self):
        cash_rounding = self.env["account.cash.rounding"].sudo().create({"name": "Round to 1.00"})
        product = self._create_product(list_price=10.75, taxes_id=None)
        order = self._create_so(
            order_line=[Command.create({"product_id": product.id})],
            cash_rounding_id=cash_rounding.id,
        )

        with self.mock_request(sale_order_id=order.id):
            summary_values = self.Controller._order_summary_values(order)

        self.assertIn("0.25", summary_values["amount_cash_rounding"])
