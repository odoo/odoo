# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime
from functools import partial
from unittest.mock import patch

from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.base.tests.common import BaseUsersCommon
from odoo.addons.product.tests.common import ProductAttributesCommon
from odoo.addons.website.tools import MockRequest
from odoo.addons.website_sale.controllers.combo_configurator import (
    WebsiteSaleComboConfiguratorController,
)
from odoo.addons.website_sale.controllers.main import WebsiteSale
from odoo.addons.website_sale.controllers.payment import PaymentPortal
from odoo.addons.website_sale.models.product_template import ProductTemplate
from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged('post_install', '-at_install')
class TestWebsiteSaleCart(BaseUsersCommon, ProductAttributesCommon, WebsiteSaleCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.WebsiteSaleController = WebsiteSale()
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
        product_id = self.product.id
        self.product.unlink()

        with self.assertRaises(UserError):
            with MockRequest(self.product.with_user(self.public_user).env, website=self.website.with_user(self.public_user)):
                self.WebsiteSaleController.cart_update_json(product_id=product_id, add_qty=1)

    def test_add_cart_unpublished_product(self):
        # Try to add an unpublished product
        self.product.website_published = False

        with self.assertRaises(UserError):
            with MockRequest(self.product.with_user(self.public_user).env, website=self.website.with_user(self.public_user)):
                self.WebsiteSaleController.cart_update_json(product_id=self.product.id, add_qty=1)

        # public but remove sale_ok
        self.product.sale_ok = False
        self.product.website_published = True

        with self.assertRaises(UserError):
            with MockRequest(self.product.with_user(self.public_user).env, website=self.website.with_user(self.public_user)):
                self.WebsiteSaleController.cart_update_json(product_id=self.product.id, add_qty=1)

    def test_add_cart_archived_product(self):
        # Try to add an archived product
        self.product.active = False

        with self.assertRaises(UserError):
            with MockRequest(self.product.with_user(self.public_user).env, website=self.website.with_user(self.public_user)):
                self.WebsiteSaleController.cart_update_json(product_id=self.product.id, add_qty=1)

    def test_zero_price_product_rule(self):
        """
        With the `prevent_zero_price_sale` that we have on website, we can't add free products
        to our cart.
        There is an exception for certain product types specified by the
        `_get_product_types_allow_zero_price` method, so this test ensures that it works
        by mocking that function to return the "service" product type.
        """
        website_prevent_zero_price = self.env['website'].create({
            'name': 'Prevent zero price sale',
            'prevent_zero_price_sale': True,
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

        with self.assertRaises(UserError, msg="'consu' product type is not allowed to have a 0 price sale"):
            with MockRequest(self.env, website=website_prevent_zero_price):
                self.WebsiteSaleController.cart_update_json(product_id=product_consu.id, add_qty=1)

        with patch.object(ProductTemplate, '_get_product_types_allow_zero_price', lambda pt: ['no']):
            # service_tracking 'no' should not raise error
            with MockRequest(self.env, website=website_prevent_zero_price):
                self.WebsiteSaleController.cart_update_json(product_id=product_service.id, add_qty=1)

    def test_zero_price_after_pricelist_recompute_blocks_payment(self):
        """A cart line whose price becomes 0 after a pricelist recompute (e.g.
        the customer's country resolves a country-group pricelist that prices the
        product at 0) must not be payable when `prevent_zero_price_sale` is set.
        """
        self.website.prevent_zero_price_sale = True
        zero_pricelist = self._create_pricelist(item_ids=[Command.create({
            'applied_on': '1_product',
            'product_tmpl_id': self.product.product_tmpl_id.id,
            'compute_price': 'fixed',
            'fixed_price': 0.0,
        })])

        website = self.website.with_user(self.public_user)
        with MockRequest(website.env, website=website) as request:
            order = self._create_so(access_token='test_token')
            self.assertEqual(order.order_line.price_unit, self.product.list_price)
            self.assertFalse(order._get_zero_priced_lines())
            self.assertTrue(order._is_cart_ready())

            order._cart_update_pricelist(pricelist_id=zero_pricelist.id)
            self.assertEqual(order.order_line.price_unit, 0.0)

            self.assertEqual(order._get_zero_priced_lines(), order.order_line)
            self.assertFalse(order._is_cart_ready())
            with self.assertRaises(ValidationError):
                PaymentPortal().shop_payment_transaction(order.id, order.access_token)

            # Reaching a checkout step redirects back to the cart with a warning
            # instead of letting the customer proceed to a payment they cannot
            # complete.
            request.session['sale_order_id'] = order.id
            redirection = self.WebsiteSaleController.shop_checkout()
            self.assertTrue(redirection.location.endswith('/shop/cart'))
            self.assertTrue(order.shop_warning)
            self.assertTrue(order.order_line.shop_warning)

    def test_zero_priced_delivery_line_does_not_block_payment(self):
        """A free (0-priced) delivery line must not be treated as a forbidden
        zero-priced product when `prevent_zero_price_sale` is set.
        """
        self.website.prevent_zero_price_sale = True
        with MockRequest(self.env, website=self.website):
            order = self._create_so()
            order.set_delivery_line(self.free_delivery, 0.0)
            delivery_line = order.order_line.filtered('is_delivery')
            self.assertTrue(delivery_line)
            self.assertEqual(delivery_line.price_unit, 0.0)

            # The free delivery line must not be flagged as a zero-priced product.
            self.assertFalse(order._get_zero_priced_lines())
            self.assertTrue(order._is_cart_ready())

    def test_update_cart_before_payment(self):
        website = self.website.with_user(self.public_user)
        with MockRequest(self.product.with_user(self.public_user).env, website=website):
            self.WebsiteSaleController.cart_update_json(product_id=self.product.id, add_qty=1)
            sale_order = website.sale_get_order()
            sale_order.access_token = 'test_token'
            old_amount = sale_order.amount_total
            self.WebsiteSaleController.cart_update_json(product_id=self.product.id, add_qty=1)
            # Try processing payment with the old amount
            with self.assertRaises(UserError):
                PaymentPortal().shop_payment_transaction(sale_order.id, sale_order.access_token, amount=old_amount)

    def test_check_order_delivery_before_payment(self):
        website = self.website.with_user(self.public_user)
        with MockRequest(self.product.with_user(self.public_user).env, website=website):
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

        with MockRequest(self.product.with_user(portal_user).env, website=website):
            # add the product to the cart
            self.WebsiteSaleController.cart_update_json(product_id=self.product.id, add_qty=1)
            sale_order = website.sale_get_order()
            self.assertEqual(sale_order.amount_untaxed, 1000.0)

            # remove the product from the cart
            self.WebsiteSaleController.cart_update_json(product_id=self.product.id, line_id=sale_order.order_line.id, set_qty=0)
            self.assertEqual(sale_order.amount_total, 0.0)
            self.assertEqual(sale_order.order_line, SaleOrderLine)

            # removing the product again doesn't add a line with zero quantity
            self.WebsiteSaleController.cart_update_json(product_id=self.product.id, set_qty=0)
            self.assertEqual(sale_order.order_line, SaleOrderLine)

            self.WebsiteSaleController.cart_update_json(product_id=self.product.id, add_qty=0)
            self.assertEqual(sale_order.order_line, SaleOrderLine)

    def test_cart_update_quantity_limit(self):
        """Quantities are capped so that the order total fits in 15 significant digits."""
        website = self.website.with_user(self.user_portal)
        product2 = self.env['product.product'].create({
            'name': 'Cheap Product',
            'sale_ok': True,
            'website_published': True,
            'lst_price': 0.5,
        })
        with MockRequest(self.product.with_user(self.user_portal).env, website=website):
            values = self.WebsiteSaleController.cart_update_json(
                product_id=self.product.id, add_qty=10 ** 20,
            )
            order = website.sale_get_order()
            max_total = 10 ** (15 - order.currency_id.decimal_places)
            line = order.order_line
            self.assertEqual(values['quantity'], line.product_uom_qty)
            self.assertLess(line.product_uom_qty, 10 ** 20)
            self.assertLess(order.amount_total, max_total)
            self.assertGreater(order.amount_total, max_total * 0.99)
            self.assertTrue(values['notification_info']['warning'])

            # Adding more doesn't go over the limit.
            capped_qty = line.product_uom_qty
            values = self.WebsiteSaleController.cart_update_json(
                product_id=self.product.id, line_id=line.id, add_qty=1,
            )
            self.assertEqual(line.product_uom_qty, capped_qty)
            self.assertTrue(values['notification_info']['warning'])

            # Other lines take the remaining room, and a value too big for a float
            # doesn't crash.
            values = self.WebsiteSaleController.cart_update_json(
                product_id=product2.id, add_qty=10 ** 400,
            )
            self.assertLess(order.amount_total, max_total)
            self.assertTrue(values['notification_info']['warning'])

            # Normal quantities are untouched.
            values = self.WebsiteSaleController.cart_update_json(
                product_id=self.product.id, line_id=line.id, set_qty=3,
            )
            self.assertEqual(line.product_uom_qty, 3)
            self.assertFalse(values['notification_info']['warning'])

    def test_unpublished_accessory_product_visibility(self):
        # Check if unpublished product is shown to public user
        accessory_product = self.env['product.product'].create({
            'name': 'Access Product',
            'is_published': False,
        })

        self.product.accessory_product_ids = [Command.link(accessory_product.id)]

        website = self.website.with_user(self.public_user)
        with MockRequest(self.product.with_user(self.public_user).env, website=self.website.with_user(self.public_user)):
            self.WebsiteSaleController.cart_update_json(product_id=self.product.id, add_qty=1)
            sale_order = website.sale_get_order()
            self.assertEqual(len(sale_order._cart_accessories()), 0)

    def test_cart_new_fpos_from_geoip(self):
        fpos_be = self.env["account.fiscal.position"].create({
            'name': 'Fiscal Position BE',
            'country_id': self.country_be.id,
            'company_id': self.company.id,
            'auto_apply': True,
        })

        website = self.website.with_user(self.public_user)
        with MockRequest(website.env, website=website, country_code='BE'):
            self.WebsiteSaleController.cart_update_json(product_id=self.product.id, add_qty=1)
            sale_order = website.sale_get_order()
            self.assertEqual(
                sale_order.fiscal_position_id, fpos_be,
                "Fiscal position should be determined from GEOIP country for public users."
            )

    def test_cart_update_with_fpos(self):
        # We will test that the mapping of an 10% included tax by a 6% by a fiscal position is taken into account when updating the cart
        pricelist = self.pricelist
        # Add 10% tax on product
        tax10, tax6 = self.env['account.tax'].create([
            {'name': "Test tax 10", 'amount': 10, 'price_include_override': 'tax_included', 'amount_type': 'percent'},
            {'name': "Test tax 6", 'amount': 6, 'price_include_override': 'tax_included', 'amount_type': 'percent'},
        ])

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

        # Create fiscal position mapping taxes 10% -> 6%
        fpos = self.env['account.fiscal.position'].create({
            'name': 'test',
            'tax_ids': [
                Command.create({
                    'tax_src_id': tax10.id,
                    'tax_dest_id': tax6.id,
                })
            ]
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
        so._cart_update(product_id=test_product.id, line_id=sol.id, set_qty=2)
        self.assertEqual(round(sol.price_total), 106, "2 units @ 100$ with 50% discount + 6% tax (mapped from fp 10% -> 6%)")

    def test_cart_update_with_fpos_no_variant_product(self):
        # We will test that the mapping of an 10% included tax by a 0% by a fiscal position is taken into account when updating the cart for no_variant product
        # Add 10% tax on product
        tax10, tax0 = self.env['account.tax'].create([
            {'name': "Test tax 10", 'amount': 10, 'price_include_override': 'tax_included', 'amount_type': 'percent'},
            {'name': "Test tax 0", 'amount': 0, 'price_include_override': 'tax_included', 'amount_type': 'percent'},
        ])

        # Create fiscal position mapping taxes 10% -> 0%
        fpos = self.env['account.fiscal.position'].create({
            'name': 'test',
            'tax_ids': [
                Command.create({
                    'tax_src_id': tax10.id,
                    'tax_dest_id': tax0.id,
                }),
            ],
        })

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
        so._cart_update(product_id=product.id, line_id=sol.id, set_qty=2)
        self.assertEqual(round(sol.price_total), 200, "200$ with public price+ 0% tax (mapped from fp 10% -> 0%)")

    def test_cart_lines_aggregation(self):
        # Adding a product with the same no_variant attributes combination twice should create only
        # one SOLine
        product_no_variants = self.env['product.template'].create({
            'name': 'No variants product (TEST)',
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': self.no_variant_attribute.id,
                    'value_ids': [Command.set(self.no_variant_attribute.value_ids.ids)],
                })
            ]
        })
        no_variant_ptavs = product_no_variants.attribute_line_ids.product_template_value_ids
        no_variant_ptav = no_variant_ptavs[0]
        add_one = partial(
            self.empty_cart._cart_update,
            product_id=product_no_variants.product_variant_id.id,
            add_qty=1,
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
        with (
            MockRequest(website.env, website=website, country_code='US'),
            patch.object(website.__class__, '_get_geoip_country_code', return_value='US'),
        ):
            self.WebsiteSaleController.cart_update_json(product_id=self.product.id, add_qty=1)
            cart = website.sale_get_order()
            self.assertEqual(cart.pricelist_id, pricelist_not_eu)
            cart.partner_id = self.env['res.partner'].create({
                'name': "New Partner",
            })
            self.assertEqual(cart.pricelist_id, pricelist_not_eu)

    def test_remove_archived_product_line(self):
        """If an order has a line containing an archived product,
        it is removed when opening the order in the cart."""
        # Arrange
        user = self.public_user
        website = self.website.with_user(user)
        product = self.env['product.product'].create({
            'name': 'Product',
            'sale_ok': True,
            'website_published': True,
        })
        with MockRequest(self.env(user=user), website=website):
            self.WebsiteSaleController.cart_update_json(product_id=product.id, add_qty=1)
            order = website.sale_get_order()

            # pre-condition: the order contains an active product
            self.assertRecordValues(order.order_line, [{
                "product_id": product.id,
            }])
            self.assertTrue(product.active)

            # Act: archive the product and open the cart
            product.active = False
            self.WebsiteSaleController.cart()

            # Assert: the line has been removed
            self.assertFalse(order.order_line)

    def test_keep_note_line(self):
        """If an order has a line containing a note,
        it is not removed when opening the order in the cart."""
        # Arrange
        user = self.public_user
        website = self.website.with_user(user)
        with MockRequest(self.env(user=user), website=website):
            order = website.sale_get_order(force_create=True)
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
            self.WebsiteSaleController.cart()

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
        with (MockRequest(self.product.with_user(portal_user).env, website=website), patch(
            'odoo.addons.website_sale.models.sale_order.SaleOrder._get_preferred_delivery_method',
            return_value=self.env['delivery.carrier'],
        )):
            order = website.sale_get_order(force_create=True)
            order.order_line = [
                Command.create({
                    'product_id': self.product.id,
                    'product_uom_qty': 1.0,
                })
            ]
            self.WebsiteSaleController.shop_checkout()

    def test_add_to_cart_company_branch(self):
        """Test that a product/website from a company branch
        can be added to the cart."""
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

    def test_confirmed_order_in_session_is_not_reassigned(self):
        partner = self.env['res.partner'].create({'name': 'Customer A'})
        product = self.env['product.product'].create({
            'name': 'Test Product',
            'sale_ok': True,
            'website_published': True,
        })
        order = self.env['sale.order'].create({
            'partner_id': partner.id,
            'website_id': self.website.id,
            'order_line': [Command.create({'product_id': product.id})],
        })
        order.action_confirm()

        website = self.website.with_user(self.user_portal)
        with MockRequest(website.env, website=website, sale_order_id=order.id):
            website.sale_get_order()

        self.assertEqual(order.partner_id, partner)
