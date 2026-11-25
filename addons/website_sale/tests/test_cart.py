# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime
from functools import partial
from unittest.mock import patch

from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.product.tests.common import ProductVariantsCommon
from odoo.addons.website_sale.controllers.cart import Cart
from odoo.addons.website_sale.controllers.combo_configurator import (
    WebsiteSaleComboConfiguratorController,
)
from odoo.addons.website_sale.controllers.main import WebsiteSale
from odoo.addons.website_sale.controllers.payment import PaymentPortal
from odoo.addons.website_sale.models.product_template import ProductTemplate
from odoo.addons.website_sale.tests.common import MockRequest, WebsiteSaleCommon


@tagged('post_install', '-at_install')
class TestWebsiteSaleCart(ProductVariantsCommon, WebsiteSaleCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_portal = cls._create_new_portal_user()
        cls.WebsiteSaleController = WebsiteSale()
        cls.WebsiteSaleCartController = Cart()
        cls.public_user = cls.env.ref('base.public_user')
        cls.product = cls.env['product.product'].create({
            'name': 'Test Product',
            'sale_ok': True,
            'website_published': True,
            'lst_price': 1000.0,
            'standard_price': 800.0,
        })

    def test_add_cart_deleted_product(self):
        # Unlink published product.
        product_template_id = self.product.product_tmpl_id
        product_id = self.product.id
        self.product.unlink()
        website = self.website.with_user(self.public_user)

        with self.assertRaises(UserError), MockRequest(website.env, website=website):
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=product_template_id,
                product_id=product_id,
                quantity=1,
            )

    def test_add_cart_unpublished_product(self):
        # Try to add an unpublished product
        self.product.website_published = False
        # Environment must be public user as admin can add unpublished products to cart
        website = self.website.with_user(self.public_user)

        with self.assertRaises(UserError), MockRequest(website.env, website=website):
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )

        # public but remove sale_ok
        self.product.sale_ok = False
        self.product.website_published = True

        with self.assertRaises(UserError), MockRequest(website.env, website=website):
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )

    def test_add_cart_archived_product(self):
        # Try to add an archived product
        self.product.active = False
        website = self.website.with_user(self.public_user)

        with self.assertRaises(UserError), MockRequest(website.env, website=website):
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
        website_prevent_zero_price = self.env['website'].create({
            'name': 'Prevent zero price sale',
            'prevent_sale': True,
        })
        product_consu = self.env['product.product'].create({
            'name': 'Cannot be zero price',
            'type': 'consu',
            'list_price': 0,
            'website_published': True,
        })
        product_service = self.env['product.product'].create({
            'name': 'Can be zero price',
            'type': 'service',
            'list_price': 0,
            'website_published': True,
        })

        with (
            self.assertRaises(UserError, msg="'consu' product type is not allowed to have a 0 price sale"),
            MockRequest(self.env, website=website_prevent_zero_price)
        ):
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=product_consu.product_tmpl_id,
                product_id=product_consu.id,
                quantity=1,
            )

        with (
            patch.object(ProductTemplate, '_get_product_types_allow_zero_price', lambda pt: ['no']),
            MockRequest(self.env, website=website_prevent_zero_price),
        ):
            # service_tracking 'no' should not raise error
            with MockRequest(self.env, website=website_prevent_zero_price):
                self.WebsiteSaleCartController.add_to_cart(
                    product_template_id=product_service.product_tmpl_id,
                    product_id=product_service.id,
                    quantity=1,
                )

    def test_add_to_cart_zero_price_product_with_no_variant_extra(self):
        """Ensure that a zero-priced product with a no-variant attribute
        extra price can be added to cart.
        """
        self.website.prevent_sale = True
        self.product.list_price = 0
        self.product.product_tmpl_id.attribute_line_ids = [
            Command.create({
                'attribute_id': self.no_variant_attribute.id,
                'value_ids': [Command.set(self.no_variant_attribute.value_ids.ids)],
            })
        ]
        ptav = self.product.product_tmpl_id.attribute_line_ids.product_template_value_ids[0]
        ptav.price_extra = 100
        website = self.website.with_user(self.public_user)

        with MockRequest(website.env, website=website) as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id.id,
                product_id=self.product.id,
                no_variant_attribute_value_ids=ptav.ids,
                quantity=1,
            )

        self.assertEqual(request.cart.order_line.product_no_variant_attribute_value_ids, ptav)

    def test_zero_price_after_pricelist_recompute_blocks_payment(self):
        """
        A cart line whose price becomes 0 after a pricelist recompute (e.g. the customer's country
        resolves a country-group pricelist that prices the product at 0) must not be payable when
        `prevent_sale` is active.
        """
        self.website.write({"prevent_sale": True, "prevent_sale_for": "zero_price"})
        zero_pricelist = self._create_pricelist(item_ids=[Command.create({
            'applied_on': '1_product',
            'product_tmpl_id': self.product.product_tmpl_id.id,
            'compute_price': 'fixed',
            'fixed_price': 0.0,
        })])

        website = self.website.with_user(self.public_user)
        with MockRequest(website.env, website=website) as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )
            order = request.cart
            self.assertEqual(order.order_line.price_unit, self.product.list_price)
            self.assertFalse(order._get_prevented_sale_lines())
            self.assertTrue(order._is_cart_ready())

            # Simulate pricelist change after address submission
            self.WebsiteSaleController._apply_pricelist(zero_pricelist)
            self.assertEqual(order.order_line.price_unit, 0.0)

            self.assertEqual(order._get_prevented_sale_lines(), order.order_line)
            self.assertFalse(order._is_cart_ready())
            with self.assertRaises(ValidationError):
                PaymentPortal().shop_payment_transaction(order.id, order._portal_ensure_token())

            # Reaching a checkout step redirects back to the cart with a warning
            # instead of letting the customer proceed to a payment they cannot
            # complete.
            request.session['sale_order_id'] = order.id
            redirection = self.WebsiteSaleController.shop_checkout()
            self.assertTrue(redirection.location.endswith('/shop/cart'))
            self.assertTrue(order.shop_warning)
            self.assertTrue(order.order_line.shop_warning)

    def test_zero_priced_delivery_line_does_not_block_payment(self):
        """A free (0-priced) delivery line must not be treated as a forbidden zero-priced product
        when `prevent_sale` is active."""
        self.website.write({"prevent_sale": True, "prevent_sale_for": "zero_price"})
        with MockRequest(self.env, website=self.website):
            order = self._create_so()
            order.set_delivery_line(self.free_delivery, 0.0)
            delivery_line = order.order_line.filtered('is_delivery')
            self.assertTrue(delivery_line)
            self.assertEqual(delivery_line.price_unit, 0.0)

            # The free delivery line must not be flagged as a zero-priced product.
            self.assertFalse(order._get_prevented_sale_lines())
            self.assertTrue(order._is_cart_ready())

    def test_update_cart_before_payment(self):
        website = self.website.with_user(self.public_user)
        with MockRequest(website.env, website=website) as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )
            sale_order = request.cart
            sale_order.access_token = 'test_token'
            old_amount = sale_order.amount_total
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )
            # Try processing payment with the old amount
            with self.assertRaises(UserError):
                PaymentPortal().shop_payment_transaction(
                    sale_order.id,
                    sale_order.access_token,
                    amount=old_amount
                )

    def test_check_order_delivery_before_payment(self):
        website = self.website.with_user(self.public_user)
        with MockRequest(website.env, website=website):
            sale_order = self.env['sale.order'].create({
                'partner_id': self.public_user.id,
                'order_line': [Command.create({'product_id': self.product.id})],
                'access_token': 'test_token',
            })
            # Try processing payment with a storable product and no carrier_id
            with self.assertRaises(ValidationError):
                PaymentPortal().shop_payment_transaction(sale_order.id, sale_order.access_token)

    def test_update_cart_zero_qty(self):
        # Try to remove a product that has already been removed
        portal_user = self.user_portal
        website = self.website.with_user(portal_user)

        SaleOrderLine = self.env['sale.order.line']

        with MockRequest(website.env, website=website) as request:
            # add the product to the cart
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )
            sale_order = request.cart
            self.assertEqual(sale_order.amount_untaxed, 1000.0)

            # remove the product from the cart
            self.WebsiteSaleCartController.update_cart(
                line_id=sale_order.order_line.id,
                quantity=0,
            )
            self.assertEqual(sale_order.amount_total, 0.0)
            self.assertEqual(sale_order.order_line, SaleOrderLine)

            # removing the product again doesn't add a line with zero quantity
            self.WebsiteSaleCartController.update_cart(
                line_id=sale_order.order_line.id,
                quantity=0,
            )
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
        website = self.website.with_user(self.user_portal)

        with MockRequest(website.env, website=website) as request:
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
        website = self.website.with_user(self.user_portal)

        with MockRequest(website.env, website=website) as request:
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
        accessory_product = self.env['product.product'].create({
            'name': 'Access Product',
            'is_published': False,
        })

        self.product.accessory_product_ids = [Command.link(accessory_product.id)]
        self.empty_cart._cart_add(product_id=self.product.id)
        self.assertEqual(len(self.empty_cart.with_user(self.public_user)._cart_accessories()), 0)

    def test_cart_new_fpos_from_geoip(self):
        fpos_be = self.env["account.fiscal.position"].create({
            'name': 'Fiscal Position BE',
            'country_id': self.country_be.id,
            'company_id': self.company.id,
            'auto_apply': True,
        })

        website = self.website.with_user(self.public_user)
        with MockRequest(website.env, website=website, country_code='BE') as request:
            self.assertEqual(request.fiscal_position, fpos_be)
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )
            self.assertEqual(
                request.cart.fiscal_position_id, fpos_be,
                "Fiscal position should be determined from GEOIP country for public users."
            )

    def test_cart_update_with_fpos(self):
        # We will test that the mapping of an 10% included tax by a 6% by a fiscal position is taken
        # into account when updating the cart
        self._enable_pricelists()
        pricelist = self.pricelist
        # Create fiscal position mapping taxes 10% -> 6%
        fpos = self.env['account.fiscal.position'].create({
            'name': 'test',
        })
        # Add 10% tax on product
        tax10, tax6 = self.env['account.tax'].create([
            {
                'name': "Test tax 10",
                'amount': 10,
                'price_include_override': 'tax_included',
                'amount_type': 'percent'
            }, {
                'name': "Test tax 6",
                'fiscal_position_ids': fpos,
                'amount': 6,
                'price_include_override': 'tax_included',
                'amount_type': 'percent'
            },
        ])
        tax6.original_tax_ids = tax10

        test_product = self.env['product.product'].create({
            'name': 'Test Product',
            'list_price': 110,
            'taxes_id': [Command.set([tax10.id])],
        })

        # Add discount of 50% for pricelist
        pricelist.write({
            'item_ids': [
                Command.create({
                    'base': "list_price",
                    'compute_price': "percentage",
                    'percent_price': 50,
                }),
            ],
        })

        so = self.env['sale.order'].create({
            'partner_id': self.env.user.partner_id.id,
            'order_line': [
                Command.create({
                    'product_id': test_product.id,
                })
            ]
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
            "2 units @ 100$ with 50% discount + 6% tax (mapped from fp 10% -> 6%)"
        )

    def test_cart_update_with_fpos_no_variant_product(self):
        # We will test that the mapping of an 10% included tax by a 0% by a fiscal position is taken
        # into account when updating the cart for no_variant product
        # Add 10% tax on product
        fpos = self.env['account.fiscal.position'].create({
            'name': 'test',
        })
        tax10, tax0 = self.env['account.tax'].create([
            {
                'name': "Test tax 10",
                'amount': 10,
                'price_include_override': 'tax_included',
                'amount_type': 'percent'
            }, {
                'name': "Test tax 0",
                'fiscal_position_ids': fpos,
                'amount': 0,
                'price_include_override': 'tax_included',
                'amount_type': 'percent'
            },
        ])
        tax0.original_tax_ids = tax10

        # create an attribute with one variant
        product_attribute = self.env['product.attribute'].create({
            'name': 'test_attr',
            'display_type': 'radio',
            'create_variant': 'no_variant',
            'value_ids': [
                Command.create({
                    'name': 'pa_value',
                    'sequence': 1,
                }),
            ],
        })

        product_template = self.env['product.template'].create({
            'name': 'prod_no_variant',
            'list_price': 110,
            'taxes_id': [Command.set([tax10.id])],
            'is_published': True,
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': product_attribute.id,
                    'value_ids': [Command.set(product_attribute.value_ids.ids)],
                }),
            ],
        })
        product = product_template.product_variant_id

        # create a so for user using the fiscal position
        so = self.env['sale.order'].create({
            'partner_id': self.env.user.partner_id.id,
            'order_line': [
                Command.create({
                    'product_id': product.id,
                })
            ]
        })
        sol = so.order_line
        self.assertEqual(round(sol.price_total), 110.0, "110$ with 10% included tax")

        so.fiscal_position_id = fpos
        so._recompute_taxes()
        so._cart_update_line_quantity(line_id=sol.id, quantity=2)
        self.assertEqual(
            round(sol.price_total),
            200,
            "200$ with public price+ 0% tax (mapped from fp 10% -> 0%)"
        )

    def test_cart_lines_aggregation(self):
        # Adding a product with the same no_variant attributes combination twice should create only
        # one SOLine
        product_no_variants = self.env['product.template'].create({
            'name': 'No variants product (TEST)',
            'attribute_line_ids': [Command.create({
                'attribute_id': self.no_variant_attribute.id,
                'value_ids': [Command.set(self.no_variant_attribute.value_ids.ids)],
            })],
        })
        no_variant_ptavs = product_no_variants.attribute_line_ids.product_template_value_ids
        no_variant_ptav = no_variant_ptavs[0]
        add_one = partial(
            self.empty_cart._cart_add,
            product_id=product_no_variants.product_variant_id.id,
            quantity=1,
        )
        self.assertEqual(len(self.empty_cart.order_line), 0)

        add_one(no_variant_attribute_value_ids=no_variant_ptav.ids)
        self.assertEqual(len(self.empty_cart.order_line), 1)

        add_one(no_variant_attribute_value_ids=no_variant_ptav.ids)
        self.assertEqual(len(self.empty_cart.order_line), 1)
        self.assertEqual(self.empty_cart.order_line.product_uom_qty, 2)

        # Providing `no_variant_attribute_value_ids` should be optional if there's only 1 value...
        product_no_variants.attribute_line_ids.value_ids = self.no_variant_attribute.value_ids[0]
        add_one(no_variant_attribute_value_ids=[])
        self.assertEqual(len(self.empty_cart.order_line), 1)
        self.assertEqual(self.empty_cart.order_line.product_uom_qty, 3)

        # ...except if it's a multi-checkbox attribute, making the value optional
        self.no_variant_attribute.display_type = 'multi'
        add_one(no_variant_attribute_value_ids=[])
        self.assertEqual(len(self.empty_cart.order_line), 2)
        self.assertEqual(self.empty_cart.order_line.mapped('product_uom_qty'), [3, 1])

        add_one(no_variant_attribute_value_ids=no_variant_ptav.ids)
        self.assertEqual(len(self.empty_cart.order_line), 2)
        self.assertEqual(self.empty_cart.order_line.mapped('product_uom_qty'), [4, 1])

    def test_cart_new_pricelist_from_geoip(self):
        """Check that, when adding a new partner to a website order, the partner's GeoIP
        is factored into the pricelist recomputation.
        """
        self._enable_pricelists()
        eu_group = self.env.ref('base.europe')
        not_eu_group = self.env['res.country.group'].create({
            'name': "Not EU",
            'country_ids': self.env['res.country'].search([
                ('id', 'not in', eu_group.country_ids.ids),
            ]).ids,
        })

        _pricelist_eu, pricelist_not_eu = self.env['product.pricelist'].create([{
            'name': "EU",
            'country_group_ids': eu_group.ids,
            'website_id': self.website.id,
            'sequence': 1,
        }, {
            'name': "Not EU",
            'country_group_ids': not_eu_group.ids,
            'website_id': self.website.id,
            'sequence': 2,
        }])

        website = self.website.with_user(self.public_user)
        with MockRequest(website.env, website=website, country_code='US') as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )
            cart = request.cart
            self.assertEqual(cart.pricelist_id, pricelist_not_eu)
            cart.partner_id = self.partner.create({'name': "New Partner"})
            self.assertEqual(cart.pricelist_id, pricelist_not_eu)

    def test_remove_archived_product_line(self):
        """If an order has a line containing an archived product,
        it is removed when opening the order in the cart.
        """
        # Arrange
        user = self.public_user
        website = self.website.with_user(user)
        product = self.env['product.product'].create({
            'name': 'Product',
            'sale_ok': True,
            'website_published': True,
        })
        with MockRequest(self.env(user=user), website=website) as request:
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=product.product_tmpl_id,
                product_id=product.id,
                quantity=1,
            )
            order = request.cart

            # pre-condition: the order contains an active product
            self.assertRecordValues(order.order_line, [{
                "product_id": product.id,
            }])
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
        user = self.public_user
        website = self.website.with_user(user)
        with MockRequest(self.env(user=user), website=website) as request:
            order = request.website._create_cart()
            order.order_line = [
                Command.create({
                    "name": "Note",
                    "display_type": "line_note",
                })
            ]

            # pre-condition: the order contains only a note line
            self.assertRecordValues(order.order_line, [{
                "display_type": "line_note",
            }])

            # Act: open the cart
            self.WebsiteSaleCartController.cart()

            # Assert: the line is still there
            self.assertRecordValues(order.order_line, [{
                "display_type": "line_note",
            }])

    def test_checkout_no_delivery_method_available(self):
        portal_user = self.user_portal
        website = self.website.with_user(portal_user)
        portal_user.write(self.dummy_partner_address_values)
        self.carrier.country_ids = [Command.set((2,))]
        self.product.type = 'consu'
        with (
            MockRequest(website.env, website=website) as request,
            patch(
                'odoo.addons.website_sale.models.sale_order.SaleOrder._get_preferred_delivery_method',
                return_value=self.env['delivery.carrier'],
            )
        ):
            order = request.website._create_cart()
            order.order_line = [
                Command.create({
                    'product_id': self.product.id,
                    'product_uom_qty': 1.0,
                })
            ]
            self.WebsiteSaleController.shop_checkout()

    def test_add_to_cart_company_branch(self):
        """Test that a product/website from a company branch
        can be added to the cart.
        """
        branch_a = self.env["res.company"].create(
            {
                "name": "Branch A",
                "parent_id": self.env.company.id,
            }
        )
        website = self.env["website"].create(
            {
                "name": "Branch A Website",
                "company_id": branch_a.id,
            }
        )
        self.product.company_id = branch_a
        with MockRequest(
            self.product.with_user(website.user_id).env,
            website=website.with_user(website.user_id),
        ):
            branch_a.invalidate_recordset()
            data = WebsiteSaleComboConfiguratorController().website_sale_combo_configurator_get_data(
                date=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                product_tmpl_id=self.product.product_tmpl_id.id,
                quantity=1,
            )
            self.assertEqual(data["quantity"], 1)

    def test_get_cart_after_company_change(self):
        """Finding the customer cart shouldn't crash even if their company changed."""
        internal_user = self.env.ref('base.user_admin')
        website = self.website.with_user(internal_user)
        with MockRequest(website.env, website=website):
            # Create a cart for the user
            self.WebsiteSaleCartController.add_to_cart(
                product_template_id=self.product.product_tmpl_id,
                product_id=self.product.id,
                quantity=1,
            )

        # Change the user's company (will also update the user's partner)
        other_company = self.env['res.company'].create({'name': "Other Company"})
        internal_user.company_ids = [Command.link(other_company.id)]
        internal_user.company_id = other_company
        with MockRequest(website.env, website=website) as request:
            # We shouldn't find any abandonned cart if the customer isn't allowed to
            # buy from this website (because their contact belongs to another company)
            self.assertFalse(request.cart)

    def test_shop_payment_validate_does_not_confirm_empty_order(self):
        """Test that an order with no order lines is not confirmed by shop_payment_validate."""
        website = self.env.ref("website.default_website")
        order = self.env["sale.order"].create(
            {
                "partner_id": self.env.ref("base.public_partner").id,
                "website_id": website.id,
            }
        )
        with MockRequest(self.env, website=website) as request:
            request.session["sale_order_id"] = order.id
            request.session["sale_last_order_id"] = order.id
            try:
                WebsiteSale().shop_payment_validate()
            except ValidationError:
                pass

        self.assertNotEqual(
            order.state,
            "sale",
            "An empty cart should never be confirmed as a sale order.",
        )

    def test_prepare_order_history_public_user(self):
        """The public partner is shared by every anonymous visitor: its confirmed orders must
        not be offered for reorder, and its order history must not be searched at all."""
        self.product.is_published = True
        self._create_so(partner_id=self.public_partner.id).action_confirm()
        website = self.website.with_user(self.public_user)
        with MockRequest(website.env, website=website):
            order_history = self.WebsiteSaleCartController._prepare_order_history()
        self.assertEqual(order_history, {'order_history': []})

    def test_prepare_order_history_portal_user(self):
        self.product.is_published = True
        partner = self.user_portal.partner_id
        order = self._create_so(partner_id=partner.id)
        order.action_confirm()
        website = self.website.with_user(self.user_portal)
        with MockRequest(website.env, website=website):
            order_history = self.WebsiteSaleCartController._prepare_order_history()
        history_lines = self.env['sale.order.line'].concat(
            *(group['lines'] for group in order_history['order_history']),
        )
        self.assertEqual(history_lines, order.order_line)
