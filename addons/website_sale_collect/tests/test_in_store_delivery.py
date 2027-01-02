# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from unittest.mock import patch

from odoo.tests import tagged

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.website_sale_collect.controllers.delivery import InStoreDelivery
from odoo.addons.website_sale_collect.tests.common import ClickAndCollectCommon
from odoo.addons.website_sale_stock.models.delivery_carrier import DeliveryCarrier


@tagged("post_install", "-at_install")
class TestInStoreDeliveryController(PaymentHttpCommon, ClickAndCollectCommon):
    _test_user_groups = (
        'base.group_user',
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = 'Test Sales & Product Manager'

    def setUp(self):
        super().setUp()
        self.InStoreController = InStoreDelivery()

    def test_order_not_created_on_fetching_pickup_location_with_empty_cart(self):
        count_so_before = self.env["sale.order"].search_count([])
        url = self._build_url("/website_sale_stock/get_pickup_locations")
        with patch("odoo.addons.website_sale_collect.controllers.delivery", return_value={}):
            self.make_jsonrpc_request(url, {"product_id": 1})
        count_so_after = self.env["sale.order"].search_count([])
        self.assertEqual(count_so_after, count_so_before)

    def test_product_page_pickup_locations_without_cart(self):
        """Without a cart, the website's in-store delivery method is used."""
        with self.mock_request(), patch.object(
            DeliveryCarrier,
            "_get_pickup_locations",
            autospec=True,
            return_value={"pickup_locations": []},
        ) as mock_get_pickup_locations:
            self.InStoreController.website_sale_get_pickup_locations(
                product_id=self.storable_product.id
            )
        self.assertEqual(mock_get_pickup_locations.call_args.args[0], self.in_store_dm)

    def test_product_page_pickup_locations_with_cart_set_in_store_dm(self):
        self.cart.carrier_id = self.free_delivery
        with self.mock_request(sale_order_id=self.cart.id), patch.object(
            DeliveryCarrier,
            "_get_pickup_locations",
            autospec=True,
            return_value={"pickup_locations": []},
        ):
            self.InStoreController.website_sale_get_pickup_locations(
                product_id=self.storable_product.id
            )
        self.assertEqual(self.cart.carrier_id, self.in_store_dm)

    def test_selecting_store_converts_delivery_price_to_order_currency(self):
        self.in_store_dm.fixed_price = 5.0
        currency = self.setup_other_currency("GBP", rates=[("2000-01-01", 2.0)])
        order = self._create_in_store_delivery_order(
            pricelist_id=self._create_pricelist(currency_id=currency.id).id, carrier_id=False
        )
        wh_partner = self.warehouse.partner_id
        with self.mock_request(sale_order_id=order.id):
            self.InStoreController.shop_set_click_and_collect_location(
                json.dumps({
                    "id": self.warehouse.id,
                    "street": wh_partner.street,
                    "city": wh_partner.city,
                    "zip_code": wh_partner.zip,
                    "country_code": wh_partner.country_code,
                })
            )
        self.assertEqual(order.order_line.filtered("is_delivery").price_unit, 10.0)

    def test_no_need_to_edit_the_pickup_location_address(self):
        """Ensure checkout proceeds when the shipping address is a pickup location
        with incomplete mandatory fields (e.g., empty ZIP code).
        """
        partner_pickup = self.env["res.partner"].create({
            **self.dummy_partner_address_values,
            "name": "Pickup Point Address",
            "parent_id": self.partner.id,
            "zip": "",
            "pickup_delivery_method_id": self.in_store_dm.id,
        })
        self.sale_order.partner_id = self.partner
        self.sale_order.partner_shipping_id = partner_pickup
        with self.mock_request(sale_order_id=self.sale_order.id):
            redirect = self.env["website.checkout.step"]._check_shop_address_completion(
                self.sale_order
            )
            self.assertIsNone(redirect)
