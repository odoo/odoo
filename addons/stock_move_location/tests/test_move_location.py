# Copyright (C) 2011 Julius Network Solutions SARL <contact@julius.fr>
# Copyright 2018 Camptocamp SA
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)

from odoo.exceptions import ValidationError

from .test_common import TestsCommon


class TestMoveLocation(TestsCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.setup_product_amounts()

    def test_move_location_wizard(self):
        """Test a simple move."""
        wizard = self._create_wizard(self.internal_loc_1, self.internal_loc_2)
        wizard.onchange_origin_location()
        wizard.action_move_location()
        self.check_product_amount(self.product_no_lots, self.internal_loc_1, 0)
        self.check_product_amount(self.product_lots, self.internal_loc_1, 0, self.lot1)
        self.check_product_amount(self.product_lots, self.internal_loc_1, 0, self.lot2)
        self.check_product_amount(self.product_lots, self.internal_loc_1, 0, self.lot3)
        self.check_product_amount(
            self.product_package, self.internal_loc_1, 0, self.lot4, self.package
        )
        self.check_product_amount(
            self.product_package, self.internal_loc_1, 0, self.lot4, self.package1
        )
        self.check_product_amount(
            self.product_package,
            self.internal_loc_1,
            0,
            self.lot5,
            self.package2,
            self.partner,
        )
        self.check_product_amount(self.product_no_lots, self.internal_loc_2, 123)
        self.check_product_amount(self.product_lots, self.internal_loc_2, 1, self.lot1)
        self.check_product_amount(self.product_lots, self.internal_loc_2, 1, self.lot2)
        self.check_product_amount(self.product_lots, self.internal_loc_2, 1, self.lot3)
        self.check_product_amount(
            self.product_package, self.internal_loc_2, 1, self.lot4, self.package
        )
        self.check_product_amount(
            self.product_package, self.internal_loc_2, 1, self.lot4, self.package1
        )
        self.check_product_amount(
            self.product_package,
            self.internal_loc_2,
            1,
            self.lot5,
            self.package2,
            self.partner,
        )

    def test_move_location_wizard_amount(self):
        """Can't move more than exists."""
        wizard = self._create_wizard(self.internal_loc_1, self.internal_loc_2)
        wizard.onchange_origin_location()
        with self.assertRaises(ValidationError):
            wizard.stock_move_location_line_ids[0].move_quantity += 1

    def test_move_location_wizard_ignore_reserved(self):
        """Can't move more than exists."""
        wizard = self._create_wizard(self.internal_loc_1, self.internal_loc_2)
        wizard.onchange_origin_location()
        # reserve some quants
        self.quant_obj._update_reserved_quantity(
            self.product_no_lots, self.internal_loc_1, 50
        )
        self.quant_obj._update_reserved_quantity(
            self.product_lots, self.internal_loc_1, 1, lot_id=self.lot1
        )
        # doesn't care about reservations, everything is moved
        wizard.action_move_location()
        self.check_product_amount(self.product_no_lots, self.internal_loc_1, 0)
        self.check_product_amount(self.product_no_lots, self.internal_loc_2, 123)
        self.check_product_amount(self.product_lots, self.internal_loc_2, 1, self.lot1)

    def test_exclude_new_reservations_keeps_other_packages_separate(self):
        """Stock reserved after opening the wizard must stay in its source bin."""
        product = self.product_obj.create(
            {"name": "Concurrent package reservation", "is_storable": True}
        )
        package = self.env["stock.package"].create({})
        self.set_product_amount(product, self.internal_loc_1, 5)
        self.set_product_amount(product, self.internal_loc_1, 5, package_id=package)
        wizard = self._create_wizard(
            self.internal_loc_1, self.internal_loc_2, exclude_reserved_qty=True
        )
        wizard.picking_type_id.create_backorder = "never"
        wizard.onchange_origin_location()
        wizard.stock_move_location_line_ids.filtered(
            lambda line: line.product_id != product
        ).unlink()
        self.assertEqual(len(wizard.stock_move_location_line_ids), 2)

        delivery = self.env["stock.move"].create(
            {
                "product_id": product.id,
                "product_uom": product.uom_id.id,
                "product_uom_qty": 5,
                "location_id": self.internal_loc_1.id,
                "location_dest_id": self.env.ref("stock.stock_location_customers").id,
            }
        )
        delivery._action_confirm()
        delivery._update_reserved_quantity(5, self.internal_loc_1, strict=True)
        self.assertEqual(delivery.quantity, 5)

        wizard.action_move_location()

        self.assertEqual(wizard.picking_id.state, "done")
        self.assertEqual(wizard.picking_id.move_line_ids.package_id, package)
        self.assertEqual(wizard.picking_id.move_line_ids.quantity, 5)
        self.assertEqual(delivery.location_id, self.internal_loc_1)
        self.assertEqual(delivery.move_line_ids.location_id, self.internal_loc_1)
        self.assertEqual(delivery.quantity, 5)
        source_quant = self.quant_obj._gather(product, self.internal_loc_1, strict=True)
        self.assertEqual(source_quant.quantity, 5)
        self.assertEqual(source_quant.reserved_quantity, 5)

    def test_wizard_onchange_origin_location(self):
        """Test a product that have existing quants with undefined quantity."""

        product_not_available = self.env["product.product"].create(
            {"name": "Mango", "is_storable": True, "tracking": "none"}
        )
        self.quant_obj.create(
            {
                "product_id": product_not_available.id,
                "location_id": self.internal_loc_1.id,
            }
        )
        wizard = self._create_wizard(self.internal_loc_1, self.internal_loc_2)
        wizard.onchange_origin_location()
        # we check there is no line for product_not_available
        self.assertEqual(
            len(
                wizard.stock_move_location_line_ids.filtered(
                    lambda x: x.product_id.id == product_not_available.id
                )
            ),
            0,
        )

    def test_planned_transfer(self):
        """Test planned transfer."""
        wizard = self._create_wizard(self.internal_loc_1, self.internal_loc_2)
        wizard.onchange_origin_location()
        wizard = wizard.with_context(planned=True)
        wizard.action_move_location()
        picking = wizard.picking_id
        self.assertEqual(picking.state, "assigned")
        self.assertEqual(
            len(wizard.stock_move_location_line_ids), len(picking.move_line_ids)
        )
        wizard_lines = sorted(
            [
                (line.product_id.id, line.lot_id.id, line.move_quantity)
                for line in wizard.stock_move_location_line_ids
            ],
            key=lambda x: (x[0], x[1]),
        )
        picking_lines = sorted(
            [
                (line.product_id.id, line.lot_id.id, line.quantity)
                for line in picking.move_line_ids
            ],
            key=lambda x: (x[0], x[1]),
        )
        self.assertEqual(
            wizard_lines,
            picking_lines,
            "Mismatch between move location lines and move lines",
        )
        self.assertEqual(
            sorted(picking.move_line_ids.mapped("quantity")),
            [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 123.0],
        )

    def test_planned_transfer_strict(self):
        product = self.env["product.product"].create(
            {"name": "Test", "is_storable": True, "tracking": "lot"}
        )
        lot = self.env["stock.lot"].create(
            {
                "name": "Test lot",
                "product_id": product.id,
            }
        )
        self.set_product_amount(
            product,
            self.internal_loc_1,
            10.0,
        )
        self.set_product_amount(
            product,
            self.internal_loc_1,
            10.0,
            lot_id=lot,
        )
        wizard = self._create_wizard(self.internal_loc_1, self.internal_loc_2)
        wizard.onchange_origin_location()
        wizard = wizard.with_context(planned=True)
        location_lines = wizard.stock_move_location_line_ids.filtered(
            lambda r: r.product_id.id != product.id or r.lot_id.id != lot.id
        )
        location_lines.unlink()
        wizard.action_move_location()
        picking = wizard.picking_id
        self.assertEqual(picking.state, "assigned")
        self.assertEqual(
            len(wizard.stock_move_location_line_ids), len(picking.move_line_ids)
        )
        location_line = wizard.stock_move_location_line_ids
        wizard_lines = [
            location_line.product_id.id,
            location_line.lot_id.id,
            location_line.move_quantity,
        ]
        line = picking.move_line_ids
        picking_lines = [line.product_id.id, line.lot_id.id, line.quantity]
        self.assertEqual(
            wizard_lines,
            picking_lines,
            "Mismatch between move location lines and move lines",
        )
        self.assertEqual(
            picking.move_line_ids.quantity,
            10.0,
        )

        # Create planned transfer for same quant
        wizard = self._create_wizard(self.internal_loc_1, self.internal_loc_2)
        wizard.onchange_origin_location()
        wizard = wizard.with_context(planned=True)
        location_lines = wizard.stock_move_location_line_ids.filtered(
            lambda r: r.product_id.id != product.id or r.lot_id.id != lot.id
        )
        location_lines.unlink()
        wizard.action_move_location()
        picking = wizard.picking_id
        # Planned transfer state is "confirmed"
        # move lines (quantity is zero) are removed
        self.assertEqual(picking.state, "confirmed")
        self.assertFalse(picking.move_line_ids)

    def test_quant_transfer(self):
        """Test quants transfer."""
        quants = self.product_lots.stock_quant_ids
        wizard = self.wizard_obj.with_context(
            active_model="stock.quant",
            active_ids=quants.ids,
            origin_location_disable=True,
        ).create(
            {
                "origin_location_id": quants[:1].location_id.id,
                "destination_location_id": self.internal_loc_2.id,
            }
        )
        lines = wizard.stock_move_location_line_ids
        self.assertEqual(len(lines), 3)
        wizard.onchange_origin_location()
        self.assertEqual(len(lines), 3)
        wizard.destination_location_id = self.internal_loc_1
        self.assertEqual(lines.mapped("destination_location_id"), self.internal_loc_1)
        wizard.origin_location_id = self.internal_loc_2
        self.assertEqual(len(lines), 3)

    def test_readonly_location_computation(self):
        """Test that origin_location_disable and destination_location_disable
        are computed correctly."""
        wizard = self._create_wizard(self.internal_loc_1, self.internal_loc_2)
        # locations are editable.
        self.assertFalse(wizard.origin_location_disable)
        self.assertFalse(wizard.destination_location_disable)
        # Disable edit mode:
        wizard.edit_locations = False
        self.assertTrue(wizard.origin_location_disable)
        self.assertTrue(wizard.destination_location_disable)

    def test_picking_type_action_dummy(self):
        """Test that no error is raised from actions."""
        pick_type = self.env.ref("stock.picking_type_internal")
        pick_type.action_move_location()

    def test_wizard_with_putaway_strategy(self):
        """Test that Putaway strategies are being applied."""
        self._create_putaway_for_product(
            self.product_no_lots, self.internal_loc_2, self.internal_loc_2_shelf
        )
        wizard = self._create_wizard(self.internal_loc_1, self.internal_loc_2)
        wizard.apply_putaway_strategy = True
        wizard.onchange_origin_location()
        putaway_line = wizard.stock_move_location_line_ids.filtered(
            lambda p: p.product_id == self.product_no_lots
        )[0]
        self.assertEqual(
            putaway_line.destination_location_id, wizard.destination_location_id
        )
        picking_action = wizard.action_move_location()
        picking = self.env["stock.picking"].browse(picking_action["res_id"])
        move_lines = picking.move_line_ids.filtered(
            lambda sml: sml.product_id == self.product_no_lots
        )
        self.assertEqual(move_lines.location_dest_id, self.internal_loc_2_shelf)

    def test_delivery_order_assignation_after_transfer(self):
        """
        Make sure using the wizard doesn't break assignation on delivery orders
        """
        delivery_order_type = self.env.ref("stock.picking_type_out")
        internal_transfer_type = self.env.ref("stock.picking_type_internal")
        wh_stock_shelf_1 = self.env.ref("stock.stock_location_stock")
        wh_stock_shelf_2 = wh_stock_shelf_1.copy({"name": "Shelf 2"})
        wh_stock_shelf_3 = wh_stock_shelf_1.copy({"name": "Shelf 3"})

        # Create some quants
        self.set_product_amount(
            self.product_lots, wh_stock_shelf_1, 100, lot_id=self.lot1
        )

        # Create and assign a delivery picking to reserve some quantities
        delivery_picking = self._create_picking(delivery_order_type)
        # delivery_picking.location_id = wh_stock_shelf_1
        delivery_move = self.env["stock.move"].create(
            {
                "product_id": self.product_lots.id,
                "product_uom_qty": 20.0,
                "product_uom": self.product_lots.uom_id.id,
                "location_id": delivery_picking.location_id.id,
                "location_dest_id": delivery_picking.location_dest_id.id,
                "picking_id": delivery_picking.id,
            }
        )
        delivery_picking.action_confirm()
        self.assertEqual(delivery_picking.state, "assigned")
        self.assertEqual(delivery_move.move_line_ids.location_id, wh_stock_shelf_1)

        # Move all quantities to other location using module's wizard
        wizard = self._create_wizard(wh_stock_shelf_1, wh_stock_shelf_2)
        wizard.onchange_origin_location()
        wizard.action_move_location()
        self.assertEqual(delivery_picking.state, "assigned")
        self.assertEqual(delivery_move.move_line_ids.location_id, wh_stock_shelf_2)

        # Do a planned transfer to move quantities to other location
        #  without using module's wizard
        internal_picking = self._create_picking(internal_transfer_type)
        internal_picking.write(
            {"location_id": wh_stock_shelf_2, "location_dest_id": wh_stock_shelf_3.id}
        )
        self.env["stock.move"].create(
            {
                "product_id": self.product_lots.id,
                "product_uom_qty": 100.0,
                "product_uom": self.product_lots.uom_id.id,
                "location_id": internal_picking.location_id.id,
                "location_dest_id": internal_picking.location_dest_id.id,
                "picking_id": internal_picking.id,
            }
        )
        # Unreserve quantity on the delivery to allow moving the quantity
        delivery_picking.do_unreserve()
        self.assertEqual(delivery_picking.state, "confirmed")
        internal_picking.action_confirm()
        internal_picking.action_assign()
        internal_picking.move_line_ids.quantity = (
            internal_picking.move_line_ids.quantity
        )
        internal_picking.button_validate()
        self.assertEqual(internal_picking.state, "done")
        # Update delivery move location to the new location after internal transfer
        delivery_move.location_id = wh_stock_shelf_3
        # Assign the delivery must work
        delivery_picking.action_assign()
        self.assertEqual(delivery_picking.state, "assigned")
        # The old reserved quantities must be in new location after confirm wizard
        self.assertEqual(len(delivery_move.move_line_ids), 1)
        self.assertEqual(delivery_move.move_line_ids.quantity, 20.0)
        self.assertEqual(delivery_move.move_line_ids.location_id, wh_stock_shelf_3)
