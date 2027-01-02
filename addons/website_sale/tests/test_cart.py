# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime
from functools import partial
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import HttpCase, JsonRpcException, tagged
from odoo.tools.misc import mute_logger

from odoo.addons.product.tests.common import ProductVariantsCommon
from odoo.addons.website_sale.controllers.cart import Cart
from odoo.addons.website_sale.controllers.combo_configurator import (
    WebsiteSaleComboConfiguratorController,
)
from odoo.addons.website_sale.controllers.main import WebsiteSale
from odoo.addons.website_sale.models.product_template import ProductTemplate
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged("post_install", "-at_install")
class TestWebsiteSaleCart(ProductVariantsCommon, WebsiteSaleCommon, HttpCase):
    _test_user_groups = (
        'base.group_user',
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
        'website.group_website_designer',  # website config (prevent_sale)
    )

    _test_user_name = 'Test Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_portal = cls._create_new_portal_user()
        cls.WebsiteSaleController = WebsiteSale()
        cls.WebsiteSaleCartController = Cart()
        cls.public_user = cls.env.ref("base.public_user")
        cls.product = cls.env["product.product"].create({
            "name": "Test Product",
            "sale_ok": True,
            "website_published": True,
            "lst_price": 1000.0,
            "standard_price": 800.0,
        })

    def test_add_cart_deleted_product(self):
        # Unlink published product.
        product_template_id = self.product.product_tmpl_id
        product_id = self.product.id
        self.product.unlink()

        with self.assertRaises(UserError), self.mock_request():
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=product_template_id, product_id=product_id, quantity=1
            )

    def test_add_cart_unpublished_product(self):
        # Try to add an unpublished product
        self.product.website_published = False

        with self.assertRaises(UserError), self.mock_request():
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )

        # public but remove sale_ok
        self.product.sale_ok = False
        self.product.website_published = True

        with self.assertRaises(UserError), self.mock_request():
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )

    def test_add_cart_archived_product(self):
        # Try to add an archived product
        self.product.active = False
        # website = self.website.with_user(self.public_user)

        with self.assertRaises(UserError), self.mock_request():
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )

    def test_zero_price_product_rule(self):
        """
        With the `prevent_sale` that we have on website, we can't add free products
        to our cart.
        There is an exception for certain product types specified by the
        `_get_product_types_allow_zero_price` method, so this test ensures that it works
        by mocking that function to return the "service" product type.
        """
        self.website.prevent_sale = True
        product_consu = self.env["product.product"].create({
            "name": "Cannot be zero price",
            "type": "consu",
            "list_price": 0,
            "website_published": True,
        })
        product_service = self.env["product.product"].create({
            "name": "Can be zero price",
            "type": "service",
            "list_price": 0,
            "website_published": True,
        })

        with (
            self.assertRaises(
                UserError, msg="'consu' product type is not allowed to have a 0 price sale"
            ),
            self.mock_request(),
        ):
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=product_consu.product_tmpl_id,
                product_id=product_consu.id,
                quantity=1,
            )

        with (
            patch.object(
                ProductTemplate, "_get_product_types_allow_zero_price", return_value=["no"]
            ),
            self.mock_request() as request,
        ):
            request.env.website._create_cart()
            # service_tracking 'no' should not raise error
            request.cart._cart_add(product_id=product_service.id, quantity=1)

    def test_add_to_cart_zero_price_product_with_no_variant_extra(self):
        """Ensure that a zero-priced product with a no-variant attribute
        extra price can be added to cart.
        """
        self.website.prevent_sale = True
        self.product.list_price = 0
        self.product.product_tmpl_id.attribute_line_ids = [
            Command.create({
                "attribute_id": self.no_variant_attribute.id,
                "value_ids": [Command.set(self.no_variant_attribute.value_ids.ids)],
            })
        ]
        ptav = self.product.product_tmpl_id.attribute_line_ids.product_template_value_ids[0]
        ptav.price_extra = 100
        website = self.website.with_user(self.public_user)

        with self.mock_request(website=website) as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id.id,
                product_id=self.product.id,
                no_variant_attribute_value_ids=ptav.ids,
                quantity=1,
            )

        self.assertEqual(request.cart.order_line.product_no_variant_attribute_value_ids, ptav)

    def test_add_to_cart_combo_product_with_prevent_zero_price_sale(self):
        """Ensure that a public user can add a non-zero-priced combo product to cart when the sale
        of zero-priced products is prevented.
        """
        self.website.write({"prevent_sale": True, "prevent_sale_for": "zero_price"})
        combo_item = self._create_product(name="Combo item")
        combo = self.env["product.combo"].create({
            "name": "Test combo",
            "combo_item_ids": [Command.create({"product_id": combo_item.id})],
        })
        combo_product = self._create_product(
            name="Combo product", type="combo", combo_ids=[Command.link(combo.id)]
        )
        website = self.website.with_user(self.public_user)

        with self.mock_request(website=website) as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=combo_product.product_tmpl_id.id,
                product_id=combo_product.id,
                quantity=1,
                linked_products=[{
                    "product_template_id": combo_item.product_tmpl_id.id,
                    "parent_product_template_id": combo_product.product_tmpl_id.id,
                    "product_id": combo_item.id,
                    "combo_item_id": combo.combo_item_ids.id,
                    "product_custom_attribute_values": [],
                    "no_variant_attribute_value_ids": [],
                    "quantity": 1,
                }],
            )

        self.assertEqual(request.cart.order_line.product_id, combo_product + combo_item)

    def test_zero_price_after_pricelist_recompute_blocks_payment(self):
        """
        A cart line whose price becomes 0 after a pricelist recompute (e.g. the customer's country
        resolves a country-group pricelist that prices the product at 0) must not be payable when
        `prevent_sale` is active.
        """
        self.website.prevent_sale = True
        zero_pricelist = self._create_pricelist(
            item_ids=[
                Command.create({
                    "applied_on": "1_product",
                    "product_tmpl_id": self.product.product_tmpl_id.id,
                    "compute_price": "fixed",
                    "fixed_price": 0.0,
                })
            ]
        )
        cart = self._create_so()
        product_line = cart.order_line.filtered(lambda line: line.product_id == self.product)
        self.assertNotEqual(product_line.price_unit, 0)

        with self.mock_request(sale_order_id=cart.id):
            # Simulate pricelist change after address submission
            self.partner.write(self.dummy_partner_address_values.copy())
            self.WebsiteSaleController._apply_pricelist(zero_pricelist)
            self.assertEqual(product_line.price_unit, 0.0)

            response = self.make_jsonrpc_request(
                f"/shop/payment/transaction/{cart.id}",
                {"access_token": cart._portal_ensure_token()},
            )

            self.assertEqual(response["state"], "error")
            self.assertEqual(response["redirect"], "/shop/cart")

    def test_zero_priced_delivery_line_does_not_block_payment(self):
        """A free (0-priced) delivery line must not be treated as a forbidden zero-priced product
        when `prevent_sale` is active."""
        self.website.prevent_sale = True

        with self.mock_request(sale_order_id=self.cart.id):
            self.partner.write(self.dummy_partner_address_values.copy())
            self.cart.set_delivery_line(self.free_delivery, 0.0)

            response = self.WebsiteSaleController.shop_payment()

            # The free delivery line must not be flagged as a zero-priced product during checkout.
            self.assertEqual(response.status_code, 200)

    @mute_logger("odoo.http")
    def test_update_cart_before_payment(self):
        with self.mock_request() as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )
            sale_order = request.cart
            sale_order.access_token = "test_token"
            old_amount = sale_order.amount_total
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )

        self.partner.write(self.dummy_partner_address_values.copy())
        sale_order.partner_id = self.partner
        sale_order._set_delivery_method(self.free_delivery)

        # Try processing payment with the old amount
        with self.assertRaises(JsonRpcException, msg="odoo.exceptions.ValidationError"):
            self.make_jsonrpc_request(
                f"/shop/payment/transaction/{sale_order.id}",
                {"access_token": sale_order._portal_ensure_token(), "amount": old_amount},
            )

    @mute_logger("odoo.http")
    def test_check_order_delivery_before_payment(self):
        self.cart.write({
            "order_line": [Command.clear(), Command.create({"product_id": self.product.id})],
            "carrier_id": False,
        })
        self.partner.write(self.dummy_partner_address_values.copy())

        # Try processing payment with a storable product and no carrier_id
        result = self.make_jsonrpc_request(
            f"/shop/payment/transaction/{self.cart.id}",
            {"access_token": self.cart._portal_ensure_token()},
        )

        self.assertEqual(result["state"], "error")
        self.assertIn("No delivery method is selected.", result["state_message"])

    def test_update_cart_zero_qty(self):
        # Try to remove a product that has already been removed
        SaleOrderLine = self.env["sale.order.line"]

        with self.mock_request(user=self.user_portal) as request:
            # add the product to the cart
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )
            sale_order = request.cart
            self.assertEqual(sale_order.amount_untaxed, 1000.0)

            # remove the product from the cart
            self.WebsiteSaleCartController.update_cart(line_id=sale_order.order_line.id, quantity=0)
            self.assertEqual(sale_order.amount_total, 0.0)
            self.assertEqual(sale_order.order_line, SaleOrderLine)

            # removing the product again doesn't add a line with zero quantity
            self.WebsiteSaleCartController.update_cart(line_id=sale_order.order_line.id, quantity=0)
            self.assertEqual(sale_order.cart_quantity, 0.0)
            self.assertEqual(sale_order.order_line, SaleOrderLine)

    def test_add_to_cart_fractional_linked_product_qty(self):
        """Check that adding linked products to the cart rounds their quantity like the main
        product's, so that a linked product can't be bought for a fraction of its price."""
        optional_product_1, optional_product_2 = self.env["product.product"].create([{
            "name": name,
            "list_price": 500.0,
            "website_published": True,
        } for name in ("Optional Product 1", "Optional Product 2")])
        self.product.optional_product_ids = [
            Command.link(optional_product_1.product_tmpl_id.id),
            Command.link(optional_product_2.product_tmpl_id.id),
        ]

        with self.mock_request(user=self.user_portal) as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id.id,
                product_id=self.product.id,
                quantity=1,
                linked_products=[{
                    "product_id": prod.id,
                    "product_template_id": prod.product_tmpl_id.id,
                    "parent_product_template_id": self.product.product_tmpl_id.id,
                    "quantity": quantity,
                    "product_custom_attribute_values": [],
                    "no_variant_attribute_value_ids": [],
                } for prod, quantity in ((optional_product_1, 0.99), (optional_product_2, 1.99))],
            )
            self.assertRecordValues(request.cart.order_line, [
                {"product_id": self.product.id, "product_uom_qty": 1.0},
                {"product_id": optional_product_1.id, "product_uom_qty": 1.0},
                {"product_id": optional_product_2.id, "product_uom_qty": 1.0},
            ])

    def test_add_to_cart_fractional_combo_qty(self):
        """Check that adding a combo product to the cart with a quantity below one adds it with
        its combo items, all with a quantity of one."""
        combos = self.env["product.combo"].create([{
            "name": f"Combo {suffix}",
            "combo_item_ids": [Command.create({"product_id": self._create_product().id})],
        } for suffix in ("A", "B")])
        combo_product = self._create_product(type="combo", combo_ids=[Command.set(combos.ids)])
        item_a, item_b = combos.combo_item_ids

        with self.mock_request(user=self.user_portal) as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=combo_product.product_tmpl_id.id,
                product_id=combo_product.id,
                quantity=0.5,
                linked_products=[{
                    "product_id": item.product_id.id,
                    "product_template_id": item.product_id.product_tmpl_id.id,
                    "parent_product_template_id": combo_product.product_tmpl_id.id,
                    "combo_item_id": item.id,
                    "quantity": 0.5,
                    "product_custom_attribute_values": [],
                    "no_variant_attribute_value_ids": [],
                } for item in (item_a, item_b)],
            )
            self.assertRecordValues(request.cart.order_line, [
                {"product_id": combo_product.id, "product_uom_qty": 1.0},
                {"product_id": item_a.product_id.id, "product_uom_qty": 1.0},
                {"product_id": item_b.product_id.id, "product_uom_qty": 1.0},
            ])

    def test_unpublished_accessory_product_visibility(self):
        # Check if unpublished product is shown to public user
        accessory_product = self.env["product.product"].create({
            "name": "Access Product",
            "is_published": False,
        })

        self.product.accessory_product_ids = [Command.link(accessory_product.id)]
        cart = self._create_so()
        self.assertEqual(len(cart.with_user(self.public_user).sudo()._cart_accessories()), 0)

    def test_cart_new_fpos_from_geoip(self):
        fpos_be = self.env["account.fiscal.position"].sudo().create({
            "name": "Fiscal Position BE",
            "country_id": self.country_be.id,
            "company_id": self.company.id,
            "auto_apply": True,
        })

        with self.mock_request(country_code="BE") as request:
            self.assertEqual(request.fiscal_position, fpos_be)
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )
            self.assertEqual(
                request.cart.fiscal_position_id,
                fpos_be,
                "Fiscal position should be determined from GEOIP country for public users.",
            )

    def test_cart_update_with_fpos(self):
        # We will test that the mapping of an 10% included tax by a 6% by a fiscal position is taken
        # into account when updating the cart
        pricelist = self._enable_pricelists()
        # Create fiscal position mapping taxes 10% -> 6%
        fpos = self.env["account.fiscal.position"].sudo().create({"name": "test"})
        # Add 10% tax on product
        tax10, tax6 = self.env["account.tax"].sudo().create([
            {
                "name": "Test tax 10",
                "amount": 10,
                "price_include_override": "tax_included",
                "amount_type": "percent",
            },
            {
                "name": "Test tax 6",
                "fiscal_position_ids": fpos,
                "amount": 6,
                "price_include_override": "tax_included",
                "amount_type": "percent",
            },
        ])
        tax6.sudo().original_tax_ids = tax10

        test_product = self.env["product.product"].create({
            "name": "Test Product",
            "list_price": 110,
            "taxes_id": [Command.set([tax10.id])],
        })

        # Add discount of 50% for pricelist
        pricelist.write({
            "item_ids": [
                Command.create({
                    "base": "list_price",
                    "compute_price": "discount",
                    "price_discount": 50,
                })
            ]
        })

        so = self.env["sale.order"].create({
            "partner_id": self.env.user.partner_id.id,
            "order_line": [Command.create({"product_id": test_product.id})],
        })
        sol = so.order_line
        self.assertEqual(round(sol.price_total), 55.0, "110$ with 50% discount 10% included tax")
        self.assertEqual(round(sol.price_tax), 5.0, "110$ with 50% discount 10% included tax")

        so.fiscal_position_id = fpos
        so._recompute_taxes()
        so._cart_update_line_quantity(line_id=sol.id, quantity=2)
        self.assertEqual(
            round(sol.price_total),
            106,
            "2 units @ 100$ with 50% discount + 6% tax (mapped from fp 10% -> 6%)",
        )

    def test_cart_update_with_fpos_no_variant_product(self):
        # We will test that the mapping of an 10% included tax by a 0% by a fiscal position is taken
        # into account when updating the cart for no_variant product
        # Add 10% tax on product
        fpos = self.env["account.fiscal.position"].sudo().create({"name": "test"})
        tax10, tax0 = self.env["account.tax"].sudo().create([
            {
                "name": "Test tax 10",
                "amount": 10,
                "price_include_override": "tax_included",
                "amount_type": "percent",
            },
            {
                "name": "Test tax 0",
                "fiscal_position_ids": fpos,
                "amount": 0,
                "price_include_override": "tax_included",
                "amount_type": "percent",
            },
        ])
        tax0.sudo().original_tax_ids = tax10

        # create an attribute with one variant
        product_attribute = self.env["product.attribute"].create({
            "name": "test_attr",
            "display_type": "radio",
            "create_variant": "no_variant",
            "value_ids": [Command.create({"name": "pa_value", "sequence": 1})],
        })

        product_template = self.env["product.template"].create({
            "name": "prod_no_variant",
            "list_price": 110,
            "taxes_id": [Command.set([tax10.id])],
            "is_published": True,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": product_attribute.id,
                    "value_ids": [Command.set(product_attribute.value_ids.ids)],
                })
            ],
        })
        product = product_template.product_variant_id

        # create a so for user using the fiscal position
        so = self.env["sale.order"].create({
            "partner_id": self.env.user.partner_id.id,
            "order_line": [Command.create({"product_id": product.id})],
        })
        sol = so.order_line
        self.assertEqual(round(sol.price_total), 110.0, "110$ with 10% included tax")

        so.fiscal_position_id = fpos
        so._recompute_taxes()
        so._cart_update_line_quantity(line_id=sol.id, quantity=2)
        self.assertEqual(
            round(sol.price_total), 200, "200$ with public price+ 0% tax (mapped from fp 10% -> 0%)"
        )

    def test_cart_lines_aggregation(self):
        # Adding a product with the same no_variant attributes combination twice should create only
        # one SOLine
        product_no_variants = self.env["product.template"].create({
            "name": "No variants product (TEST)",
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": self.no_variant_attribute.id,
                    "value_ids": [Command.set(self.no_variant_attribute.value_ids.ids)],
                })
            ],
        })
        no_variant_ptavs = product_no_variants.attribute_line_ids.product_template_value_ids
        no_variant_ptav = no_variant_ptavs[0]
        cart = self._create_so(order_line=[])
        add_one = partial(
            cart._cart_add, product_id=product_no_variants.product_variant_id.id, quantity=1
        )
        self.assertEqual(len(cart.order_line), 0)

        add_one(no_variant_attribute_value_ids=no_variant_ptav.ids)
        self.assertEqual(len(cart.order_line), 1)

        add_one(no_variant_attribute_value_ids=no_variant_ptav.ids)
        self.assertEqual(len(cart.order_line), 1)
        self.assertEqual(cart.order_line.product_uom_qty, 2)

        # Providing `no_variant_attribute_value_ids` should be optional if there's only 1 value...
        product_no_variants.attribute_line_ids.value_ids = self.no_variant_attribute.value_ids[0]
        add_one(no_variant_attribute_value_ids=[])
        self.assertEqual(len(cart.order_line), 1)
        self.assertEqual(cart.order_line.product_uom_qty, 3)

        # ...except if it's a multi-checkbox attribute, making the value optional
        self.no_variant_attribute.display_type = "multi"
        add_one(no_variant_attribute_value_ids=[])
        self.assertEqual(len(cart.order_line), 2)
        self.assertEqual(cart.order_line.mapped("product_uom_qty"), [3, 1])

        add_one(no_variant_attribute_value_ids=no_variant_ptav.ids)
        self.assertEqual(len(cart.order_line), 2)
        self.assertEqual(cart.order_line.mapped("product_uom_qty"), [4, 1])

    def test_cart_minimum_quantity(self):
        self.product.minimum_quantity = 5
        cart = self._create_so(order_line=[])

        cart._cart_add(product_id=self.product.id, quantity=1)
        self.assertEqual(cart.order_line.product_uom_qty, 5)
        self.assertEqual(cart.order_line._get_minimum_line_quantity(), 5)

        cart._cart_update_line_quantity(line_id=cart.order_line.id, quantity=3)
        self.assertEqual(cart.order_line.product_uom_qty, 5)

        cart._cart_update_line_quantity(line_id=cart.order_line.id, quantity=0)
        self.assertFalse(cart.order_line)

    def test_cart_minimum_quantity_multi_uom(self):
        """The minimum quantity is computed across all the lines of the product, in its uom."""
        self._enable_uom()
        self.product.write({"minimum_quantity": 15, "uom_ids": [Command.link(self.uom_dozen.id)]})
        cart = self._create_so(order_line=[])

        cart._cart_add(product_id=self.product.id, quantity=1, uom_id=self.uom_dozen.id)
        self.assertEqual(cart.order_line.product_uom_qty, 2)

        cart._cart_add(product_id=self.product.id, quantity=1, uom_id=self.uom_unit.id)
        unit_line = cart.order_line.filtered(lambda sol: sol.product_uom_id == self.uom_unit)
        self.assertEqual(unit_line.product_uom_qty, 1)

    def test_checkout_blocked_below_minimum_quantity(self):
        self.product.minimum_quantity = 5
        cart = self._create_so(
            order_line=[Command.create({"product_id": self.product.id, "product_uom_qty": 3})]
        )
        self.assertFalse(cart._is_cart_ready_for_checkout())

        cart.order_line.product_uom_qty = 5
        self.assertTrue(cart._is_cart_ready_for_checkout())

    def test_add_to_cart_saves_only_filled_custom_values_on_separate_lines(self):
        """An empty custom value is not saved, and a product with a custom value selected is never
        merged into an existing cart line."""
        self.product.product_tmpl_id.attribute_line_ids = [
            Command.create({
                "attribute_id": self.custom_attribute.id,
                "value_ids": [Command.set(self.custom_attribute.value_ids.ids)],
            })
        ]
        custom_ptav = self.product.product_tmpl_id.attribute_line_ids.product_template_value_ids

        with self.mock_request() as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id.id,
                product_id=self.product.id,
                quantity=1,
                product_custom_attribute_values=[
                    {
                        "custom_product_template_attribute_value_id": custom_ptav.id,
                        "custom_value": "  ",
                    }
                ],
            )
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id.id,
                product_id=self.product.id,
                quantity=1,
                product_custom_attribute_values=[
                    {
                        "custom_product_template_attribute_value_id": custom_ptav.id,
                        "custom_value": "Wood",
                    }
                ],
            )
            cart = request.cart

        self.assertEqual(len(cart.order_line), 2)
        self.assertFalse(cart.order_line[0].product_custom_attribute_value_ids)
        self.assertEqual(cart.order_line[1].product_custom_attribute_value_ids.custom_value, "Wood")

    def test_cart_new_pricelist_from_geoip(self):
        """Check that, when adding a new partner to a website order, the partner's GeoIP
        is factored into the pricelist recomputation.
        """
        self.pricelist = self._enable_pricelists()
        eu_group = self.env.ref("base.europe")
        not_eu_group = self.env["res.country.group"].sudo().create({
            "name": "Not EU",
            "country_ids": self
            .env["res.country"]
            .search([("id", "not in", eu_group.country_ids.ids)])
            .ids,
        })

        _pricelist_eu, pricelist_not_eu = self.env["product.pricelist"].sudo().create([
            {
                "name": "EU",
                "country_group_ids": eu_group.ids,
                "website_id": self.website.id,
                "sequence": 1,
            },
            {
                "name": "Not EU",
                "country_group_ids": not_eu_group.ids,
                "website_id": self.website.id,
                "sequence": 2,
            },
        ])

        with self.mock_request(country_code="US") as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )
            cart = request.cart
            self.assertEqual(cart.pricelist_id, pricelist_not_eu)
            cart.partner_id = self.partner.sudo().create({"name": "New Partner"})
            self.assertEqual(cart.pricelist_id, pricelist_not_eu)

    def test_remove_archived_product_line(self):
        """If an order has a line containing an archived product,
        it is removed when opening the order in the cart.
        """
        # Arrange
        product = self.env["product.product"].create({
            "name": "Product",
            "sale_ok": True,
            "website_published": True,
        })
        with self.mock_request(path="/shop/cart") as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=product.product_tmpl_id, product_id=product.id, quantity=1
            )
            order = request.cart

            # pre-condition: the order contains an active product
            self.assertRecordValues(order.order_line, [{"product_id": product.id}])
            self.assertTrue(product.active)

            # Act: archive the product and open the cart
            product.active = False
            self.WebsiteSaleCartController.cart()

            # Assert: the line has been removed
            self.assertFalse(order.order_line)

    def test_keep_note_line(self):
        """If an order has a line containing a note,
        it is not removed when opening the order in the cart.
        """
        # Arrange
        with self.mock_request(path="/shop/cart") as request:
            order = request.env.website._create_cart()
            order.order_line = [Command.create({"name": "Note", "display_type": "line_note"})]

            # pre-condition: the order contains only a note line
            self.assertRecordValues(order.order_line, [{"display_type": "line_note"}])

            # Act: open the cart
            self.WebsiteSaleCartController.cart()

            # Assert: the line is still there
            self.assertRecordValues(order.order_line, [{"display_type": "line_note"}])

    def test_checkout_no_delivery_method_available(self):
        portal_user = self.user_portal
        # sudo: configuring another (portal) user's address is fixture setup.
        portal_user.sudo().write(self.dummy_partner_address_values)
        self.carrier.country_ids = [Command.set(self.env.ref("base.be").ids)]
        self.product.type = "consu"
        with (
            self.mock_request(user=portal_user, path="/shop/checkout") as request,
            patch(
                "odoo.addons.website_sale.models.sale_order.SaleOrder._get_preferred_delivery_method",
                return_value=self.env["delivery.carrier"],
            ),
        ):
            order = request.env.website._create_cart()
            order.order_line = [
                Command.create({"product_id": self.product.id, "product_uom_qty": 1.0})
            ]
            self.WebsiteSaleController.shop_checkout()

    def test_add_to_cart_company_branch(self):
        """Test that a product/website from a company branch
        can be added to the cart.
        """
        branch_a = self.env["res.company"].sudo().create({
            "name": "Branch A",
            "parent_id": self.env.company.id,
        })
        # sudo: creating a website with a company recomputes res.company.website_id
        # (writes res.company), which the restricted user cannot modify — setup.
        website = self.env["website"].sudo().create({
            "name": "Branch A Website",
            "company_id": branch_a.id,
        })
        self.product.company_id = branch_a
        with self.mock_request(website=website):
            branch_a.invalidate_recordset()
            data = (
                WebsiteSaleComboConfiguratorController().website_sale_combo_configurator_get_data(
                    date=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    product_tmpl_id=self.product.product_tmpl_id.id,
                    quantity=1,
                )
            )
            self.assertEqual(data["quantity"], 1)

    def test_get_cart_after_company_change(self):
        """Finding the customer cart shouldn't crash even if their company changed."""
        internal_user = self._create_new_internal_user()
        internal_user.partner_id.sudo().company_id = self.env.company
        with self.mock_request(user=internal_user):
            # Create a cart for the user
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )

        # Change the user's company (will also update the user's partner)
        other_company = self.env["res.company"].sudo().create({"name": "Other Company"})
        internal_user.sudo().company_ids = [Command.link(other_company.id)]
        internal_user.sudo().company_id = other_company
        self.assertEqual(internal_user.partner_id.company_id, other_company)
        with self.mock_request(user=internal_user) as request:
            # We shouldn't find any abandonned cart if the customer isn't allowed to
            # buy from this website (because their contact belongs to another company)
            self.assertFalse(request.cart)

    def test_update_cart_on_deleted_cart(self):
        """Updating a cart line shouldn't crash if the cart no longer exists, e.g. it was
        deleted while the customer still had it open in another tab."""
        cart_id, line_id = self.cart.id, self.cart.order_line[0].id
        self.cart.unlink()

        with self.mock_request(sale_order_id=cart_id):
            res = self.WebsiteSaleCartController.update_cart(line_id=line_id, quantity=0)

            self.assertEqual(res["cart_quantity"], 0)
            self.assertEqual(res["amount"], 0.0)
            self.assertEqual(res["minor_amount"], 0)
            self.assertIn("warning", res)

    def test_order_history_hides_public_partner_orders(self):
        self.product.is_published = True
        self._create_so(partner_id=self.public_partner.id).action_confirm()
        with self.mock_request() as request:
            order_history = request.env["sale.order"]._get_order_history_data()
        self.assertEqual(order_history, {"is_public_user": True, "order_history": []})

    def test_order_history_lists_own_confirmed_orders(self):
        self.product.is_published = True
        order = self._create_so(partner_id=self.user_portal.partner_id.id)
        order.action_confirm()
        with self.mock_request(user=self.user_portal) as request:
            order_history = request.env["sale.order"]._get_order_history_data()
        history_line_ids = [
            line["id"] for group in order_history["order_history"] for line in group["lines"]
        ]
        self.assertEqual(history_line_ids, order.order_line.ids)

    def test_cart_totals_include_cash_rounding(self):
        cash_rounding = self.env["account.cash.rounding"].sudo().create({"name": "Round to 1.00"})
        product = self._create_product(list_price=10.75, taxes_id=None)
        order = self._create_so(
            order_line=[Command.create({"product_id": product.id})],
            cash_rounding_id=cash_rounding.id,
        )
        self.assertEqual(order._get_cart_totals_data()["amount_cash_rounding"], 0.25)
