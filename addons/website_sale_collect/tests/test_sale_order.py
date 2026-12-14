# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from unittest import skip

from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.website_sale.controllers.delivery import Delivery
from odoo.addons.website_sale_collect.tests.common import ClickAndCollectCommon


@tagged("post_install", "-at_install")
class TestSaleOrder(ClickAndCollectCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product_2 = cls._create_product()

    def test_warehouse_is_updated_when_changing_delivery_line(self):
        self.warehouse_2 = self._create_warehouse()
        self.website.warehouse_id = self.warehouse
        so = self._create_in_store_delivery_order(warehouse_id=self.warehouse_2.id)
        so._set_delivery_method(self.free_delivery)
        self.assertEqual(so.warehouse_id, self.warehouse)

    def test_setting_pickup_location_assigns_warehouse(self):
        so = self._create_in_store_delivery_order()
        pickup_location_data = json.dumps({
            "id": self.warehouse.id,
            "name": "Test Pickup",
            "street": "Test Street",
            "city": "Test City",
            "zip_code": "12345",
            "country_code": "US",
        })
        so.set_pickup_location(pickup_location_data)
        self.assertEqual(so.warehouse_id, self.warehouse)

    def test_pickup_address_not_used_as_default_delivery_address(self):
        """The pickup location address must only be used on the pickup order, not as the
        customer's default delivery address on new sale orders."""
        pickup_location_data = json.dumps({
            "id": self.warehouse.id,
            "name": "Test Pickup",
            "street": "Test Street",
            "city": "Test City",
            "zip_code": "12345",
            "country_code": "US",
        })
        so = self._create_in_store_delivery_order()
        so.set_pickup_location(pickup_location_data)
        pickup_address = so.partner_shipping_id
        self.assertTrue(pickup_address.pickup_delivery_method_id)
        self.assertEqual(pickup_address.parent_id, self.partner)

        new_so = self.env["sale.order"].create({"partner_id": self.partner.id})
        self.assertEqual(new_so.partner_shipping_id, self.partner)

        # The closest delivery address is used: the contact's own one before its company's one.
        company = self.env["res.partner"].create({"name": "Test Company", "is_company": True})
        self.partner.parent_id = company
        company_address = self.env["res.partner"].create({
            **self.dummy_partner_address_values,
            "name": "Depot",
            "type": "delivery",
            "parent_id": company.id,
        })
        self.assertEqual(self.partner.address_get(["delivery"])["delivery"], company_address.id)
        contact_address = self.env["res.partner"].create({
            **self.dummy_partner_address_values,
            "name": "Work",
            "type": "delivery",
            "parent_id": self.partner.id,
        })
        self.assertEqual(self.partner.address_get(["delivery"])["delivery"], contact_address.id)

    @skip("To improve later to adapt for Click&Collect")
    def test_warehouse_is_not_reset_on_public_user_checkout(self):
        warehouse_2 = self._create_warehouse()
        so = self._create_in_store_delivery_order(partner_id=self.public_user.partner_id.id)
        so.set_pickup_location('{"id":' + str(warehouse_2.id) + "}")
        # change the partner_id as would happen in a checkout
        so.partner_id = self.partner.id
        self.assertEqual(so.warehouse_id, warehouse_2)

    def test_warehouse_is_computed_based_on_pickup_location(self):
        warehouse_2 = self._create_warehouse()
        warehouse2_shipping_partner = self.env["res.partner"].create({
            "name": "Warehouse 2 Shipping Partner",
            "pickup_location_data": {"id": warehouse_2.id},
        })
        so = self._create_in_store_delivery_order(
            partner_shipping_id=warehouse2_shipping_partner.id
        )
        self.assertEqual(so.warehouse_id, warehouse_2)

    def test_fiscal_position_id_is_computed_from_pickup_location_partner(self):
        fp_be = self.env["account.fiscal.position"].create({
            "name": "Test BE fiscal position",
            "country_id": self.country_be.id,
            "auto_apply": True,
        })
        self.default_partner.country_id = self.country_us
        self.warehouse.partner_id.country_id = self.country_be
        warehouse_shipping_partner = self.env["res.partner"].create({
            "name": "Warehouse Shipping Partner",
            "pickup_location_data": {"id": self.warehouse.id},
        })
        so = self._create_in_store_delivery_order(partner_shipping_id=warehouse_shipping_partner.id)
        self.assertEqual(so.fiscal_position_id, fp_be)

    def test_setting_pickup_location_assigns_correct_fiscal_position(self):
        fp_be = self.env["account.fiscal.position"].create({
            "name": "Test BE fiscal position",
            "country_id": self.country_be.id,
            "auto_apply": True,
        })
        so = self._create_in_store_delivery_order()
        self.default_partner.country_id = self.country_be
        warehouse = self._create_warehouse()
        warehouse.partner_id = self.default_partner
        pickup_location_data = json.dumps({
            "id": warehouse.id,
            "name": "Test Pickup",
            "street": "Test Street",
            "city": "Brussels",
            "zip_code": "1000",
            "country_code": "BE",
        })
        so.set_pickup_location(pickup_location_data)
        self.assertEqual(so.fiscal_position_id, fp_be)

    def test_selecting_not_in_store_dm_resets_fiscal_position(self):
        fp_us = self.env["account.fiscal.position"].create({
            "name": "Test US fiscal position",
            "country_id": self.country_us.id,
            "auto_apply": True,
        })
        so = self._create_in_store_delivery_order()
        pickup_location_data = json.dumps({
            "id": self.warehouse.id,
            "name": "Test Pickup",
            "street": "Test Street",
            "city": "New York",
            "zip_code": "10001",
            "country_code": "US",
        })
        so.set_pickup_location(pickup_location_data)
        so._set_delivery_method(self.free_delivery)
        self.assertNotEqual(so.fiscal_position_id, fp_us)

    def test_free_qty_calculated_from_max_in_store_wh_if_no_dm_on_order(self):
        """Test that if no delivery method is set on the order, the free quantity is the
        maximum available in all warehouses associated with the in-store delivery method.
        """
        warehouse_2 = self._create_warehouse()
        self._add_product_qty_to_wh(self.storable_product.id, 15, warehouse_2.lot_stock_id.id)
        self.in_store_dm.warehouse_ids = [Command.link(warehouse_2.id)]
        # Ensure website has a warehouse and in-store DM is published
        self.website.warehouse_id = self.warehouse
        self.in_store_dm.is_published = True
        # Create an order without a carrier.
        so = self._create_so()
        free_qty = so._get_free_qty(self.storable_product)
        # Should be max(10 [WH1], 15 [WH2]) -> 15
        self.assertEqual(free_qty, 15)

    def test_free_qty_calculated_from_order_wh_if_dm_is_in_store(self):
        self.warehouse_2 = self._create_warehouse()
        self.website.warehouse_id = self.warehouse_2
        so = self._create_in_store_delivery_order()
        so.warehouse_id = self.warehouse
        free_qty = so._get_free_qty(self.storable_product)
        self.assertEqual(free_qty, 10)

    def test_prevent_buying_out_of_stock_products(self):
        cart = self._create_in_store_delivery_order(
            order_line=[Command.create({"product_id": self.product_2.id, "product_uom_qty": 5.0})]
        )
        cart.warehouse_id = self.warehouse
        with self.assertRaises(ValidationError):
            cart._check_cart_is_ready_to_be_paid()

    def test_product_in_stock_is_available(self):
        cart = self._create_in_store_delivery_order(
            order_line=[
                Command.create({"product_id": self.storable_product.id, "product_uom_qty": 5.0})
            ]
        )
        insufficient_stock_data = cart._get_insufficient_stock_data(self.warehouse.id)
        self.assertFalse(insufficient_stock_data)

    def test_product_out_of_stock_continue_selling_is_available(self):
        self.product_2.allow_out_of_stock_order = True
        cart = self._create_in_store_delivery_order(
            order_line=[Command.create({"product_id": self.product_2.id, "product_uom_qty": 5.0})]
        )
        insufficient_stock_data = cart._get_insufficient_stock_data(self.warehouse.id)
        self.assertFalse(insufficient_stock_data)

    def test_product_insufficient_stock_is_unavailable(self):
        cart = self._create_in_store_delivery_order(
            order_line=[
                Command.create({"product_id": self.storable_product.id, "product_uom_qty": 15.0})
            ]
        )
        insufficient_stock_data = cart._get_insufficient_stock_data(self.warehouse.id)
        self.assertEqual(insufficient_stock_data[cart.order_line], 10)

    def test_insufficient_stock_with_mixed_uom_order_lines(self):
        """Test that the insufficient stock is correctly computed when the order lines
        use different UoMs."""
        pack_of_6_id = self.ref("uom.product_uom_pack_6")
        # 1 pack of 6 + 5 units = 11 units in the cart
        cart = self._create_in_store_delivery_order(
            order_line=[
                Command.create({
                    "product_id": self.storable_product.id,
                    "product_uom_qty": 1.0,
                    "product_uom_id": pack_of_6_id,
                }),
                Command.create({
                    "product_id": self.storable_product.id,
                    "product_uom_qty": 5.0,
                    "product_uom_id": self.storable_product.uom_id.id,
                }),
            ]
        )
        # 10 units available, 11 requested, so 1 unit short
        insufficient_stock_data = cart._get_insufficient_stock_data(self.warehouse.id)
        ol_unit = cart.order_line.filtered(
            lambda line: line.product_uom_id == self.storable_product.uom_id
        )
        # only 4 units are available for the second order line instead of 5
        self.assertEqual(insufficient_stock_data[ol_unit], 4)

    def test_product_in_stock_with_mixed_uom_order_lines_is_available(self):
        """Test that if there is enough stock for all order lines the insufficient stock is
        empty."""
        pack_of_6_id = self.ref("uom.product_uom_pack_6")
        # 1 pack of 6 + 4 units = 10 units in the cart
        cart = self._create_in_store_delivery_order(
            order_line=[
                Command.create({
                    "product_id": self.storable_product.id,
                    "product_uom_qty": 4.0,
                    "product_uom_id": self.storable_product.uom_id.id,
                }),
                Command.create({
                    "product_id": self.storable_product.id,
                    "product_uom_qty": 1.0,
                    "product_uom_id": pack_of_6_id,
                }),
            ]
        )
        # 10 units available, 10 requested
        insufficient_stock_data = cart._get_insufficient_stock_data(self.warehouse.id)
        self.assertFalse(insufficient_stock_data)

    def test_out_of_stock_product_is_unavailable(self):
        cart = self._create_in_store_delivery_order(
            order_line=[Command.create({"product_id": self.product_2.id, "product_uom_qty": 5.0})]
        )
        insufficient_stock_data = cart._get_insufficient_stock_data(self.warehouse.id)
        self.assertIn(cart.order_line, insufficient_stock_data)

    def test_product_in_different_warehouse_is_unavailable(self):
        self.warehouse_2 = self._create_warehouse()
        cart = self._create_in_store_delivery_order(
            order_line=[
                Command.create({"product_id": self.storable_product.id, "product_uom_qty": 5.0})
            ]
        )
        insufficient_stock_data = cart._get_insufficient_stock_data(self.warehouse_2.id)
        self.assertIn(cart.order_line, insufficient_stock_data)

    def test_fiscal_position_correctly_set_in_multi_company_setup(self):
        company_2 = self.env["res.company"].create({"name": "Company 2"})
        self.website.company_id = company_2
        warehouse_2 = self._create_warehouse(company_id=company_2.id)
        self.in_store_dm.warehouse_ids = [Command.link(warehouse_2.id)]
        _, fp_company_2 = self.env["account.fiscal.position"].create([
            {
                "name": "Company 1 fiscal position",
                "country_id": warehouse_2.partner_id.country_id.id,
                "auto_apply": True,
            },
            {
                "name": "Company 2 fiscal position",
                "country_id": warehouse_2.partner_id.country_id.id,
                "company_id": company_2.id,
                "auto_apply": True,
            },
        ])
        so = self._create_in_store_delivery_order(warehouse_id=warehouse_2.id)
        pickup_location_data = json.dumps({
            "id": warehouse_2.id,
            "name": "Test Pickup",
            "street": "Test Street",
            "city": "Test City",
            "zip_code": "12345",
            "country_code": "US",
        })
        so.set_pickup_location(pickup_location_data)
        self.assertEqual(so.fiscal_position_id, fp_company_2)

    def test_partner_email_confirmation(self):
        """Partner receives email confirmation for in_store delivery."""
        self.company.stock_move_email_validation = True
        wh_partner = self.warehouse.partner_id
        new_so = self._create_in_store_delivery_order()
        new_so.set_pickup_location(
            json.dumps({
                "id": self.warehouse.id,
                "name": wh_partner.name,
                "street": "New test street",
                "zip_code": wh_partner.zip,
                "city": "New test city",
                "state": wh_partner.state_id.code,
                "country_code": wh_partner.country_code,
            })
        )
        new_so.action_confirm()
        new_so.picking_ids.button_validate()
        self.assertTrue(
            any(
                partner.email == self.partner.email
                for partner in new_so.picking_ids.message_ids.notified_partner_ids
            )
        )

    def test_recompute_cart_preserves_selected_pickup_location(self):
        """Ensure the pickup location is not reset when the cart is recomputed."""
        wh_partner = self.warehouse.partner_id
        order = self._create_in_store_delivery_order()
        order.set_pickup_location(
            json.dumps({
                "id": self.warehouse.id,
                "name": wh_partner.name,
                "street": "New test street",
                "zip_code": wh_partner.zip,
                "city": "New test city",
                "state": wh_partner.state_id.code,
                "country_code": wh_partner.country_code,
            })
        )
        order._set_delivery_method(self.in_store_dm)  # Create the delivery line.
        order._recompute_cart()
        self.assertTrue(order.partner_shipping_id.pickup_location_data)

    def test_switching_from_in_store_restores_delivery_address(self):
        """Switching away from click-and-collect must restore the pickup address parent."""
        so = self._create_in_store_delivery_order()
        self.free_delivery.write({
            "is_published": True,
            "country_ids": self.country_us.ids,
        })
        self.partner.country_id = self.country_us
        pickup_partner = self.env["res.partner"].create({
            **self.dummy_partner_address_values,
            "name": "Test Store",
            "country_id": self.country_be.id,
            "parent_id": self.partner.id,
            "pickup_delivery_method_id": self.in_store_dm.id,
            "pickup_location_data": {"id": self.warehouse.id, "name": "Test Store"},
        })
        so.partner_shipping_id = pickup_partner

        with self.mock_request(sale_order_id=so.id) as request:
            request.cart = so
            Delivery().shop_set_delivery_method(dm_id=self.free_delivery.id)

        self.assertEqual(so.partner_shipping_id, pickup_partner.parent_id)
