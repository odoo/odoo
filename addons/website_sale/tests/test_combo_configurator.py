# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import HttpCase, JsonRpcException, tagged
from odoo.tools import mute_logger

from odoo.addons.website_sale.controllers.cart import Cart
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged("post_install", "-at_install")
class TestWebsiteSaleComboConfigurator(HttpCase, WebsiteSaleCommon):
    _test_user_groups = (
        "base.group_user",
        "product.group_product_manager",
        "sales_team.group_sale_manager",  # FIXME: use sales_team.group_sale_salesman
        "website.group_website_designer",  # website config (show_line_subtotals_tax_selection)
    )

    _test_user_name = "Test Sales & Product Manager"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cart_controller = Cart()

    def test_website_sale_combo_configurator(self):
        no_variant_attribute = self.env["product.attribute"].create({
            "name": "No variant attribute",
            "create_variant": "no_variant",
            "value_ids": [
                Command.create({"name": "A"}),
                Command.create({"name": "B", "is_custom": True, "default_extra_price": 1}),
            ],
        })
        product_a1 = self.env["product.template"].create({
            "name": "Product A1",
            "website_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": no_variant_attribute.id,
                    "value_ids": [Command.set(no_variant_attribute.value_ids.ids)],
                })
            ],
        })
        combo_a = self.env["product.combo"].create({
            "name": "Combo A",
            "combo_item_ids": [
                Command.create({"product_id": product_a1.product_variant_id.id, "extra_price": 5}),
                Command.create({"product_id": self._create_product(name="Product A2").id}),
            ],
        })
        combo_b = self.env["product.combo"].create({
            "name": "Combo B",
            "combo_item_ids": [
                Command.create({"product_id": self._create_product(name="Product B1").id}),
                Command.create({"product_id": self._create_product(name="Product B2").id}),
            ],
        })
        combo_product = self._create_product(
            name="Combo product",
            list_price=25,
            type="combo",
            combo_ids=[Command.link(combo_a.id), Command.link(combo_b.id)],
        )
        self.website.show_line_subtotals_tax_selection = "tax_included"
        self.start_tour(combo_product.website_url, "website_sale.combo_configurator")

    def test_website_sale_combo_configurator_multi_quantity(self):
        """Test the combo configurator's per-item quantity buttons, picking several units of a
        single item, and the radio-like replacement behavior of combo choices with
        `included_qty=1`.
        """
        drinks_combo = self.env["product.combo"].create({
            "name": "Drinks",
            "included_qty": 2,
            "combo_item_ids": [
                Command.create({"product_id": self._create_product(name="Cola").id}),
                Command.create({"product_id": self._create_product(name="Fanta").id}),
                Command.create({"product_id": self._create_product(name="Sprite").id}),
            ],
        })
        dessert_combo = self.env["product.combo"].create({
            "name": "Dessert",
            "included_qty": 1,
            "combo_item_ids": [
                Command.create({"product_id": self._create_product(name="Cake").id}),
                Command.create({"product_id": self._create_product(name="IceCream").id}),
            ],
        })
        combo_product = self._create_product(
            name="Combo product",
            list_price=25,
            type="combo",
            combo_ids=[Command.link(drinks_combo.id), Command.link(dessert_combo.id)],
        )
        self.start_tour(
            combo_product.website_url, "website_sale.combo_configurator_multi_quantity",
        )

    def test_website_sale_combo_configurator_single_configuration(self):
        """Test that the combo configurator isn't shown if there's a single configuration."""
        no_variant_attribute = self.env["product.attribute"].create({
            "name": "No variant attribute",
            "create_variant": "no_variant",
            "value_ids": [Command.create({"name": "A"})],
        })
        product = self.env["product.template"].create({
            "name": "Test product",
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": no_variant_attribute.id,
                    "value_ids": [Command.set(no_variant_attribute.value_ids.ids)],
                })
            ],
            "website_published": True,
        })
        combo = self.env["product.combo"].create({
            "name": "Test combo",
            "combo_item_ids": [Command.create({"product_id": product.product_variant_id.id})],
        })
        combo_product = self._create_product(
            name="Combo product", type="combo", combo_ids=[Command.link(combo.id)]
        )
        self.start_tour(
            combo_product.website_url, "website_sale.combo_configurator_single_configuration"
        )

    def test_website_sale_combo_configurator_single_configurable_item(self):
        """Test that the combo configurator is shown if there's a single combo item, but that combo
        item is configurable.
        """
        no_variant_attribute = self.env["product.attribute"].create({
            "name": "No variant attribute",
            "create_variant": "no_variant",
            "value_ids": [Command.create({"name": "A", "is_custom": True})],
        })
        product = self.env["product.template"].create({
            "name": "Test product",
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": no_variant_attribute.id,
                    "value_ids": [Command.set(no_variant_attribute.value_ids.ids)],
                })
            ],
        })
        combo = self.env["product.combo"].create({
            "name": "Test combo",
            "combo_item_ids": [Command.create({"product_id": product.product_variant_id.id})],
        })
        combo_product = self._create_product(
            name="Combo product", type="combo", combo_ids=[Command.link(combo.id)]
        )
        self.start_tour(
            combo_product.website_url, "website_sale.combo_configurator_single_configurable_item"
        )

    @mute_logger("odoo.http")
    def test_website_sale_combo_configurator_incomplete_selection(self):
        """Test that a combo can't be added to the cart with missing combo choices."""
        combos = self.env["product.combo"].create([
            {
                "name": f"Combo {suffix}",
                "combo_item_ids": [Command.create({"product_id": self._create_product().id})],
            }
            for suffix in ("A", "B")
        ])
        combo_product = self._create_product(type="combo", combo_ids=[Command.set(combos.ids)])
        item_a, item_b = combos.combo_item_ids

        def add_to_cart(combo_items):
            return self.make_jsonrpc_request(
                "/shop/cart/add",
                {
                    "product_template_id": combo_product.product_tmpl_id.id,
                    "product_id": combo_product.id,
                    "quantity": 1,
                    "linked_products": [
                        {
                            "product_template_id": item.product_id.product_tmpl_id.id,
                            "parent_product_template_id": combo_product.product_tmpl_id.id,
                            "quantity": 1,
                            "product_id": item.product_id.id,
                            "combo_item_id": item.id,
                            "no_variant_attribute_value_ids": [],
                            "product_custom_attribute_values": [],
                        }
                        for item in combo_items
                    ],
                },
            )

        with self.assertRaises(JsonRpcException):  # A combo choice is unanswered.
            add_to_cart(item_a)
        with self.assertRaises(JsonRpcException):  # The same combo choice is answered twice.
            add_to_cart(item_a + item_a)
        with self.assertRaises(JsonRpcException):  # Every choice is answered, but one twice.
            add_to_cart(item_a + item_a + item_b)
        self.assertEqual(add_to_cart(item_a + item_b)["quantity"], 1)

    def test_website_sale_combo_max_quantity_empty(self):
        product = self._create_product()
        combo = self.env["product.combo"].create({
            "name": "Empty Combo",
            "combo_item_ids": [Command.create({"product_id": product.id})],
        })
        combo.combo_item_ids.unlink()
        self.assertEqual(combo._get_max_quantity(self.website, self.cart), 0)

    def test_combo_item_tax_included_extra_price(self):
        """Test that combo item extra prices in the website sale configurator include taxes when the
        website is configured to display tax-inclusive prices.
        """
        self.website.show_line_subtotals_tax_selection = "tax_included"
        tax_10 = self.env["account.tax"].sudo().create({"name": "Tax 10%", "amount": 10.0})

        product = self._create_product(
            name="Product", list_price=0.0, taxes_id=[Command.link(tax_10.id)]
        )
        combo = self.env["product.combo"].create({
            "name": "Combo choice",
            "combo_item_ids": [Command.create({"product_id": product.id, "extra_price": 10.0})],
        })
        combo_product = self._create_product(
            name="Combo product", list_price=50.0, type="combo", combo_ids=[Command.link(combo.id)]
        )

        result = self.make_jsonrpc_request(
            "/website_sale/combo_configurator/get_data",
            {
                "product_tmpl_id": combo_product.product_tmpl_id.id,
                "quantity": 1,
                "date": datetime(2026, 1, 1).isoformat(),
            },
        )

        combo_item_data = result["combos"][0]["combo_items"][0]
        self.assertAlmostEqual(combo_item_data["extra_price"], 11.0)

    def _create_multiplier_combo(self, burger_stock=100, drink_stock=100, drink_included_qty=2):
        """Create a combo with two choices:
        - "Burger" (`included_qty=1`): one unit of `burger` is consumed per combo.
        - "Drink" (`included_qty=drink_included_qty`): `drink_included_qty` units of `drink` are
          consumed per combo (i.e. `selected_combo_item_qty` > 1 when fully selected).
        """
        burger = self._create_product(
            name="Test Burger",
            is_storable=True,
            allow_out_of_stock_order=False,
            qty_available=burger_stock,
        )
        drink = self._create_product(
            name="Test Drink",
            is_storable=True,
            allow_out_of_stock_order=False,
            qty_available=drink_stock,
        )
        burger_combo = self.env["product.combo"].create({
            "name": "Test Burger Combo",
            "included_qty": 1,
            "combo_item_ids": [Command.create({"product_id": burger.id})],
        })
        drink_combo = self.env["product.combo"].create({
            "name": "Test Drink Combo",
            "included_qty": drink_included_qty,
            "combo_item_ids": [Command.create({"product_id": drink.id})],
        })

        combo_product = self._create_product(
            name="Test Menu Combo",
            type="combo",
            combo_ids=[Command.set([burger_combo.id, drink_combo.id])],
        )
        return burger, drink, burger_combo, drink_combo, combo_product

    def _combo_item_payload(self, combo, quantity, selected_combo_item_qty, parent_template_id):
        combo_item = combo.combo_item_ids
        return {
            "product_id": combo_item.product_id.id,
            "product_template_id": combo_item.product_id.product_tmpl_id.id,
            "parent_product_template_id": parent_template_id,
            "combo_item_id": combo_item.id,
            "quantity": quantity,
            "selected_combo_item_qty": selected_combo_item_qty,
            "no_variant_attribute_value_ids": [],
            "product_custom_attribute_values": [],
        }

    def test_combo_add_to_cart_blocks_when_multiplier_exceeds_stock(self):
        """A combo item consuming more than 1 unit per combo (`selected_combo_item_qty`) must be
        verified against the real consumed quantity, not the raw combo count.
        """
        burger, drink, burger_combo, drink_combo, combo_product = self._create_multiplier_combo(
            drink_stock=1, drink_included_qty=2
        )
        tmpl_id = combo_product.product_tmpl_id.id
        with self.mock_request(sale_order_id=self.cart.id):
            result = self.cart_controller.add_to_cart(
                product_template_id=tmpl_id,
                product_id=combo_product.id,
                quantity=1,
                linked_products=[
                    self._combo_item_payload(burger_combo, 1, 1, tmpl_id),
                    self._combo_item_payload(drink_combo, 1, 2, tmpl_id),
                ],
            )

        self.assertEqual(result["quantity"], 0)
        self.assertFalse(
            self.cart.order_line.filtered(
                lambda line: line.product_id in (burger, drink, combo_product)
            )
        )

    def test_combo_add_to_cart_allows_when_stock_covers_multiplier(self):
        _burger, drink, burger_combo, drink_combo, combo_product = self._create_multiplier_combo(
            drink_stock=2, drink_included_qty=2
        )
        tmpl_id = combo_product.product_tmpl_id.id
        with self.mock_request(sale_order_id=self.cart.id):
            result = self.cart_controller.add_to_cart(
                product_template_id=tmpl_id,
                product_id=combo_product.id,
                quantity=1,
                linked_products=[
                    self._combo_item_payload(burger_combo, 1, 1, tmpl_id),
                    self._combo_item_payload(drink_combo, 1, 2, tmpl_id),
                ],
            )

        self.assertEqual(result["quantity"], 1)
        drink_line = self.cart.order_line.filtered(lambda line: line.product_id == drink)
        self.assertEqual(drink_line.product_uom_qty, 2)

    def test_combo_check_combo_quantities_reconciles_multiplier_lines(self):
        """When stock forces a reduction, every combo item line (parent included) must be
        reconciled to the *same* combo count, each multiplied by its own
        `selected_combo_item_qty`, not to a shared raw quantity.
        """
        burger, drink, burger_combo, drink_combo, combo_product = self._create_multiplier_combo(
            drink_stock=3, drink_included_qty=2
        )
        tmpl_id = combo_product.product_tmpl_id.id
        with self.mock_request(sale_order_id=self.cart.id):
            result = self.cart_controller.add_to_cart(
                product_template_id=tmpl_id,
                product_id=combo_product.id,
                quantity=2,
                linked_products=[
                    self._combo_item_payload(burger_combo, 2, 1, tmpl_id),
                    self._combo_item_payload(drink_combo, 2, 2, tmpl_id),
                ],
            )

        parent_line = self.cart.order_line.filtered(lambda line: line.product_id == combo_product)
        burger_line = self.cart.order_line.filtered(lambda line: line.product_id == burger)
        drink_line = self.cart.order_line.filtered(lambda line: line.product_id == drink)

        # Only 3 drinks are available (2 needed per combo): only 1 combo can be fulfilled, and
        # every line must be brought back to that same combo count.
        self.assertEqual(result["quantity"], 1)
        self.assertEqual(parent_line.product_uom_qty, 1)
        self.assertEqual(burger_line.product_uom_qty, 1)
        self.assertEqual(drink_line.product_uom_qty, 2)

        self.assertTrue(
            any(notification["type"] == "warning" for notification in result["notifications"])
        )
        item_added = next(
            notification
            for notification in result["notifications"]
            if notification["type"] == "item_added"
        )
        quantity_by_line_id = {line["id"]: line["quantity"] for line in item_added["data"]["lines"]}
        # The notification badge must reflect each line's real quantity, not the combo count.
        self.assertEqual(quantity_by_line_id[burger_line.id], 1)
        self.assertEqual(quantity_by_line_id[drink_line.id], 2)

    def test_combo_cart_update_line_quantity_propagates_warning_and_resyncs_quantity(self):
        _burger, _drink, burger_combo, drink_combo, combo_product = self._create_multiplier_combo(
            drink_stock=2, drink_included_qty=2
        )
        tmpl_id = combo_product.product_tmpl_id.id
        with self.mock_request(sale_order_id=self.cart.id):
            self.cart_controller.add_to_cart(
                product_template_id=tmpl_id,
                product_id=combo_product.id,
                quantity=1,
                linked_products=[
                    self._combo_item_payload(burger_combo, 1, 1, tmpl_id),
                    self._combo_item_payload(drink_combo, 1, 2, tmpl_id),
                ],
            )
        parent_line = self.cart.order_line.filtered(lambda line: line.product_id == combo_product)
        self.assertEqual(parent_line.product_uom_qty, 1)

        # Both available drinks are already reserved by this combo; bumping the combo count to 2
        # (needing 2 more drinks) must be rejected with a warning, and the reported/stored
        # quantity must reflect what was actually kept, not the unavailable requested value.
        with self.mock_request(sale_order_id=self.cart.id):
            result = self.cart._cart_update_line_quantity(line_id=parent_line.id, quantity=2)

        self.assertTrue(result["warning"])
        self.assertEqual(result["quantity"], 1)
        self.assertEqual(parent_line.product_uom_qty, 1)

    def test_combo_get_max_quantity_respects_included_qty(self):
        drink = self._create_product(
            name="Test Drink", is_storable=True, allow_out_of_stock_order=False, qty_available=5
        )
        combo = self.env["product.combo"].create({
            "name": "Drink",
            "included_qty": 2,
            "combo_item_ids": [Command.create({"product_id": drink.id})],
        })

        with self.mock_request(sale_order_id=self.cart.id):
            # 5 drinks available, 2 needed per combo -> at most 2 full combos, not 5.
            self.assertEqual(combo._get_max_quantity(self.website, self.cart), 2)

    def test_combo_check_validity_rejects_selected_qty_mismatch(self):
        burger, drink, burger_combo, drink_combo, combo_product = self._create_multiplier_combo()
        parent_line = self.env["sale.order.line"].create({
            "order_id": self.cart.id,
            "product_id": combo_product.id,
            "virtual_id": "parent_line",
        })
        self.env["sale.order.line"].create({
            "order_id": self.cart.id,
            "product_id": burger.id,
            "linked_virtual_id": "parent_line",
            "combo_item_id": burger_combo.combo_item_ids.id,
            "selected_combo_item_qty": 1,
        })
        drink_line = self.env["sale.order.line"].create({
            "order_id": self.cart.id,
            "product_id": drink.id,
            "product_uom_qty": 10,
            "linked_virtual_id": "parent_line",
            "combo_item_id": drink_combo.combo_item_ids.id,
            "selected_combo_item_qty": 10,  # Should be 2, per `drink_combo.included_qty`.
        })

        with self.assertRaises(UserError):
            parent_line._check_validity()

        # Bringing the quantity back in line with `included_qty` must clear the error.
        drink_line.write({"product_uom_qty": 2, "selected_combo_item_qty": 2})
        parent_line._check_validity()