<<<<<<< 2d160290ea3241804212fc5ee5982373dfeebc85:addons/website_sale/tests/test_cart.py
||||||| d36b9405fe5d2ede753c6d7eceb778ecef20f67b:addons/website_sale/tests/test_website_sale_cart.py

    def test_google_analytics_items_consistent_across_events(self):
        """`view_item`, `add_to_cart` and `purchase` must send the same `item_id` and
        `item_name` for a variant, otherwise GA4 reports split one product into several rows."""
        variant = self.product_sofa_red
        variant.default_code = 'SOFA-RED'
        variant.product_tmpl_id.website_published = True
        self.website.google_analytics_key = 'G-TEST'

        website = self.website.with_user(self.public_user)
        with MockRequest(website.env, website=website) as request:
            view_item = WebsiteSaleVariantController().get_combination_info_website(
                product_template_id=variant.product_tmpl_id.id,
                product_id=variant.id,
                combination=variant.product_template_attribute_value_ids.ids,
                add_qty=1,
            )['product_tracking_info']
            add_to_cart = self.WebsiteSaleCartController.add_to_cart(
                product_template_id=variant.product_tmpl_id.id,
                product_id=variant.id,
            )['tracking_info'][0]
            purchase = self.WebsiteSaleController._prepare_shop_payment_confirmation_values(
                request.cart,
            )['order_tracking_info']['items'][0]

        for event in (view_item, add_to_cart, purchase):
            self.assertEqual(event['item_id'], 'SOFA-RED')
            self.assertEqual(
                event['item_name'], 'Sofa (red)',
                "The variant attributes must be in the name",
            )
