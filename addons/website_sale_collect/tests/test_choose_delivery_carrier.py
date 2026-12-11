# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.tests import tagged

from odoo.addons.website_sale_collect.tests.common import ClickAndCollectCommon


@tagged("post_install", "-at_install")
class TestChooseDeliveryCarrier(ClickAndCollectCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Store 1 is the farthest from (0, 0), so a customer without coordinates can't get store 2
        # by distance.
        cls.warehouse.partner_id.write({"street": "Store 1", "partner_latitude": 51.0})
        store_2 = cls.env["res.partner"].create({
            "name": "Store 2",
            "street": "Store 2",
            "partner_latitude": 50.0,
        })
        cls.warehouse_2 = cls._create_warehouse(code="WH2", partner_id=store_2.id)
        cls.in_store_dm.warehouse_ids = [Command.link(cls.warehouse_2.id)]

    def _confirm_store_id(self, partner_shipping):
        order = self._create_in_store_delivery_order(partner_shipping_id=partner_shipping.id)
        self.env["choose.delivery.carrier"].create({
            "order_id": order.id,
            "carrier_id": self.in_store_dm.id,
            "partner_shipping_id": partner_shipping.id,
        }).button_confirm()
        return order.partner_shipping_id.pickup_location_data["id"]

    def test_closest_store_or_first_store_without_customer_location_is_selected(self):
        for lat, store in ((50.1, self.warehouse_2), (0.0, self.warehouse)):
            customer = self.env["res.partner"].create({"name": "Test", "partner_latitude": lat})
            self.assertEqual(self._confirm_store_id(customer), store.id)

    def test_selected_store_is_kept(self):
        pickup_point = self.env["res.partner"].create({
            "name": "Pickup point",
            "pickup_location_data": {"id": self.warehouse_2.id},
            "pickup_delivery_method_id": self.in_store_dm.id,
        })
        self.assertEqual(self._confirm_store_id(pickup_point), self.warehouse_2.id)
