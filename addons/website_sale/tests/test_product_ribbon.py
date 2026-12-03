from datetime import timedelta

from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


class TestProductRibbon(WebsiteSaleCommon):
    _test_user_groups = (
        'base.group_user',
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = 'Test Sales & Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Manual ribbon
        cls.manual_ribbon = cls.env["product.ribbon"].create({
            "name": "Manual Ribbon",
            "assign": "manual",
        })

        # Sale ribbon
        cls.sale_ribbon = cls.env["product.ribbon"].create({
            "name": "Sale Ribbon",
            "assign": "sale",
        })

        # New ribbon
        cls.new_ribbon = cls.env["product.ribbon"].create({"name": "New Ribbon", "assign": "new"})

        cls.auto_assign_ribbon = cls.env["product.ribbon"].search([("assign", "!=", "manual")])

    def test_manual_ribbon_assignment(self):
        self.product.website_ribbon_id = self.manual_ribbon.id
        products_prices = {"base_price": 100, "price_reduce": 100}
        ribbon = self.product.product_tmpl_id._get_ribbon(products_prices, self.auto_assign_ribbon)
        self.assertEqual(ribbon, self.manual_ribbon, "Manual ribbon should be returned")

    def test_sale_ribbon_assignment(self):
        self.product.list_price = 100
        products_prices = {"base_price": 100, "price_reduce": 80}  # discounted
        ribbon = self.product.product_tmpl_id._get_ribbon(products_prices, self.auto_assign_ribbon)
        self.assertEqual(ribbon, self.sale_ribbon, "Sale ribbon should be returned")

    def test_new_ribbon_assignment(self):
        self.product.publish_date -= timedelta(days=10)
        products_prices = {"base_price": 100, "price_reduce": 100}
        ribbon = self.product.product_tmpl_id._get_ribbon(products_prices, self.auto_assign_ribbon)
        self.assertEqual(
            ribbon, self.new_ribbon, "New ribbon should be returned for recently published products"
        )

    def test_no_ribbon_if_none_match(self):
        self.product.publish_date -= timedelta(days=100)
        products_prices = {"base_price": 100, "price_reduce": 100}
        ribbon = self.product.product_tmpl_id._get_ribbon(
            products_prices, self.auto_assign_ribbon, self.product
        )
        self.assertFalse(ribbon, "No ribbon should be returned when no condition is matched")

    def test_ribbon_priority_assignment(self):
        self.product.website_ribbon_id = self.manual_ribbon.id
        self.product.publish_date -= timedelta(days=10)
        products_prices = {"base_price": 100, "price_reduce": 80}  # discounted
        self.sale_ribbon.sequence = 1
        self.new_ribbon.sequence = 2
        ribbon = self.product.product_tmpl_id._get_ribbon(products_prices, self.auto_assign_ribbon)
        self.assertEqual(
            ribbon, self.manual_ribbon, "Manual ribbon should have the highest priority"
        )

        self.product.website_ribbon_id = False
        ribbon = self.product.product_tmpl_id._get_ribbon(products_prices, self.auto_assign_ribbon)
        self.assertEqual(ribbon, self.sale_ribbon, "Sale ribbon should have the highest priority")

        self.new_ribbon.sequence = 1
        self.sale_ribbon.sequence = 2
        self.auto_assign_ribbon = self.env["product.ribbon"].search([("assign", "!=", "manual")])
        ribbon = self.product.product_tmpl_id._get_ribbon(products_prices, self.auto_assign_ribbon)
        self.assertEqual(ribbon, self.new_ribbon, "New ribbon should have the highest priority")
