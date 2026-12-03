# Copyright 2017-2024 ForgeFlow S.L.
#   (http://www.forgeflow.com)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo.exceptions import UserError
from odoo.tests.common import new_test_user, tagged

from odoo.addons.base.tests.common import BaseCommon


@tagged("post_install", "-at_install")
class TestInventoryDiscrepancy(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.inventory_discrepancy_enable = True
        cls.obj_location = cls.env["stock.location"]
        cls.obj_product = cls.env["product.product"]
        cls.obj_warehouse = cls.env["stock.warehouse"]
        cls.obj_quant = cls.env["stock.quant"].with_context(inventory_mode=False)

        cls.product1 = cls.obj_product.create(
            {
                "name": "Test Product 1",
                "type": "consu",
                "is_storable": True,
                "default_code": "PROD1",
            }
        )
        cls.product2 = cls.obj_product.create(
            {
                "name": "Test Product 2",
                "type": "consu",
                "is_storable": True,
                "default_code": "PROD2",
            }
        )
        cls.test_loc = cls.obj_location.create(
            {"name": "Test Location", "usage": "internal", "discrepancy_threshold": 10}
        )
        cls.test_wh = cls.obj_warehouse.create(
            {"name": "Test WH", "code": "T", "discrepancy_threshold": 20}
        )
        cls.obj_location._parent_store_compute()

        # Create Stock manager able to force validation on inventories.
        cls.manager = new_test_user(
            cls.env,
            "manager",
            groups="stock.group_stock_manager"
            ",stock_inventory_discrepancy.group_stock_inventory_validation_always",
        )
        cls.user = new_test_user(
            cls.env,
            "user",
            groups="stock.group_stock_user"
            ",stock_inventory_discrepancy.group_stock_inventory_validation",
        )

        cls.user_2 = new_test_user(
            cls.env,
            "user_2",
            groups="stock.group_stock_user"
            ",stock_inventory_discrepancy.group_stock_inventory_validation_always",
        )
        cls.no_user = new_test_user(
            cls.env,
            "no_user",
            groups="base.group_user",
        )
        cls.quant_line1 = cls.obj_quant.create(
            {
                "product_id": cls.product1.id,
                "quantity": 2.0,
                "location_id": cls.test_loc.id,
            }
        )
        cls.quant_line2 = cls.obj_quant.create(
            {
                "product_id": cls.product2.id,
                "quantity": 4.0,
                "location_id": cls.test_loc.id,
            }
        )

    def test_discrepancy_validation(self):
        """Tests the new workflow"""
        # quant_line1 is over discrepancy but quant_line2 is not
        self.quant_line1.write(
            {
                "inventory_quantity": 3.0,
                "inventory_quantity_set": True,
            }
        )
        self.quant_line1._compute_discrepancy_threshold()
        self.assertEqual(self.quant_line1.discrepancy_threshold, 10)
        self.assertEqual(self.quant_line1.discrepancy_percent, 50)
        self.assertTrue(self.quant_line1.has_over_discrepancy)
        self.quant_line2.inventory_quantity = 4.1
        self.quant_line2._compute_discrepancy_threshold()
        self.assertEqual(self.quant_line1.discrepancy_threshold, 10)
        self.assertEqual(self.quant_line2.discrepancy_percent, 2.5)
        self.assertFalse(self.quant_line2.has_over_discrepancy)
        # Select all quants and try to apply the quantity adjustment
        all_quants = self.quant_line1 | self.quant_line2
        action_dic = all_quants.with_user(self.user).action_apply_inventory()
        model_wiz = action_dic["res_model"]
        wiz = (
            self.env[model_wiz]
            .with_user(self.user)
            .with_context(
                action_dic["context"],
                active_model="stock.quant",
                active_ids=all_quants.ids,
            )
            .create({})
        )
        # Apply the wizard with a stock user will get an error
        self.assertEqual(wiz.discrepancy_quant_ids, self.quant_line1)
        with self.assertRaises(UserError):
            wiz.button_apply()
        # Apply the wizard with a stock manager will apply the adjustment
        wiz.with_user(self.manager).button_apply()
        self.assertEqual(self.quant_line1.quantity, 3)
        self.assertEqual(self.quant_line2.quantity, 4.1)

    def test_discrepancy_validation_always(self):
        """Tests the new workflow"""
        self.quant_line1.inventory_quantity = 3.0
        self.quant_line1._compute_discrepancy_threshold()
        self.assertEqual(self.quant_line1.discrepancy_threshold, 10)
        self.assertEqual(self.quant_line1.discrepancy_percent, 50)
        self.assertTrue(self.quant_line1.has_over_discrepancy)
        self.quant_line2.inventory_quantity = 4.1
        self.quant_line2._compute_discrepancy_threshold()
        self.assertEqual(self.quant_line1.discrepancy_threshold, 10)
        self.assertEqual(self.quant_line2.discrepancy_percent, 2.5)
        self.assertFalse(self.quant_line2.has_over_discrepancy)
        # Select all quants and try to apply the quantity adjustment
        all_quants = self.quant_line1 | self.quant_line2
        action_dic = all_quants.with_user(self.user).action_apply_inventory()
        model_wiz = action_dic["res_model"]
        wiz = (
            self.env[model_wiz]
            .with_user(self.user)
            .with_context(
                action_dic["context"],
                active_model="stock.quant",
                active_ids=all_quants.ids,
            )
            .create({})
        )
        # Apply the wizard with a stock user will get an error
        self.assertEqual(wiz.discrepancy_quant_ids, self.quant_line1)
        with self.assertRaises(UserError):
            wiz.button_apply()
        # Apply the wizard with a stock manager will apply the adjustment
        wiz.with_user(self.manager).button_apply()
        self.assertEqual(self.quant_line1.quantity, 3)
        self.assertEqual(self.quant_line2.quantity, 4.1)

    def test_warehouse_threshold(self):
        """Tests the behaviour if the threshold is set on the WH."""
        quant_other_loc = self.obj_quant.create(
            {
                "product_id": self.product1.id,
                "inventory_quantity": 3.0,
                "location_id": self.test_wh.lot_stock_id.id,
            }
        )
        self.assertEqual(quant_other_loc.discrepancy_threshold, 20)

    def test_search_discrepancy_uses_warehouse_threshold(self):
        quants = self.obj_quant.create(
            [
                {
                    "product_id": self.product1.id,
                    "quantity": 100,
                    "inventory_quantity": counted,
                    "location_id": self.test_wh.lot_stock_id.id,
                }
                for counted in (110, 150)
            ]
        )
        under_threshold, over_threshold = quants
        self.assertFalse(under_threshold.has_over_discrepancy)
        self.assertTrue(over_threshold.has_over_discrepancy)
        for operator, value, expected in (
            ("=", True, over_threshold),
            ("=", False, under_threshold),
            ("!=", True, under_threshold),
            ("!=", False, over_threshold),
            ("in", [True], over_threshold),
            ("in", [False], under_threshold),
            ("not in", [True], under_threshold),
            ("not in", [False], over_threshold),
        ):
            with self.subTest(operator=operator, value=value):
                self.assertEqual(
                    self.obj_quant.search(
                        [
                            ("id", "in", quants.ids),
                            ("has_over_discrepancy", operator, value),
                        ]
                    ),
                    expected,
                )

    def test_discrepancy_recomputes_when_count_is_unset(self):
        self.quant_line1.inventory_quantity = 3
        self.assertEqual(self.quant_line1.discrepancy_percent, 50)
        self.assertTrue(self.quant_line1.has_over_discrepancy)

        self.quant_line1.inventory_quantity_set = False
        self.assertEqual(self.quant_line1.discrepancy_percent, 0)
        self.assertFalse(self.quant_line1.has_over_discrepancy)

        self.quant_line1.inventory_quantity_set = True
        self.assertEqual(self.quant_line1.discrepancy_percent, 50)
        self.assertTrue(self.quant_line1.has_over_discrepancy)

    def test_discrepancy_tracks_threshold_changes(self):
        self.quant_line1.location_id = self.test_wh.lot_stock_id
        self.quant_line1.inventory_quantity = 2.2
        self.assertEqual(self.quant_line1.discrepancy_threshold, 20)
        self.assertFalse(self.quant_line1.has_over_discrepancy)

        self.test_wh.discrepancy_threshold = 5
        self.assertEqual(self.quant_line1.discrepancy_threshold, 5)
        self.assertTrue(self.quant_line1.has_over_discrepancy)

        self.quant_line1.location_id.discrepancy_threshold = 15
        self.assertEqual(self.quant_line1.discrepancy_threshold, 15)
        self.assertFalse(self.quant_line1.has_over_discrepancy)

    def test_propagate_discrepancy_threshold(self):
        view_test_loc = self.obj_location.create(
            {"name": "Test Location", "usage": "view", "discrepancy_threshold": 0.1}
        )
        child_test_loc = self.obj_location.create(
            {
                "name": "Child Test Location",
                "usage": "internal",
                "discrepancy_threshold": 0.2,
                "location_id": view_test_loc.id,
            }
        )
        view_test_loc.write(
            {"discrepancy_threshold": 0.3, "propagate_discrepancy_threshold": True}
        )
        self.assertEqual(
            child_test_loc.discrepancy_threshold,
            0.3,
            "Threshold Discrepancy wrongly propagated",
        )
