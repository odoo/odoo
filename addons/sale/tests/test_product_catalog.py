# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from odoo.addons.sale.tests.common import SaleCommon


@tagged("post_install", "-at_install")
class TestProductCatalog(HttpCase, SaleCommon):
    _test_user_groups = (
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = 'Test Sales & Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.pricelist = cls._enable_pricelists()
        cls.empty_order = cls._create_so(order_line=[])

        cls.res_model = cls.empty_order._name
        cls.res_id = cls.empty_order.id
        cls._base_url = cls.base_url()
        cls.products = cls.product + cls.service_product

    def setUp(self):
        super().setUp()

        self.authenticate(self.sale_manager.login, self.sale_manager.login)

    def request_get_order_lines_info(self, products, **kwargs):
        response = self.opener.post(
            url=self._base_url + "/product/catalog/order_lines_info",
            json={
                "params": {
                    "res_model": self.res_model,
                    "order_id": self.res_id,
                    "product_ids": products.ids,
                    "child_field": "order_line",
                    **kwargs,
                }
            },
        )
        return response.json()["result"]

    def request_update_order_line_info(self, product, quantity=1.0, **kwargs):
        response = self.opener.post(
            url=self._base_url + "/product/catalog/update_order_line_info",
            json={
                "params": {
                    "res_model": self.res_model,
                    "order_id": self.res_id,
                    "product_id": product.id,
                    "quantity": quantity,
                    "uom_id": product.uom_id.id,
                    "child_field": "order_line",
                    **kwargs,
                }
            },
        )
        return response.json()["result"]

    def _get_default_catalog_data(self, product):
        return {
            "quantity": 0,
            "readOnly": False,
            "productType": product.type,
            "price": product.lst_price,
        }

    def check_catalog_data(self, products, expected_data=None):
        expected_data = expected_data or {}
        catalog_data = self.request_get_order_lines_info(products=products)
        for product in products:
            self.assertIn(str(product.id), catalog_data)
            product_expected_data = {
                **self._get_default_catalog_data(product),
                **expected_data.get(product.id, {}),
            }
            product_data = catalog_data[str(product.id)]
            for key, value in product_expected_data.items():
                self.assertEqual(product_data[key], value, f"{key} doesn't match")

    def _create_pricelist_discount_rules(self):
        self.pricelist.item_ids = [
            Command.create({
                "min_quantity": 1.0,
                "product_id": self.product.id,
                "compute_price": "discount",
                "price_discount": 50,
            }),
            Command.create({
                "min_quantity": 2.0,
                "product_id": self.service_product.id,
                "compute_price": "discount",
                "price_discount": 50,
            }),
        ]

    def test_catalog_context(self):
        action_data = self.empty_order.with_context(
            child_field="order_line"
        ).action_add_from_catalog()
        catalog_context = action_data["context"]
        self.assertEqual(catalog_context["product_catalog_order_id"], self.empty_order.id)
        self.assertEqual(catalog_context["product_catalog_order_model"], self.res_model)
        self.assertEqual(
            catalog_context["product_catalog_currency_id"], self.empty_order.currency_id.id
        )
        # Equal to false, as `price_unit` doesn't have a precision set.
        self.assertFalse(catalog_context["product_catalog_digits"])

    def test_empty_order_data(self):
        self.check_catalog_data(self.products)

    def test_readonly_order_data(self):
        self.empty_order._action_cancel()

        # Readonly order because in cancelled state
        self.check_catalog_data(self.service_product, {self.service_product.id: {"readOnly": True}})

    def test_data(self):
        self.empty_order.order_line = [
            Command.create({"product_id": self.service_product.id, "product_uom_qty": 1.0})
        ]

        self.check_catalog_data(self.products, {self.service_product.id: {"quantity": 1.0}})

    def test_data_with_pricelist_rules(self):
        self._create_pricelist_discount_rules()
        self.assertEqual(self.empty_order.pricelist_id, self.pricelist)
        self.check_catalog_data(
            self.products, {self.product.id: {"price": self.product.lst_price / 2}}
        )

    def test_data_with_discounted_lines(self):
        self._create_pricelist_discount_rules()
        self.empty_order.order_line = [Command.create({"product_id": self.product.id})]
        sol = self.empty_order.order_line
        self.assertEqual(sol.price_unit, self.product.lst_price)
        self.assertEqual(sol.discount, 50)

        self.check_catalog_data(
            self.products, {self.product.id: {"quantity": 1.0, "price": self.product.lst_price / 2}}
        )

    def test_update(self):
        order = self.empty_order
        self.assertFalse(order.order_line)

        # Add product to order
        product = self.service_product
        update_data = self.request_update_order_line_info(product=product)
        sol = order.order_line
        self.assertEqual(sol.product_id, product)
        self.assertEqual(sol.product_uom_qty, 1.0)
        self.assertEqual(update_data["price"], sol.price_unit)
        self.assertEqual(update_data["price"], product.lst_price)

    def test_update_with_sections(self):
        """Tests that updating a sale order with sections keeps the lines in the correct
        sequence."""
        self.assertFalse(self.empty_order.order_line)
        section = self.env["sale.order.line"].create({
            "order_id": self.empty_order.id,
            "display_type": "line_section",
            "name": "Our section",
        })
        self.request_update_order_line_info(product=self.product, section_id=section.id)
        self.request_update_order_line_info(product=self.service_product, section_id=section.id)
        other_products = self.env["product.product"].create([
            {"name": "product #3"},
            {"name": "product #4"},
        ])
        self.env["sale.order.line"].create({
            "order_id": self.empty_order.id,
            "display_type": "line_section",
            "name": "Other section",
            "sequence": 1000,
        })
        self.request_update_order_line_info(product=other_products[0], section_id=section.id)
        self.request_update_order_line_info(product=other_products[1], section_id=section.id)
        ordered_lines = self.empty_order.order_line.sorted("sequence")
        self.assertEqual(ordered_lines[0].display_type, "line_section")
        self.assertEqual(ordered_lines[-1].display_type, "line_section")
        self.assertListEqual(
            ordered_lines[1:-1].mapped("product_id.id"),
            [self.product.id, self.service_product.id] + other_products.mapped("id"),
        )

    def test_update_before_line(self):
        """Tests that products added from the catalog opened on a given position are inserted
        there, in the order they are added, and that choosing another section ignores it."""
        product_a, product_b, product_x, product_y = self.env["product.product"].create([
            {"name": "product A"},
            {"name": "product B"},
            {"name": "product X"},
            {"name": "product Y"},
        ])
        section_1, _line_a, line_b, section_2 = self.env["sale.order.line"].create([
            {
                "order_id": self.empty_order.id,
                "display_type": "line_section",
                "name": "Section 1",
                "sequence": 10,
            },
            {"order_id": self.empty_order.id, "product_id": product_a.id, "sequence": 11},
            {"order_id": self.empty_order.id, "product_id": product_b.id, "sequence": 12},
            {
                "order_id": self.empty_order.id,
                "display_type": "line_section",
                "name": "Section 2",
                "sequence": 13,
            },
        ])

        catalog_context = self.empty_order.with_context(
            child_field="order_line", catalog_insert_before_line_id=line_b.id
        ).action_add_from_catalog()["context"]
        self.assertEqual(catalog_context["catalog_section_id"], section_1.id)

        for product in (product_x, product_y):
            self.request_update_order_line_info(
                product=product, section_id=section_1.id, insert_before_line_id=line_b.id
            )
        # Another section is chosen in the catalog: the product goes at the end of it
        self.request_update_order_line_info(
            product=self.product, section_id=section_2.id, insert_before_line_id=line_b.id
        )
        ordered_lines = self.empty_order.order_line.sorted("sequence")
        self.assertListEqual(
            [line.product_id.name or line.name for line in ordered_lines],
            [
                "Section 1",
                "product A",
                "product X",
                "product Y",
                "product B",
                "Section 2",
                self.product.name,
            ],
        )

    def test_update_with_pricelist_rules(self):
        self._create_pricelist_discount_rules()

        # Add first item --> no discount
        product = self.service_product
        update_data = self.request_update_order_line_info(product=product)
        sol = self.empty_order.order_line
        self.assertRecordValues(
            sol,
            [
                {
                    "product_id": product.id,
                    "product_uom_qty": 1.0,
                    "price_unit": product.lst_price,
                    "discount": 0.0,
                }
            ],
        )
        self.assertEqual(update_data["price"], product.lst_price)

        # Add a second item --> should trigger the pricelist discount
        update_data = self.request_update_order_line_info(product=product, quantity=2.0)
        self.assertEqual(update_data["price"], product.lst_price / 2)
        self.assertRecordValues(
            sol,
            [
                {
                    "product_id": product.id,
                    "product_uom_qty": 2.0,
                    "price_unit": product.lst_price,
                    "discount": 50.0,
                }
            ],
        )

    def test_remove_product_from_catalog_without_sol(self):
        """Test update line with zero quantity and no existing line."""
        product = self.service_product
        update_data = self.request_update_order_line_info(product=product, quantity=0.0)

        self.assertEqual(update_data["price"], product.lst_price)
