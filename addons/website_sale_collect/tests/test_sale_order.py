# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from odoo.fields import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from odoo.addons.website.tools import MockRequest
from odoo.addons.website_sale_collect.controllers.delivery import InStoreDelivery
from odoo.addons.website_sale_collect.tests.common import ClickAndCollectCommon
from odoo.addons.website_sale.controllers.delivery import Delivery


@tagged('post_install', '-at_install')
class TestSaleOrder(ClickAndCollectCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product_2 = cls._create_product()
        cls.Controller = Delivery()

    def test_warehouse_is_updated_when_changing_delivery_line(self):
        self.warehouse_2 = self._create_warehouse()
        self.website.warehouse_id = self.warehouse
        so = self._create_in_store_delivery_order(warehouse_id=self.warehouse_2.id)
        so._set_delivery_method(self.free_delivery)
        self.assertEqual(so.warehouse_id, self.warehouse)

    def test_setting_pickup_location_assigns_warehouse(self):
        so = self._create_in_store_delivery_order()
        so._set_pickup_location('{"id":' + str(self.warehouse.id) + '}')
        self.assertEqual(so.warehouse_id, self.warehouse)

    def test_warehouse_is_not_reset_on_public_user_checkout(self):
        warehouse_2 = self._create_warehouse()
        so = self._create_in_store_delivery_order(partner_id=self.public_user.id)
        so._set_pickup_location('{"id":' + str(warehouse_2.id) + '}')
        # change the partner_id as would happen in a checkout
        so.partner_id = self.partner.id
        self.assertEqual(so.warehouse_id, warehouse_2)

    def test_warehouse_is_computed_based_on_pickup_location(self):
        warehouse_2 = self._create_warehouse()
        so = self._create_in_store_delivery_order(pickup_location_data={'id': warehouse_2.id})
        self.assertEqual(so.warehouse_id, warehouse_2)

    def test_selecting_store_converts_delivery_price_to_order_currency(self):
        self.in_store_dm.product_id.list_price = 5.0
        currency = self.setup_other_currency('GBP', rates=[('2000-01-01', 2.0)])
        so = self._create_in_store_delivery_order(
            partner_id=self.env.user.partner_id.id,
            pricelist_id=self._create_pricelist(currency_id=currency.id).id,
            carrier_id=False,
        )
        with MockRequest(self.env, website=self.website, sale_order_id=so.id):
            InStoreDelivery().shop_set_click_and_collect_location(
                json.dumps({'id': self.warehouse.id})
            )
        self.assertEqual(so.order_line.filtered('is_delivery').price_unit, 10.0)

    def test_setting_pickup_location_assigns_correct_fiscal_position(self):
        fp_us = self.env['account.fiscal.position'].create({
            'name': "Test US fiscal position",
            'country_id': self.country_us.id,
            'auto_apply': True,
        })
        so = self._create_in_store_delivery_order()
        self.default_partner.country_id = self.country_us
        warehouse = self._create_warehouse()
        warehouse.partner_id = self.default_partner
        so._set_pickup_location('{"id":' + str(warehouse.id) + '}')
        self.assertEqual(so.fiscal_position_id, fp_us)

    def test_selecting_not_in_store_dm_resets_fiscal_position(self):
        fp_us = self.env['account.fiscal.position'].create({
            'name': "Test US US fiscal position",
            'country_id': self.country_us.id,
            'auto_apply': True,
        })
        so = self._create_in_store_delivery_order()
        so.fiscal_position_id = fp_us
        so._set_delivery_method(self.free_delivery)
        self.assertNotEqual(so.fiscal_position_id, fp_us)

    def test_changing_delivery_method_recomputes_taxes(self):
        country_fr = self.env.ref('base.fr')
        self.env.company.country_id = country_fr
        self.warehouse.partner_id.country_id = country_fr
        tax_20 = self.env['account.tax'].create({'name': "20%", 'amount': 20})
        fp_jp = self.env['account.fiscal.position'].create({
            'name': "Test JP fiscal position",
            'country_id': self.env.ref('base.jp').id,
            'auto_apply': True,
            'tax_ids': [Command.create({'tax_src_id': tax_20.id})],  # Removes 20% tax
        })
        self.env['account.fiscal.position'].create({
            'name': "Test FR fiscal position",
            'country_id': country_fr.id,
            'auto_apply': True,
        })
        self.storable_product.write({
            'list_price': 100,
            'taxes_id': [Command.set(tax_20.ids)],
        })
        so = self._create_so(
            partner_id=self.default_partner.id,
            partner_shipping_id=self.default_partner.id,
            fiscal_position_id=fp_jp.id,
            carrier_id=self.free_delivery.id,
            order_line=[Command.create({
                'product_id': self.storable_product.id,
                'product_uom_qty': 1,
            })],
        )
        so._set_delivery_method(self.in_store_dm)
        so._set_pickup_location(json.dumps({'id': self.warehouse.id}))
        self.assertEqual(so.amount_tax, 20)

    def test_free_qty_calculated_from_order_wh_if_dm_is_in_store(self):
        self.warehouse_2 = self._create_warehouse()
        self.website.warehouse_id = self.warehouse_2
        so = self._create_in_store_delivery_order()
        so.warehouse_id = self.warehouse
        _, free_qty = so._get_cart_and_free_qty(self.storable_product)
        self.assertEqual(free_qty, 10)

    def test_prevent_buying_out_of_stock_products(self):
        cart = self._create_in_store_delivery_order(order_line=[Command.create({
            'product_id': self.product_2.id,
            'product_uom_qty': 5.0,
        })])
        cart.warehouse_id = self.warehouse
        with self.assertRaises(ValidationError):
            cart._check_cart_is_ready_to_be_paid()

    def test_product_in_stock_is_available(self):
        cart = self._create_in_store_delivery_order(
            order_line=[
                Command.create({
                    'product_id': self.storable_product.id,
                    'product_uom_qty': 5.0,
                })
            ]
        )
        unavailable_ol = cart._get_unavailable_order_lines(self.warehouse.id)
        self.assertFalse(unavailable_ol.product_id.ids)

    def test_out_of_stock_product_is_unavailable(self):
        cart = self._create_in_store_delivery_order(
            order_line=[
                Command.create({
                    'product_id': self.product_2.id,
                    'product_uom_qty': 5.0,
                }),
            ]
        )
        unavailable_ol = cart._get_unavailable_order_lines(self.warehouse.id)
        self.assertIn(self.product_2.id, unavailable_ol.product_id.ids)

    def test_product_in_different_warehouse_is_unavailable(self):
        self.warehouse_2 = self._create_warehouse()
        cart = self._create_in_store_delivery_order(
            order_line=[
                Command.create({
                    'product_id': self.storable_product.id,
                    'product_uom_qty': 5.0,
                })
            ]
        )
        unavailable_ol = cart._get_unavailable_order_lines(self.warehouse_2.id)
        self.assertIn(self.storable_product.id, unavailable_ol.product_id.ids)

    def test_archive_pick_up_location_address_after_ecommerce_creation(self):
        """Store pickup location address should be archived if created on during eCommerce flow."""
        wh_partner = self.warehouse.partner_id
        new_so = self._create_in_store_delivery_order()
        new_so._set_pickup_location(json.dumps({
            'id': self.warehouse.id,
            'name': wh_partner.name,
            'street': "New test street",
            'zip_code': wh_partner.zip,
            'city': "New test city",
            'state': wh_partner.state_id.code,
            'country_code': wh_partner.country_code,
        }))
        new_so._action_confirm()
        self.assertTrue(new_so.partner_shipping_id)
        self.assertFalse(new_so.partner_shipping_id.active)

    def test_picking_follower_is_active_parent_partner(self):
        """Parent partner is subscribed to in_store delivery."""
        wh_partner = self.warehouse.partner_id
        new_so = self._create_in_store_delivery_order()
        new_so._set_pickup_location(json.dumps({
            'id': self.warehouse.id,
            'name': wh_partner.name,
            'street': "New test street",
            'zip_code': wh_partner.zip,
            'city': "New test city",
            'state': wh_partner.state_id.code,
            'country_code': wh_partner.country_code,
        }))
        new_so.action_confirm()
        self.assertEqual(
            new_so.picking_ids.message_partner_ids, new_so.picking_ids.partner_id.parent_id
        )

    def test_so_confirmation_preserves_selected_pickup_location(self):
        """Ensure pickup location is not reset when calling shop/confirm_order route."""
        with MockRequest(self.env, website=self.website):
            order = self.website.sale_get_order(force_create=True)
            order.partner_id.write({
                "street": "215 Vine St",
                "city": "Scranton",
                "zip": "18503",
                "state_id": self.env["res.country.state"].search([
                    ("code", "=", "PA"), ("country_id", "=", self.env.ref("base.us").id),
                ]).id,
                "country_id": self.env.ref("base.us").id,
                "phone": "+1 555-555-5555",
                "email": "test@example.com",
            })
            order.order_line = [
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 1.0,
                }),
            ]
            order._set_delivery_method(self.in_store_dm)
            order._set_pickup_location(json.dumps({
                "id": self.warehouse.id,
                "name": self.warehouse.partner_id.name,
                "street": "New test street",
                "zip_code": self.warehouse.partner_id.zip,
                "city": "New test city",
                "state": self.warehouse.partner_id.state_id.code,
                "country_code": self.warehouse.partner_id.country_code,
            }))
            self.Controller.shop_confirm_order()
        self.assertTrue(order.pickup_location_data)