=======

    def test_google_analytics_items_consistent_across_events(self):
        """`view_item`, `add_to_cart` and `purchase` must send the same `item_id` and
        `item_name` for a variant, otherwise GA4 reports split one product into several rows."""
        variant = self.product_sofa_red
        variant.default_code = 'SOFA-RED'
        variant.product_tmpl_id.website_published = True
        self.website.google_analytics_key = 'G-TEST'

        website = self.website.with_user(self.public_user)
        with MockRequest(website.env, website=website) as request:
            view_item = WebsiteSaleVariantController().get_combination_info_website(
                product_template_id=variant.product_tmpl_id.id,
                product_id=variant.id,
                combination=variant.product_template_attribute_value_ids.ids,
                add_qty=1,
            )['product_tracking_info']
            add_to_cart = self.WebsiteSaleCartController.add_to_cart(
                product_template_id=variant.product_tmpl_id.id,
                product_id=variant.id,
            )['tracking_info'][0]
            # Lines without a product (notes, sections) must not break the `purchase` event.
            request.cart.order_line = [
                Command.create({'display_type': 'line_note', 'name': "Gift wrap"}),
            ]
            purchase_items = self.WebsiteSaleController._prepare_shop_payment_confirmation_values(
                request.cart,
            )['order_tracking_info']['items']

        self.assertEqual(len(purchase_items), 1, "The note must not be sent as an item")
        purchase = purchase_items[0]
        for event in (view_item, add_to_cart, purchase):
            self.assertEqual(event['item_id'], 'SOFA-RED')
            self.assertEqual(
                event['item_name'], 'Sofa (red)',
                "The variant attributes must be in the name",
            )
>>>>>>> e1f733bcaa0a5c4ad981a706eed36cb8828be52a:addons/website_sale/tests/test_website_sale_cart.py
